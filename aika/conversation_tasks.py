"""Detached, single-process conversation execution with durable event replay."""
from __future__ import annotations

from contextlib import nullcontext

import hashlib
import json
import threading
import time
import uuid
from typing import Any, Callable

from aika.agents.roles import ROLE_BY_ID, lead_question, resolve_role, role_context, role_step
from aika.conversation_store import ConversationStore, ConversationConflictError, now_iso
from aika.task_lifecycle import ExecutionLifecycle


def empty_result(question: str, answer: str = "") -> dict[str, Any]:
    return {"question": question, "contextual_question": question, "answer": answer,
            "reasoning_content": "", "answer_type": "task", "plan": {}, "cypher": "",
            "cypher_params": {}, "cypher_source": "", "graph_records": [], "rag_hits": [],
            "evidence_cards": [], "evidence": [], "subgraph": [], "diagnostics": {}, "errors": []}


def knowledge_card(document: dict[str, Any] | None) -> dict[str, Any] | None:
    """Persist metadata only, including PostgreSQL timestamps as ISO strings."""
    if not document:
        return None
    fields = {"document_id", "title", "source_type", "source_url", "filename", "status", "error",
              "semantic_status", "active_version", "pending_version", "version", "created_at", "updated_at", "fetched_at"}
    return {key: ("资料处理失败，请查看资料状态后显式重试" if key == "error" and value else
                  value.isoformat() if hasattr(value, "isoformat") else value)
            for key, value in document.items() if key in fields}


class PublicTaskError(RuntimeError):
    """An expected, safe-to-display task failure."""


class RecoveryServiceError(RuntimeError):
    def __init__(self, payload):
        super().__init__("恢复服务暂时不可用")
        self.payload = payload


