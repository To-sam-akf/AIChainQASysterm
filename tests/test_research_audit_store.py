"""p3 actual graph boundaries and hostile local reads; fake services only."""
import copy
import json
import shutil
from types import SimpleNamespace

import pytest

from aika.conversation_store import ConversationStore, ConversationConflictError
from aika.research_audit_store import PREFIX, query_selection_audits, resolve_audit_note
from aika.research_checkpoint import ResearchUpdates
from aika.research_context import ContextBudgetExhausted
from aika.research_plan import digest
from aika.research_recovery import read_graph_checkpoint
from aika.research_runtime import ResearchPersistenceError, TaskResearchRuntime
from aika.research_state import ArtifactEntry, revised
from aika.research_workspace import WorkspaceError
from tests.p0_harness import offline_scope
from tests.support.resume import setup, run_until

pytestmark = pytest.mark.usefixtures("enabled_research_resume")


@pytest.fixture(scope="module")
def seed(tmp_path_factory):
    directory = tmp_path_factory.mktemp("p3-seed")
    with offline_scope(directory):
        store, cid, engine, runtime = setup(directory / "conversations")
        requests = []
        for name in ("chat_messages", "chat_text"):
            original = getattr(engine.llm_client, name)
            def record(*args, _original=original, **kwargs):
                requests.append(digest({"args": list(args), "kwargs": kwargs}))
                return _original(*args, **kwargs)
            setattr(engine.llm_client, name, record)
        run_until(store, cid, engine, runtime, "generate_answer")
        engine.close()
    return directory / "conversations", cid, requests


@pytest.fixture
def sample(tmp_path, seed):
    directory, cid, requests = seed
    shutil.copytree(directory, tmp_path / "conversations")
    with offline_scope(tmp_path):
        store = ConversationStore(tmp_path / "conversations")
        runtime = TaskResearchRuntime.from_checkpoint(store, cid, "research", source_status=lambda _: "valid")
        graph = read_graph_checkpoint(store, runtime.state())
        runtime.restore_session(graph)
        runtime.actual_request_digests = requests
        yield store, cid, runtime, graph


def files(directory):
    return {str(p.relative_to(directory)): p.read_bytes() for p in directory.rglob("*") if p.is_file()}


def note_for(runtime, stage="context"):
    return runtime.audits._previous(stage)


def material(runtime):
    note = note_for(runtime, "final_selection")
    audit = note["audit"]
    card = next(c for c in audit["cards"] if c["card_key"] == audit["final_card_keys"][0])
    ref = note["bindings"]["candidates"][card["primary_id"]]
    return runtime.audits._read(ref), ref


def observe(runtime, materials=None, *, cards=(), failure=None):
    data = {"evidence_cards": list(cards), "research_context": {"artifacts": materials or []}}
    kwargs = {"messages": [{"role": "user", "content": json.dumps(data, ensure_ascii=False)}]}
    with runtime.using("generate_answer"):
        runtime.audits.context((), kwargs, role="answer", method="synthetic_request", failure=failure)
    return note_for(runtime)


def forged_view(runtime, note):
    state = runtime.state()
    key = note["artifact_id"]
    entry = ArtifactEntry.model_validate({**state.manifest[key].model_dump(), "content_hash": digest(note)})
    return revised(state, manifest={**state.manifest, key: entry})


def test_real_boundaries_trace_request_and_input_revision(sample):
    store, cid, runtime, graph = sample
    result = query_selection_audits(store, cid, "research")
    assert {row["content"]["audit"]["identity"]["stage"] for row in result["audits"]} == {"review", "final_selection", "context"}
    assert all(row["content"]["audit"]["identity"]["input_revision"] < runtime.state().revision for row in result["audits"])
    context = note_for(runtime)
    assert context["request"]["generation_id"] == graph["generation_id"]
    assert context["request"]["status"] == "assembled"
    assert context["request"]["digest"] in runtime.actual_request_digests
    assert any(v["kind"] == "original" for v in context["audit"]["context"])
    assert all("statement" not in step for step in graph["summary_metadata"]["selection_trace"])
    assert all(m["boundary_ms"] >= m["total_ms"] and m["bytes"] > 0 for m in runtime.audits.metrics)
    assert any(m.get("checkpoint_commit_ms", 0) > 0 for m in runtime.audits.metrics)


