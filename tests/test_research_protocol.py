"""P9 public reads, atomic cursors and explicit execution; isolated fake services."""
from contextlib import contextmanager
import json
import shutil
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")
from fastapi.testclient import TestClient

from aika import api, api_deps, api_projection, conversation_tasks
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.research_checkpoint import ResearchUpdates
from aika.research_protocol import public_conversation, public_event, safe_json, last_seq
from aika.research_state import transition, FailureInfo
from tests.p0_harness import offline_scope
from tests.support.recovery import stopped, params, eventually
from tests.support.workspace import query_store, current, artifact


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    runtime = ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    with offline_scope(tmp_path):
        try:
            yield runtime
        finally:
            runtime.shutdown()
            api.app.dependency_overrides.clear()


def client_for(store, engine=None):
    api.app.dependency_overrides[api.get_conversation_store] = lambda: store
    if engine:
        api.app.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: engine
        api.app.dependency_overrides[api.get_qa_engine] = lambda: engine
    return TestClient(api.app)


def blocks(text):
    result = []
    for block in text.split("\n\n"):
        data = next((line[6:] for line in block.splitlines() if line.startswith("data: ")), None)
        kind = next((line[7:] for line in block.splitlines() if line.startswith("event: ")), None)
        if data and kind:
            result.append((kind, json.loads(data)))
    return result


def test_repeated_gets_preserve_files_calls_and_no_worker(tmp_path, monkeypatch, isolated):
    store, cid, engine = stopped(tmp_path)
    client = client_for(store)
    base = f"/api/conversations/{cid}/tasks/research"
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    counts = (engine.llm_client.counts.copy(), engine.rag_index.count)
    monkeypatch.setattr(isolated, "_start_worker", lambda *a: pytest.fail("GET started a worker"))
    monkeypatch.setattr(api_deps, "knowledge_base", lambda: pytest.fail("GET recovered knowledge"))
    monkeypatch.setattr(api_deps, "_cached_qa_engine", lambda: pytest.fail("local snapshot initialized engine"))
    snap = client.get(base + "/research").json()
    for _ in range(3):
        events = client.get(base + "/events?after_seq=0")
        assert events.status_code == 200
        final = blocks(events.text)[-1]
        assert final[0] == "final" and final[1]["turn"]["status"] == "interrupted"
        assert final[1]["snapshot"] == snap
        assert client.get(f"/api/conversations/{cid}/export?format=json").json()["turns"][0]["research_snapshot"] == snap
    assert counts == (engine.llm_client.counts, engine.rag_index.count)
    assert before == {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    assert not isolated._all_workers
    assert "graph_checkpoint" not in json.dumps(snap) and "effective_config" not in snap


def test_only_post_resumes_same_task_and_get_replays_new_attempt(tmp_path, isolated):
    store, cid, engine = stopped(tmp_path)
    client = client_for(store, engine)
    base = f"/api/conversations/{cid}/tasks/research"
    snapshot = client.get(base + "/research").json()
    request = params(store, cid)
    response = client.post(base + "/resume", json=request)
    assert response.status_code == 202, response.text
    assert response.json()["snapshot"]["task_id"] == "research"
    eventually(lambda: store.task(cid, "research")["status"] == "completed")
    counts = (engine.llm_client.counts.copy(), engine.rag_index.count)
    again = client.post(base + "/resume", json=request)
    assert again.status_code == 200 and again.json()["attempt_id"] == response.json()["attempt_id"]
    assert client.post(base + "/resume", json={**request, "expected_revision": 0}).status_code == 409
    replay = blocks(client.get(base + f'/events?after_seq={snapshot["last_seq"]}').text)
    saved = [payload for kind, payload in replay if "seq" in payload]
    assert [e["seq"] for e in saved] == list(range(snapshot["last_seq"] + 1, last_seq(store.task(cid, "research")) + 1))
    assert all(e["task_id"] == "research" for e in saved)
    assert replay[-1][1]["snapshot"]["status"] == "completed"
    assert any(kind == "workspace_updated" and event.get("report_artifact_id") == store.task(cid, "research")["research"]["report_artifact_id"] for kind, event in replay)
    assert next(event for kind, event in reversed(replay) if kind == "task")["outcome"] in {"complete", "partial"}
    assert counts == (engine.llm_client.counts, engine.rag_index.count)
    assert len(store.get(cid)["turns"]) == 1


@pytest.mark.parametrize("status", ["interrupted", "blocked", "failed"])
def test_terminal_stream_finishes_with_status_snapshot(tmp_path, status):
    store, cid, engine = stopped(tmp_path)
    if status != "interrupted":
        # Change fixture before execution, not by replaying any event.
        state = store.task(cid, "research")["research"]
        from aika.research_state import ResearchState
        old = ResearchState.model_validate(state)
        store.resume_research_state(cid, "research", **params(store, cid))
        active = ResearchState.model_validate(store.task(cid, "research")["research"])
        failure = FailureInfo(attempt_id=active.attempt_id, reason_code="transient_error", public_message="安全失败原因", stage=active.next_node)
        terminal = transition(active, status, reason_code="transient_error", public_message="安全失败原因", safe_next_action="检查服务", can_resume=True, error=failure)
        store.commit_research(cid, "research", terminal, attempt_id=active.attempt_id, expected_revision=active.revision)
        assert old.attempt_id != terminal.attempt_id
    client = client_for(store)
    events = blocks(client.get(f"/api/conversations/{cid}/tasks/research/events").text)
    assert events[-2][0] == "research_snapshot"
    assert events[-1][1]["turn"]["status"] == status


def test_atomic_snapshot_then_later_delta_is_replayed_once(tmp_path, monkeypatch):
    store, cid, state = query_store(tmp_path)
    old_seq = last_seq(store.task(cid, "task"))
    captured = store.capture(cid)
    original = api_projection.redact_deleted_sources
    def race(document):
        monkeypatch.setattr(api_projection, "redact_deleted_sources", original)
        store.update_task(cid, "task", event={"type": "answer_delta", "content": "later"},
            attempt_id=state.attempt_id, expected_revision=state.revision)
        store.interrupt_task(cid, "task", "停止")
        return original(document)
    monkeypatch.setattr(api_projection, "redact_deleted_sources", race)
    snap = public_conversation(store, captured)["turns"][0]["research_snapshot"]
    assert snap["last_seq"] == old_seq and snap["revision"] == state.revision and snap["answer"] == ""
    client = client_for(store)
    events = blocks(client.get(f"/api/conversations/{cid}/tasks/task/events?after_seq={old_seq}").text)
    assert [payload["content"] for kind, payload in events if kind == "answer_delta"] == ["later"]
    assert events[-1][1]["snapshot"]["answer"] == "later"


def save_artifacts(store, cid, state, entries):
    additions = {}
    for key, (payload, sources, kind) in entries.items():
        digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value=payload)
        additions[key] = {**artifact(key, digest), "type": kind, "source_dependencies": [{"content_hash": "a" * 64, **source} for source in sources]}
    store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
        updates=ResearchUpdates(manifest_additions=additions))


def fake_sources(monkeypatch, status):
    @contextmanager
    def connection():
        class Connection:
            def execute(self, sql, args):
                if status == "unavailable":
                    raise RuntimeError("private service diagnostics")
                row = {"document_id": "a" * 32, "active_version": 2 if status == "stale" else 1, "deleted_at": True if status == "deleted" else None, "status": "ready"}
                return SimpleNamespace(fetchall=lambda: [row], fetchone=lambda: row)
        yield Connection()
    monkeypatch.setattr(api_deps, "source_reader", lambda: SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection))))


@pytest.mark.parametrize("status,code", [("valid", 200), ("deleted", 404), ("stale", 409), ("unavailable", 503)])
def test_artifact_scope_source_status_and_delayed_body(tmp_path, monkeypatch, status, code):
    store, cid, state = query_store(tmp_path)
    save_artifacts(store, cid, state, {"note": ({"statement": "body-only"}, [{"source_id": "a" * 32, "version": "1"}], "note"),
        "private": ({"client": "hidden"}, [], "operation_output")})
    fake_sources(monkeypatch, status)
    client = client_for(store)
    base = f"/api/conversations/{cid}/tasks/task"
    before = store._new_path(cid).read_bytes()
    snap = client.get(base + "/research")
    assert snap.status_code == 200 and "body-only" not in snap.text and "private" not in snap.json()["manifest"]
    assert client.get(base + "/artifacts/note").status_code == code
    for missing in ("private", "missing", "..%2Foutside"):
        assert client.get(base + "/artifacts/" + missing).status_code == 404
    other = store.create()["id"]
    assert client.get(base.replace(cid, other) + "/artifacts/note").status_code == 404
    assert store._new_path(cid).read_bytes() == before


