"""Centralized LangGraph orchestration for parallel multi-agent retrieval."""

from __future__ import annotations

import queue
from contextvars import copy_context
import threading
import time
from dataclasses import asdict, is_dataclass, replace
from typing import Any, Callable, Iterator, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from aika.agent_state import AgentRetrievalState, AgentTraceStep
from aika.agent_support import normalize_max_steps, plan_research, build_agent_result, record_timing
from aika.agent_support import build_supplemental_question, should_refuse_metric_answer
from aika.agent_tools import AgentToolCall, AgentTools
from aika.agents.centralized import (
    AgentAssignment,
    AgentResult,
    CentralizedCoordinator,
    CentralLLMBudget,
    EvidenceCandidate,
    ReviewReport,
)
from aika.agents.roles import role_step, lead_question, lead_role
from aika.agents.coverage import CoverageReport, EvidenceGap
from aika.langchain_tools import build_langchain_tools
from aika.professional_qa import EvidenceCard
from aika.research_plan import ResearchPlanSession


ProgressCallback = Callable[[dict[str, Any]], None]


class LangGraphAgentState(TypedDict, total=False):
    session_memory: dict[str, Any]
    session_catalog: list[dict[str, Any]]
    question: str
    conversation_history: list[dict[str, str]] | None
    thinking_enabled: bool | None
    reasoning_effort: str | None
    streaming: bool
    progress_callback: ProgressCallback | None
    total_start: float
    timings_ms: dict[str, float]
    errors: list[str]
    llm_budget: CentralLLMBudget
    llm_client: Any | None
    llm_options: dict[str, Any]
    tools: AgentTools
    coordinator: CentralizedCoordinator
    langchain_tool_names: list[str]
    history: list[dict[str, str]]
    history_memory: dict[str, Any]
    contextual_question: str
    plan: Any
    task_plan: Any
    planner_source: str
    generated: Any
    hyde_query: Any
    trace: list[AgentTraceStep]
    retrieval_state: AgentRetrievalState
    assignments: list[AgentAssignment]
    wave_results: list[AgentResult]
    candidate_entries: list[tuple[EvidenceCard, str]]
    candidates: list[EvidenceCandidate]
    review_report: ReviewReport
    coverage_report: CoverageReport
    round_index: int
    all_tool_calls: list[AgentToolCall]
    raw_cards: list[EvidenceCard]
    evidence_cards: list[EvidenceCard]
    summary_metadata: dict[str, Any]
    answer: str
    reasoning_content: str
    generation_diagnostics: list[dict[str, Any]]
    answer_call: AgentToolCall
    refused_metric: bool
    generation_context: dict[str, Any]
    retrieval_outputs: list[dict[str, Any]]
    result: dict[str, Any]
    research_session: ResearchPlanSession
    planned_assignments: list[AgentAssignment]
    entry_node: str
    research_runtime: Any


