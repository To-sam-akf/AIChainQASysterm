"""Source-bound memory, ordinary admission and report reads; no external services."""
import copy
import json
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aika import api, api_deps, conversation_tasks
from aika.conversation_tasks import ConversationTaskRuntime
from aika.conversation_store import ConversationStore, ConversationConflictError, ConversationNotFoundError
from aika.research_checkpoint import ResearchUpdates
from aika.research_context import ContextBudget, ModelTokenCounter, ContextBudgetExhausted
from aika.research_operations import OperationBlocked
from aika.research_state import ArtifactEntry, SourceDependency, transition
from aika.session_artifacts import SessionArtifactReader, run_session_reads
from aika.session_memory import build_session_memory, contextual_question, memory_history, select_memory_context, validate_frozen_memory
from tests.p0_harness import offline_scope
from tests.support.workspace import query_store, current


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    from aika import ordinary_chat
    from tests.support.ordinary import OrdinaryLLM
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_WINDOW", "65536")
    monkeypatch.setenv("QA_RESEARCH_OUTPUT_RESERVE", "128")
    monkeypatch.setattr(ordinary_chat, "create_client", lambda observer: OrdinaryLLM(observer))
    runtime = ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    with offline_scope(tmp_path):
        yield runtime
    runtime.shutdown()
    api.app.dependency_overrides.clear()


def user(text, tid="u1", **kwargs):
    return {"task_id": tid, "question": text, "status": "completed", "answer": "未研究",
            "result": {"answer_type": "conversation"}, **kwargs}


def report_store(directory, *, dynamic=False, text=None):
    from aika.research_plan import digest
    store, cid, state = query_store(directory)
    text = text or "# 收入对比\n\n单位：亿元，期间：2025年\n\n| 公司 | 收入 |\n| --- | --- |\n| A公司 | 20 |\n\n# 风险\n\n原始风险 [E1]。\n"
    evidence = {"kind": "rag", "title": "合成原始风险", "company": "A公司", "evidence": "原始风险", "chunk_id": "fixture-1"}
    sources = []
    if dynamic:
        evidence["chunk_id"] = "knowledge:" + "a" * 32 + ":1"
        sources = [SourceDependency(source_id="a" * 32, version="1", content_hash=digest("原始风险"))]
    eh = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value=evidence)
    rh = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"answer": text, "status": "unverified"})
    entries = {
        "evidence": ArtifactEntry(artifact_id="evidence", content_hash=eh, type="evidence", plan_item_id="a", stage="query_wave", source_dependencies=sources),
        "report": ArtifactEntry(artifact_id="report", content_hash=rh, type="draft", plan_item_id="a", stage="query_wave", artifact_dependencies=["evidence"])}
    store.merge_research_transition(cid, "task", attempt_id=state.attempt_id, updates=ResearchUpdates(manifest_additions=entries))
    state = current(store, cid)
    stopped = transition(state, "blocked", reason_code="fixture", public_message="合成半稿", safe_next_action="读取", can_resume=False)
    store.commit_research(cid, "task", stopped, attempt_id=state.attempt_id, expected_revision=state.revision)
    return store, cid, rh, text


@pytest.mark.parametrize("stream", [False, True])
def test_ordinary_default_never_constructs_services_or_workers_with_dynamic_history(tmp_path, monkeypatch, isolated, stream):
    store, cid, _, report = report_store(tmp_path / "conversations", dynamic=True)
    api.app.dependency_overrides[api.get_conversation_store] = lambda: store
    def forbidden(*args, **kwargs):
        pytest.fail("ordinary message touched research/service/worker")
    monkeypatch.setattr(api_deps, "_cached_qa_engine", forbidden)
    monkeypatch.setattr(api_deps, "source_reader", forbidden)
    monkeypatch.setattr(api_deps, "knowledge_base", forbidden)
    monkeypatch.setattr(isolated, "_execute", forbidden)
    client = TestClient(api.app)
    endpoint = f"/api/conversations/{cid}/messages" + ("/stream" if stream else "")
    payload = {"question": "浪潮信息收入多少？", "request_id": "ordinary"}
    response = client.post(endpoint, json=payload)
    assert response.status_code == 200, response.text
    assert report not in response.text and "| A公司 | 20 |" not in response.text
    saved = store.get(cid)["turns"][-1]
    assert saved["research_enabled"] is False and "research" not in saved
    assert saved["status"] == "completed" and any(e["type"] == "answer_delta" for e in saved["events"])
    assert "AIKA" in saved["answer"] and saved["result"]["diagnostics"]["llm_calls"] == 1
    before = store._new_path(cid).read_bytes()
    repeated = client.post(endpoint, json=payload)
    assert repeated.status_code == 200 and store._new_path(cid).read_bytes() == before


