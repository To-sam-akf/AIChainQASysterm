"""Task-owned bridge between the conversation store and the default graph.

Only identifiers and immutable JSON artifacts are persisted. Explicit graph
continuation rebuilds runtime dependencies from committed data, never threads.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
import json
import re
import threading
from uuid import uuid4

from aika.research_checkpoint import ResearchUpdates
from aika.research_context import ContextBudget, ContextBudgetExhausted, ModelTokenCounter, build_research_context, evidence_uid, evidence_record
from aika.research_plan import ArtifactBuffer, ResearchPlanSession, digest
from aika.research_operations import OperationBlocked
from aika.research_recovery import ACTIONS
from aika.research_state import (ArtifactEntry, BudgetLimits, ResearchState, SourceDependency,
                                 SAFE_CONFIG_KEYS, transition)


class SourceUnavailable(RuntimeError):
    reason_code = "source_unavailable"


class SourceDeleted(SourceUnavailable):
    reason_code = "source_deleted"


class ReportNotVerified(RuntimeError):
    reason_code = "report_unverified"

    def __init__(self, message, *, verification=None):
        super().__init__(message)
        self.verification = verification


from aika.research_errors import ResearchPersistenceError, persistence_boundary


def selected_artifacts(store, cid, source_task_id, artifact_ids, *, source_status=None):
    # No filesystem paths or cross-conversation lookup is accepted here.
    from aika.conversation_store import ConversationConflictError, ConversationNotFoundError
    checker = source_status or live_source_status
    parent = store.task(cid, source_task_id)
    if parent["status"] in {"pending", "running"}:
        raise ConversationConflictError("父任务仍在运行")
    from aika.research_state import readable_research
    state = readable_research(parent.get("research"))
    from aika.research_protocol import PUBLIC_ARTIFACT_TYPES
    if any(key not in state.manifest or state.manifest[key].type not in PUBLIC_ARTIFACT_TYPES for key in artifact_ids):
        raise ConversationNotFoundError("成果不存在或不可选择")
    chosen, ordered, visiting = set(), [], set()
    def visit(key):
        if key in chosen:
            return
        if key in visiting:
            raise ValueError("成果依赖成环")
        entry = state.manifest.get(key)
        if entry is None or not entry.available or entry.type == "graph_checkpoint":
            raise ConversationNotFoundError(key)
        visiting.add(key)
        for dependency in entry.artifact_dependencies:
            visit(dependency)
        try:
            data = store.read_research_artifact(cid, source_task_id, key, source_status=checker)
        except ConversationConflictError as exc:
            if "source_deleted" in str(exc):
                raise SourceDeleted("source_deleted") from None
            if "source_unavailable" in str(exc):
                raise SourceUnavailable("source_unavailable") from None
            raise
        for dependency in source_dependencies(data):
            if checker(dependency.model_dump()) != "valid":
                raise SourceUnavailable("source_unavailable")
        owner = next(item for item in state.plan.items if item.id == entry.plan_item_id)
        ordered.append({"artifact_id": key, "entry": entry, "payload": data, "company": owner.company})
        visiting.remove(key)
        chosen.add(key)
    for key in dict.fromkeys(artifact_ids):
        visit(key)
    return {"source_task_id": source_task_id, "selected_ids": list(dict.fromkeys(artifact_ids)),
            "artifacts": ordered, "citation_registry": state.citation_registry, "cutoff_date": state.cutoff_date}


def source_dependencies(payload):
    sources = {}
    def visit(value):
        if isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if str(value.get('source_id','')).startswith('dg_'):
                source=SourceDependency.model_validate(value)
                if not re.fullmatch(r'dg_[0-9a-f]{64}',source.source_id):
                    raise ValueError('invalid graph source identity')
                sources[(source.source_id,source.version)]=source
                return
            graph_dependency = value.get('graph_source_dependency')
            if graph_dependency is not None:
                graph_source = SourceDependency.model_validate(graph_dependency)
                if not re.fullmatch(r'dg_[0-9a-f]{64}', graph_source.source_id):
                    raise ValueError('invalid graph source identity')
                sources[(graph_source.source_id, graph_source.version)] = graph_source
                return
            ref = " ".join(str(value.get(key) or "") for key in ("semantic_ref_id", "chunk_id", "source", "source_title", "source_url", "report_id"))
            matches = list(re.finditer(r"knowledge:([0-9a-f]{32})(?::(\d+))?", ref))
            explicit_docs = {str(value.get(key) or "") for key in ("document_id", "source_id")}
            explicit_docs = {doc for doc in explicit_docs if re.fullmatch(r"[0-9a-f]{32}", doc)}
            explicit_version = str(value.get("version") or value.get("active_version") or "unknown")
            ref_docs = {match[1] for match in matches}
            pairs = {(match[1], match[2] or (explicit_version if match[1] in explicit_docs or len(ref_docs) == 1 else "unknown"))
                     for match in matches}
            pairs.update((doc, explicit_version) for doc in explicit_docs - ref_docs)
            for doc, version in sorted(pairs):
                passage = str(value.get("evidence_span") or value.get("evidence") or value.get("text") or value.get("raw_text") or "")
                saved_hash = str(value.get("content_hash") or "")
                if not passage and not re.fullmatch(r"[0-9a-f]{64}", saved_hash) and (doc, version) in sources:
                    saved_hash = sources[(doc, version)].content_hash
                source = SourceDependency(source_id=doc, version=version,
                    content_hash=saved_hash if re.fullmatch(r"[0-9a-f]{64}", saved_hash) else digest(passage))
                sources[(doc, version)] = source
            for item in value.values():
                visit(item)
    visit(payload)
    return list(sources.values())


_UNSET_STORE = object()


def live_source_status(source, *, retrieval_store=_UNSET_STORE):
    """Batch callers may inject another implementation; failures never mean valid."""
    source = source.model_dump() if hasattr(source, "model_dump") else source
    try:
        from aika.task_lifecycle import require_execution_active
        require_execution_active()
        from aika import api_deps
        # Source checks must not initialize KnowledgeBase.recover(), which writes
        # management state. Research recovery only reads the configured store.
        store = api_deps._cached_qa_engine().retrieval_store if retrieval_store is _UNSET_STORE else retrieval_store
        if store is None:
            return "unavailable"
        if str(source['source_id']).startswith('dg_'):
            from aika.dynamic_graph_sources import graph_source_status
            return graph_source_status(store, source)
        with store.pool.connection() as connection:
            document = connection.execute("SELECT active_version, deleted_at, status FROM knowledge_documents WHERE document_id=%s",
                                          (source["source_id"],)).fetchone()
        if document is None:
            return "deleted"
        if document.get("deleted_at") or document.get("status") == "deleted":
            return "deleted"
        if str(document.get("active_version")) != str(source["version"]):
            return "stale"
        return "valid"
    except Exception:
        return "unavailable"


class DurableArtifacts(ArtifactBuffer):
    def add(self, owner, kind, stage, payload, dependencies=()):
        if kind == "evidence":
            payload = {key: value for key, value in payload.items() if key != "provenance"}
        elif kind == "note":
            payload = dict(payload)
            inherited = [source.model_dump(mode="json") for ref in dependencies for source in self.manifest[ref].source_dependencies]
            payload.setdefault("statement", json.dumps(payload, ensure_ascii=False, sort_keys=True))
            payload.setdefault("evidence_refs", list(dict.fromkeys(self.manifest[ref].evidence_uid for ref in dependencies if self.manifest[ref].evidence_uid)))
            payload.setdefault("source_dependencies", inherited)
            payload.setdefault("as_of_date", "unknown")
            payload.setdefault("status", "unverified")
        key = super().add(owner, kind, stage, payload, dependencies)
        entry = self.manifest[key]
        data = self.objects[entry.content_hash]
        sources = {s.model_dump_json(): s for s in source_dependencies(data)}
        for ref in dependencies:
            for source in self.manifest[ref].source_dependencies:
                sources[source.model_dump_json()] = source
        uid = evidence_uid(data) if kind == "evidence" else None
        raw_hash = entry.content_hash if kind == "evidence" else None
        if kind == "evidence":
            data = {**data, "provenance": evidence_record(data, original_object=raw_hash)}
            entry = ArtifactEntry.model_validate({**entry.model_dump(), "content_hash": digest(data)})
            self.objects[entry.content_hash] = data
        self.manifest[key] = ArtifactEntry.model_validate({**entry.model_dump(),
            "source_dependencies": list(sources.values()), "evidence_uid": uid,
            "original_object_hash": raw_hash,
            "purpose": "coverage" if kind == "note" and data.get("type") == "coverage_selection_audit_note" else "summary" if kind == "note" and data.get("status") == "verified" else "original" if kind == "evidence" else None})
        return key


from aika.research_execution import ResearchExecution


class TaskResearchRuntime(ResearchExecution):
    def __init__(self, store, conversation_id, task_id, attempt_id, *, budget, source_status=live_source_status, counter=None):
        self.store, self.cid, self.tid, self.attempt_id = store, conversation_id, task_id, attempt_id
        self.budget, self.source_status = budget, source_status
        self.counter = counter or ModelTokenCounter("unknown")
        self.lock = threading.RLock()
        self.scope = ContextVar("research_scope_" + task_id, default=("plan", ()))
        self.operation_owner = ContextVar("research_owner_" + task_id, default="")
        self.active_generation = None
        self.generation_identity = ContextVar('research_generation_' + task_id, default=None)
        self.delivery_sink = None
        self.stream_received = {}
        self.expired_queries = set()
        from aika.research_operations import DurableOperationAdapter
        self.operations = DurableOperationAdapter(self)
        self.pending_events = []
        self.context_reads = []
        self.session = None
        self.import_bundle = None
        self.imported_cards = []
        self.fatal_error = None
        self._failure_lock = threading.RLock()
        self.context_error = None
        self.candidate_uids = {}
        self.selected_uids = None
        self.final_materials = None
        self.inline_uids = ContextVar("inline_evidence_" + task_id, default=frozenset())
        self.inline_cards = ContextVar("inline_cards_" + task_id, default=None)
        self.review_gaps = {}
        self.as_of_exclusions: list[dict] = []
        self._stage_base = None
        from aika.research_audit_store import StageAudits
        self.audits = StageAudits(self)

    @classmethod
    def initial(cls, store, cid, turn, engine):
        from aika.llm_client import OpenAICompatibleClient
        if isinstance(engine.llm_client, OpenAICompatibleClient) and getattr(engine, "research_context_budget", None) is None:
            raise ValueError("请显式配置 QA_RESEARCH_CONTEXT_WINDOW 及有效输出预留后启动研究")
        budget = getattr(engine, "research_context_budget", None) or ContextBudget(65536,
            max(4096, int(getattr(engine.llm_client, "max_tokens", 4096))), 1024, 4096)
        budget.available
        import os
        high_water = int(os.getenv("QA_SESSION_MEMORY_HIGH_TOKENS", str(budget.available)))
        low_water = int(os.getenv("QA_SESSION_MEMORY_LOW_TOKENS", str(high_water)))
        if not 0 < low_water <= high_water <= budget.available:
            raise ValueError("Invalid session memory watermarks")
        model_id = str(getattr(engine.llm_client, "model", None) or getattr(engine.llm_client, "model_id", "offline"))
        counter = getattr(engine, "research_token_counter", None) or ModelTokenCounter(model_id)
        if isinstance(counter, ModelTokenCounter):
            counter = counter.for_model(model_id)
        retry_limit = engine.multi_agent_max_llm_calls + engine.agent_max_steps * max(1, int(getattr(engine, "multi_agent_max_workers", 5)))
        stock = turn.get("investment_research") if isinstance(turn.get("investment_research"), dict) else None
        research_question = turn.get("research_question") or turn["question"]
        if stock:
            cutoff = stock.get("as_of")
        else:
            from aika.research_plan import requested_cutoff
            cutoff = requested_cutoff(research_question)
        state = ResearchState.initial(conversation_id=cid, task_id=turn["task_id"], question=research_question,
            model_id=model_id,
            effective_config={**{key: value for key, value in vars(engine).items() if key in SAFE_CONFIG_KEYS},
                              "agent_runner": "langgraph", "multi_agent_max_llm_calls": engine.multi_agent_max_llm_calls,
                              "session_context_version": 1, "answer_style_version": 1, "research_enabled": True,
                              "artifact_read_max_tokens": 4096, "artifact_read_total_tokens": 8192, "artifact_read_max_rounds": 4,
                              "memory_high_water_tokens": high_water, "memory_low_water_tokens": low_water,
                              "max_retrieval_rounds": engine.agent_max_steps, "max_retries": retry_limit,
                              "reserved_final_calls": 2,
                              "thinking_enabled": bool(turn["thinking_enabled"]), "reasoning_effort": turn["reasoning_effort"] or "",
                              "context_window": budget.window, "context_output_reserve": budget.output_reserve,
                              "context_overhead": budget.overhead, "context_margin": budget.safety_margin,
                              "context_count_mode": getattr(counter, "kind", "estimated"), "p5_workspace_enabled": True, "p7_execution_enabled": True, "verify_final_answer": True,
                              "selection_audit_version": 1, "final_selection_version": 1, "publication_contract_version": 1},
            budget_limits=BudgetLimits(max_calls=engine.multi_agent_max_llm_calls,
                                       max_retrieval_rounds=engine.agent_max_steps, max_retries=retry_limit, reserved_final_calls=2),
            selected_role=turn["lead_role_id"], cutoff_date=cutoff)
        turn["research"] = state.model_dump(mode="json")
        return cls(store, cid, turn["task_id"], state.attempt_id, budget=budget, counter=counter)

    @classmethod
    def from_checkpoint(cls, store, cid, tid, *, source_status=live_source_status, counter=None):
        """Rebuild task-local adapters only; never starts a worker or new budget."""
        state = ResearchState.model_validate(store.task(cid, tid)["research"])
        store.workspace.verify(state)
        config = state.effective_config
        required = ("context_window", "context_output_reserve", "context_overhead", "context_margin")
        if any(key not in config for key in required):
            from aika.research_operations import OperationBlocked
            raise OperationBlocked("config_incompatible", "检查点缺少冻结上下文配置")
        counter = counter or ModelTokenCounter(state.model_id)
        if isinstance(counter, ModelTokenCounter):
            counter = counter.for_model(state.model_id)
        if getattr(counter, "kind", "estimated") != config.get("context_count_mode", "estimated"):
            from aika.research_operations import OperationBlocked
            raise OperationBlocked("config_incompatible", "恢复需要与冻结配置一致的 token 计数器")
        return cls(store, cid, tid, state.attempt_id, source_status=source_status, counter=counter,
                   budget=ContextBudget(*(config[key] for key in required)))

    def state(self):
        return ResearchState.model_validate(self.store.task(self.cid, self.tid)["research"])

    def commit(self, updates=None, events=None):
        if self.fatal_error is not None:
            raise self.fatal_error
        try:
            return self.store.merge_research_transition(self.cid, self.tid, attempt_id=self.attempt_id,
                updates=updates or ResearchUpdates(), events=events or [])
        except Exception as exc:
            from aika.research_operations import ExecutionStopped
            from aika.conversation_store import InactiveAttemptError
            if isinstance(exc, ExecutionStopped):
                raise
            if isinstance(exc, InactiveAttemptError):
                raise ExecutionStopped('stale_attempt', '执行批次已失效，拒绝迟到提交') from exc
            if "budget_exhausted" in str(exc):
                from aika.research_operations import OperationBlocked
                raise OperationBlocked("budget_exhausted", "预算或答案预留不足，已保留已有成果") from None
            raise self.persistence_failed(exc) from exc

    def persistence_failed(self, error):
        from aika.research_errors import persistence_error
        failure = persistence_error(error)
        with self._failure_lock:
            if self.fatal_error is None or failure.kind == 'commit_unknown':
                self.fatal_error = failure
        self.store.observe_execution_failure(self.cid, self.tid, self.attempt_id,
                                             self.fatal_error.kind)
        return self.fatal_error

    def start(self):
        with self.lock:
            state = self.state()
            active = transition(state, "running", reason_code="running", public_message="研究进行中",
                                safe_next_action="等待任务完成")
            self.store.commit_research(self.cid, self.tid, active, attempt_id=self.attempt_id,
                                       expected_revision=state.revision)

    @contextmanager
    def using(self, stage, item_ids=()):
        token = self.scope.set((stage, tuple(item_ids)))
        try:
            yield
        finally:
            self.scope.reset(token)

    @contextmanager
    def query_scope(self, assignment):
        token = self.operation_owner.set(assignment.assignment_id)
        try:
            with self.using("query_wave", assignment.plan_item_ids):
                yield
        finally:
            self.operation_owner.reset(token)

    def prepare_query(self, assignment, plan, hyde_query=None):
        from aika.research_plan import plain
        payload = {"assignment": assignment.to_dict(), "plan": plan.to_dict(),
                   "hyde_query": plain(hyde_query)}
        return self.operations.prepare(kind="read", owner_id=assignment.assignment_id,
            node="query_wave", round_index=assignment.round_index, payload=payload,
            method=assignment.agent_type)

    def cached_query(self, assignment, plan, hyde_query=None):
        from aika.research_plan import plain, digest
        from aika.research_operations import operation_key
        payload = {"assignment": assignment.to_dict(), "plan": plan.to_dict(), "hyde_query": plain(hyde_query)}
        key = operation_key(self.tid,assignment.assignment_id,"query_wave",assignment.round_index,digest(payload),"read")
        for operation in self.state().budget.operations:
            if operation.operation_key == key and operation.status == "succeeded":
                return self.saved_query(operation)
        return None

    def saved_query(self, operation):
        from aika.research_results import decode_result
        from aika.research_operations import OperationBlocked
        from aika.agents.centralized import AgentResult
        receipt = self.state().assignment_receipts.get(operation.operation_id)
        if (receipt is None or receipt.status != "completed" or receipt.operation_key != operation.operation_key
                or receipt.query_hash != operation.input_hash or receipt.artifact_refs != operation.artifact_refs):
            raise OperationBlocked("checkpoint_invalid", "查询缺少合法的已提交 receipt")
        result = decode_result(self.operations.output(operation))
        if (not isinstance(result, AgentResult) or result.status != "completed"
                or result.assignment.assignment_id != receipt.assignment_id):
            raise OperationBlocked("checkpoint_invalid", "查询成果与 receipt 不一致")
        return result

    def complete_query(self, operation, assignment, result):
        from aika.research_state import AssignmentReceipt
        from aika.research_results import encode_result
        from aika.agents.centralized import result_count
        result = replace(result, error="只读检索暂时失败" if result.error else "",
            tool_calls=[replace(call, error="工具执行暂时失败" if call.error else "") for call in result.tool_calls])
        owners = assignment.plan_item_ids
        success = result.status == "completed"
        receipt = dict(receipt_id=operation.operation_id,
            assignment_id=assignment.assignment_id, attempt_id=self.attempt_id,
            plan_item_id=owners[0], plan_item_ids=owners, round_index=assignment.round_index,
            query_hash=operation.input_hash, operation_key=operation.operation_key,
            retry_index=operation.retry_index, status="completed" if success else "failed",
            artifact_refs=[], reason=None if success else "只读检索未完成",
            reason_code=None if success else "transient_error",
            safe_next_action="复用已保存查询成果" if success else "在剩余预算和超时范围内最多再试一次",
            result_kind="data" if result_count(result.output) else "no_results" if success else "error")
        if success:
            self.operations.succeed(operation, encode_result(result), receipt=receipt)
        else:
            if result.timed_out:
                with self.lock:
                    self.expired_queries.add(assignment.assignment_id)
                    for pending in self.state().budget.operations:
                        if pending.kind == "llm_call" and pending.owner_id == assignment.assignment_id and pending.status == "prepared":
                            self.operations.fail(pending, reason_code="operation_outcome_unknown", unknown=True)
            self.operations.fail(operation, reason_code="transient_error", receipt=AssignmentReceipt.model_validate(receipt))

    def prepare_generation(self, graph_state):
        """Return only a committed complete draft; streamed deltas are never input."""
        from aika.research_plan import plain
        current = self.state()
        report = next(item for item in current.plan.items if item.kind == "comparison")
        payload = {"question": graph_state.get("contextual_question") or graph_state.get("question"),
                   "plan": plain(graph_state.get("plan")),
                   "evidence": plain(graph_state.get("evidence_cards") or []),
                   "history": plain(graph_state.get("history") or []),
                   "citation_registry": current.citation_registry,
                   "config": current.config_fingerprint}
        operation = self.operations.prepare(kind="artifact", owner_id=report.id,
            node="generate_answer", round_index=current.round_index, payload=payload, method="draft")
        self._previous_generations = [o.operation_id for o in current.budget.operations
            if o.kind == 'artifact' and o.operation_key == operation.operation_key]
        self.active_generation = operation
        self.generation_identity.set(operation.operation_id)
        if operation.status == "succeeded":
            from aika.agent_tools import AgentToolCall
            saved = dict(self.operations.output(operation))
            if (not str(saved.get("answer") or "").strip() or any(d.get("error") or d.get("answer_chars") == 0 or d.get("finish_reason") in {"length", "content_filter"} for d in saved.get("generation_diagnostics", []))):
                raise OperationBlocked("checkpoint_invalid", "历史生成成果不完整，已保留证据供导出")
            self.audits.reuse_generation(operation.operation_id)
            saved["answer_call"] = AgentToolCall(**saved["answer_call"])
            return saved
        self.commit(events=[{"type": "draft_replaced", "generation_id": operation.operation_id,
                             "attempt_id": self.attempt_id}])
        return self._reuse_complete_stream(graph_state)

    def _reuse_complete_stream(self, graph):
        """Resume may switch transport. Rebuild the original stream request to
        prove an exact successful-operation match before decoding its output.
        """
        current = self.require_active()
        if not any(o.kind == 'llm_call' and o.node == 'generate_answer'
                   and o.method == 'stream_chat_messages' and o.status == 'succeeded'
                   for o in current.budget.operations):
            return None
        from aika.qa_generation import build_generation_request
        from aika.agents.roles import lead_question
        from aika.research_operations import operation_key, unpack_output
        from aika.research_plan import digest
        from aika.agent_tools import AgentToolCall
        cards = graph.get('evidence_cards') or []
        request = build_generation_request(str(graph.get('question') or ''),
            lead_question(str(graph.get('contextual_question') or '')), graph.get('history') or [],
            graph['plan'], [], cards, graph.get('llm_options') or {}, messages=True)
        request = self.prepare_call(request)
        stage, owners = self.scope.get()
        owner = self.operation_owner.get() or ('|'.join(sorted(owners)) or 'task')
        for generation in reversed(self._previous_generations):
            identity = {'request': {'args': [], 'kwargs': request}, 'role': 'answer',
                'method': 'stream_chat_messages', 'generation_id': generation}
            key = operation_key(self.tid, owner, stage, current.round_index, digest(identity), 'llm_call')
            saved = next((o for o in current.budget.operations
                          if o.operation_key == key and o.status == 'succeeded'), None)
            if saved is None:
                continue
            chunks = [unpack_output(p) for p in self.operations.output(saved)['chunks']]
            answer = ''.join(str(c.content or '') for c in chunks).strip()
            reasons = [getattr(c, 'finish_reason', '') for c in chunks]
            if not answer or not any(r in {'stop', '[DONE]'} for r in reasons) or any(r in {'length', 'content_filter'} for r in reasons):
                raise OperationBlocked('checkpoint_invalid', '已保存模型流缺少完整结束凭据')
            self.audits.context((), request, role='answer', method='stream_chat_messages')
            event = self.bind_event({'type': 'answer_delta', 'content': answer})
            if self.delivery_sink is not None:
                self.delivery_sink(event)
            else:
                self.event(event)
            return {'answer': answer, 'reasoning_content': ''.join(str(getattr(c, 'reasoning_content', '') or '') for c in chunks),
                'generation_diagnostics': [{'mode': 'stream', 'reused': True, 'elapsed_ms': 0,
                    'finish_reason': next(r for r in reversed(reasons) if r), 'answer_chars': len(answer)}],
                'refused_metric': False, 'answer_call': AgentToolCall(tool='generate_answer_stream',
                    args={'answer_type': graph['plan'].answer_type, 'evidence_cards': len(cards)}, result_count=1)}
        return None

    def bind_event(self, event):
        """Bind identity where a fragment is produced; never relabel old input."""
        from aika.research_operations import ExecutionStopped
        event = dict(event)
        if event.get('attempt_id', self.attempt_id) != self.attempt_id:
            raise ExecutionStopped('stale_attempt', '事件属于旧执行批次')
        event.setdefault('attempt_id', self.attempt_id)
        if event.get('type') == 'answer_delta' and self.active_generation is not None:
            generation = self.active_generation.operation_id
            if self.generation_identity.get() not in {None, generation}:
                raise ExecutionStopped('stale_attempt', '旧生成上下文已失效')
            if event.get('generation_id', generation) != generation:
                raise ExecutionStopped('stale_attempt', '事件属于旧 generation')
            event.setdefault('generation_id', generation)
        return event

    def observe_model_fragment(self, chunk):
        content = str(getattr(chunk, 'content', '') or '')
        if content:
            generation = self.generation_identity.get() or (self.active_generation.operation_id if self.active_generation else 'unknown')
            with self.lock:
                counts = self.stream_received.setdefault(generation, {'fragments': 0, 'characters': 0})
                counts['fragments'] += 1
                counts['characters'] += len(content)

    def stream_observation(self):
        import copy
        with self.lock:
            return copy.deepcopy(self.stream_received)

    def flush_delivery(self):
        if self.delivery_sink is not None:
            self.delivery_sink.flush()

    def event(self, event):
        with self.lock:
            current = self.require_active()
            stage, _ = self.scope.get()
            if stage == "plan" and current.next_node == "publish":
                stage = "verify_answer"
            event = self.bind_event(event)
            if event.get("type") == "role_event":
                event["stage"] = stage
                if stage == "query_wave":
                    event["assignment_id"] = event["step_id"]
                if event.get("status") in {"completed", "degraded", "skipped"}:
                    self.pending_events.append(event)
                    return
            return self.commit(events=[event])

    def flush_events(self, stage):
        with self.lock:
            events = [event for event in self.pending_events if event["stage"] == stage]
            if events:
                try:
                    self.commit(events=events)
                except Exception:
                    self.store.observe_execution_failure(self.cid, self.tid, self.attempt_id,
                        self.fatal_error.kind if self.fatal_error else 'stale_attempt', pending_events=len(events))
                    raise
                self.pending_events = [event for event in self.pending_events if event["stage"] != stage]

    def record_as_of_exclusions(self, records):
        if not records:
            return
        from aika.as_of import unique_exclusions
        self.as_of_exclusions = unique_exclusions([*self.as_of_exclusions, *records])

    def investment_header(self):
        """Deterministic frozen task parameters for the report opening."""
        turn = self.store.task(self.cid, self.tid)
        stock = turn.get("investment_research")
        if not isinstance(stock, dict):
            return ""
        from aika.stock_entry import research_header
        return research_header(stock)

    def save_plan(self, session):
        if self._stage_base is not None:
            return
        with self.lock:
            current = self.state()
            additions = {key: entry for key, entry in session.artifacts.manifest.items() if key not in current.manifest}
            for entry in additions.values():
                if entry.original_object_hash:
                    self.store.save_research_object(self.cid, self.tid, attempt_id=self.attempt_id,
                                                   value=session.artifacts.objects[entry.original_object_hash])
                self.store.save_research_object(self.cid, self.tid, attempt_id=self.attempt_id,
                                               value=session.artifacts.objects[entry.content_hash])
            changes = {"plan": session.plan.model_dump(mode="json")}
            if not current.plan.items:
                changes.update(companies=list(session.question_plan.companies),
                               cutoff_date=session.cutoff)
            self.commit(ResearchUpdates(base_plan_revision=current.plan.plan_revision, research=changes,
                manifest_additions=additions,
                evidence_uids=list(dict.fromkeys(e.evidence_uid for e in additions.values() if e.evidence_uid))))

    def attach(self, plan, task_plan):
        session = ResearchPlanSession(plan, task_plan, artifacts=DurableArtifacts(), on_revision=self.save_plan)
        frozen_cutoff = self.state().cutoff_date
        if frozen_cutoff is not None:
            session.cutoff = frozen_cutoff
        # A report owner is required for single-company and theme research too.
        if not any(item.kind == "comparison" for item in session.plan.items):
            from aika.research_state import PlanItem, ResearchPlan
            report = PlanItem(id="report", kind="comparison", company=None, dimension=None,
                goal="生成有引用和明确限制的报告", dependencies=[i.id for i in session.plan.items],
                dependency_policy="results_with_gaps", created_revision=1,
                reason="等待研究成果和明确缺口",
                completion_criteria=[{"id": "verified-report", "description": "报告通过核验"}])
            data = session.plan.model_dump(mode="json")
            data["items"].append(report.model_dump(mode="json"))
            data["change_log"][0]["item_ids"].append(report.id)
            session.plan = ResearchPlan.model_validate(data)
        self.session = session
        if self.import_bundle and not session.cutoff:
            session.cutoff = self.import_bundle["cutoff_date"]
        if session.cutoff is not None:
            from aika.as_of import cutoff_within
            for bundle in ([self.import_bundle] if self.import_bundle else getattr(self, "session_import_bundles", [])):
                if not cutoff_within(bundle.get("cutoff_date"), session.cutoff):
                    self.record_as_of_exclusions([{"stage": "import", "reason_code": "old_result_cutoff",
                        "source_task_id": bundle.get("source_task_id"),
                        "cutoff_date": bundle.get("cutoff_date") or "unknown"}])
        self.save_plan(session)
        for bundle in ([self.import_bundle] if self.import_bundle else getattr(self, "session_import_bundles", [])):
            from aika.professional_qa import EvidenceCard
            from aika.as_of import item_eligible, exclusion as cutoff_exclusion, cutoff_within
            copied = {}
            skipped = set()
            bundle_safe = cutoff_within(bundle.get("cutoff_date"), session.cutoff)
            for imported in bundle["artifacts"]:
                old_entry, payload = imported["entry"], imported["payload"]
                inherited_sources = source_dependencies(payload)
                kind = old_entry.type
                if kind == "evidence":
                    if payload.get("kind") == "claim" and payload.get("evidence_span"):
                        payload = {**payload, "evidence": payload["evidence_span"]}
                    elif payload.get("kind") not in {"rag", "graph"}:
                        kind = "note"
                        payload = {"statement": str(payload.get("evidence") or ""), "evidence_refs": [],
                                   "source_dependencies": [], "as_of_date": "unknown", "status": "hypothesis"}
                    if session.cutoff is not None:
                        allowed, reason = item_eligible(payload, session.cutoff)
                        if not allowed:
                            skipped.add(imported["artifact_id"])
                            self.record_as_of_exclusions([cutoff_exclusion(payload, reason, stage="import")])
                            continue
                elif session.cutoff is not None:
                    if not bundle_safe:
                        skipped.add(imported["artifact_id"])
                        self.record_as_of_exclusions([cutoff_exclusion(payload, "old_result_cutoff", stage="import")])
                        continue
                    if any(ref not in copied for ref in old_entry.artifact_dependencies):
                        skipped.add(imported["artifact_id"])
                        self.record_as_of_exclusions([cutoff_exclusion(payload, "dependency_excluded", stage="import")])
                        continue
                owner = next((i for i in session.plan.items if i.company == imported["company"] and i.kind != "comparison"),
                             next(i for i in session.plan.items if i.kind == "comparison"))
                if isinstance(payload, dict) and kind == "note":
                    payload = {**payload, "status": "unverified", "import_requires_reverification": True}
                previous_entries = dict(session.artifacts.manifest)
                key = session.artifacts.add(owner.id, kind, "plan", payload,
                    [copied[ref] for ref in old_entry.artifact_dependencies if ref in copied])
                imported_entry = ArtifactEntry.model_validate({**session.artifacts.manifest[key].model_dump(),
                    "origin_task_id": bundle["source_task_id"], "origin_artifact_id": imported["artifact_id"],
                    "source_dependencies": list({s.model_dump_json(): s for s in
                        [*session.artifacts.manifest[key].source_dependencies, *old_entry.source_dependencies, *inherited_sources]}.values())})
                previous = previous_entries.get(key)
                if previous is not None and previous.origin_task_id:
                    if {s.model_dump_json() for s in previous.source_dependencies} != {s.model_dump_json() for s in imported_entry.source_dependencies}:
                        raise SourceUnavailable("相同成果的来源依赖冲突，不能覆盖已提交血缘")
                    # One representative stays immutable; the multi-parent
                    # authority is import_provenance.artifact_mapping below.
                    imported_entry = previous
                session.artifacts.manifest[key] = imported_entry
                copied[imported["artifact_id"]] = key
                if kind == "evidence":
                    self.imported_cards.append(EvidenceCard(**{"citation_id": "", **{key: value for key, value in payload.items()
                        if key in EvidenceCard.__dataclass_fields__}}))
            if skipped:
                bundle["_cutoff_skipped"] = True
                if getattr(self, "session_read_pages", None) is not None:
                    self.session_read_pages = [page for page in self.session_read_pages
                                               if page.get("task_id") != bundle["source_task_id"]]
            self.save_artifacts()
            registry = self.state().citation_registry
            provenance = [{
                "source_task_id": bundle["source_task_id"],
                "selected_ids": bundle["selected_ids"], "artifact_mapping": copied,
                "original_citations": bundle["citation_registry"],
                "local_citations": registry, "cutoff_date": bundle["cutoff_date"]}]
            if self._stage_base is not None:
                self._pending_import_provenance = [*(getattr(self, "_pending_import_provenance", None) or []), *provenance]
            else:
                self.commit(ResearchUpdates(research={"import_provenance": [*self.state().import_provenance, *provenance]}))
        for page in getattr(self, "session_read_pages", []):
            # Old citation labels are scoped to their source task; they must
            # never collide with this task's independently assigned E numbers.
            page = json.loads(json.dumps(page))
            for section in page["sections"]:
                section["text"] = re.sub(r"\[(E\d+)\]", lambda m: "[" + page["task_id"] + ":" + m[1] + "]", section["text"])
            owner = next(i for i in session.plan.items if i.kind == "comparison")
            session.artifacts.add(owner.id, "note", "plan", {
                "status": "unverified", "import_requires_reverification": True,
                "source_task_id": page["task_id"], "artifact_read": page,
                "read_cycle": getattr(self, "session_read_diagnostics", {})}, [])
        if getattr(self, "session_read_pages", []):
            self.save_artifacts()
        return session

    def finish_stage(self, stage, state):
        if stage == "generate_answer":
            self.flush_delivery()
        with self.lock:
            if self.fatal_error:
                raise self.fatal_error
            if self.context_error:
                raise self.context_error
            current = self.state()
            session = state.get("research_session")
            if stage == "review":
                self.audits.review(state)
            elif stage == "summarize":
                self.audits.selection(state)
            if stage == "generate_answer":
                if self.audits.enabled:
                    context_note = self.audits._previous("context")
                    if context_note is None or context_note["request"]["generation_id"] != self.active_generation.operation_id:
                        self.audits.context((), {}, method="deterministic")
                    self.audits.require("context")
                operation = self.active_generation
                if operation is not None and operation.status != "succeeded":
                    from dataclasses import asdict
                    payload = {key: state.get(key) for key in ("answer", "reasoning_content",
                        "generation_diagnostics", "refused_metric")}
                    payload["answer_call"] = asdict(state["answer_call"])
                    payload["generation_id"] = operation.operation_id
                    self.active_generation = self.operations.succeed(operation, payload)
                owner = next(i for i in session.plan.items if i.kind == "comparison")
                dependencies = [key for key, entry in session.artifacts.manifest.items()
                                if entry.type in {"evidence", "gap"}]
                session.artifacts.add(owner.id, "draft", stage,
                    {"answer": state.get("answer", ""), "status": "unverified",
                     "generation_id": self.active_generation.operation_id if self.active_generation else None}, dependencies)
                self.save_artifacts()
            next_node = {"plan": "dispatch", "dispatch": "query_wave", "query_wave": "graphrag_join",
                "graphrag_join": "review", "review": "dispatch" if state.get("planned_assignments") else "summarize",
                "summarize": "generate_answer", "generate_answer": "verify_answer", "verify_answer": "publish"}[stage]
            self.checkpoint_stage(stage, state, next_node)
            if (stage == "summarize" and current.effective_config.get("final_selection_version") == 1
                    and not state.get("evidence_cards")):
                resource_gap = next((gap for gap in state.get("summary_metadata", {}).get("selection_gaps", [])
                                     if gap.get("code") in {"card_budget_exceeded", "context_budget_exceeded"}), None)
                if resource_gap:
                    # The selection audit is now committed. Stop before the
                    # no-evidence generation branch can falsely describe an
                    # existing qualified passage as absent from the library.
                    raise ContextBudgetExhausted("最终选证预算不足；合格材料与资源缺口已保存", {
                        **(resource_gap.get("constraint") or {}), "selection_audit_ref": self.audits.refs["final_selection"]})
                if any(gap.get("code") == "selection_omitted" and gap.get("candidate_ids")
                       for gap in state.get("summary_metadata", {}).get("selection_gaps", [])):
                    raise ReportNotVerified("本地选证尚未解决；合格材料与选证缺口已保存")

    def original_cards(self, cards, owner_ids):
        """Persist originals before any model selection or title rewriting."""
        session = self.session
        for card in cards:
            for candidate_id in card.candidate_ids or []:
                self.candidate_uids[candidate_id] = evidence_uid(card.to_dict())
            if any(self.source_status(source) != "valid" for source in source_dependencies(card.to_dict())):
                raise SourceUnavailable("source_unavailable")
            for owner in owner_ids:
                session.artifacts.add(owner, "evidence", "review", card.to_dict())
        self.save_artifacts()

    def canonical_entries(self, entries):
        output = []
        for card, agent in entries:
            original = card
            if card.kind == "claim" and card.evidence_span:
                card = replace(card, evidence=card.evidence_span)
            eligible = (card.kind in {"rag", "graph"} or card.kind == "claim" and bool(card.evidence_span))
            eligible = eligible and bool(card.evidence.strip()) and bool(card.source or card.source_title or card.source_url or card.semantic_ref_id or card.claim_id)
            if eligible:
                output.append((card, agent))
            else:
                owner = next((item.id for item in self.session.plan.items
                              if item.kind != "comparison" and (item.company is None or item.company == card.company)), None)
                if owner:
                    self.session.artifacts.add(owner, "note", "graphrag_join", {
                        "statement": original.evidence, "evidence_refs": [],
                        "source_dependencies": [s.model_dump(mode="json") for s in source_dependencies(original.to_dict())],
                        "as_of_date": original.as_of_date or "unknown", "status": "hypothesis",
                        "reason": "派生摘要或缺少原文定位，不能作为证据"})
                    self.session.artifacts.add(owner, "gap", "graphrag_join",
                        {"reason": "派生陈述缺少可核验的原文，需要补检", "company": card.company})
        self.save_artifacts()
        return output

    def record_conflicts(self, conflicts, candidates):
        if not conflicts:
            return
        by_id = {candidate.candidate_id: candidate.card for candidate in candidates}
        for conflict in conflicts:
            cards = [by_id[key] for key in conflict.get("candidate_ids", []) if key in by_id]
            uids = {evidence_uid(card.to_dict()) for card in cards}
            for item in self.session.plan.items:
                if item.kind not in {"company", "research"} or not any(item.company is None or card.company == item.company for card in cards):
                    continue
                refs = [key for key, entry in self.session.artifacts.manifest.items() if entry.evidence_uid in uids]
                reason = str(conflict.get("reason") or "来源存在冲突，尚未解决")
                self.session.artifacts.add(item.id, "note", "review", {"statement": reason,
                    "status": "conflict", "conflict_conditions": conflict}, refs)
                gap = self.session.artifacts.add(item.id, "gap", "review", {"reason": "来源冲突：" + reason,
                    "conflict_conditions": conflict}, refs)
                self.review_gaps.setdefault(item.id, []).append(gap)
        self.save_artifacts()

    def save_artifacts(self):
        current = self.state()
        if self._stage_base is not None and any(entry.plan_item_id not in {i.id for i in current.plan.items}
                for entry in self.session.artifacts.manifest.values() if entry.type != "graph_checkpoint"):
            return
        additions = {key: entry for key, entry in self.session.artifacts.manifest.items() if key not in current.manifest}
        for entry in additions.values():
            if entry.original_object_hash:
                self.store.save_research_object(self.cid, self.tid, attempt_id=self.attempt_id,
                                               value=self.session.artifacts.objects[entry.original_object_hash])
            self.store.save_research_object(self.cid, self.tid, attempt_id=self.attempt_id,
                                           value=self.session.artifacts.objects[entry.content_hash])
        if additions:
            self.commit(ResearchUpdates(manifest_additions=additions,
                evidence_uids=list(dict.fromkeys(e.evidence_uid for e in additions.values() if e.evidence_uid))))

    def citations(self, cards):
        from aika.professional_qa import assign_citation_ids
        return assign_citation_ids(cards, self.state().citation_registry)

    def rehydrate(self, cards):
        from aika.professional_qa import EvidenceCard
        originals = []
        for card in cards:
            try:
                data = self.store.read_research_evidence(self.cid, self.tid, evidence_uid(card.to_dict()), source_status=self.source_status)
            except ValueError as exc:
                if "source_deleted" in str(exc):
                    raise SourceDeleted("source_deleted") from None
                if "source_unavailable" in str(exc):
                    raise SourceUnavailable("source_unavailable") from None
                raise
            originals.append(EvidenceCard(**{"citation_id": "", **{key: value for key, value in data.items()
                if key in EvidenceCard.__dataclass_fields__}}))
        return self.citations(originals)

    def _final_records(self, candidate_refs, context_refs):
        """Read a source-checked snapshot once per planning/request boundary."""
        records, artifacts = {}, []
        state = self.state()
        for uid, key in candidate_refs.items():
            original = self.store.read_research_artifact(self.cid, self.tid, key, source_status=self.source_status)
            if state.manifest[key].evidence_uid != uid or evidence_uid(original) != uid:
                raise ResearchPersistenceError("最终材料与已有证据身份不一致")
            original = {**original, "citation_id": next(c for c, value in state.citation_registry.items() if value == uid)}
            records[uid] = {"original": original, "summaries": {}}
        for key in context_refs:
            entry = state.manifest[key]
            data = self.store.read_research_artifact(self.cid, self.tid, key, source_status=self.source_status)
            obj = {"artifact_id": key, "type": entry.type, "content": data}
            if entry.type == "note":
                refs = data.get("evidence_refs") or []
                if len(refs) == 1 and refs[0] in records:
                    records[refs[0]]["summaries"][key] = obj
            else:
                artifacts.append(obj)
        return records, artifacts

    def select_final_materials(self, graph, initial, metadata):
        """Plan final cards and representations before selection checkpointing."""
        from aika.agents.roles import lead_question
        from aika.qa_generation import build_generation_request
        from aika.research_context import pack_final_request, supported_summary
        from aika.research_selection import select_final_evidence
        from aika.research_plan import requested_cells
        from aika.comparison_evidence import matrix as comparison_matrix
        from aika.rd_evidence import matrix as rd_matrix
        state = self.require_active()
        note = self.audits._previous("review")
        reviewed = note["audit"]["review"]
        eligible = set(reviewed["accepted_ids"]) - set(reviewed["rejected_ids"]) - {
            cid for conflict in reviewed["conflicts"] for cid in conflict["candidate_ids"]}
        refs = {self.candidate_uids[cid]: key for cid, key in note["bindings"]["candidates"].items() if cid in eligible}
        active_gaps = {key for item in self.session.plan.items for key in item.gap_refs}
        active_gaps.update(key for values in self.review_gaps.values() for key in values)
        context_refs = sorted(key for key, entry in state.manifest.items() if
            key in active_gaps or entry.type == "question" or entry.purpose == "summary")
        records, artifacts = self._final_records(refs, context_refs)
        cells = requested_cells(graph["plan"], graph["task_plan"])
        registry = {uid: cid for cid, uid in state.citation_registry.items()}
        pool = []
        for candidate in graph["candidates"]:
            if candidate.candidate_id in eligible:
                uid = self.candidate_uids[candidate.candidate_id]
                pool.append(replace(candidate.card, citation_id=registry[uid],
                    candidate_ids=[candidate.candidate_id], retrieval_agent=candidate.retrieval_agent))
        # Only existing single-source, validated summaries that retain every
        # original supported cell are eligible for the compression pass.
        summary_options = {}
        for uid, record in records.items():
            for key, obj in record["summaries"].items():
                data = obj["content"]
                if supported_summary(data, record["original"], uid, cells, graph["plan"], self.session.cutoff):
                    summary_options.setdefault(uid, []).append(key)
        from datetime import datetime
        generation_date = datetime.now().date().isoformat()
        synchronous_messages = bool(graph.get("history") and hasattr(graph["llm_client"], "chat_messages"))
        forms = {synchronous_messages}
        if graph.get("streaming") and hasattr(graph["llm_client"], "stream_chat_messages"):
            forms.add(True)
        variants = {}
        def assemble(cards, representations, messages):
            kwargs = build_generation_request(str(graph.get("question") or ""),
                lead_question(str(graph.get("contextual_question") or "")), graph.get("history") or [],
                graph["plan"], [], cards, graph["llm_options"], messages=messages, current_date=generation_date)
            kwargs = self._pin_session_memory(kwargs)
            return pack_final_request(kwargs, records=records, representations=representations,
                artifacts=artifacts, cells=cells, plan=graph["plan"], cutoff=self.session.cutoff,
                budget=self.budget, count=self.counter, goal=state.research_goal)
        def measure(cards):
            selected = [evidence_uid(card.to_dict()) for card in cards]
            representations = {}
            def maximum(reps):
                return max((assemble(cards, reps, form)[1] for form in sorted(forms)), key=lambda d: d["count"])
            diagnostic = maximum(representations)
            if diagnostic["count"] > diagnostic["available"]:
                for uid in sorted(selected):
                    for key in sorted(summary_options.get(uid, [])):
                        trial = {**representations, uid: key}
                        compressed = maximum(trial)
                        if compressed["count"] < diagnostic["count"]:
                            representations, diagnostic = trial, compressed
            variants[tuple(sorted(selected))] = representations
            return diagnostic
        selected = select_final_evidence(pool, initial, cells, graph["plan"], self.session.cutoff,
            int(state.effective_config.get("evidence_top_n", 6)), measure=measure)
        uids = sorted(evidence_uid(card.to_dict()) for card in selected.cards)
        representations = variants.get(tuple(uids), {})
        _, diagnostic = max((assemble(selected.cards, representations, form) for form in sorted(forms)),
                            key=lambda row: row[1]["count"])
        self.final_materials = {"version": 1, "candidate_refs": {uid: refs[uid] for uid in uids},
            "context_refs": context_refs, "representations": representations,
            "generation_date": generation_date,
            "request_digests": {"messages" if form else "text": assemble(selected.cards, representations, form)[1]["request_digest"]
                                for form in (False, True)},
            "request_digest": diagnostic["request_digest"], "request_count": diagnostic["count"],
            "count_kind": diagnostic["count_kind"]}
        metadata = {**metadata, "selection_trace": [*metadata["selection_trace"], *selected.trace,
            {"reason": "卡片与完整请求 token 联合复核", "cards": [
                {"candidate_ids": list(card.candidate_ids or [])} for card in selected.cards]}],
            "selection_gaps": selected.gaps, "final_selection": selected.diagnostics,
            "comparison_matrix": comparison_matrix(graph["plan"], selected.cards),
            "rd_matrix": rd_matrix(graph["plan"], selected.cards)}
        self.context_reads.append({"stage": "summarize", "preflight": True, **diagnostic})
        return selected.cards, metadata

    def _prepare_final_call(self, kwargs):
        from aika.research_context import pack_final_request
        from aika.research_plan import requested_cells
        if self.final_materials is None:
            raise ResearchPersistenceError("最终请求缺少已提交的选证计划")
        materials = self.final_materials
        # A resumed generation can choose the synchronous transport and cross a
        # date boundary. Both transports were measured before checkpointing;
        # freeze only the known system template, never arbitrary caller text.
        from aika.qa_generation import answer_system_prompt
        kwargs = json.loads(json.dumps(kwargs))
        if kwargs.get("system_prompt") == answer_system_prompt():
            kwargs["system_prompt"] = answer_system_prompt(materials["generation_date"])
        for message in kwargs.get("messages", []):
            if message.get("role") == "system" and message.get("content") == answer_system_prompt():
                message["content"] = answer_system_prompt(materials["generation_date"])
        kwargs = self._pin_session_memory(kwargs)
        records, artifacts = self._final_records(materials["candidate_refs"], materials["context_refs"])
        self.context_input_revision = self.state().revision
        packed, diagnostics = pack_final_request(kwargs, records=records,
            representations=materials["representations"], artifacts=artifacts,
            cells=requested_cells(self.session.question_plan, self.session.task_plan),
            plan=self.session.question_plan, cutoff=self.session.cutoff, budget=self.budget,
            count=self.counter, goal=self.state().research_goal)
        if diagnostics["count"] > self.budget.available:
            raise ContextBudgetExhausted("最终请求超过冻结上下文预算", diagnostics)
        form = "messages" if "messages" in kwargs else "text"
        if diagnostics["request_digest"] != materials["request_digests"].get(form):
            raise ResearchPersistenceError("实际生成请求与已提交选证计划不一致")
        self.context_reads.append({"stage": "generate_answer", **diagnostics})
        return packed

    def context(self, budget=None):
        stage, ids = self.scope.get()
        state = self.state()
        self.context_input_revision = state.revision
        if not ids and self.session:
            ids = tuple(i.id for i in state.plan.items if i.kind != "supplement")
        summaries = {entry.plan_item_id for entry in state.manifest.values() if entry.purpose == "summary"}
        active_gaps = {key for item in state.plan.items for key in item.gap_refs}
        active_gaps.update(key for refs in self.review_gaps.values() for key in refs)
        roots = {key: entry for key, entry in state.manifest.items() if
                 (entry.plan_item_id not in summaries and entry.type == "evidence")
                 or entry.purpose == "summary" or entry.type == "question"
                 or (entry.type == "gap" and key in active_gaps)}
        if stage in {"generate_answer", "verify_answer"} and self.selected_uids is not None:
            roots = {key: entry for key, entry in roots.items()
                     if entry.type != "evidence" or entry.evidence_uid in self.selected_uids}
        # Keep dependencies in the manifest but prevent them from being chosen as
        # independent roots when a structured summary is available.
        view = {}
        for key, entry in state.manifest.items():
            if key in state.invalidated_artifacts or entry.type == "graph_checkpoint":
                continue
            data = entry.model_dump(mode="json")
            if key not in roots:
                data["plan_item_id"] = "__dependency_only__"
            view[key] = data
        projected_summaries = []
        def read_context(key):
            data = self.store.read_research_artifact(self.cid, self.tid, key, source_status=self.source_status)
            entry = state.manifest[key]
            if entry.type == "evidence":
                fields = {name: value for name, value in data.items() if value not in (None, "", []) and name not in
                          {"semantic_score", "reason", "candidate_ids", "retrieval_agent", "citation_id"}}
                fields["evidence_uid"] = entry.evidence_uid
                fields["citation_id"] = next((c for c, uid in state.citation_registry.items() if uid == entry.evidence_uid), "unknown")
                provenance = fields.get("provenance")
                if isinstance(provenance, dict):
                    # Keep every distinct locator/hash, while avoiding a second
                    # copy of fields already present verbatim on this evidence.
                    fields["provenance"] = {name: value for name, value in provenance.items()
                        if name not in fields or fields[name] != value}
                if entry.evidence_uid in self.inline_uids.get():
                    inline = (self.inline_cards.get() or {}).get(entry.evidence_uid, {})
                    duplicated = [name for name, value in fields.items()
                                  if name not in {"evidence_uid", "citation_id", "provenance"}
                                  and name in inline and inline[name] == value]
                    for name in duplicated:
                        fields.pop(name)
                    fields.pop("evidence", None)
                    fields.pop("evidence_span", None)
                    if duplicated:
                        fields["fields_supplied_in_current_request"] = duplicated
                    fields["passage_location"] = "supplied_in_current_request"
                elif stage in {"generate_answer", "verify_answer"} and self.selected_uids is not None and entry.evidence_uid not in self.selected_uids:
                    # Dependency closure can include rejected/conflicting source
                    # passages. Keep their identity for tracing, but the final
                    # answer may only assert facts from selected evidence.
                    fields.pop("evidence", None)
                    fields.pop("evidence_span", None)
                    fields["passage_location"] = "unselected_provenance_only_not_for_answer_claims"
                return fields
            if entry.type == "note" and entry.purpose == "summary" and isinstance(data, dict):
                refs = data.get("evidence_refs")
                scope = data.get("source_scope")
                if (isinstance(refs, list) and refs and all(isinstance(ref, str) for ref in refs)
                        and set(refs).issubset(self.inline_uids.get()) and isinstance(scope, list)
                        and {item.get("evidence_uid") for item in scope if isinstance(item, dict)} == set(refs)):
                    # These extractive notes repeat passages supplied in full in
                    # this very request. Keep provenance, validation and gaps;
                    # point to the originals instead of sending their text twice.
                    data = {name: value for name, value in data.items() if name != "statement"}
                    data["passage_location"] = "supplied_in_current_request"
                    projected_summaries.append(key)
                    return data
            return data
        result = build_research_context(list(ids), view, budget or self.budget, goal=state.research_goal,
            read=read_context,
            source_status=self.source_status, count=self.counter, count_kind=getattr(self.counter, "kind", "estimated"))
        if projected_summaries:
            result["diagnostics"]["projected_summary_ids"] = sorted(set(projected_summaries))
            result["diagnostics"]["reductions"].append("deduplicate_inline_summary")
        self.context_reads.append({"stage": stage, **result["diagnostics"]})
        if not state.plan.items and self.import_bundle:
            selected = []
            for imported in self.import_bundle["artifacts"]:
                for source in imported["entry"].source_dependencies:
                    if self.source_status(source) != "valid":
                        raise SourceUnavailable("source_unavailable")
                if imported["entry"].type == "evidence":
                    data = {key: value for key, value in imported["payload"].items() if key != "citation_id"}
                    if data.get("kind") not in {"rag", "graph"} and not (data.get("kind") == "claim" and data.get("evidence_span")):
                        continue
                    if state.cutoff_date is not None:
                        from aika.as_of import item_eligible, exclusion as cutoff_exclusion
                        allowed, reason = item_eligible(data, state.cutoff_date)
                        if not allowed:
                            self.record_as_of_exclusions([cutoff_exclusion(data, reason, stage="import")])
                            continue
                    if data.get("kind") == "claim":
                        data["evidence"] = data["evidence_span"]
                    data["evidence_uid"] = imported["entry"].evidence_uid
                    data["origin_citation"] = {"task_id": self.import_bundle["source_task_id"],
                        "citation_ids": [c for c, uid in self.import_bundle["citation_registry"].items() if uid == imported["entry"].evidence_uid]}
                    selected.append(data)
            result["context"]["selected_import_evidence"] = selected
            result["context"]["inherited_cutoff_date"] = self.import_bundle["cutoff_date"]
        return result["context"]

    def begin_stage(self, stage, graph_state=None):
        self.require_active()
        self._stage_base = self.state() if graph_state is not None else None
        if stage == "summarize":
            self.audits.require("review")
        elif stage == "generate_answer":
            self.audits.require("final_selection")
        if stage == "query_wave":
            with self.lock:
                self.operations.begin_round(self.state().round_index)

    def fail(self, error):
        from aika.research_state import FailureInfo
        import logging
        import traceback
        frames = [(frame.filename.rsplit("/", 1)[-1], frame.name, frame.lineno)
                  for frame in traceback.extract_tb(error.__traceback__)]
        logging.getLogger(__name__).error("research_failure type=%s frames=%s", type(error).__name__, frames)
        with self.lock:
            self._stage_base = None
            state = self.require_active()
            if self.session:
                self.session.plan = state.plan
            from aika.generation_policy import GenerationFailure
            generation_failed = isinstance(error, GenerationFailure)
            detail = getattr(self.context_error or error, "reason_code", "transient_error")
            reason = {"context_budget_exhausted": "budget_exhausted", "report_unverified": "source_unavailable"}.get(detail, detail)
            if reason not in {"generation_failed", "budget_exhausted", "source_unavailable", "source_deleted", "transient_error", "operation_outcome_unknown", "checkpoint_invalid", "config_incompatible"}:
                reason = "transient_error"
            message = {"source_unavailable": "来源过期或无法核验，已保留成果与缺口",
                       "source_deleted": "来源已删除，已保留有效成果与缺口，不能使用被删除内容",
                       "checkpoint_invalid": "检查点无效，已保留文件，请导出可读成果后排查",
                       "config_incompatible": "执行配置不兼容，请恢复原配置或另建任务",
                       "report_unverified": "未得到通过核验的报告，已保存证据和缺口",
                       "budget_exhausted": "调用或上下文预算不足，已保留成果与缺口",
                       "operation_outcome_unknown": "操作结果尚未确认，已保留成果，请核对后决定安全下一步"}.get(reason, "研究执行失败，已保留已提交成果")
            if generation_failed:
                message = str(error)
            unverified = detail == "report_unverified"
            if unverified:
                message = "报告未通过核验，草稿、证据和缺口已保存"
            if self.session and state.plan.items and self.fatal_error is None and reason != "transient_error":
                owner = next(i.id for i in self.session.plan.items if i.kind != "comparison")
                self.session.artifacts.add(owner, "gap", state.next_node, {"reason": message, "reason_code": reason,
                    **({"attempt_id": state.attempt_id, "generation_failure": error.partial_result["diagnostics"]} if generation_failed else {})})
                self.save_artifacts()
                state = self.state()
            failure = FailureInfo(attempt_id=self.attempt_id, reason_code=reason, public_message=message, stage=state.next_node)
            stopped = transition(state, ("interrupted" if error.kind == "stream_interrupted" else "failed") if generation_failed else ("blocked" if reason != "transient_error" else "failed"), reason_code=reason,
                                 public_message=message,
                                 safe_next_action="查看核验结果与草稿，选择有效成果另建任务" if unverified else ACTIONS[reason],
                                 can_resume=not unverified and bool(state.graph_checkpoint_ref) and reason not in {"budget_exhausted", "checkpoint_invalid", "config_incompatible"}, error=failure)
            if generation_failed:
                from aika.research_recovery import local_resume_reason
                if local_resume_reason(self.store, stopped):
                    stopped = stopped.model_copy(update={"can_resume": False})
            result = dict(self.store.task(self.cid, self.tid).get("result") or {})
            if generation_failed:
                result.update(error.partial_result)
            if unverified:
                result["verification"] = getattr(error, "verification", None) or {"status": "fail"}
            from aika.as_of import unique_exclusions
            excluded = [*self.as_of_exclusions, *(self.session.as_of_exclusions if self.session else [])]
            result["diagnostics"] = {**result.get("diagnostics", {}), "research_context": self.context_reads,
                "research_as_of": {"cutoff": state.cutoff_date, "excluded": unique_exclusions(excluded)}}
            self.store.commit_research(self.cid, self.tid, stopped, attempt_id=self.attempt_id,
                expected_revision=state.revision, event={"type": "error", "message": message}, error=message, result=result)

    def _pin_session_memory(self, kwargs):
        kwargs = dict(kwargs)
        memory = getattr(self, "session_memory", None)
        if memory and memory.get("sources"):
            from aika.session_memory import memory_history, MEMORY_PREFIX
            pinned = memory_history(memory)[0]["content"]
            if kwargs.get("messages"):
                messages = [dict(message) for message in kwargs["messages"]]
                messages = [message for message in messages if not (
                    message.get("role") != "system" and message.get("content", "").startswith(MEMORY_PREFIX))]
                system = next((message for message in messages if message.get("role") == "system"), None)
                if system is None:
                    messages.insert(0, {"role": "system", "content": pinned})
                elif MEMORY_PREFIX not in system.get("content", ""):
                    system["content"] += "\n" + pinned
                kwargs["messages"] = messages
            elif MEMORY_PREFIX not in kwargs.get("system_prompt", ""):
                kwargs["system_prompt"] = kwargs.get("system_prompt", "") + "\n" + pinned
        return kwargs

    def prepare_call(self, kwargs, _context_penalty=0, _packing_attempt=0):
        if self.fatal_error:
            raise self.fatal_error
        if self.scope.get()[0] == "generate_answer" and self.state().effective_config.get("final_selection_version") == 1:
            try:
                return self._prepare_final_call(kwargs)
            except ContextBudgetExhausted as exc:
                self.context_error = exc
                self.audits.context((), kwargs, failure=exc)
                raise
        estimate_tokens = self.counter
        kwargs = self._pin_session_memory(kwargs)
        # Budget the same lossless JSON representation that is sent. Whitespace
        # in large structured prompts otherwise consumes room twice: in the
        # initial reservation and again when workspace context is attached.
        def compact_prompt(prompt):
            if not isinstance(prompt, str):
                return prompt
            start = prompt.find("{")
            try:
                payload = json.loads(prompt[start:]) if start >= 0 else None
            except (ValueError, TypeError):
                return prompt
            return (prompt[:start] + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
                    if isinstance(payload, dict) else prompt)
        if "user_prompt" in kwargs:
            kwargs["user_prompt"] = compact_prompt(kwargs["user_prompt"])
        if kwargs.get("messages"):
            kwargs["messages"] = [dict(message) for message in kwargs["messages"]]
            kwargs["messages"][-1]["content"] = compact_prompt(kwargs["messages"][-1].get("content", ""))
        original_kwargs = dict(kwargs)
        history_removed = 0
        if "messages" in kwargs:
            kwargs["messages"] = [dict(message) for message in kwargs["messages"]]
            while estimate_tokens(json.dumps(kwargs, ensure_ascii=False)) + 512 > self.budget.available:
                index = next((index for index, message in enumerate(kwargs["messages"][:-1]) if message.get("role") != "system"), None)
                if index is None:
                    break
                kwargs["messages"].pop(index)
                history_removed += 1
        encoded = json.dumps(kwargs, ensure_ascii=False)
        for doc, version in {(match[1], match[2] or "unknown") for match in re.finditer(r"knowledge:([0-9a-f]{32})(?::(\d+))?", encoded)}:
            if self.source_status({"source_id": doc, "version": version}) != "valid":
                self.context_error = SourceUnavailable("source_unavailable")
                raise self.context_error
        try:
            # Make room for the actual request before selecting workspace objects.
            # Candidate passages are already in the evidence store and will be
            # represented by UID below when that object is included.
            base = dict(kwargs)
            if isinstance(base.get("user_prompt"), str):
                try:
                    prompt = base["user_prompt"]
                    start = prompt.find("{")
                    data = json.loads(prompt[start:]) if start >= 0 else None
                    if isinstance(data, dict):
                        for candidate in data.get("candidates", []):
                            if candidate.get("candidate_id") in self.candidate_uids:
                                candidate.pop("evidence", None)
                        base["user_prompt"] = prompt[:start] + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
                except (ValueError, TypeError):
                    pass
            request_size = estimate_tokens(json.dumps(base, ensure_ascii=False)) + 256
            inline = set()
            inline_cards = {}
            text_prompt = kwargs.get("user_prompt") or (kwargs.get("messages") or [{}])[-1].get("content", "")
            try:
                start = text_prompt.find("{")
                data = json.loads(text_prompt[start:]) if start >= 0 else {}
                inline_cards = {evidence_uid(card): card for card in data.get("evidence_cards", [])}
                inline = set(inline_cards)
            except (ValueError, TypeError):
                pass
            token = self.inline_uids.set(frozenset(inline))
            cards_token = self.inline_cards.set(inline_cards)
            try:
                context = self.context(ContextBudget(self.budget.window - request_size - _context_penalty, self.budget.output_reserve,
                                                     self.budget.overhead, self.budget.safety_margin))
            finally:
                self.inline_uids.reset(token)
                self.inline_cards.reset(cards_token)
            if history_removed:
                self.context_reads[-1]["reductions"].extend(["remove_history"] * history_removed)
        except (ContextBudgetExhausted, ValueError) as exc:
            self.context_reads.append({"stage": self.scope.get()[0], "reason_code": "context_budget_exhausted",
                                       **getattr(exc, "diagnostics", {})})
            self.context_error = (SourceUnavailable("source_unavailable") if str(exc) == "source_unavailable"
                                  else ContextBudgetExhausted("context_budget_exhausted"))
            if isinstance(exc, ContextBudgetExhausted):
                self.audits.context((), kwargs, failure=exc)
            raise self.context_error
        kwargs = dict(kwargs)
        text = json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        if "user_prompt" in kwargs:
            prefix = ""
            try:
                prompt = kwargs["user_prompt"]
                start = prompt.find("{")
                payload = json.loads(prompt[start:]) if start >= 0 else None
                prefix = prompt[:start] if start >= 0 else ""
            except (ValueError, TypeError):
                payload = None
            if isinstance(payload, dict):
                sent_uids = {obj["content"].get("evidence_uid") for obj in context["artifacts"]
                             if isinstance(obj["content"], dict)}
                for candidate in payload.get("candidates", []):
                    uid = self.candidate_uids.get(candidate.get("candidate_id"))
                    if uid and uid in sent_uids:
                        candidate.pop("evidence", None)
                        candidate["evidence_uid"] = uid
                if "candidates" in payload:
                    payload["candidates"] = [candidate for candidate in payload["candidates"]
                        if self.candidate_uids.get(candidate.get("candidate_id")) in sent_uids]
                payload["research_context"] = context
                kwargs["user_prompt"] = prefix + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
            else:
                kwargs["user_prompt"] += "\n工作区上下文：\n" + text
        elif "messages" in kwargs:
            messages = [dict(item) for item in kwargs["messages"]]
            try:
                prompt = messages[-1]["content"]
                start = prompt.find("{")
                data = json.loads(prompt[start:]) if start >= 0 else None
            except (ValueError, TypeError):
                data = None
            if isinstance(data, dict):
                data["research_context"] = context
                messages[-1]["content"] = prompt[:start] + json.dumps(data, ensure_ascii=False, separators=(",", ":"))
            else:
                messages[-1]["content"] += "\n工作区上下文：\n" + text
            kwargs["messages"] = messages
        if "messages" in kwargs:
            messages = kwargs["messages"]
            while estimate_tokens(json.dumps(kwargs, ensure_ascii=False)) > self.budget.available:
                removable = next((index for index, message in enumerate(messages[:-1]) if message.get("role") != "system"), None)
                if removable is None:
                    break
                messages.pop(removable)
        measured = estimate_tokens(json.dumps({"args": [], "kwargs": kwargs}, ensure_ascii=False, sort_keys=True))
        if measured > self.budget.available:
            if _packing_attempt < 3:
                self.context_reads.append({"stage": self.scope.get()[0], "reductions": ["reserve_serialization_overhead"],
                    "count": measured, "available": self.budget.available, "count_kind": getattr(self.counter, "kind", "estimated")})
                return self.prepare_call(original_kwargs, _context_penalty + measured - self.budget.available + 512, _packing_attempt + 1)
            self.context_error = ContextBudgetExhausted("context_budget_exhausted")
            self.audits.context((), kwargs, failure=ContextBudgetExhausted("context_budget_exhausted", {
                "count": measured, "available": self.budget.available, "count_kind": getattr(self.counter, "kind", "estimated")}))
            raise self.context_error
        return kwargs

    def summarize(self, cards):
        from aika.research_context import check_summary
        from aika.semantic_evidence import semantic_support_check
        session = self.session
        self.selected_uids = {evidence_uid(card.to_dict()) for card in cards}
        registry = self.state().citation_registry
        for item in session.plan.items:
            if item.kind not in {"company", "research"}:
                continue
            related = [card for card in cards if item.company is None or card.company == item.company]
            by_uid = {}
            for key, entry in session.artifacts.manifest.items():
                if (entry.plan_item_id == item.id and entry.type == "evidence"
                        and entry.evidence_uid in {evidence_uid(card.to_dict()) for card in related}):
                    by_uid.setdefault(entry.evidence_uid, key)
            refs = list(by_uid.values())
            gap_refs = list(dict.fromkeys([*item.gap_refs, *self.review_gaps.get(item.id, [])]))
            gaps = [session.artifacts.objects[session.artifacts.manifest[key].content_hash]
                    for key in gap_refs]
            unresolved = [str(gap.get("reason") or "未解决问题") for gap in gaps]
            statements = [{"statement": card.evidence, "evidence_refs": [evidence_uid(card.to_dict())],
                           "as_of_date": card.as_of_date or "unknown"} for card in related]
            statement = "\n".join(card.evidence + " [" + card.citation_id + "]" +
                ("（资料适用期：" + card.period + "）" if card.period else "") +
                ("（截至：" + card.as_of_date + "）" if card.as_of_date else "") for card in related)
            statement += "\n" + "\n".join(unresolved)
            errors = check_summary(statement, statements, unresolved, registry,
                                   lambda uid: any(session.artifacts.manifest[key].evidence_uid == uid for key in refs))
            semantic = semantic_support_check(statement, related, question=session.question_plan.question)
            status = "verified" if related and not errors and semantic.get("status") == "pass" else "unverified"
            session.artifacts.add(item.id, "note", "summarize", {"statement": statement,
                "evidence_refs": [evidence_uid(card.to_dict()) for card in related],
                "source_dependencies": [s.model_dump(mode="json") for card in related for s in source_dependencies(card.to_dict())],
                "as_of_date": related[0].as_of_date if related and related[0].as_of_date and all(card.as_of_date == related[0].as_of_date for card in related) else "unknown",
                "source_scope": [{"evidence_uid": evidence_uid(card.to_dict()), "period": card.period or "unknown",
                                  "published_at": card.published_at or "unknown", "as_of_date": card.as_of_date or "unknown"} for card in related],
                "status": status, "unresolved": unresolved,
                "validation": {"errors": errors, "semantic": semantic},
                "fallback": None if status == "verified" else "structured_evidence"}, [*refs, *gap_refs])
        self.save_artifacts()

    def model_operation(self, payload, *, role="", method=""):
        stage, owners = self.scope.get()
        owner = self.operation_owner.get() if hasattr(self, "operation_owner") else ""
        if owner and owner in getattr(self, "expired_queries", set()):
            raise ResearchPersistenceError("查询已超时，拒绝迟到模型请求")
        owner = owner or ("|".join(sorted(owners)) or "task")
        state = self.require_active()
        request = {"request": payload, "role": role, "method": method,
            "generation_id": self.active_generation.operation_id if stage == "generate_answer" and self.active_generation else None}
        if stage == 'generate_answer':
            from aika.research_operations import operation_key
            from aika.research_plan import digest
            for generation in reversed(getattr(self, '_previous_generations', [])):
                key = operation_key(self.tid, owner, stage, state.round_index,
                    digest({**request, 'generation_id': generation}), 'llm_call')
                saved = next((o for o in state.budget.operations
                    if o.operation_key == key and o.status == 'succeeded'), None)
                if saved is not None:
                    self.operations.output(saved)  # revalidate bytes and live sources
                    return saved
        return self.operations.prepare("llm_call", owner, stage, state.round_index,
            request, role=role, method=method, calls_reserved=1)

    def settle(self, operation, success):
        # Compatibility entrypoint; success requires an output committed via succeed.
        if not success:
            return self.operations.fail(operation, reason_code="operation_outcome_unknown", unknown=True)
        raise ResearchPersistenceError("成功操作必须同时提交完整输出")

    @persistence_boundary
    def publish(self, result):
        self.flush_delivery()
        with self.lock:
            state = self.require_active(allow_completed=True)
            if state.status == "completed":
                # The final task/version identity already has one committed result.
                self.store.read_research_artifact(self.cid, self.tid, state.report_artifact_id,
                                                 source_status=self.source_status)
                return self.store.task(self.cid, self.tid).get("result")
            report = next(i for i in state.plan.items if i.kind == "comparison")
            if report.status != "completed":
                raise ReportNotVerified("报告未通过核验，成果和缺口已保留", verification=result.get("verification"))
            try:
                final_object = self.store.read_research_artifact(self.cid, self.tid, report.result_refs[-1],
                                                                source_status=self.source_status)
            except ValueError as exc:
                if "source_deleted" in str(exc):
                    raise SourceDeleted("source_deleted") from None
                if "source_unavailable" in str(exc):
                    raise SourceUnavailable("source_unavailable") from None
                raise
            if final_object.get("answer") != result["answer"]:
                raise ResearchPersistenceError("最终报告与待发布回答不一致")
            if state.cutoff_date is not None:
                from aika.as_of import item_eligible, parse_cutoff
                allow_unknown = not parse_cutoff(state.cutoff_date).precise
                for key, entry in state.manifest.items():
                    if key in state.invalidated_artifacts or not entry.available:
                        continue
                    if entry.type not in {"evidence", "note"}:
                        continue
                    if entry.type == "note" and entry.purpose == "coverage":
                        continue
                    data = self.store.read_research_artifact(self.cid, self.tid, key, source_status=self.source_status)
                    if entry.type == "evidence":
                        allowed, reason = item_eligible(data, state.cutoff_date, allow_unknown=allow_unknown)
                        if not allowed:
                            raise ReportNotVerified("发布前复核发现超出分析时点的证据：" + reason,
                                                    verification=result.get("verification"))
                    elif isinstance(data, dict):
                        for row in data.get("source_scope") or []:
                            if not isinstance(row, dict):
                                continue
                            allowed, reason = item_eligible(row, state.cutoff_date, allow_unknown=allow_unknown)
                            if not allowed:
                                raise ReportNotVerified("发布前复核发现超出分析时点的摘要：" + reason,
                                                        verification=result.get("verification"))
            self.audits.publication(final_object, result["answer"])
            attempts = [a.model_dump(mode="json") for a in state.attempts]
            attempts[-1].update(status="completed", ended_revision=state.revision + 1)
            result = dict(result)
            diagnostics = dict(result.get("diagnostics") or {})
            diagnostics.update(thinking_enabled=bool(state.effective_config.get("thinking_enabled")),
                reasoning_effort=state.effective_config.get("reasoning_effort", ""),
                research_plan=state.plan.model_dump(mode="json"))
            result["diagnostics"] = diagnostics
            checkpoint = uuid4().hex
            graph = {"question": state.original_question, "result": result}
            key, entry = self._graph_object(graph, checkpoint_id=checkpoint, next_node=None,
                last_completed_node="publish", round_index=state.round_index)
            self.commit(ResearchUpdates(base_checkpoint_id=state.checkpoint_id,
                base_plan_revision=state.plan.plan_revision, manifest_additions={**self._pending_graph_shards, key: entry},
                research={"checkpoint_id": checkpoint, "graph_checkpoint_ref": key,
                "last_completed_node": "publish", "next_node": None, "status": "completed",
                "report_artifact_id": report.result_refs[-1], "outcome": report.outcome or "complete",
                "attempts": attempts}, turn={"answer": result["answer"], "result": result}),
                events=[{"type": "task", "status": "completed"}])
            return result
