"""p4+p5 real local graph/publication boundaries; external calls are blocked."""
import copy
import json
import shutil
from dataclasses import replace

import pytest

from aika.agents.roles import role_context
from aika.conversation_store import ConversationConflictError, ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.qa_engine import QAEngine
from aika.rag_index import RagHit
from aika.research_context import ContextBudget, ContextBudgetExhausted
from aika.research_plan import digest
from aika.research_publication import validate_publication_contract
from aika.research_recovery import read_graph_checkpoint
from aika.research_runtime import ReportNotVerified, TaskResearchRuntime
from aika.research_state import ResearchState, config_fingerprint, revised
from tests.p0_harness import offline_scope
from tests.support.resume import CountedModel, StopAfterCommit, run_until

pytestmark = pytest.mark.usefixtures("enabled_research_resume")


class Index:
    def __init__(self):
        self.count = 0

    def search(self, *args, **kwargs):
        self.count += 1
        return [RagHit(chunk_id="business-risk", report_id="annual", source_title="浪潮信息2025年度报告",
            source_tier="1", source_type="annual_report", page="1", section="主营业务与风险",
            content_type="text", table_id="", company="浪潮信息",
            text="浪潮信息主营业务为AI服务器，位于产业链服务器整机环节，面临需求波动风险。", snippet="业务与风险", score=10,
            period="2025", published_at="2026-04-01")]


def setup(directory, *, question="浪潮信息的主营业务、产业链位置和风险是什么？", budget=None, model=None, index=None, top_n=None):
    store = ConversationStore(directory)
    cid = store.create()["id"]
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=index or Index(), llm_client=model or CountedModel())
    if top_n is not None:
        engine.evidence_top_n = top_n
    if budget:
        engine.research_context_budget = budget
    turn = {"task_id": "research", "question": question, "status": "pending", "lead_role_id": "chief",
            "thinking_enabled": False, "reasoning_effort": "", "request_id": "request",
            "request_signature": "signature", "events": [], "answer": "", "result": {}}
    runtime = TaskResearchRuntime.initial(store, cid, turn, engine)
    runtime.initialize_inputs(turn, [])
    store.begin_task(cid, turn)
    runtime.start()
    return store, cid, engine, runtime


@pytest.fixture(scope="module")
def partial_seed(tmp_path_factory):
    directory = tmp_path_factory.mktemp("p4-p5-partial")
    with offline_scope(directory):
        store, cid, engine, runtime = setup(directory / "conversations")
        try:
            with role_context(runtime.event, "chief", fallback_tools=False):
                result = engine.answer_question(runtime.state().original_question, thinking_enabled=False, research_runtime=runtime)
            state = runtime.state()
            assert state.status == "completed" and state.outcome == "partial"
            assert all(i.status == "completed" for i in state.plan.items)
            assert len([o for o in state.budget.operations if o.kind == "llm_call" and o.node == "generate_answer"]) == 1
            assert result["diagnostics"]["research_progress"]["unresolved_gaps"]
        finally:
            engine.close()
    return directory / "conversations", cid


@pytest.fixture
def sample(tmp_path, partial_seed):
    source, cid = partial_seed
    target = tmp_path / "conversations"
    shutil.copytree(source, target)
    with offline_scope(tmp_path):
        store = ConversationStore(target)
        state = ResearchState.model_validate(store.task(cid, "research")["research"])
        read = lambda key: store.workspace.read(cid, "research", state.manifest[key].content_hash)
        yield store, cid, state, read


def test_p8_all_research_completed_partial_publishes_without_faking_blocked_items(sample):
    _, _, state, read = sample
    final = read(state.report_artifact_id)
    assert validate_publication_contract(final, state, read=read)["outcome"] == "partial"
    assert all(i.status == "completed" for i in state.plan.items)
    assert final["gap_refs"]
    assert any(read(key).get("reason_code") == "answer_coverage_missing" for key in final["gap_refs"])
    # Reproduce the P8 constraint on an in-memory legacy projection. Neither
    # the completed task nor any old session/configuration is rewritten.
    legacy = {k: v for k, v in state.effective_config.items()
              if k not in {"publication_contract_version", "final_selection_version"}}
    with pytest.raises(ValueError, match="Partial outcome requires blocked"):
        revised(state, effective_config=legacy, config_fingerprint=config_fingerprint(legacy))