class ConversationTaskRuntime:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._shutdown_lock = threading.Lock()
        self._shutting_down = False
        self._workers: dict[tuple[str, str, str], tuple[threading.Thread, ConversationStore]] = {}
        self._closed = False
        self._executions: set[tuple[str, str, str]] = set()
        self._scopes = {}
        self._sync = {}
        self._all_workers = {}
        self._preflights = {}

    def task_is_executing(self, store, conversation_id):
        # Called under the store lock: do not invert admission -> store order.
        # copy() captures the registry atomically in the supported CPython process.
        root = str(store.directory.resolve())
        return any(key[:2] == (root, conversation_id) for key, _, _ in self._all_workers.copy().values()) or any(
            key[:2] == (root, conversation_id) for key in self._sync.copy())

    def _compensate(self, store, cid, tid, params, error, attempt_id=None):
        from aika.research_errors import persistence_error, ResearchPersistenceError
        from aika.research_workspace import CommitUncertainError
        if isinstance(error, (ResearchPersistenceError, CommitUncertainError)):
            failure = persistence_error(error)
            store.observe_execution_failure(cid, tid, attempt_id, failure.kind)
            if failure.kind in {'commit_unknown', 'read', 'validation'}:
                store._diagnose(store._new_path(cid), 'recovery_write_failed',
                    '执行保存或校验失败，已停止后续执行，请检查存储后核对已有检查点', tid)
                return {'task_id': tid, 'failure': {'reason_code': failure.reason_code,
                    'public_message': str(failure)}, 'persisted': False,
                    **({'commit_outcome': 'unknown'} if failure.kind == 'commit_unknown' else {})}
        try:
            return store.record_resume_failure(cid, tid, params, error, attempt_id=attempt_id)
        except (ValueError, OSError, KeyError):
            from aika.research_recovery import failure_info
            from aika.research_operations import OperationBlocked
            store.execution_disabled.add(cid)
            info = failure_info(OperationBlocked("recovery_write_failed", "存储失败"))
            store._diagnose(store._path_for_id(cid) or store._new_path(cid),
                            info["reason_code"], info["public_message"], tid)
            return {"task_id": tid, "failure": info, "persisted": False}

    def resume(self, store, conversation_id, task_id, *, engine_factory, request_id,
               expected_checkpoint_id, expected_revision, source_status=None, counter=None):
        """Read-only preflight, durable claim, then exactly one managed worker."""
        from aika.research_runtime import TaskResearchRuntime
        from aika.research_operations import OperationBlocked
        params = dict(request_id=request_id, expected_checkpoint_id=expected_checkpoint_id,
                      expected_revision=expected_revision)
        existing = store.check_resume(conversation_id, task_id, **params)
        if existing:
            return existing
        from aika.research_recovery import require_resume_enabled
        require_resume_enabled(task_id)
        with self._lock:
            if self._closed or conversation_id in store.execution_disabled:
                raise RecoveryServiceError({"task_id": task_id, "failure": {"reason_code": "transient_error",
                    "public_message": "服务正在关闭或存储不可用", "safe_next_action": "服务恢复后重试"}})
            preflight_scope = ExecutionLifecycle()
            preflight_finished = threading.Event()
            self._preflights[preflight_finished] = preflight_scope
        try:
            with preflight_scope.using():
                preflight_scope.require_active()
                engine = engine_factory()
                preflight_scope.require_active()
                source_status = source_status or getattr(engine, "research_source_status", None)
                research = TaskResearchRuntime.preflight_resume(store, conversation_id, task_id, engine,
                    expected_checkpoint_id=expected_checkpoint_id, expected_revision=expected_revision,
                    source_status=source_status, counter=counter)
        except Exception as exc:
            if preflight_scope.stopping.is_set():
                raise RecoveryServiceError({"task_id": task_id, "failure": {"reason_code": "transient_error",
                    "public_message": "服务正在关闭，未领取执行批次", "safe_next_action": "服务恢复后重试"}}) from None
            # Another request may have won while this read-only preflight ran.
            existing = store.check_resume(conversation_id, task_id, **params)
            if existing:
                return existing
            payload = self._compensate(store, conversation_id, task_id, params, exc)
            raise RecoveryServiceError(payload) from None
        finally:
            preflight_scope.drain()
            with self._lock:
                self._preflights.pop(preflight_finished, None)
                preflight_finished.set()
        with self._lock:
            if self._closed:
                raise RecoveryServiceError({"task_id": task_id, "failure": {"reason_code": "transient_error",
                    "public_message": "服务正在关闭", "safe_next_action": "服务恢复后重试"}})
            require_resume_enabled(task_id)
            try:
                turn, created = store.claim_resume(conversation_id, task_id, **params)
            except OSError as exc:
                saved = store.task(conversation_id, task_id).get("research", {})
                payload = self._compensate(store, conversation_id, task_id, params,
                    OperationBlocked("recovery_write_failed", "存储失败"),
                    attempt_id=saved.get("attempt_id") if saved.get("status") in {"pending", "running"} else None)
                raise RecoveryServiceError(payload) from None
            if not created:
                return turn
            research.attempt_id = turn["research"]["attempt_id"]
            key = (str(store.directory.resolve()), conversation_id, task_id)
            try:
                self._start_worker(key, store, self._resume_execute,
                    (store, conversation_id, task_id, engine, research, params))
            except Exception:
                payload = self._compensate(store, conversation_id, task_id, params,
                    OperationBlocked("worker_start_failed", "线程启动失败"), research.attempt_id)
                raise RecoveryServiceError(payload) from None
            return store.resume_response(conversation_id, turn), 202

    def _resume_execute(self, store, cid, tid, engine, research, params):
        try:
            research.require_active()
            research.activate_resume()
            saved = research.state()
            with role_context(research.event, saved.selected_role, fallback_tools=False):
                # The graph emits durable deltas itself; no second daemon wrapper.
                engine.answer_question(saved.original_question, conversation_history=None,
                    thinking_enabled=saved.effective_config.get("thinking_enabled"),
                    reasoning_effort=saved.effective_config.get("reasoning_effort") or None,
                    research_runtime=research)
                if research.require_active(allow_completed=True).status in {"pending", "running"}:
                    raise RuntimeError("研究执行退出但没有持久化终态")
        except Exception as exc:
            from aika.research_operations import ExecutionStopped
            if isinstance(exc, ExecutionStopped):
                store.observe_execution_failure(cid, tid, research.attempt_id, exc.kind)
                return
            from aika.research_errors import PersistenceReadError, PersistenceWriteError, ResearchPersistenceError
            from aika.research_workspace import CommitUncertainError, WorkspaceError
            if isinstance(exc, (PersistenceReadError, PersistenceWriteError, ResearchPersistenceError,
                                CommitUncertainError, WorkspaceError)):
                exc = research.persistence_failed(exc)
            from aika.task_lifecycle import current_lifecycle
            scope = current_lifecycle.get()
            if scope and scope.stopping.is_set():
                return  # shutdown owns the synchronous interrupted commit.
            try:
                research.require_active()
                research.fail(exc)
            except Exception:
                self._compensate(store, cid, tid, params, exc, research.attempt_id)

    def _start_worker(self, key, store, target, args):
        scope = ExecutionLifecycle()
        def run():
            try:
                with scope.using():
                    if scope.stopping.is_set():
                        return
                    target(*args)
            finally:
                scope.drain()
                with self._lock:
                    current = self._workers.get(key)
                    if current and current[0] is threading.current_thread():
                        self._workers.pop(key, None)
                        self._scopes.pop(key, None)
                    self._all_workers.pop(threading.current_thread(), None)
        worker = threading.Thread(target=run, daemon=False, name="conversation-task")
        self._workers[key] = worker, store
        self._scopes[key] = scope
        self._all_workers[worker] = (key, store, scope)
        try:
            worker.start()
        except Exception:
            self._workers.pop(key, None)
            self._scopes.pop(key, None)
            self._all_workers.pop(worker, None)
            raise

    def execute_research_checkpoint(self, store, conversation_id, task_id, engine, *,
                                    expected_checkpoint_id, expected_revision, source_status=None, counter=None):
        """Internal synchronous graph continuation; no worker or public API is created."""
        from aika.research_runtime import TaskResearchRuntime
        key = (str(store.directory.resolve()), conversation_id, task_id)
        with self._lock:
            if key in self._executions or key in self._workers:
                raise ConversationConflictError("研究任务已在执行")
        # Terminal reads remain available even with continuation admission closed.
        turn = store.task(conversation_id, task_id)
        if turn.get("status") == "completed":
            from aika import api_projection
            snapshot = api_projection.redact_deleted_sources(store.get(conversation_id))
            return next(t for t in snapshot["turns"] if t["task_id"] == task_id).get("result")
        from aika.research_recovery import require_resume_enabled
        require_resume_enabled(task_id)
        with self._lock:
            if self._closed or key in self._executions or key in self._workers:
                raise ConversationConflictError("研究任务已在执行或服务正在关闭")
            self._executions.add(key)
            scope = ExecutionLifecycle()
            self._scopes[key] = scope
            finished = threading.Event()
            self._sync[key] = finished, store
        research = None
        from aika.research_plan import digest
        parameters = dict(request_id="internal-" + digest([task_id, expected_checkpoint_id, expected_revision]),
                          expected_checkpoint_id=expected_checkpoint_id, expected_revision=expected_revision)
        try:
            turn = store.task(conversation_id, task_id)
            if turn.get("status") == "completed":
                from aika import api_projection
                snapshot = api_projection.redact_deleted_sources(store.get(conversation_id))
                return next(t for t in snapshot["turns"] if t["task_id"] == task_id).get("result")
            options = dict(expected_checkpoint_id=expected_checkpoint_id, expected_revision=expected_revision)
            if source_status is not None:
                options["source_status"] = source_status
            if counter is not None:
                options["counter"] = counter
            with scope.using():
                research = TaskResearchRuntime.preflight_resume(store, conversation_id, task_id, engine, **options)
            with self._lock:
                if self._closed:
                    raise ConversationConflictError("服务正在关闭")
                require_resume_enabled(task_id)
                turn, created = store.claim_resume(conversation_id, task_id, **parameters)
                if not created:
                    raise ConversationConflictError("该执行批次已被领取")
                research.attempt_id = turn["research"]["attempt_id"]
            with scope.using():
                research.activate_resume()
            saved = research.state()
            def sink(event):
                research.require_active()
                research.event(event)
            with scope.using(), role_context(sink, saved.selected_role, fallback_tools=False):
                return engine.answer_question(saved.original_question,
                    conversation_history=None, thinking_enabled=saved.effective_config.get("thinking_enabled"),
                    reasoning_effort=saved.effective_config.get("reasoning_effort") or None,
                    research_runtime=research)
        except RecoveryServiceError:
            # Admission policy is not a research failure or a new attempt.
            raise
        except Exception as exc:
            from aika.research_operations import ExecutionStopped
            if isinstance(exc, ExecutionStopped):
                store.observe_execution_failure(conversation_id, task_id, research.attempt_id if research else None, exc.kind)
                raise
            from aika.research_errors import PersistenceReadError, PersistenceWriteError, ResearchPersistenceError
            from aika.research_workspace import CommitUncertainError, WorkspaceError
            if research and isinstance(exc, (PersistenceReadError, PersistenceWriteError, ResearchPersistenceError,
                                             CommitUncertainError, WorkspaceError)):
                exc = research.persistence_failed(exc)
            if research is not None and not scope.stopping.is_set():
                try:
                    research.require_active()
                    research.fail(exc)
                except Exception:
                    self._compensate(store, conversation_id, task_id, parameters, exc, research.attempt_id)
            raise
        finally:
            scope.drain()
            with self._lock:
                self._executions.discard(key)
                self._sync.pop(key, None)
                self._scopes.pop(key, None)
                finished.set()

    def submit(self, store: ConversationStore, conversation_id: str, request: dict[str, Any],
               engine: Any, knowledge_handler: Callable, redact: Callable) -> dict[str, Any]:
        request = {"research_enabled": False, **request}
        if request.get("investment_research") is None:
            request.pop("investment_research", None)  # Preserve legacy request signatures.
        if type(request["research_enabled"]) is not bool:
            raise ValueError("research_enabled 必须为布尔值")
        with self._lock:
            if self._closed or conversation_id in store.execution_disabled:
                raise ConversationConflictError("服务正在关闭或存储不可用，请稍后重试")
        question, lead = resolve_role(request["question"].strip(), request.get("role_id"))
        if not question:
            raise ValueError("Question cannot be empty")
        signature = hashlib.sha256(json.dumps({**request, "question": question, "role_id": lead, "request_id": None}, sort_keys=True).encode()).hexdigest()
        if request.get("request_id"):
            for existing in store.get(conversation_id)["turns"]:
                if existing.get("request_id") == request["request_id"]:
                    if existing.get("request_signature") != signature:
                        raise ConversationConflictError("相同请求 ID 的内容不一致")
                    return existing
        if request.get("research_enabled") is False:
            if request.get("source_task_id") or request.get("artifact_ids"):
                raise ValueError("请打开研究流程后引用成果")
            return self._submit_ordinary(store, conversation_id, question, lead, request, signature)
        investment = request.get("investment_research")
        research_question = question
        turn = {"created_at": now_iso(), "task_id": uuid.uuid4().hex,
                "request_id": request.get("request_id") or uuid.uuid4().hex,
                "request_signature": signature, "question": question, "answer": "",
                "research_enabled": True,
                "status": "pending", "lead_role_id": lead, "events": [],
                "thinking_enabled": request["thinking_enabled"], "reasoning_effort": request["reasoning_effort"],
                "result": empty_result(question)}
        if investment:
            from aika.stock_entry import summary, research_question as stock_question
            frozen, _ = summary(investment)
            research_question = stock_question(question, frozen)
            turn.update(investment_research=frozen, research_question=research_question,
                        result=empty_result(research_question))

        research = None
        from aika import api_knowledge
        management_intent = api_knowledge.is_knowledge_command(question) and not investment
        if lead != "librarian" and not management_intent and hasattr(engine, "require_ready"):
            engine.require_ready()
        if management_intent:
            from aika.research_management import initial_ledger
            turn["management_ledger"] = initial_ledger()
        if (getattr(engine, "enable_agent", False) and getattr(engine, "agent_runner", "") == "langgraph"
                and getattr(engine, "research_workspace_enabled", True)
                and lead != "librarian" and not management_intent):
            from aika.research_runtime import TaskResearchRuntime
            research = TaskResearchRuntime.initial(store, conversation_id, turn, engine)
        if request.get("source_task_id") or request.get("artifact_ids") is not None:
            if research is None or not request.get("source_task_id") or not request.get("artifact_ids"):
                raise ValueError("成果复用仅支持默认 LangGraph 研究任务，且必须选择成果")
            from aika.research_runtime import selected_artifacts
            research.import_bundle = selected_artifacts(store, conversation_id, request["source_task_id"], request["artifact_ids"])
            turn["import_selection"] = {"source_task_id": request["source_task_id"], "artifact_ids": list(dict.fromkeys(request["artifact_ids"]))}
        if research:
            # Freeze the inputs before the turn becomes visible or a worker starts.
            from aika.session_memory import build_session_memory, memory_history, select_memory_context
            conversation = store.get(conversation_id)
            memory = build_session_memory({**conversation, "turns": [*conversation["turns"], turn]},
                (conversation.get("turns") or [{}])[-1].get("session_memory"))
            config = turn["research"]["effective_config"]
            memory = select_memory_context(memory, question, count=research.counter,
                high_water=config["memory_high_water_tokens"], low_water=config["memory_low_water_tokens"])
            turn["session_memory"] = memory
            if not research.import_bundle:
                from aika.session_artifacts import SessionArtifactReader
                reader = SessionArtifactReader(store, conversation_id, source_status=research.source_status,
                    counter=research.counter, cutoff=turn["research"].get("cutoff_date"))
                turn["session_catalog"] = reader.freeze_catalog()
                if reader.catalog_exclusions:
                    research.record_as_of_exclusions(reader.catalog_exclusions)
            research.initialize_inputs(turn, memory_history(memory))
        with self._lock:
            if self._closed:
                raise ConversationConflictError("服务正在关闭，请稍后重试")
            turn, created = store.begin_task(conversation_id, turn)
            if created:
                # Persist the turn before any background work or browser subscription.
                key = (str(store.directory.resolve()), conversation_id, turn["task_id"])
                try:
                    self._start_worker(key, store, self._execute,
                        (store, conversation_id, turn, engine, knowledge_handler, redact, key, research))
                except Exception:
                    from aika.research_operations import OperationBlocked
                    if research:
                        state = research.state()
                        payload = self._compensate(store, conversation_id, turn["task_id"],
                            dict(request_id="submit-" + hashlib.sha256(turn["request_id"].encode()).hexdigest(),
                                 expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision),
                            OperationBlocked("worker_start_failed", "线程启动失败"), state.attempt_id)
                    else:
                        payload = {"task_id": turn["task_id"], "failure": {"reason_code": "worker_start_failed",
                            "public_message": "任务线程启动失败，请检查服务资源后重试"}}
                        try:
                            store.fail_task(conversation_id, turn["task_id"], payload["failure"]["public_message"])
                        except (OSError, ValueError, KeyError):
                            store.execution_disabled.add(conversation_id)
                            payload["persisted"] = False
                            store._diagnose(store._path_for_id(conversation_id), "recovery_write_failed", "线程失败状态保存失败，请检查存储", turn["task_id"])
                    raise RecoveryServiceError(payload) from None
        return turn

    def _submit_ordinary(self, store, cid, question, lead, request, signature):
        turn = {"created_at": now_iso(), "task_id": uuid.uuid4().hex,
                "request_id": request.get("request_id") or uuid.uuid4().hex,
                "request_signature": signature, "question": question, "answer": "",
                "research_enabled": False, "status": "pending", "lead_role_id": lead,
                "thinking_enabled": request.get("thinking_enabled", False),
                "reasoning_effort": request.get("reasoning_effort", ""), "events": [],
                "result": {**empty_result(question), "answer_type": "conversation"}}
        with self._lock:
            if self._closed:
                raise ConversationConflictError("服务正在关闭，请稍后重试")
            turn, created = store.begin_task(cid, turn)
            if created:
                key = (str(store.directory.resolve()), cid, turn["task_id"])
                try:
                    self._start_worker(key, store, self._execute_ordinary, (store, cid, turn))
                except Exception:
                    store.fail_task(cid, turn["task_id"], "普通对话启动失败，请重试。")
        return turn

    def _execute_ordinary(self, store, cid, turn):
        from aika import ordinary_chat
        from aika.task_lifecycle import require_execution_active, current_lifecycle
        observations, diagnostics = [], {}
        tid = turn["task_id"]
        def observe(row):
            # Only retain usage/transport metadata, never prompts or secrets.
            observations.append({"http_status": row.get("http_status"), "usage": ordinary_chat.usage_metadata(row.get("usage")),
                "timeout": "timed out" in str(row.get("error", "")).lower()
                    or "timeout" in str(row.get("error", "")).lower()})
            import logging
            logging.getLogger(__name__).info("ordinary_model_request", extra={
                "conversation_id": cid, "task_id": tid, "physical_requests": len(observations),
                "http_status": row.get("http_status"), "usage": ordinary_chat.usage_metadata(row.get("usage")),
                "elapsed_ms": row.get("elapsed_ms")})
        def result(answer="", **extra):
            return {**empty_result(turn["question"], answer), "answer_type": "conversation",
                    "diagnostics": {**diagnostics, "llm_calls": len(observations),
                        "llm_requests": observations, "request_in_flight": False,
                        "usage_status": "known" if diagnostics.get("usage") else "unknown", **extra}}
        try:
            require_execution_active()
            if store.update_task(cid, tid, status="running", event={"type": "task", "status": "running"})["status"] != "running":
                return
            store.update_task(cid, tid, event={"type": "progress", "stage": "ordinary_model", "message": "普通模型正在生成回答"})
            client = ordinary_chat.create_client(observe)
            conversation = store.get(cid)
            conversation["turns"] = [t for t in conversation["turns"] if t.get("task_id") != tid]
            messages, diagnostics = ordinary_chat.build_messages(conversation, turn["question"], client)
            require_execution_active()
            store.update_task(cid, tid, result=result(llm_calls=None, usage_status="unknown", request_in_flight=True))
            response = client.chat_messages(messages=messages, thinking_enabled=turn["thinking_enabled"],
                reasoning_effort=turn["reasoning_effort"] or None)
            require_execution_active()
            diagnostics.update(model=response.model, usage=ordinary_chat.usage_metadata(response.usage), finish_reason=response.finish_reason)
            if response.finish_reason != "stop":
                store.update_task(cid, tid, answer=response.content, result=result(response.content))
                code = "output_truncated" if response.finish_reason == "length" else "incomplete_response"
                raise ordinary_chat.OrdinaryChatError(code, "普通模型回答未完成" +
                    ("（达到输出上限）" if code == "output_truncated" else "（未收到正常结束状态）") + "，请缩小问题后重试。")
            if not response.content.strip():
                raise ordinary_chat.OrdinaryChatError("empty_response", "普通模型返回了空回答，请稍后重试。")
            # Non-streaming provider call; SSE only replays committed events.
            store.update_task(cid, tid, event={"type": "answer_delta", "content": response.content})
            store.update_task(cid, tid, status="completed", result=result(response.content, ordinary_answered=True),
                              event={"type": "task", "status": "completed"})
        except Exception as exc:
            scope = current_lifecycle.get()
            if scope and scope.stopping.is_set():
                return  # shutdown/cancel owns the terminal commit
            code, message = ordinary_chat.failure(observations, exc)
            try:
                saved = store.task(cid, tid)
                store.update_task(cid, tid, status="failed", error=message,
                    result=result(saved.get("answer", ""), reason_code=code),
                    event={"type": "error", "message": message, "reason_code": code,
                           "safe_next_action": "核对配置后重新提交；原请求 ID 只重放已有结果"})
            except (ValueError, OSError, KeyError):
                store.execution_disabled.add(cid)
                store._diagnose(store._new_path(cid), "ordinary_write_failed", "普通对话保存失败，请检查本地存储", tid)

    def cancel_ordinary(self, store, cid, tid):
        key = (str(store.directory.resolve()), cid, tid)
        with self._lock:
            turn = store.task(cid, tid)
            if turn.get("research_enabled") is not False:
                raise ValueError("此接口仅用于取消普通对话")
            scope = self._scopes.get(key)
            if scope:
                scope.stop()
            store.interrupt_task(cid, tid, "用户取消普通对话")
        return store.task(cid, tid)

    def _execute(self, store, conversation_id, turn, engine, knowledge_handler, redact, key, research=None):
        from aika.task_lifecycle import require_execution_active
        task_id = turn["task_id"]
        from aika.stream_coalescer import task_delivery_sink
        event_sink = task_delivery_sink(store, conversation_id, task_id, research)
        sink, flush, sink_lock = event_sink, event_sink.flush, event_sink.lock
        from aika.task_lifecycle import current_lifecycle
        scope = current_lifecycle.get()
        if research:
            research.delivery_sink = event_sink

        try:
            if scope:
                scope.register_sink(event_sink)
            require_execution_active()
            if research:
                research.start()
            elif store.update_task(conversation_id, task_id, status="running")["status"] not in {"pending", "running"}:
                return
            sink({"type": "task", "status": "running", "lead_role_id": turn["lead_role_id"]})
            question = turn.get("research_question") or turn["question"]
            with role_context(sink, turn["lead_role_id"], fallback_tools=False):
                # Management intent is classified before executing any write.
                from aika import api_knowledge
                management = api_knowledge.is_knowledge_command(question) and not turn.get("investment_research")
                incompatible = (turn["lead_role_id"] == "librarian" and not management) or (turn["lead_role_id"] not in {"chief", "librarian"} and management)
                if incompatible:
                    suggested = "资料管理员" if management else "首席研究员或产业研究员"
                    answer = f"该任务不适合由{ROLE_BY_ID[turn['lead_role_id']]['name']}牵头，建议选择{suggested}。"
                    with role_step(turn["lead_role_id"], "检查角色适用范围") as outcome:
                        outcome.update(status="skipped", summary=answer)
                    result = empty_result(question, answer)
                elif management:
                    require_execution_active()
                    with role_step("librarian", "处理资料管理请求") as outcome:
                        from aika.research_management import ManagementLedger
                        management_ledger = ManagementLedger(store, conversation_id, task_id)
                        operation = management_ledger.prepare(question)
                        if operation["status"] == "succeeded":
                            result = {**empty_result(question), **operation["output"]}
                        else:
                            if operation["kind"] == "knowledge_retry" and operation.get("document_id"):
                                from aika import api_deps
                                try:
                                    require_execution_active()
                                    management_ledger.capture_target(operation["operation_key"], api_deps.knowledge_base())
                                except KeyError:
                                    management_ledger.fail_before_write(operation["operation_key"], "source_deleted")
                                    raise PublicTaskError("资料不存在或已删除，请查看原资料 ID 后重试") from None
                                except Exception:
                                    management_ledger.fail_before_write(operation["operation_key"], "transient_error")
                                    raise PublicTaskError("资料服务暂不可用，请查看原资料 ID 与版本后重试") from None
                            require_execution_active()
                            result = knowledge_handler(question)
                        document = knowledge_card(result.get("knowledge_document"))
                        result["knowledge_document"] = document
                        management_ledger.receipt(operation["operation_key"], result, document)
                        if document and document.get("document_id"):
                            initial_status = document.get("status")
                            sink({"type": "role_event", "role_id": "librarian", "step_id": "knowledge-document",
                                  "status": "running" if initial_status in {"received", "processing"} else "failed" if initial_status == "failed" else "completed",
                                  "summary": "资料处理状态：" + {"received": "已接收", "processing": "处理中", "ready": "可检索", "failed": "失败"}.get(initial_status, str(initial_status)),
                                  "document": document})
                        if document and document.get("document_id") and document.get("status") in {"received", "processing"}:
                            from aika import api_deps
                            require_execution_active()
                            service = api_deps.knowledge_base()
                            expected_version = document.get("pending_version") or document.get("active_version")
                            previous = None
                            while document.get("status") in {"received", "processing"}:
                                current = (document.get("status"), document.get("semantic_status"))
                                if current != previous:
                                    sink({"type": "role_event", "role_id": "librarian", "step_id": "knowledge-index", "status": "running",
                                          "summary": "资料处理中，尚未可检索", "document": document})
                                    previous = current
                                if store.task(conversation_id, task_id)["status"] not in {"pending", "running"}:
                                    return
                                time.sleep(0.2)
                                require_execution_active()
                                document = knowledge_card(service.get(document["document_id"]))
                            if document.get("status") == "ready" and document.get("active_version") != expected_version:
                                raise PublicTaskError("资料版本已变化，请查看最新处理状态")
                            if previous is not None:
                                sink({"type": "role_event", "role_id": "librarian", "step_id": "knowledge-index", "status": "failed" if document.get("status") == "failed" else "completed",
                                      "summary": "资料处理失败，请在知识库查看并确认后重试" if document.get("status") == "failed" else "资料索引处理结束", "document": document})
                        if document and document.get("document_id") and document.get("status") not in {"received", "processing"}:
                            sink({"type": "role_event", "role_id": "librarian", "step_id": "knowledge-document",
                                  "status": "failed" if document.get("status") == "failed" else "completed",
                                  "summary": "资料处理失败，请在知识库查看并确认后重试" if document.get("status") == "failed" else "资料状态已更新", "document": document})
                        if document:
                            result["knowledge_document"] = document
                            if document.get("status") == "failed":
                                raise PublicTaskError("资料处理失败，请在知识库查看并确认后重试")
                            if document.get("status") == "ready":
                                semantic_label = {"ready": "已完成", "not_configured": "未配置，使用关键词检索", "failed": "失败，仍可使用关键词检索", "stale": "待更新"}.get(document.get("semantic_status"), "未就绪")
                                result["answer"] = f"资料《{document['title']}》已可检索。语义索引：{semantic_label}。"
                            outcome["document"] = document
                            if document.get("status") == "ready" and document.get("semantic_status") != "ready":
                                outcome.update(status="degraded", summary="关键词检索已可用；语义索引未就绪，请查看资料卡")
                        sink({"type": "answer_delta", "content": result["answer"]})
                else:
                    # Apply deletion redaction before sending stored evidence to an external model.
                    from aika.conversation_store import conversation_messages_from_turns
                    if research:
                        # The initial graph checkpoint owns the frozen input history.
                        history = None
                    else:
                        history = conversation_messages_from_turns(redact(store.get(conversation_id))["turns"])
                    kwargs = {"conversation_history": history, "thinking_enabled": turn["thinking_enabled"], "reasoning_effort": turn["reasoning_effort"] or None}
                    if research:
                        # Only recent dialogue helps resolve the new objective. Saved
                        # research facts are loaded explicitly from its manifest.
                        kwargs["conversation_history"] = None
                        kwargs["research_runtime"] = research
                    with (nullcontext(None) if research else role_step(turn["lead_role_id"], "牵头完成研究任务")) as lead_outcome:
                        if hasattr(engine, "answer_question_stream"):
                            result = None
                            for event in engine.answer_question_stream(question, **kwargs):
                                require_execution_active()
                                if event["type"] == "final":
                                    result = event["result"]
                                elif event["type"] in {"progress", "answer_delta", "role_event"}:
                                    sink(event)
                            if result is None:
                                raise RuntimeError("未生成最终研究结果")
                        else:
                            with role_step(turn["lead_role_id"], "生成研究回答"):
                                result = engine.answer_question(lead_question(question), **kwargs)
                            sink({"type": "answer_delta", "content": result["answer"]})
                        if lead_outcome is not None:
                            lead_outcome.update(summary="研究任务已完成，详见最终回答", references=result.get("evidence_cards", []))
                if research:
                    # The graph publish node already committed the authoritative result.
                    if event_sink.failure is not None:
                        raise event_sink.failure
                    if event_sink.pending:
                        # Graph callbacks own durable research deltas. An adapter
                        # tail here is uncommitted and must never disappear.
                        event_sink.abort(RuntimeError('研究返回时仍有未提交 sink 正文'))
                    if research.require_active(allow_completed=True).status in {"pending", "running"}:
                        raise RuntimeError("研究执行退出但没有持久化终态")
                    return
                failed = {event["role_id"]: event for event in store.task(conversation_id, task_id).get("events", [])
                          if event["type"] == "role_event" and event["status"] == "failed"}
                if failed:
                    limitation = "；".join(f"{ROLE_BY_ID[role]['name']}：{event['summary']}" for role, event in failed.items())
                    if not research:
                        result["answer"] += "\n\n本轮协作限制：" + limitation
                    result.setdefault("diagnostics", {})["collaboration_limitations"] = limitation
                result.setdefault("diagnostics", {}).update(thinking_enabled=turn["thinking_enabled"], reasoning_effort=turn["reasoning_effort"])
                with sink_lock:
                    flush()
                    store.update_task(conversation_id, task_id, answer=result["answer"], result=result, status="completed")
        except Exception as exc:
            from aika.research_operations import ExecutionStopped
            from aika.research_errors import PersistenceReadError, PersistenceWriteError, ResearchPersistenceError
            from aika.research_workspace import CommitUncertainError, WorkspaceError
            if isinstance(exc, (ExecutionStopped, PersistenceReadError, PersistenceWriteError,
                                ResearchPersistenceError, CommitUncertainError, WorkspaceError)):
                try:
                    event_sink.abort(exc)
                except Exception as observed:
                    exc = observed
                if isinstance(exc, ExecutionStopped):
                    return
            # Exception details can contain source text or secrets; use safe public messages.
            from fastapi import HTTPException
            message = "资料服务不可用，请检查 PostgreSQL 服务配置后重试" if isinstance(exc, HTTPException) and exc.status_code == 503 else "任务执行失败，请检查服务配置或重试"
            if isinstance(exc, PublicTaskError):
                message = str(exc)
            if isinstance(exc, (ValueError, KeyError)):
                message = "资料不存在或输入无效，请检查后重试"
            from aika.task_lifecycle import current_lifecycle
            scope = current_lifecycle.get()
            if scope and scope.stopping.is_set():
                return
            try:
                if not research and "management_ledger" in turn:
                    from aika.research_management import ManagementLedger
                    ledger = ManagementLedger(store, conversation_id, task_id).interrupt()
                    if any(o["status"] == "unknown" for o in ledger["operations"]):
                        from aika.research_management import UNKNOWN_ACTION
                        store.update_task(conversation_id, task_id, status="blocked", error=UNKNOWN_ACTION,
                            event={"type": "error", "message": UNKNOWN_ACTION,
                                   "reason_code": "operation_outcome_unknown", "safe_next_action": UNKNOWN_ACTION})
                        return
                if research:
                    research.require_active()
                    research.fail(exc)
                else:
                    store.fail_task(conversation_id, task_id, message)
            except Exception:
                import logging
                logging.getLogger(__name__).error("task_failure_state_write_failed task_id=%s", task_id)
                if research:
                    self._compensate(store, conversation_id, task_id, dict(
                        request_id="execution-" + research.attempt_id,
                        expected_checkpoint_id=turn["research"]["checkpoint_id"],
                        expected_revision=turn["research"]["revision"]), exc, research.attempt_id)
                else:
                    store.execution_disabled.add(conversation_id)
                    store._diagnose(store._path_for_id(conversation_id), "recovery_write_failed", "任务失败状态保存失败，请检查存储后重启扫描", task_id)
        finally:
            if getattr(event_sink, 'coalescing', False):
                event_sink.close()
            event_sink.report_tail()
            if scope:
                scope.unregister_sink(event_sink)
            if research:
                research.delivery_sink = None

    def reopen(self):
        with self._lock:
            if self._shutting_down or self._all_workers or self._sync or self._preflights:
                raise ConversationConflictError("上一生命周期的执行尚未退出")
            self._closed = False

    def shutdown(self):
        with self._shutdown_lock:
            self._shutdown()

    def _shutdown(self):
        from aika.task_lifecycle import shutdown_flush_seconds
        deadline = time.monotonic() + shutdown_flush_seconds()
        with self._lock:
            self._closed = True
            self._shutting_down = True
            entries = [(key, (thread, store)) for thread, (key, store, _) in self._all_workers.items()]
            entries.extend(self._sync.items())
            scopes = [scope for _, _, scope in self._all_workers.values()] + list(self._scopes.values())
            preflights = list(self._preflights.items())
            scopes.extend(scope for _, scope in preflights)
            for scope in scopes:
                scope.stop()
        # Never join while holding the admission lock needed by worker finally.
        flushers = [(scope, scope.start_tail_flush(deadline)) for scope in scopes]
        for scope, thread in flushers:
            if thread is not None:
                thread.join(max(0, deadline - time.monotonic()))
                if thread.is_alive():
                    scope.flush_incomplete = True
            if scope.flush_incomplete:
                import logging
                logging.getLogger(__name__).warning('shutdown_tail_flush_incomplete')
        # A timed-out flusher remains managed. A session interrupt serializes
        # behind any in-flight commit; we never pretend its disk thread stopped.
        for (_, conversation_id, task_id), (_, store) in entries:
            try:
                store.interrupt_task(conversation_id, task_id, "服务停止导致任务中断")
            except (ValueError, OSError, KeyError):
                store.execution_disabled.add(conversation_id)
                store._diagnose(store._path_for_id(conversation_id) or store._new_path(conversation_id),
                    "recovery_write_failed", "关闭时保存失败，请检查存储并在下次启动扫描", task_id)
        for _, (thread, _) in entries:
            if isinstance(thread, threading.Thread) and thread is not threading.current_thread():
                thread.join()
            elif isinstance(thread, threading.Event):
                thread.wait()
        for finished, _ in preflights:
            finished.wait()
        # A parent can have taken its drain snapshot before the flusher was
        # registered. Shutdown itself owns these joins and the reopen fence.
        for _, thread in flushers:
            if thread is not None and thread is not threading.current_thread():
                thread.join()
        with self._lock:
            self._shutting_down = False


runtime = ConversationTaskRuntime()
