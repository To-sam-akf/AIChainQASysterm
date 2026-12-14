"""Local QA configuration validation. This module never constructs clients."""
from __future__ import annotations

from typing import Any


class QAConfigurationError(ValueError):
    """A configuration requires an explicit correction by the operator."""


def normalize_agent_runner(value: Any) -> str:
    runner = str(value).strip().casefold()
    if runner != "langgraph":
        raise QAConfigurationError(
            f"QA_AGENT_RUNNER={value!r} is retired or unsupported; use langgraph. "
            "Historical legacy runs require a frozen version in an isolated directory."
        )
    return "langgraph"


def validate_agent_config(enabled: Any = True, runner: Any = "langgraph") -> None:
    if enabled is not True:
        raise QAConfigurationError(
            "QA_ENABLE_AGENT=false / enable_agent=false is retired; ordinary research "
            "requires LangGraph. Use a frozen version to reproduce the fixed workflow."
        )
    normalize_agent_runner(runner)

from dataclasses import dataclass, field
from pathlib import Path
from collections.abc import Mapping
import os
import math


TRUE = {"1", "true", "yes", "on", "enabled"}
FALSE = {"0", "false", "no", "off", "disabled"}


def parse_bool(value: Any, name: str) -> bool:
    if type(value) is bool:
        return value
    normalized = str(value).strip().casefold()
    if normalized not in TRUE | FALSE:
        raise QAConfigurationError(f"{name} must be true or false")
    return normalized in TRUE


def graph_backend(value: Any) -> str:
    value = str(value).strip().casefold()
    if value not in {"csv", "neo4j"}:
        raise QAConfigurationError("QA_GRAPH_BACKEND must be csv or neo4j; auto is retired. Select the original data source explicitly.")
    return value


def csv_data_dir(value: str | Path | None = None) -> Path:
    from aika.aika_core.data_paths import DEFAULT_CURATED_DIR
    return Path(value).expanduser().resolve() if value else DEFAULT_CURATED_DIR


def normalize_mode(value: Any) -> str:
    mode = str(value).strip().casefold()
    if mode not in {"research", "demo"}:
        raise QAConfigurationError("QA_MODE must be research or demo")
    return mode


def normalize_agent_max_steps(value: Any) -> int:
    try:
        return max(1, min(int(value), 4))
    except (TypeError, ValueError):
        return 4


def normalize_contextualizer_mode(value: str) -> str:
    mode = str(value or "auto").strip().casefold()
    return mode if mode in {"auto", "llm", "heuristic"} else "auto"


def normalize_hyde_query_mode(value: str) -> str:
    mode = str(value or "hybrid").strip().casefold()
    return mode if mode in {"hybrid", "answer_only"} else "hybrid"


# env name, engine argument, default. Normalization also applies to local recovery views.
INTEGERS = (
    ("RAG_TOP_K", "rag_top_k", 6), ("SEMANTIC_TOP_K", "semantic_top_k", 8),
    ("QA_GRAPH_LIMIT", "graph_limit", 50), ("QA_RERANK_TOP_N", "rerank_top_n", 12),
    ("QA_EVIDENCE_TOP_N", "evidence_top_n", 6), ("QA_HISTORY_MAX_TURNS", "history_max_turns", 3),
    ("QA_HISTORY_MAX_CHARS", "history_max_chars", 4000),
    ("QA_HISTORY_SUMMARY_MAX_CHARS", "history_summary_max_chars", 1600),
    ("QA_HISTORY_COMPRESSION_CHUNK_CHARS", "history_compression_chunk_chars", 12000),
    ("QA_HYDE_MAX_CHARS", "hyde_max_chars", 700),
    ("QA_DRIFT_MAX_SUBQUESTIONS", "drift_max_subquestions", 6),
    ("QA_GLOBAL_DOSSIER_TOP_K", "global_dossier_top_k", 3),
    ("QA_LOCAL_CLAIM_TOP_K", "local_claim_top_k", 12), ("QA_GRAPH_PATH_TOP_K", "graph_path_top_k", 6),
    ("QA_MULTI_AGENT_MAX_WORKERS", "multi_agent_max_workers", 5),
    ("QA_MULTI_AGENT_MAX_LLM_CALLS", "multi_agent_max_llm_calls", 12),
)
BOOLEANS = (
    ("QA_CORE_COMPANIES_ONLY", "core_companies_only", True),
    ("QA_ENABLE_LLM_CYPHER", "enable_llm_cypher", False),
    ("QA_ENABLE_LLM_PLANNER", "enable_llm_planner", False),
    ("QA_HISTORY_COMPRESSION_ENABLED", "history_compression_enabled", True),
    ("QA_ENABLE_HYDE", "enable_hyde", True),
    ("QA_RESEARCH_WORKSPACE_ENABLED", "research_workspace_enabled", True),
)