class LangGraphAgentRunner:
    """Central supervisor with parallel query agents and deterministic fallbacks."""

    def __init__(
        self, engine: Any, *, max_steps: int = 4,
        verify_final_answer: bool = True,
        answer_generator: Callable[[LangGraphAgentState], dict[str, Any]] | None = None,
        research_runtime: Any | None = None,
    ) -> None:
        self.engine = engine
        self.max_steps = normalize_max_steps(max_steps)
        self.research_runtime = research_runtime
        self.verify_final_answer = verify_final_answer
        self.answer_generator = answer_generator
        self._graph = self._build_graph()

    def run(
        self,
        question: str,
        conversation_history: list[dict[str, str]] | None = None,
        *,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
    ) -> dict[str, Any]:
        final_state = self._invoke(
            question,
            conversation_history,
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort,
            streaming=False,
            progress_callback=None,
        )
        return dict(final_state.get("result") or {})

    def run_stream(
        self,
        question: str,
        conversation_history: list[dict[str, str]] | None = None,
        *,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
    ) -> Iterator[dict[str, Any]]:
        events: queue.Queue[dict[str, Any]] = queue.Queue()

        def worker() -> None:
            try:
                final_state = self._invoke(
                    question,
                    conversation_history,
                    thinking_enabled=thinking_enabled,
                    reasoning_effort=reasoning_effort,
                    streaming=True,
                    progress_callback=events.put,
                )
                if self.research_runtime:
                    self.research_runtime.require_active(allow_completed=True)
                events.put({"type": "final", "result": dict(final_state.get("result") or {})})
            except Exception as exc:  # pragma: no cover - defensive streaming boundary.
                events.put({"type": "_runner_error", "error": exc})

        from aika.task_lifecycle import current_lifecycle
        thread = threading.Thread(target=copy_context().run, args=(worker,), name="qa-centralized-stream", daemon=False)
        lifecycle = current_lifecycle.get()
        if lifecycle:
            lifecycle.start_thread(thread)
        else:
            thread.start()
        while True:
            event = events.get()
            if event.get("type") == "_runner_error":
                thread.join()
                raise event["error"]
            if self.research_runtime and event.get("type") != "final":
                try:
                    self.research_runtime.require_active()
                except Exception as exc:
                    from aika.research_operations import ExecutionStopped
                    if (isinstance(exc, ExecutionStopped) and self.research_runtime.fatal_error is None
                            and self.research_runtime.state().status == "completed"):
                        continue
                    thread.join()
                    raise
            yield event
            if event.get("type") == "final":
                thread.join()
                return

    def _invoke(
        self,
        question: str,
        conversation_history: list[dict[str, str]] | None,
        *,
        thinking_enabled: bool | None,
        reasoning_effort: str | None,
        streaming: bool,
        progress_callback: ProgressCallback | None,
    ) -> LangGraphAgentState:
        from aika.qa_generation import build_llm_options

        runtime = self.research_runtime
        restored = runtime.resume_graph_state() if runtime else None
        if runtime:
            frozen = runtime.require_active().effective_config
            if self.answer_generator is not None or self.verify_final_answer != frozen.get("verify_final_answer", True):
                from aika.research_operations import OperationBlocked
                raise OperationBlocked("config_incompatible", "检查点不支持自定义生成回调或变更核验配置")
            thinking_enabled = frozen.get("thinking_enabled", thinking_enabled)
            reasoning_effort = frozen.get("reasoning_effort", reasoning_effort) or None
        errors: list[str] = []
        llm_options = build_llm_options(
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort,
        )
        model_client = self.engine.llm_client
        if model_client is not None:
            from aika.llm_client import OpenAICompatibleClient
            if isinstance(model_client, OpenAICompatibleClient):
                from copy import copy
                model_client = copy(model_client)
                model_client.max_retries = 1
                model_client.request_attempt_limit = 1
        llm_budget = CentralLLMBudget(
            model_client,
            max_calls=int(getattr(self.engine, "multi_agent_max_llm_calls", 12)),
            context_budget=self.research_runtime.budget if self.research_runtime else getattr(self.engine, "research_context_budget", None),
            research_runtime=self.research_runtime,
            token_counter=self.research_runtime.counter if self.research_runtime else None,
        )
        planning_client = llm_budget.client("planning")
        tools = AgentTools(
            self.engine,
            errors=errors,
            llm_options=llm_options,
            llm_client=planning_client,
        )
        coordinator = CentralizedCoordinator(
            self.engine,
            llm_budget=llm_budget,
            llm_options=llm_options,
        )
        initial_state: LangGraphAgentState = {
            "question": question.strip(),
            "conversation_history": conversation_history,
            "thinking_enabled": thinking_enabled,
            "reasoning_effort": reasoning_effort,
            "streaming": streaming,
            "progress_callback": progress_callback,
            "total_start": time.perf_counter(),
            "timings_ms": {},
            "errors": errors,
            "llm_budget": llm_budget,
            "llm_client": planning_client,
            "llm_options": llm_options,
            "tools": tools,
            "coordinator": coordinator,
            "langchain_tool_names": [tool.name for tool in build_langchain_tools(tools)],
            "trace": [],
            "retrieval_state": AgentRetrievalState(),
            "round_index": 0,
            "candidate_entries": [],
            "all_tool_calls": [],
            "entry_node": "plan",
            "research_runtime": runtime,
        }
        if runtime:
            if restored is not None:
                # The codec returns persistent fields only; dependencies are freshly built.
                initial_state.update(restored)
                if runtime.state().plan.items:
                    initial_state["research_session"] = runtime.restore_session(initial_state)
                initial_state["total_start"] = time.perf_counter() - float(initial_state.get("timings_ms", {}).get("total", 0)) / 1000
            else:
                runtime.ensure_initial_checkpoint(initial_state)
            # Dependencies share the exact restored collections, not discarded defaults.
            tools.errors = initial_state["errors"]
            tools.executor.errors = initial_state["errors"]
            initial_state["entry_node"] = runtime.state().next_node
        return self._graph.invoke(initial_state)

    def _build_graph(self) -> Any:
        builder = StateGraph(LangGraphAgentState)
        builder.add_node("plan", self._stage_node("plan", self._role_node(self._plan_node, "chief", "制定研究计划")))
        builder.add_node("dispatch", self._stage_node("dispatch", self._role_node(self._dispatch_node, "chief", "安排检索分工")))
        builder.add_node("query_wave", self._stage_node("query_wave", self._query_wave_node))
        builder.add_node("graphrag_join", self._stage_node("graphrag_join", self._graphrag_join_node))
        builder.add_node("review", self._stage_node("review", self._role_node(self._review_node, "reviewer", "检查证据覆盖、冲突和资料缺口")))
        builder.add_node("summarize", self._stage_node("summarize", self._role_node(self._summarize_node, "chief", "整理可追溯证据")))
        builder.add_node("generate_answer", self._stage_node("generate_answer", self._role_node(self._generate_answer_node, "lead", "生成研究回答")))
        builder.add_node("verify_answer", self._stage_node("verify_answer", self._role_node(self._verify_answer_node, "reviewer", "核查最终回答与引用")))

        builder.add_node("publish", self._publish_node)
        builder.add_conditional_edges(START, self._route_entry,
            {node: node for node in ("plan", "dispatch", "query_wave", "graphrag_join", "review", "summarize", "generate_answer", "verify_answer", "publish")})
        builder.add_edge("plan", "dispatch")
        builder.add_edge("dispatch", "query_wave")
        builder.add_edge("query_wave", "graphrag_join")
        builder.add_edge("graphrag_join", "review")
        builder.add_conditional_edges(
            "review",
            self._route_after_review,
            {"supplement": "dispatch", "summarize": "summarize"},
        )
        builder.add_edge("summarize", "generate_answer")
        builder.add_edge("generate_answer", "verify_answer")
        builder.add_edge("verify_answer", "publish")
        builder.add_edge("publish", END)
        return builder.compile()

    @staticmethod
    def _route_entry(state):
        node = state.get("entry_node", "plan")
        if node not in {"plan", "dispatch", "query_wave", "graphrag_join", "review", "summarize", "generate_answer", "verify_answer", "publish"}:
            raise ValueError("checkpoint_invalid: 无效的图恢复入口")
        return node

    def _publish_node(self, state):
        if self.research_runtime is None:
            return {}
        runtime = self.research_runtime
        runtime.require_active()
        result = runtime.publish(state["result"])
        return {"result": result if isinstance(result, dict) else state["result"]}


    def _stage_node(self, stage, node):
        def execute(state):
            runtime = self.research_runtime
            if runtime is None:
                try:
                    return node(state)
                except Exception as exc:
                    self._generation_failure(exc, state)
                    raise
            with runtime.using(stage):
                runtime.require_active()
                runtime.begin_stage(stage, state)
                updates = runtime.prepare_generation(state) if stage == "generate_answer" else None
                if updates is None:
                    try:
                        updates = node(state)
                    except Exception as exc:
                        self._generation_failure(exc, state)
                        raise
                runtime.finish_stage(stage, {**state, **updates})
                return updates
        return execute

    def _generation_failure(self, error, state):
        from aika.generation_policy import GenerationFailure
        if not isinstance(error, GenerationFailure):
            return
        from aika.generation_policy import safe_error
        error.partial_result.update(evidence_cards=[c.to_dict() for c in state.get("evidence_cards", [])],
            errors=safe_error([*state.get("errors", []), str(error)]))
        runtime = self.research_runtime
        if runtime and error.partial_result.get("answer"):
            session = state["research_session"]
            owner = next(i for i in session.plan.items if i.kind == "comparison")
            session.artifacts.add(owner.id, "draft", "generate_answer", {
                **error.partial_result, "status": "incomplete",
                "generation_id": runtime.active_generation.operation_id},
                [k for k,e in session.artifacts.manifest.items() if e.type in {"evidence", "gap"}])
            runtime.save_artifacts()

    def _role_node(self, node, role_id: str, label: str):
        def execute(state):
            role = lead_role() if role_id == "lead" else role_id
            # Complex research always has a chief's final synthesis.
            if role_id == "lead" and getattr(state.get("plan"), "needs_comparison", False):
                role = "chief"
            with role_step(role, label) as outcome:
                updates = node(state)
                if "task_plan" in updates:
                    plan = updates["plan"]
                    names = {"company_compare": "公司比较", "risk_analysis": "风险分析", "industry_bottleneck": "产业瓶颈研究", "topic_to_company": "产业链公司梳理", "company_profile": "公司研究", "thematic_research": "主题研究"}
                    outcome.update(summary=f"研究方向：{names.get(plan.answer_type, '证据检索')}；关注公司：{'、'.join(plan.companies) or '按问题主题检索'}")
                if "assignments" in updates:
                    outcome.update(summary=f"已安排 {len(updates['assignments'])} 项检索任务")
                if "answer" in updates:
                    outcome.update(summary="已形成研究回答草稿，等待最终证据核查")
                report = updates.get("review_report")
                if report is not None:
                    outcome.update(summary=f"已审查 {len(report.accepted_ids)} 条证据；缺口：{'、'.join(report.coverage.missing) or '无'}",
                                   status="degraded" if report.degraded else "completed",
                                   reason=report.error or ("模型审核不可用，已使用规则核查" if report.degraded else ""), conflicts=report.conflicts,
                                   evidence_gaps=[gap.to_dict() for gap in report.coverage.gaps])
                if "evidence_cards" in updates:
                    outcome.update(summary=f"整理了 {len(updates['evidence_cards'])} 条可追溯证据", references=[card.to_dict() for card in updates["evidence_cards"]])
                if "result" in updates:
                    result = updates["result"]
                    verification = result.get("verification") or result.get("diagnostics", {}).get("agent_verification", {})
                    status = verification.get("status")
                    outcome.update(status="skipped" if status == "skipped" else "degraded" if status in {"fail", "warn"} else "completed",
                                   summary=f"答案核查：{ {'pass': '通过', 'warn': '存在证据缺口', 'fail': '未通过', 'skipped': '跳过'}.get(status, '已执行')}", verification=verification,
                                   reason="当前配置关闭最终答案核查" if status == "skipped" else "证据或引用核查存在限制，请查看证据与诊断" if status in {"warn", "fail"} else "",
                                   references=result.get("evidence_cards", []))
                return updates
        return execute

    def _plan_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        self._progress(state, "agent_plan", "中心调度 Agent 正在规划问题和证据目标")
        from aika.session_memory import contextual_question
        memory = state.get("session_memory")
        question = contextual_question(str(state.get("question") or ""), memory) if memory else str(state.get("question") or "")
        history, history_memory, contextual_question, plan, task_plan, planner_source, generated, hyde_query, trace = plan_research(
            self.engine, self.max_steps,
            question,
            state.get("conversation_history"),
            state["tools"],
            state["timings_ms"],
            prepared_history=bool(memory),
        )
        task_plan = replace(task_plan, budgets=replace(task_plan.budgets, max_llm_calls=state["llm_budget"].max_calls))
        if self.research_runtime and memory:
            from aika.session_artifacts import run_session_reads
            run_session_reads(self.research_runtime, state, contextual_question)
        session = (self.research_runtime.attach(plan, task_plan) if self.research_runtime
                   else ResearchPlanSession(plan, task_plan))
        return {
            "research_session": session,
            **({"candidate_entries": [(card, "import") for card in self.research_runtime.imported_cards]}
               if self.research_runtime else {}),
            "history": history,
            "history_memory": history_memory,
            "contextual_question": contextual_question,
            "plan": plan,
            "task_plan": task_plan,
            "planner_source": planner_source,
            "generated": generated,
            "hyde_query": hyde_query,
            "trace": trace,
            "retrieval_state": AgentRetrievalState(generated=generated),
        }

    def _dispatch_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        round_index = int(state.get("round_index") or 0)
        review = state.get("review_report")
        gaps = list(review.coverage.gaps) if review is not None else []
        question = str(state.get("contextual_question") or "")
        if gaps:
            question = build_supplemental_question(question, gaps[0].to_dict())
        session = state["research_session"]
        if round_index > 0:
            assignments = list(state.get("planned_assignments") or [])
        else:
            assignments = session.bind(state["coordinator"].dispatch(
                question=question, plan=state["plan"], task_plan=state["task_plan"],
                round_index=round_index, gaps=gaps))
        self._progress(
            state,
            "agent_dispatch",
            f"第 {round_index + 1} 轮已派发 {len(assignments)} 个查询 Agent",
        )
        return {"assignments": assignments}

    def _query_wave_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        round_index = int(state.get("round_index") or 0)
        started_at = time.perf_counter()
        starts = queue.SimpleQueue()
        results = state["coordinator"].execute_wave(
            list(state.get("assignments") or []),
            plan=state["plan"],
            hyde_query=state.get("hyde_query"),
            on_started=starts.put,
        )
        started = []
        while not starts.empty():
            started.append(starts.get())
        session = state["research_session"]
        session.started(sorted(started, key=lambda a: a.assignment_id))
        session.results(results)
        record_timing(state["timings_ms"], f"query_wave_{round_index}", started_at)
        completed = sum(1 for result in results if result.status == "completed")
        self._progress(
            state,
            "agent_query_wave",
            f"第 {round_index + 1} 轮查询完成：{completed}/{len(results)} 路成功",
        )
        return {"wave_results": results}

    def _graphrag_join_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        session = state["research_session"]
        retrieval_state, entries, calls, errors = state["coordinator"].join_results(
            state.get("retrieval_state") or AgentRetrievalState(generated=state.get("generated")),
            list(state.get("wave_results") or []),
            plan=state["plan"],
            existing_entries=list(state.get("candidate_entries") or []),
            cutoff=getattr(session, "cutoff", None),
        )
        state["errors"].extend(errors)
        if self.research_runtime:
            entries = self.research_runtime.canonical_entries(entries)
        self._progress(
            state,
            "agent_join",
            (
                f"已汇合图谱 {len(retrieval_state.graph_records)} 条、RAG {len(retrieval_state.rag_hits)} 条、"
                f"投研证据 {len(retrieval_state.research_hits)} 条、语义证据 {len(retrieval_state.semantic_hits)} 条"
            ),
        )
        return {
            "retrieval_state": retrieval_state,
            "candidate_entries": entries,
            "all_tool_calls": [*list(state.get("all_tool_calls") or []), *calls],
            "retrieval_outputs": [
                *list(state.get("retrieval_outputs") or []),
                *([{
                    "round": int(state.get("round_index") or 0),
                    "assignment": result.assignment.to_dict(),
                    "output": experiment_plain_value(result.output),
                    "diagnostic": result.diagnostic(),
                } for result in state.get("wave_results") or []] if self.answer_generator is not None else []),
            ],
        }

    def _review_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        session = state["research_session"]
        candidates = state["coordinator"].build_candidates(
            list(state.get("candidate_entries") or []),
            plan=state["plan"],
        )
        in_scope, out_of_scope = [], []
        for candidate in candidates:
            if session.candidate_in_scope(candidate.card):
                in_scope.append(candidate)
            else:
                from aika.as_of import exclusion
                allowed, reason = session.candidate_cutoff_status(candidate.card)
                out_of_scope.append(exclusion(candidate.card, reason, stage="review",
                                              agent=candidate.retrieval_agent))
        candidates = in_scope
        if out_of_scope:
            if self.research_runtime:
                self.research_runtime.record_as_of_exclusions(out_of_scope)
            else:
                session.as_of_exclusions = [*getattr(session, "as_of_exclusions", []), *out_of_scope]
        if self.research_runtime:
            if state["plan"].companies:
                candidates = [candidate for candidate in candidates if not candidate.card.company
                              or candidate.card.company in state["plan"].companies]
            for item in session.plan.items:
                if item.kind in {"company", "research"}:
                    selected = [replace(candidate.card, candidate_ids=[candidate.candidate_id]) for candidate in candidates
                                if item.company is None or candidate.card.company == item.company]
                    self.research_runtime.original_cards(selected, [item.id])
            generic = [replace(candidate.card, candidate_ids=[candidate.candidate_id]) for candidate in candidates
                       if not candidate.card.company]
            if generic:
                owner = next(item.id for item in session.plan.items if item.kind == "comparison")
                self.research_runtime.original_cards(generic, [owner])
        round_index = int(state.get("round_index") or 0)
        if self.research_runtime:
            self.research_runtime.audits.decision_input()
        report = state["coordinator"].review(
            question=str(state.get("contextual_question") or ""),
            plan=state["plan"],
            task_plan=state["task_plan"],
            retrieval_state=state["retrieval_state"],
            candidates=candidates,
            round_index=round_index,
        )
        session = state["research_session"]
        if self.research_runtime:
            self.research_runtime.record_conflicts(report.conflicts, candidates)
        accepted = [replace(c.card, candidate_ids=[c.candidate_id]) for c in candidates if c.candidate_id in report.accepted_ids]
        scoped_gaps = session.review(accepted, conflicts=report.conflicts)
        # The per-company matrix can add gaps; an aggregate pass cannot erase them.
        missing = list(dict.fromkeys([*report.coverage.missing, *(g.coverage for g in scoped_gaps)]))
        report = replace(report, coverage=replace(report.coverage, missing=missing,
            satisfied=[v for v in report.coverage.satisfied if v not in missing],
            gaps=[*scoped_gaps, *(g for g in report.coverage.gaps if g.coverage not in {x.coverage for x in scoped_gaps})],
            status="warn" if missing else "pass", stop_reason="needs_supplement" if missing else "evidence_sufficient"))
        coordinator = state["coordinator"]
        available = coordinator.available_agents()
        planned = []
        if missing:
            total_rounds = min(state["task_plan"].budgets.max_steps,
                               state["task_plan"].budgets.max_retrieval_rounds + 1)
            if round_index + 1 >= total_rounds:
                reason = ("max_retrieval_rounds_reached" if round_index >= state["task_plan"].budgets.max_retrieval_rounds
                          else "max_steps_reached")
            elif any(r.timed_out for r in state.get("wave_results") or []):
                reason = "query_timeout"
            else:
                preferred = next((agent for agent in ("rag", "research", "semantic", "graph", "graphrag")
                                  if agent in available), None)
                extra = int(preferred == "graph" and bool(getattr(self.engine, "enable_llm_cypher", False)))
                # A full wave may not fit while a smaller targeted wave does.
                # Decide before reserving plan inputs, retaining the same final
                # answer/review allowance and durable cumulative call limit.
                wave_limit = next((size for size in range(coordinator.max_workers, 0, -1)
                    if state["llm_budget"].can_start_retrieval_round(size, extra_calls=extra)), 0)
                planned = session.supplement_assignments(available, round_index=round_index + 1,
                    max_workers=wave_limit) if wave_limit else []
                extra_calls = int(any(a.agent_type == "graph" for a in planned)
                                  and bool(getattr(self.engine, "enable_llm_cypher", False)))
                if not wave_limit or (planned and not state["llm_budget"].can_start_retrieval_round(len(planned), extra_calls=extra_calls)):
                    reason, planned = "llm_budget_insufficient", []
                else:
                    reason = "needs_supplement" if planned else session.plan.stop_reason or "no_new_evidence"
            if not planned:
                session.stop(reason)
            report = replace(report, coverage=replace(report.coverage, stop_reason=reason))
        state["retrieval_state"].coverage_report = report.coverage
        missing = "、".join(report.coverage.missing) or "无"
        self._progress(
            state,
            "agent_review",
            f"审核完成：接受 {len(report.accepted_ids)} 条候选，证据缺口 {missing}",
        )
        updates: dict[str, Any] = {
            "planned_assignments": planned,
            "candidates": candidates,
            "review_report": report,
            "coverage_report": report.coverage,
        }
        if report.coverage.should_continue:
            updates["round_index"] = round_index + 1
        return updates

    @staticmethod
    def _route_after_review(state: LangGraphAgentState) -> Literal["supplement", "summarize"]:
        report = state.get("review_report")
        if report is not None and report.coverage.should_continue:
            return "supplement"
        return "summarize"

    def _summarize_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        started_at = time.perf_counter()
        report = state["review_report"]
        if self.research_runtime:
            self.research_runtime.audits.decision_input()
        raw_cards, evidence_cards, drafts, metadata = state["coordinator"].summarize(
            question=str(state.get("contextual_question") or ""),
            plan=state["plan"],
            candidates=list(state.get("candidates") or []),
            accepted_ids=[cid for cid in report.accepted_ids if cid not in report.rejected_ids],
            task_plan=state["task_plan"], conflicts=report.conflicts,
        )
        if self.research_runtime and self.research_runtime.state().effective_config.get("final_selection_version") == 1:
            evidence_cards, metadata = self.research_runtime.select_final_materials(state, evidence_cards, metadata)
        missing_comparison = [cell for cell in metadata.get('comparison_matrix', []) if not cell['matched']]
        if missing_comparison and 'comparison_evidence' not in report.coverage.missing:
            coverage = replace(report.coverage, status='warn', stop_reason='selected_evidence_incomplete',
                missing=[*report.coverage.missing, 'comparison_evidence'],
                satisfied=[v for v in report.coverage.satisfied if v != 'comparison_evidence'],
                gaps=[*report.coverage.gaps, EvidenceGap(coverage='comparison_evidence',
                    reason='最终采用证据仍有公司/年度/比较维度缺口', query_suffix='对应年度年报 业务 产品 服务 应用')])
            report = replace(report, coverage=coverage)
        missing_rd = [cell for cell in metadata.get('rd_matrix', []) if not cell['matched']]
        if missing_rd and 'rd_evidence' not in report.coverage.missing:
            coverage = replace(report.coverage, status='warn', stop_reason='selected_evidence_incomplete',
                missing=[*report.coverage.missing, 'rd_evidence'],
                satisfied=[v for v in report.coverage.satisfied if v != 'rd_evidence'],
                gaps=[*report.coverage.gaps, EvidenceGap(coverage='rd_evidence',
                    reason='最终采用证据缺少精确研发费用表或其他研发原文', query_suffix='研发费用 费用表 单位 万元 研发投入 资本化')])
            report = replace(report, coverage=coverage)
        from aika.research_plan import supports_cell
        session = state["research_session"]
        selected_gaps = [session._gap(item, cell) for item in session.plan.items if item.kind in {"company", "research"}
            for cell in item.coverage_cells if not any(supports_cell(card, cell, state["plan"], session.cutoff) for card in evidence_cards)]
        if selected_gaps:
            missing = list(dict.fromkeys([*report.coverage.missing, *(g.coverage for g in selected_gaps)]))
            report = replace(report, coverage=replace(report.coverage, missing=missing,
                satisfied=[c for c in report.coverage.satisfied if c not in missing], status="warn",
                gaps=selected_gaps, stop_reason=report.coverage.stop_reason if report.coverage.missing else "selected_evidence_incomplete"))
        record_timing(state["timings_ms"], "evidence", started_at)
        state["retrieval_state"].reranker = dict(metadata)
        trace = list(state.get("trace") or [])
        all_calls = list(state.get("all_tool_calls") or [])
        trace.append(
            AgentTraceStep(
                step=len(trace) + 1,
                phase="retrieve",
                thought="中心调度 Agent 并行执行多路查询，并在汇合点完成 GraphRAG 路径组装。",
                action="dispatch -> parallel_query_wave -> graphrag_join",
                tool_calls=all_calls,
                observation=(
                    f"完成 {len(state['coordinator'].diagnostics()['rounds'])} 轮查询，"
                    f"形成 {len(state.get('candidates') or [])} 条候选证据。"
                ),
            )
        )
        trace.append(
            AgentTraceStep(
                step=len(trace) + 1,
                phase="supplement",
                thought="审核 Agent 检查相关性、冲突与覆盖度，并决定是否发起下一轮并行补检。",
                action=(
                    "supplemental_retrieve"
                    if int(state.get("round_index") or 0) > 0
                    else "skip_supplement"
                ),
                tool_calls=[],
                observation=(
                    f"stop_reason={report.coverage.stop_reason}，"
                    f"missing={'、'.join(report.coverage.missing) or '无'}，"
                    f"review_source={report.source}。"
                ),
            )
        )
        self._progress(
            state,
            "agent_summarize",
            f"归纳 Agent 已生成 {len(evidence_cards)} 张可追溯证据卡",
        )
        if self.research_runtime:
            self.research_runtime.summarize(evidence_cards)
        return {
            "raw_cards": raw_cards,
            "evidence_cards": evidence_cards,
            "summary_metadata": {**metadata, "draft_count": len(drafts)},
            "coverage_report": report.coverage,
            "review_report": report,
            "trace": trace,
        }

    def _generate_answer_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        from aika.agents.coverage import metric_gap_answer

        if self.answer_generator is not None:
            started_at = time.perf_counter()
            outcome = self.answer_generator(state)
            record_timing(state["timings_ms"], "answer", started_at)
            return outcome

        answer_tools = AgentTools(
            self.engine,
            errors=state["errors"],
            llm_options=state["llm_options"],
            llm_client=state["llm_budget"].client("answer"),
        )
        evidence_cards = list(state.get("evidence_cards") or [])
        raw_cards = list(state.get("raw_cards") or [])
        coverage = state["coverage_report"]
        refused_metric = should_refuse_metric_answer(coverage) and not (
            len(state["plan"].companies) > 1 and state["plan"].needs_comparison and bool(evidence_cards))
        started_at = time.perf_counter()
        answer = ""
        reasoning_content = ""
        generation_diagnostics: list[dict[str, Any]] = []
        if refused_metric:
            answer = metric_gap_answer(coverage)
            answer_call = AgentToolCall(
                tool="generate_answer",
                args={"answer_type": state["plan"].answer_type, "evidence_cards": len(evidence_cards), "refused": True},
                result_count=1,
            )
            if state.get("streaming"):
                self._emit_answer(state, answer)
        elif state.get("streaming"):
            for event in self.engine.generate_answer_stream(
                str(state.get("question") or ""),
                lead_question(str(state.get("contextual_question") or "")),
                state.get("history") or [],
                state["plan"],
                ([] if self.research_runtime else state["retrieval_state"].graph_records),
                evidence_cards,
                state["errors"],
                state["llm_options"],
                answer_tools.llm_client,
                thinking_enabled=bool(state.get("thinking_enabled")),
                generation_diagnostics=generation_diagnostics,
            ):
                event_type = event.get("type")
                if event_type in {"answer_delta", "progress"}:
                    self._callback(state, event)
                elif event_type == "answer_complete":
                    answer = str(event.get("answer") or "")
                    reasoning_content = str(event.get("reasoning_content") or "")
            answer_call = AgentToolCall(
                tool="generate_answer_stream",
                args={"answer_type": state["plan"].answer_type, "evidence_cards": len(evidence_cards)},
                result_count=1 if answer else 0,
                elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            )
        else:
            (answer, reasoning_content), answer_call = answer_tools.generate_answer(
                str(state.get("question") or ""),
                lead_question(str(state.get("contextual_question") or "")),
                state.get("history") or [],
                state["plan"],
                ([] if self.research_runtime else state["retrieval_state"].graph_records),
                evidence_cards,
                generation_diagnostics,
            )
        record_timing(state["timings_ms"], "answer", started_at)

        return {
            "answer": answer, "reasoning_content": reasoning_content,
            "generation_diagnostics": generation_diagnostics,
            "answer_call": answer_call, "refused_metric": refused_metric,
        }

    def _verify_answer_node(self, state: LangGraphAgentState) -> dict[str, Any]:
        from aika.agents.verification import build_evidence_limited_answer

        answer_tools = AgentTools(
            self.engine, errors=state["errors"], llm_options=state["llm_options"],
            llm_client=state["llm_budget"].client("answer"),
        )
        evidence_cards = list(state.get("evidence_cards") or [])
        raw_cards = list(state.get("raw_cards") or [])
        if self.research_runtime:
            raw_cards = self.research_runtime.rehydrate(evidence_cards)
        coverage = state["coverage_report"]
        answer = state["answer"]
        reasoning_content = state["reasoning_content"]
        refused_metric = state["refused_metric"]
        session = state["research_session"]
        limitations = session.progress()["unresolved_gaps"]
        ai_association = None
        ai_claims_removed = 0
        market_analysis = None
        market_claims_removed = 0
        industry_analysis = None
        industry_claims_removed = 0
        financial_analysis = None
        financial_claims_removed = 0
        growth_analysis = None
        growth_claims_removed = 0
        valuation_analysis = None
        valuation_claims_removed = 0
        judgment_analysis = None
        judgment_claims_removed = 0
        framework_analysis = None
        framework_claims_removed = 0
        retrieval_outcomes = [{"tool": call.tool, **call.args}
                              for call in state.get("all_tool_calls", [])
                              if "retrieval_outcome" in call.args]
        retrieval_failures = [row for row in retrieval_outcomes if row["retrieval_outcome"]
                              in {"service_unavailable", "timeout"}]
        if self.research_runtime is not None:
            scope = self.research_runtime.investment_scope()
            if scope:
                from aika.ai_business import (analyze_ai_business, append_ai_business_section,
                                              strip_ai_revenue_claims)
                from aika.financial_analysis import (analyze_financials, append_financial_section,
                                                     strip_financial_claims)
                from aika.growth_analysis import (analyze_growth, append_growth_section,
                                                  strip_growth_claims)
                from aika.industry_analysis import (analyze_industry, append_industry_section,
                                                    strip_industry_claims)
                from aika.market_analysis import (analyze_market, append_market_section,
                                                  strip_market_claims)
                from aika.valuation_analysis import (analyze_valuation,
                                                     append_valuation_section,
                                                     strip_valuation_claims)
                from aika.judgment_analysis import (analyze_judgment,
                                                    append_judgment_section,
                                                    strip_judgment_claims)
                from aika.investment_framework import (analyze_framework,
                                                       append_framework_section,
                                                       strip_framework_claims)
                ai_association = analyze_ai_business(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""))
                answer, ai_claims_removed = strip_ai_revenue_claims(answer, ai_association)
                answer = append_ai_business_section(answer, ai_association)
                market_analysis = analyze_market(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""),
                    as_of=str(scope.get("as_of") or ""),
                    service_failures=retrieval_failures)
                answer, market_claims_removed = strip_market_claims(answer, market_analysis)
                answer = append_market_section(answer, market_analysis)
                industry_analysis = analyze_industry(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""))
                answer, industry_claims_removed = strip_industry_claims(answer, industry_analysis)
                answer = append_industry_section(answer, industry_analysis)
                financial_analysis = analyze_financials(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""))
                answer, financial_claims_removed = strip_financial_claims(answer, financial_analysis)
                answer = append_financial_section(answer, financial_analysis)
                growth_analysis = analyze_growth(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""),
                    industry_analysis=industry_analysis,
                    financial_analysis=financial_analysis)
                answer, growth_claims_removed = strip_growth_claims(answer, growth_analysis)
                valuation_analysis = analyze_valuation(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""),
                    as_of=str(scope.get("as_of") or ""),
                    financial_analysis=financial_analysis)
                # Strip model-authored valuation claims before deterministic
                # sections are appended, so their own boundary notes survive.
                answer, valuation_claims_removed = strip_valuation_claims(
                    answer, valuation_analysis)
                judgment_analysis = analyze_judgment(
                    str(scope.get("company") or ""), evidence_cards,
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""),
                    as_of=str(scope.get("as_of") or ""),
                    ai_business=ai_association,
                    market_analysis=market_analysis,
                    industry_analysis=industry_analysis,
                    financial_analysis=financial_analysis,
                    growth_analysis=growth_analysis,
                    valuation_analysis=valuation_analysis)
                # Strip model conclusions before the deterministic sections are
                # appended, so their own boundary notes survive.
                answer, judgment_claims_removed = strip_judgment_claims(
                    answer, judgment_analysis)
                # The framework rules only explain applicability and unmet
                # conditions; they never change the deterministic directions.
                framework_analysis = analyze_framework(
                    str(scope.get("company") or ""), evidence_cards,
                    framework=scope.get("framework"),
                    full_name=str(scope.get("full_name") or ""),
                    stock_code=str(scope.get("stock_code") or ""),
                    as_of=str(scope.get("as_of") or ""),
                    industry_analysis=industry_analysis,
                    financial_analysis=financial_analysis)
                answer, framework_claims_removed = strip_framework_claims(
                    answer, framework_analysis)
                answer = append_growth_section(answer, growth_analysis)
                answer = append_valuation_section(answer, valuation_analysis)
                answer = append_judgment_section(answer, judgment_analysis)
                answer = append_framework_section(answer, framework_analysis)
        reasons = []
        for gap in coverage.gaps:
            citations = [card.citation_id for card in evidence_cards if card.citation_id
                         and (not gap.companies or card.company in gap.companies)]
            scope = "（已核对资料范围：" + " ".join(f"[{cid}]" for cid in citations) + "）" if citations else ""
            reasons.append(gap.reason + scope)
        reasons = list(dict.fromkeys(reasons))
        if reasons:
            answer += "\n\n研究资料缺口（不将未披露解释为不存在）：\n" + "\n".join(
                "- " + reason for reason in reasons)
        verification = {"status": "skipped", "reason": "final_answer_check_disabled"}
        verify_call = None

        if self.verify_final_answer:
            verification, verify_call = answer_tools.verify_answer_support(
                answer, state["plan"], evidence_cards, raw_cards,
                str(state.get("contextual_question") or ""),
            )
        tool_calls = [
            AgentToolCall(
                tool="summarize_evidence",
                args={"candidate_count": len(state.get("candidates") or [])},
                result_count=len(evidence_cards),
                error="" if state.get("summary_metadata", {}).get("source") == "llm" else "deterministic fallback",
            ),
            state["answer_call"],
        ]
        if verify_call is not None:
            tool_calls.append(verify_call)
        coverage_only_failure = False
        if self.research_runtime and self.research_runtime.state().effective_config.get("publication_contract_version") == 1:
            from aika.research_publication import claims_safe
            coverage_only_failure = claims_safe(verification, answer)
        if verification.get("status") == "fail" and not refused_metric and not coverage_only_failure:
            answer = build_evidence_limited_answer(state["plan"], evidence_cards, verification, coverage, answer=answer)
            reasoning_content = ""
            if ai_association is not None and "## 业务与 AI 业务关联" not in answer:
                answer = append_ai_business_section(answer, ai_association)
            if market_analysis is not None and "## 大盘环境" not in answer:
                answer = append_market_section(answer, market_analysis)
            if industry_analysis is not None and "## 行业景气" not in answer:
                answer = append_industry_section(answer, industry_analysis)
            if financial_analysis is not None and "## 财务与确定性计算" not in answer:
                answer = append_financial_section(answer, financial_analysis)
            if growth_analysis is not None and "## 经营、竞争与成长" not in answer:
                answer = append_growth_section(answer, growth_analysis)
            if valuation_analysis is not None and "## 估值依据" not in answer:
                answer = append_valuation_section(answer, valuation_analysis)
            if judgment_analysis is not None and "## 投资研究结论与多空情景" not in answer:
                answer = append_judgment_section(answer, judgment_analysis)
            if framework_analysis is not None and "## 投资框架与规则适用" not in answer:
                answer = append_framework_section(answer, framework_analysis)
            verification, second_verify_call = answer_tools.verify_answer_support(
                answer,
                state["plan"],
                evidence_cards,
                raw_cards,
                str(state.get("contextual_question") or ""),
            )
            tool_calls.append(AgentToolCall(
                tool="build_evidence_limited_answer", args={"reason": "verification_failed"},
                result_count=1 if answer else 0,
            ))
            tool_calls.append(second_verify_call)

        if self.research_runtime and self.research_runtime.state().effective_config.get("publication_contract_version") == 1:
            from aika.research_plan import requested_cells
            from aika.research_publication import answer_cell_coverage
            cells = requested_cells(state["plan"], state["task_plan"])
            answer_coverage = answer_cell_coverage(answer, cells, state["plan"], evidence_cards, session.cutoff)
            missing_answer = set(answer_coverage["missing_cell_keys"])
            if missing_answer:
                answer += "\n\n最终覆盖限制：\n" + "\n".join(
                    f"- 答案尚未实质回答 {cell.company or '主题'} 对应请求时期的{cell.condition}；具体时期、原因及材料边界见对应缺口。"
                    for cell in cells if cell.key in missing_answer)
                # This is the existing deterministic verifier, not a model call.
                verification, final_verify_call = answer_tools.verify_answer_support(
                    answer, state["plan"], evidence_cards, raw_cards, str(state.get("contextual_question") or ""))
                tool_calls.append(final_verify_call)

        trace = list(state.get("trace") or [])
        trace.append(
            AgentTraceStep(
                step=len(trace) + 1,
                phase="verify_answer" if self.verify_final_answer else "generate_answer",
                thought="归纳证据卡后生成答案，并执行引用、数值、风险和公司覆盖验证。",
                action=("summarize_evidence -> generate_answer -> verify_answer_support"
                        if self.verify_final_answer else "summarize_evidence -> generate_answer"),
                tool_calls=tool_calls,
                observation=f"verification={verification.get('status')}，证据卡 {len(evidence_cards)} 条。",
            )
        )
        result = build_agent_result(
            self.engine, self.max_steps,
            str(state.get("question") or ""),
            str(state.get("contextual_question") or ""),
            answer,
            reasoning_content,
            state["plan"],
            state["task_plan"],
            str(state.get("planner_source") or ""),
            state.get("generated"),
            state["retrieval_state"],
            evidence_cards,
            verification,
            state.get("hyde_query"),
            trace,
            state["timings_ms"],
            state["errors"],
            state.get("llm_client"),
            thinking_enabled=state.get("thinking_enabled"),
            reasoning_effort=state.get("reasoning_effort"),
            total_start=float(state.get("total_start") or time.perf_counter()),
            history_count=len(state.get("history") or []),
            history_memory=state.get("history_memory") or {},
        )
        diagnostics = result.setdefault("diagnostics", {})
        if ai_association is not None:
            result["ai_business_association"] = ai_association
            diagnostics["ai_business_association"] = {
                "level": ai_association.get("level"),
                "level_label": ai_association.get("level_label"),
                "basis": ai_association.get("basis"),
                "basis_label": ai_association.get("basis_label"),
                "disclosed_ai_revenue": ai_association.get("disclosed_ai_revenue"),
                "disclosed_ai_share": ai_association.get("disclosed_ai_share"),
                "company_fact_count": len(ai_association.get("company_facts") or []),
                "third_party_lead_count": len(ai_association.get("third_party_leads") or []),
                "gaps": list(ai_association.get("gaps") or []),
                "model_claims_removed": ai_claims_removed,
            }
        if financial_analysis is not None:
            result["financial_analysis"] = financial_analysis
            diagnostics["financial_analysis"] = {
                "version": financial_analysis.get("version"),
                "metrics": {str(metric.get("key")): {
                    "status": (metric.get("comparison") or {}).get("status"),
                    "change": (metric.get("comparison") or {}).get("change"),
                    "reason": (metric.get("comparison") or {}).get("reason"),
                } for metric in financial_analysis.get("metrics") or []},
                "third_party_lead_count": len(financial_analysis.get("third_party_leads") or []),
                "gaps": list(financial_analysis.get("gaps") or []),
                "model_claims_removed": financial_claims_removed,
            }
        if market_analysis is not None:
            result["market_analysis"] = market_analysis
            diagnostics["market_analysis"] = {
                "version": market_analysis.get("version"),
                "as_of": market_analysis.get("as_of"),
                "frozen": market_analysis.get("frozen"),
                "index_count": len(market_analysis.get("indices") or []),
                "indices": {str(index.get("name")): {
                    "observation_count": len(index.get("observations") or []),
                    "change_status": (index.get("change") or {}).get("status"),
                    "direction": (index.get("change") or {}).get("direction"),
                } for index in market_analysis.get("indices") or []},
                "excluded_observation_count": market_analysis.get("excluded_count"),
                "service_failure_count": len(market_analysis.get("service_failures") or []),
                "service_failures": list(market_analysis.get("service_failures") or []),
                "unattributed_count": len(market_analysis.get("unattributed") or []),
                "gaps": list(market_analysis.get("gaps") or []),
                "model_claims_removed": market_claims_removed,
            }
        if industry_analysis is not None:
            result["industry_analysis"] = industry_analysis
            diagnostics["industry_analysis"] = {
                "version": industry_analysis.get("version"),
                "segment": industry_analysis.get("segment"),
                "indicator_count": len(industry_analysis.get("indicators") or []),
                "directions": {str(indicator.get("name")): {
                    "status": (indicator.get("comparison") or {}).get("status"),
                    "direction": (indicator.get("comparison") or {}).get("direction"),
                } for indicator in industry_analysis.get("indicators") or []},
                "third_party_lead_count": len(industry_analysis.get("third_party_leads") or []),
                "unattributed_count": len(industry_analysis.get("unattributed") or []),
                "composite_score": industry_analysis.get("composite_score"),
                "gaps": list(industry_analysis.get("gaps") or []),
                "model_claims_removed": industry_claims_removed,
            }
        if growth_analysis is not None:
            result["growth_analysis"] = growth_analysis
            diagnostics["growth_analysis"] = {
                "version": growth_analysis.get("version"),
                "chain": {str(stage.get("stage")): {
                    "status": stage.get("status"),
                    "direction": stage.get("direction"),
                } for stage in growth_analysis.get("chain") or []},
                "link_statuses": [{"from": link.get("from"), "to": link.get("to"),
                                   "status": link.get("status")}
                                  for link in growth_analysis.get("links") or []],
                "breakpoint_count": len(growth_analysis.get("breakpoints") or []),
                "competitive_risk_count": len(growth_analysis.get("competitive_risks") or []),
                "counter_evidence_count": len(growth_analysis.get("counter_evidence") or []),
                "third_party_order_lead_count": len(
                    growth_analysis.get("third_party_order_leads") or []),
                "gaps": list(growth_analysis.get("gaps") or []),
                "model_claims_removed": growth_claims_removed,
            }
        if valuation_analysis is not None:
            result["valuation_analysis"] = valuation_analysis
            diagnostics["valuation_analysis"] = {
                "version": valuation_analysis.get("version"),
                "method": {
                    "name": (valuation_analysis.get("method") or {}).get("name"),
                    "status": (valuation_analysis.get("method") or {}).get("status"),
                    "formal_use": (valuation_analysis.get("method") or {}).get("formal_use"),
                },
                "market_input_status": (valuation_analysis.get("inputs") or {}
                                        ).get("market", {}).get("status"),
                "financial_input_status": (valuation_analysis.get("inputs") or {}
                                           ).get("financial", {}).get("status"),
                "current_pe": (valuation_analysis.get("current_pe") or {}).get("value"),
                "range_status": (valuation_analysis.get("range") or {}).get("status"),
                "range_reason_code": (valuation_analysis.get("range") or {}).get("reason_code"),
                "lower": (valuation_analysis.get("range") or {}).get("lower", {}).get("display"),
                "upper": (valuation_analysis.get("range") or {}).get("upper", {}).get("display"),
                "excluded_count": valuation_analysis.get("excluded_count"),
                "gaps": list(valuation_analysis.get("gaps") or []),
                "model_claims_removed": valuation_claims_removed,
            }
        if judgment_analysis is not None:
            result["judgment_analysis"] = judgment_analysis
            horizons = judgment_analysis.get("horizons") or {}
            long_term = horizons.get("long_term") or {}
            short_term = horizons.get("short_term") or {}
            diagnostics["judgment_analysis"] = {
                "version": judgment_analysis.get("version"),
                "long_term": {
                    "status": long_term.get("status"),
                    "direction": long_term.get("direction"),
                    "confidence": long_term.get("confidence"),
                    "conflict": (long_term.get("conflict") or {}).get("code", ""),
                    "fact_count": len(long_term.get("facts") or []),
                    "counter_evidence_count": len(long_term.get("counter_evidence") or []),
                    "gap_count": len(long_term.get("gaps") or []),
                },
                "short_term": {
                    "status": short_term.get("status"),
                    "direction": short_term.get("direction"),
                    "confidence": short_term.get("confidence"),
                    "conflict": (short_term.get("conflict") or {}).get("code", ""),
                    "positive_event_count": len(
                        (short_term.get("events") or {}).get("positive") or []),
                    "negative_event_count": len(
                        (short_term.get("events") or {}).get("negative") or []),
                    "third_party_event_count": len(
                        (short_term.get("events") or {}).get("third_party") or []),
                    "gap_count": len(short_term.get("gaps") or []),
                },
                "cycle_relation": (judgment_analysis.get("cycle_relation") or {}).get("status"),
                "gaps": list(judgment_analysis.get("gaps") or []),
                "model_claims_removed": judgment_claims_removed,
            }
        if framework_analysis is not None:
            result["framework_analysis"] = framework_analysis
            framework_summary = framework_analysis.get("framework") or {}
            diagnostics["framework_analysis"] = {
                "version": framework_analysis.get("version"),
                "template_mode": framework_analysis.get("template_mode"),
                "framework_id": framework_summary.get("id", ""),
                "framework_version": framework_summary.get("version", ""),
                "frozen": bool(framework_summary.get("frozen")),
                "dimension_count": len(framework_analysis.get("dimensions") or []),
                "dimensions": {str(dim.get("key")): {
                    "status": dim.get("status"),
                    "rule_count": len(dim.get("rules") or []),
                    "record_count": len(dim.get("records") or []),
                    "gap_count": len(dim.get("gaps") or []),
                } for dim in framework_analysis.get("dimensions") or []},
                "rule_count": framework_analysis.get("rule_count"),
                "met_rule_count": framework_analysis.get("met_rule_count"),
                "unmet_rule_count": framework_analysis.get("unmet_rule_count"),
                "unknown_rule_count": framework_analysis.get("unknown_rule_count"),
                "composite_score": framework_analysis.get("composite_score"),
                "gaps": list(framework_analysis.get("gaps") or []),
                "model_claims_removed": framework_claims_removed,
            }
        diagnostics["retrieval_outcomes"] = retrieval_outcomes
        # Preserve source-specific failures alongside usable evidence and gaps.
        for failure in retrieval_failures:
            result["research_outputs"].setdefault("evidence_gaps", []).append({
                "gap": f"{failure.get('backend', failure['tool'])}: {failure['retrieval_outcome']}",
                "priority": "高", "reason_code": failure["retrieval_outcome"],
                "backend": failure.get("backend", "")})
        fact_checks = verification.get("checks", {})
        safe_partial = bool(self.research_runtime and evidence_cards and all(
            fact_checks.get(key, {}).get("status") == "pass" for key in
            ("citation_validity", "numeric_support", "accounting_consistency", "semantic_support", "temporal_consistency",
             "metric_support", "exposure_support", "risk_support")))
        audit_options = self.research_runtime.audits.before_finalize(answer, verification) if self.research_runtime else {}
        session.finalize(answer, evidence_cards,
                         verified=verification.get("status") in {"pass", "warn"} or safe_partial, **audit_options)
        diagnostics["research_plan"] = session.plan.model_dump(mode="json")
        if self.research_runtime:
            diagnostics["research_context"] = list(self.research_runtime.context_reads)
            diagnostics["selection_audit_metrics"] = list(self.research_runtime.audits.metrics)
            diagnostics["citation_registry"] = self.research_runtime.state().citation_registry
        diagnostics["research_progress"] = session.progress()
        from aika.as_of import unique_exclusions
        exclusions = []
        if self.research_runtime:
            exclusions.extend(getattr(self.research_runtime, "as_of_exclusions", []) or [])
        exclusions.extend(getattr(session, "as_of_exclusions", []) or [])
        exclusions.extend(state["coordinator"].diagnostics().get("as_of_exclusions", []))
        diagnostics["research_as_of"] = {"cutoff": getattr(session, "cutoff", None),
            "excluded": unique_exclusions(exclusions)}
        diagnostics["answer_generation"] = state.get("generation_diagnostics") or []
        diagnostics["agent_runner"] = "langgraph"
        diagnostics["langgraph_enabled"] = True
        diagnostics["langchain_tools"] = list(state.get("langchain_tool_names") or [])
        diagnostics["llm_calls"] = state["llm_budget"].calls
        diagnostics["multi_agent"] = {
            **state["coordinator"].diagnostics(),
            "review": state["review_report"].to_dict(),
            "summary": dict(state.get("summary_metadata") or {}),
        }
        diagnostics["agent_budget"]["max_llm_calls"] = state["llm_budget"].max_calls
        if not self.verify_final_answer or self.answer_generator is not None:
            result["candidate_context"] = {
                "raw_cards": [card.to_dict() for card in raw_cards],
                "semantic_hits": [hit.to_dict() for hit in state["retrieval_state"].semantic_hits],
                "retrieval_rounds": list(state.get("retrieval_outputs") or []),
                "trace": [step.to_dict() for step in trace],
                "generation_context": state.get("generation_context") or {},
                "refused_metric": refused_metric,
            }
        return {"result": result, "trace": trace}

    def _progress(self, state: LangGraphAgentState, stage: str, message: str) -> None:
        if not state.get("thinking_enabled"):
            return
        self._callback(state, {"type": "progress", "stage": stage, "message": message})

    @staticmethod
    def _callback(state: LangGraphAgentState, event: dict[str, Any]) -> None:
        runtime = state.get("research_runtime")
        if runtime:
            if (event.get('type') == 'answer_delta'
                    and getattr(runtime.delivery_sink, 'coalescing', False)):
                # D binds producer identity immediately. Disk activity checks
                # occur at each merged emission and the normal stage flush.
                runtime.delivery_sink(event)
                return
            runtime.require_active()
            event = runtime.bind_event(event)
            if runtime.delivery_sink is not None:
                # Synchronous acceptance retains the existing 250ms sink. No
                # research body can remain queued behind a completed graph.
                runtime.delivery_sink(event)
                return
        callback = state.get("progress_callback")
        if callback is not None:
            callback(event)

    def _emit_answer(self, state: LangGraphAgentState, answer: str) -> None:
        from aika.qa_generation import chunk_text

        for chunk in chunk_text(answer):
            self._callback(state, {"type": "answer_delta", "content": chunk})


def experiment_plain_value(value: Any) -> Any:
    """Preserve complete retrieval outputs only when experimental capture is requested."""
    if hasattr(value, "to_dict"):
        return experiment_plain_value(value.to_dict())
    if is_dataclass(value):
        return experiment_plain_value(asdict(value))
    if isinstance(value, dict):
        return {key: experiment_plain_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [experiment_plain_value(item) for item in value]
    return value