def test_completed_partial_is_idempotent_and_never_calls_a_model(sample):
    store, cid, state, _ = sample
    runtime = TaskResearchRuntime.from_checkpoint(store, cid, "research", source_status=lambda _: "valid")
    before = store.task(cid, "research")
    result = runtime.publish(before["result"])
    assert result == before["result"]
    assert store.task(cid, "research") == before
    assert runtime.state().budget == state.budget


def test_store_publication_binds_visible_answer_to_verified_artifact(tmp_path, monkeypatch):
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions")
        try:
            run_until(store, cid, engine, runtime, "verify_answer")
            saved = runtime.state()
            graph = read_graph_checkpoint(store, saved)
            conversation_path = store._new_path(cid)
            before = conversation_path.read_bytes()
            original = store.commit_research_transition

            def alter_publication(*args, updates, events, **kwargs):
                substituted = copy.deepcopy(updates.turn)
                substituted["answer"] = substituted["result"]["answer"] = "未核验的正文"
                missing = copy.deepcopy(updates.turn)
                del missing["result"]["answer"]
                for turn in (substituted, missing):
                    with pytest.raises(ConversationConflictError, match="待发布正文与已核验最终报告不一致"):
                        original(*args, updates=updates.model_copy(update={"turn": turn}), events=events, **kwargs)
                assert updates.research["outcome"] == "partial"
                for event in ({**events[0], "outcome": "complete"},
                              {"type": "answer_delta", "content": "未核验的片段"}):
                    with pytest.raises(ConversationConflictError, match="发布事件与已核验报告状态不一致"):
                        original(*args, updates=updates, events=[event], **kwargs)
                assert conversation_path.read_bytes() == before
                assert runtime.state() == saved
                return original(*args, updates=updates, events=events, **kwargs)

            monkeypatch.setattr(store, "commit_research_transition", alter_publication)
            assert runtime.publish(graph["result"])["answer"] == graph["result"]["answer"]
            assert runtime.state().status == "completed"
        finally:
            engine.close()


def test_only_qualified_visible_context_observations_contribute_to_publication(sample):
    from aika.research_publication import audit_coverage
    _, _, state, read = sample
    final = read(state.report_artifact_id)
    context = read(final["selection_audit_refs"][2])
    audit = copy.deepcopy(context["audit"])
    selected, exposed = audit_coverage(audit, context["request"]["status"])
    assert selected and exposed == selected
    # Supported observations remain in the audit but are no longer referenced
    # by any factual material. They cannot turn identity-only into coverage.
    for visibility in audit["context"]:
        visibility.update(kind="identity_only", observation_ids=[])
    assert not audit_coverage(audit, "assembled")[1]
    audit = copy.deepcopy(context["audit"])
    audit["review"]["rejected_ids"] = list(audit["review"]["accepted_ids"])
    assert not audit_coverage(audit, "assembled")[1]


@pytest.mark.parametrize("damage", ["no_contract", "wrong_answer", "no_gap", "complete_gap", "mixed_generation",
                                     "fake_coverage", "fake_verification", "unrelated_gap", "drop_one_gap"])
