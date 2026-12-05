"""P11 cross-layer fault assertions extending the existing primitive regressions."""
import json
from contextlib import contextmanager

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.agents.roles import role_context
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.qa_engine import QAEngine
from aika.research_runtime import TaskResearchRuntime
from tests.p0_harness import (FIXTURE_DIR, read_json, offline_scope, synthetic_companies,
    ScriptedLLM, FixtureRagIndex, EmptyGraph, EmptyResearch, score_evidence, validate_fixture)
from tests.research_fault_harness import observe, assert_preserved, save_observations
from tests.test_research_resume_integration import setup, run_until, StopAfterCommit


@pytest.fixture(autouse=True)
def isolated(tmp_path):
    with offline_scope(tmp_path):
        yield


@contextmanager
def three_company_task(root, *, plan_max_items=16, **overrides):
    validate_fixture(FIXTURE_DIR)
    config = read_json(FIXTURE_DIR / "config.json")
    with synthetic_companies(config):
        engine = QAEngine(llm_client=ScriptedLLM(), rag_index=FixtureRagIndex(FIXTURE_DIR),
            graph_client=EmptyGraph(), research_memory=EmptyResearch(), **{**config["engine"], **overrides})
        engine.research_source_status = lambda _: "valid"
        store = ConversationStore(root)
        cid = store.create()["id"]
        turn = {"task_id": "research", "question": config["question"], "status": "pending",
            "lead_role_id": "chief", "thinking_enabled": False, "reasoning_effort": "",
            "request_id": "first", "events": [], "answer": "", "result": {}}
        runtime = TaskResearchRuntime.initial(store, cid, turn, engine)
        turn["research"]["plan"]["max_items"] = plan_max_items
        runtime.initialize_inputs(turn, [])
        store.begin_task(cid, turn)
        runtime.start()
        try:
            yield store, cid, engine, runtime
        finally:
            engine.close()


SUPPLEMENT_BOUNDARIES = [("graphrag_join", 0, "review"), ("review", 1, "dispatch"),
    ("dispatch", 1, "query_wave"), ("query_wave", 1, "graphrag_join"),
    ("graphrag_join", 1, "review"), ("review", 1, "summarize")]


@pytest.mark.parametrize("stage,round_index,next_node", SUPPLEMENT_BOUNDARIES)
def test_three_company_supplement_checkpoint_preserves_branch_candidates_and_plan(tmp_path, monkeypatch, stage, round_index, next_node):
    with three_company_task(tmp_path / "conversations") as (store, cid, engine, runtime):
        original = runtime.checkpoint_stage
        started = []
        original_begin = TaskResearchRuntime.begin_stage
        def begin(self, node, graph_state=None):
            started.append((node, self.state().round_index))
            return original_begin(self, node, graph_state)
        monkeypatch.setattr(TaskResearchRuntime, "begin_stage", begin)
        def checkpoint(node, graph, successor):
            original(node, graph, successor)
            if (node, runtime.state().round_index, successor) == (stage, round_index, next_node):
                raise StopAfterCommit()
        runtime.checkpoint_stage = checkpoint
        with role_context(runtime.event, "chief", fallback_tools=False), pytest.raises(StopAfterCommit):
            engine.answer_question(runtime.state().original_question, research_runtime=runtime)
        before = observe(store, cid, "research")
        encoded = runtime._read_graph(runtime.state())
        model_calls, reads = len(engine.llm_client.calls), len(engine.rag_index.calls)
        assert before["next_node"] == next_node and before["round_index"] == round_index
        assert store.recover_tasks() == 1
        state = store.task(cid, "research")["research"]
        probe = TaskResearchRuntime.preflight_resume(store, cid, "research", engine,
            expected_checkpoint_id=state["checkpoint_id"], expected_revision=state["revision"])
        assert probe._read_graph(probe.state()) == encoded
        assert len(engine.llm_client.calls) == model_calls and len(engine.rag_index.calls) == reads
        prior_nodes = list(started)
        result = ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
            expected_checkpoint_id=state["checkpoint_id"], expected_revision=state["revision"], source_status=lambda _: "valid")
        assert started[len(prior_nodes)] == (next_node, round_index)
        after = observe(store, cid, "research")
        assert_preserved(before, after)
        assert after["status"] == "completed" and after["budget"]["retrieval_rounds_started"] == 2
        assert [node for node in started if node[0] == "plan"] == [("plan", 0)]
        assert [node for node in started if node[0] == "dispatch"] == [("dispatch", 0), ("dispatch", 1)]
        items = {i["id"]: i for i in after["plan"]["items"]}
        assert items["company:A"]["status"] == items["company:B"]["status"] == "completed"
        assert items["company:C"]["status"] == "blocked" and items["company:C"]["gap_refs"]
        assert items["compare"]["outcome"] == "partial" and len(items) == 6
        assert score_evidence(result["evidence_cards"], FIXTURE_DIR)["missing"] == ["C公司/risk"]
        # Supplement assignments are executed once each, even after their review is restored.
        queries = [(row["query"], json.dumps(row["filters"], sort_keys=True)) for row in engine.rag_index.calls]
        assert len(queries) == len(set(queries))
        for citation, uid in before["citation_registry"].items():
            assert after["citation_registry"][citation] == uid
        save_observations(tmp_path, before=before, after=after, started=started)


