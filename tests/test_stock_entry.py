from fastapi.testclient import TestClient
import pytest

from aika import api, api_deps, conversation_tasks
from aika.conversation_store import ConversationStore
from aika.qa_engine import QAEngine
from aika.rag_index import RagHit
from tests.support.centralized import StructuredMultiAgentLLM


class Index:
    def search(self, question, *, top_k, filters):
        del question, top_k, filters
        return [RagHit(chunk_id="entry-1", report_id="annual_000977_2025",
            source_title="浪潮信息2025年年度报告", source_tier="1", source_type="annual_report",
            page="1", section="主营业务", content_type="text", table_id="", company="浪潮信息",
            text="浪潮信息主营业务为AI服务器。", snippet="浪潮信息主营业务为AI服务器。", score=10,
            published_at="2026-04-11", period="2025")]


@pytest.fixture
def session(tmp_path, monkeypatch):
    store = ConversationStore(tmp_path)
    cid = store.create()["id"]
    monkeypatch.setitem(api.app.dependency_overrides, api.get_conversation_store, lambda: store)
    engine = QAEngine(data_version="offline-fixture-v1", rag_index=Index(),
                      llm_client=StructuredMultiAgentLLM())
    monkeypatch.setattr(api_deps, "_cached_qa_engine", lambda: engine)
    runtime = conversation_tasks.ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    yield TestClient(api.app), f"/api/conversations/{cid}"
    runtime.shutdown()
    engine.close()


def test_entry(session):
    http, url = session
    stock = {"stock_code": "000977"}
    body = dict(question="单股研究", research_enabled=True, investment_research=stock, request_id="one")
    turn = http.post(url + "/messages", json=body).json()["turn"]
    assert turn["investment_research"]["full_name"] == "浪潮电子信息产业股份有限公司"
    assert turn["investment_research"]["fundamental_months"] == {"min": 12, "max": 36}
    assert turn["investment_research"]["event_months"] == {"min": 1, "max": 3}
    assert turn["status"] == "completed"
    assert turn["investment_research"]["as_of"].endswith("+08:00")
    stream = http.post(url + "/messages/stream", json=body)
    assert "event: final" in stream.text and turn["task_id"] in stream.text
    assert turn["investment_research"]["as_of"] in stream.text
    stock["event_months"] = {"min": 2, "max": 2}
    assert http.post(url + "/messages", json=body).status_code == 409
    assert len(http.get(url).json()["turns"]) == 1


@pytest.mark.parametrize("suffix", ["", "/stream"])
def test_validation(session, suffix):
    http, url = session
    endpoint = url + "/messages" + suffix
    for invalid in [
        {"stock_code": "999999"}, {"stock_code": 977}, {"stock_code": ["000977"]},
        {"as_of": "2020-01-01T12:00"}, {"as_of": "2099-01-01T00:00Z"},
        {"event_months": {"min": 3, "max": 1}},
        {"fundamental_months": {"min": 0, "max": 3}}, {"framework_id": "unknown"},
    ]:
        params = {"stock_code": "000977", **invalid}
        assert http.post(endpoint, json=dict(question="研究", research_enabled=True,
                                             investment_research=params)).status_code == 422
    body = dict(question="研究", investment_research={"stock_code": "000977"})
    assert http.post(endpoint, json=body).status_code == 422
    assert not http.get(url).json()["turns"]
    assert any(c["stock_code"] == "000977" for c in http.get("/api/investment/companies").json())
    body["investment_research"].update(as_of="2020-01-01T00:00Z", event_months={"min": 2, "max": 2})
    response = http.post(endpoint, json={**body, "research_enabled": True})
    assert response.status_code == 200
    turn = http.get(url).json()["turns"][0]
    assert turn["investment_research"]["as_of"] == "2020-01-01T08:00:00+08:00"
    assert turn["investment_research"]["event_months"] == {"min": 2, "max": 2}
