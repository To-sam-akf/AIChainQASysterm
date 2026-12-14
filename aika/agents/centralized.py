"""Centralized multi-agent coordination for parallel evidence retrieval."""

from __future__ import annotations

import hashlib
from contextvars import copy_context
import json
import re
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Callable

from aika.agent_state import AgentRetrievalState
from aika.agent_support import merge_graph_records, merge_rag_hits, merge_research_hits, merge_semantic_hits
from aika.agent_tools import (
    AgentToolCall,
    AgentTools,
    cards_from_graphrag_result,
    cards_from_semantic_hits,
)
from aika.agents.roles import QUERY_ROLES, emit_role
from aika.agents.coverage import CoverageReport, EvidenceCoverageChecker, EvidenceGap
from aika.agents.planner import AgentTaskPlan, query_suffix_for_coverage
from aika.extraction_schema import parse_json_object
from aika.graphrag import (
    GraphRagResult,
    dedupe_hits,
    finalize_graphrag,
    retrieve_graphrag,
)
from aika.professional_qa import (
    EvidenceCard,
    assign_citation_ids,
    card_identity,
    cards_from_graph_records,
    cards_from_rag_hits,
    cards_from_research_hits,
    rank_evidence_cards,
)
from aika.question_planner import QuestionPlan
from aika.comparison_evidence import coverage_cards, queries as comparison_queries, requirements as comparison_requirements, matrix as comparison_matrix, missing_cells
from aika.rd_evidence import (requirements as rd_requirements, queries as rd_queries,
    coverage_cards as rd_coverage_cards, matrix as rd_matrix, missing_cells as missing_rd_cells)


AGENT_TYPES = ("graph", "rag", "research", "semantic", "graphrag")
LLM_METHODS = {
    "chat_json",
    "chat_text",
    "chat_text_with_metadata",
    "chat_messages",
    "stream_chat_messages",
}


class LLMBudgetExhausted(RuntimeError):
    pass


@dataclass(frozen=True)
class AgentAssignment:
    assignment_id: str
    agent_type: str
    query: str
    filters: dict[str, Any] = field(default_factory=dict)
    coverage_goals: list[str] = field(default_factory=list)
    round_index: int = 0
    plan_item_ids: list[str] = field(default_factory=list)
    target_gap_key: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AgentResult:
    assignment: AgentAssignment
    status: str
    output: Any = None
    tool_calls: list[AgentToolCall] = field(default_factory=list)
    elapsed_ms: float = 0.0
    error: str = ""
    degraded: bool = False
    timed_out: bool = False

    def diagnostic(self) -> dict[str, Any]:
        return {
            "assignment_id": self.assignment.assignment_id,
            "agent_type": self.assignment.agent_type,
            "status": self.status,
            "result_count": result_count(self.output),
            "elapsed_ms": self.elapsed_ms,
            "error": self.error,
            "degraded": self.degraded,
            "timed_out": self.timed_out,
            "retrieval_outcomes": [dict(call.args) for call in self.tool_calls if "retrieval_outcome" in call.args],
            "reason_code": "timeout" if self.timed_out else next(
                (call.args["retrieval_outcome"] for call in self.tool_calls if call.error and "retrieval_outcome" in call.args), None),
        }


@dataclass(frozen=True)
class EvidenceCandidate:
    candidate_id: str
    card: EvidenceCard
    retrieval_agent: str

    def prompt_payload(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "kind": self.card.kind,
            "title": self.card.title,
            "evidence": self.card.evidence if self.card.kind == "rag" else shorten(self.card.evidence, 500),
            "source": self.card.source,
            "page": self.card.page,
            "company": self.card.company,
            "topic": self.card.topic,
            "claim_type": self.card.claim_type,
            "relation": self.card.relation,
            "score": self.card.score,
            "retrieval_agent": self.retrieval_agent,
        }


@dataclass(frozen=True)
class ReviewReport:
    accepted_ids: list[str]
    rejected_ids: list[str]
    conflicts: list[dict[str, Any]]
    coverage: CoverageReport
    source: str
    degraded: bool = False
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "accepted_ids": list(self.accepted_ids),
            "rejected_ids": list(self.rejected_ids),
            "conflicts": list(self.conflicts),
            "coverage": self.coverage.to_dict(),
            "source": self.source,
            "degraded": self.degraded,
            "error": self.error,
        }


@dataclass(frozen=True)
class EvidenceCardDraft:
    candidate_ids: list[str]
    title: str = ""
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CentralLLMBudget:
    """Thread-safe call budget shared by all centralized agents."""

    def __init__(self, client: Any | None, *, max_calls: int, context_budget=None, token_counter=None, research_runtime=None) -> None:
        self._client = client
        self.max_calls = max(0, int(max_calls or 0))
        self._lock = threading.Lock()
        durable = research_runtime.state().budget if research_runtime else None
        if durable:
            self.max_calls = durable.limits.max_calls
        self._used = durable.calls_reserved if durable else 0
        self._method_calls: dict[str, int] = {}
        self._role_calls: dict[str, int] = {}
        self._fallbacks: dict[str, int] = {}
        self._errors: list[str] = []
        self.context_budget = context_budget
        self.research_runtime = research_runtime
        self.token_counter = token_counter
        self._context_checks: list[dict[str, Any]] = []
        self.reserved_final_calls = min(self.max_calls, durable.limits.reserved_final_calls if durable else 2)
        if durable:
            for op in durable.operations:
                if op.kind == "llm_call":
                    self._method_calls[op.method] = self._method_calls.get(op.method, 0) + op.calls_reserved
                    self._role_calls[op.role] = self._role_calls.get(op.role, 0) + op.calls_reserved

    def _refresh(self):
        if self.research_runtime:
            budget = self.research_runtime.state().budget
            with self._lock:
                self._used = budget.calls_reserved
                self._role_calls = {}
                self._method_calls = {}
                for operation in budget.operations:
                    if operation.kind == "llm_call":
                        self._role_calls[operation.role] = self._role_calls.get(operation.role, 0) + operation.calls_reserved
                        self._method_calls[operation.method] = self._method_calls.get(operation.method, 0) + operation.calls_reserved

    def client(self, role: str) -> "RoleLLMClient | None":
        if self._client is None:
            return None
        return RoleLLMClient(self, role)

    def reserve(self, role: str, method: str) -> Any:
        if self.research_runtime:
            raise RuntimeError("持久化模型调用必须通过角色客户端登记请求指纹")
        with self._lock:
            if self._client is None:
                raise LLMBudgetExhausted("LLM is not configured")
            reserved = 0 if role == "answer" else (min(self.reserved_final_calls, 1) if role == "summarizer" else self.reserved_final_calls)
            if self._used >= self.max_calls - reserved:
                raise LLMBudgetExhausted(f"LLM call budget exhausted ({self.max_calls})")
            self._used += 1
            self._method_calls[method] = self._method_calls.get(method, 0) + 1
            self._role_calls[role] = self._role_calls.get(role, 0) + 1
            return getattr(self._client, method)

    def can_start_retrieval_round(self, query_agents: int, *, extra_calls: int = 0) -> bool:
        """Allow dispatch, rewrites and review only with summary/answer calls left."""
        self._refresh()
        with self._lock:
            return self._client is None or self.max_calls - self._used >= query_agents + 4 + extra_calls

    def can_call(self, role):
        self._refresh()
        with self._lock:
            reserved = 0 if role == "answer" else (min(self.reserved_final_calls, 1) if role == "summarizer" else self.reserved_final_calls)
            return self._client is not None and self._used < self.max_calls - reserved

    def note_fallback(self, role: str, error: str = "") -> None:
        with self._lock:
            self._fallbacks[role] = self._fallbacks.get(role, 0) + 1
            if error:
                self._errors.append(f"{role}: 模型操作未完成，使用受限回退")

    def check_context(self, role: str, method: str, args: tuple, kwargs: dict) -> None:
        if self.context_budget is None:
            return
        from aika.research_context import ContextBudgetExhausted, estimate_tokens
        configured_output = getattr(self._client, "max_tokens", None)
        if isinstance(configured_output, int) and configured_output > self.context_budget.output_reserve:
            if self.research_runtime:
                self.research_runtime.context_error = ContextBudgetExhausted("context_budget_exhausted: output reserve too small")
            raise ContextBudgetExhausted("context_budget_exhausted: output reserve too small")
        counter = self.token_counter or estimate_tokens
        payload = json.dumps({"args": args, "kwargs": kwargs}, ensure_ascii=False, sort_keys=True)
        size = counter(payload)
        with self._lock:
            self._context_checks.append({"role": role, "method": method, "count": size,
                # This counts a JSON envelope, not the provider's exact wire encoding.
                "count_kind": "estimated",
                "text_count_kind": getattr(counter, "kind", "estimated"),
                "scope": "serialized_request_envelope",
                "available": self.context_budget.available})
        if self.research_runtime:
            self.research_runtime.context_reads.append({"stage": self.research_runtime.scope.get()[0],
                "role": role, "method": method, "count": size, "count_kind": "estimated",
                "available": self.context_budget.available, "scope": "final_request_envelope"})
        if size > self.context_budget.available:
            if self.research_runtime:
                self.research_runtime.context_error = ContextBudgetExhausted("context_budget_exhausted")
            raise ContextBudgetExhausted("context_budget_exhausted")

    @property
    def calls(self) -> dict[str, int]:
        self._refresh()
        with self._lock:
            return {"total": self._used, **dict(self._method_calls)}

    def diagnostics(self) -> dict[str, Any]:
        self._refresh()
        with self._lock:
            return {
                "max_calls": self.max_calls,
                "used_calls": self._used,
                "remaining_calls": max(0, self.max_calls - self._used),
                "reserved_final_calls": self.reserved_final_calls,
                "usage": None, "cost": None, "usage_status": "unknown",
                "calls_by_role": dict(self._role_calls),
                "fallbacks_by_role": dict(self._fallbacks),
                "fallback_count": sum(self._fallbacks.values()),
                "errors": list(self._errors),
                "context_checks": list(self._context_checks),
            }


class RoleLLMClient:
    def __init__(self, budget: CentralLLMBudget, role: str) -> None:
        self._budget = budget
        self._role = role

    @property
    def calls(self) -> dict[str, int]:
        return self._budget.calls

    def __getattr__(self, name: str) -> Any:
        underlying = self._budget._client
        if underlying is None:
            raise AttributeError(name)
        attr = getattr(underlying, name)
        if name not in LLM_METHODS or not callable(attr):
            return attr

        def budgeted(*args: Any, **kwargs: Any) -> Any:
            from aika.task_lifecycle import require_execution_active
            require_execution_active()
            from aika.request_observation import request_role
            runtime = self._budget.research_runtime
            if runtime:
                kwargs = runtime.prepare_call(kwargs)
            self._budget.check_context(self._role, name, args, kwargs)
            if runtime:
                runtime.audits.context(args, kwargs, role=self._role, method=name)
                from aika.research_operations import pack_output, unpack_output
                operation = runtime.model_operation({"args": list(args), "kwargs": kwargs}, role=self._role, method=name)
                if operation.status == "succeeded":
                    payload = runtime.operations.output(operation)
                    return iter([unpack_output(p) for p in payload["chunks"]]) if name == "stream_chat_messages" else unpack_output(payload)
                # The durable reservation is authoritative, including after restart.
                with self._budget._lock:
                    durable = runtime.state().budget
                    self._budget._used = durable.calls_reserved
                    self._budget._method_calls[name] = sum(o.calls_reserved for o in durable.operations if o.method == name)
                    self._budget._role_calls[self._role] = sum(o.calls_reserved for o in durable.operations if o.role == self._role)
                method = getattr(underlying, name)
            else:
                operation = None
                method = self._budget.reserve(self._role, name)
            with request_role(self._role):
                try:
                    require_execution_active()
                    if runtime and runtime.fatal_error is not None:
                        raise runtime.fatal_error
                    result = method(*args, **kwargs)
                except Exception as exc:
                    from aika.research_errors import propagate_persistence_control
                    propagate_persistence_control(exc, runtime)
                    if runtime:
                        runtime.operations.fail(operation, reason_code="operation_outcome_unknown", unknown=True)
                    raise
                if name == "stream_chat_messages":
                    def consume():
                        chunks, finished = [], False
                        try:
                            with request_role(self._role):
                                for chunk in result:
                                    if runtime:
                                        runtime.observe_model_fragment(chunk)
                                    require_execution_active()
                                    if runtime and runtime.fatal_error is not None:
                                        raise runtime.fatal_error
                                    chunks.append(pack_output(chunk) if runtime else chunk)
                                    yield chunk
                                    reason = getattr(chunk, "finish_reason", "")
                                    if reason in {"length", "content_filter"}:
                                        raise RuntimeError("模型流未确认完整结束")
                                    finished = finished or reason in {"stop", "[DONE]"}
                                if not finished:
                                    raise RuntimeError("模型流未确认完整结束")
                        except BaseException as exc:
                            from aika.research_errors import propagate_persistence_control
                            propagate_persistence_control(exc, runtime)
                            if runtime:
                                runtime.operations.fail(operation, reason_code="operation_outcome_unknown", unknown=True)
                            raise
                        else:
                            if runtime:
                                runtime.operations.succeed(operation, {"chunks": chunks})
                    return consume()
                if runtime:
                    runtime.operations.succeed(operation, pack_output(result))
                return result

        return budgeted


