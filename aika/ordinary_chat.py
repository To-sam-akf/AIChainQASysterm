"""Tool-free ordinary conversation. No engine, retrieval or artifact dependencies."""
from __future__ import annotations

import json
import re

from aika.llm_client import OpenAICompatibleClient
from aika.research_context import ContextBudget, ModelTokenCounter

SYSTEM_PROMPT = """你是 AIKA 的 AI 助手。用用户的语言自然回答，按问题控制篇幅，不套用投研报告栏目。
本轮是普通对话，没有检索、浏览、图谱、资料读取、证据核验或任何工具。
一般解释可基于已有知识回答，但不得伪造引用、证据编号或声称查过资料、刚刚验证。
对于明确要求最新数据、可核验来源或正式研究结论的问题，说明本轮未检索/核验，建议用户手动打开研究流程后重新提交；不得自行切换模式。
历史仅供理解对话，旧回答不是核验事实；用户当前问题与明确纠正优先。需要旧研究正文时提示手动打开研究流程。
"""
CORRECTION = re.compile(r"更正|纠正|改为|改成|不是.+是|只看|以.+为准|correction|instead", re.I)


class OrdinaryChatError(RuntimeError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def create_client(observer):
    # Each task owns a lightweight client. It uses requests' short-lived HTTP
    # sessions; there is no shared pool or research client to close at shutdown.
    try:
        return OpenAICompatibleClient(request_observer=observer)
    except (ValueError, TypeError):
        raise OrdinaryChatError("model_unavailable", "普通模型不可用，请检查 LLM 密钥、地址、模型和输出配置后重试。") from None


def build_messages(conversation, question, client):
    try:
        budget = ContextBudget.from_env()
        if budget is None or client.max_tokens <= 0:
            raise ValueError()
        budget = ContextBudget(budget.window, max(budget.output_reserve, client.max_tokens),
                               budget.overhead, budget.safety_margin)
        available = budget.available
    except (ValueError, TypeError):
        raise OrdinaryChatError("model_unavailable", "普通模型上下文窗口或输出预留未配置或无效，请检查现有模型预算配置。") from None
    count = ModelTokenCounter(client.model)
    history = []
    for turn in conversation.get("turns", []):
        if not turn.get("question"):
            continue
        pair = [{"role": "user", "content": turn["question"]}]
        if (turn.get("research_enabled") is False and turn.get("status") == "completed"
                and turn.get("answer")):
            pair.append({"role": "assistant", "content": turn["answer"]})
        history.append(pair)
    mandatory = {i for i, pair in enumerate(history) if CORRECTION.search(pair[0]["content"])}
    selected = set(mandatory)
    def assemble(indices):
        return [{"role": "system", "content": SYSTEM_PROMPT},
                *[message for i in sorted(indices) for message in history[i]],
                {"role": "user", "content": question}]
    def cost(indices):
        return count(json.dumps(assemble(indices), ensure_ascii=False))
    if cost(selected) > available:
        raise OrdinaryChatError("context_budget_exhausted", "当前问题和明确纠正超出模型上下文预算，请缩短内容或新开会话。")
    for i in range(len(history) - 1, max(-1, len(history) - 25), -1):
        if cost(selected | {i}) > available:
            # Never silently drop the immediate referent of a follow-up.
            if i == len(history) - 1:
                raise OrdinaryChatError("context_budget_exhausted", "当前问题所需的最近对话超出模型预算，请缩短内容或新开会话。")
            break
        selected.add(i)
    messages = assemble(selected)
    return messages, {"context_tokens": cost(selected), "context_count_mode": count.kind,
                      "context_window": budget.window, "output_reserve": budget.output_reserve,
                      "history_turns": len(selected), "omitted_history_turns": len(history) - len(selected)}


def usage_metadata(value):
    """Retain numeric token counters only; provider extras are not log-safe."""
    if not isinstance(value, dict):
        return None
    result = {}
    for key, item in value.items():
        if isinstance(key, str) and key.endswith("_tokens") and type(item) is int and item >= 0:
            result[key] = item
        elif isinstance(key, str) and key.endswith("_tokens_details"):
            details = usage_metadata(item)
            if details:
                result[key] = details
    return result or None


def failure(observations, exc):
    if isinstance(exc, OrdinaryChatError):
        return exc.code, str(exc)
    statuses = [row.get("http_status") for row in observations]
    if 429 in statuses:
        return "rate_limited", "普通模型请求过于频繁，请稍后重试。"
    if any(row.get("timeout") for row in observations):
        return "model_timeout", "普通模型响应超时，请稍后重试。"
    return "provider_error", "普通模型服务请求失败，请检查模型配置或稍后重试。"
