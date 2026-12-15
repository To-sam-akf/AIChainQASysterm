# 02: runner 接入、测试链迁移与诊断投影收口

**What to build:** `_verify_answer_node` 改为经 `build_research_ledger(scope, evidence_cards, service_failures=retrieval_failures)` 取得八节分析与结果/诊断，删除八段 `analyze_*` 调用、八个分析局部变量、手工 `analyses` 构造与整段 `result`/`diagnostics` 小节写入；正常路径用 `ledger.analyses` 调用 `compose_research_answer`，核验失败重建后调用 `ensure_research_sections(answer, ledger.analyses)`，在现有位置 `result.update(ledger.result_entries)` 与 `diagnostics.update(ledger.diagnostics(claims_removed))`；保留资料缺口、覆盖限制、核验与重建、发布、trace、`retrieval_outcomes` 与失败缺口写入的现有顺序，`retrieval_failures` 仍在 runner 计算后传入。迁移 `test_judgment_analysis.py` 3 处（5～7 连）、`test_growth_analysis.py` 3 处（3 连）与 `test_investment_fidelity.py` 完整 8 连改为经台账取得分析，断言与既有 fixture 不改（judgment 直调用例的 `market`/`valuation` 由 `None` 变为真实空结果，如既有断言需改则停下走中转协议）；保留 direct 单函数测试与 framework/valuation/comparability 的短链单节测试。补 runner/台账边界结构断言，更新架构与质量记录。

**Blocked by:** [01 研究台账模块与固定语料保真](01-research-ledger-module.md)

**Status:** ready-for-agent

- [ ] `_verify_answer_node` 改为台账驱动：保留 `retrieval_outcomes`/`retrieval_failures` 计算、`claims_removed` 初始化与 `if scope:` 守卫；延迟导入 `build_research_ledger` 并以 `build_research_ledger(scope, evidence_cards, service_failures=retrieval_failures)` 构建；正常路径 `compose_research_answer(answer, ledger.analyses)`；重建后 `if ledger is not None: answer = ensure_research_sections(answer, ledger.analyses)`；在现有 `diagnostics = result.setdefault("diagnostics", {})` 位置写入 `result.update(ledger.result_entries)` 与 `diagnostics.update(ledger.diagnostics(claims_removed))`；删除八段 analyze 调用、八个局部变量、手工 `analyses` 与整段诊断/结果投影；资料缺口、覆盖限制、核验/重建/补追加、`session.finalize`、发布、trace、`retrieval_outcomes`、失败缺口与其余 diagnostics 的键值/顺序不变；无研究范围分支仍不构建台账、行为不变。
- [ ] 迁移测试链：`tests/test_judgment_analysis.py` 3 处、`tests/test_growth_analysis.py` 3 处与 `tests/test_investment_fidelity.py` 的 `_sections()` 完整 8 连改为经台账取得分析（scope 按测试所需构造；fidelity 保留 `AS_OF`、`SERVICE_FAILURES` 与 `resolve_framework("ai-chain-growth","v1")`），断言与三个既有 fidelity fixture 不改；逐条确认 judgment 直调用例在 market/valuation 由 `None` 变为真实空结果后仍通过，并记录仅测试输入变化；保留直接单函数测试、`test_analysis_reads_the_frozen_snapshot_after_registry_changes`、framework/valuation/comparability 短链与 `test_section_composition.py`；若某条既有断言确需修改，停下走中转协议。
- [ ] 向 `tests/test_research_ledger.py` 追加结构断言：runner AST 不导入/不调用八个 `analyze_*` 名；runner AST 字符串字面量不含八个 result 键与 `model_claims_removed`；台账源码/符号持有八个 `analyze_*`、八个 result 键与 `model_claims_removed`，且不导入 `section_composition`、`evidence_card`、`period_amount`、`numeric_evidence` 或任何分析模块私有名。
- [ ] 既有测试断言与 fixture 不改且全部通过；定向 19 文件离线命令（含 `tests/test_research_ledger.py`）通过、`--collect-only` 分文件计数与运行一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。
- [ ] 更新 `docs/ARCHITECTURE.md`（台账职责、唯一 DAG/诊断投影归属、runner 接入、测试迁移、保留的 2 处私有引用）与 `docs/QUALITY.md`（本批记录、保真证据、命令与计数、未验证范围、缺陷①仍未修）；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments
