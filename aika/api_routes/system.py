"""System status and example questions."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from aika import api_deps
from aika.frontend_data import LocalKnowledgeGraph, RELATION_LABELS
from aika.qa_engine import QAEngine


EXAMPLE_QUESTIONS = [
    "液冷产业链有哪些上市公司，各自处于什么环节？",
    "中际旭创和新易盛在光模块业务上的差异是什么？",
    "继续说它们的主要风险",
    "英维克液冷业务进展和主要风险是什么？",
    "AI算力产业链当前最大的瓶颈是什么？",
]

router = APIRouter()


@router.get("/status")
async def api_status(
    engine: QAEngine = Depends(api_deps.get_qa_engine),
) -> dict[str, Any]:
    from aika.qa_services import capability_status
    graph = getattr(engine, "csv_graph", None) or LocalKnowledgeGraph(entities=[], relations=[])
    entity_counts = graph.entity_counts()
    relation_counts = graph.relation_counts()
    research_stats: dict[str, Any] = {}
    research_memory = getattr(engine, "research_memory", None)
    if research_memory is not None and hasattr(research_memory, "claim_stats"):
        research_stats = research_memory.claim_stats()
    return {
        "runtime": capability_status(engine),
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
            "graph_source": "csv" if getattr(engine, "csv_graph", None) is not None else None,
            "companies": entity_counts.get("Company", 0),
            "reports": graph.reports_count(),
            "entities": len(graph.entities),
            "relations": len(graph.relations),
            "entity_counts": dict(entity_counts),
            "relation_counts": {RELATION_LABELS.get(key, key): value for key, value in relation_counts.items()},
            "research": research_stats,
        },
        "settings": {
            "thinking_enabled": api_deps.default_thinking_enabled(),
            "reasoning_effort": api_deps.default_reasoning_effort(),
            "reasoning_efforts": api_deps.REASONING_EFFORTS,
            "agent_enabled": getattr(engine, "enable_agent", api_deps.default_agent_enabled()),
            "agent_max_steps": getattr(engine, "agent_max_steps", api_deps.default_agent_max_steps()),
            "agent_runner": getattr(engine, "agent_runner", api_deps.default_agent_runner()),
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
