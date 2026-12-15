# 02: 调用方迁移、私有引用收口与严格保真

**What to build:** 六个分析模块（金融、行业、行情、估值、成长）与 `ai_business` 改为消费词表 module：迁移并删除旧的期间、单位/币种/量级、Decimal、合并范围、行情日期与截止日私有实现/常量，`ai_business` 的卡片期间与年份可见性改用词表；分析模块间对期间、单位、行情日期辅助的 7 处私有引用归零；保留 `_format_number`、`_caliber_text`、`_metric` 3 处引用不变。迁移调用方**之前**先用现行代码捕获固定语料下各不可比分支的完整状态与原因句，写入 `tests/fixtures/comparability_fidelity.json` 与 `tests/test_comparability_fidelity.py`，迁移后逐字通过；既有全部单股分析、保真与组合测试断言不改、`investment_fidelity.json` 与 `section_composition.json` 不变；新增金融期间标签与 `numeric_evidence` 公式语法的兼容回归（不改 `numeric_evidence`）。各节文案、`result.<section>`、诊断、引用顺序与缺口措辞逐字不变。更新架构与质量记录。

**Blocked by:** [01 期间与金额词表模块与单元测试](01-period-amount-module.md)

**Status:** ready-for-agent

- [ ] 迁移前（调用方仍为旧实现时）先捕获不可比分支保真基线：固定合成语料覆盖规格列出的金融（期间不同、币种不同、合并范围不同、外币首期、上期为零、上期为负、多句同期冲突）、行业（统计单位不同、发布机构不同、期间口径不同、统计口径变化、统计口径未标注、同期冲突、单期）、行情与估值（同日冲突、缺少日期、截止后排除、单期）分支，把完整比较结果/原因句/渲染片段写入 `tests/fixtures/comparability_fidelity.json`，新增只经公开 `analyze_*`/`render_*` 断言的 `tests/test_comparability_fidelity.py`；期望由改动前代码生成，不得由新实现自证；先确认基线在当前代码上通过。
- [ ] 六个模块与 `ai_business` 全部改为消费词表：迁移并删除旧私有实现/常量且无兼容再导出；`ai_business` 卡片期间与可见性改走词表；金融、行业、行情、估值、成长保留各自领域提取、状态/文案、算术、渲染与行结构（行业 `period_key` 的 `{year, grain, label}`、金融 `prior/current` 公开字段、估值/行情行键不变）；`judgment_analysis`、`investment_framework`、`evidence_card`、`section_composition`、`numeric_evidence`、runner 不改。
- [ ] 迁移后分析模块间不再存在期间、单位、行情日期辅助的私有 import；残留恰为 `_format_number`（valuation→financial）、`_caliber_text`（growth→industry）、`_metric`（judgment→growth）并逐项核对（grep/AST）。
- [ ] 迁移后既有测试断言与两个既有 fidelity fixture 不改且全部通过；新增的可比性保真基线逐字通过；`tests/test_period_amount.py` 通过。
- [ ] 新增一条金融期间标签兼容回归（加在 `tests/test_financial_analysis.py`）：由实际 `analyze_financials` 输出验证年度/季度/半年度/前三季度公式中的期间标签匹配 `numeric_evidence.PERIOD_CHANGE`，且不同年份同季度公式仍被 `period_change` 判支持；`numeric_evidence` 未改。
- [ ] 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`；更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md`（词表职责与消费方、严格保真证据、残留 3 处引用与归属候选、缺陷①保留为后续独立工单、缺陷②尚未修复由卡 03 交付、测试命令与计数、未验证范围）；定向测试与 `git diff --check` 通过；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments
