# 03: `_metric` 私有引用收口与边界断言

**What to build:** 把 `aika/growth_analysis.py` 中对财务结果 `metrics` 做按键查找的私有 `_metric` 迁到数据拥有者 `aika/financial_analysis.py`，成为公开函数 `metric_entry(analysis, key)`；`growth_analysis`（`_financial_stage`）与 `judgment_analysis`（`_financial_signal`/`_financial_conflict`）改为从金融导入，删除旧 `_metric` 且不保留兼容再导出。行为、结果、渲染与诊断逐字不变。新增 `metric_entry` 公开行为测试与八节分析模块跨模块私有 import 边界断言（迁移后恰剩 `_format_number` valuation→financial 与 `_caliber_text` growth→industry，归候选 05；`judgment_analysis` 不再从 `growth_analysis` 导入任何名字），更新架构/质量记录。

**Blocked by:** [02 runner 接入、测试链迁移与诊断投影收口](02-runner-wiring.md)

**Status:** ready-for-agent

- [ ] `aika/financial_analysis.py` 新增公开 `metric_entry(analysis, key)`，行为逐字迁自 `_metric`（`analysis` 非 mapping 返回 `None`；在 `analysis.get("metrics")` 中按 `key` 返回首个匹配指标 mapping；缺失或 `metrics` 缺失返回 `None`）；`growth_analysis` 与 `judgment_analysis` 改从 `aika.financial_analysis` 导入 `metric_entry`；删除 `growth_analysis._metric` 且不保留兼容再导出；不改任何分析结果、渲染、诊断、引用顺序、判定或 `analyze_*` 签名；`judgment_analysis` 不再从 `growth_analysis` 导入名字。
- [ ] `tests/test_financial_analysis.py` 新增 `metric_entry` 公开行为测试（命中、缺失 key、无 `metrics`、非 mapping、重复 key 取首个）；`tests/test_research_ledger.py` 新增边界断言：八节分析模块（`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）间跨模块私有 import 恰为 `_format_number`（valuation→financial）与 `_caliber_text`（growth→industry），growth/judgment 从 `financial_analysis` 导入公开 `metric_entry`，judgment 不从 `growth_analysis` 导入名字；先见红（迁移前 3 处私有 import 且 `_metric` 不在金融）后转绿。
- [ ] 既有全部单股研究/台账测试断言与三个 fidelity fixture 不改且全部通过；定向 19 文件离线命令通过、`--collect-only` 分文件计数一致；`git diff --check` 通过。
- [ ] 更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录 `_metric` 收口、残留 2 处私有引用与归属候选 05；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments
