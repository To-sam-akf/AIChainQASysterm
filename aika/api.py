"""FastAPI backend for the React AIQASYS frontend."""

from __future__ import annotations

import json
import asyncio
import copy
import base64
import binascii
import os
import re
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, model_validator
from aika.research_state import Identifier, Count
from aika.research_protocol import public_conversation, public_event, last_seq, safe_json, PUBLIC_ARTIFACT_TYPES

from aika.agents.research_agent import ResearchAgent
from aika.agents.store import AgentTaskNotFoundError, AgentTaskStore, InvalidAgentTaskError
from aika.conversation_store import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationStore,
    InvalidConversationError,
    now_iso,
    conversation_json,
    conversation_markdown,
    conversation_messages_from_turns,
)
from aika.curated_graph import DEFAULT_CURATED_DIR
from aika.eval.feedback import FeedbackStore, InvalidFeedbackError
from aika.eval.store import EvalRunNotFoundError, EvalRunStore, InvalidEvalRunError
from aika.frontend_data import LocalKnowledgeGraph, RELATION_LABELS, render_svg_graph, subgraph_edges
from aika.llm_client import load_dotenv
from aika.qa_engine import QAEngine, normalize_agent_max_steps, normalize_agent_runner
from aika.research_claims import normalize_claim_review


REASONING_EFFORTS = ["low", "medium", "high"]
EXAMPLE_QUESTIONS = [
    "液冷产业链有哪些上市公司，各自处于什么环节？",
    "中际旭创和新易盛在光模块业务上的差异是什么？",
    "继续说它们的主要风险",
    "英维克液冷业务进展和主要风险是什么？",
    "AI算力产业链当前最大的瓶颈是什么？",
]


class ConversationCreateRequest(BaseModel):
    title: str = ""


class ConversationTitleRequest(BaseModel):
    title: str


class ConversationPinRequest(BaseModel):
    pinned: bool


class ResearchResumeRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    request_id: Identifier
    expected_checkpoint_id: Identifier
    expected_revision: Count


class MessageCreateRequest(BaseModel):
    question: str
    thinking_enabled: bool | None = None
    reasoning_effort: str | None = None
    role_id: str | None = None
    request_id: str | None = None
    source_task_id: Identifier | None = None
    artifact_ids: list[Identifier] | None = None

    @model_validator(mode="after")
    def validate_artifact_selection(self):
        if (self.source_task_id is None) != (self.artifact_ids is None) or self.artifact_ids == []:
            raise ValueError("source_task_id 与非空 artifact_ids 必须同时提供")
        return self


class KnowledgeCreateRequest(BaseModel):
    kind: str
    content: str
    title: str = ""
    filename: str = ""
    duplicate_action: str = "check"
    document_id: str | None = None


class KnowledgeUpdateRequest(BaseModel):
    title: str
    tags: list[str] = []
    topic: str = ""
    company: str = ""


class AgentTaskCreateRequest(BaseModel):
    task_type: str = "research_brief"
    goal: str
    thinking_enabled: bool | None = None
    reasoning_effort: str | None = None


class ClaimReviewRequest(BaseModel):
    claim_text: str | None = None
    claim_type: str | None = None
    topic: str | None = None
    companies: list[str] | str | None = None
    mechanism: str | None = None
    direction: str | None = None
    horizon: str | None = None
    metric: str | None = None
    value: str | None = None
    unit: str | None = None
    evidence_span: str | None = None
    confidence: str | None = None
    as_of_date: str | None = None
    exposure_level: str | None = None
    review_status: str | None = None
    reviewer_note: str | None = None
    quality_flags: str | None = None
    conflict_group_id: str | None = None


class FeedbackCreateRequest(BaseModel):
    conversation_id: str = ""
    turn_index: int = 0
    question: str
    answer_hash: str = ""
    helpful: bool | None = None
    evidence_supported: bool | None = None
    missing_answer: bool | None = None
    human_score: int | None = None
    note: str = ""
    citation_ids: list[str] = []


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().casefold() not in {"0", "false", "no", "off", "disabled"}


def default_thinking_enabled() -> bool:
    model_name = os.getenv("LLM_MODEL", "").casefold()
    thinking_default = "deepseek" in os.getenv("LLM_BASE_URL", "").casefold() and (
        "reasoner" in model_name or "v4-pro" in model_name
    )
    return env_bool("LLM_THINKING_ENABLED", thinking_default)


def default_reasoning_effort() -> str:
    effort = os.getenv("LLM_REASONING_EFFORT", "low").strip() or "low"
    return effort if effort in REASONING_EFFORTS else "low"


def default_agent_enabled() -> bool:
    return env_bool("QA_ENABLE_AGENT", True)


def default_agent_max_steps() -> int:
    return normalize_agent_max_steps(os.getenv("QA_AGENT_MAX_STEPS", "4"))


def default_agent_runner() -> str:
    return normalize_agent_runner(os.getenv("QA_AGENT_RUNNER", "langgraph"))


@lru_cache(maxsize=1)
def _cached_conversation_store() -> ConversationStore:
    from aika.research_recovery import local_config_from_env
    from aika.conversation_store import DEFAULT_CONVERSATION_DIR
    return ConversationStore(Path(os.getenv("CONVERSATION_DATA_DIR", "").strip() or DEFAULT_CONVERSATION_DIR),
                             local_config=local_config_from_env)


