"""Chat-style knowledge management commands shared by conversation routes."""
from __future__ import annotations

import re
from typing import Any

from aika import api_deps


def is_knowledge_command(question: str) -> bool:
    context = any(word in question for word in ("知识库", "入库", "收录"))
    return context and any(word in question for word in ("保存", "收录", "存入", "存到", "加入", "添加", "入库", "查找", "列出", "有哪些资料", "删除", "移除", "重试", "重新处理"))


def knowledge_chat_result(question: str) -> dict[str, Any] | None:
    """Handle explicit knowledge management commands."""
    command = is_knowledge_command(question)
    saving = command and any(word in question for word in ("保存", "收录", "存入", "存到", "加入", "添加", "入库"))
    searching = command and any(word in question for word in ("查找", "列出", "有哪些资料"))
    deleting = command and any(word in question for word in ("删除", "移除"))
    retrying = command and any(word in question for word in ("重试", "重新处理"))
    if not (saving or searching or deleting or retrying):
        return None
    service = api_deps.knowledge_base()
    document = None
    if retrying:
        doc_id = re.search(r"\b[0-9a-f]{32}\b", question)
        if not doc_id:
            answer = "请提供需要重新处理的资料 ID。"
        else:
            document = service.retry(doc_id.group())
            answer = f"已重新处理资料《{document['title']}》，请查看索引状态。"
    elif saving:
        url = re.search(r"https?://[^\s，。；）)]+", question)
        quoted = re.search(r"[“\"](.+?)[”\"]", question, re.S)
        if url or quoted:
            outcome = service.create("url" if url else "text", url.group(0) if url else quoted.group(1))
            if "duplicate" in outcome:
                answer = f"资料已存在：{outcome['duplicate']['title']}。可在知识库页面选择创建新版本。"
            else:
                document = outcome
                answer = f"已接收资料《{outcome['title']}》，正在处理；请在知识库页面查看索引状态。"
        else:
            answer = "请提供网址，或用引号括起需要保存的文本；PDF 请在知识库页面上传。"
    elif deleting:
        doc_id = re.search(r"\b[0-9a-f]{32}\b", question)
        if "确认" in question and doc_id:
            try:
                doc = service.get(doc_id.group())
                service.delete(doc_id.group())
                answer = f"已删除《{doc['title']}》，并清理其原文与检索索引。"
            except KeyError:
                answer = "该资料不存在或已删除。"
        else:
            term = re.sub(r"(请|帮我|从|知识库|里面|中|的|把|将|删除|移除|资料|文档|文章|这份|这个|：|:|《|》|\s)", "", question)
            docs = service.list(term) if term else service.list()
            if docs:
                answer = "请选择要删除的资料，并回复“确认删除知识库 [资料ID]”：\n" + "\n".join(f"- {d['title']}（{d['document_id']}）" for d in docs[:20])
            else:
                answer = "未找到匹配的资料，请提供更准确的标题。"
    elif searching:
        docs = service.list()
        answer = "知识库资料：\n" + "\n".join(f"- {d['title']}（{d['status']}）" for d in docs[:30]) if docs else "知识库目前没有资料。"
    cards: list[dict[str, Any]] = []
    return {"question": question, "contextual_question": question, "answer": answer, "reasoning_content": "", "answer_type": "knowledge", "knowledge_document": document, "plan": {}, "cypher": "", "cypher_params": {}, "cypher_source": "", "graph_records": [], "rag_hits": [], "evidence_cards": cards, "evidence": cards, "research_outputs": {"report": {"title": "", "markdown": "", "sections": []}, "company_compare_table": {"columns": [], "rows": []}, "risk_checklist": [], "evidence_gaps": []}, "subgraph": [], "diagnostics": {}, "errors": []}