class CentralizedCoordinator:
    def __init__(
        self,
        engine: Any,
        *,
        llm_budget: CentralLLMBudget,
        llm_options: dict[str, Any],
    ) -> None:
        self.engine = engine
        self.llm_budget = llm_budget
        self.llm_options = dict(llm_options)
        self.max_workers = max(1, int(getattr(engine, "multi_agent_max_workers", 5) or 5))
        self.timeout_seconds = max(
            1.0,
            float(getattr(engine, "multi_agent_task_timeout_seconds", 90.0) or 90.0),
        )
        self._runtime_lock = threading.RLock()
        self._active_workers = 0
        self._peak_concurrency = 0
        self._timeouts = 0
        self._rounds: list[dict[str, Any]] = []
        self._settled_assignments: dict[str, AgentResult] = {}
        self._query_operations = {}
        self._expired_assignments: set[str] = set()
        self._as_of_exclusions: list[dict[str, Any]] = []

    def dispatch(
        self,
        *,
        question: str,
        plan: QuestionPlan,
        task_plan: AgentTaskPlan,
        round_index: int,
        gaps: list[EvidenceGap] | None = None,
    ) -> list[AgentAssignment]:
        available = self.available_agents()
        fallback = self._fallback_assignments(
            question=question,
            task_plan=task_plan,
            round_index=round_index,
            available=available,
            gaps=gaps or [],
        )
        if not available:
            return []
        payload = self._safe_json(
            role="supervisor",
            system_prompt=(
                "你是中心调度 Agent。只输出严格 JSON，负责选择检索 Agent 和改写各路查询。"
                "只能使用给定 agent_type，不回答用户问题。"
            ),
            user_prompt=json.dumps(
                {
                    "question": question,
                    "question_plan": plan.to_dict(),
                    "required_coverage": task_plan.required_coverage,
                    "review_gaps": [gap.to_dict() for gap in gaps or []],
                    "available_agents": available,
                    "schema": {
                        "assignments": [
                            {
                                "agent_type": "graph|rag|research|semantic|graphrag",
                                "query": "string",
                                "filters": {},
                                "coverage_goals": ["string"],
                            }
                        ]
                    },
                },
                ensure_ascii=False,
            ),
        )
        assignments = validate_assignments(
            payload,
            available=available,
            question=question,
            round_index=round_index,
            max_assignments=self.max_workers,
        )
        if assignments:
            if (comparison_requirements(plan) or rd_requirements(plan)) and 'rag' in available and not any(a.agent_type == 'rag' for a in assignments):
                required = AgentAssignment(assignment_id=f'r{round_index}-comparison-rag', agent_type='rag',
                    query=question, coverage_goals=['comparison_evidence'] if comparison_requirements(plan) else ['rd_evidence'], round_index=round_index)
                assignments = [*assignments[:max(0, self.max_workers - 1)], required]
            return assignments
        self.llm_budget.note_fallback("supervisor", "invalid or empty dispatch payload")
        return fallback

    def execute_wave(self, assignments, *, plan, hyde_query=None, on_started=None):
        runtime = self.llm_budget.research_runtime
        if not runtime:
            return self._execute_uncached_wave(assignments,plan=plan,hyde_query=hyde_query,on_started=on_started)
        ordered = sorted(assignments,key=lambda assignment: assignment.assignment_id)
        cached, missing = {}, []
        for assignment in ordered:
            result = runtime.cached_query(assignment,plan,hyde_query)
            if result is None:
                missing.append(assignment)
            else:
                cached[assignment.assignment_id] = result
                if on_started:
                    on_started(assignment)  # Receipt proves the prior actual start.
        results = self._execute_uncached_wave(missing,plan=plan,hyde_query=hyde_query,on_started=on_started) if missing else []
        merged = {**cached, **{result.assignment.assignment_id: result for result in results}}
        result = [merged[assignment.assignment_id] for assignment in ordered]
        if cached:
            with self._runtime_lock:
                record = {"round":ordered[0].round_index,"elapsed_ms":0.0,
                    "assignments":[assignment.to_dict() for assignment in ordered],
                    "results":[item.diagnostic() for item in result],"reused_assignment_ids":sorted(cached)}
                if missing:
                    record['elapsed_ms'] = self._rounds[-1]['elapsed_ms']
                    self._rounds[-1] = record
                else:
                    self._rounds.append(record)
        return result

    def _execute_uncached_wave(
        self,
        assignments: list[AgentAssignment],
        *,
        plan: QuestionPlan,
        hyde_query: Any | None = None,
        on_started: Callable[[AgentAssignment], None] | None = None,
    ) -> list[AgentResult]:
        if not assignments:
            return []
        started_at = time.perf_counter()
        executor = ThreadPoolExecutor(
            max_workers=min(self.max_workers, len(assignments)),
            thread_name_prefix="qa-query-agent",
        )
        from aika.task_lifecycle import current_lifecycle, require_execution_active
        lifecycle = current_lifecycle.get()
        if lifecycle:
            lifecycle.add_executor(executor)
        require_execution_active()
        for assignment in assignments:
            emit_role(QUERY_ROLES[assignment.agent_type], assignment.assignment_id, "pending", "等待执行检索", tool=assignment.agent_type)
        futures: dict[Future[AgentResult], AgentAssignment] = {
            executor.submit(copy_context().run, self._run_assignment_with_metrics, assignment, plan, hyde_query, on_started): assignment
            for assignment in assignments
        }
        done, pending = wait(futures, timeout=self.timeout_seconds)
        by_id: dict[str, AgentResult] = {}
        for future in done:
            assignment = futures[future]
            try:
                by_id[assignment.assignment_id] = future.result()
            except Exception as exc:
                from aika.research_errors import propagate_persistence_control
                propagate_persistence_control(exc, self.llm_budget.research_runtime)
                by_id[assignment.assignment_id] = AgentResult(
                    assignment=assignment,
                    status="error",
                    error="只读检索暂时失败" if self.llm_budget.research_runtime else str(exc),
                )
        for future in pending:
            assignment = futures[future]
            future.cancel()
            with self._runtime_lock:
                settled = self._settled_assignments.get(assignment.assignment_id)
                if settled is not None:
                    by_id[assignment.assignment_id] = settled
                    continue
                self._expired_assignments.add(assignment.assignment_id)
                runtime = self.llm_budget.research_runtime
                if runtime:
                    runtime.expired_queries.add(assignment.assignment_id)
                    operation = self._query_operations.get(assignment.assignment_id)
                    if operation is not None:
                        runtime.complete_query(operation, assignment, AgentResult(assignment,
                            "timeout", timed_out=True, error="只读检索超时"))
                self._timeouts += 1
                emit_role(QUERY_ROLES[assignment.agent_type], assignment.assignment_id, "failed", "检索超时，最终结论将受此限制", reason=f"超过 {self.timeout_seconds:g} 秒", tool=assignment.agent_type)
            by_id[assignment.assignment_id] = AgentResult(
                assignment=assignment,
                status="timeout",
                elapsed_ms=round(self.timeout_seconds * 1000, 2),
                error=f"query agent timed out after {self.timeout_seconds:g}s",
                degraded=True,
                timed_out=True,
            )
        # Experiments must finish accounting for timed-out requests before the next case.
        executor.shutdown(wait=bool(getattr(self.engine, "experiment_wait_for_workers", False)), cancel_futures=True)
        results = [
            by_id.get(
                assignment.assignment_id,
                AgentResult(assignment=assignment, status="error", error="missing agent result"),
            )
            for assignment in assignments
        ]
        with self._runtime_lock:
            self._rounds.append(
                {
                    "round": assignments[0].round_index,
                    "elapsed_ms": round((time.perf_counter() - started_at) * 1000, 2),
                    "assignments": [assignment.to_dict() for assignment in assignments],
                    "results": [result.diagnostic() for result in results],
                }
            )
        return results

    def _effective_cutoff(self, plan: QuestionPlan) -> str | None:
        runtime = self.llm_budget.research_runtime
        if runtime is not None:
            session = getattr(runtime, "session", None)
            if session is not None and getattr(session, "cutoff", None):
                return session.cutoff
        from aika.research_plan import requested_cutoff
        return requested_cutoff(plan.question)

    def _record_as_of_exclusions(self, records):
        if not records:
            return
        from aika.as_of import unique_exclusions
        self._as_of_exclusions = unique_exclusions([*self._as_of_exclusions, *records])
        runtime = self.llm_budget.research_runtime
        if runtime is not None and hasattr(runtime, "record_as_of_exclusions"):
            runtime.record_as_of_exclusions(records)

    def join_results(
        self,
        state: AgentRetrievalState,
        results: list[AgentResult],
        *,
        plan: QuestionPlan,
        existing_entries: list[tuple[EvidenceCard, str]],
        cutoff: str | None = None,
    ) -> tuple[AgentRetrievalState, list[tuple[EvidenceCard, str]], list[AgentToolCall], list[str]]:
        from aika.as_of import filter_agent_output
        entries = list(existing_entries)
        calls: list[AgentToolCall] = []
        errors: list[str] = []
        partials: list[GraphRagResult] = []
        cutoff = self._effective_cutoff(plan) if cutoff is None else cutoff
        for result in results:
            calls.extend(result.tool_calls)
            if result.error:
                errors.append(f"{result.assignment.agent_type} agent failed: {result.error}")
            agent_type = result.assignment.agent_type
            output = result.output
            if cutoff is not None:
                output, excluded = filter_agent_output(agent_type, output, cutoff)
                self._record_as_of_exclusions(excluded)
            if agent_type == "graph" and isinstance(output, dict):
                records = list(output.get("records") or [])
                state.graph_records = merge_graph_records(state.graph_records, records)
                generated = output.get("generated")
                if generated is not None:
                    state.generated = generated
                entries.extend((card, "graph") for card in cards_from_graph_records(records, plan))
            elif agent_type == "rag":
                hits = list(output or [])
                state.rag_hits = merge_rag_hits(state.rag_hits, hits)
                entries.extend((card, "rag") for card in cards_from_rag_hits(hits, plan))
            elif agent_type == "research":
                hits = list(output or [])
                state.research_hits = merge_research_hits(state.research_hits, hits)
                entries.extend((card, "research") for card in cards_from_research_hits(hits, plan))
            elif agent_type == "semantic":
                hits = list(output or [])
                state.semantic_hits = merge_semantic_hits(state.semantic_hits, hits)
                entries.extend((card, "semantic") for card in cards_from_semantic_hits(hits, plan))
            elif agent_type == "graphrag" and isinstance(output, GraphRagResult):
                partials.append(output)
                state.research_hits = merge_research_hits(
                    state.research_hits,
                    [*output.global_hits, *output.local_hits],
                )
                entries.extend(
                    (card, "graphrag")
                    for card in cards_from_research_hits([*output.global_hits, *output.local_hits], plan)
                )

        if partials:
            partial = merge_graphrag_results(state.graphrag, partials)
            state.graphrag = finalize_graphrag(
                partial,
                plan=plan,
                graph_records=state.graph_records,
                path_top_k=int(getattr(self.engine, "graph_path_top_k", 6)),
            )
            entries.extend((card, "graphrag") for card in cards_from_graphrag_result(state.graphrag, plan))
        elif state.graphrag is not None:
            state.graphrag = finalize_graphrag(
                state.graphrag,
                plan=plan,
                graph_records=state.graph_records,
                path_top_k=int(getattr(self.engine, "graph_path_top_k", 6)),
            )
        return state, entries, calls, errors

    def build_candidates(
        self,
        entries: list[tuple[EvidenceCard, str]],
        *,
        plan: QuestionPlan,
    ) -> list[EvidenceCandidate]:
        by_identity: dict[tuple[str, str, str, str, str], tuple[EvidenceCard, str]] = {}
        for card, agent in entries:
            if not card.evidence.strip():
                continue
            by_identity.setdefault(card_identity(card), (card, agent))
        cards = [item[0] for item in by_identity.values()]
        deterministic = rank_evidence_cards(cards, limit=max(len(cards), 1), plan=plan)
        if comparison_requirements(plan):
            deterministic = coverage_cards(deterministic, plan, len(deterministic))
        if rd_requirements(plan):
            deterministic = rd_coverage_cards(deterministic, plan, len(deterministic))
        agent_by_identity = {identity: value[1] for identity, value in by_identity.items()}
        return [
            EvidenceCandidate(
                candidate_id=candidate_id(card),
                card=card,
                retrieval_agent=agent_by_identity.get(card_identity(card), ""),
            )
            for card in deterministic
        ]

    def review(
        self,
        *,
        question: str,
        plan: QuestionPlan,
        task_plan: AgentTaskPlan,
        retrieval_state: AgentRetrievalState,
        candidates: list[EvidenceCandidate],
        round_index: int,
    ) -> ReviewReport:
        deterministic_coverage = EvidenceCoverageChecker().check(
            plan,
            task_plan,
            retrieval_state,
            retrieval_round=round_index,
        )
        candidate_ids = {candidate.candidate_id for candidate in candidates}
        fallback_ids = [candidate.candidate_id for candidate in candidates]
        payload = self._safe_json(
            role="reviewer",
            system_prompt=(
                "你是证据审核 Agent。检查相关性、来源质量、冲突和覆盖度。"
                "只能引用候选 ID，只输出严格 JSON，不生成新证据。"
                "年报比较需逐公司、年度和要求的业务/速率/技术维度检查；历史研报预测、行业原理与收入表不能替代当年公司产品原文。"
                "研发勾稽需要费用表的精确当前年费用行，不能用亿元舍入概述或总额减资本化反推来代替该原文；保留投入表及会计政策。"
            ),
            user_prompt=json.dumps(
                {
                    "question": question,
                    "question_plan": plan.to_dict(),
                    "required_coverage": task_plan.required_coverage,
                    "deterministic_coverage": deterministic_coverage.to_dict(),
                    "comparison_matrix": comparison_matrix(plan, [candidate.card for candidate in candidates]),
                    'rd_matrix': rd_matrix(plan, [candidate.card for candidate in candidates]),
                    "candidates": [candidate.prompt_payload() for candidate in candidates[:40]],
                    "schema": {
                        "accepted_ids": ["candidate_id"],
                        "rejected_ids": ["candidate_id"],
                        "missing_coverage": ["required coverage name"],
                        "conflicts": [{"candidate_ids": ["candidate_id"], "reason": "string"}],
                    },
                },
                ensure_ascii=False,
            ),
        )
        if not isinstance(payload, dict):
            self.llm_budget.note_fallback("reviewer", "invalid review payload")
            return ReviewReport(
                accepted_ids=fallback_ids,
                rejected_ids=[],
                conflicts=[],
                coverage=deterministic_coverage,
                source="deterministic",
                degraded=True,
                error="invalid review payload",
            )
        accepted = clean_ids(payload.get("accepted_ids"), candidate_ids)
        rejected = clean_ids(payload.get("rejected_ids"), candidate_ids)
        if candidates and not accepted:
            self.llm_budget.note_fallback("reviewer", "review rejected every deterministic candidate")
            accepted = fallback_ids
            rejected = []
            source = "deterministic"
            degraded = True
        else:
            accepted = [item for item in accepted if item not in rejected]
            source = "llm"
            degraded = False
        conflicts = validate_conflicts(payload.get("conflicts"), candidate_ids)
        missing = [
            value
            for value in clean_strings(payload.get("missing_coverage"))
            if value in task_plan.required_coverage
        ]
        accepted_cards = [candidate.card for candidate in candidates if candidate.candidate_id in accepted]
        if comparison_requirements(plan) and missing_cells(plan, accepted_cards) and 'comparison_evidence' not in missing:
            missing.append('comparison_evidence')
        if rd_requirements(plan) and missing_rd_cells(plan, accepted_cards) and 'rd_evidence' not in missing:
            missing.append('rd_evidence')
        coverage = merge_review_coverage(deterministic_coverage, missing, plan)
        return ReviewReport(
            accepted_ids=accepted,
            rejected_ids=rejected,
            conflicts=conflicts,
            coverage=coverage,
            source=source,
            degraded=degraded,
        )

    def summarize(
        self,
        *,
        question: str,
        plan: QuestionPlan,
        candidates: list[EvidenceCandidate],
        accepted_ids: list[str],
        task_plan=None,
        conflicts=(),
    ) -> tuple[list[EvidenceCard], list[EvidenceCard], list[EvidenceCardDraft], dict[str, Any]]:
        by_id = {candidate.candidate_id: candidate for candidate in candidates}
        conflicted = {item for conflict in conflicts for item in conflict.get("candidate_ids", [])}
        accepted = [by_id[item] for item in accepted_ids if item in by_id and item not in conflicted]
        raw_cards = [
            replace(
                candidate.card,
                candidate_ids=[candidate.candidate_id],
                retrieval_agent=candidate.retrieval_agent,
            )
            for candidate in candidates
        ]
        payload = self._safe_json(
            role="summarizer",
            system_prompt=(
                "你是证据归纳 Agent。只能选择候选、生成简短标题和选择理由。"
                "不得改写 evidence，不得生成候选之外的事实，只输出严格 JSON。"
                "比较题应优先为每家公司保留对应年度的业务、产品和技术原文，不能用收入数据或旧研报替代。"
                "研发勾稽优先选择精确费用表、研发投入表和费用化/资本化会计政策，不能仅保留舍入概述。"
            ),
            user_prompt=json.dumps(
                {
                    "question": question,
                    "question_plan": plan.to_dict(),
                    "max_cards": int(getattr(self.engine, "evidence_top_n", 6)),
                    "candidates": [candidate.prompt_payload() for candidate in accepted[:40]],
                    "schema": {
                        "cards": [
                            {
                                "candidate_ids": ["candidate_id"],
                                "title": "short string",
                                "reason": "short string",
                            }
                        ]
                    },
                },
                ensure_ascii=False,
            ),
        )
        drafts = validate_drafts(payload, {candidate.candidate_id for candidate in accepted})
        source = "llm"
        degraded = False
        if not drafts:
            self.llm_budget.note_fallback("summarizer", "invalid or empty summary payload")
            ranked = rank_evidence_cards(
                [candidate.card for candidate in accepted],
                limit=int(getattr(self.engine, "evidence_top_n", 6)),
                plan=plan,
            )
            candidate_by_identity = {card_identity(candidate.card): candidate for candidate in accepted}
            drafts = [
                EvidenceCardDraft(
                    candidate_ids=[candidate_by_identity[card_identity(card)].candidate_id],
                )
                for card in ranked
                if card_identity(card) in candidate_by_identity
            ]
            source = "deterministic"
            degraded = True

        cards: list[EvidenceCard] = []
        selection_trace = []
        draft_rows = []
        draft_seen = set()
        for draft in drafts:
            primary = next((item for item in draft.candidate_ids if item in by_id), "")
            if primary and primary not in draft_seen:
                draft_rows.append({"candidate_ids": list(draft.candidate_ids)})
                draft_seen.add(primary)
        selection_trace.append({"reason": "归纳器已校验的初选", "cards": draft_rows})
        seen: set[str] = set()
        seen_uids: set[str] = set()
        for draft in drafts:
            primary_id = next((item for item in draft.candidate_ids if item in by_id), "")
            if not primary_id or primary_id in seen:
                continue
            seen.add(primary_id)
            candidate = by_id[primary_id]
            from aika.research_context import evidence_uid
            uid = evidence_uid(candidate.card.to_dict())
            if uid in seen_uids:
                continue
            seen_uids.add(uid)
            cards.append(
                replace(
                    candidate.card,
                    title=(candidate.card.title if self.llm_budget.research_runtime else shorten(draft.title, 160) or candidate.card.title),
                    reason=shorten(draft.reason, 200) or candidate.card.reason,
                    candidate_ids=list(draft.candidate_ids),
                    retrieval_agent=candidate.retrieval_agent,
                )
            )
        selection_trace.append({"reason": "按原文 UID 去重后再检查容量", "cards": [
            {"candidate_ids": list(c.candidate_ids or [])} for c in cards]})
        attempted = len(cards)
        cards = cards[:max(0, int(getattr(self.engine, "evidence_top_n", 6)))]
        selection_trace.append({"reason": "现有卡片上限截断", "cards": [{"candidate_ids": list(c.candidate_ids or [])} for c in cards],
            "attempted": attempted, "limit": int(getattr(self.engine, "evidence_top_n", 6))})
        from aika.agents.planner import TaskPlanner
        from aika.research_plan import requested_cells, requested_cutoff
        from aika.research_selection import select_final_evidence
        pool = [replace(c.card, candidate_ids=[c.candidate_id], retrieval_agent=c.retrieval_agent)
                for c in accepted]
        result = select_final_evidence(pool, cards, requested_cells(plan, task_plan or TaskPlanner().plan(question, plan)),
            plan, requested_cutoff(plan.question), int(getattr(self.engine, "evidence_top_n", 6)))
        cards = result.cards
        selection_trace.extend(result.trace)
        selection_trace.append({"reason": "统一最终选证复核", "cards": [
            {"candidate_ids": list(c.candidate_ids or [])} for c in cards]})
        coverage_selection = [c.candidate_ids[0] for c in cards if c.candidate_ids and c.candidate_ids[0] not in seen]
        rd_selection = list(coverage_selection)
        company_selection = list(coverage_selection)
        return (
            raw_cards,
            (self.llm_budget.research_runtime.citations(cards) if self.llm_budget.research_runtime else assign_citation_ids(cards)),
            drafts,
            {"source": source, "degraded": degraded, "drafts": [draft.to_dict() for draft in drafts],
             "selection_trace": selection_trace, "selection_gaps": result.gaps,
             "final_selection": result.diagnostics,
             "comparison_coverage_selection": coverage_selection,
             "company_coverage_selection": company_selection,
             'rd_coverage_selection': rd_selection, 'rd_matrix': rd_matrix(plan, cards),
             "comparison_matrix": comparison_matrix(plan, cards)},
        )

    def diagnostics(self) -> dict[str, Any]:
        with self._runtime_lock:
            return {
                "mode": "centralized",
                "max_workers": self.max_workers,
                "peak_concurrency": self._peak_concurrency,
                "task_timeout_seconds": self.timeout_seconds,
                "timeout_count": self._timeouts,
                "rounds": list(self._rounds),
                "llm": self.llm_budget.diagnostics(),
                "as_of_exclusions": list(self._as_of_exclusions),
            }

    def available_agents(self) -> list[str]:
        agents: list[str] = []
        if getattr(self.engine, "graph_client", None) is not None or getattr(self.engine, "csv_graph", None) is not None:
            agents.append("graph")
        if getattr(self.engine, "rag_index", None) is not None:
            agents.append("rag")
        if getattr(self.engine, "research_memory", None) is not None:
            agents.extend(["research", "graphrag"])
        if getattr(self.engine, "semantic_index", None) is not None:
            agents.append("semantic")
        return agents

    def _fallback_assignments(
        self,
        *,
        question: str,
        task_plan: AgentTaskPlan,
        round_index: int,
        available: list[str],
        gaps: list[EvidenceGap],
    ) -> list[AgentAssignment]:
        coverage = [gap.coverage for gap in gaps] or list(task_plan.required_coverage)
        return [
            AgentAssignment(
                assignment_id=f"r{round_index}-{agent_type}",
                agent_type=agent_type,
                query=question,
                coverage_goals=coverage,
                round_index=round_index,
            )
            for agent_type in available[: self.max_workers]
        ]

    def _run_assignment_with_metrics(
        self,
        assignment: AgentAssignment,
        plan: QuestionPlan,
        hyde_query: Any | None = None,
        on_started: Callable[[AgentAssignment], None] | None = None,
    ) -> AgentResult:
        from aika.task_lifecycle import require_execution_active
        require_execution_active()
        with self._runtime_lock:
            self._active_workers += 1
            self._peak_concurrency = max(self._peak_concurrency, self._active_workers)
        role = QUERY_ROLES[assignment.agent_type]
        emit_role(role, assignment.assignment_id, "running", "正在检索相关证据", tool=assignment.agent_type)
        runtime = self.llm_budget.research_runtime
        operation = None
        try:
            if runtime:
                operation = runtime.prepare_query(assignment, plan, hyde_query)
                if operation.status == "succeeded":
                    result = runtime.saved_query(operation)
                    with self._runtime_lock:
                        self._settled_assignments[assignment.assignment_id] = result
                    return result
                with self._runtime_lock:
                    if assignment.assignment_id in self._expired_assignments:
                        runtime.complete_query(operation, assignment, AgentResult(assignment,
                            "timeout", timed_out=True, error="只读检索超时"))
                        return AgentResult(assignment, "timeout", timed_out=True, error="只读检索超时")
                    self._query_operations[assignment.assignment_id] = operation
            if on_started is not None:
                on_started(assignment)
            require_execution_active()
            result = self._run_assignment(assignment, plan, hyde_query)
            # Use the same conversion as join_results so results retain source locators.
            _, entries, _, _ = self.join_results(AgentRetrievalState(), [result], plan=plan,
                existing_entries=[], cutoff=self._effective_cutoff(plan))
            with self._runtime_lock:
                if assignment.assignment_id not in self._expired_assignments:
                    if runtime:
                        runtime.complete_query(operation, assignment, result)
                    emit_role(role, assignment.assignment_id,
                              "failed" if result.status != "completed" else "degraded" if result.degraded else "completed",
                              f"检索得到 {result_count(result.output)} 条结果", reason=result.error or ("查询改写不可用，使用原始查询执行检索" if result.degraded else ""),
                              tool=assignment.agent_type, references=[card.to_dict() for card, _ in entries])
                    self._settled_assignments[assignment.assignment_id] = result
            return result
        except Exception as exc:
            from aika.research_errors import propagate_persistence_control
            propagate_persistence_control(exc, runtime)
            with self._runtime_lock:
                if assignment.assignment_id not in self._expired_assignments:
                    if runtime and operation is not None:
                        saved = next(o for o in runtime.state().budget.operations
                                     if o.operation_id == operation.operation_id)
                        if saved.status == "prepared":
                            runtime.complete_query(operation, assignment, AgentResult(assignment,
                                "error", error="只读检索暂时失败"))
                    emit_role(role, assignment.assignment_id, "failed", "检索执行失败", tool=assignment.agent_type)
                    self._settled_assignments[assignment.assignment_id] = AgentResult(assignment, "error",
                        error="只读检索暂时失败" if runtime else str(exc))
            raise
        finally:
            with self._runtime_lock:
                self._active_workers -= 1

    def _run_assignment(
        self, assignment, plan, hyde_query=None,
    ):
        runtime = self.llm_budget.research_runtime
        if runtime:
            with runtime.query_scope(assignment):
                return self._run_assignment_scoped(assignment, plan, hyde_query)
        return self._run_assignment_scoped(assignment, plan, hyde_query)

    def _run_assignment_scoped(
        self,
        assignment: AgentAssignment,
        plan: QuestionPlan,
        hyde_query: Any | None = None,
    ) -> AgentResult:
        started_at = time.perf_counter()
        local_errors: list[str] = []
        role = f"query_{assignment.agent_type}"
        client = self.llm_budget.client(role)
        query, filters, degraded = self._rewrite_query(assignment, plan)
        companies = clean_strings(filters.get("companies"))
        if not companies and filters.get("company"):
            companies = [str(filters["company"])]
        scoped_plan = replace(
            plan,
            question=query,
            companies=companies or plan.companies,
        )
        retrieval_query = (
            query
            if assignment.agent_type == "graph" or assignment.target_gap_key
            else self.engine.hyde_retrieval_query(query, hyde_query)
        )
        tools = AgentTools(
            self.engine,
            errors=local_errors,
            llm_options=self.llm_options,
            llm_client=client,
        )
        tool_calls: list[AgentToolCall] = []
        output: Any = None
        try:
            if assignment.agent_type == "graph":
                generated, prepare_call = tools.prepare_cypher(query, scoped_plan)
                records, query_call = tools.query_graph(generated, scoped_plan)
                tool_calls.extend([prepare_call, query_call])
                output = {"generated": generated, "records": records or []}
            elif assignment.agent_type == "rag":
                output, call = tools.search_rag(retrieval_query, scoped_plan)
                tool_calls.append(call)
                output = list(output or [])
                for company, targeted in ([] if assignment.target_gap_key else comparison_queries(plan, output)[:12]):
                    focused = replace(plan, question=targeted, answer_type='company_profile',
                                      companies=[company], expanded_topics=[])
                    hits, call = tools.search_rag(targeted, focused)
                    call.args.update(comparison_company=company, source='public_question_requirements')
                    tool_calls.append(call)
                    output = merge_rag_hits(output, list(hits or []))
                for company, targeted, facet in ([] if assignment.target_gap_key else rd_queries(plan, output)[:12]):
                    if not any(c['company'] == company and c['facet'] == facet for c in missing_rd_cells(plan, output)):
                        continue
                    focused = replace(plan, question=targeted, answer_type='company_profile', companies=[company],
                                      topics=[], expanded_topics=[], relations=[])
                    hits, call = tools.search_rag(targeted, focused)
                    call.args.update(rd_company=company, rd_facet=facet, source='public_question_rd_requirements')
                    tool_calls.append(call)
                    output = merge_rag_hits(output, list(hits or []))
            elif assignment.agent_type == "research":
                output, call = tools.search_research(retrieval_query, scoped_plan)
                tool_calls.append(call)
            elif assignment.agent_type == "semantic":
                output, call = tools.search_semantic(retrieval_query, scoped_plan)
                tool_calls.append(call)
            elif assignment.agent_type == "graphrag":
                call_started = time.perf_counter()
                from aika.retrieval_errors import retrieve
                output = retrieve("postgres_research", lambda: retrieve_graphrag(
                    question=retrieval_query,
                    plan=scoped_plan,
                    research_memory=getattr(self.engine, "research_memory", None),
                    max_subquestions=int(getattr(self.engine, "drift_max_subquestions", 6)),
                    global_top_k=int(getattr(self.engine, "global_dossier_top_k", 3)),
                    local_top_k=int(getattr(self.engine, "local_claim_top_k", 12)),
                    path_top_k=int(getattr(self.engine, "graph_path_top_k", 6)),
                ))
                tool_calls.append(
                    AgentToolCall(
                        tool="graphrag_retrieve",
                        args={"question": retrieval_query[:160], "answer_type": scoped_plan.answer_type,
                              "backend": "postgres_research", "retrieval_outcome": "success" if output.global_hits or output.local_hits else "empty"},
                        result_count=len(output.global_hits) + len(output.local_hits),
                        elapsed_ms=round((time.perf_counter() - call_started) * 1000, 2),
                    )
                )
            else:
                raise ValueError(f"unsupported query agent: {assignment.agent_type}")
        except Exception as exc:
            from aika.research_errors import propagate_persistence_control
            propagate_persistence_control(exc, self.llm_budget.research_runtime)
            local_errors.append(str(exc))
            from aika.retrieval_errors import RetrievalFailure
            if isinstance(exc, RetrievalFailure):
                tool_calls.append(AgentToolCall(tool="graphrag_retrieve", args={
                    "backend": exc.backend, "retrieval_outcome": exc.reason_code}, error=str(exc)))
        cutoff = self._effective_cutoff(plan)
        if cutoff is not None:
            from aika.as_of import filter_agent_output
            output, excluded = filter_agent_output(assignment.agent_type, output, cutoff)
            self._record_as_of_exclusions(excluded)
        error = "; ".join(error for error in local_errors if error)
        if self.llm_budget.research_runtime:
            # Provider exceptions can include endpoints, credentials or response bodies.
            error = "只读检索暂时失败" if error else ""
            tool_calls = [replace(call, error="工具执行暂时失败" if call.error else "") for call in tool_calls]
        return AgentResult(
            assignment=replace(assignment, query=query, filters=filters),
            status="error" if error and result_count(output) == 0 else "completed",
            output=output,
            tool_calls=tool_calls,
            elapsed_ms=round((time.perf_counter() - started_at) * 1000, 2),
            error=error,
            degraded=degraded or bool(error),
        )

    def _rewrite_query(
        self,
        assignment: AgentAssignment,
        plan: QuestionPlan,
    ) -> tuple[str, dict[str, Any], bool]:
        if assignment.target_gap_key:
            return assignment.query, dict(assignment.filters), False
        payload = self._safe_json(
            role=f"query_{assignment.agent_type}",
            system_prompt=(
                f"你是 {assignment.agent_type} 查询 Agent。"
                "只改写适合本数据源的检索查询和过滤条件，只输出严格 JSON，不回答问题。"
            ),
            user_prompt=json.dumps(
                {
                    "question": assignment.query,
                    "question_plan": plan.to_dict(),
                    "coverage_goals": assignment.coverage_goals,
                    "schema": {"query": "string", "filters": {"companies": ["string"]}},
                },
                ensure_ascii=False,
            ),
        )
        if isinstance(payload, dict):
            query = " ".join(str(payload.get("query") or "").split())[:600]
            filters = payload.get("filters")
            if query and isinstance(filters, dict):
                companies = clean_strings(filters.get("companies")) or clean_strings([filters.get("company")])
                if plan.companies and any(c not in plan.companies for c in companies):
                    return assignment.query, dict(assignment.filters), True
                return query, dict(filters), False
        self.llm_budget.note_fallback(f"query_{assignment.agent_type}", "invalid query rewrite payload")
        return assignment.query, dict(assignment.filters), True

    def _safe_json(self, *, role: str, system_prompt: str, user_prompt: str) -> dict[str, Any] | None:
        client = self.llm_budget.client(role)
        if client is None:
            return None
        kwargs = {
            "system_prompt": system_prompt,
            "user_prompt": user_prompt,
            "temperature": 0.0,
            **self.llm_options,
        }
        try:
            if hasattr(client, "chat_json"):
                payload = client.chat_json(**kwargs)
                return payload if isinstance(payload, dict) else None
            if hasattr(client, "chat_text"):
                return parse_json_object(str(client.chat_text(**kwargs)))
        except Exception as exc:
            from aika.research_errors import propagate_persistence_control
            propagate_persistence_control(exc, self.llm_budget.research_runtime)
            self.llm_budget.note_fallback(role, str(exc))
        return None


