"""FastAPI backend for the React AIQASYS frontend.

Application assembly only: the shared dependencies live in ``api_deps``,
public projections in ``api_projection``, the durable event stream in
``api_streaming``, chat knowledge commands in ``api_knowledge`` and the
domain routers in ``api_routes``.  The names re-exported below keep
``aika.api`` working as the stable import surface for callers and tests.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI

from aika import api_deps
from aika.agents.research_agent import ResearchAgent
from aika.agents.store import AgentTaskNotFoundError, AgentTaskStore, InvalidAgentTaskError
from aika.api_deps import (
    REASONING_EFFORTS,
    _cached_agent_task_store,
    _cached_conversation_store,
    _cached_eval_run_store,
    _cached_feedback_store,
    _cached_knowledge_base,
    _cached_knowledge_graph,
    _cached_qa_engine,
    _cached_source_store,
    _initialized_engines,
    _initialized_knowledge_bases,
    _initialized_source_stores,
    default_agent_enabled,
    default_agent_max_steps,
    default_agent_runner,
    default_reasoning_effort,
    default_thinking_enabled,
    env_bool,
    get_agent_task_store,
    get_conversation_store,
    get_eval_run_store,
    get_feedback_store,
    get_knowledge_graph,
    get_qa_engine,
    get_qa_engine_factory,
    http_error_from_agent_store,
    http_error_from_eval_store,
    http_error_from_feedback_store,
    http_error_from_store,
    knowledge_base,
    knowledge_error,
    source_reader,
)
from aika.api_knowledge import is_knowledge_command, knowledge_chat_result
from aika.api_projection import (
    agent_task_markdown,
    agent_task_outputs_markdown,
    markdown_value_preview,
    redact_deleted_sources,
)
from aika.api_routes import router
from aika.api_routes.agent_tasks import (
    AgentTaskCreateRequest,
    create_agent_task,
    export_agent_task,
    get_agent_task,
    list_agent_tasks,
)
from aika.api_routes.conversations import (
    ConversationCreateRequest,
    ConversationPinRequest,
    ConversationTitleRequest,
    MessageCreateRequest,
    ResearchResumeRequest,
    append_message,
    append_message_stream,
    continue_research_task,
    create_conversation,
    delete_conversation,
    export_conversation,
    get_conversation,
    get_task_artifact,
    get_task_research,
    list_conversation_roles,
    list_conversations,
    pin_conversation,
    start_conversation_task,
    subscribe_conversation_task_events,
    task_snapshot,
    update_conversation,
)
from aika.api_routes.evaluation import (
    FeedbackCreateRequest,
    create_feedback,
    get_eval_run,
    list_eval_runs,
    list_feedback,
)
from aika.api_routes.graph import (
    _graph_node_id,
    graph_entities,
    graph_neighbors,
    graph_subgraph,
    graph_summary,
    relation_label_options,
)
from aika.api_routes.knowledge import (
    KnowledgeCreateRequest,
    KnowledgeUpdateRequest,
    create_knowledge_document,
    delete_knowledge_document,
    get_knowledge_document,
    list_knowledge_documents,
    retry_knowledge_document,
    update_knowledge_document,
)
from aika.api_routes.research import ClaimReviewRequest, review_claim
from aika.api_routes.system import EXAMPLE_QUESTIONS, api_examples, api_status
from aika.api_streaming import conversation_task_events, public_stream_payload, sse_event
from aika.conversation_store import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationStore,
    InvalidConversationError,
    conversation_json,
    conversation_markdown,
    conversation_messages_from_turns,
    now_iso,
)
from aika.eval.feedback import FeedbackStore, InvalidFeedbackError
from aika.eval.store import EvalRunNotFoundError, EvalRunStore, InvalidEvalRunError
from aika.frontend_data import RELATION_LABELS, LocalKnowledgeGraph, render_svg_graph, subgraph_edges
from aika.llm_client import load_dotenv
from aika.qa_config import QAConfigurationError
from aika.qa_services import QAReadinessError
from aika.research_claims import normalize_claim_review
from aika.research_protocol import (
    PUBLIC_ARTIFACT_TYPES,
    last_seq,
    public_conversation,
    public_event,
    safe_json,
)
from aika.research_state import Count, Identifier
from aika.qa_engine import QAEngine, normalize_agent_max_steps, normalize_agent_runner


@asynccontextmanager
async def app_lifespan(_: FastAPI):
    from aika.conversation_tasks import runtime
    from aika.sse_workers import SSEConfig, shutdown_sse_pool
    SSEConfig.from_env()
    from aika.task_lifecycle import shutdown_flush_seconds
    shutdown_flush_seconds()
    from aika.stream_coalescer import coalescing_enabled
    coalescing_enabled()
    await asyncio.to_thread(runtime.shutdown)
    api_deps._cached_conversation_store().recover_tasks()
    runtime.reopen()
    try:
        yield
    finally:
        await asyncio.to_thread(runtime.shutdown)
        await asyncio.to_thread(shutdown_sse_pool)
        for service in api_deps._initialized_knowledge_bases:
            await asyncio.to_thread(service.shutdown)
        api_deps._initialized_knowledge_bases.clear()
        api_deps._cached_knowledge_base.cache_clear()
        for engine in api_deps._initialized_engines:
            engine.close()
        api_deps._initialized_engines.clear()
        api_deps._cached_qa_engine.cache_clear()
        for store in api_deps._initialized_source_stores:
            store.close()
        api_deps._initialized_source_stores.clear()
        api_deps._cached_source_store.cache_clear()


def create_app() -> FastAPI:
    load_dotenv()
    app = FastAPI(title="AIQASYS API", version="0.1.0", lifespan=app_lifespan)
    from fastapi.responses import JSONResponse
    from aika.qa_config import QAConfigurationError
    from aika.qa_services import QAReadinessError

    @app.exception_handler(QAConfigurationError)
    async def configuration_error(_, exc):
        return JSONResponse(status_code=400, content={"detail": {
            "reason_code": "config_incompatible", "public_message": str(exc)}})

    @app.exception_handler(QAReadinessError)
    async def readiness_error(_, exc):
        return JSONResponse(status_code=503, content={"detail": exc.payload()})
    app.include_router(router)
    return app


app = create_app()
