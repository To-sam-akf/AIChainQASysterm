"""P12 release policy; intentionally does not opt into the recovery fixture."""
import copy
import json

import pytest
from fastapi.testclient import TestClient

from aika import api, conversation_tasks
from aika.conversation_tasks import ConversationTaskRuntime, RecoveryServiceError
from aika.research_recovery import local_config_from_env, resume_enabled
from aika.research_runtime import TaskResearchRuntime
from tests.p0_harness import offline_scope
from tests.test_service_recovery import stopped, params, eventually


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "false")
    with offline_scope(tmp_path):
        yield


def test_default_off_and_not_part_of_frozen_config(monkeypatch):
    monkeypatch.delenv("QA_RESEARCH_RESUME_ENABLED", raising=False)
    assert not resume_enabled()
    before = local_config_from_env()
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "true")
    assert resume_enabled() and local_config_from_env() == before
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "typo")
    assert not resume_enabled()


def test_disabled_http_and_sync_have_no_execution_or_persisted_failure(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path / "sessions")
    runtime = ConversationTaskRuntime()
    raw = store.get(cid)
    raw["turns"][0]["result"]["knowledge_document"] = {"document_id": "a" * 32, "content": "private evidence"}
    store._new_path(cid).write_text(json.dumps(raw))
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    monkeypatch.setattr(api, "_cached_conversation_store", lambda: store)
    app = api.create_app()
    app.dependency_overrides[api.get_conversation_store] = lambda: store
    def forbidden():
        pytest.fail("disabled continuation constructed a client")
    forbidden.cache_clear = lambda: None
    monkeypatch.setattr(api, "_cached_qa_engine", forbidden)
    app.dependency_overrides[api.get_qa_engine_factory] = lambda: forbidden
    with TestClient(app) as client:
        before = store._new_path(cid).read_bytes()
        state = copy.deepcopy(store.task(cid, "research")["research"])
        response = client.post(f"/api/conversations/{cid}/tasks/research/resume", json=params(store, cid))
        assert response.status_code == 503
        assert response.json()["detail"]["failure"]["reason_code"] == "resume_disabled"
        assert "snapshot" not in response.json()["detail"]
        assert "private evidence" not in response.text
        snapshot = store.with_research_views(store.get(cid))["turns"][0]
        assert snapshot["recovery"]["reason_code"] == "resume_disabled"
        assert not snapshot["recovery"]["can_resume"]
        assert snapshot["recovery"]["underlying_recovery"]
        # Ordinary source-checked reads may query the source reader. Test their
        # independent policy after removing this legacy dynamic-source probe.
        raw["turns"][0]["result"].pop("knowledge_document")
        store._new_path(cid).write_text(json.dumps(raw))
        before = store._new_path(cid).read_bytes()
        assert client.get(f"/api/conversations/{cid}/export?format=json").status_code == 200
        assert client.get(f"/api/conversations/{cid}/tasks/research/events?after_seq=0").status_code == 200
        with pytest.raises(RecoveryServiceError):
            runtime.execute_research_checkpoint(store, cid, "research", engine,
                expected_checkpoint_id=state["checkpoint_id"], expected_revision=state["revision"])
        assert store._new_path(cid).read_bytes() == before
        assert not runtime._all_workers and not runtime._preflights and not runtime._sync


@pytest.mark.parametrize("synchronous", [False, True])
def test_gate_checked_again_after_preflight(tmp_path, monkeypatch, synchronous):
    store, cid, engine = stopped(tmp_path)
    baseline = store._new_path(cid).read_bytes()
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "true")
    original = TaskResearchRuntime.preflight_resume.__func__
    def preflight(cls, *args, **kwargs):
        value = original(cls, *args, **kwargs)
        monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "false")
        return value
    monkeypatch.setattr(TaskResearchRuntime, "preflight_resume", classmethod(preflight))
    runtime = ConversationTaskRuntime()
    options = params(store, cid)
    with pytest.raises(RecoveryServiceError):
        if synchronous:
            runtime.execute_research_checkpoint(store, cid, "research", engine,
                expected_checkpoint_id=options["expected_checkpoint_id"], expected_revision=options["expected_revision"])
        else:
            runtime.resume(store, cid, "research", engine_factory=lambda: engine, **options)
    assert store._new_path(cid).read_bytes() == baseline
    assert not runtime._all_workers and not runtime._sync


def test_completed_and_old_request_remain_idempotent_when_disabled(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    runtime = ConversationTaskRuntime()
    original = params(store, cid)
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "true")
    try:
        _, code = runtime.resume(store, cid, "research", engine_factory=lambda: engine, **original)
        assert code == 202
        eventually(lambda: store.task(cid, "research")["status"] == "completed")
        monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "false")
        saved = copy.deepcopy(store.task(cid, "research")["research"])
        calls = engine.llm_client.counts.copy()
        def forbidden():
            pytest.fail("terminal/replayed request initialized an engine")
        assert runtime.resume(store, cid, "research", engine_factory=forbidden, **original)[1] == 200
        latest = params(store, cid, "completed-request")
        assert runtime.resume(store, cid, "research", engine_factory=forbidden, **latest)[1] == 200
        assert runtime.execute_research_checkpoint(store, cid, "research", engine,
            expected_checkpoint_id="obsolete", expected_revision=0) == store.task(cid, "research")["result"]
        assert store.task(cid, "research")["research"] == saved
        assert engine.llm_client.counts == calls
    finally:
        runtime.shutdown()


def test_disabled_projection_preserves_incompatible_reason(tmp_path):
    store, cid, _ = stopped(tmp_path)
    store.local_config = lambda: {"model_id": "another-model"}
    view = store.with_research_views(store.get(cid))["turns"][0]["recovery"]
    assert not view["can_resume"] and view["reason_code"] == "config_incompatible"
    assert not view["resume_enabled"]


def test_api_directory_is_configurable_without_touching_default(tmp_path, monkeypatch):
    api._cached_conversation_store.cache_clear()
    monkeypatch.setenv("CONVERSATION_DATA_DIR", str(tmp_path / "integration"))
    try:
        store = api._cached_conversation_store()
        assert store.directory == tmp_path / "integration"
        assert not store.directory.exists()
        cid = store.create()["id"]
        assert store._new_path(cid).is_file()
    finally:
        api._cached_conversation_store.cache_clear()
