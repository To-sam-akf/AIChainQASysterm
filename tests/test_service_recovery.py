"""P8 service lifecycle, admission, durable idempotency and public diagnostics."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import asyncio
import copy
import errno
import json
import threading
import time
from types import SimpleNamespace

import httpx
import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")
from fastapi.testclient import TestClient

from aika import api
from aika.conversation_store import ConversationStore, ConversationConflictError, RecoveryConflict
from aika.conversation_tasks import ConversationTaskRuntime, RecoveryServiceError
from aika.research_operations import OperationBlocked
from aika.research_runtime import TaskResearchRuntime
from tests.test_research_resume_integration import setup, run_until
from tests.test_conversation_roles import request


@pytest.fixture(autouse=True)
def forbid_external_services(tmp_path, monkeypatch):
    from tests.p0_harness import offline_scope
    from aika import conversation_tasks
    runtime = ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    with offline_scope(tmp_path):
        try:
            yield
        finally:
            runtime.shutdown()


def stopped(root, boundary="initial"):
    store, cid, engine, research = setup(root)
    run_until(store, cid, engine, research, boundary)
    store.recover_tasks()
    engine.research_source_status = lambda _: "valid"
    return store, cid, engine


def params(store, cid, request_id="resume"):
    state = store.task(cid, "research")["research"]
    return dict(request_id=request_id, expected_checkpoint_id=state["checkpoint_id"], expected_revision=state["revision"])


def eventually(predicate):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.01)
    raise AssertionError("condition was not reached")


def test_startup_is_local_and_mixed_corruption_is_visible(tmp_path, monkeypatch):
    store, cid, engine, research = setup(tmp_path)
    sibling = copy.deepcopy(store.task(cid, "research"))
    sibling.update(task_id="damaged", research="private-secret")
    payload = store.get(cid)
    payload["turns"].insert(0, sibling)
    store._new_path(cid).write_text(json.dumps(payload))
    (tmp_path / "broken.json").write_text("private-secret not-json")
    bad_path = tmp_path / "conversation_other.json"
    bad_path.write_text(json.dumps({"id": "other", "turns": [{"task_id": "bad", "status": "running", "research": 4}]}))
    before_bad = bad_path.read_bytes()
    def forbidden(*args, **kwargs):
        pytest.fail("startup touched an execution/service entry")
    monkeypatch.setattr(api.QAEngine, "from_env", forbidden)
    monkeypatch.setattr(TaskResearchRuntime, "from_checkpoint", forbidden)
    monkeypatch.setattr(threading.Thread, "start", forbidden)
    assert store.recover_tasks() == 1
    assert store.task(cid, "research")["status"] == "interrupted"
    assert store.task(cid, "damaged") == sibling
    assert bad_path.read_bytes() == before_bad
    first = store._new_path(cid).read_bytes()
    assert store.recover_tasks() == 0
    assert store._new_path(cid).read_bytes() == first
    listed = store.list()
    assert {cid, "other"} <= {row["id"] for row in listed}
    assert store.recovery_diagnostics and "private-secret" not in str(store.recovery_diagnostics)


@pytest.mark.parametrize("damage", ["last_error", "resume_operations", "graph_dto", "events", "status"])
def test_bad_recovery_metadata_does_not_break_readable_turns(tmp_path, damage):
    store, cid, _ = stopped(tmp_path)
    raw = store.get(cid)
    if damage == "graph_dto":
        research = raw["turns"][0]["research"]
        entry = research["manifest"][research["graph_checkpoint_ref"]]
        path = store.workspace.object_path(cid, "research", entry["content_hash"])
        path.write_text("broken object")
    elif damage == "last_error":
        raw["turns"][0]["research"]["last_error"] = "private-secret"
        store._new_path(cid).write_text(json.dumps(raw))
    elif damage == "resume_operations":
        raw["turns"][0]["resume_operations"] = "private-secret"
        store._new_path(cid).write_text(json.dumps(raw))
    else:
        raw["turns"][0][damage] = ["private-secret"]
        store._new_path(cid).write_text(json.dumps(raw))
    original = store._new_path(cid).read_bytes()
    projected = store.with_research_views(store.get(cid))["turns"][0]["recovery"]
    assert projected["reason_code"] in {"checkpoint_invalid", "object_hash_mismatch"} and not projected["can_resume"]
    assert "private-secret" not in str(projected)
    assert store.recover_tasks() == 0 and store._new_path(cid).read_bytes() == original


def test_resume_threads_and_retransmits_bind_original_attempt(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    original = TaskResearchRuntime.preflight_resume.__func__
    barrier = threading.Barrier(2)
    entered, release = threading.Event(), threading.Event()
    workers = []
    def preflight(cls, *args, **kwargs):
        result = original(cls, *args, **kwargs)
        barrier.wait(timeout=5)
        return result
    def execute(store, cid, tid, engine, research, parameters):
        workers.append(research.attempt_id)
        entered.set()
        assert release.wait(5)
        store.interrupt_task(cid, tid, "test stop")
    monkeypatch.setattr(TaskResearchRuntime, "preflight_resume", classmethod(preflight))
    monkeypatch.setattr(runtime, "_resume_execute", execute)
    baseline = params(store, cid)
    try:
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: runtime.resume(store, cid, "research", engine_factory=lambda: engine, **baseline), range(2)))
        assert sorted(code for _, code in results) == [200, 202]
        assert entered.wait(2) and len(workers) == 1
        attempt = results[0][0]["attempt_id"]
        assert results[1][0]["attempt_id"] == attempt
        alias = {**baseline, "request_id": "second-click"}
        assert runtime.resume(store, cid, "research", engine_factory=lambda: pytest.fail("duplicate initialized engine"), **alias)[0]["attempt_id"] == attempt
        with pytest.raises(RecoveryConflict):
            runtime.resume(store, cid, "research", engine_factory=lambda: engine,
                           **{**baseline, "expected_revision": 0})
    finally:
        release.set()
        runtime.shutdown()
    # Reloading and replaying the request cannot restart a stopped old attempt.
    fresh = ConversationStore(tmp_path)
    again, code = ConversationTaskRuntime().resume(fresh, cid, "research", engine_factory=lambda: pytest.fail("replay initialized engine"), **baseline)
    assert code == 200 and again["attempt_id"] == attempt and again["attempt_status"] == "interrupted"


def test_different_ids_race_to_one_worker_and_stale_version_is_refreshable(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    baseline = params(store, cid)
    entered, release = threading.Event(), threading.Event()
    def execute(store, cid, tid, engine, research, parameters):
        entered.set()
        assert release.wait(5)
        store.interrupt_task(cid, tid, "stop")
    monkeypatch.setattr(runtime, "_resume_execute", execute)
    try:
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda rid: runtime.resume(store, cid, "research", engine_factory=lambda: engine,
                **{**baseline, "request_id": rid}), ["a", "b"]))
        assert sorted(code for _, code in results) == [200, 202]
        assert len({r["attempt_id"] for r, _ in results}) == 1
        assert entered.wait(2)
    finally:
        release.set()
        runtime.shutdown()
    with pytest.raises(RecoveryConflict) as caught:
        runtime.reopen()
        runtime.resume(store, cid, "research", engine_factory=lambda: engine, **{**baseline, "request_id": "stale"})
    assert caught.value.current["revision"] == store.task(cid, "research")["research"]["revision"]


@pytest.mark.parametrize("reason", ["config_incompatible", "budget_exhausted", "source_unavailable", "operation_outcome_unknown", "checkpoint_invalid"])
def test_preflight_failure_is_durable_and_keeps_checkpoint_and_old_failure(tmp_path, monkeypatch, reason):
    store, cid, engine = stopped(tmp_path)
    baseline = params(store, cid)
    before = copy.deepcopy(store.task(cid, "research")["research"])
    def fail(*args, **kwargs):
        raise OperationBlocked(reason, "private-secret")
    monkeypatch.setattr(TaskResearchRuntime, "preflight_resume", fail)
    runtime = ConversationTaskRuntime()
    with pytest.raises(RecoveryServiceError) as caught:
        runtime.resume(store, cid, "research", engine_factory=lambda: engine, **baseline)
    saved = store.task(cid, "research")
    assert saved["status"] == "interrupted" and saved["research"] == before
    assert saved["resume_operations"][-1]["failure"]["reason_code"] == reason
    assert caught.value.payload["failure"]["failure_stage"] == "plan"
    assert "private-secret" not in str(caught.value.payload)
    assert store.recover_tasks() == 0
    replay, code = runtime.resume(ConversationStore(tmp_path), cid, "research", engine_factory=lambda: pytest.fail("duplicate preflight"), **baseline)
    assert code == 200 and replay["failure"]["reason_code"] == reason


def test_worker_start_failure_persists_and_replay_does_not_retry(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    baseline = params(store, cid)
    before = copy.deepcopy(store.task(cid, "research")["research"])
    runtime = ConversationTaskRuntime()
    def fail(thread):
        raise RuntimeError("private-secret")
    monkeypatch.setattr(threading.Thread, "start", fail)
    with pytest.raises(RecoveryServiceError) as caught:
        runtime.resume(store, cid, "research", engine_factory=lambda: engine, **baseline)
    saved = store.task(cid, "research")["research"]
    assert saved["status"] == "failed" and saved["last_error"]["reason_code"] == "worker_start_failed"
    assert saved["checkpoint_id"] == before["checkpoint_id"] and saved["budget"] == before["budget"]
    assert not runtime._all_workers
    replay, code = runtime.resume(store, cid, "research", engine_factory=lambda: pytest.fail("replay retried engine"), **baseline)
    assert code == 200 and replay["attempt_status"] == "failed"
    assert replay["failure"]["safe_next_action"]
    assert "private-secret" not in str(caught.value.payload)


def test_claim_and_compensation_storage_failure_disables_execution(tmp_path, monkeypatch):
    from aika import conversation_store as storage
    store, cid, engine = stopped(tmp_path)
    baseline = params(store, cid)
    original = store._new_path(cid).read_bytes()
    def fail(*args, **kwargs):
        raise OSError(errno.ENOSPC, "private-path")
    monkeypatch.setattr(storage, "atomic_write", fail)
    runtime = ConversationTaskRuntime()
    with pytest.raises(RecoveryServiceError) as caught:
        runtime.resume(store, cid, "research", engine_factory=lambda: engine, **baseline)
    assert caught.value.payload["persisted"] is False
    assert cid in store.execution_disabled and not runtime._all_workers
    assert store._new_path(cid).read_bytes() == original
    assert "private-path" not in str(caught.value.payload)


def test_shutdown_commits_before_wait_and_blocks_late_results(tmp_path):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    entered, release = threading.Event(), threading.Event()
    original = engine.answer_question
    def answer(*args, **kwargs):
        entered.set()
        assert release.wait(5)
        return original(*args, **kwargs)
    engine.answer_question = answer
    runtime.resume(store, cid, "research", engine_factory=lambda: engine, **params(store, cid))
    assert entered.wait(2)
    closer = threading.Thread(target=runtime.shutdown)
    closer.start()
    try:
        eventually(lambda: store.task(cid, "research")["status"] == "interrupted")
        before = store._new_path(cid).read_bytes()
        assert closer.is_alive()
        with pytest.raises(ConversationConflictError):
            runtime.submit(store, cid, request("another"), engine, lambda _: None, lambda c: c)
    finally:
        release.set()
        closer.join(10)
    assert not closer.is_alive() and not runtime._all_workers
    assert store._new_path(cid).read_bytes() == before


def test_http_resume_validation_replay_completed_and_diagnostics(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    monkeypatch.setattr(api, "_cached_conversation_store", lambda: store)
    app = api.create_app()
    app.dependency_overrides[api.get_conversation_store] = lambda: store
    app.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: engine
    monkeypatch.setattr(api.QAEngine, "from_env", lambda: pytest.fail("lifespan constructed engine"))
    baseline = params(store, cid)
    url = f"/api/conversations/{cid}/tasks/research/resume"
    with TestClient(app) as client:
        assert client.post(url, json={**baseline, "expected_revision": True}).status_code == 422
        assert client.post(url, json={**baseline, "request_id": "../bad"}).status_code == 422
        first = client.post(url, json=baseline)
        assert first.status_code == 202, first.text
        eventually(lambda: store.task(cid, "research")["status"] == "completed")
        second = client.post(url, json=baseline)
        assert second.status_code == 200 and second.json()["attempt_id"] == first.json()["attempt_id"]
        assert client.post(url, json={**baseline, "expected_revision": 0}).status_code == 409
        completed_before = copy.deepcopy(store.task(cid, "research")["research"])
        terminal_request = {**baseline, "request_id": "terminal", "expected_checkpoint_id": "obsolete", "expected_revision": 0}
        assert client.post(url, json=terminal_request).status_code == 200
        assert client.post(url, json={**terminal_request, "expected_revision": 1}).status_code == 409
        assert store.task(cid, "research")["research"] == completed_before
        (tmp_path / "broken.json").write_text("private-secret")
        listed = client.get("/api/conversations").json()
        assert listed["recovery_diagnostics"] and "private-secret" not in str(listed)
        assert client.post(url.replace("research/resume", "missing/resume"), json=baseline).status_code == 404


def test_shutdown_waits_for_engine_preflight_before_resources_can_close(tmp_path):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    entered, release = threading.Event(), threading.Event()
    before = copy.deepcopy(store.task(cid, "research")["research"])
    def factory():
        entered.set()
        assert release.wait(5)
        return engine
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(runtime.resume, store, cid, "research", engine_factory=factory, **params(store, cid))
        assert entered.wait(2)
        closer = threading.Thread(target=runtime.shutdown)
        closer.start()
        try:
            eventually(lambda: runtime._closed)
            assert closer.is_alive()
        finally:
            release.set()
            closer.join(5)
        with pytest.raises(RecoveryServiceError):
            future.result(5)
        assert not closer.is_alive() and not runtime._all_workers and not runtime._preflights
    assert store.task(cid, "research")["research"] == before


def test_synchronous_shutdown_uses_completion_event_and_retains_interrupted(tmp_path, monkeypatch):
    from aika.task_lifecycle import current_lifecycle
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    entered, allow_interrupt = threading.Event(), threading.Event()
    def answer(*args, **kwargs):
        entered.set()
        assert current_lifecycle.get().stopping.wait(5)
        raise OperationBlocked("transient_error", "stopped")
    engine.answer_question = answer
    original = store.interrupt_task
    def interrupt(*args, **kwargs):
        assert allow_interrupt.wait(5)
        return original(*args, **kwargs)
    monkeypatch.setattr(store, "interrupt_task", interrupt)
    baseline = params(store, cid)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(runtime.execute_research_checkpoint, store, cid, "research", engine,
            expected_checkpoint_id=baseline["expected_checkpoint_id"], expected_revision=baseline["expected_revision"])
        assert entered.wait(2)
        closer = threading.Thread(target=runtime.shutdown)
        closer.start()
        try:
            with pytest.raises(OperationBlocked):
                future.result(5)
            # The executor's worker thread stays alive; shutdown must wait for
            # the execution completion event, not join that reusable thread.
            allow_interrupt.set()
            closer.join(5)
            assert not closer.is_alive()
            assert store.task(cid, "research")["status"] == "interrupted"
        finally:
            allow_interrupt.set()
            closer.join(5)


def test_management_processing_is_managed_and_shutdown_keeps_safe_action(tmp_path, monkeypatch):
    from aika.knowledge_base import KnowledgeBase
    from tests.test_conversation_roles import FakeEngine
    store = ConversationStore(tmp_path)
    cid = store.create()["id"]
    runtime = ConversationTaskRuntime()
    service = KnowledgeBase(SimpleNamespace())
    entered, release = threading.Event(), threading.Event()
    children = []
    def process(*args):
        children.append(threading.current_thread())
        entered.set()
        assert release.wait(5)
    service.process = process
    document = {"document_id": "a"*32, "title": "资料", "status": "processing", "pending_version": 1}
    service.get = lambda _: document
    monkeypatch.setattr(api, "knowledge_base", lambda: service)
    def handler(question):
        service.start(document["document_id"], 1)
        return {"answer": "已接收", "knowledge_document": document}
    turn = runtime.submit(store, cid, request("收录 https://example.com"), FakeEngine(), handler, lambda c: c)
    assert entered.wait(2)
    eventually(lambda: any(op["status"] == "succeeded" for op in store.task(cid, turn["task_id"])["management_ledger"]["operations"]))
    closer = threading.Thread(target=runtime.shutdown)
    closer.start()
    try:
        eventually(lambda: store.task(cid, turn["task_id"])["status"] == "blocked")
        assert closer.is_alive() and not children[0].daemon
        view = store.research_view(cid, turn["task_id"])
        assert view["reason_code"] in {"source_unavailable", "operation_outcome_unknown"}
        assert "重新提交" not in view["safe_next_action"] and "核对" in view["safe_next_action"]
    finally:
        release.set()
        closer.join(5)
    assert not closer.is_alive() and not children[0].is_alive()


def test_original_request_keeps_attempt_after_another_resume(tmp_path):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    first = params(store, cid, "bad-config")
    engine.multi_agent_max_llm_calls += 1
    with pytest.raises(RecoveryServiceError):
        runtime.resume(store, cid, "research", engine_factory=lambda: engine, **first)
    original_attempt = store.task(cid, "research")["research"]["attempt_id"]
    engine.multi_agent_max_llm_calls -= 1
    try:
        runtime.resume(store, cid, "research", engine_factory=lambda: engine, **params(store, cid, "fixed-config"))
        eventually(lambda: store.task(cid, "research")["status"] == "completed")
        replay, code = runtime.resume(store, cid, "research", engine_factory=lambda: pytest.fail("replay"), **first)
        assert code == 200 and replay["attempt_id"] == original_attempt
        assert replay["status"] == "completed" and replay["attempt_status"] == "interrupted"
        assert replay["failure"]["reason_code"] == "config_incompatible"
    finally:
        runtime.shutdown()


def test_offline_config_projection_needs_no_clients_or_context_env(monkeypatch):
    from aika.research_recovery import local_config_from_env
    monkeypatch.delenv("QA_RESEARCH_CONTEXT_WINDOW", raising=False)
    monkeypatch.setenv("LLM_API_KEY", "replace-me")
    monkeypatch.setenv("LLM_MODEL", "configured-name-without-client")
    result = local_config_from_env()
    assert result["model_id"] == "offline" and result["context_window"] == 32768


def test_corrupt_active_resume_requests_are_safe_and_stop_event_waiting(tmp_path):
    store, cid, engine, research = setup(tmp_path)
    payload = store.get(cid)
    payload["turns"][0]["research"]["resume_requests"] = "private-secret"
    store._new_path(cid).write_text(json.dumps(payload))
    store.recover_tasks()
    assert store.task_status(cid, store.task(cid, "research")) == "interrupted"
    with pytest.raises(RecoveryConflict) as caught:
        store.check_resume(cid, "research", request_id="new", expected_checkpoint_id="obsolete", expected_revision=0)
    assert "private-secret" not in str(caught.value.current)
    assert caught.value.current["status"] == "interrupted"


@pytest.mark.parametrize("boundary,allowed", [("initial", False), ("verify_answer", True)])
def test_no_model_budget_blocks_research_but_allows_saved_publish(tmp_path, boundary, allowed):
    store, cid, engine, research = setup(tmp_path)
    run_until(store, cid, engine, research, boundary)
    state = research.state()
    # Local reservations consume the frozen balance without any external call.
    for index in range(state.budget.remaining_calls):
        research.operations.prepare("llm_call", "reserve-test", state.next_node, state.round_index,
            {"index": index}, role="answer", method="chat_text", calls_reserved=1)
    store.interrupt_task(cid, "research", "test budget boundary")
    assert store.task(cid, "research")["research"]["budget"]["calls_reserved"] == state.budget.limits.max_calls
    view = store.research_view(cid, "research")
    assert view["can_resume"] is allowed
    engine.research_source_status = lambda _: "valid"
    runtime = ConversationTaskRuntime()
    try:
        if allowed:
            before = engine.llm_client.counts.copy()
            runtime.resume(store, cid, "research", engine_factory=lambda: engine, **params(store, cid))
            eventually(lambda: store.task(cid, "research")["status"] == "completed")
            assert engine.llm_client.counts == before
        else:
            with pytest.raises(RecoveryServiceError) as caught:
                runtime.resume(store, cid, "research", engine_factory=lambda: engine, **params(store, cid))
            assert caught.value.payload["failure"]["reason_code"] == "budget_exhausted"
    finally:
        runtime.shutdown()


def test_initial_worker_cannot_silently_exit_when_failure_state_is_corrupt(tmp_path):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    def broken(*args, **kwargs):
        payload = store.get(cid)
        payload["turns"][-1]["research"]["last_error"] = "private-secret"
        store._new_path(cid).write_text(json.dumps(payload))
        raise RuntimeError("private-secret")
        yield
    engine.answer_question_stream = broken
    turn = runtime.submit(store, cid, request("another research", request_id="new"), engine, lambda _: None, lambda c: c)
    eventually(lambda: not runtime._all_workers)
    assert cid in store.execution_disabled
    assert store.recovery_diagnostics[-1]["reason_code"] == "recovery_write_failed"
    assert "private-secret" not in str(store.recovery_diagnostics)
    assert store.research_view(cid, turn["task_id"])["effective_status"] == "interrupted"


def test_shutdown_before_worker_enters_has_no_unhandled_exception(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    entered, release = threading.Event(), threading.Event()
    original = threading.Thread.start
    unhandled = []
    def delayed_start(thread):
        if thread.name == "conversation-task":
            target = thread._target
            def delayed():
                entered.set()
                assert release.wait(5)
                target()
            thread._target = delayed
        return original(thread)
    monkeypatch.setattr(threading.Thread, "start", delayed_start)
    monkeypatch.setattr(threading, "excepthook", lambda args: unhandled.append(args.exc_type))
    runtime.resume(store, cid, "research", engine_factory=lambda: engine, **params(store, cid))
    assert entered.wait(2)
    closer = threading.Thread(target=runtime.shutdown)
    closer.start()
    try:
        eventually(lambda: store.task(cid, "research")["status"] == "interrupted")
    finally:
        release.set()
        closer.join(5)
    assert not closer.is_alive() and not unhandled and not runtime._all_workers