@dataclass(frozen=True)
class QAConfig:
    mode: str
    graph_backend: str
    graph_data_dir: Path
    postgres_enabled: bool
    embedding_enabled: bool
    settings: dict[str, Any]
    model_id: str
    # Credentials are never included in repr, status or persisted task config.
    services: dict[str, Any] = field(default_factory=dict, repr=False)
    output_reserve: int = 4096
    data_version: str = ""

    @classmethod
    def from_env(cls, *, mode: str | None = None, use_embedding: bool | None = None,
                 environment: Mapping[str, str] | None = None) -> "QAConfig":
        if environment is None:
            if str(mode or os.environ.get('QA_MODE', 'research')).strip().casefold() != 'demo':
                from aika.llm_client import load_dotenv
                load_dotenv()
            environment = os.environ
        env = environment
        selected_mode = normalize_mode(mode if mode is not None else env.get("QA_MODE", "research"))
        validate_agent_config(parse_bool(env.get("QA_ENABLE_AGENT", "true"), "QA_ENABLE_AGENT"),
                              env.get("QA_AGENT_RUNNER", "langgraph"))
        backend = graph_backend(env.get("QA_GRAPH_BACKEND", "csv"))
        settings = {"enable_agent": True, "agent_runner": "langgraph",
                    "agent_max_steps": normalize_agent_max_steps(env.get("QA_AGENT_MAX_STEPS", "4"))}
        try:
            for name, key, default in INTEGERS:
                settings[key] = int(env.get(name, str(default)))
            for name, key, default in BOOLEANS:
                settings[key] = parse_bool(env.get(name, str(default)), name)
            settings["multi_agent_task_timeout_seconds"] = max(1.0, float(env.get("QA_MULTI_AGENT_TASK_TIMEOUT_SECONDS", "90")))
            from aika.reranker import normalize_rerank_mode
            settings.update(contextualizer_mode=normalize_contextualizer_mode(env.get("QA_CONTEXTUALIZER_MODE", "auto")),
                            hyde_query_mode=normalize_hyde_query_mode(env.get("QA_HYDE_QUERY_MODE", "hybrid")),
                            rerank_mode=normalize_rerank_mode(env.get("QA_RERANK_MODE", "auto")))
            from aika.research_context import ContextBudget
            budget = None
            if env.get("QA_RESEARCH_CONTEXT_WINDOW"):
                budget = ContextBudget(int(env["QA_RESEARCH_CONTEXT_WINDOW"]),
                    int(env.get("QA_RESEARCH_OUTPUT_RESERVE", env.get("LLM_MAX_TOKENS", "4096"))),
                    int(env.get("QA_RESEARCH_CONTEXT_OVERHEAD", "1024")), int(env.get("QA_RESEARCH_CONTEXT_MARGIN", "4096")))
                budget.available
            settings["research_context_budget"] = budget
            output_reserve = max(4096, int(env.get("LLM_MAX_TOKENS", "4096")))
            for key, fallback, minimum in (
                ("history_max_turns", 0, 0), ("history_max_chars", 0, 0),
                ("history_summary_max_chars", 1600, 200),
                ("history_compression_chunk_chars", 12000, 1000), ("hyde_max_chars", 700, 80),
                ("drift_max_subquestions", 6, 1), ("global_dossier_top_k", 3, 0),
                ("local_claim_top_k", 12, 0), ("graph_path_top_k", 6, 0),
                ("multi_agent_max_workers", 5, 1), ("multi_agent_max_llm_calls", 12, 0),
            ):
                settings[key] = max(minimum, settings[key] or fallback)
            timeout = float(env.get("QA_MULTI_AGENT_TASK_TIMEOUT_SECONDS", "90"))
            if not math.isfinite(timeout):
                raise ValueError("non-finite timeout")
            settings["multi_agent_task_timeout_seconds"] = max(1.0, timeout or 90.0)
        except (ValueError, TypeError) as exc:
            raise QAConfigurationError("Invalid QA numeric, boolean or context-budget setting") from exc
        if selected_mode == "demo":
            # Deliberately do not read provider/database credentials in this branch.
            return cls("demo", "csv", csv_data_dir(env.get("KG_DATA_DIR")), False, False, settings, "offline", output_reserve=output_reserve)
        postgres = not parse_bool(env.get("QA_DISABLE_POSTGRES", "false"), "QA_DISABLE_POSTGRES")
        embedding = bool(env.get("EMBEDDING_MODEL", "").strip()) if use_embedding is None else use_embedding
        services = {name: env.get(name, "") for name in (
            "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "DATABASE_URL", "EMBEDDING_MODEL",
            "EMBEDDING_API_KEY", "EMBEDDING_BASE_URL", "NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD", "NEO4J_DATABASE",
            "QA_DYNAMIC_GRAPH_ENABLED", "QA_DYNAMIC_GRAPH_URI", "QA_DYNAMIC_GRAPH_USER", "QA_DYNAMIC_GRAPH_PASSWORD",
            "QA_DYNAMIC_GRAPH_DATABASE", "QA_DYNAMIC_GRAPH_NAMESPACE", "QA_DYNAMIC_GRAPH_DATA_VERSION")}
        dynamic_enabled = parse_bool(services['QA_DYNAMIC_GRAPH_ENABLED'] or 'false', 'QA_DYNAMIC_GRAPH_ENABLED')
        if dynamic_enabled:
            required = ('QA_DYNAMIC_GRAPH_URI', 'QA_DYNAMIC_GRAPH_USER', 'QA_DYNAMIC_GRAPH_PASSWORD',
                        'QA_DYNAMIC_GRAPH_DATABASE', 'QA_DYNAMIC_GRAPH_NAMESPACE', 'QA_DYNAMIC_GRAPH_DATA_VERSION')
            if not postgres or any(not services[name].strip() for name in required):
                raise QAConfigurationError('Dynamic graph queries require PostgreSQL, explicit read credentials, namespace and data version')
        key = services["LLM_API_KEY"].strip()
        model = services["LLM_MODEL"] if key and key.casefold() not in {"replace-me", "changeme", "your-api-key"} and services["LLM_BASE_URL"] else "offline"
        return cls("research", backend, csv_data_dir(env.get("KG_DATA_DIR")), postgres, embedding, settings, model, services, output_reserve,
                   str(env.get("QA_GRAPH_DATA_VERSION", "")).strip())

    def public_values(self) -> dict[str, Any]:
        from aika.research_state import SAFE_CONFIG_KEYS
        from aika.research_context import ContextBudget
        values = {key: value for key, value in self.settings.items() if key in SAFE_CONFIG_KEYS}
        budget = self.settings["research_context_budget"] or ContextBudget(65536, self.output_reserve, 1024, 4096)
        values.update(mode=self.mode, graph_backend=self.graph_backend, model_id=self.model_id,
            context_window=budget.window, context_output_reserve=budget.output_reserve,
            context_overhead=budget.overhead, context_margin=budget.safety_margin)
        identity = self.data_version
        if self.graph_backend == "csv":
            from aika.qa_services import csv_identity
            try:
                identity = csv_identity(self.graph_data_dir)
            except (OSError, ValueError):
                identity = ""
        if self.services.get('QA_DYNAMIC_GRAPH_ENABLED', '').strip().lower() in TRUE:
            import hashlib
            import json
            descriptor = {name:self.services[name] for name in (
                'QA_DYNAMIC_GRAPH_URI','QA_DYNAMIC_GRAPH_DATABASE','QA_DYNAMIC_GRAPH_NAMESPACE','QA_DYNAMIC_GRAPH_DATA_VERSION')}
            descriptor['policy'] = 'dynamic-query-v3'
            values['dynamic_graph_enabled'] = True
            values['dynamic_graph_identity'] = hashlib.sha256(json.dumps(descriptor,sort_keys=True).encode()).hexdigest()
        values["data_version"] = identity
        return values