def test_publication_gate_rejects_missing_forged_or_mixed_dependencies(sample, damage):
    _, _, state, read = sample
    objects = {key: read(key) for key in state.manifest}
    data = state.model_dump(mode="json")
    final = copy.deepcopy(objects[state.report_artifact_id])
    contract_ref = final["publication_contract_ref"]
    contract = objects[contract_ref]
    if damage == "no_contract":
        final.pop("publication_contract_ref")
    elif damage == "wrong_answer":
        final["answer"] = "其他报告"
    elif damage == "no_gap":
        final["gap_refs"] = []
    elif damage == "complete_gap":
        final["outcome"] = "complete"
    elif damage == "mixed_generation":
        contract["generation_id"] = "other-generation"
    elif damage == "fake_coverage":
        coverage = contract["answer_coverage"]
        coverage["answered_cell_keys"] += coverage["missing_cell_keys"]
        coverage["missing_cell_keys"] = []
        objects[final["selection_audit_refs"][3]]["answer_coverage"] = copy.deepcopy(coverage)
    elif damage == "fake_verification":
        verification = copy.deepcopy(contract["verification"])
        verification["checks"]["numeric_support"]["found"].append("999亿元")
        contract["verification"] = verification
        objects[final["selection_audit_refs"][3]]["verification"] = verification
    elif damage == "drop_one_gap":
        assert len(final["gap_refs"]) > 1
        key = final["gap_refs"].pop()
        contract["gap_refs"].remove(key)
        next(i for i in data["plan"]["items"] if i["kind"] == "comparison")["gap_refs"].remove(key)
    else:
        # Same real cell and report owner, but no actual missing observation.
        key = "invented-gap"
        cell_key = contract["answer_coverage"]["answered_cell_keys"][0]
        objects[key] = {"cell_key": cell_key, "reason": "fabricated capacity gap"}
        owner = next(i for i in data["plan"]["items"] if i["kind"] == "comparison")
        gap = copy.deepcopy(data["manifest"][final["gap_refs"][0]])
        gap.update(artifact_id=key, content_hash=digest(objects[key]))
        data["manifest"][key] = gap
        final["gap_refs"].append(key)
        contract["gap_refs"].append(key)
        owner["gap_refs"].append(key)
        data["manifest"][contract_ref]["artifact_dependencies"].append(key)
        data["manifest"][state.report_artifact_id]["artifact_dependencies"].append(key)
    for key in (contract_ref, *final["selection_audit_refs"]):
        data["manifest"][key]["content_hash"] = digest(objects[key])
    candidate = ResearchState.model_validate(data)
    with pytest.raises(ValueError):
        validate_publication_contract(final, candidate, read=objects.__getitem__)


@pytest.mark.parametrize("key", ["publication_contract_version", "final_selection_version"])
def test_contract_versions_are_strict_and_frozen(sample, key):
    _, _, state, _ = sample
    for value in (True, 2, "1"):
        config = {**state.effective_config, key: value}
        with pytest.raises(ValueError):
            revised(state, effective_config=config, config_fingerprint=config_fingerprint(config))
    from aika.research_state import validate_successor
    config = {k: v for k, v in state.effective_config.items()
              if k not in {"publication_contract_version", "final_selection_version"}}
    # Use a non-completed projection, avoiding an earlier outcome rejection.
    running = state.model_dump(mode="json")
    running.update(status="running", outcome=None, next_node="publish", last_completed_node="verify_answer")
    running["attempts"][-1].update(status="running", ended_revision=None)
    active = ResearchState.model_validate(running)
    changed = revised(active, revision=active.revision + 1, effective_config=config,
                      config_fingerprint=config_fingerprint(config))
    with pytest.raises(ValueError, match="Frozen"):
        validate_successor(active, changed)


def test_summary_checkpoint_resumes_with_frozen_date_and_no_retrieval(tmp_path, monkeypatch):
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions")
        try:
            run_until(store, cid, engine, runtime, "summarize")
            before = runtime.state()
            index_calls = engine.rag_index.count
            store.recover_tasks()
            saved = runtime.state()
            import aika.qa_generation as generation
            original = generation.answer_system_prompt
            monkeypatch.setattr(generation, "answer_system_prompt", lambda date=None: original(date or "2099-01-01"))
            result = ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
                expected_checkpoint_id=saved.checkpoint_id, expected_revision=saved.revision, source_status=lambda _: "valid")
            assert runtime.state().status == "completed" and result["answer"]
            assert engine.rag_index.count == index_calls
            assert runtime.state().budget.calls_used == before.budget.calls_used + 1
        finally:
            engine.close()


def test_stream_selection_can_resume_through_synchronous_transport(tmp_path):
    class StreamingModel(CountedModel):
        def stream_chat_messages(self, **kwargs):
            raise AssertionError("stop occurs before generation")
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions", model=StreamingModel())
        try:
            original = runtime.checkpoint_stage
            def stop(stage, graph, next_node):
                original(stage, graph, next_node)
                if stage == "summarize":
                    raise StopAfterCommit()
            runtime.checkpoint_stage = stop
            # Invoke the actual graph with streaming=True; a BaseException stops
            # after the committed selection, without running a model stream.
            from aika.langgraph_runner import LangGraphAgentRunner
            runner = LangGraphAgentRunner(engine, research_runtime=runtime)
            with role_context(runtime.event, "chief", fallback_tools=False), pytest.raises(StopAfterCommit):
                runner._invoke(runtime.state().original_question, None, thinking_enabled=False, reasoning_effort=None, streaming=True, progress_callback=None)
            graph = read_graph_checkpoint(store, runtime.state())
            assert set(graph["runtime_metadata"]["final_materials"]["request_digests"]) == {"messages", "text"}
            store.recover_tasks()
            saved = runtime.state()
            ConversationTaskRuntime().execute_research_checkpoint(store, cid, "research", engine,
                expected_checkpoint_id=saved.checkpoint_id, expected_revision=saved.revision, source_status=lambda _: "valid")
            assert runtime.state().status == "completed"
        finally:
            engine.close()


