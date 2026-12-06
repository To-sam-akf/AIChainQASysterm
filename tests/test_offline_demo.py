from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from aika import cli
from aika import qa_engine
from aika.qa_engine import QAEngine


def write_minimal_graph(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "entities.csv").write_text(
        "\n".join(
            [
                "type,name,normalized_name,is_core_company",
                "Company,浪潮信息,浪潮信息,true",
                "Product,AI服务器,ai服务器,",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (data_dir / "relations.csv").write_text(
        "\n".join(
            [
                "relation_id,head_type,head_name,relation,tail_type,tail_name,evidence,source_title,page,section,source_tier",
                "r1,Company,浪潮信息,HAS_PRODUCT,Product,AI服务器,浪潮信息布局AI服务器。,测试报告,1,主营业务,1",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def test_from_env_skips_postgres_when_disabled(monkeypatch, tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    write_minimal_graph(graph_dir)

    def fail_from_env(cls):  # noqa: ANN001
        raise AssertionError("PostgreSQL retrieval store should not be initialized")

    monkeypatch.setattr(qa_engine.PostgresRetrievalStore, "from_env", classmethod(fail_from_env))
    monkeypatch.setenv("QA_DISABLE_POSTGRES", "true")
    monkeypatch.setenv("QA_GRAPH_BACKEND", "csv")
    monkeypatch.setenv("KG_DATA_DIR", str(graph_dir))
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("EMBEDDING_MODEL", "")
    monkeypatch.setenv("LLM_API_KEY", "")

    engine = QAEngine.from_env()
    try:
        assert engine.retrieval_store is None
        assert engine.rag_index is None
        assert engine.research_memory is None
        assert engine.semantic_index is None
        assert engine.status.graph_backend == "csv"
        assert engine.status.rag_enabled is False
        assert engine.status.research_enabled is False
        assert engine.status.embedding_enabled is False
    finally:
        engine.close()


def test_build_engine_selects_demo_before_constructing_clients(monkeypatch, tmp_path: Path) -> None:
    import os
    import pytest
    from aika.qa_config import QAConfig
    graph_dir = tmp_path / "graph"
    write_minimal_graph(graph_dir)
    monkeypatch.setenv("KG_DATA_DIR", str(graph_dir))
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret@localhost/private")
    monkeypatch.setenv("LLM_API_KEY", "secret-test-key")
    monkeypatch.setenv("EMBEDDING_MODEL", "should-not-load")
    before = dict(os.environ)
    def forbidden(*args, **kwargs):
        pytest.fail("demo constructed an external client")
    monkeypatch.setattr(qa_engine.PostgresRetrievalStore, "__init__", forbidden)
    monkeypatch.setattr(qa_engine.OpenAICompatibleClient, "__init__", forbidden)
    monkeypatch.setattr(qa_engine.Neo4jReadClient, "__init__", forbidden)
    from aika.embedding_client import OpenAICompatibleEmbeddingClient
    monkeypatch.setattr(OpenAICompatibleEmbeddingClient, "__init__", forbidden)
    engine = cli.build_engine(SimpleNamespace(offline=True, use_llm=False, use_embedding=False))
    try:
        assert engine.mode == "demo" and engine.config.services == {}
        assert engine.status.graph_backend == "csv"
        assert engine.llm_client is engine.semantic_index is engine.retrieval_store is engine.graph_client is None
        assert engine.answer_question("浪潮信息有哪些AI服务器产品？")["answer"]
        assert dict(os.environ) == before
        assert QAConfig.from_env(mode="demo").model_id == "offline"
    finally:
        engine.close()


def test_research_assembly_is_local_until_explicit_readiness(monkeypatch, tmp_path):
    import pytest
    from aika.qa_config import QAConfig
    from aika.qa_services import QAReadinessError, capability_status
    graph_dir = tmp_path / "graph"
    write_minimal_graph(graph_dir)
    config = QAConfig.from_env(environment={"KG_DATA_DIR": str(graph_dir), "QA_DISABLE_POSTGRES": "true"})
    def forbidden(*args, **kwargs):
        pytest.fail("local construction instantiated a research client")
    monkeypatch.setattr(qa_engine.OpenAICompatibleClient, "__init__", forbidden)
    monkeypatch.setattr(qa_engine.PostgresRetrievalStore, "__init__", forbidden)
    monkeypatch.setattr(qa_engine.Neo4jReadClient, "__init__", forbidden)
    engine = QAEngine.from_env(config=config)
    assert engine.mode == "research" and not capability_status(engine)["ready"]
    assert capability_status(engine)["capabilities"]["embedding"]["state"] == "disabled"
    with pytest.raises(QAReadinessError, match="llm"):
        engine.answer_question("q")
    with pytest.raises(QAReadinessError, match="llm"):
        list(engine.answer_question_stream("q"))


def test_retired_env_values_are_rejected_before_client_construction(monkeypatch):
    import pytest
    from aika.qa_config import QAConfig, QAConfigurationError
    for env in ({"QA_ENABLE_AGENT": v} for v in ("false", "0", "off", "typo")):
        with pytest.raises(QAConfigurationError):
            QAConfig.from_env(environment=env)
    for runner in ("legacy", "unknown", ""):
        with pytest.raises(QAConfigurationError):
            QAConfig.from_env(environment={"QA_AGENT_RUNNER": runner})


def test_offline_flags_are_explicit_and_conflicts_do_not_construct_engine(monkeypatch):
    import pytest
    from aika.qa_config import QAConfigurationError
    monkeypatch.setattr(QAEngine, "from_env", lambda **kwargs: pytest.fail("constructed engine"))
    for args in (SimpleNamespace(offline=True, use_llm=True, use_embedding=False),
                 SimpleNamespace(offline=False, use_llm=False, use_embedding=True)):
        with pytest.raises(QAConfigurationError):
            cli.build_engine(args)


def test_csv_configuration_does_not_change_data_directory(tmp_path):
    import pytest
    from aika.qa_config import QAConfig, QAConfigurationError
    from aika.qa_services import QAReadinessError
    config = QAConfig.from_env(environment={"QA_MODE": "demo", "KG_DATA_DIR": str(tmp_path / "missing")})
    engine = QAEngine.from_env(config=config)
    assert engine.csv_graph is None
    assert engine.status.graph_data_dir == str(tmp_path / "missing")
    with pytest.raises(QAReadinessError, match="entities.csv"):
        engine.require_ready()
    assert QAConfig.from_env(environment={}).graph_backend == "csv"
    for backend in ("auto", "unexpected", ""):
        with pytest.raises(QAConfigurationError, match="QA_GRAPH_BACKEND"):
            QAConfig.from_env(environment={"QA_GRAPH_BACKEND": backend})


def test_research_only_builds_selected_dependencies(monkeypatch, tmp_path):
    import pytest
    import aika.llm_client as llm
    import aika.neo4j_client as neo4j
    import aika.postgres_retrieval as postgres
    from aika.qa_config import QAConfig
    from aika.qa_services import capability_status
    graph_dir = tmp_path / "graph"
    write_minimal_graph(graph_dir)
    calls = []
    def model(**kwargs):
        calls.append("llm_construct")
        return SimpleNamespace(model="fake-model")
    def forbidden(*args, **kwargs):
        pytest.fail("unselected dependency constructed")
    monkeypatch.setattr(llm, "OpenAICompatibleClient", model)
    monkeypatch.setattr(neo4j, "Neo4jReadClient", forbidden)
    monkeypatch.setattr(postgres, "PostgresRetrievalStore", forbidden)
    config = QAConfig.from_env(environment={"KG_DATA_DIR": str(graph_dir), "QA_DISABLE_POSTGRES": "true",
        "LLM_API_KEY": "fake-key", "LLM_BASE_URL": "https://fake.invalid", "LLM_MODEL": "fake-model"})
    engine = QAEngine.from_env(config=config)
    assert not calls
    engine.require_ready()
    engine.require_ready()
    assert calls == ["llm_construct"]
    assert capability_status(engine)["ready"] and engine.status.llm_enabled
    assert not engine.status.embedding_enabled
    assert "fake-key" not in repr(config) and "fake-key" not in repr(capability_status(engine))


def test_demo_parser_never_reads_provider_credentials():
    from aika.qa_config import QAConfig
    class GuardedEnvironment(dict):
        def get(self, key, default=None):
            assert key not in {"LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "DATABASE_URL",
                "EMBEDDING_MODEL", "EMBEDDING_API_KEY", "EMBEDDING_BASE_URL", "NEO4J_PASSWORD"}
            return super().get(key, default)
    config = QAConfig.from_env(environment=GuardedEnvironment(QA_MODE="demo"))
    assert config.services == {} and config.model_id == "offline"


def test_config_projection_matches_engine_normalization(tmp_path):
    from aika.qa_config import QAConfig
    env = {"QA_MODE": "demo", "KG_DATA_DIR": str(tmp_path), "QA_HISTORY_SUMMARY_MAX_CHARS": "100",
        "QA_MULTI_AGENT_MAX_WORKERS": "0", "QA_MULTI_AGENT_MAX_LLM_CALLS": "0",
        "QA_HISTORY_COMPRESSION_CHUNK_CHARS": "0", "QA_HYDE_MAX_CHARS": "0",
        "QA_MULTI_AGENT_TASK_TIMEOUT_SECONDS": "0", "LLM_MAX_TOKENS": "8192"}
    config = QAConfig.from_env(environment=env)
    engine = QAEngine.from_env(config=config)
    for key, value in config.settings.items():
        assert vars(engine)[key] == value, key
    for key, value in config.public_values().items():
        if key in vars(engine):
            assert vars(engine)[key] == value, key
    assert config.public_values()["context_output_reserve"] == 8192


def test_each_admission_rechecks_selected_read_services_without_rebuilding_model(monkeypatch):
    import pytest
    import aika.llm_client as llm
    import aika.neo4j_client as neo4j
    from aika.qa_config import QAConfig
    from aika.qa_services import QAReadinessError, capability_status
    calls = []
    class Graph:
        healthy = True
        def check_connection(self):
            calls.append("graph_check")
            return self.healthy, "private-error"
        def close(self):
            pass
    graph = Graph()
    def model(**kwargs):
        calls.append("model_construct")
        return SimpleNamespace(model="fake")
    monkeypatch.setattr(llm, "OpenAICompatibleClient", model)
    monkeypatch.setattr(neo4j, "Neo4jReadClient", lambda **kwargs: graph)
    config = QAConfig.from_env(environment={"QA_GRAPH_BACKEND": "neo4j", "QA_DISABLE_POSTGRES": "true",
        "LLM_API_KEY": "fake-key", "LLM_BASE_URL": "https://fake.invalid", "LLM_MODEL": "fake"})
    engine = QAEngine.from_env(config=config)
    engine.require_ready()
    graph.healthy = False
    with pytest.raises(QAReadinessError):
        engine.require_ready()
    assert calls == ["model_construct", "graph_check", "graph_check"]
    assert not capability_status(engine)["ready"]
    graph.healthy = True
    engine.require_ready()
    assert calls.count("model_construct") == 1 and capability_status(engine)["ready"]


def test_retrieval_speed_diagnostic_does_not_run_research_or_require_vectors(monkeypatch, tmp_path, capsys):
    import json
    from scripts import benchmark_qa_speed as speed
    graph_dir = tmp_path / "graph"
    write_minimal_graph(graph_dir)
    calls = []
    store = SimpleNamespace(ensure_ready=lambda **kw: calls.append(("ready", kw)), close=lambda: None)
    monkeypatch.setattr(speed.PostgresRetrievalStore, "from_env", lambda **kw: (calls.append(("store", kw)), store)[1])
    monkeypatch.setattr(speed, "PostgresRagIndex", lambda store: SimpleNamespace(search=lambda *a, **kw: []))
    monkeypatch.setattr(speed, "PostgresResearchMemory", lambda store: SimpleNamespace(search=lambda *a, **kw: []))
    monkeypatch.setattr(QAEngine, "answer_question", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("ran research")))
    monkeypatch.setattr(speed.sys, "argv", ["benchmark_qa_speed.py", "--kg-dir", str(graph_dir), "--repeat", "1", "--json"])
    assert speed.main() == 0
    rows = [json.loads(row) for row in capsys.readouterr().out.splitlines()]
    assert len(rows) == len(speed.QUESTIONS)
    assert all(row["benchmark_mode"] == "retrieval_only_v1" and row["llm_calls"] == 0 for row in rows)
    assert calls == [("store", {"require_semantic": False}), ("ready", {"require_semantic": False})]


def test_historical_p5_rag_only_is_rejected_before_clients(monkeypatch, tmp_path):
    import asyncio
    import pytest
    from scripts import verify_p5_integration as p5
    monkeypatch.setattr(QAEngine, "from_env", lambda **kw: pytest.fail("constructed research clients"))
    with pytest.raises(ValueError, match="frozen"):
        asyncio.run(p5.verify(tmp_path / "unused", 1, question="q", task_max_calls=1, rag_only=True))
    assert not (tmp_path / "unused").exists()


def test_standalone_rag_diagnostic_rejects_demo_and_offline_before_database(monkeypatch, capsys):
    import pytest
    from aika.postgres_retrieval import PostgresRetrievalStore
    monkeypatch.setattr(PostgresRetrievalStore, "from_env", lambda **kwargs: pytest.fail("offline initialized PostgreSQL"))
    for offline, mode in ((True, "research"), (False, "demo")):
        monkeypatch.setenv("QA_MODE", mode)
        assert cli.run_rag_eval(SimpleNamespace(offline=offline)) == 2
        assert "requires research mode" in capsys.readouterr().err