def test_mode_signature_conflict_and_explicit_import_rejection(tmp_path, isolated):
    store = ConversationStore(tmp_path / "conv"); cid = store.create()["id"]
    request = {"question": "你好", "research_enabled": False, "thinking_enabled": False, "reasoning_effort": "", "request_id": "same"}
    first = isolated.submit(store, cid, request, None, None, None)
    assert isolated.submit(store, cid, request, None, None, None)["task_id"] == first["task_id"]
    with pytest.raises(ConversationConflictError):
        isolated.submit(store, cid, {**request, "research_enabled": True}, None, None, None)
    with pytest.raises(ValueError):
        isolated.submit(store, cid, {**request, "request_id": "other", "source_task_id": "task", "artifact_ids": ["report"]}, None, None, None)


@pytest.mark.parametrize("cache", [None, {"version": 99}, {"version": 1, "sources": None}, {"version": 1, "sources": "bad"}])
def test_memory_alias_order_corrections_ambiguity_and_corrupt_cache(cache):
    conv = {"turns": [user("比较曙光和Inspur的2025年收入，单位亿元"), user("如果2024年呢", "u2"), user("更正：只看2026年，单位万元", "u3")]}
    memory = build_session_memory(conv, cache)
    assert memory["company_order"] == ["中科曙光", "浪潮信息"]
    assert memory["constraints"]["periods"]["values"] == ["2026年"]
    assert memory["constraints"]["units"]["values"] == ["万元"]
    assert memory["ambiguities"][0]["values"] == ["2024年"]
    question = contextual_question("第二家呢", memory)
    assert "浪潮信息" in question and "中科曙光" not in question
    assert "2026年" in question and "万元" in question
    assert all(row["status"] == "open" for row in memory["open_questions"])
    validate_frozen_memory(memory, conv)
    conv["turns"].append(user("新消息", "u4"))
    validate_frozen_memory(memory, conv)
    conv["turns"][0]["question"] = "改写旧来源"
    with pytest.raises(ValueError):
        validate_frozen_memory(memory, conv)


def test_memory_incremental_reuse_state_revision_and_no_assistant_body(monkeypatch):
    import aika.session_memory as module
    conv = {"turns": [user("2025年单位亿元", answer="长研究正文" * 2000)]}
    old = build_session_memory(conv)
    calls = []
    original = module._entry
    def counted(*args):
        calls.append(True); return original(*args)
    monkeypatch.setattr(module, "_entry", counted)
    assert build_session_memory(conv, old) == old and not calls
    conv["turns"].append(user("取消这个问题", "u2"))
    new = build_session_memory(conv, old)
    assert len(calls) == 1 and new["open_questions"][0]["status"] == "cancelled"
    assert "长研究正文" not in str(memory_history(new))
    changed = copy.deepcopy(conv); changed["turns"][0]["status"] = "failed"
    assert build_session_memory(changed)["revision"] != new["revision"]
    broken = copy.deepcopy(new); broken["constraints"]["units"]["values"] = ["伪造"]
    assert build_session_memory(conv, broken) == new


@pytest.mark.parametrize("status,outcome,expected", [("completed", "partial", "open"), ("blocked", "complete", "open"), ("completed", "complete", "answered")])
def test_partial_research_never_closes_whole_question(status, outcome, expected):
    turn = user("比较三家公司", research={"outcome": outcome}, status=status,
                result={"verification": {"status": "pass"}})
    assert build_session_memory({"turns": [turn]})["open_questions"][0]["status"] == expected


