# 03: `_metric` 私有引用收口与边界断言

**What to build:** 把 `aika/growth_analysis.py` 中对财务结果 `metrics` 做按键查找的私有 `_metric` 迁到数据拥有者 `aika/financial_analysis.py`，成为公开函数 `metric_entry(analysis, key)`；`growth_analysis`（`_financial_stage`）与 `judgment_analysis`（`_financial_signal`/`_financial_conflict`）改为从金融导入，删除旧 `_metric` 且不保留兼容再导出。行为、结果、渲染与诊断逐字不变。新增 `metric_entry` 公开行为测试与八节分析模块跨模块私有 import 边界断言（迁移后恰剩 `_format_number` valuation→financial 与 `_caliber_text` growth→industry，归候选 05；`judgment_analysis` 不再从 `growth_analysis` 导入任何名字），更新架构/质量记录。

**Blocked by:** [02 runner 接入、测试链迁移与诊断投影收口](02-runner-wiring.md)

**Status:** ready-for-agent

- [x] `aika/financial_analysis.py` 新增公开 `metric_entry(analysis, key)`，行为逐字迁自 `_metric`（`analysis` 非 mapping 返回 `None`；在 `analysis.get("metrics")` 中按 `key` 返回首个匹配指标 mapping；缺失或 `metrics` 缺失返回 `None`）；`growth_analysis` 与 `judgment_analysis` 改从 `aika.financial_analysis` 导入 `metric_entry`；删除 `growth_analysis._metric` 且不保留兼容再导出；不改任何分析结果、渲染、诊断、引用顺序、判定或 `analyze_*` 签名；`judgment_analysis` 不再从 `growth_analysis` 导入名字。
- [x] `tests/test_financial_analysis.py` 新增 `metric_entry` 公开行为测试（命中、缺失 key、无 `metrics`、非 mapping、重复 key 取首个）；`tests/test_research_ledger.py` 新增边界断言：八节分析模块（`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）间跨模块私有 import 恰为 `_format_number`（valuation→financial）与 `_caliber_text`（growth→industry），growth/judgment 从 `financial_analysis` 导入公开 `metric_entry`，judgment 不从 `growth_analysis` 导入名字；先见红（迁移前 3 处私有 import 且 `_metric` 不在金融）后转绿。
- [x] 既有全部单股研究/台账测试断言与三个 fidelity fixture 不改且全部通过；定向 19 文件离线命令通过、`--collect-only` 分文件计数一致；`git diff --check` 通过。
- [x] 更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录 `_metric` 收口、残留 2 处私有引用与归属候选 05；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成（卡 03，基线 `4c808b4`）。

实现：`aika/growth_analysis.py` 的 `_metric` 删除，行为逐字迁到 `aika/financial_analysis.py` 的公开 `metric_entry(analysis, key)`（`analysis` 非 mapping 返回 `None`；在 `analysis.get("metrics") or []` 中按 `str(metric.get("key") or "") == key` 返回首个匹配指标 mapping；缺失或 `metrics` 缺失返回 `None`）；`growth_analysis`（`_financial_stage`）与 `judgment_analysis`（`_financial_signal`/`_financial_conflict`）改为 `from aika.financial_analysis import metric_entry` 并调用，`growth_analysis._metric` 无兼容再导出，`judgment_analysis` 不再导入 `aika.growth_analysis` 任何名字。未改任何分析结果、渲染正文、诊断、引用顺序、判定或 `analyze_*` 签名；未改 `section_composition`/`evidence_card`/`period_amount`/`numeric_evidence`/fixture/既有断言/Web；未修缺陷①。

边界结果：迁移后八节分析模块间跨模块私有 import 恰剩 2 处——`_format_number`（valuation→financial）与 `_caliber_text`（growth→industry），按 D-072 归属候选 05；`aika/` 中旧 `_metric` 已无定义、导入或再导出（grep 核对），judgment 无任何 `aika.growth_analysis` 导入；`growth_analysis` 模块 docstring 同步注明指标查找辅助来自金融小节。

测试（`tests/test_financial_analysis.py` 67→75；`tests/test_research_ledger.py` 10→13）：新增 `metric_entry` 公开行为测试 5 条（参数化后 8 用例）覆盖命中、缺失 key（含空 key）、无 `metrics`（缺失/空列表/`None`）、非 mapping（`None`/字符串/列表/整数）、重复 key 取首个；`tests/test_research_ledger.py` 新增 3 条边界断言——跨模块私有 import 集合恰为 `_format_number` 与 `_caliber_text` 两处；`financial_analysis.metric_entry` 可调用、`__module__` 为 `aika.financial_analysis` 且由该模块顶层 `def` 定义，growth/judgment 均从 `aika.financial_analysis` 导入并调用 `metric_entry`；judgment 不导入 `aika.growth_analysis` 任何名字，且 growth/judgment 均无 `_metric` 属性（无残留/再导出）。

TDD 红绿：在迁移前 HEAD `4c808b4` 上先写测试并见红——`tests/test_research_ledger.py` 得 `3 failed, 10 passed in 1.17s`（跨模块私有 import 多出 `('aika.judgment_analysis', 'aika.growth_analysis', '_metric')`、`metric_entry` 不在 `financial_analysis`、judgment 仍从 growth 导入）；`tests/test_financial_analysis.py -k metric_entry` 得 `8 failed, 67 deselected in 1.16s`（均为 `ImportError: cannot import name 'metric_entry'`）。迁移后仅新边界/行为用例 `21 passed, 67 deselected in 1.05s`；完整 19 文件离线命令结果 `409 passed in 558.58s`（0:09:18，退出 0，0 failed/0 skipped）：`test_research_ledger` 13、`test_investment_fidelity` 1、`test_section_composition` 9、`test_judgment_analysis` 14、`test_growth_analysis` 14、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_comparability_fidelity` 5、`test_ai_business` 24、`test_financial_analysis` 75、`test_industry_analysis` 15、`test_market_analysis` 15、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_period_amount` 64。同 19 文件 `--collect-only -q` 分文件计数为 13/1/9/14/14/16/15/5/24/75/15/15/3/7/9/27/63/20/64，与运行一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。未新增/删除测试模块，`tests/conftest.py` 与 `docs/project-tracking/init.sh` 登记沿用卡 01 的 `test_research_ledger.py`。

保真：`investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json`、`research_ledger.json` 与既有测试断言未改且全部通过（`test_judgment_analysis` 14、`test_growth_analysis` 14、`test_investment_fidelity` 1、`test_section_composition` 9、`test_comparability_fidelity` 5、`test_financial_analysis` 既有 67 等）；迁移只改查找函数来源与调用名，行为逐字一致。

文档：`docs/ARCHITECTURE.md` 台账节更新“唯一归属与保留接口”（`metric_entry` 归属/行为、growth/judgment 导入、`_metric` 删除、剩余 2 处私有引用与候选 05）与“保真与未验证”（卡 03 测试与边界断言）；`docs/QUALITY.md` 追加卡 03 记录（实现、边界结果、测试、红绿、保真、命令与计数、未验证范围）。`D-072`/`D-073`、`GLOSSARY.md`、spec 与工单 01/02 未改。

未验证范围：按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行）；`web/` 无改动未跑前端 lint/build；未验证真实数据源、真实模型与真实浏览器；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单；剩余 2 处私有引用（`_format_number`、`_caliber_text`）与候选 05 渲染/格式词汇 interface 留待后续。

批次收尾/审查复核（2026-12-15，基线 `57db19d`）：只读双轴审查（固定点 `7a4ecc3`、实现 HEAD `853a26f`）两轴通过——Standards 轴 0 硬违规、4 条低风险判断项；Spec 轴 0 硬违规、2 条低风险观察。与本卡相关确认：`_metric` 收口无残留、分析模块间私有 import 恰剩 2 处（`_format_number` valuation→financial、`_caliber_text` growth→industry，归候选 05）；结构断言 `_imported_names` 只遍历 `Import`/`ImportFrom`，属性式私有访问与 `from . import` 相对形式可绕过（当前代码无此写法）；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单。Lead 全量验证（`853a26f`/代码 `69b4f3c`）：`init.sh check` 1294 passed、29 skipped（1145.76s）；`init.sh test` 1724 passed、58 skipped（1206.53s）；隔离 Vite 5179 + Chrome 投资子集 9 passed、18 deselected（19.71s）；`git diff --check` 通过。未修/未验证范围与细节见 `docs/QUALITY.md` 的“单股研究台账批次收尾：审查与全量验证”。