def test_deleted_a_does_not_disable_independent_b(tmp_path, monkeypatch):
    store, cid, state = query_store(tmp_path)
    save_artifacts(store, cid, state, {"deleted-a": ({"statement": "sensitive-a"}, [{"source_id": "a" * 32, "version": "1"}], "note"),
        "valid-b": ({"statement": "valid-b-body"}, [], "note")})
    fake_sources(monkeypatch, "deleted")
    client = client_for(store)
    base = f"/api/conversations/{cid}/tasks/task"
    snapshot = client.get(base + "/research").json()
    assert not snapshot["manifest"]["deleted-a"]["available"]
    assert snapshot["manifest"]["valid-b"]["available"]
    assert client.get(base + "/artifacts/valid-b").json()["content"]["statement"] == "valid-b-body"
    assert "sensitive-a" not in client.get(f"/api/conversations/{cid}/export?format=json").text


def test_historical_invalidated_source_does_not_hide_current_valid_report(tmp_path, monkeypatch):
    store, cid, engine = stopped(tmp_path)
    engine.research_source_status = lambda _: "valid"
    ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
        **{k: v for k, v in params(store, cid).items() if k != "request_id"})
    document = store.get(cid)
    turn = document["turns"][0]
    raw = turn["research"]
    before_answer = turn["answer"]
    # Seed a retained historical object: it is deliberately not a dependency of
    # the newly verified report. No transition/worker is inferred from its text.
    digest = store.workspace.put(cid, "research", {"statement": "retired-sensitive-body"})
    owner = raw["plan"]["items"][0]["id"]
    raw["manifest"]["retired-a"] = {"artifact_id": "retired-a", "type": "note", "content_hash": digest,
        "plan_item_id": owner, "stage": "plan", "source_dependencies": [{"source_id": "a" * 32, "version": "1", "content_hash": "a" * 64}]}
    raw["invalidated_artifacts"]["retired-a"] = "source_deleted"
    store._new_path(cid).write_text(json.dumps(document, ensure_ascii=False))
    fake_sources(monkeypatch, "deleted")
    client = client_for(store)
    base = f"/api/conversations/{cid}/tasks/research"
    snap = client.get(base + "/research").json()
    assert snap["status"] == "completed" and snap["answer"] == before_answer and not snap["source_redacted"]
    assert not snap["manifest"]["retired-a"]["available"]
    assert snap["manifest"][raw["report_artifact_id"]]["available"]
    assert client.get(base + "/artifacts/" + raw["report_artifact_id"]).status_code == 200
    assert client.get(base + "/artifacts/retired-a").status_code == 404


def test_unavailable_source_without_knowledge_locator_hides_legacy_content(tmp_path, monkeypatch):
    store = ConversationStore(tmp_path)
    cid = store.create()["id"]
    store.append_turn(cid, {"task_id": "legacy", "status": "completed", "question": "q", "answer": "sensitive-legacy",
        "result": {"evidence_cards": [{"source_id": "a" * 32, "text": "sensitive-legacy"}]}})
    fake_sources(monkeypatch, "unavailable")
    public = public_conversation(store, store.capture(cid))
    assert public["turns"][0]["source_unavailable"]
    assert "sensitive-legacy" not in json.dumps(public)


def test_payload_allowlist_and_credentials_in_legacy_errors():
    assert "test-secret-123" not in str(safe_json({"errors": ["api_key=test-secret-123", "https://user:test-secret-123@example.invalid/path"]}))
    event = public_event({"type": "answer_delta", "seq": 1, "content": "public", "internal_state": {"secret": "hidden"}, "client": object()})
    assert event == {"type": "answer_delta", "seq": 1, "content": "public"}
    assert public_event({"type": "research_state"})["state"] == {}