def test_current_correction_is_frozen_before_any_worker_and_pinned(tmp_path, monkeypatch, isolated):
    from aika.qa_engine import QAEngine
    from aika.research_runtime import TaskResearchRuntime
    from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM
    from tests.support.conversations import request
    store = ConversationStore(tmp_path / "conv"); cid = store.create()["id"]
    store.append_turn(cid, user("只看2025年，单位亿元"))
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=StructuredMultiAgentLLM())
    monkeypatch.setattr(isolated, "_start_worker", lambda *args: None)
    turn = isolated.submit(store, cid, request("更正：只看2024年，单位万元"), engine, None, lambda c: c)
    memory = turn["session_memory"]
    assert memory["constraints"]["periods"]["values"] == ["2024年"]
    assert memory["constraints"]["units"]["values"] == ["万元"]
    r = TaskResearchRuntime.from_checkpoint(store, cid, turn["task_id"], source_status=lambda _: "valid")
    r.session_memory = memory
    pinned = r._pin_session_memory({"system_prompt": "模型请求", "user_prompt": "本轮任务"})
    assert '"values":["2024年"]' in pinned["system_prompt"]
    assert '"values":["万元"]' in pinned["system_prompt"]
    assert "当前用户问题与明确纠正优先" in pinned["system_prompt"]


def test_memory_selection_keeps_constraints_and_never_splits_long_table():
    turns = [user("寒暄" + "旧说明" * 100, "u" + str(i), result={"answer_type": "conversation", "diagnostics": {"ordinary_answered": True}}) for i in range(8)]
    turns.append(user("只看2025年单位亿元", "critical"))
    memory = build_session_memory({"turns": turns})
    count = ModelTokenCounter("fixture")
    packed = select_memory_context(memory, "收入", count=count, high_water=2200, low_water=1000)
    assert len(packed["context_source_ids"]) < len(turns)
    assert "critical" in packed["context_source_ids"]
    assert "2025年" in str(memory_history(packed))
    assert packed["context_diagnostics"]["summary_calls"] == 0


def test_section_reads_keep_units_headers_rows_hashes_and_session_scope(tmp_path):
    store, cid, content_hash, text = report_store(tmp_path / "conv")
    reader = SessionArtifactReader(store, cid, source_status=lambda _: "valid")
    index = reader.search("收入")
    assert len(index["candidates"]) == 1 and "| A公司 | 20 |" not in json.dumps(index)
    page = reader.read("task", "report", content_hash=content_hash, section_ids=["s0"], max_tokens=4000)
    body = page["sections"][0]["text"]
    assert "单位：亿元，期间：2025年" in body and "| 公司 | 收入 |" in body and "| A公司 | 20 |" in body
    assert "原始风险" not in body and page["status"] == "blocked" and page["verification"] == "unverified"
    with pytest.raises(OperationBlocked): reader.read("task", "report", content_hash="0" * 64)
    with pytest.raises(OperationBlocked): reader.read("task", "report", content_hash=content_hash, max_tokens=1)
    with pytest.raises(ValueError): reader.read("../task", "report", content_hash=content_hash)
    with pytest.raises(ValueError): reader.read("task", "report", content_hash=content_hash, section_ids=["fake"])
    other = store.create()["id"]
    with pytest.raises(ConversationNotFoundError): SessionArtifactReader(store, other, source_status=lambda _: "valid").index("task", "report")


@pytest.mark.parametrize("status,reason", [("deleted", "source_deleted"), ("unavailable", "source_unavailable"), ("stale", "source_unavailable")])
def test_read_revokes_transitive_sources_and_search_exposes_failure(tmp_path, status, reason):
    store, cid, content_hash, _ = report_store(tmp_path / "conv", dynamic=True)
    reader = SessionArtifactReader(store, cid, source_status=lambda _: status)
    with pytest.raises(ConversationConflictError, match=reason):
        reader.read("task", "report", content_hash=content_hash)
    result = reader.search("收入")
    assert result["candidates"] == [] and result["unavailable"][0]["reason_code"] == reason
    assert "原始风险" not in str(result)