def test_query_and_artifact_get_are_read_only_and_redacted(sample, monkeypatch):
    store, cid, runtime, _ = sample
    from aika import api, api_deps
    from fastapi.testclient import TestClient
    monkeypatch.setattr(api_deps, "_cached_qa_engine", lambda: pytest.fail("read initialized engine"))
    api.app.dependency_overrides[api.get_conversation_store] = lambda: store
    before = files(store.directory)
    try:
        for _ in range(2):
            result = query_selection_audits(store, cid, "research", stage="context")
            key = result["audits"][0]["artifact_id"]
            response = TestClient(api.app).get(f"/api/conversations/{cid}/tasks/research/artifacts/{key}")
            assert response.status_code == 200
            assert "user_prompt" not in response.text and "system_prompt" not in response.text
            assert response.json()["content"]["audit"]["identity"]["stage"] == "context"
    finally:
        api.app.dependency_overrides.clear()
    assert files(store.directory) == before


@pytest.mark.parametrize("damage", ["missing", "hash"])
def test_dependency_damage_is_rejected(sample, damage):
    store, cid, runtime, _ = sample
    _, key = material(runtime)
    path = store.workspace.object_path(cid, "research", runtime.state().manifest[key].content_hash)
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"{}")
    with pytest.raises(WorkspaceError):
        query_selection_audits(store, cid, "research", stage="context")


@pytest.mark.parametrize("status", ["deleted", "stale", "unavailable", "forbidden"])
def test_source_policy_rejects_audit_dependency(sample, status):
    store, cid, runtime, _ = sample
    # Add source metadata to an isolated synthetic view; never rewrite history.
    note = note_for(runtime)
    state = runtime.state()
    key = note["artifact_id"]
    source = {"source_id": "test-private-source", "version": "1", "content_hash": "1" * 64}
    entry = ArtifactEntry.model_validate({**state.manifest[key].model_dump(), "source_dependencies": [source]})
    private = revised(state, manifest={**state.manifest, key: entry})
    turn = copy.deepcopy(store.task(cid, "research"))
    turn["research"] = private.model_dump(mode="json")
    original = store.task
    store.task = lambda c, t: turn if (c, t) == (cid, "research") else original(c, t)
    with pytest.raises(ConversationConflictError, match="source_"):
        store.read_research_artifact(cid, "research", key, source_status=lambda _: status)


def test_identity_and_missing_are_not_factual_context(sample):
    _, _, runtime, _ = sample
    data, ref = material(runtime)
    identity = {k: v for k, v in data.items() if k not in {"evidence", "evidence_span", "text"}}
    identity["evidence_uid"] = runtime.state().manifest[ref].evidence_uid
    note = observe(runtime, [{"artifact_id": ref, "content": identity}])
    assert {v["kind"] for v in note["audit"]["context"]} <= {"identity_only", "missing"}
    assert not any(v["observation_ids"] for v in note["audit"]["context"])
    assert note["audit"]["gaps"] and note["bindings"]["gaps"]


def test_inline_original_is_observed_after_workspace_deduplication(sample):
    _, _, runtime, _ = sample
    data, _ = material(runtime)
    note = observe(runtime, cards=[data])
    assert any(v["kind"] == "original" for v in note["audit"]["context"])