def test_bad_requests_and_same_session_import_validation(tmp_path):
    store, cid, engine = stopped(tmp_path)
    client = client_for(store, engine)
    base = f"/api/conversations/{cid}/tasks/research"
    for body in ({}, {**params(store, cid), "expected_revision": -1}, {**params(store, cid), "extra": "bad"}):
        assert client.post(base + "/resume", json=body).status_code == 422
    assert client.get(base + "/events?after_seq=-1").status_code == 422
    assert client.get(base + "/events?after_seq=999999").status_code == 422
    assert client.get(base.replace(cid, "invalid!id") + "/research").status_code == 422
    assert client.post(base.replace(cid, "invalid!id") + "/resume", json=params(store, cid)).status_code == 422
    for extra in ({"source_task_id": "research"}, {"source_task_id": "research", "artifact_ids": []},
                  {"source_task_id": "research", "artifact_ids": ["/tmp/path"]}):
        assert client.post(f"/api/conversations/{cid}/messages", json={"question": "new", **extra}).status_code == 422
    other = store.create()["id"]
    result = client.post(f"/api/conversations/{other}/messages", json={"research_enabled": True, "question": "new", "source_task_id": "research", "artifact_ids": ["missing"]})
    assert result.status_code == 404 and not store.get(other)["turns"]


def test_completed_parent_selected_followup_preserves_parent_and_provenance(tmp_path, isolated):
    import copy
    from tests.support.conversations import wait_for
    store, cid, engine = stopped(tmp_path)
    client = client_for(store, engine)
    response = client.post(f"/api/conversations/{cid}/tasks/research/resume", json=params(store, cid))
    assert response.status_code == 202
    parent = wait_for(store, cid, "research", timeout=30)
    assert parent["status"] == "completed", parent.get("error")
    before = copy.deepcopy(parent)
    state = parent["research"]
    selected = next(key for key, entry in state["manifest"].items()
                    if entry["type"] == "note" and entry["stage"] == "summarize")
    old_objects = {path: path.read_bytes() for path in store.workspace.object_path(
        cid, "research", state["manifest"][selected]["content_hash"]).parent.iterdir() if path.is_file()}
    response = client.post(f"/api/conversations/{cid}/messages", json={
        "research_enabled": True,
        "question": "基于选中成果说明浪潮信息的AI服务器业务，保留原文引用与资料不足。",
        "request_id": "post-completion-followup", "thinking_enabled": False,
        "source_task_id": "research", "artifact_ids": [selected]})
    assert response.status_code == 200, response.text[:1000]
    child_id = response.json()["turn"]["task_id"]
    child = wait_for(store, cid, child_id, timeout=30)
    assert child["status"] == "completed", child.get("error")
    assert child_id != "research" and len(store.get(cid)["turns"]) == 2
    assert store.task(cid, "research") == before
    assert all(path.read_bytes() == data for path, data in old_objects.items())
    provenance = child["research"]["import_provenance"][0]
    assert provenance["source_task_id"] == "research" and provenance["selected_ids"] == [selected]
    mapping = provenance["artifact_mapping"]
    assert selected in mapping
    # Every dependency in the parent's selected closure must be imported too.
    closure = set()
    def visit(key):
        if key in closure:
            return
        closure.add(key)
        for dep in state["manifest"][key]["artifact_dependencies"]:
            visit(dep)
    visit(selected)
    assert set(mapping) == closure
    for old_id, new_id in mapping.items():
        entry = child["research"]["manifest"][new_id]
        assert entry["origin_task_id"] == "research" and entry["origin_artifact_id"] == old_id
        assert set(entry["artifact_dependencies"]) == {
            mapping[dep] for dep in state["manifest"][old_id]["artifact_dependencies"]}
    assert provenance["original_citations"] == state["citation_registry"]
    assert child["research"]["report_artifact_id"]


def test_backup_restored_projection_and_original_bytes(tmp_path):
    store, cid, engine = stopped(tmp_path / "source")
    before = {p.relative_to(store.directory): p.read_bytes() for p in store.directory.rglob("*") if p.is_file()}
    shutil.copytree(store.directory, tmp_path / "backup")
    shutil.copytree(tmp_path / "backup", tmp_path / "restored")
    restored = ConversationStore(tmp_path / "restored")
    first = public_conversation(store, store.capture(cid))["turns"][0]["research_snapshot"]
    assert public_conversation(restored, restored.capture(cid))["turns"][0]["research_snapshot"] == first
    assert before == {p.relative_to(store.directory): p.read_bytes() for p in store.directory.rglob("*") if p.is_file()}
    assert before == {p.relative_to(tmp_path / "backup"): p.read_bytes() for p in (tmp_path / "backup").rglob("*") if p.is_file()}
