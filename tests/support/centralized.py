"""Shared centralized fixtures and helpers; no collected tests."""
import json
import threading
import time
from aika.llm_client import ChatTextResult
from aika.rag_index import RagHit


class ConcurrencyProbe:
    def __init__(self, delay: float = 0.12) -> None:
        self.delay = delay
        self.active = 0
        self.peak = 0
        self.lock = threading.Lock()

    def run(self) -> None:
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(self.delay)
        with self.lock:
            self.active -= 1


class SlowGraphClient:
    def __init__(self, probe: ConcurrencyProbe) -> None:
        self.probe = probe

    def run_read_query(self, cypher, params, *, limit):
        del cypher, params, limit
        self.probe.run()
        return [
            {
                "company": "浪潮信息",
                "company_labels": ["Company"],
                "relation": "HAS_PRODUCT",
                "target": "AI服务器",
                "target_labels": ["Product"],
                "evidence": "浪潮信息布局AI服务器。",
                "source": "测试报告",
                "page": "1",
                "section": "主营业务",
                "source_tier": "1",
            }
        ]


class SingleRagIndex:
    def search(self, question, *, top_k, filters):
        del question, top_k, filters
        return [
            RagHit(
                chunk_id="chunk-1",
                report_id="report-1",
                source_title="测试报告",
                source_tier="1",
                source_type="annual_report",
                page="8",
                section="主营业务",
                content_type="text",
                table_id="",
                company="浪潮信息",
                text="浪潮信息布局AI服务器。",
                snippet="浪潮信息布局AI服务器。",
                score=10.0,
            )
        ]


class StructuredMultiAgentLLM:
    def chat_json(self, *, system_prompt, user_prompt, temperature=0.0, **kwargs):
        del temperature, kwargs
        payload = json.loads(user_prompt)
        if "你正在读取同会话旧研究成果" in system_prompt:
            return {"action": "done"}
        if "中心调度 Agent" in system_prompt:
            return {
                "assignments": [
                    {
                        "agent_type": "rag",
                        "query": payload["question"],
                        "filters": {},
                        "coverage_goals": payload["required_coverage"],
                    }
                ]
            }
        if "查询 Agent" in system_prompt:
            return {"query": payload["question"], "filters": {}}
        if "证据审核 Agent" in system_prompt:
            ids = [item["candidate_id"] for item in payload["candidates"]]
            return {
                "accepted_ids": ids,
                "rejected_ids": [],
                "missing_coverage": [],
                "conflicts": [],
            }
        if "证据归纳 Agent" in system_prompt:
            candidate = payload["candidates"][0]
            return {
                "cards": [
                    {
                        "candidate_ids": [candidate["candidate_id"]],
                        "title": "AI服务器原文证据",
                        "reason": "直接支撑问题",
                    }
                ]
            }
        return {}

    def chat_text(self, *, system_prompt, user_prompt, temperature=0.2, **kwargs):
        del system_prompt, user_prompt, temperature, kwargs
        return "核心判断：浪潮信息布局AI服务器 [E1]。"

    def chat_messages(self, *, messages, temperature=0.2, **kwargs):
        del messages, temperature, kwargs
        return ChatTextResult(content="核心判断：浪潮信息布局AI服务器 [E1]。")