def validate_assignments(
    payload: Any,
    *,
    available: list[str],
    question: str,
    round_index: int,
    max_assignments: int,
) -> list[AgentAssignment]:
    if not isinstance(payload, dict) or not isinstance(payload.get("assignments"), list):
        return []
    output: list[AgentAssignment] = []
    seen: set[str] = set()
    for item in payload["assignments"]:
        if not isinstance(item, dict):
            continue
        agent_type = str(item.get("agent_type") or "").strip().casefold()
        if agent_type not in AGENT_TYPES or agent_type not in available or agent_type in seen:
            continue
        query = " ".join(str(item.get("query") or question).split())[:600]
        if not query:
            continue
        filters = item.get("filters")
        goals = clean_strings(item.get("coverage_goals"))
        output.append(
            AgentAssignment(
                assignment_id=f"r{round_index}-{agent_type}",
                agent_type=agent_type,
                query=query,
                filters=dict(filters) if isinstance(filters, dict) else {},
                coverage_goals=goals,
                round_index=round_index,
            )
        )
        seen.add(agent_type)
        if len(output) >= max_assignments:
            break
    return output


def merge_graphrag_results(
    existing: GraphRagResult | None,
    additions: list[GraphRagResult],
) -> GraphRagResult:
    results = ([existing] if existing is not None else []) + list(additions)
    latest = results[-1]
    global_hits = dedupe_hits([hit for result in results for hit in result.global_hits])
    local_hits = dedupe_hits([hit for result in results for hit in result.local_hits])
    subquestions = []
    seen_subquestions: set[str] = set()
    for result in results:
        for subquestion in result.subquestions:
            if subquestion.question in seen_subquestions:
                continue
            seen_subquestions.add(subquestion.question)
            subquestions.append(subquestion)
    return GraphRagResult(
        route=latest.route,
        subquestions=subquestions,
        global_hits=global_hits,
        local_hits=local_hits,
        paths=[],
        company_rankings=[],
        edges=[],
    )