@lru_cache(maxsize=1)
def _cached_agent_task_store() -> AgentTaskStore:
    return AgentTaskStore(Path(os.getenv("AGENT_TASK_DIR", "data/agent_tasks")))


@lru_cache(maxsize=1)
def _cached_eval_run_store() -> EvalRunStore:
    return EvalRunStore(Path(os.getenv("EVAL_RUN_DIR", "data/eval_runs")))


@lru_cache(maxsize=1)
def _cached_feedback_store() -> FeedbackStore:
    return FeedbackStore(Path(os.getenv("FEEDBACK_DIR", "data/feedback")))


_initialized_engines: list[QAEngine] = []
_initialized_knowledge_bases = []


@lru_cache(maxsize=1)
def _cached_qa_engine() -> QAEngine:
    engine = QAEngine.from_env()
    _initialized_engines.append(engine)
    return engine


def get_qa_engine_factory():
    return _cached_qa_engine


@lru_cache(maxsize=1)
def _cached_knowledge_graph() -> LocalKnowledgeGraph:
    data_dir = Path(os.getenv("KG_DATA_DIR", str(DEFAULT_CURATED_DIR)))
    if not (data_dir / "entities.csv").exists() or not (data_dir / "relations.csv").exists():
        return LocalKnowledgeGraph.from_csvs()
    return LocalKnowledgeGraph.from_dir(data_dir)


async def get_conversation_store() -> ConversationStore:
    return _cached_conversation_store()


async def get_agent_task_store() -> AgentTaskStore:
    return _cached_agent_task_store()


async def get_eval_run_store() -> EvalRunStore:
    return _cached_eval_run_store()


async def get_feedback_store() -> FeedbackStore:
    return _cached_feedback_store()


async def get_qa_engine() -> QAEngine:
    return _cached_qa_engine()


@lru_cache(maxsize=1)
def _cached_knowledge_base():
    from aika.knowledge_base import KnowledgeBase
    engine = _cached_qa_engine()
    if not engine.retrieval_store:
        raise HTTPException(status_code=503, detail="动态知识库需要启用 PostgreSQL 检索服务")
    semantic = engine.semantic_index
    service = KnowledgeBase(engine.retrieval_store, getattr(semantic, "embedding_client", None))
    _initialized_knowledge_bases.append(service)
    from aika.task_lifecycle import require_execution_active
    require_execution_active()
    service.recover()
    return service


def knowledge_base():
    return _cached_knowledge_base()


def source_reader():
    """Read-only access; never constructs KnowledgeBase or calls recover()."""
    from types import SimpleNamespace
    store = _cached_qa_engine().retrieval_store
    if store is None:
        raise HTTPException(status_code=503, detail="来源服务不可用")
    return SimpleNamespace(store=store)


def knowledge_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail="资料不存在")
    if isinstance(exc, (ValueError, UnicodeError, binascii.Error)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="知识库操作失败")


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
    service = knowledge_base()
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


def redact_deleted_sources(conversation: dict[str, Any]) -> dict[str, Any]:
    """Hide persisted evidence excerpts when their source has been deleted."""
    encoded = json.dumps(conversation, ensure_ascii=False)
    ids = set(re.findall(r"knowledge:([0-9a-f]{32})", encoded))
    dynamic_ids = ids | set(re.findall(r'"(?:document_id|source_id)": "([0-9a-f]{32})"', encoded))
    ids.update(re.findall(r'"(?:document_id|report_id)": "([0-9a-f]{32})"', encoded))
    ids.update(re.findall(r'"source_id": "([0-9a-f]{32})"', encoded))
    if not ids:
        return conversation
    service = source_reader()
    with service.store.pool.connection() as c:
        rows = c.execute("SELECT document_id, deleted_at, active_version FROM knowledge_documents WHERE document_id = ANY(%s)", (list(ids),)).fetchall()
    # An absent row cannot prove that a once-referenced source remains valid.
    # Legacy service adapters which omit the status are likewise unverified.
    found = {r["document_id"] for r in rows}
    deleted = (dynamic_ids - found) | {r["document_id"] for r in rows
                              if "deleted_at" not in r or r["deleted_at"] is not None}
    active_versions = {row["document_id"]: str(row["active_version"]) for row in rows
                       if row.get("active_version") is not None and row["document_id"] not in deleted}
    result = copy.deepcopy(conversation)
    for turn in result.get("turns", []):
        encoded_turn = json.dumps(turn, ensure_ascii=False)
        versions = set(re.findall(r"knowledge:([0-9a-f]{32}):(\d+)", encoded_turn))
        def dependency_versions(value):
            if isinstance(value, list):
                for item in value:
                    dependency_versions(item)
            elif isinstance(value, dict):
                source_id, version = value.get("source_id"), value.get("version")
                if source_id in active_versions and version is not None:
                    versions.add((source_id, str(version)))
                for item in value.values():
                    dependency_versions(item)
        dependency_versions(turn)
        stale = [{"source_id": doc, "saved_version": version, "active_version": active_versions[doc]}
                 for doc, version in sorted(versions) if doc in active_versions and version != active_versions[doc]]
        affected = False
        def scrub(value):
            nonlocal affected
            if isinstance(value, list):
                return [scrub(item) for item in value]
            if not isinstance(value, dict):
                return value
            ref = " ".join(str(value.get(key) or "") for key in ("semantic_ref_id", "chunk_id", "source", "source_title", "source_url", "report_id"))
            doc_ids = {str(value.get(key) or "") for key in ("document_id", "report_id", "source_id")}
            if doc_ids.intersection(deleted) or any(f"knowledge:{item}" in ref for item in deleted):
                affected = True
                for field in ("evidence", "evidence_span", "text", "snippet", "raw_text", "source_data"):
                    if value.get(field):
                        value[field] = "来源已删除"
                value["source_deleted"] = True
                value["source"] = "来源已删除"
            return {key: scrub(item) for key, item in value.items()}
        scrubbed = scrub(turn)
        turn.clear()
        turn.update(scrubbed)
        if affected:
            # A paraphrase, numeric conclusion, or split delta can leak a deleted
            # source without containing its verbatim excerpt. Hide the entire
            # derived turn instead of attempting substring replacement.
            def hide(value):
                if isinstance(value, list):
                    return [hide(item) for item in value]
                if isinstance(value, dict):
                    return {key: hide(item) for key, item in value.items()}
                if isinstance(value, str):
                    return "[来源已删除]"
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    return None
                return value
            turn["answer"] = "[来源已删除，相关研究成果已隐藏]"
            if turn.get("error"):
                turn["error"] = "[来源已删除，相关研究成果已隐藏]"
            if isinstance(turn.get("result"), dict):
                turn["result"] = hide(turn["result"])
            for event in turn.get("events", []):
                for key in set(event) - {"type", "seq", "role_id", "step_id", "status"}:
                    event[key] = hide(event[key])
            # Plan items and manifests can themselves contain derived text.
            turn.pop("research", None)
            turn["source_redacted"] = True
        elif stale:
            turn["source_stale"] = True
            turn["source_versions"] = stale
            warning = "\n\n来源版本提示：部分依据已有新版本；本轮结论保留原资料版本和适用时期，尚未按新版本重新核验。"
            turn["answer"] = str(turn.get("answer") or "") + warning
            if isinstance(turn.get("result"), dict):
                turn["result"]["answer"] = turn["answer"]
    return result