def test_isolated_restore_original_bytes_unchanged_and_corrupt_object_rejected(tmp_path):
    store, cid, content_hash, _ = report_store(tmp_path / "original")
    before = {p.relative_to(store.directory): p.read_bytes() for p in store.directory.rglob("*") if p.is_file()}
    shutil.copytree(store.directory, tmp_path / "backup")
    shutil.copytree(tmp_path / "backup", tmp_path / "restored")
    restored = ConversationStore(tmp_path / "restored")
    reader = SessionArtifactReader(restored, cid, source_status=lambda _: "valid")
    assert reader.read("task", "report", content_hash=content_hash)["sections"]
    assert before == {p.relative_to(store.directory): p.read_bytes() for p in store.directory.rglob("*") if p.is_file()}
    # Corrupt only the disposable restored copy, never the original/backup.
    target = next(p for p in restored.directory.rglob("*") if p.is_file() and p.stem == content_hash)
    target.write_text("{}")
    from aika.research_workspace import WorkspaceError
    with pytest.raises(WorkspaceError): reader.index("task", "report")


@pytest.mark.parametrize("selected_section", ["s0", "s1"])
def test_model_read_loop_durable_receipts_reuse_after_isolated_resume(tmp_path, monkeypatch, selected_section):
    from aika.qa_engine import QAEngine
    from aika.research_runtime import TaskResearchRuntime
    from aika.agents.centralized import CentralLLMBudget
    from aika.research_recovery import read_graph_checkpoint
    from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM
    store, cid, _, _ = report_store(tmp_path / "original")
    class Selector(StructuredMultiAgentLLM):
        physical_calls = 0
        inputs = []
        def chat_json(self, **kwargs):
            self.physical_calls += 1
            self.inputs.append(kwargs)
            payload = json.loads(kwargs["user_prompt"])
            if payload["reads"]:
                return {"action": "done"}
            row = payload["catalog"][0]
            return {"action": "read", **{key: row[key] for key in ("task_id", "artifact_id", "content_hash")},
                    "section_ids": [selected_section], "cursor": 0, "max_tokens": 2048}
    model = Selector()
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=model)
    turn = {"task_id": "child", "question": "展开收入", "status": "pending", "lead_role_id": "chief",
            "thinking_enabled": False, "reasoning_effort": "", "request_id": "child", "request_signature": "child", "events": [], "answer": "", "result": {}}
    runtime = TaskResearchRuntime.initial(store, cid, turn, engine)
    turn["session_memory"] = build_session_memory(store.get(cid))
    turn["session_catalog"] = SessionArtifactReader(store, cid, source_status=lambda _: "valid").search("收入")["candidates"]
    runtime.initialize_inputs(turn, memory_history(turn["session_memory"]))
    store.begin_task(cid, turn); runtime.start()
    def graph_for(r):
        graph = r.resume_graph_state()
        graph["llm_client"] = CentralLLMBudget(model, max_calls=12, context_budget=r.budget,
            research_runtime=r, token_counter=r.counter).client("planning")
        return graph
    with runtime.using("plan"):
        run_session_reads(runtime, graph_for(runtime), "展开收入")
    assert model.physical_calls == 2
    assert runtime.session_read_pages[0]["sections"][0]["section_id"] == selected_section
    # Missing E1 in the synthetic registry must not select evidence_uid=None.
    assert runtime.session_import_bundles == []
    assert {o.method for o in runtime.state().budget.operations if o.kind == "read"} == {"search_session_artifacts", "read_session_artifact"}
    budget = runtime.state().budget.model_dump(mode="json")
    store.interrupt_task(cid, "child", "合成中断")
    original_bytes = {p.relative_to(store.directory): p.read_bytes() for p in store.directory.rglob("*") if p.is_file()}
    shutil.copytree(store.directory, tmp_path / "backup")
    shutil.copytree(tmp_path / "backup", tmp_path / "restored")
    restored = ConversationStore(tmp_path / "restored")
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "true")
    saved = restored.task(cid, "child")["research"]
    resumed = TaskResearchRuntime.prepare_resume(restored, cid, "child", engine, expected_checkpoint_id=saved["checkpoint_id"],
        expected_revision=saved["revision"], source_status=lambda _: "valid")
    with resumed.using("plan"):
        run_session_reads(resumed, graph_for(resumed), "展开收入")
    if model.physical_calls != 2:
        import difflib
        old = json.dumps(model.inputs[0], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
        new = json.dumps(model.inputs[2], ensure_ascii=False, indent=2, sort_keys=True).splitlines()
        pytest.fail("replayed physical request changed:\n" + "\n".join(difflib.unified_diff(old, new)))
    assert resumed.state().budget.model_dump(mode="json") == budget
    assert original_bytes == {p.relative_to(store.directory): p.read_bytes() for p in store.directory.rglob("*") if p.is_file()}


def test_critical_memory_is_pinned_and_budget_rejects_before_physical_call(tmp_path):
    from tests.support.resume import setup
    from aika.agents.centralized import CentralLLMBudget
    store, cid, engine, runtime = setup(tmp_path / "conv")
    runtime.session_memory = build_session_memory({"turns": [user("只看2025年，单位亿元\n" + "|财务行|完整值|\n" * 2000)]})
    runtime.budget = ContextBudget(5000, 1000, 100, 100)
    model = CentralLLMBudget(engine.llm_client, max_calls=12, context_budget=runtime.budget,
                            research_runtime=runtime, token_counter=runtime.counter).client("planning")
    before = engine.llm_client.counts.copy()
    with runtime.using("plan"), pytest.raises(ContextBudgetExhausted):
        model.chat_json(system_prompt="规划", user_prompt=json.dumps({"question": "当前问题完整保留"}, ensure_ascii=False))
    assert engine.llm_client.counts == before
    assert not runtime.state().budget.operations


def test_old_prompt_version_refuses_continuation_but_retains_local_read(tmp_path):
    from tests.support.resume import setup
    from aika.research_state import ResearchState, revised, config_fingerprint
    from aika.research_recovery import local_resume_reason
    store, cid, engine, runtime = setup(tmp_path / "conv")
    # Construct an isolated historical input before publication, retaining an
    # internally matching graph fingerprint instead of mutating live history.
    state = runtime.state()
    config = {k: v for k, v in state.effective_config.items() if k not in {"answer_style_version", "session_context_version"}}
    historical = revised(state, effective_config=config, config_fingerprint=config_fingerprint(config))
    assert local_resume_reason(store, historical) == "config_incompatible"
    assert store.get(cid)["turns"][0]["question"] == state.original_question


def test_automatic_followup_reimports_original_evidence_with_scoped_citations(tmp_path, isolated):
    from aika.qa_engine import QAEngine
    from tests.support.centralized import StructuredMultiAgentLLM, SingleRagIndex
    from tests.support.conversations import request, wait_for
    class Selector(StructuredMultiAgentLLM):
        def chat_json(self, **kwargs):
            if "你正在读取同会话旧研究成果" in kwargs["system_prompt"]:
                payload = json.loads(kwargs["user_prompt"])
                if payload["reads"]:
                    return {"action": "done"}
                row = payload["catalog"][0]
                return {"action": "read", **{key: row[key] for key in ("task_id", "artifact_id", "content_hash")},
                        "section_ids": [row["sections"][0]["section_id"]], "cursor": 0, "max_tokens": 4096}
            return super().chat_json(**kwargs)
    store = ConversationStore(tmp_path / "conv"); cid = store.create()["id"]
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=Selector())
    parent = isolated.submit(store, cid, request("浪潮信息有哪些AI服务器业务？"), engine, None, lambda c: c)
    saved = wait_for(store, cid, parent["task_id"], timeout=30)
    assert saved["status"] == "completed", saved.get("error")
    original = json.dumps(saved, sort_keys=True, ensure_ascii=False)
    child = isolated.submit(store, cid, request("展开浪潮信息的AI服务器业务"), engine, None, lambda c: c)
    final = wait_for(store, cid, child["task_id"], timeout=30)
    assert final["status"] == "completed", final.get("error")
    assert final["research"]["import_provenance"][0]["source_task_id"] == parent["task_id"]
    assert any(entry.get("origin_task_id") == parent["task_id"] and entry["type"] == "evidence"
               for entry in final["research"]["manifest"].values())
    assert {"search_session_artifacts", "read_session_artifact"} <= {op["method"] for op in final["research"]["budget"]["operations"] if op["kind"] == "read"}
    assert json.dumps(store.task(cid, parent["task_id"]), sort_keys=True, ensure_ascii=False) == original