def merge_review_coverage(
    deterministic: CoverageReport,
    llm_missing: list[str],
    plan: QuestionPlan,
) -> CoverageReport:
    missing = list(deterministic.missing)
    for coverage in llm_missing:
        if coverage not in missing:
            missing.append(coverage)
    if missing == deterministic.missing:
        return deterministic
    satisfied = [coverage for coverage in deterministic.required if coverage not in missing]
    gaps_by_coverage = {gap.coverage: gap for gap in deterministic.gaps}
    gaps = []
    for coverage in missing:
        gap = gaps_by_coverage.get(coverage)
        if gap is None:
            gap = EvidenceGap(
                coverage=coverage,
                reason=f"审核 Agent 判断 {coverage} 证据仍不充分。",
                query_suffix=query_suffix_for_coverage(coverage),
                companies=list(plan.companies) if coverage == "company_coverage" else [],
            )
        gaps.append(gap)
    if deterministic.retrieval_round >= deterministic.max_retrieval_rounds:
        status = "fail" if "metric_evidence" in missing else "warn"
        stop_reason = "max_retrieval_rounds_reached"
    else:
        status = "warn"
        stop_reason = "needs_supplement"
    return CoverageReport(
        status=status,
        required=list(deterministic.required),
        satisfied=satisfied,
        missing=missing,
        gaps=gaps,
        stop_reason=stop_reason,
        retrieval_round=deterministic.retrieval_round,
        max_retrieval_rounds=deterministic.max_retrieval_rounds,
    )


def validate_drafts(payload: Any, allowed_ids: set[str]) -> list[EvidenceCardDraft]:
    if not isinstance(payload, dict) or not isinstance(payload.get("cards"), list):
        return []
    drafts: list[EvidenceCardDraft] = []
    seen: set[str] = set()
    for item in payload["cards"]:
        if not isinstance(item, dict):
            continue
        ids = clean_ids(item.get("candidate_ids"), allowed_ids)
        if not ids or ids[0] in seen:
            continue
        seen.add(ids[0])
        drafts.append(
            EvidenceCardDraft(
                candidate_ids=ids,
                title=str(item.get("title") or ""),
                reason=str(item.get("reason") or ""),
            )
        )
    return drafts


def validate_conflicts(value: Any, allowed_ids: set[str]) -> list[dict[str, Any]]:
    if not isinstance(value, list):
        return []
    output: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        ids = clean_ids(item.get("candidate_ids"), allowed_ids)
        if len(ids) < 2:
            continue
        output.append({"candidate_ids": ids, "reason": shorten(str(item.get("reason") or ""), 240)})
    return output


def candidate_id(card: EvidenceCard) -> str:
    identity = "\x1f".join(card_identity(card))
    digest = hashlib.sha1(identity.encode("utf-8")).hexdigest()[:10].upper()
    return f"C{digest}"


def clean_ids(value: Any, allowed: set[str]) -> list[str]:
    return [item for item in clean_strings(value) if item in allowed]


def clean_strings(value: Any) -> list[str]:
    if isinstance(value, str):
        values = [value]
    elif isinstance(value, (list, tuple, set)):
        values = list(value)
    else:
        values = []
    output: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if text and text not in output:
            output.append(text)
    return output


def shorten(value: str, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 3)] + "..."


def result_count(result: Any) -> int:
    if result is None:
        return 0
    if isinstance(result, GraphRagResult):
        return len(result.global_hits) + len(result.local_hits) + len(result.paths)
    if isinstance(result, dict):
        if "records" in result:
            return len(result.get("records") or [])
        return len(result)
    if isinstance(result, (list, tuple, set)):
        return len(result)
    return 1