def test_committed_draft_before_node_checkpoint_reuses_generation_without_model(tmp_path, monkeypatch):
    store, cid, engine, runtime = setup(tmp_path / "conversations")
    run_until(store, cid, engine, runtime, "summarize")
    # The output operation is durable, but its node's checkpoint is still summarize.
    original = TaskResearchRuntime.checkpoint_stage
    def stop_before(self, stage, graph, next_node):
        if stage == "generate_answer":
            raise StopAfterCommit()
        return original(self, stage, graph, next_node)
    monkeypatch.setattr(TaskResearchRuntime, "checkpoint_stage", stop_before)
    store.recover_tasks()
    saved = runtime.state()
    with pytest.raises(StopAfterCommit):
        ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
            expected_checkpoint_id=saved.checkpoint_id, expected_revision=saved.revision, source_status=lambda _: "valid")
    before = observe(store, cid, "research")
    assert before["next_node"] == "generate_answer"
    drafts = [o for o in before["budget"]["operations"] if o["kind"] == "artifact" and o["method"] == "draft"]
    assert len(drafts) == 1 and drafts[0]["status"] == "succeeded"
    # BaseException emulates process death; the next startup closes the orphan.
    store.recover_tasks()
    monkeypatch.setattr(TaskResearchRuntime, "checkpoint_stage", original)
    calls = engine.llm_client.counts.copy()
    saved = runtime.state()
    ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
        expected_checkpoint_id=saved.checkpoint_id, expected_revision=saved.revision, source_status=lambda _: "valid")
    after = observe(store, cid, "research")
    assert_preserved(before, after)
    assert engine.llm_client.counts["answer"] == calls["answer"]
    assert [o for o in after["budget"]["operations"] if o["kind"] == "artifact" and o["method"] == "draft"] == drafts
    assert after["status"] == "completed"


@pytest.mark.parametrize("limit", ["rounds", "items"])
def test_limits_survive_resume_without_expanding_supplement_work(tmp_path, monkeypatch, limit):
    with three_company_task(tmp_path / "conversations", plan_max_items=4 if limit == "items" else 16,
                           agent_max_steps=1 if limit == "rounds" else 4) as (store, cid, engine, runtime):
        if limit == "items":
            from aika.research_plan import build_research_plan
            def limited(*args, **kwargs):
                return build_research_plan(*args, **{**kwargs, "max_items": 4})
            monkeypatch.setattr("aika.research_plan.build_research_plan", limited)
        run_until(store, cid, engine, runtime, "review")
        before = observe(store, cid, "research")
        assert before["next_node"] == "summarize"
        assert before["plan"]["stop_reason"]
        store.recover_tasks()
        state = runtime.state()
        reads = len(engine.rag_index.calls)
        ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
            expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision, source_status=lambda _: "valid")
        after = observe(store, cid, "research")
        assert_preserved(before, after)
        assert len(engine.rag_index.calls) == reads and after["budget"]["retrieval_rounds_started"] == 1
        assert len(after["plan"]["items"]) <= after["plan"]["max_items"]
        assert after["plan"]["stop_reason"] == before["plan"]["stop_reason"]
        assert any(i["gap_refs"] for i in after["plan"]["items"])


def test_unknown_management_restart_reconcile_never_recreates_or_retries(tmp_path):
    from tests.test_research_management import task, Service
    from aika.research_management import ManagementLedger
    store, cid, ledger = task(tmp_path / "conversations")
    ledger.prepare('收录知识库资料“P11未知结果”')
    document = {"document_id": "a" * 32, "version": 1, "active_version": 1, "pending_version": None, "status": "ready"}
    service = Service(document)
    for _ in range(2):
        reopened = ConversationStore(store.directory)
        reopened.recover_tasks()
        current = ManagementLedger(reopened, cid, "task")
        for _ in range(2):
            result = current.reconcile(service)
            assert result["reason_code"] == "operation_outcome_unknown"
        turn = reopened.task(cid, "task")
        assert turn["status"] == "blocked" and len(turn["management_ledger"]["operations"]) == 1
        assert document["active_version"] == 1 and document["pending_version"] is None
    assert service.writes == 0 and service.reads


def test_partial_stream_rebuilds_generation_and_keeps_unknown_reservation(tmp_path):
    from aika.langgraph_runner import LangGraphAgentRunner
    from aika.llm_client import ChatStreamChunk
    from tests.test_research_resume_integration import CountedModel
    store, cid, engine, initial = setup(tmp_path / "conversations")
    run_until(store, cid, engine, initial, "summarize")
    class PartialModel(CountedModel):
        def stream_chat_messages(self, **kwargs):
            self.counts["stream"] += 1
            yield ChatStreamChunk(content="HALF_DRAFT_SENTINEL")
            raise StopAfterCommit()
    model = PartialModel()
    engine.llm_client = model
    store.recover_tasks()
    state = initial.state()
    runtime = TaskResearchRuntime.prepare_resume(store, cid, "research", engine,
        expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision, source_status=lambda _: "valid")
    with role_context(runtime.event, "chief", fallback_tools=False), pytest.raises(StopAfterCommit):
        LangGraphAgentRunner(engine, research_runtime=runtime)._invoke(state.original_question, None,
            thinking_enabled=False, reasoning_effort=None, streaming=True, progress_callback=runtime.event)
    turn = store.task(cid, "research")
    assert turn["answer"] == "HALF_DRAFT_SENTINEL" and turn["status"] == "running"
    before = observe(store, cid, "research")
    generation = runtime.active_generation.operation_id
    stream = next(o for o in before["budget"]["operations"] if o["method"] == "stream_chat_messages")
    assert stream["status"] == "unknown" and stream["calls_reserved"] == 1 and not stream["artifact_refs"]
    store.recover_tasks()
    state = runtime.state()
    result = ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
        expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision, source_status=lambda _: "valid")
    after = observe(store, cid, "research")
    assert_preserved(before, after)
    assert "HALF_DRAFT_SENTINEL" not in result["answer"] and model.counts["stream"] == model.counts["answer"] == 1
    replacements = [e for e in store.task(cid, "research")["events"] if e["type"] == "draft_replaced"]
    assert len(replacements) == 2 and replacements[0]["generation_id"] == generation
    assert replacements[1]["generation_id"] != generation
    assert after["budget"]["calls_reserved"] >= before["budget"]["calls_reserved"] + 1
    save_observations(tmp_path, before=before, after=after)


def test_bad_summary_after_reload_stays_unverified_and_references_resolve(tmp_path, monkeypatch):
    from aika.research_context import check_summary
    store, cid, engine, runtime = setup(tmp_path / "conversations")
    run_until(store, cid, engine, runtime, "review")
    store.recover_tasks()
    state = runtime.state()
    checked = []
    def gate(summary, notes, unresolved, registry, source_exists):
        # Fault at the existing summary gate, before trusting a derived note.
        damaged = "2024年收入100万元 [E999]"
        errors = check_summary(damaged, [{"statement": "2025年收入100亿元", "evidence_refs": list(registry.values()),
            "as_of_date": "2025-12-31"}], ["风险未核实"], registry, source_exists)
        checked.extend(errors)
        return errors
    monkeypatch.setattr("aika.research_context.check_summary", gate)
    ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
        expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision, source_status=lambda _: "valid")
    assert {"unresolved:E999", "note_citation_missing:0", "note_quantity_missing:0", "note_date_missing:0", "unresolved_missing:0"} <= set(checked)
    after = runtime.state()
    summaries = [entry for entry in after.manifest.values() if entry.type == "note" and entry.stage == "summarize"]
    assert summaries and all(entry.purpose != "summary" for entry in summaries)
    for citation, uid in after.citation_registry.items():
        assert store.read_research_evidence(cid, "research", uid, source_status=lambda _: "valid")


