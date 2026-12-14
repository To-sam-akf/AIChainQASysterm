"""Shared analysis-time retrieval and capturing-model fakes; no collected tests."""
from __future__ import annotations

import json
from aika.llm_client import ChatTextResult
from aika.rag_index import RagHit

BASE_TEXT = "BASE_FACT：浪潮信息主营业务为AI服务器，位于服务器整机环节。"
FUTURE_TEXT = "FUTURE_FACT：浪潮信息2025年度AI服务器收入100亿元。"
GRAPH_FUTURE = "GRAPH_FUTURE_FACT：浪潮信息新增AI服务器产品。"
BASE_REPORT = "research_AP202507161709977534"       # published 2025-07-16
FUTURE_REPORT = "annual_000977_2025"                 # published 2026-04-11, period 2025


class AsOfIndex:
    """Return documents regardless of cutoff; cutoff filtering happens downstream."""

    def __init__(self, documents=None):
        self.documents = list(documents or [
            {"report_id": BASE_REPORT, "text": BASE_TEXT},
            {"report_id": FUTURE_REPORT, "text": FUTURE_TEXT},
        ])
        self.calls = 0

    def search(self, question, *, top_k, filters):
        del question, top_k, filters
        self.calls += 1
        hits = []
        for row in self.documents:
            hits.append(RagHit(chunk_id=row.get("chunk_id", row["report_id"]),
                report_id=row["report_id"], source_title=row.get("title", "浪潮信息研究报告"),
                source_tier="1", source_type=row.get("source_type", "annual_report"),
                page=str(row.get("page", 1)), section="主营业务", content_type="text",
                table_id="", company="浪潮信息", text=row["text"], snippet=row["text"],
                score=10.0, published_at=row.get("published_at", ""), period=row.get("period", "")))
        return hits


class CapturingLLM:
    """Input-driven fake that records every model request for cutoff checks."""

    def __init__(self, agents=("rag",), missing_first=False):
        self.agents = tuple(agents)
        self.missing_first = missing_first
        self.review_calls = 0
        self.requests: list[str] = []

    def _record(self, method, **kwargs):
        self.requests.append(json.dumps({"method": method, **kwargs}, ensure_ascii=False, default=str))

    def chat_json(self, *, system_prompt, user_prompt, temperature=0.0, **kwargs):
        del temperature, kwargs
        self._record("chat_json", system_prompt=system_prompt, user_prompt=user_prompt)
        payload = json.loads(user_prompt)
        if "你正在读取同会话旧研究成果" in system_prompt:
            return {"action": "done"}
        if "中心调度 Agent" in system_prompt:
            return {"assignments": [
                {"agent_type": agent, "query": payload["question"], "filters": {},
                 "coverage_goals": payload["required_coverage"]}
                for agent in self.agents if agent in payload["available_agents"]]}
        if "查询 Agent" in system_prompt:
            return {"query": payload["question"], "filters": {}}
        if "证据审核 Agent" in system_prompt:
            self.review_calls += 1
            ids = [item["candidate_id"] for item in payload["candidates"]]
            missing = list(payload.get("required_coverage", [])) if self.missing_first and self.review_calls == 1 else []
            return {"accepted_ids": ids, "rejected_ids": [], "missing_coverage": missing, "conflicts": []}
        if "证据归纳 Agent" in system_prompt:
            return {"cards": [{"candidate_ids": [c["candidate_id"]], "title": c["title"],
                               "reason": "可核验原文"} for c in payload["candidates"]]}
        return {}

    def _answer(self, text):
        start = text.find("{")
        if start < 0:
            return "当前证据不足，无法确认。"
        try:
            payload = json.loads(text[start:])
        except ValueError:
            return "当前证据不足，无法确认。"
        lines = []
        for card in payload.get("evidence_cards") or []:
            evidence = card.get("evidence") or card.get("text")
            citation = card.get("citation_id")
            if evidence and citation:
                lines.append(f"{evidence} [{citation}]")
        if not lines:
            for artifact in (payload.get("research_context") or {}).get("artifacts") or []:
                content = artifact.get("content") if isinstance(artifact, dict) else None
                if isinstance(content, dict):
                    evidence = content.get("evidence") or content.get("text")
                    citation = content.get("citation_id")
                    if evidence and citation:
                        lines.append(f"{evidence} [{citation}]")
        return "\n\n".join(lines) if lines else "当前证据不足，无法确认。"

    def chat_text(self, *, system_prompt, user_prompt, temperature=0.2, **kwargs):
        del temperature, kwargs
        self._record("chat_text", system_prompt=system_prompt, user_prompt=user_prompt)
        return self._answer(user_prompt)

    def chat_messages(self, *, messages, temperature=0.2, **kwargs):
        del temperature, kwargs
        self._record("chat_messages", messages=messages)
        return ChatTextResult(content=self._answer(str(messages[-1].get("content", ""))))
