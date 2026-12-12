"""Default conversation P5 integration, isolated storage and input-driven models."""
import json
import shutil
import threading
from pathlib import Path

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.qa_engine import QAEngine
from aika.research_context import ContextBudget, evidence_uid
from aika.research_runtime import selected_artifacts
from aika.research_runtime import DurableArtifacts, TaskResearchRuntime, source_dependencies
from tests.p0_harness import run_baseline
from tests.support.conversations import request, wait_for
from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM


@pytest.mark.parametrize("next_node,scope,expected", [
    (None, "plan", "plan"), ("publish", "plan", "verify_answer"),
    ("publish", "query_wave", "query_wave"), (None, "review", "review"),
])
@pytest.mark.parametrize("status", ["running", "completed"])
def test_event_reuses_active_state_for_stage_without_changing_event_behavior(
        tmp_path, monkeypatch, next_node, scope, expected, status):
    from tests.support.state import seeded
    store, cid, state = seeded(tmp_path, next_node=next_node)
    runtime = TaskResearchRuntime(store, cid, state.task_id, state.attempt_id,
                                  budget=ContextBudget(32768, 4096, 1024, 2048))
    original_events = store.task(cid, state.task_id)["events"]
    original_state, reads = runtime.state, []
    def read():
        reads.append(True)
        return original_state()
    monkeypatch.setattr(runtime, "state", read)
    event = {"type": "role_event", "role_id": "reviewer", "step_id": "stage",
             "status": status, "summary": "核对证据"}
    before = dict(event)
    with runtime.using(scope):
        runtime.event(event)
    assert event == before
    assert len(reads) == 1
    saved = store.task(cid, state.task_id)
    if status == "completed":
        assert saved["research"]["revision"] == state.revision
        assert saved["events"] == original_events
        emitted = runtime.pending_events[0]
    else:
        assert saved["research"]["revision"] == state.revision + 1
        emitted = saved["events"][-1]
        assert emitted["attempt_id"] == state.attempt_id
    assert emitted["stage"] == expected
    if expected == "query_wave":
        assert emitted["assignment_id"] == "stage"


@pytest.mark.parametrize("boundary", ["old_attempt", "interrupted", "stopping"])
def test_event_keeps_active_and_shutdown_guards(tmp_path, boundary):
    from aika.research_operations import OperationBlocked
    from aika.task_lifecycle import ExecutionLifecycle
    from tests.support.workspace import make_store
    store, cid, state = make_store(tmp_path)
    runtime = TaskResearchRuntime(store, cid, state.task_id, state.attempt_id,
                                  budget=ContextBudget(32768, 4096, 1024, 2048))
    lifecycle = ExecutionLifecycle()
    if boundary == "old_attempt":
        runtime.attempt_id = "obsolete-attempt"
    elif boundary == "interrupted":
        store.interrupt_task(cid, state.task_id, "停止")
    else:
        lifecycle.stop()
    before = store._new_path(cid).read_bytes()
    with lifecycle.using(), pytest.raises(OperationBlocked) as error:
        runtime.event({"type": "answer_delta", "content": "迟到正文"})
    assert error.value.reason_code == ("transient_error" if boundary == "stopping" else "checkpoint_invalid")
    assert store._new_path(cid).read_bytes() == before
    assert runtime.pending_events == []


@pytest.mark.parametrize("concurrent", ["delta", "interrupted", "new_attempt", "corrupt_object"])
def test_event_commit_reloads_authority_after_active_check(tmp_path, monkeypatch, concurrent):
    from concurrent.futures import ThreadPoolExecutor
    from aika.conversation_store import ResearchRevisionConflict
    from aika.research_checkpoint import ResearchUpdates
    from aika.research_runtime import ResearchPersistenceError
    from aika.research_operations import ExecutionStopped
    from aika.research_state import ResearchState
    from tests.support.state import seeded
    store, cid, state = seeded(tmp_path)
    runtime = TaskResearchRuntime(store, cid, state.task_id, state.attempt_id,
                                  budget=ContextBudget(32768, 4096, 1024, 2048))
    entered, release = threading.Event(), threading.Event()
    original = runtime.require_active
    def pause():
        active = original()
        entered.set()
        assert release.wait(5)
        return active
    monkeypatch.setattr(runtime, "require_active", pause)
    with ThreadPoolExecutor(max_workers=1) as executor:
        pending = executor.submit(runtime.event, {"type": "answer_delta", "content": "本次"})
        try:
            assert entered.wait(5)
            # event holds runtime.lock here. Store's session lock remains the
            # authority, so another writer must be able to change the session.
            if concurrent == "delta":
                store.merge_research_transition(cid, state.task_id, attempt_id=state.attempt_id,
                    updates=ResearchUpdates(), events=[{"type": "answer_delta", "content": "并发"}])
                with pytest.raises(ResearchRevisionConflict):
                    store.commit_research_transition(cid, state.task_id, attempt_id=state.attempt_id,
                        expected_revision=state.revision, updates=ResearchUpdates(), events=[])
            elif concurrent in {"interrupted", "new_attempt"}:
                store.interrupt_task(cid, state.task_id, "停止")
                if concurrent == "new_attempt":
                    stopped = ResearchState.model_validate(store.task(cid, state.task_id)["research"])
                    resumed = store.resume_research_state(cid, state.task_id, request_id="p6-next-attempt",
                        expected_checkpoint_id=stopped.checkpoint_id, expected_revision=stopped.revision)
                    assert resumed["research"]["attempt_id"] != state.attempt_id
            else:
                digest = state.manifest["ev-a"].content_hash
                store.workspace.object_path(cid, state.task_id, digest).write_bytes(b"corrupted")
            before = store._new_path(cid).read_bytes()
        finally:
            release.set()
        if concurrent == "delta":
            pending.result(timeout=5)
            saved = store.task(cid, state.task_id)
            assert saved["answer"] == "并发本次"
            assert saved["research"]["revision"] == state.revision + 2
            assert [event["seq"] for event in saved["events"]] == list(range(1, len(saved["events"]) + 1))
            assert [event["content"] for event in saved["events"] if event["type"] == "answer_delta"] == ["并发", "本次"]
        else:
            expected = ResearchPersistenceError if concurrent == "corrupt_object" else ExecutionStopped
            with pytest.raises(expected):
                pending.result(timeout=5)
            assert store._new_path(cid).read_bytes() == before


def test_real_task_persists_five_artifacts_and_restores_registry(tmp_path):
    result = run_baseline(tmp_path / "run")
    assert result["independent_evidence"]["covered_cells"] == 11
    directory = tmp_path / "run" / "conversations"
    conversation = json.loads(next(directory.glob("*.json")).read_text())
    state = conversation["turns"][0]["research"]
    assert {entry["type"] for entry in state["manifest"].values()} >= {"evidence", "note", "gap", "draft", "final_result"}
    assert state["budget"]["calls_reserved"] == result["llm_calls"]["total"]
    assert state["budget"]["retrieval_rounds_started"] == 2
    for key, entry in state["manifest"].items():
        if entry["type"] == "note":
            note = ConversationStore(directory).read_research_artifact(conversation["id"], state["task_id"], key)
            assert {"statement", "evidence_refs", "source_dependencies", "as_of_date", "status"} <= note.keys()
    markdown = ConversationStore(directory).export(conversation["id"], "md")[0]
    for citation, uid in state["citation_registry"].items():
        assert f"[{citation}] evidence_uid={uid}" in markdown
    snapshot = {p.relative_to(directory): p.read_bytes() for p in directory.rglob("*") if p.is_file()}
    backup = tmp_path / "backup"
    shutil.copytree(directory, backup)
    restored = ConversationStore(backup)
    turn = restored.task(conversation["id"], state["task_id"])
    assert turn["research"]["citation_registry"] == state["citation_registry"]
    assert not restored.research_view(conversation["id"], state["task_id"])["read_only"]
    assert {p.relative_to(directory): p.read_bytes() for p in directory.rglob("*") if p.is_file()} == snapshot