@pytest.mark.parametrize("overlap", [True, False])
def test_read_overlap_rejected_before_receipt_and_round_limit_is_explicit(tmp_path, overlap):
    from aika.qa_engine import QAEngine
    from aika.research_runtime import TaskResearchRuntime
    from aika.agents.centralized import CentralLLMBudget
    from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM
    text = "\n".join(f"# 节{i}\n\n第{i}节完整文本\n" for i in range(6))
    store, cid, _, _ = report_store(tmp_path / "conv", text=text)
    class Selector(StructuredMultiAgentLLM):
        def chat_json(self, **kwargs):
            payload = json.loads(kwargs["user_prompt"]); row = payload["catalog"][0]
            ids = ["s0", "s1"] if overlap and payload["reads"] else [f's{len(payload["reads"])}']
            return {"action": "read", **{key: row[key] for key in ("task_id", "artifact_id", "content_hash")},
                    "section_ids": ids, "cursor": 0, "max_tokens": 1024}
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=Selector())
    turn = {"task_id": "child", "question": "读取", "status": "pending", "lead_role_id": "chief", "thinking_enabled": False,
            "reasoning_effort": "", "request_id": "child", "request_signature": "child", "events": [], "result": {}, "answer": ""}
    r = TaskResearchRuntime.initial(store, cid, turn, engine)
    turn["session_catalog"] = SessionArtifactReader(store, cid, source_status=lambda _: "valid").search("节")["candidates"]
    r.initialize_inputs(turn, []); store.begin_task(cid, turn); r.start()
    graph = r.resume_graph_state()
    graph["llm_client"] = CentralLLMBudget(engine.llm_client, max_calls=12, context_budget=r.budget,
        research_runtime=r, token_counter=r.counter).client("planning")
    with r.using("plan"):
        if overlap:
            with pytest.raises(OperationBlocked, match="重复成果节"):
                run_session_reads(r, graph, "读取")
        else:
            run_session_reads(r, graph, "读取")
    read_ops = [op for op in r.state().budget.operations if op.method == "read_session_artifact"]
    assert len(read_ops) == (1 if overlap else 4) and all(op.status == "succeeded" for op in read_ops)
    if not overlap:
        assert r.session_read_diagnostics["stop_reason"] == "round_limit"
        assert r.session_read_diagnostics["all_reports_read"] is False