async def get_knowledge_graph() -> LocalKnowledgeGraph:
    return _cached_knowledge_graph()


def relation_label_options() -> dict[str, str]:
    return {"全部关系": "", **{label: relation for relation, label in RELATION_LABELS.items()}}


def http_error_from_store(exc: Exception) -> HTTPException:
    if isinstance(exc, ConversationConflictError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, ConversationNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")
    if isinstance(exc, InvalidConversationError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def http_error_from_agent_store(exc: Exception) -> HTTPException:
    if isinstance(exc, AgentTaskNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent task not found")
    if isinstance(exc, InvalidAgentTaskError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def http_error_from_eval_store(exc: Exception) -> HTTPException:
    if isinstance(exc, EvalRunNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Eval run not found")
    if isinstance(exc, InvalidEvalRunError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def http_error_from_feedback_store(exc: Exception) -> HTTPException:
    if isinstance(exc, InvalidFeedbackError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    return HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))


def sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def public_stream_payload(event: dict[str, Any]) -> dict[str, Any]:
    payload = public_event(event, research="revision" in event)
    payload.pop("type", None)
    return payload


def agent_task_markdown(task: dict[str, Any]) -> str:
    final_outputs = task.get("final_outputs") if isinstance(task.get("final_outputs"), dict) else {}
    research_outputs = task.get("research_outputs") if isinstance(task.get("research_outputs"), dict) else {}
    report = research_outputs.get("report") if isinstance(research_outputs, dict) else {}
    if not isinstance(report, dict):
        report = {}
    title = str(final_outputs.get("report_title") or report.get("title") or task.get("title") or "Agent 研究任务")
    report_markdown = str(final_outputs.get("report_markdown") or report.get("markdown") or final_outputs.get("qa_answer") or "")
    task_type = str(final_outputs.get("task_type") or task.get("task_type") or "")
    task_label = str(final_outputs.get("task_label") or task_type or "Agent 任务")
    lines = [
        f"# {title}",
        "",
        f"- 任务 ID：{task.get('task_id', '')}",
        f"- 任务类型：{task_label}（{task_type}）",
        f"- 状态：{task.get('status', '')}",
        f"- 用户目标：{task.get('goal', '')}",
        f"- 更新时间：{task.get('updated_at', '')}",
        "",
    ]
    task_outputs = research_outputs.get("task_outputs") if isinstance(research_outputs, dict) else {}
    task_output_markdown = agent_task_outputs_markdown(task_outputs if isinstance(task_outputs, dict) else {})
    if task_output_markdown:
        lines.extend([task_output_markdown, ""])
    if report_markdown:
        lines.extend([report_markdown, ""])
    gaps = research_outputs.get("evidence_gaps") if isinstance(research_outputs, dict) else []
    if isinstance(gaps, list) and gaps:
        lines.extend(["## 证据缺口", ""])
        for gap in gaps:
            if isinstance(gap, dict):
                lines.append(f"- {gap.get('gap', '')}（{gap.get('priority', '')}）")
        lines.append("")
    return "\n".join(lines)


def agent_task_outputs_markdown(task_outputs: dict[str, Any]) -> str:
    if not task_outputs:
        return ""
    schema_type = str(task_outputs.get("schema_type") or "")
    lines = ["## 任务结构化输出", "", f"- Schema：{schema_type or 'unknown'}", ""]
    title_map = {
        "compare_table": "公司对比表",
        "common_drivers": "共同驱动",
        "differences": "差异点",
        "risk_differences": "风险差异",
        "profile": "公司画像",
        "business_position": "业务卡位",
        "technology_products": "产品/技术",
        "indicators": "指标证据",
        "risks": "风险",
        "risk_checklist": "风险清单",
        "counter_evidence": "反证/边界",
        "follow_up_indicators": "跟踪指标",
        "evidence_gaps": "证据缺口",
        "missing_companies": "缺失公司证据",
        "missing_metrics": "缺失指标证据",
        "missing_risks": "缺失风险证据",
        "suggested_sources": "建议补充来源",
        "evidence_index": "证据索引",
    }
    for key, title in title_map.items():
        value = task_outputs.get(key)
        block = markdown_value_preview(value)
        if block:
            lines.extend([f"### {title}", "", block, ""])
    return "\n".join(lines).strip()


def markdown_value_preview(value: Any) -> str:
    if isinstance(value, dict):
        rows = value.get("rows")
        if isinstance(rows, list):
            return markdown_value_preview(rows)
        items = [(str(key), str(item)) for key, item in value.items() if item not in (None, "", [], {})]
        return "\n".join(f"- {key}：{item}" for key, item in items[:8])
    if isinstance(value, list):
        lines: list[str] = []
        for item in value[:8]:
            if isinstance(item, dict):
                text = str(
                    item.get("gap")
                    or item.get("risk")
                    or item.get("risks")
                    or item.get("evidence")
                    or item.get("indicator")
                    or item.get("business_position")
                    or item.get("suggested_source")
                    or item.get("company")
                    or item.get("scope")
                    or item
                )
                extra = str(item.get("citation_id") or item.get("priority") or "")
                lines.append(f"- {text}" + (f"（{extra}）" if extra else ""))
            elif item:
                lines.append(f"- {item}")
        return "\n".join(lines)
    if isinstance(value, str):
        return value
    return ""


router = APIRouter(prefix="/api")


@router.get("/status")
async def api_status(
    engine: QAEngine = Depends(get_qa_engine),
    graph: LocalKnowledgeGraph = Depends(get_knowledge_graph),
) -> dict[str, Any]:
    entity_counts = graph.entity_counts()
    relation_counts = graph.relation_counts()
    research_stats: dict[str, Any] = {}
    research_memory = getattr(engine, "research_memory", None)
    if research_memory is not None and hasattr(research_memory, "claim_stats"):
        research_stats = research_memory.claim_stats()
    return {
        "graph_backend": engine.status.graph_backend,
        "neo4j_enabled": engine.status.neo4j_enabled,
        "rag_enabled": engine.status.rag_enabled,
        "research_enabled": getattr(engine.status, "research_enabled", False),
        "embedding_enabled": getattr(engine.status, "embedding_enabled", False),
        "llm_enabled": engine.status.llm_enabled,
        "csv_graph_enabled": engine.status.csv_graph_enabled,
        "graph_data_dir": engine.status.graph_data_dir,
        "errors": {
            "graph": engine.status.graph_error,
            "rag": engine.status.rag_error,
            "research": getattr(engine.status, "research_error", ""),
            "embedding": getattr(engine.status, "embedding_error", ""),
            "llm": engine.status.llm_error,
        },
        "stats": {
            "companies": entity_counts.get("Company", 0),
            "reports": graph.reports_count(),
            "entities": len(graph.entities),
            "relations": len(graph.relations),
            "entity_counts": dict(entity_counts),
            "relation_counts": {RELATION_LABELS.get(key, key): value for key, value in relation_counts.items()},
            "research": research_stats,
        },
        "settings": {
            "thinking_enabled": default_thinking_enabled(),
            "reasoning_effort": default_reasoning_effort(),
            "reasoning_efforts": REASONING_EFFORTS,
            "agent_enabled": getattr(engine, "enable_agent", default_agent_enabled()),
            "agent_max_steps": getattr(engine, "agent_max_steps", default_agent_max_steps()),
            "agent_runner": getattr(engine, "agent_runner", default_agent_runner()),
            "multi_agent_max_workers": getattr(engine, "multi_agent_max_workers", 5),
            "multi_agent_max_llm_calls": getattr(engine, "multi_agent_max_llm_calls", 12),
            "multi_agent_task_timeout_seconds": getattr(engine, "multi_agent_task_timeout_seconds", 90.0),
            "hyde_enabled": getattr(engine, "enable_hyde", True),
            "hyde_query_mode": getattr(engine, "hyde_query_mode", "hybrid"),
            "hyde_max_chars": getattr(engine, "hyde_max_chars", 700),
        },
    }


@router.get("/examples")
async def api_examples() -> dict[str, list[str]]:
    return {"examples": EXAMPLE_QUESTIONS}


@router.get("/eval/runs")
async def list_eval_runs(
    limit: int = Query(20, ge=1, le=200),
    store: EvalRunStore = Depends(get_eval_run_store),
) -> dict[str, Any]:
    return {"runs": store.list(limit=limit)}


@router.get("/eval/runs/{run_id}")
async def get_eval_run(
    run_id: str,
    store: EvalRunStore = Depends(get_eval_run_store),
) -> dict[str, Any]:
    try:
        return store.get(run_id)
    except Exception as exc:
        raise http_error_from_eval_store(exc) from exc


@router.get("/feedback")
async def list_feedback(
    limit: int = Query(100, ge=1, le=500),
    store: FeedbackStore = Depends(get_feedback_store),
) -> dict[str, Any]:
    return {"feedback": store.list(limit=limit)}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def create_feedback(
    request: FeedbackCreateRequest,
    store: FeedbackStore = Depends(get_feedback_store),
) -> dict[str, Any]:
    try:
        feedback = store.save(request.model_dump())
    except Exception as exc:
        raise http_error_from_feedback_store(exc) from exc
    return {"feedback": feedback}


@router.get("/agent/tasks")
async def list_agent_tasks(
    limit: int = Query(50, ge=1, le=200),
    store: AgentTaskStore = Depends(get_agent_task_store),
) -> dict[str, Any]:
    return {"tasks": store.list(limit=limit)}


@router.post("/agent/tasks", status_code=status.HTTP_201_CREATED)
async def create_agent_task(
    request: AgentTaskCreateRequest,
    store: AgentTaskStore = Depends(get_agent_task_store),
    engine: QAEngine = Depends(get_qa_engine),
) -> dict[str, Any]:
    goal = request.goal.strip()
    if not goal:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Agent task goal cannot be empty")
    if request.reasoning_effort and request.reasoning_effort not in REASONING_EFFORTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reasoning effort")

    thinking_enabled = default_thinking_enabled() if request.thinking_enabled is None else request.thinking_enabled
    reasoning_effort = request.reasoning_effort or (default_reasoning_effort() if thinking_enabled else "")
    try:
        task = ResearchAgent(engine, store).run(
            task_type=request.task_type,
            goal=goal,
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort or None,
        )
    except Exception as exc:
        raise http_error_from_agent_store(exc) from exc
    return {"task": task}


@router.get("/agent/tasks/{task_id}")
async def get_agent_task(
    task_id: str,
    store: AgentTaskStore = Depends(get_agent_task_store),
) -> dict[str, Any]:
    try:
        return store.get(task_id)
    except Exception as exc:
        raise http_error_from_agent_store(exc) from exc


@router.get("/agent/tasks/{task_id}/export")
async def export_agent_task(
    task_id: str,
    format: str = Query("md", pattern="^(md|json)$"),
    store: AgentTaskStore = Depends(get_agent_task_store),
) -> Response:
    try:
        task = store.get(task_id)
    except Exception as exc:
        raise http_error_from_agent_store(exc) from exc
    fmt = format.casefold()
    safe_title = str(task.get("title") or task_id).strip() or task_id
    safe_title = "".join(char if char.isalnum() or char in "._-\u4e00-\u9fff" else "_" for char in safe_title).strip("_")
    safe_title = safe_title or task_id
    if fmt == "json":
        content = json.dumps(task, ensure_ascii=False, indent=2)
        filename = f"{safe_title}.json"
        media_type = "application/json; charset=utf-8"
    else:
        content = agent_task_markdown(task)
        filename = f"{safe_title}.md"
        media_type = "text/markdown; charset=utf-8"
    ascii_fallback = "agent_task.md" if fmt == "md" else "agent_task.json"
    headers = {
        "Content-Disposition": f"attachment; filename={ascii_fallback}; filename*=UTF-8''{quote(filename)}"
    }
    return Response(content=content, media_type=media_type, headers=headers)


@router.get("/conversations")
async def list_conversations(
    limit: int = Query(50, ge=1, le=200),
    store: ConversationStore = Depends(get_conversation_store),
) -> dict[str, Any]:
    items = store.list(limit=limit)
    return {"conversations": items, "recovery_diagnostics": list(store.recovery_diagnostics)}


@router.get("/knowledge/documents")
def list_knowledge_documents(q: str = "", service=Depends(knowledge_base)):
    return {"documents": service.list(q)}


@router.post("/knowledge/documents", status_code=201)
def create_knowledge_document(request: KnowledgeCreateRequest, service=Depends(knowledge_base)):
    try:
        if request.duplicate_action not in ("check", "version"):
            raise ValueError("无效的重复处理方式")
        from aika.knowledge_base import MAX_BYTES
        if len(request.content) > (MAX_BYTES * 4 // 3 + 8 if request.kind == "pdf" else MAX_BYTES):
            raise ValueError("内容超过大小限制")
        content = base64.b64decode(request.content, validate=True) if request.kind == "pdf" else request.content
        return service.create(request.kind, content, request.title, request.filename, request.duplicate_action, request.document_id)
    except Exception as exc:
        raise knowledge_error(exc) from exc


@router.get("/knowledge/documents/{document_id}")
def get_knowledge_document(document_id: str, version: int | None = Query(None, ge=1), service=Depends(knowledge_base)):
    try:
        return service.get(document_id, version=version)
    except Exception as exc:
        raise knowledge_error(exc) from exc


@router.patch("/knowledge/documents/{document_id}")
def update_knowledge_document(document_id: str, request: KnowledgeUpdateRequest, service=Depends(knowledge_base)):
    try:
        if not request.title.strip():
            raise ValueError("标题不能为空")
        return service.update(document_id, request.title.strip(), request.tags, request.topic, request.company)
    except Exception as exc:
        raise knowledge_error(exc) from exc


@router.post("/knowledge/documents/{document_id}/retry")
def retry_knowledge_document(document_id: str, service=Depends(knowledge_base)):
    try:
        return service.retry(document_id)
    except Exception as exc:
        raise knowledge_error(exc) from exc


@router.delete("/knowledge/documents/{document_id}", status_code=204)
def delete_knowledge_document(document_id: str, service=Depends(knowledge_base)):
    try:
        service.delete(document_id)
        return Response(status_code=204)
    except Exception as exc:
        raise knowledge_error(exc) from exc


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: ConversationCreateRequest,
    store: ConversationStore = Depends(get_conversation_store),
) -> dict[str, Any]:
    return store.create(title=request.title)


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    store: ConversationStore = Depends(get_conversation_store),
) -> dict[str, Any]:
    try:
        return public_conversation(store, store.capture(conversation_id))
    except Exception as exc:
        raise http_error_from_store(exc) from exc


@router.patch("/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: str,
    request: ConversationTitleRequest,
    store: ConversationStore = Depends(get_conversation_store),
) -> dict[str, Any]:
    try:
        return public_conversation(store, store.update_title(conversation_id, request.title))
    except Exception as exc:
        raise http_error_from_store(exc) from exc


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    store: ConversationStore = Depends(get_conversation_store),
) -> Response:
    try:
        store.delete(conversation_id)
    except Exception as exc:
        raise http_error_from_store(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/conversations/{conversation_id}/pin")
async def pin_conversation(conversation_id: str, request: ConversationPinRequest,
                           store: ConversationStore = Depends(get_conversation_store)) -> dict[str, Any]:
    try:
        return public_conversation(store, store.update_pinned(conversation_id, request.pinned))
    except Exception as exc:
        raise http_error_from_store(exc) from exc


@router.get("/agent/roles")
async def list_conversation_roles():
    from aika.agents.roles import ROLES
    return {"roles": ROLES}


def start_conversation_task(conversation_id, request, store, engine):
    from aika.conversation_tasks import runtime, RecoveryServiceError
    from aika.research_runtime import SourceUnavailable, SourceDeleted
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if request.reasoning_effort and request.reasoning_effort not in REASONING_EFFORTS:
        raise HTTPException(status_code=400, detail="Invalid reasoning effort")
    thinking = default_thinking_enabled() if request.thinking_enabled is None else request.thinking_enabled
    payload = request.model_dump()
    payload.update(thinking_enabled=thinking, reasoning_effort=request.reasoning_effort or (default_reasoning_effort() if thinking else ""))
    try:
        return runtime.submit(store, conversation_id, payload, engine, knowledge_chat_result, redact_deleted_sources)
    except RecoveryServiceError as exc:
        raise HTTPException(status_code=503, detail=exc.payload) from None
    except SourceDeleted:
        raise HTTPException(status_code=404, detail="所选成果来源已删除，未创建后续研究任务") from None
    except SourceUnavailable as exc:
        raise HTTPException(status_code=503, detail="来源无法核验，未创建后续研究任务") from exc
    except (ConversationNotFoundError, InvalidConversationError, ConversationConflictError) as exc:
        raise http_error_from_store(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def conversation_task_events(store, conversation_id, task_id, after_seq=0):
    cursor = after_seq
    heartbeat = 0
    while True:
        captured = store.capture(conversation_id)
        turn = next(t for t in captured["turns"] if t.get("task_id") == task_id)
        events = turn.get("events", [])
        events = events if isinstance(events, list) else []
        if last_seq(turn) > cursor or turn["status"] not in {"pending", "running"}:
            conversation = public_conversation(store, captured)
            turn = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
            if turn.get("source_redacted"):
                yield sse_event("research_snapshot", {"snapshot": turn["research_snapshot"]})
                cursor = max(cursor, turn["research_snapshot"]["last_seq"])
            events = turn.get("events", [])
            for event in events if isinstance(events, list) else []:
                if isinstance(event, dict) and type(event.get("seq")) is int and event["seq"] > cursor:
                    cursor = event["seq"]
                    yield f"id: {cursor}\n" + sse_event(event["type"], public_stream_payload(event))
            if turn["status"] not in {"pending", "running"}:
                yield sse_event("research_snapshot", {"snapshot": turn["research_snapshot"]})
                yield sse_event("final", {"conversation": conversation, "turn": turn, "snapshot": turn["research_snapshot"]})
                return
        heartbeat += 1
        if heartbeat % 100 == 0:
            yield ": keep-alive\n\n"
        await asyncio.sleep(0.1)


@router.post("/conversations/{conversation_id}/messages")
async def append_message(conversation_id: str, request: MessageCreateRequest,
                         store: ConversationStore = Depends(get_conversation_store),
                         engine: QAEngine = Depends(get_qa_engine)) -> dict[str, Any]:
    turn = start_conversation_task(conversation_id, request, store, engine)
    while store.task_status(conversation_id, store.task(conversation_id, turn["task_id"])) in {"pending", "running"}:
        await asyncio.sleep(0.05)
    conversation = public_conversation(store, store.capture(conversation_id))
    turn = next(t for t in conversation["turns"] if t.get("task_id") == turn["task_id"])
    return {"conversation": conversation, "turn": turn}


@router.post("/conversations/{conversation_id}/messages/stream")
async def append_message_stream(conversation_id: str, request: MessageCreateRequest,
                                store: ConversationStore = Depends(get_conversation_store),
                                engine: QAEngine = Depends(get_qa_engine)) -> StreamingResponse:
    turn = start_conversation_task(conversation_id, request, store, engine)
    return StreamingResponse(conversation_task_events(store, conversation_id, turn["task_id"]),
                             media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/conversations/{conversation_id}/tasks/{task_id}/events")
async def subscribe_conversation_task_events(conversation_id: Identifier, task_id: Identifier, after_seq: int = Query(0, ge=0),
                                   store: ConversationStore = Depends(get_conversation_store)):
    try:
        if store.get(conversation_id).get("deletion"):
            raise ConversationNotFoundError(task_id)
        turn = store.task(conversation_id, task_id)
    except Exception as exc:
        raise http_error_from_store(exc) from exc
    if after_seq > last_seq(turn):
        raise HTTPException(status_code=422, detail="事件游标超出范围")
    return StreamingResponse(conversation_task_events(store, conversation_id, task_id, after_seq),
                             media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def task_snapshot(store, conversation_id, task_id):
    conversation = public_conversation(store, store.capture(conversation_id))
    turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
    if turn is None:
        raise ConversationNotFoundError(task_id)
    return turn["research_snapshot"]


@router.get("/conversations/{conversation_id}/tasks/{task_id}/research")
def get_task_research(conversation_id: Identifier, task_id: Identifier,
                      store: ConversationStore = Depends(get_conversation_store)):
    try:
        return task_snapshot(store, conversation_id, task_id)
    except Exception as exc:
        raise http_error_from_store(exc) from None


@router.get("/conversations/{conversation_id}/tasks/{task_id}/artifacts/{artifact_id}")
def get_task_artifact(conversation_id: Identifier, task_id: Identifier, artifact_id: str,
                      store: ConversationStore = Depends(get_conversation_store)):
    from aika.research_runtime import live_source_status
    from aika.research_workspace import WorkspaceError
    source_results = []
    try:
        if store.get(conversation_id).get("deletion"):
            raise ConversationNotFoundError(artifact_id)
        turn = store.task(conversation_id, task_id)
        raw = turn.get("research") if isinstance(turn.get("research"), dict) else {}
        entry = raw.get("manifest", {}).get(artifact_id)
        if not isinstance(entry, dict) or entry.get("type") not in PUBLIC_ARTIFACT_TYPES:
            raise ConversationNotFoundError(artifact_id)
        def checker(source):
            result = live_source_status(source, retrieval_store=source_reader().store)
            source_results.append(result)
            return result
        content = store.read_research_artifact(conversation_id, task_id, artifact_id, source_status=checker)
        return {"task_id": task_id, "artifact_id": artifact_id, "content_hash": entry["content_hash"],
                "type": entry["type"], "content": safe_json(content)}
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail={"reason_code": "artifact_not_found", "public_message": "成果不存在或不可访问"}) from None
    except ConversationConflictError as exc:
        reason = next((code for code in ("source_deleted", "source_stale", "source_unavailable") if code in str(exc)), "checkpoint_invalid")
        if reason == "source_unavailable" and "stale" in source_results:
            reason = "source_stale"
        raise HTTPException(status_code=404 if reason == "source_deleted" else 503 if reason == "source_unavailable" else 409,
            detail={"reason_code": reason, "public_message": "成果来源已失效或暂时无法核验，请刷新研究状态"}) from None
    except WorkspaceError:
        raise HTTPException(status_code=409, detail={"reason_code": "checkpoint_invalid", "public_message": "成果文件损坏或不可读取，原文件已保留"}) from None


@router.post("/conversations/{conversation_id}/tasks/{task_id}/resume")
def continue_research_task(conversation_id: Identifier, task_id: Identifier, request: ResearchResumeRequest,
                           response: Response, store: ConversationStore = Depends(get_conversation_store),
                           engine_factory=Depends(get_qa_engine_factory)):
    from aika.conversation_tasks import runtime, RecoveryServiceError
    from aika.conversation_store import RecoveryConflict
    try:
        payload, response.status_code = runtime.resume(store, conversation_id, task_id,
            engine_factory=engine_factory, **request.model_dump())
        return {**payload, "snapshot": task_snapshot(store, conversation_id, task_id)}
    except RecoveryConflict as exc:
        raise HTTPException(status_code=409, detail={"public_message": str(exc), "current": exc.current,
            "snapshot": task_snapshot(store, conversation_id, task_id)}) from None
    except RecoveryServiceError as exc:
        if exc.payload.get("failure", {}).get("reason_code") == "resume_disabled":
            # No source_reader/client construction on a closed admission path.
            # A normal GET can later obtain a source-checked snapshot; never
            # return unchecked dynamic evidence in this error response.
            raise HTTPException(status_code=503, detail=exc.payload) from None
        raise HTTPException(status_code=503, detail={**exc.payload, "snapshot": task_snapshot(store, conversation_id, task_id)}) from None
    except (ConversationNotFoundError, ConversationConflictError, InvalidConversationError) as exc:
        raise http_error_from_store(exc) from None


@router.get("/conversations/{conversation_id}/export")
async def export_conversation(
    conversation_id: str,
    format: str = Query("md", pattern="^(md|json)$"),
    store: ConversationStore = Depends(get_conversation_store),
) -> Response:
    try:
        conversation = public_conversation(store, store.capture(conversation_id))
        filename = f"conversation.{format}"
        content = (conversation_markdown(conversation, research_config_fingerprint=store.research_config_fingerprint)
                   if format == "md" else conversation_json(conversation))
        media_type = "text/markdown; charset=utf-8" if format == "md" else "application/json; charset=utf-8"
    except Exception as exc:
        raise http_error_from_store(exc) from exc
    ascii_fallback = "conversation.md" if format == "md" else "conversation.json"
    headers = {
        "Content-Disposition": f"attachment; filename={ascii_fallback}; filename*=UTF-8''{quote(filename)}"
    }
    return Response(content=content, media_type=media_type, headers=headers)


@router.post("/research/claims/{claim_id}/review")
async def review_claim(
    claim_id: str,
    request: ClaimReviewRequest,
    engine: QAEngine = Depends(get_qa_engine),
) -> dict[str, Any]:
    updates = request.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No claim updates provided")
    research_memory = getattr(engine, "research_memory", None)
    if research_memory is None or not hasattr(research_memory, "get_claim"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Research memory is not available")
    try:
        research_memory.get_claim(claim_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found") from exc

    review = normalize_claim_review(claim_id, updates, reviewer="frontend")
    try:
        claim = research_memory.review_claim(claim_id, review)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found") from exc
    return {"claim": claim, "review": review}


@router.get("/graph/summary")
async def graph_summary(graph: LocalKnowledgeGraph = Depends(get_knowledge_graph)) -> dict[str, Any]:
    entity_counts = graph.entity_counts()
    relation_counts = graph.relation_counts()
    return {
        "companies": entity_counts.get("Company", 0),
        "reports": graph.reports_count(),
        "entities": len(graph.entities),
        "relations": len(graph.relations),
        "entity_counts": dict(entity_counts),
        "relation_counts": {RELATION_LABELS.get(key, key): value for key, value in relation_counts.items()},
        "companies_options": graph.names_by_type("Company"),
        "technologies_options": graph.names_by_type("Technology"),
        "relation_options": relation_label_options(),
    }


@router.get("/graph/subgraph")
async def graph_subgraph(
    company: str = "",
    technology: str = "",
    relation_type: str = "",
    limit: int = Query(80, ge=1, le=200),
    graph: LocalKnowledgeGraph = Depends(get_knowledge_graph),
) -> dict[str, Any]:
    rows = graph.subgraph_relations(
        company=company,
        technology=technology,
        relation_type=relation_type,
        limit=limit,
    )
    edges = subgraph_edges(rows)
    return {
        "rows": rows,
        "edges": edges,
        "svg": render_svg_graph(edges),
    }


def _graph_node_id(kind: str, name: str) -> str:
    return base64.urlsafe_b64encode(json.dumps([kind, name], ensure_ascii=False).encode()).decode().rstrip("=")


@router.get("/graph/entities")
async def graph_entities(q: str = "", limit: int = Query(30, ge=1, le=100), graph: LocalKnowledgeGraph = Depends(get_knowledge_graph)) -> dict[str, Any]:
    query = q.strip().casefold()
    if not query:
        return {"items": []}
    items = sorted((row for row in graph.entities if query in row.get("name", "").casefold()), key=lambda row: (not row.get("name", "").casefold().startswith(query), row.get("name", "")))
    return {"items": [{"id": _graph_node_id(row.get("type", ""), row.get("name", "")), "type": row.get("type", ""), "name": row.get("name", "")} for row in items[:limit]]}


@router.get("/graph/entities/{node_id}/neighbors")
async def graph_neighbors(node_id: str, relation_type: str = "", offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), graph: LocalKnowledgeGraph = Depends(get_knowledge_graph)) -> dict[str, Any]:
    try:
        kind, name = json.loads(base64.urlsafe_b64decode(node_id + "=" * (-len(node_id) % 4)))
        if not isinstance(kind, str) or not isinstance(name, str):
            raise ValueError()
    except (ValueError, TypeError, UnicodeDecodeError, binascii.Error):
        raise HTTPException(status_code=400, detail="无效的节点标识")
    if not any(row.get("type") == kind and row.get("name") == name for row in graph.entities) and not any((row.get("head_type"), row.get("head_name")) == (kind, name) or (row.get("tail_type"), row.get("tail_name")) == (kind, name) for row in graph.relations):
        raise HTTPException(status_code=404, detail="节点不存在")
    rows = [row for row in graph.relations if ((row.get("head_type"), row.get("head_name")) == (kind, name) or (row.get("tail_type"), row.get("tail_name")) == (kind, name)) and (not relation_type or row.get("relation") == relation_type)]
    items = []
    for row in rows[offset:offset + limit]:
        items.append({**row, "source_id": _graph_node_id(row.get("head_type", ""), row.get("head_name", "")), "target_id": _graph_node_id(row.get("tail_type", ""), row.get("tail_name", "")), "label": RELATION_LABELS.get(row.get("relation", ""), row.get("relation", ""))})
    return {"node": {"id": node_id, "type": kind, "name": name}, "items": items, "total": len(rows), "offset": offset}


@asynccontextmanager
async def app_lifespan(_: FastAPI):
    from aika.conversation_tasks import runtime
    await asyncio.to_thread(runtime.shutdown)
    _cached_conversation_store().recover_tasks()
    runtime.reopen()
    try:
        yield
    finally:
        await asyncio.to_thread(runtime.shutdown)
        for service in _initialized_knowledge_bases:
            await asyncio.to_thread(service.shutdown)
        _initialized_knowledge_bases.clear()
        _cached_knowledge_base.cache_clear()
        for engine in _initialized_engines:
            engine.close()
        _initialized_engines.clear()
        _cached_qa_engine.cache_clear()


def create_app() -> FastAPI:
    load_dotenv()
    app = FastAPI(title="AIQASYS API", version="0.1.0", lifespan=app_lifespan)
    app.include_router(router)
    return app


app = create_app()