def test_selected_followup_creates_new_task_and_preserves_parent(tmp_path):
    runtime, store = ConversationTaskRuntime(), ConversationStore(tmp_path)
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=StructuredMultiAgentLLM())
    cid = store.create()["id"]
    first = runtime.submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, lambda _: None, lambda c: c)
    parent = wait_for(store, cid, first["task_id"], timeout=30)
    assert parent["status"] == "completed", parent.get("error")
    selected = next(key for key, entry in parent["research"]["manifest"].items() if entry.get("purpose") == "summary")
    before = json.dumps(parent, ensure_ascii=False, sort_keys=True)
    followup = request("继续核对浪潮信息的AI服务器业务", source_task_id=first["task_id"], artifact_ids=[selected], request_id="selected-followup")
    second = runtime.submit(store, cid, followup, engine, lambda _: None, lambda c: c)
    child = wait_for(store, cid, second["task_id"], timeout=30)
    assert child["status"] == "completed", child.get("error")
    assert child["task_id"] != first["task_id"]
    provenance = child["research"]["import_provenance"][0]
    assert provenance["source_task_id"] == first["task_id"] and provenance["selected_ids"] == [selected]
    assert json.dumps(store.task(cid, first["task_id"]), ensure_ascii=False, sort_keys=True) == before
    from unittest.mock import patch
    with patch("aika.research_runtime.selected_artifacts", side_effect=AssertionError("idempotent replay must not re-import")):
        repeated = runtime.submit(store, cid, followup, engine, lambda _: None, lambda c: c)
    assert repeated["task_id"] == second["task_id"]
    other = store.create()["id"]
    from aika.conversation_store import ConversationNotFoundError
    with pytest.raises(ConversationNotFoundError):
        selected_artifacts(store, other, first["task_id"], [selected])


def test_context_exhaustion_stops_calls_and_preserves_reason(tmp_path):
    model = StructuredMultiAgentLLM()
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=model,
                      research_context_budget=ContextBudget(200, 20, 20, 20))
    store = ConversationStore(tmp_path)
    cid = store.create()["id"]
    turn = ConversationTaskRuntime().submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, lambda _: None, lambda c: c)
    saved = wait_for(store, cid, turn["task_id"])
    assert saved["status"] == "blocked"
    assert saved["research"]["reason_code"] == "budget_exhausted"
    assert saved["research"]["budget"]["calls_reserved"] == 0


def test_nested_query_dependency_blocks_deleted_cached_excerpt(tmp_path):
    from tests.support.workspace import query_store
    from aika.research_checkpoint import ResearchUpdates
    from aika.conversation_store import ConversationConflictError
    store, cid, state = query_store(tmp_path)
    artifacts = DurableArtifacts()
    key = artifacts.add("a", "query_result", "query_wave", {"output": [{
        "semantic_ref_id": "knowledge:" + "a" * 32 + ":1:0", "text": "SECRET"}]})
    entry = artifacts.manifest[key]
    assert entry.source_dependencies[0].source_id == "a" * 32
    store.save_research_object(cid, "task", attempt_id=state.attempt_id, value=artifacts.objects[entry.content_hash])
    store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
                                    updates=ResearchUpdates(manifest_additions={key: entry}))
    with pytest.raises(ConversationConflictError, match="source_deleted"):
        store.read_research_artifact(cid, "task", key, source_status=lambda _: "deleted")