@pytest.mark.parametrize("conflicting_sources", [False, True])
def test_import_dedup_keeps_primary_origin_and_complete_multi_parent_mapping(tmp_path, conflicting_sources):
    from aika.qa_engine import QAEngine
    from aika.research_runtime import TaskResearchRuntime, selected_artifacts, SourceUnavailable
    from aika.question_planner import heuristic_plan_question
    from aika.agents.planner import TaskPlanner
    from aika.research_plan import digest
    from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM
    store, cid, _, _ = report_store(tmp_path / "conv")
    first = selected_artifacts(store, cid, "task", ["evidence"], source_status=lambda _: "valid")
    # Unit-test two already-validated importer bundles. Public selection and
    # scope validation are independently covered by the reader tests above.
    second = copy.deepcopy(first); second["source_task_id"] = "second-parent"
    if conflicting_sources:
        original = second["artifacts"][0]["entry"]
        second["artifacts"][0]["entry"] = ArtifactEntry.model_validate({**original.model_dump(), "source_dependencies": [
            SourceDependency(source_id="different-source", version="1", content_hash=digest("different"))]})
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=SingleRagIndex(), llm_client=StructuredMultiAgentLLM())
    turn = {"task_id": "child", "question": "核对浪潮信息业务", "status": "pending", "lead_role_id": "chief",
            "thinking_enabled": False, "reasoning_effort": "", "request_id": "child", "request_signature": "child", "events": [], "result": {}, "answer": ""}
    r = TaskResearchRuntime.initial(store, cid, turn, engine)
    r.initialize_inputs(turn, []); store.begin_task(cid, turn); r.start()
    r.session_import_bundles = [first, second]
    plan = heuristic_plan_question(turn["question"])
    if conflicting_sources:
        with pytest.raises(SourceUnavailable, match="来源依赖冲突"):
            r.attach(plan, TaskPlanner(max_steps=4).plan(turn["question"], plan))
    else:
        r.attach(plan, TaskPlanner(max_steps=4).plan(turn["question"], plan))
        provenance = r.state().import_provenance
        assert [p["source_task_id"] for p in provenance] == ["task", "second-parent"]
        local_id = provenance[0]["artifact_mapping"]["evidence"]
        assert provenance[1]["artifact_mapping"]["evidence"] == local_id
        assert r.state().manifest[local_id].origin_task_id == "task"


