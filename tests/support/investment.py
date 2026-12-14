"""Shared single-stock session harness and controlled model; no collected tests."""
from __future__ import annotations

import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from aika import api, api_deps, conversation_tasks
from aika.conversation_store import ConversationStore
from aika.qa_engine import QAEngine
from tests.support.as_of import AsOfIndex, CapturingLLM


class SummaryLLM(CapturingLLM):
    """Controlled model that only points at selected evidence cards.

    The deterministic business section is expected to carry the graded AI
    association and formally disclosed share; the model must not invent AI
    revenue figures on its own.
    """

    def _answer(self, text):
        start = text.find("{")
        if start < 0:
            return "当前证据不足，无法确认。"
        try:
            payload = json.loads(text[start:])
        except ValueError:
            return "当前证据不足，无法确认。"
        citations = [card.get("citation_id") for card in payload.get("evidence_cards") or []
                     if card.get("citation_id")]
        if not citations:
            return "当前证据不足，无法确认。"
        return f"相关业务与 AI 业务关联证据已核对，详见下列依据 [{citations[0]}]。"


def build_stock_session(tmp_path, monkeypatch, *, model, documents=None, graph=None,
                        directory="conversations"):
    """Create an offline QA session with patched API dependencies."""
    store = ConversationStore(tmp_path / directory)
    cid = store.create()["id"]
    engine = QAEngine(data_version="offline-fixture-v1",
                      rag_index=AsOfIndex(documents), llm_client=model, csv_graph=graph)
    monkeypatch.setitem(api.app.dependency_overrides, api.get_conversation_store, lambda: store)
    monkeypatch.setattr(api_deps, "_cached_qa_engine", lambda: engine)
    runtime = conversation_tasks.ConversationTaskRuntime()
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    return SimpleNamespace(http=TestClient(api.app), base=f"/api/conversations/{cid}",
                           store=store, cid=cid, engine=engine, model=model, runtime=runtime)


def submit_stock_turn(session, *, question, stock_code="000977",
                      as_of="2026-06-01T12:00:00+08:00", stream=False, research=True,
                      framework_id=None, framework_version=None):
    """Submit one message through the public conversation entry and return the turn."""
    endpoint = session.base + ("/messages/stream" if stream else "/messages")
    if research:
        investment = {"stock_code": stock_code, "as_of": as_of,
                      "fundamental_months": {"min": 12, "max": 36},
                      "event_months": {"min": 1, "max": 3}}
        if framework_id is not None or framework_version is not None:
            investment.update(framework_id=framework_id, framework_version=framework_version)
        body = {"stock_code": stock_code, "question": question, "research_enabled": True,
                "thinking_enabled": False, "reasoning_effort": "",
                "investment_research": investment}
    else:
        body = {"question": question, "research_enabled": True, "thinking_enabled": False,
                "reasoning_effort": ""}
    response = session.http.post(endpoint, json=body)
    assert response.status_code == 200, response.text
    if not stream:
        return response.json()["turn"]
    assert "event: final" in response.text
    final = None
    for block in response.text.split("\n\n"):
        if block.startswith("event: final"):
            data = "\n".join(line[6:] for line in block.splitlines() if line.startswith("data: "))
            final = json.loads(data)
    assert final is not None
    return final["turn"]


def close_stock_session(session):
    session.runtime.shutdown()
    session.engine.close()