def test_knowledge_source_locators_keep_dependencies_in_each_supported_field():
    for key in ("semantic_ref_id", "chunk_id", "source", "source_title", "source_url", "report_id"):
        dependencies = source_dependencies({key: "knowledge:" + "d"*32 + ":7:0", "evidence": "原文"})
        assert len(dependencies) == 1
        assert dependencies[0].source_id == "d"*32 and dependencies[0].version == "7"
    assert source_dependencies({"source": "knowledge:" + "d"*32})[0].version == "unknown"
    combined = source_dependencies({"semantic_ref_id": "knowledge:" + "a"*32 + ":1:0",
                                    "source_url": "knowledge:" + "b"*32, "evidence": "原文"})
    assert {(source.source_id, source.version) for source in combined} == {("a"*32, "1"), ("b"*32, "unknown")}
    combined = source_dependencies({"document_id": "a"*32, "source_id": "b"*32, "version": "1"})
    assert {(source.source_id, source.version) for source in combined} == {("a"*32, "1"), ("b"*32, "1")}


def test_derived_candidates_cannot_become_original_evidence(tmp_path):
    from tests.support.workspace import query_store
    from aika.research_plan import ResearchPlanSession
    from aika.question_planner import heuristic_plan_question
    from aika.agents.planner import TaskPlanner
    from aika.professional_qa import EvidenceCard
    store, cid, state = query_store(tmp_path)
    runtime = TaskResearchRuntime(store, cid, "task", state.attempt_id, budget=ContextBudget(32768,4096,1024,2048))
    plan = heuristic_plan_question("浪潮信息有哪些AI服务器业务？")
    # Reuse the durable test plan owner without changing its frozen definitions.
    runtime.session = ResearchPlanSession(plan, TaskPlanner().plan(plan.question, plan), plan=state.plan, artifacts=DurableArtifacts())
    dossier = EvidenceCard(citation_id="", kind="dossier", title="摘要", source="模型摘要", evidence="收入翻倍", company="A公司")
    claim = EvidenceCard(citation_id="", kind="claim", title="声明", source="年报", claim_id="claim-1",
                         evidence="模型推断收入翻倍", evidence_span="原文收入100万元", company="A公司")
    entries = runtime.canonical_entries([(dossier, "research"), (claim, "research")])
    assert len(entries) == 1 and entries[0][0].evidence == "原文收入100万元"
    assert not runtime.state().citation_registry
    assert {entry.type for entry in runtime.state().manifest.values()} == {"note", "gap"}


def test_generic_originals_are_registered_and_unrelated_companies_excluded(tmp_path):
    from dataclasses import replace
    class Index(SingleRagIndex):
        def search(self, *args, **kwargs):
            hit = super().search(*args, **kwargs)[0]
            return [hit, replace(hit, chunk_id="generic", company="", text="光模块是光通信器件。"),
                    replace(hit, chunk_id="unrelated", company="英维克", text="英维克生产液冷设备。")]
    runtime, store = ConversationTaskRuntime(), ConversationStore(tmp_path)
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=Index(), llm_client=StructuredMultiAgentLLM())
    cid = store.create()["id"]
    turn = runtime.submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, lambda _:None, lambda c:c)
    saved = wait_for(store, cid, turn["task_id"])
    assert saved["status"] == "completed", saved.get("error")
    records = [store.read_research_artifact(cid, saved["task_id"], key) for key, entry in saved["research"]["manifest"].items()
               if entry["type"] == "evidence"]
    assert any(record.get("company") == "" for record in records)
    assert not any(record.get("company") == "英维克" for record in records)


def test_shutdown_retains_workspace_and_rejects_late_worker(tmp_path):
    entered, released = threading.Event(), threading.Event()
    class Index(SingleRagIndex):
        def search(self, *args, **kwargs):
            entered.set()
            assert released.wait(4)
            return super().search(*args, **kwargs)
    runtime, store = ConversationTaskRuntime(), ConversationStore(tmp_path)
    cid = store.create()["id"]
    engine = QAEngine(data_version="offline-fixture-v1", mode="demo", rag_index=Index(), llm_client=None)
    turn = runtime.submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, lambda _:None, lambda c:c)
    try:
        assert entered.wait(4)
        worker = next(iter(runtime._workers.values()))[0]
        runtime.shutdown()
        saved = store.task(cid, turn["task_id"])
        assert saved["status"] == "interrupted" and saved["research"]["can_resume"]
        revision = saved["research"]["revision"]
    finally:
        released.set()
    worker.join(5)
    assert not worker.is_alive()
    latest = store.task(cid, turn["task_id"])
    assert latest["research"]["revision"] == revision and latest["status"] == "interrupted"


def test_raw_graph_records_cannot_bypass_scoped_model_context(tmp_path):
    from tests.support.centralized import SlowGraphClient, ConcurrencyProbe
    class Graph(SlowGraphClient):
        def run_read_query(self, *args, **kwargs):
            rows = super().run_read_query(*args, **kwargs)
            return [*rows, {**rows[0], "company": "英维克", "evidence": "SECRET_OUTSIDE_SCOPE"}]
    class Model(StructuredMultiAgentLLM):
        def __init__(self):
            self.inputs = []
        def chat_json(self, **kwargs):
            self.inputs.append(kwargs)
            return super().chat_json(**kwargs)
        def chat_messages(self, **kwargs):
            self.inputs.append(kwargs)
            return super().chat_messages(**kwargs)
    model = Model()
    engine = QAEngine(data_version="offline-fixture-v1", llm_client=model, graph_client=Graph(ConcurrencyProbe(delay=0)), rag_index=SingleRagIndex())
    store, runtime = ConversationStore(tmp_path), ConversationTaskRuntime()
    cid = store.create()["id"]
    turn = runtime.submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, lambda _:None, lambda c:c)
    saved = wait_for(store, cid, turn["task_id"])
    assert saved["status"] == "completed", saved.get("error")
    assert "SECRET_OUTSIDE_SCOPE" not in json.dumps(model.inputs, ensure_ascii=False)


def test_workspace_switch_keeps_existing_reports_readable(tmp_path):
    runtime, store = ConversationTaskRuntime(), ConversationStore(tmp_path)
    cid = store.create()["id"]
    engine = QAEngine(data_version="offline-fixture-v1", mode="demo", rag_index=SingleRagIndex(), llm_client=None, research_workspace_enabled=False)
    turn = runtime.submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, lambda _:None, lambda c:c)
    saved = wait_for(store, cid, turn["task_id"])
    assert saved["status"] == "completed" and "research" not in saved
    assert store.export(cid, "json")[0]


def test_conflict_notes_keep_source_refs_and_conditions(tmp_path):
    from tests.support.workspace import query_store
    from aika.research_plan import ResearchPlanSession
    from aika.question_planner import heuristic_plan_question
    from aika.agents.planner import TaskPlanner
    from aika.agents.centralized import EvidenceCandidate
    from aika.professional_qa import EvidenceCard
    store, cid, state = query_store(tmp_path)
    runtime = TaskResearchRuntime(store, cid, "task", state.attempt_id, budget=ContextBudget(32768,4096,1024,2048))
    plan = heuristic_plan_question("比较业务")
    runtime.session = ResearchPlanSession(plan, TaskPlanner().plan(plan.question, plan), plan=state.plan, artifacts=DurableArtifacts())
    cards = [EvidenceCard(citation_id="", kind="rag", title="原文", source="报告", company="A公司", evidence=text)
             for text in ("2025年收入100万元", "2025年收入120万元")]
    runtime.original_cards(cards, ["a"])
    candidates = [EvidenceCandidate(str(i), card, "rag") for i, card in enumerate(cards)]
    runtime.record_conflicts([{"candidate_ids": ["0", "1"], "reason": "单位均为万元，2025年口径尚未核对"}], candidates)
    notes = [store.read_research_artifact(cid, "task", key) for key, entry in runtime.state().manifest.items() if entry.type == "note"]
    assert notes[0]["status"] == "conflict" and len(notes[0]["evidence_refs"]) == 2
    assert "2025年" in notes[0]["statement"] and "万元" in notes[0]["statement"]