@pytest.mark.parametrize("boundary", ["review", "summarize", "generate_answer"])
def test_old_p3_stopped_tasks_refuse_new_execution_before_claim(tmp_path, boundary):
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions")
        try:
            run_until(store, cid, engine, runtime, boundary)
            store.recover_tasks()
            path = store._new_path(cid)
            raw = json.loads(path.read_text())
            task = raw["turns"][0]["research"]
            config = {k: v for k, v in task["effective_config"].items()
                      if k not in {"publication_contract_version", "final_selection_version"}}
            # Explicit synthetic p3 envelope. This fixture alone changes its own
            # config; preflight must neither claim an attempt nor rewrite it.
            task.update(effective_config=config, config_fingerprint=config_fingerprint(config))
            path.write_text(json.dumps(raw, ensure_ascii=False))
            saved = ResearchState.model_validate(task)
            before = path.read_bytes()
            counts = engine.llm_client.counts.copy()
            from aika.research_operations import OperationBlocked
            with pytest.raises(OperationBlocked) as error:
                TaskResearchRuntime.preflight_resume(store, cid, "research", engine,
                    expected_checkpoint_id=saved.checkpoint_id, expected_revision=saved.revision,
                    source_status=lambda _: "valid")
            assert error.value.reason_code == "config_incompatible"
            assert path.read_bytes() == before and engine.llm_client.counts == counts
            assert store.export(cid, "md")[0]
        finally:
            engine.close()


def test_irreducible_token_shortage_persists_gap_without_model_generation(tmp_path):
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions")
        try:
            run_until(store, cid, engine, runtime, "review")
            graph = read_graph_checkpoint(store, runtime.state())
            from aika.qa_generation import build_llm_options
            graph.update(llm_options=build_llm_options(thinking_enabled=False, reasoning_effort=None), llm_client=engine.llm_client)
            # Deliberately tiny local admission cap, introduced only after the
            # review fixture to isolate the final-request boundary under test.
            runtime.budget = ContextBudget(20, 1, 1, 1)
            runtime._stage_base = runtime.state()
            cards, metadata = runtime.select_final_materials(graph, [], {"selection_trace": [{"reason": "initial", "cards": []}]})
            assert not cards
            graph.update(evidence_cards=cards, raw_cards=[c.card for c in graph["candidates"]], summary_metadata=metadata)
            with runtime.using("summarize"):
                runtime.audits.decision_input()
                with pytest.raises(ContextBudgetExhausted, match="合格材料与资源缺口已保存"):
                    runtime.finish_stage("summarize", graph)
            note = runtime.audits._previous("final_selection")
            assert any(g["code"] == "context_budget_exceeded" for g in note["audit"]["gaps"])
            assert note["bindings"]["gaps"]
            assert runtime.state().last_completed_node == "summarize"
            assert not any(o.kind == "llm_call" and o.node == "generate_answer" for o in runtime.state().budget.operations)
        finally:
            engine.close()


def test_complete_requires_all_answer_cells_and_has_no_open_gaps(tmp_path):
    class CompleteModel(CountedModel):
        def chat_text(self, **kwargs):
            self.counts["answer"] += 1
            return "浪潮信息主营业务为AI服务器，位于产业链服务器整机环节，面临需求波动风险 [E1]。"
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions", model=CompleteModel())
        try:
            with role_context(runtime.event, "chief", fallback_tools=False):
                engine.answer_question(runtime.state().original_question, thinking_enabled=False, research_runtime=runtime)
            state = runtime.state()
            assert state.status == "completed" and state.outcome == "complete"
            read = lambda key: store.workspace.read(cid, "research", state.manifest[key].content_hash)
            final = read(state.report_artifact_id)
            assert not final["gap_refs"]
            assert validate_publication_contract(final, state, read=read)["outcome"] == "complete"
        finally:
            engine.close()


