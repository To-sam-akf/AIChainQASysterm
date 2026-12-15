"""Safety gates for tests that can mutate a database."""
import os
from urllib.parse import urlsplit, unquote

import pytest


@pytest.fixture
def enabled_research_resume(monkeypatch):
    """Explicit opt-in for pre-existing recovery mechanism tests, not a global default."""
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "true")


from pathlib import Path

# One place for test-level risk categories; unknown modules default to the fast core set.
TEST_CATEGORIES: dict[str, str | tuple[str, ...]] = {
    "test_session_context.py": "offline",
    "test_stock_entry.py": "offline",
    "test_as_of_investment.py": "offline",
    "test_evidence_card.py": "offline",
    "test_investment_fidelity.py": "offline",
    "test_comparability_fidelity.py": "offline",
    "test_section_composition.py": "offline",
    "test_research_ledger.py": "offline",
    "test_research_rows.py": "offline",
    "test_ai_business.py": "offline",
    "test_period_amount.py": "offline",
    "test_financial_analysis.py": "offline",
    "test_industry_analysis.py": "offline",
    "test_market_analysis.py": "offline",
    "test_growth_analysis.py": "offline",
    "test_valuation_analysis.py": "offline",
    "test_judgment_analysis.py": "offline",
    "test_framework_analysis.py": "offline",
    "test_ordinary_chat.py": "offline",
    # Browser suites are explicitly opt-in and need a running Vite server.
    "test_research_browser.py": "browser",
    "test_workspace_browser.py": "browser",
    "test_dynamic_graph_browser.py": "browser",
    "test_dynamic_graph_postgres.py": "integration",
    "test_dynamic_graph_dual_store.py": "integration",
    # Real process/signal/lifecycle fault coverage.
    "test_service_recovery_process.py": "fault",
    "test_research_resume_http_process.py": "fault",
    "test_research_resume_process.py": "fault",
    "test_research_fault_matrix.py": "fault",
    "test_research_budget.py": ("offline", "fault"),
    "test_research_workspace.py": ("offline", "fault"),
    # Offline integration over fake clients, ASGI or local fixtures.
    "test_agent_phase3.py": "offline",
    "test_api.py": "offline",
    "test_centralized_multi_agent.py": "offline",
    "test_conversation_roles.py": "offline",
    "test_embedding_semantic.py": "offline",
    "test_generation_policy.py": "offline",
    "test_graphrag_phase5.py": "offline",
    "test_offline_demo.py": "offline",
    "test_p0_baseline.py": "offline",
    "test_professional_qa.py": "offline",
    "test_rag_qa.py": "offline",
    "test_research_acceptance_regressions.py": "offline",
    "test_research_invalidation.py": "offline",
    "test_research_management.py": "offline",
    "test_research_protocol.py": "offline",
    "test_research_query_reuse.py": "offline",
    "test_research_release.py": "offline",
    "test_research_resume.py": "offline",
    "test_research_resume_integration.py": "offline",
    "test_research_runtime.py": "offline",
    "test_sse_workers.py": ("offline", "fault"),
    "test_sse_snapshots.py": ("offline", "fault"),
    "test_commit_notifications.py": ("offline", "fault"),
    "test_stream_tail_recovery.py": ("offline", "fault"),
    "test_stream_coalescer.py": ("offline", "fault"),
    "test_store_local_context.py": ("offline", "fault"),
    "test_persistence_propagation.py": ("offline", "fault"),
    "test_research_audit_store.py": "offline",
    "test_publication_contract.py": "offline",
    "test_research_state.py": "offline",
    "test_service_recovery.py": "offline",
    "test_stage2_stage3_pipeline.py": "offline",
    # Evaluation, benchmark, packaging and harness tooling.
    "test_aika_mcp_install.py": "eval",
    "test_aika_skill.py": "eval",
    "test_aika_skill_packaging.py": "eval",
    "test_benchmark_v2.py": "eval",
    "test_database_test_safety.py": "eval",
    "test_eval_platform.py": "eval",
    "test_eval_quality_gate.py": "eval",
    "test_experiment_report.py": "eval",
    "test_experiments.py": "eval",
    "test_independent_judge.py": "eval",
    "test_knowledge_pack.py": "eval",
    "test_p12_tools.py": "eval",
    "test_prepare_stage1_data.py": "eval",
    "test_rag_retrieval_eval.py": "eval",
}


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    """Attach the risk category before -m selection runs."""
    del config
    for item in items:
        categories = TEST_CATEGORIES.get(Path(str(item.fspath)).name, "core")
        if isinstance(categories, str):
            categories = (categories,)
        for category in categories:
            item.add_marker(getattr(pytest.mark, category))


def pytest_addoption(parser):
    parser.addoption('--allow-destructive-postgres', action='store_true', default=False,
                     help='Enable destructive tests against an isolated local test database')


def pytest_configure(config):
    # Snapshot before application code can load .env.
    config._aika_test_database_url = os.environ.get('TEST_DATABASE_URL', '').strip()
    config._aika_database_url = os.environ.get('DATABASE_URL', '').strip()
    if not config.getoption('--allow-destructive-postgres'):
        os.environ['TEST_DATABASE_URL'] = ''
        os.environ['DATABASE_URL'] = ''
        os.environ['QA_DISABLE_POSTGRES'] = 'true'


def validate_test_database(url, ordinary_url):
    try:
        parsed = urlsplit(url)
        name = unquote(parsed.path.lstrip('/'))
        if (parsed.scheme not in {'postgres', 'postgresql'} or
                parsed.hostname not in {'localhost', '127.0.0.1', '::1'} or
                parsed.query or parsed.fragment or '/' in name or
                not name.startswith('aika_test_') or len(name) <= len('aika_test_')):
            raise ValueError
        ordinary = urlsplit(ordinary_url)
        ordinary_name = unquote(ordinary.path.lstrip('/'))
        if (ordinary.scheme not in {'postgres', 'postgresql'} or not ordinary.hostname or
                not ordinary_name or '/' in ordinary_name or ordinary.query or ordinary.fragment):
            raise ValueError
        # Hostnames can resolve to the same server, including localhost and loopback.
        # A different database name is the only isolation we can establish here.
        if ordinary_name == name:
            raise ValueError
    except ValueError:
        raise ValueError('Unsafe test database: require a dedicated local aika_test_* database and an explicit, different ordinary DATABASE_URL without URL options') from None
    return url


@pytest.fixture
def destructive_postgres_url(request):
    if not request.config.getoption('--allow-destructive-postgres'):
        pytest.skip('destructive PostgreSQL test requires --allow-destructive-postgres')
    try:
        return validate_test_database(request.config._aika_test_database_url, request.config._aika_database_url)
    except ValueError as exc:
        pytest.fail(str(exc), pytrace=False)