def test_independent_research_api_has_no_conversation_resume_credentials(tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from aika import api
    from aika.agents.store import AgentTaskStore
    from tests.test_api import FakeEngine
    engine = FakeEngine()
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.get_qa_engine] = lambda: engine
    app.dependency_overrides[api.get_agent_task_store] = lambda: AgentTaskStore(tmp_path / "agent-tasks")
    with TestClient(app) as client:
        response = client.post("/api/agent/tasks", json={"goal": "液冷业务研究", "thinking_enabled": False})
        assert response.status_code == 201, response.text
        tid = response.json()["task"]["task_id"]
        for payload in (response.json(), client.get(f"/api/agent/tasks/{tid}").json(), client.get("/api/agent/tasks").json()):
            serialized = json.dumps(payload)
            assert "research_snapshot" not in serialized and "can_resume" not in serialized
        assert client.post(f"/api/agent/tasks/{tid}/resume", json={}).status_code == 404


@pytest.mark.parametrize("damage", ["missing_checkpoint", "bad_json", "bad_hash", "schema", "runner", "config"])
def test_corrupt_task_http_refuses_execution_while_healthy_task_can_resume(tmp_path, monkeypatch, damage):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from aika import api, conversation_tasks
    from tests.test_service_recovery import eventually
    store, bad_cid, bad_engine, bad_runtime = setup(tmp_path / "conversations")
    _, good_cid, good_engine, good_runtime = setup(store.directory)
    run_until(store, good_cid, good_engine, good_runtime, "verify_answer")
    store.recover_tasks()  # Damage an interrupted task, so 'already running' cannot mask the fault.
    path = store._new_path(bad_cid)
    raw = json.loads(path.read_text())
    state = raw["turns"][0]["research"]
    if damage in {"bad_json", "bad_hash"}:
        entry = state["manifest"][state["graph_checkpoint_ref"]]
        target = store.workspace.object_path(bad_cid, "research", entry["content_hash"])
        if damage == "bad_json":
            import hashlib
            entry["content_hash"] = hashlib.sha256(b"{").hexdigest()
            store.workspace.object_path(bad_cid, "research", entry["content_hash"]).write_bytes(b"{")
        else:
            target.write_text('{"valid_json":"different_hash"}')
    elif damage == "missing_checkpoint":
        state["graph_checkpoint_ref"] = None
    elif damage in {"schema", "runner"}:
        state[damage + "_version"] = 99
    else:
        bad_engine.multi_agent_max_llm_calls += 1
    path.write_text(json.dumps(raw, ensure_ascii=False))
    original = path.read_bytes()
    store.recover_tasks()
    after_scan = path.read_bytes()
    scanned = store.task(bad_cid, "research")["research"]
    counts = bad_engine.llm_client.counts.copy()
    preflight_reasons = []
    preflight = TaskResearchRuntime.preflight_resume.__func__
    def checked_preflight(cls, *args, **kwargs):
        try:
            return preflight(cls, *args, **kwargs)
        except Exception as error:
            preflight_reasons.append(getattr(error, "reason_code", None))
            raise
    monkeypatch.setattr(TaskResearchRuntime, "preflight_resume", classmethod(checked_preflight))
    runtime = ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    app = FastAPI()
    app.include_router(api.router)
    app.dependency_overrides[api.get_conversation_store] = lambda: store
    app.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: bad_engine
    try:
        with TestClient(app) as client:
            response = client.post(f"/api/conversations/{bad_cid}/tasks/research/resume", json={
                "request_id": "bad-resume", "expected_checkpoint_id": scanned["checkpoint_id"], "expected_revision": scanned["revision"]})
            assert response.status_code in {409, 503}, response.text
            expected = "config_incompatible" if damage == "config" else "checkpoint_invalid"
            assert preflight_reasons == ([] if damage in {"schema", "runner"} else [expected])
            assert bad_engine.llm_client.counts == counts and bad_engine.rag_index.count == 0
            assert not runtime._all_workers
            current = store.task(bad_cid, "research")["research"]
            assert current["attempt_id"] == state["attempt_id"]
            assert current["checkpoint_id"] == state["checkpoint_id"]
            assert current["budget"] == state["budget"]
            if damage in {"schema", "runner", "bad_json", "bad_hash"}:
                assert after_scan == original
            app.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: good_engine
            healthy = good_runtime.state()
            response = client.post(f"/api/conversations/{good_cid}/tasks/research/resume", json={
                "request_id": "good-resume", "expected_checkpoint_id": healthy.checkpoint_id, "expected_revision": healthy.revision})
            assert response.status_code == 202, response.text
            eventually(lambda: store.task(good_cid, "research")["status"] == "completed")
            assert good_engine.rag_index.count == 1
    finally:
        runtime.shutdown()
