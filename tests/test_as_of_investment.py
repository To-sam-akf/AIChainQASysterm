"""Analysis-time cutoff through the conversation entry and controlled model requests."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from aika import api, api_deps, conversation_tasks
from aika.as_of import cutoff_within, item_eligible, publication_eligibility
from aika.conversation_store import ConversationStore
from aika.frontend_data import LocalKnowledgeGraph
from aika.professional_qa import EvidenceCard
from aika.qa_engine import QAEngine
from aika.research_context import evidence_uid
from tests.support.as_of import (AsOfIndex, BASE_REPORT, BASE_TEXT, CapturingLLM,
                                FUTURE_REPORT, FUTURE_TEXT, GRAPH_FUTURE)


def stock_request(as_of, question="单股研究"):
    return {"stock_code": "000977", "question": question, "research_enabled": True,
            "thinking_enabled": False, "reasoning_effort": "",
            "investment_research": {"stock_code": "000977", "as_of": as_of,
                "fundamental_months": {"min": 12, "max": 36},
                "event_months": {"min": 1, "max": 3}}}


@pytest.fixture
def make_session(tmp_path, monkeypatch):
    created = []

    def build(*, documents=None, agents=("rag",), graph=None, missing_first=False):
        store = ConversationStore(tmp_path / f"conversations-{len(created)}")
        cid = store.create()["id"]
        model = CapturingLLM(agents=agents, missing_first=missing_first)
        engine = QAEngine(data_version="offline-fixture-v1", rag_index=AsOfIndex(documents),
                          llm_client=model, csv_graph=graph)
        created.append(engine)
        monkeypatch.setitem(api.app.dependency_overrides, api.get_conversation_store, lambda: store)
        monkeypatch.setattr(api_deps, "_cached_qa_engine", lambda: engine)
        runtime = conversation_tasks.ConversationTaskRuntime()
        monkeypatch.setattr(conversation_tasks, "runtime", runtime)
        created.append(runtime)
        return TestClient(api.app), f"/api/conversations/{cid}", store, cid, engine, model

    yield build
    for item in reversed(created):
        if hasattr(item, "shutdown"):
            item.shutdown()
        else:
            item.close()
    api.app.dependency_overrides.clear()


def post(http, url, body):
    response = http.post(url + "/messages", json=body)
    assert response.status_code == 200, response.text
    return response.json()["turn"]


def evidence_artifacts(store, cid, task_id):
    raw = store.task(cid, task_id)["research"]
    return [(key, store.read_research_artifact(cid, task_id, key, source_status=lambda _: "valid"))
            for key, entry in raw["manifest"].items() if entry["type"] == "evidence"]


def test_cutoff_boundaries_and_metadata_unit():
    assert publication_eligibility("2026-04-09", "2026-04-10T12:00:00+08:00") == (True, "eligible")
    assert publication_eligibility("2026-04-10", "2026-04-10T12:00:00+08:00") == (False, "publication_order_unknown")
    assert publication_eligibility("2026-04-11", "2026-04-11T12:00:00+08:00")[0] is False
    assert publication_eligibility("2026-04-11T08:00:00+08:00", "2026-04-11T09:00:00+08:00")[0] is True
    assert publication_eligibility("2026-04-11T10:00:00+08:00", "2026-04-11T09:00:00+08:00")[0] is False
    assert publication_eligibility("", "2026-04-11T09:00:00+08:00") == (False, "publication_time_unknown")
    assert publication_eligibility("2025-02-30", "2026-04-11T09:00:00+08:00") == (False, "publication_time_unknown")
    old = EvidenceCard(citation_id="E1", kind="rag", title="年报", source="浪潮信息2025年报",
                       company="浪潮信息", evidence="旧版本原文", published_at="2026-04-01",
                       period="2025", version="v1", page="8", section="主营业务")
    corrected = EvidenceCard(citation_id="E2", kind="rag", title="年报", source="浪潮信息2025年报",
                             company="浪潮信息", evidence="更正版本原文", published_at="2026-04-12",
                             period="2025", version="v2", page="8", section="主营业务")
    assert item_eligible(old, "2026-04-11T12:00:00+08:00")[0] is True
    assert item_eligible(corrected, "2026-04-11T12:00:00+08:00")[0] is False
    assert evidence_uid(old.to_dict()) != evidence_uid(corrected.to_dict())
    from aika.research_plan import ArtifactBuffer
    buffer = ArtifactBuffer()
    old_key = buffer.add("owner", "evidence", "review", old.to_dict())
    old_hash = buffer.manifest[old_key].content_hash
    old_payload = dict(buffer.objects[old_hash])
    new_key = buffer.add("owner", "evidence", "review", corrected.to_dict())
    assert new_key != old_key
    assert buffer.manifest[old_key].content_hash == old_hash
    assert buffer.objects[old_hash] == old_payload
    assert cutoff_within("2026-04-11T08:00:00+08:00", "2026-04-11T09:00:00+08:00")
    assert not cutoff_within("2026-04-11T10:00:00+08:00", "2026-04-11T09:00:00+08:00")
    assert not cutoff_within("2026-04-11", "2026-04-11T09:00:00+08:00")
    from aika.as_of import filter_hits
    from aika.research_claims import ResearchHit
    claim = ResearchHit(kind="claim", title="研报线索", text="未来研报正文", topic="算力",
                        source="2025年年度报告")
    kept, excluded = filter_hits([claim], "2026-04-11T09:00:00+08:00",
                                 stage="query_wave", agent="research")
    assert not kept and excluded[0]["reason_code"] == "publication_time_unknown"


def test_ordinary_conversation_turns_are_not_reported_as_cutoff_exclusions(tmp_path):
    from aika.session_artifacts import SessionArtifactReader
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    store.append_turn(cid, {"task_id": "ordinary", "question": "你好", "status": "completed",
                            "research_enabled": False, "answer": "你好",
                            "result": {"answer_type": "conversation"}})
    reader = SessionArtifactReader(store, cid, source_status=lambda _: "valid",
                                   cutoff="2026-04-11T12:00:00+08:00")
    assert reader.freeze_catalog() == []
    assert reader.catalog_exclusions == []


def test_conversation_before_after_and_same_day_visibility(make_session):
    http, url, store, cid, engine, model = make_session()
    before = post(http, url, stock_request("2026-04-10T12:00:00+08:00"))
    assert before["status"] == "completed"
    assert BASE_TEXT in before["answer"]
    assert FUTURE_TEXT not in json.dumps(before, ensure_ascii=False)
    assert FUTURE_TEXT not in "\n".join(model.requests)
    assert before["investment_research"]["as_of"] == "2026-04-10T12:00:00+08:00"
    assert store.task(cid, before["task_id"])["research"]["cutoff_date"] == "2026-04-10T12:00:00+08:00"
    assert (before["result"]["diagnostics"]["research_as_of"]["cutoff"]
            == "2026-04-10T12:00:00+08:00")
    assert before["result"]["diagnostics"]["research_as_of"]["excluded"]

    same_day = post(http, url, {**stock_request("2026-04-11T12:00:00+08:00"),
                                "request_id": "same-day"})
    assert same_day["status"] == "completed"
    assert FUTURE_TEXT not in json.dumps(same_day, ensure_ascii=False)
    assert any(row["reason_code"] == "publication_order_unknown"
               for row in same_day["result"]["diagnostics"]["research_as_of"]["excluded"])

    start = len(model.requests)
    after = post(http, url, {**stock_request("2026-04-12T12:00:00+08:00"), "request_id": "after"})
    assert after["status"] == "completed"
    assert FUTURE_TEXT in after["answer"]
    assert FUTURE_TEXT in "\n".join(model.requests[start:])
    artifacts = evidence_artifacts(store, cid, after["task_id"])
    future = next(data for _, data in artifacts if data.get("evidence") == FUTURE_TEXT)
    assert future["published_at"] == "2026-04-11"
    assert future["period"] == "2025"
    assert len(future["version"]) == 64 and future["page"] == "1" and future["section"] == "主营业务"
    assert future["provenance"]["report_id"] == FUTURE_REPORT
    assert future["provenance"]["chunk_id"] == FUTURE_REPORT
    assert future["provenance"]["source_url"].startswith("https://www.cninfo.com.cn/")
    old = next(data for _, data in artifacts if data.get("evidence") == BASE_TEXT)
    assert old["published_at"] == "2025-07-16" and len(old["version"]) == 64


def test_graph_and_supplement_requests_never_contain_future_facts(make_session):
    graph = LocalKnowledgeGraph(entities=[], relations=[{
        "relation_id": "r-future", "head_type": "Company", "head_name": "浪潮信息",
        "relation": "HAS_PRODUCT", "tail_type": "Product", "tail_name": "AI服务器",
        "evidence": GRAPH_FUTURE, "source_report_id": FUTURE_REPORT,
        "source_title": "浪潮信息2025年年度报告", "page": "2", "section": "主营业务",
        "source_tier": "1"}])
    http, url, store, cid, engine, model = make_session(agents=("graph", "rag"), graph=graph,
                                                         missing_first=True)
    before = post(http, url, stock_request("2026-04-10T12:00:00+08:00", "主营业务和风险是什么"))
    assert before["status"] == "completed"
    joined = "\n".join(model.requests)
    assert GRAPH_FUTURE not in joined and FUTURE_TEXT not in joined
    assert GRAPH_FUTURE not in json.dumps(before, ensure_ascii=False)
    rounds = before["result"]["diagnostics"]["multi_agent"]["rounds"]
    assert len(rounds) >= 2  # A supplement wave was actually executed.
    start = len(model.requests)
    after = post(http, url, {**stock_request("2026-04-12T12:00:00+08:00", "主营业务和风险是什么"),
                             "request_id": "after-graph"})
    assert after["status"] == "completed"
    joined_after = "\n".join(model.requests[start:])
    assert GRAPH_FUTURE in joined_after
    assert FUTURE_TEXT in joined_after


def test_old_results_session_and_explicit_import_do_not_leak_future_facts(make_session):
    http, url, store, cid, engine, model = make_session()
    first = post(http, url, stock_request("2026-04-12T12:00:00+08:00"))
    assert first["status"] == "completed" and FUTURE_TEXT in first["answer"]
    first_task = first["task_id"]
    # Same conversation, earlier cutoff: session report catalog must not expose the later result.
    start = len(model.requests)
    second = post(http, url, {**stock_request("2026-04-10T12:00:00+08:00"), "request_id": "earlier"})
    assert second["status"] == "completed"
    joined = "\n".join(model.requests[start:])
    assert FUTURE_TEXT not in joined
    assert FUTURE_TEXT not in json.dumps(second, ensure_ascii=False)
    assert any(row.get("reason_code") in {"old_result_cutoff", "publication_order_unknown"}
               for row in second["result"]["diagnostics"]["research_as_of"]["excluded"])
    # Explicit selection of the later report into an earlier-cutoff task is also filtered.
    report_id = store.task(cid, first_task)["research"]["report_artifact_id"]
    start = len(model.requests)
    imported = post(http, url, {
        "question": "截至2026-04-10，浪潮信息主营业务是什么",
        "research_enabled": True, "thinking_enabled": False, "reasoning_effort": "",
        "request_id": "import-earlier", "source_task_id": first_task, "artifact_ids": [report_id],
    })
    joined = "\n".join(model.requests[start:])
    assert FUTURE_TEXT not in joined
    assert FUTURE_TEXT not in json.dumps(imported, ensure_ascii=False)
    assert any(row.get("reason_code") == "old_result_cutoff"
               for row in imported["result"]["diagnostics"]["research_as_of"]["excluded"])


def _stop_before_publish(tmp_path):
    from aika.research_recovery import read_graph_checkpoint
    from aika.research_runtime import TaskResearchRuntime
    from aika.agents.roles import role_context
    from tests.support.resume import StopAfterCommit
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=AsOfIndex(), llm_client=CapturingLLM())
    turn = {"task_id": "research", "question": "截至2026-04-10，浪潮信息主营业务是什么",
            "research_question": "截至2026-04-10，浪潮信息主营业务是什么",
            "status": "pending", "lead_role_id": "chief", "thinking_enabled": False,
            "reasoning_effort": "", "request_id": "request", "request_signature": "signature",
            "events": [], "answer": "", "result": {},
            "investment_research": {"stock_code": "000977", "as_of": "2026-04-10T12:00:00+08:00",
                "fundamental_months": {"min": 12, "max": 36}, "event_months": {"min": 1, "max": 3},
                "company": "浪潮信息", "full_name": "浪潮电子信息产业股份有限公司",
                "market": "SZ", "template_version": 1}}
    runtime = TaskResearchRuntime.initial(store, cid, turn, engine)
    runtime.initialize_inputs(turn, [])
    store.begin_task(cid, turn)
    runtime.start()
    original = runtime.checkpoint_stage
    def stop_at_verify(stage, graph, next_node):
        original(stage, graph, next_node)
        if stage == "verify_answer":
            raise StopAfterCommit()
    runtime.checkpoint_stage = stop_at_verify
    try:
        with pytest.raises(StopAfterCommit):
            with role_context(runtime.event, "chief", fallback_tools=False):
                engine.answer_question(runtime.state().original_question, thinking_enabled=False,
                                       research_runtime=runtime)
        state = runtime.state()
        return store, cid, runtime, read_graph_checkpoint(store, state), state, engine
    except Exception:
        engine.close()
        raise


def _inject_manifest(tmp_path, key, kind, payload):
    from aika.research_checkpoint import ResearchUpdates
    from aika.research_state import ArtifactEntry
    store, cid, runtime, graph, state, engine = _stop_before_publish(tmp_path)
    content_hash = store.save_research_object(cid, state.task_id, attempt_id=state.attempt_id, value=payload)
    entry = ArtifactEntry(artifact_id=key, content_hash=content_hash, type=kind,
                          plan_item_id=state.plan.items[0].id, stage="verify_answer")
    store.merge_research_transition(cid, state.task_id, attempt_id=state.attempt_id,
                                    updates=ResearchUpdates(manifest_additions={key: entry}))
    return runtime, graph, engine


def test_publish_rechecks_manifest_evidence_against_cutoff(tmp_path):
    from aika.research_runtime import ReportNotVerified
    payload = {"kind": "rag", "title": "注入的未来证据", "company": "浪潮信息",
               "evidence": "INJECTED_FUTURE", "text": "INJECTED_FUTURE",
               "source": "未来公告", "published_at": "2026-04-11", "period": "2025",
               "version": "v1"}
    runtime, graph, engine = _inject_manifest(tmp_path, "injected-future", "evidence", payload)
    try:
        with pytest.raises(ReportNotVerified, match="分析时点"):
            runtime.publish(graph["result"])
    finally:
        engine.close()


def test_publish_rechecks_summary_scope_against_cutoff(tmp_path):
    from aika.research_runtime import ReportNotVerified
    payload = {"statement": "摘要包含未来事实", "status": "verified", "evidence_refs": [],
               "source_scope": [{"evidence_uid": "a" * 64, "period": "2025",
                                 "published_at": "2026-04-11", "as_of_date": "unknown"}]}
    runtime, graph, engine = _inject_manifest(tmp_path, "injected-summary", "note", payload)
    try:
        with pytest.raises(ReportNotVerified, match="摘要"):
            runtime.publish(graph["result"])
    finally:
        engine.close()
