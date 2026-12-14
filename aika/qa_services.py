"""QA client assembly and readiness, separated from local startup/reading."""
from __future__ import annotations

import hashlib
from threading import RLock
from typing import Any

from aika.qa_config import QAConfig


class QAReadinessError(RuntimeError):
    def __init__(self, missing: dict[str, str]):
        self.missing = missing
        super().__init__("研究服务尚未就绪：" + "; ".join(f"{key}: {value}" for key, value in missing.items()))

    def payload(self):
        return {"reason_code": "service_unavailable", "public_message": str(self),
                "capabilities": self.missing, "safe_next_action": "检查所选服务配置后重试；已有成果仍可读取和导出"}


def csv_identity(directory):
    digest = hashlib.sha256()
    for name in ("entities.csv", "relations.csv"):
        path = directory / name
        if not path.is_file():
            raise ValueError(f"CSV graph requires {name} in the configured KG_DATA_DIR")
        digest.update(name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def local_engine(engine_class, config: QAConfig):
    from aika.frontend_data import LocalKnowledgeGraph
    from aika.qa_engine import QAEngineStatus
    graph = None
    graph_error = ""
    identity = config.data_version
    if config.graph_backend == "csv":
        try:
            identity = csv_identity(config.graph_data_dir)
            graph = LocalKnowledgeGraph.from_dir(config.graph_data_dir)
            if csv_identity(config.graph_data_dir) != identity:
                raise ValueError("CSV graph changed while reading; retry with a stable data directory")
        except (OSError, ValueError) as exc:
            graph_error = f"CSV graph unavailable: {exc}"
    status = QAEngineStatus(neo4j_enabled=False, rag_enabled=False, llm_enabled=False,
        csv_graph_enabled=graph is not None, graph_backend=config.graph_backend,
        graph_data_dir=str(config.graph_data_dir), graph_error=graph_error)
    engine = engine_class(csv_graph=graph, status=status, mode=config.mode, **config.settings)
    engine.config = config
    engine.graph_backend = config.graph_backend
    engine.data_version = identity
    engine._services_ready = False
    engine._service_lock = RLock()
    return engine


def capability_status(engine) -> dict[str, Any]:
    config = getattr(engine, "config", None)
    if config is None:
        return {"mode": getattr(engine, "mode", "injected"),
                "ready": getattr(engine, "llm_client", None) is not None or getattr(engine, "mode", "") == "demo"}
    requested = {"graph": True, "llm": config.mode == "research", "postgres": config.postgres_enabled,
                 "embedding": config.embedding_enabled}
    requested['dynamic_graph']=config.services.get('QA_DYNAMIC_GRAPH_ENABLED','').strip().lower() in ('1','true','yes','on','enabled')
    errors = dict(getattr(engine, "_readiness_errors", {}))
    return {"mode": config.mode, "ready": engine._services_ready and not errors,
        "errors": errors,
        "capabilities": {name: {"enabled": enabled, "state": "disabled" if not enabled else
                               "unavailable" if name in errors or "services" in errors or (name=='dynamic_graph' and getattr(engine,'_dynamic_graph_available',None) is False) else
                               "not_checked" if name=='dynamic_graph' and getattr(engine,'_dynamic_graph_available',None) is None else
                               "ready" if engine._services_ready else "not_checked"}
                         for name, enabled in requested.items()}}


def prepare_services(engine):
    config = engine.config
    with engine._service_lock:
        missing = {}
        if config.graph_backend == "csv" and engine.csv_graph is None:
            missing["graph"] = engine.status.graph_error
        elif config.graph_backend == "csv":
            try:
                if csv_identity(config.graph_data_dir) != engine.data_version:
                    missing["graph"] = "CSV 数据版本已变化，请重启以装载所选数据"
            except (OSError, ValueError):
                missing["graph"] = "配置的 CSV 数据目录已不可用"
        if engine._services_ready:
            # Recheck required read services on every admission without making
            # model/embedding requests or reconstructing their clients.
            if config.graph_backend == "neo4j":
                try:
                    ok, _ = engine.graph_client.check_connection()
                except Exception:
                    ok = False
                if not ok:
                    missing["graph"] = "Neo4j 连接不可用"
            if config.postgres_enabled:
                try:
                    engine.retrieval_store.ensure_ready(require_semantic=config.embedding_enabled)
                except Exception:
                    missing["postgres"] = "PostgreSQL 检索连接或所选索引不可用"
            if engine.dynamic_graph_query is not None:
                try:
                    engine.dynamic_graph_query.check_connection()
                    engine._dynamic_graph_available=True
                except Exception:
                    engine._dynamic_graph_available=False
            if missing:
                raise QAReadinessError(missing)
            return
        if config.mode == "demo":
            if missing:
                raise QAReadinessError(missing)
            engine._services_ready = True
            return
        from aika.llm_client import OpenAICompatibleClient
        from aika.neo4j_client import Neo4jReadClient
        from aika.postgres_retrieval import (PostgresRetrievalStore, PostgresRagIndex,
            PostgresResearchMemory, PostgresSemanticIndex, EMBEDDING_DIMENSIONS)
        secrets = config.services
        if config.model_id == "offline":
            missing["llm"] = "需要有效的 LLM_API_KEY、LLM_BASE_URL、LLM_MODEL"
        if config.postgres_enabled and not secrets["DATABASE_URL"]:
            missing["postgres"] = "需要 DATABASE_URL，或显式设置 QA_DISABLE_POSTGRES=true"
        if config.embedding_enabled and (not config.postgres_enabled or not secrets["EMBEDDING_MODEL"]):
            missing["embedding"] = "语义检索需要 PostgreSQL 和 EMBEDDING_MODEL"
        if missing:
            raise QAReadinessError(missing)
        # Build only selected clients; no model/embedding probe requests are sent.
        created = []
        try:
            model = OpenAICompatibleClient(api_key=secrets["LLM_API_KEY"], base_url=secrets["LLM_BASE_URL"], model=secrets["LLM_MODEL"])
            graph = None
            if config.graph_backend == "neo4j":
                graph = Neo4jReadClient(uri=secrets["NEO4J_URI"] or None, user=secrets["NEO4J_USER"] or None,
                    password=secrets["NEO4J_PASSWORD"] or None, database=secrets["NEO4J_DATABASE"] or None)
                created.append(graph)
                ok, _ = graph.check_connection()
                if not ok:
                    raise QAReadinessError({"graph": "Neo4j 连接不可用"})
            store = None
            semantic = None
            if config.postgres_enabled:
                store = PostgresRetrievalStore(database_url=secrets["DATABASE_URL"], require_semantic=config.embedding_enabled)
                created.append(store)
                store.ensure_ready(require_semantic=config.embedding_enabled)
            dynamic_query = None
            if secrets.get('QA_DYNAMIC_GRAPH_ENABLED', '').strip().lower() in ('1','true','yes','on','enabled'):
                from aika.dynamic_graph_query import LazyDynamicGraphQuery
                dynamic_query = LazyDynamicGraphQuery(store, secrets)
                created.append(dynamic_query)
            if config.embedding_enabled:
                from aika.embedding_client import OpenAICompatibleEmbeddingClient
                embedding = OpenAICompatibleEmbeddingClient(model=secrets["EMBEDDING_MODEL"],
                    api_key=secrets["EMBEDDING_API_KEY"] or secrets["LLM_API_KEY"],
                    base_url=secrets["EMBEDDING_BASE_URL"] or secrets["LLM_BASE_URL"], dimensions=EMBEDDING_DIMENSIONS)
                semantic = PostgresSemanticIndex(store, embedding_client=embedding)
        except Exception as exc:
            for client in reversed(created):
                client.close()
            if isinstance(exc, QAReadinessError):
                raise
            # Provider exception strings may contain credentials or server URLs.
            raise QAReadinessError({"services": "所选研究服务配置、连接或索引不可用"}) from None
        engine.llm_client = model
        engine.graph_client = graph
        engine.dynamic_graph_query = dynamic_query
        engine.retrieval_store = store
        engine.rag_index = PostgresRagIndex(store) if store is not None else None
        engine.research_memory = PostgresResearchMemory(store) if store is not None else None
        engine.semantic_index = semantic
        engine.status.llm_enabled = True
        engine.status.neo4j_enabled = graph is not None
        engine.status.rag_enabled = engine.status.research_enabled = store is not None
        engine.status.embedding_enabled = semantic is not None
        engine._services_ready = True
