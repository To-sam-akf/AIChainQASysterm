#!/usr/bin/env bash
# Explicit helpers: no automatic database migration or paid evaluation.
set -euo pipefail
TASK_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$TASK_ROOT"
python_ready() { [[ -x .venv/bin/python ]] || { echo '缺少 Python 环境：执行 init.sh setup 或参照 README。' >&2; exit 1; }; }
frontend_ready() { [[ -d web/node_modules ]] || { echo '缺少前端依赖：执行 init.sh setup 或参照 README。' >&2; exit 1; }; }
offline() { env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv "$@"; }
directed_tests() {
  offline .venv/bin/python -m pytest -q tests/test_ordinary_chat.py tests/test_session_context.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_evidence_card.py tests/test_investment_fidelity.py tests/test_comparability_fidelity.py tests/test_section_composition.py tests/test_research_ledger.py tests/test_research_rows.py tests/test_ai_business.py tests/test_period_amount.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_research_protocol.py tests/test_service_recovery.py tests/test_service_recovery_process.py tests/test_research_graph_state.py tests/test_research_resume.py tests/test_research_resume_integration.py tests/test_research_resume_process.py tests/test_research_invalidation.py tests/test_research_budget.py tests/test_research_query_reuse.py tests/test_research_management.py tests/test_research_runtime.py tests/test_research_context.py tests/test_research_plan.py tests/test_research_selection_audit.py tests/test_research_audit_store.py tests/test_final_selection.py tests/test_publication_contract.py tests/test_research_workspace.py tests/test_store_local_context.py tests/test_persistence_propagation.py tests/test_sse_workers.py tests/test_sse_snapshots.py tests/test_commit_notifications.py tests/test_stream_tail_recovery.py tests/test_stream_coalescer.py tests/test_research_state.py tests/test_p0_baseline.py tests/test_conversation_roles.py tests/test_conversation_store.py \
    tests/test_research_resume_http_process.py tests/test_research_fault_matrix.py tests/test_research_release.py tests/test_p12_tools.py tests/test_source_metadata.py tests/test_research_acceptance_regressions.py \
    tests/test_api.py tests/test_centralized_multi_agent.py tests/test_dynamic_knowledge.py tests/test_dynamic_graph_*.py \
    tests/test_agent_phase3.py tests/test_agent_verification.py tests/test_research_agent.py tests/test_agent_tasks.py \
    tests/test_offline_demo.py tests/test_postgres_retrieval.py tests/test_llm_client.py tests/test_generation_policy.py tests/test_qa_capabilities.py tests/test_professional_qa.py tests/test_rag_qa.py tests/test_graphrag_phase5.py tests/test_agent_runner.py
}
web_changed() {
  [[ -n "$(git status --porcelain -- web)" ]]
}
# Changed paths in the working tree, index, untracked files and an optional CI base.
changed_paths() {
  {
    git diff --name-only -- . 2>/dev/null || true
    git diff --cached --name-only -- . 2>/dev/null || true
    git ls-files --others --exclude-standard -- . 2>/dev/null || true
    if [[ -n "${AIKA_DIFF_BASE:-}" ]]; then
      git diff --name-only "${AIKA_DIFF_BASE}...HEAD" -- . 2>/dev/null || true
    fi
  } | sort -u
}
RISK_PATTERN='^(aika/(dynamic_graph_|research_|conversation_|task_lifecycle\.py|api|qa_engine\.py|qa_services\.py|qa_config\.py|llm_client\.py|langgraph_runner\.py|agents/|agent_))'
# State/budget/lifecycle paths force the full fault category; AIKA_FULL_FAULT=1/0 overrides.
needs_full_fault() {
  case "${AIKA_FULL_FAULT:-}" in
    1|true|yes) return 0 ;;
    0|false|no) return 1 ;;
  esac
  changed_paths | grep -Eq "$RISK_PATTERN"
}
# Lightweight daily main-chain smoke: deterministic offline demo only.
smoke() {
  python_ready
  export KG_DATA_DIR="${KG_DATA_DIR:-$TASK_ROOT/data/curated}"
  local out
  out="$(mktemp -d "${TMPDIR:-/tmp}/aika-smoke-XXXXXX")"
  echo "离线产物：$out"
  offline .venv/bin/python main.py demo --offline --task-dir "$out/demo"
}
# On-demand QA/Agent quality diagnostics; not part of the normal commit gate.
eval_smoke() {
  python_ready
  export KG_DATA_DIR="${KG_DATA_DIR:-$TASK_ROOT/data/curated}"
  local out
  out="$(mktemp -d "${TMPDIR:-/tmp}/aika-eval-smoke-XXXXXX")"
  echo "离线评测产物：$out；结果是小样本诊断，不是质量验收。"
  offline .venv/bin/python main.py eval --suite qa --offline --limit 5 --report-dir "$out/eval" --json
  offline .venv/bin/python main.py eval --suite agent --offline --limit 1 --task-dir "$out/agent" --json
}
full_fault() {
  python_ready
  offline .venv/bin/python -m pytest -q -m fault
}
case "${1:-status}" in
  status)
    git status --short --branch
    git log -3 --oneline
    [[ ! -x .venv/bin/python ]] || .venv/bin/python --version
    echo '项目约定：AGENTS.md；需求与任务：.scratch/<feature>/；架构与验证边界：docs/ARCHITECTURE.md、docs/QUALITY.md'
    ;;
  setup)
    command -v uv >/dev/null || { echo '缺少 uv' >&2; exit 1; }
    uv sync --frozen --all-extras --dev
    npm --prefix web ci
    ;;
  doctor)
    for tool in git uv node npm docker; do if command -v "$tool" >/dev/null; then echo "$tool: $(command -v "$tool")"; else echo "$tool: 缺失"; fi; done
    [[ -x .venv/bin/python ]] && .venv/bin/python --version || echo 'Python 虚拟环境缺失'
    [[ -d web/node_modules ]] && echo '前端依赖存在' || echo '前端依赖缺失'
    echo '不检查密钥或连接外部服务。'
    ;;
  check)
    python_ready
    git diff --check
    directed_tests
    if needs_full_fault; then
      echo '检测到状态/预算/生命周期相关改动，追加完整 fault 类别。'
      full_fault
    fi
    if web_changed; then "$0" web-check; else echo 'web/ 无改动，跳过前端 lint/build。'; fi
    ;;
  smoke) smoke ;;
  eval-smoke) eval_smoke ;;
  full-fault) full_fault ;;
  category)
    python_ready
    category="${2:-}"
    case "$category" in
      core|offline|fault|browser|eval|integration) ;;
      *) echo '用法：init.sh category <core|offline|fault|browser|eval|integration>' >&2; exit 2 ;;
    esac
    offline .venv/bin/python -m pytest -q -m "$category"
    ;;
  web-check) frontend_ready; npm --prefix web run lint; npm --prefix web run build ;;
  test)
    python_ready
    echo '运行全部 pytest；建议在含 Git 元数据、隔离环境变量和个人数据的副本中执行。'
    offline .venv/bin/python -m pytest -q
    ;;
  e2e)
    python_ready
    [[ -n "${AIKA_WEB_TEST_URL:-}" ]] || { echo '需先启动本地 Vite 服务并设置 AIKA_WEB_TEST_URL；浏览器测试拦截 API。' >&2; exit 2; }
    command -v google-chrome >/dev/null || command -v chromium >/dev/null || { echo '缺少 Chrome/Chromium。' >&2; exit 2; }
    offline .venv/bin/python -m pytest -q tests/test_workspace_browser.py tests/test_research_browser.py tests/test_dynamic_graph_browser.py
    ;;
  eval-full)
    python_ready
    out="$(mktemp -d "${TMPDIR:-/tmp}/aika-eval-full-XXXXXX")"
    echo "完整离线 QA/Agent 评测产物：$out；不包含付费 A/B/E/F 实验。"
    offline .venv/bin/python main.py eval --suite qa --offline --report-dir "$out/eval" --json
    offline .venv/bin/python main.py eval --suite agent --offline --task-dir "$out/agent" --json
    ;;
  offline-api)
    python_ready
    exec env QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv KG_DATA_DIR="${KG_DATA_DIR:-$TASK_ROOT/data/curated}" LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' .venv/bin/python main.py api --host 127.0.0.1 --port 8000
    ;;
  web) frontend_ready; (cd web && exec npm run dev -- --host 127.0.0.1) ;;
  *) echo '用法：init.sh [status|setup|doctor|check|smoke|eval-smoke|full-fault|category <name>|web-check|test|e2e|eval-full|offline-api|web]' >&2; exit 2 ;;
esac