def test_verified_summary_loss_has_locatable_gap_without_hidden_metadata(sample):
    _, _, runtime, _ = sample
    data, ref = material(runtime)
    uid = runtime.state().manifest[ref].evidence_uid
    owner = runtime.state().manifest[ref].plan_item_id
    key = runtime.session.artifacts.add(owner, "note", "summarize", {
        "statement": "只有公司名称", "status": "verified", "evidence_refs": [uid],
        "source_scope": [{"evidence_uid": uid}], "validation": {"errors": [], "semantic": {"status": "pass"}}}, [ref])
    runtime.save_artifacts()
    summary = runtime.audits._read(key)
    note = observe(runtime, [{"artifact_id": key, "content": summary}])
    assert any(v["kind"] == "verified_summary" for v in note["audit"]["context"])
    assert any(g["code"] == "summary_support_lost" for g in note["audit"]["gaps"])
    observations = [o for o in note["audit"]["observations"] if o["stage"] == "context"]
    assert all(not f["present"] for o in observations for f in o["fields"] if f["name"] in {"company", "period", "published_at"})


def test_multi_source_summary_identity_does_not_union_passages(sample):
    _, _, runtime, _ = sample
    _, ref = material(runtime)
    uid = runtime.state().manifest[ref].evidence_uid
    owner = runtime.state().manifest[ref].plan_item_id
    key = runtime.session.artifacts.add(owner, "note", "summarize", {
        "statement": "无法逐原文归属的组合摘要", "status": "verified", "evidence_refs": [uid, "1" * 64],
        "validation": {"errors": [], "semantic": {"status": "pass"}}}, [ref])
    runtime.save_artifacts()
    note = observe(runtime, [{"artifact_id": key, "content": runtime.audits._read(key)}])
    assert any(v["kind"] == "identity_only" for v in note["audit"]["context"])
    assert not any(v["observation_ids"] for v in note["audit"]["context"])


def test_budget_gap_records_real_count_and_blocks_success(sample):
    _, _, runtime, _ = sample
    error = ContextBudgetExhausted("over budget", {"count": 300, "available": 100, "count_kind": "estimated"})
    note = observe(runtime, failure=error)
    assert note["request"]["status"] == "assembly_failed"
    assert any(g["code"] == "context_budget_exceeded" and g["constraint"]["attempted"] == 300 for g in note["audit"]["gaps"])
    with pytest.raises(ResearchPersistenceError):
        runtime.audits.before_finalize("answer", {"status": "pass"})


@pytest.mark.parametrize("defect", ["gap_binding", "candidate_hash", "projection_pointer", "task"])
def test_resolver_rejects_fabricated_bindings(sample, defect):
    _, _, runtime, _ = sample
    note = copy.deepcopy(observe(runtime))
    if defect == "gap_binding":
        note["bindings"]["gaps"] = []
    elif defect == "candidate_hash":
        note["audit"]["candidates"][0]["object_hash"] = "1" * 64
    elif defect == "projection_pointer":
        binding = next(iter(note["bindings"]["observations"].values()))
        field = next(iter(binding["fields"].values()))
        field["pointer"] = "/does_not_exist"
    else:
        note["audit"]["identity"]["task_id"] = "other-task"
    state = forged_view(runtime, note)
    with pytest.raises((ValueError, KeyError)):
        resolve_audit_note(note, state, read=runtime.audits._read)


@pytest.mark.parametrize("boundary", ["object", "reference"])
def test_failed_audit_object_write_has_no_reference_or_later_call(sample, monkeypatch, boundary):
    store, cid, runtime, _ = sample
    before = store.task(cid, "research")
    original = store.save_research_object
    def fail(c, t, **kwargs):
        if kwargs["value"].get("type") == "coverage_selection_audit_note":
            raise OSError("injected disk error")
        return original(c, t, **kwargs)
    if boundary == "object":
        monkeypatch.setattr(store, "save_research_object", fail)
    else:
        def failed_reference(*args, **kwargs):
            raise OSError("injected reference failure")
        monkeypatch.setattr(store, "commit_research_transition", failed_reference)
    with pytest.raises(ResearchPersistenceError):
        observe(runtime)
    after = store.task(cid, "research")
    assert after == before
    assert runtime.fatal_error is not None
    assert runtime.audits.metrics[-1]["failed"]


def test_legacy_missing_marker_is_unknown_without_rewrite(tmp_path):
    from tests.support.workspace import query_store
    store, cid, _ = query_store(tmp_path)
    before = files(tmp_path)
    assert query_selection_audits(store, cid, "task") == {"status": "legacy/unknown", "version": None, "audits": []}
    assert files(tmp_path) == before


def test_audit_contract_is_frozen_and_unknown_versions_rejected(sample):
    _, _, runtime, _ = sample
    state = runtime.state()
    from aika.research_state import validate_successor, config_fingerprint
    config = {k: v for k, v in state.effective_config.items() if k not in {"selection_audit_version", "final_selection_version", "publication_contract_version"}}
    changed = revised(state, revision=state.revision + 1, effective_config=config, config_fingerprint=config_fingerprint(config))
    with pytest.raises(ValueError, match="Frozen"):
        validate_successor(state, changed)
    for bad in (True, 2, "1"):
        config = {**state.effective_config, "selection_audit_version": bad}
        with pytest.raises(ValueError):
            revised(state, effective_config=config, config_fingerprint=config_fingerprint(config))


def test_request_audit_failure_is_not_optional_model_fallback(sample, monkeypatch):
    _, _, runtime, _ = sample
    from aika.agents.centralized import CentralLLMBudget, CentralizedCoordinator
    client = SimpleNamespace(chat_json=lambda **_: pytest.fail("physical call after failed audit"))
    budget = CentralLLMBudget(client, max_calls=12, research_runtime=runtime)
    coordinator = CentralizedCoordinator(SimpleNamespace(), llm_budget=budget, llm_options={})
    monkeypatch.setattr(runtime, "prepare_call", lambda kwargs: kwargs)
    def rejected(*args, **kwargs):
        raise ResearchPersistenceError("audit failed")
    monkeypatch.setattr(runtime.audits, "context", rejected)
    with pytest.raises(ResearchPersistenceError):
        coordinator._safe_json(role="reviewer", system_prompt="system", user_prompt="{}")


def test_snapshot_hashes_audits_without_loading_their_json_bodies(sample, monkeypatch):
    store, cid, runtime, _ = sample
    hashes = {e.content_hash for e in runtime.state().manifest.values() if e.purpose == "coverage"}
    original = store.workspace.read
    def checked(c, t, value):
        assert value not in hashes, "ordinary snapshot decoded an audit body"
        return original(c, t, value)
    monkeypatch.setattr(store.workspace, "read", checked)
    captured = store.capture(cid)
    assert not captured["turns"][0]["recovery"]["read_only"]
    key = next(iter(hashes))
    path = store.workspace.object_path(cid, "research", key)
    path.write_bytes(b"{}")
    assert store.capture(cid)["turns"][0]["recovery"]["read_only"]


def test_final_report_binds_audits_verification_and_gaps(sample):
    store, cid, runtime, _ = sample
    from aika.conversation_tasks import ConversationTaskRuntime
    from aika.qa_engine import QAEngine
    from tests.support.resume import CountedIndex, CountedModel
    store.recover_tasks()
    saved = runtime.state()
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=CountedIndex(), llm_client=CountedModel())
    try:
        ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
            expected_checkpoint_id=saved.checkpoint_id, expected_revision=saved.revision, source_status=lambda _: "valid")
        state = runtime.state()
        assert state.status == "completed"
        final = store.read_research_artifact(cid, "research", state.report_artifact_id)
        deps = state.manifest[state.report_artifact_id].artifact_dependencies
        assert set(final["selection_audit_refs"]) <= set(deps)
        assert set(final["gap_refs"]) <= set(deps)
        assert sum(key.startswith(PREFIX) for key in final["selection_audit_refs"]) == 3
        assert engine.llm_client.counts["answer"] == 0
    finally:
        engine.close()


def test_no_model_request_does_not_invent_context_observations(sample):
    _, _, runtime, _ = sample
    with runtime.using("generate_answer"):
        runtime.audits.context((), {}, method="deterministic")
    note = note_for(runtime)
    assert note["request"]["status"] == "no_model_request"
    assert note["audit"]["context"] is None


def test_checkpoint_gate_rejects_missing_or_mixed_chain(sample):
    _, _, runtime, graph = sample
    from aika.research_audit_store import validate_audit_transition
    state = runtime.state()
    key = state.graph_checkpoint_ref
    envelope = runtime.store.workspace.read(runtime.cid, runtime.tid, state.manifest[key].content_hash)
    for defect in ("missing", "mixed"):
        broken = copy.deepcopy(envelope)
        refs = broken["state"]["runtime_metadata"]["selection_audits"]
        if defect == "missing":
            refs.pop("context")
        else:
            refs["final_selection"] = refs["review"]
        before = state.model_copy(update={"checkpoint_id": "prior-checkpoint"})
        with pytest.raises(ValueError):
            validate_audit_transition(before, state, read=lambda ref: broken if ref == key else runtime.audits._read(ref))


def test_cross_conversation_and_invalid_field_binding_are_rejected(sample):
    store, cid, runtime, _ = sample
    from aika.conversation_store import ConversationNotFoundError
    other = store.create()["id"]
    with pytest.raises(ConversationNotFoundError):
        query_selection_audits(store, other, "research")
    note = copy.deepcopy(note_for(runtime))
    binding = next(iter(note["bindings"]["observations"].values()))
    field = next(iter(binding["fields"].values()))
    field["artifact_id"] = note["bindings"]["previous"]
    with pytest.raises(ValueError, match="unrelated"):
        resolve_audit_note(note, forged_view(runtime, note), read=runtime.audits._read)


def test_missing_required_cell_is_not_a_self_validating_scope(sample):
    _, _, runtime, _ = sample
    note = copy.deepcopy(note_for(runtime))
    note["audit"]["scope"]["cells"] = []
    with pytest.raises(ValueError):
        resolve_audit_note(note, forged_view(runtime, note), read=runtime.audits._read)


def test_final_verification_cannot_borrow_another_generation(sample):
    _, _, runtime, _ = sample
    from aika.research_audit_store import validate_final_audits
    options = runtime.audits.before_finalize("answer", {"status": "pass"})
    runtime.save_artifacts()
    final = {"answer": "answer", "selection_audit_refs": options["audit_dependencies"], "gap_refs": options["audit_gap_refs"]}
    verification_ref = options["audit_dependencies"][-1]
    original = runtime.audits._read
    for defect in ("generation_id", "selection_audit_refs"):
        data = copy.deepcopy(original(verification_ref))
        data[defect] = "another-generation" if defect == "generation_id" else []
        with pytest.raises(ValueError):
            validate_final_audits(final, runtime.state(), refs=runtime.audits.refs,
                read=lambda ref: data if ref == verification_ref else original(ref))


def test_uncertain_audit_commit_never_reports_success(sample, monkeypatch):
    store, cid, runtime, _ = sample
    from aika import conversation_store
    from aika.research_workspace import CommitUncertainError
    before = runtime.state()
    original = conversation_store.atomic_write
    def uncertain(*args, **kwargs):
        original(*args, **kwargs)
        raise CommitUncertainError("injected post-replace directory failure")
    monkeypatch.setattr(conversation_store, "atomic_write", uncertain)
    with pytest.raises(ResearchPersistenceError):
        observe(runtime)
    after = runtime.state()
    assert after.revision == before.revision + 1
    assert after.next_node == before.next_node and after.status == "running"
    assert runtime.fatal_error and runtime.audits.metrics[-1]["failed"]


@pytest.mark.fault
def test_cancelled_audit_write_keeps_control_category_and_original_bytes(sample, monkeypatch):
    from aika.research_operations import ExecutionStopped
    store, cid, runtime, _ = sample
    before = files(store.directory)
    def cancelled(*args, **kwargs):
        raise ExecutionStopped('cancelled', 'stopped')
    monkeypatch.setattr(store, 'commit_research_transition', cancelled)
    with pytest.raises(ExecutionStopped):
        observe(runtime)
    assert runtime.fatal_error is None
    assert cid not in store.execution_disabled
    after = files(store.directory)
    # Object-first writes may leave new unreferenced bytes on an aborted CAS;
    # existing objects and the authoritative session must remain unchanged.
    assert all(after.get(path) == data for path, data in before.items())