def test_no_substantive_safe_answer_cannot_publish_complete_or_partial(tmp_path):
    class EmptyDimensionModel(CountedModel):
        def chat_text(self, **kwargs):
            self.counts["answer"] += 1
            return "浪潮信息主营业务 [E1]。"
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions", model=EmptyDimensionModel())
        try:
            with role_context(runtime.event, "chief", fallback_tools=False), pytest.raises(ReportNotVerified):
                engine.answer_question(runtime.state().original_question, thinking_enabled=False, research_runtime=runtime)
            state = runtime.state()
            assert state.outcome is None and state.report_artifact_id is None
            report = next(i for i in state.plan.items if i.kind == "comparison")
            assert report.status == "blocked" and report.gap_refs
            assert not any(e.get("type") == "task" and e.get("status") == "completed"
                           for e in store.task(cid, "research")["events"])
        finally:
            engine.close()


def test_actual_card_budget_partial_preserves_safe_answer_instead_of_excerpt_fallback(tmp_path):
    class SplitIndex(Index):
        def search(self, *args, **kwargs):
            hit = super().search(*args, **kwargs)[0]
            return [replace(hit, chunk_id="business", text="浪潮信息主营业务为AI服务器，位于产业链服务器整机环节。", score=20),
                    replace(hit, chunk_id="risk", text="浪潮信息面临需求波动风险。", score=10)]
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions", index=SplitIndex(), top_n=1)
        try:
            with role_context(runtime.event, "chief", fallback_tools=False):
                result = engine.answer_question(runtime.state().original_question, thinking_enabled=False, research_runtime=runtime)
            state = runtime.state()
            assert state.status == "completed" and state.outcome == "partial"
            assert all(i.status == "completed" for i in state.plan.items)
            assert "以下提供原始证据摘录" not in result["answer"]
            assert "最终覆盖限制" in result["answer"]
            final = store.workspace.read(cid, "research", state.manifest[state.report_artifact_id].content_hash)
            gaps = [store.workspace.read(cid, "research", state.manifest[key].content_hash) for key in final["gap_refs"]]
            assert any(g.get("code") == "card_budget_exceeded" and g["constraint"]["attempted"] > 1 for g in gaps)
            assert len([o for o in state.budget.operations if o.kind == "llm_call" and o.node == "generate_answer"]) == 1
        finally:
            engine.close()


@pytest.mark.fault
@pytest.mark.parametrize("failure", ["object_write", "state_replace", "after_state_replace"])
def test_publication_storage_failures_never_return_success_or_repeat_calls(tmp_path, monkeypatch, failure):
    with offline_scope(tmp_path):
        store, cid, engine, runtime = setup(tmp_path / "sessions")
        try:
            run_until(store, cid, engine, runtime, "verify_answer")
            saved = runtime.state()
            graph = read_graph_checkpoint(store, saved)
            before = store._new_path(cid).read_bytes()
            counts = engine.llm_client.counts.copy()
            if failure == "object_write":
                def fail(*args, **kwargs):
                    raise OSError("injected object write failure")
                monkeypatch.setattr(store, "save_research_object", fail)
            else:
                import aika.research_workspace as workspace
                original = workspace.os.replace
                def fail(source, target):
                    if str(target) == str(store._new_path(cid)):
                        if failure == "after_state_replace":
                            original(source, target)
                        raise OSError("injected state replace failure")
                    return original(source, target)
                monkeypatch.setattr(workspace.os, "replace", fail)
            with pytest.raises(Exception):
                runtime.publish(graph["result"])
            assert engine.llm_client.counts == counts
            after = runtime.state()
            assert after.budget == saved.budget
            if failure != "after_state_replace":
                assert store._new_path(cid).read_bytes() == before
                assert after.next_node == "publish" and after.status == "running"
            else:
                # The file replacement happened but its durability confirmation
                # failed. Readback observes bytes without confirming durability.
                assert after.status == "completed"
                from aika.research_runtime import ResearchPersistenceError
                with pytest.raises(ResearchPersistenceError):
                    runtime.publish(graph["result"])
                projected = store.capture(cid)["turns"][-1]
                assert projected["status"] == "interrupted"
                assert projected["recovery"]["commit_outcome"] == "unknown"
                assert projected["recovery"]["stored_status"] == "completed"
        finally:
            engine.close()