def test_fixed_question_sequence_preserves_scope_and_question_specific_prompts():
    from aika.question_planner import heuristic_plan_question
    from aika.qa_generation import build_generation_request
    questions = ["你好", "浪潮信息是什么公司", "为什么浪潮信息布局AI服务器", "比较曙光和Inspur的2025年收入，单位亿元",
        "请把刚才比较写成报告，使用两段文字", "第二家呢", "只展开刚才风险", "更正：只看2024年，单位万元",
        "回到较早的研究结论，保留原始来源", "核对完整表格\n\n单位：万元\n\n|公司|2024年收入|\n|---|---|\n|浪潮信息|20|", "原始来源删除后还能使用吗"]
    turns = []
    for index, question in enumerate(questions):
        memory = build_session_memory({"turns": [*turns, user(question, f"q{index}")]})
        contextual = contextual_question(question, memory)
        if question == "第二家呢":
            assert "浪潮信息" in contextual and "中科曙光" not in contextual
            assert "2025年" in contextual and "亿元" in contextual
        if index >= 7:
            assert memory["constraints"]["periods"]["values"] == ["2024年"]
            assert memory["constraints"]["units"]["values"] == ["万元"]
        plan = heuristic_plan_question(contextual)
        requests = [build_generation_request(question, contextual, [], plan, [], [], {}, messages=mode) for mode in (False, True)]
        for request in requests:
            prompt = request.get("user_prompt") or request["messages"][-1]["content"]
            payload = json.loads(prompt[prompt.index("{"):])
            assert question in payload["question"] and "输出结构固定为" not in prompt
            system = request.get("system_prompt") or request["messages"][0]["content"]
            assert "按当前问题和 question_plan" in system and "用户明确的结构、篇幅要求优先" in system
        turns.append(user(question, f"q{index}", answer="长研究正文" * 1000))
    assert "长研究正文" not in str(memory_history(memory))


def test_catalog_freezes_all_report_identities_before_ordinal_resolution():
    from types import SimpleNamespace
    turns = [{"task_id": f"parent-{i}", "status": "completed", "research": {"report_artifact_id": f"report-{i}",
              "manifest": {f"report-{i}": {"type": "final_result", "content_hash": f"{i:064x}"}}}} for i in range(30)]
    store = SimpleNamespace(get=lambda cid: {"id": cid, "turns": turns})
    def forbidden(*args):
        pytest.fail("freezing identifiers fetched report bodies or live sources")
    frozen = SessionArtifactReader(store, "session", source_status=forbidden).freeze_catalog()
    assert len(frozen) == 30
    assert frozen[0]["task_id"] == "parent-0" and frozen[-1]["task_id"] == "parent-29"
    assert all(set(row) == {"task_id", "artifact_id", "content_hash"} for row in frozen)
