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


def close_stock_session(session):
    session.runtime.shutdown()
    session.engine.close()
