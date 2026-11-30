#!/usr/bin/env bash
# Explicit helpers: no automatic database migration or paid evaluation.
set -euo pipefail
TASK_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$TASK_ROOT"
python_ready() { [[ -x .venv/bin/python ]] || { echo '缺少 Python 环境：执行 init.sh setup 或参照 README。' >&2; exit 1; }; }
task_gate() {
  # The inventory gate uses only the standard library, even before setup.
  local interpreter
  if [[ -x .venv/bin/python ]]; then interpreter=.venv/bin/python
  elif command -v python3 >/dev/null; then interpreter=python3
  else echo '缺少 Python 3，无法检查任务清单。' >&2; return 1
  fi
  "$interpreter" docs/project-tracking/task_gate.py
}
frontend_ready() { [[ -d web/node_modules ]] || { echo '缺少前端依赖：执行 init.sh setup 或参照 README。' >&2; exit 1; }; }
offline() { env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_MODEL='' QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv "$@"; }
smoke() {
  python_ready
  local out
  out="$(mktemp -d "${TMPDIR:-/tmp}/aika-smoke-XXXXXX")"
  echo "离线产物：$out"
  offline .venv/bin/python main.py demo --offline --task-dir "$out/demo"
  offline .venv/bin/python main.py eval --suite qa --offline --limit 5 --report-dir "$out/eval" --json
  offline .venv/bin/python main.py eval --suite agent --offline --limit 1 --task-dir "$out/agent" --json
}
case "${1:-status}" in
  status)
    git status --short --branch
    git log -3 --oneline
    [[ ! -x .venv/bin/python ]] || .venv/bin/python --version
    echo '上下文：AGENTS.md；当前状态：docs/project-tracking/HANDOFF.md'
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
  task-gate) task_gate ;;
  check|verify-task)
    shift
    task_gate
    if [[ $# -eq 0 ]]; then
      echo '仅检查了清单；尚未运行任务测试。定向验证：init.sh check tests/test_x.py [pytest 参数]；前端：init.sh frontend-check。'
    else
      python_ready
      offline .venv/bin/python -m pytest -q "$@"
    fi
    ;;
  frontend-check)
    frontend_ready
    npm --prefix web run lint
    npm --prefix web run build
    ;;
  regression)
    python_ready; frontend_ready
    "$0" task-gate
    offline .venv/bin/python -m pytest -q tests/test_conversation_roles.py tests/test_conversation_store.py tests/test_api.py tests/test_centralized_multi_agent.py tests/test_dynamic_knowledge.py
    npm --prefix web run lint
    npm --prefix web run build
    git diff --check
    ;;
  test)
    python_ready
    echo '运行全部 pytest；建议在含 Git 元数据、隔离环境变量和个人数据的副本中执行。'
    offline .venv/bin/python -m pytest -q
    ;;
  e2e)
    python_ready
    [[ -n "${AIKA_WEB_TEST_URL:-}" ]] || { echo '需先启动本地 Vite 服务并设置 AIKA_WEB_TEST_URL；浏览器测试拦截 API。' >&2; exit 2; }
    command -v google-chrome >/dev/null || command -v chromium >/dev/null || { echo '缺少 Chrome/Chromium。' >&2; exit 2; }
    offline .venv/bin/python -m pytest -q tests/test_workspace_browser.py
    ;;
  eval-smoke) smoke ;;
  eval-full)
    python_ready
    out="$(mktemp -d "${TMPDIR:-/tmp}/aika-eval-full-XXXXXX")"
    echo "完整离线 QA/Agent 评测产物：$out；不包含付费 A/B/E/F 实验。"
    offline .venv/bin/python main.py eval --suite qa --offline --report-dir "$out/eval" --json
    offline .venv/bin/python main.py eval --suite agent --offline --task-dir "$out/agent" --json
    ;;
  offline-api)
    python_ready
    exec env QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv LLM_API_KEY=replace-me .venv/bin/python main.py api --host 127.0.0.1 --port 8000
    ;;
  web) frontend_ready; (cd web && exec npm run dev -- --host 127.0.0.1) ;;
  *) echo '用法：init.sh [status|setup|doctor|task-gate|check [测试路径/参数]|verify-task [测试路径/参数]|frontend-check|regression|test|e2e|eval-smoke|eval-full|offline-api|web]' >&2; exit 2 ;;
esac
