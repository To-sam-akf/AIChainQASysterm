"""Shared FastAPI dependencies, client factories and error mappings.

Single owner for the cached clients used by the ``/api`` routes. Route modules
and lazy internal consumers resolve these names through this module, so a test
or acceptance script patches exactly one canonical location while the caches
and their construction/shutdown lifecycle stay unique.
"""
from __future__ import annotations

import binascii
import os
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException, Request, status

from aika.agents.store import AgentTaskNotFoundError, AgentTaskStore, InvalidAgentTaskError
from aika.conversation_store import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationStore,
    InvalidConversationError,
)
from aika.eval.feedback import FeedbackStore, InvalidFeedbackError
from aika.eval.store import EvalRunNotFoundError, EvalRunStore, InvalidEvalRunError
from aika.frontend_data import LocalKnowledgeGraph
from aika.qa_engine import QAEngine, normalize_agent_max_steps, normalize_agent_runner


REASONING_EFFORTS = ["low", "medium", "high"]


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
    from aika.qa_config import parse_bool, validate_agent_config
    validate_agent_config(parse_bool(os.getenv("QA_ENABLE_AGENT", "true"), "QA_ENABLE_AGENT"))
    return True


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
_initialized_source_stores = []


@lru_cache(maxsize=1)
def _cached_qa_engine() -> QAEngine:
    engine = QAEngine.from_env()
    _initialized_engines.append(engine)
    return engine


def get_qa_engine_factory():
    return _cached_qa_engine


@lru_cache(maxsize=1)
def _cached_knowledge_graph() -> LocalKnowledgeGraph:
    from aika.qa_config import csv_data_dir
    from aika.qa_services import csv_identity, QAReadinessError
    if os.getenv("QA_GRAPH_BACKEND", "csv").strip().casefold() == "neo4j":
        try:
            return LocalKnowledgeGraph.from_neo4j()
        except Exception as exc:
            raise QAReadinessError({"graph": f"Neo4j 图谱不可用：{exc}"}) from None
    data_dir = csv_data_dir(os.getenv("KG_DATA_DIR"))
    try:
        csv_identity(data_dir)
    except (OSError, ValueError):
        raise QAReadinessError({"graph": "KG_DATA_DIR 缺少可读取的 entities.csv / relations.csv"}) from None
    return LocalKnowledgeGraph.from_dir(data_dir)


async def get_conversation_store() -> ConversationStore:
    return _cached_conversation_store()


async def get_agent_task_store() -> AgentTaskStore:
    return _cached_agent_task_store()


async def get_eval_run_store() -> EvalRunStore:
    return _cached_eval_run_store()


async def get_feedback_store() -> FeedbackStore:
    return _cached_feedback_store()


async def get_qa_engine(request: Request) -> QAEngine | None:
    # Message admission must precede client construction, including malformed
    # or ordinary requests. Other QA endpoints retain their existing engine.
    if request.url.path.endswith(("/messages", "/messages/stream")):
        try:
            body = await request.json()
        except ValueError:
            return None
        if not isinstance(body, dict) or body.get("research_enabled") is not True or body.get("investment_research") is not None:
            return None
    return _cached_qa_engine()


@lru_cache(maxsize=1)
def _cached_knowledge_base():
    from aika.knowledge_base import KnowledgeBase
    store = _cached_source_store()
    if store is None:
        raise HTTPException(status_code=503, detail="动态知识库需要启用 PostgreSQL 检索服务")
    from aika.qa_config import QAConfig
    config = QAConfig.from_env()
    embedding = None
    if config.embedding_enabled:
        from aika.embedding_client import OpenAICompatibleEmbeddingClient
        embedding = OpenAICompatibleEmbeddingClient()
    from aika.dynamic_graph_factory import build_graph_service
    # Configuration failures must not take down the independent text RAG service.
    try:
        graph_service = build_graph_service(store)
    except Exception:
        graph_service = None
    service = KnowledgeBase(store, embedding, graph_service=graph_service)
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
    store = _cached_source_store()
    if store is None:
        raise HTTPException(status_code=503, detail="来源服务不可用")
    return SimpleNamespace(store=store)


@lru_cache(maxsize=1)
def _cached_source_store():
    """History source validation needs only a database reader, never a model."""
    from aika.qa_config import parse_bool
    if os.getenv("QA_MODE", "research").strip().casefold() == "demo" or parse_bool(
        os.getenv("QA_DISABLE_POSTGRES", "false"), "QA_DISABLE_POSTGRES"
    ):
        return None
    from aika.postgres_retrieval import PostgresRetrievalStore
    store = PostgresRetrievalStore.from_env(require_semantic=False)
    _initialized_source_stores.append(store)
    return store


def get_knowledge_graph() -> LocalKnowledgeGraph:
    # Sync dependency: FastAPI runs it in the thread pool, so the optional
    # PostgreSQL overlay query never blocks the event loop.
    from aika.dynamic_graph_view import graph_with_dynamic_view
    try:
        store = _cached_source_store()
    except Exception:
        # A graph view must not become unavailable because optional Postgres is
        # configured but unreachable; curated CSV remains readable.
        store = None
    return graph_with_dynamic_view(_cached_knowledge_graph(), store)


def knowledge_error(exc: Exception) -> HTTPException:
    if isinstance(exc, HTTPException):
        return exc
    if isinstance(exc, KeyError):
        return HTTPException(status_code=404, detail="资料不存在")
    if isinstance(exc, (ValueError, UnicodeError, binascii.Error)):
        return HTTPException(status_code=400, detail=str(exc))
    return HTTPException(status_code=500, detail="知识库操作失败")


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
