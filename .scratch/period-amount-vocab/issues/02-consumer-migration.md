# 02: 调用方迁移、私有引用收口与严格保真

**What to build:** 五个分析模块（金融、行业、行情、估值、成长）与 `ai_business`（共六个文件）改为消费词表 module：迁移并删除旧的期间、单位/币种/量级、Decimal、合并范围、行情日期与截止日私有实现/常量，`ai_business` 的卡片期间与年份可见性改用词表；分析模块间对期间、单位、行情日期辅助的 7 处私有引用归零；保留 `_format_number`、`_caliber_text`、`_metric` 3 处引用不变。迁移调用方**之前**先用现行代码捕获固定语料下各不可比分支的完整状态与原因句，写入 `tests/fixtures/comparability_fidelity.json` 与 `tests/test_comparability_fidelity.py`，迁移后逐字通过；既有全部单股分析、保真与组合测试断言不改、`investment_fidelity.json` 与 `section_composition.json` 不变；新增金融期间标签与 `numeric_evidence` 公式语法的兼容回归（不改 `numeric_evidence`）。各节文案、`result.<section>`、诊断、引用顺序与缺口措辞逐字不变。更新架构与质量记录。

**Blocked by:** [01 期间与金额词表模块与单元测试](01-period-amount-module.md)

**Status:** ready-for-agent

- [x] 迁移前（调用方仍为旧实现时）先捕获不可比分支保真基线：固定合成语料覆盖规格列出的金融（期间不同、币种不同、合并范围不同、外币首期、上期为零、上期为负、多句同期冲突）、行业（统计单位不同、发布机构不同、期间口径不同、统计口径变化、统计口径未标注、同期冲突、单期）、行情与估值（同日冲突、缺少日期、截止后排除、单期）分支，把完整比较结果/原因句/渲染片段写入 `tests/fixtures/comparability_fidelity.json`，新增只经公开 `analyze_*`/`render_*` 断言的 `tests/test_comparability_fidelity.py`；期望由改动前代码生成，不得由新实现自证；先确认基线在当前代码上通过。
- [x] 五个分析模块与 `ai_business`（共六个文件）全部改为消费词表：迁移并删除旧私有实现/常量且无兼容再导出；`ai_business` 卡片期间与可见性改走词表；金融、行业、行情、估值、成长保留各自领域提取、状态/文案、算术、渲染与行结构（行业 `period_key` 的 `{year, grain, label}`、金融 `prior/current` 公开字段、估值/行情行键不变）；`judgment_analysis`、`investment_framework`、`evidence_card`、`section_composition`、`numeric_evidence`、runner 不改。
- [x] 迁移后分析模块间不再存在期间、单位、行情日期辅助的私有 import；残留恰为 `_format_number`（valuation→financial）、`_caliber_text`（growth→industry）、`_metric`（judgment→growth）并逐项核对（grep/AST）。
- [x] 迁移后既有测试断言与两个既有 fidelity fixture 不改且全部通过；新增的可比性保真基线逐字通过；`tests/test_period_amount.py` 通过。
- [x] 新增一条金融期间标签兼容回归（加在 `tests/test_financial_analysis.py`）：由实际 `analyze_financials` 输出验证年度/季度/半年度/前三季度公式中的期间标签匹配 `numeric_evidence.PERIOD_CHANGE`，且不同年份同季度公式仍被 `period_change` 判支持；`numeric_evidence` 未改。
- [x] 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`；更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md`（词表职责与消费方、严格保真证据、残留 3 处引用与归属候选、缺陷①保留为后续独立工单、缺陷②尚未修复由卡 03 交付、测试命令与计数、未验证范围）；定向测试与 `git diff --check` 通过；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成（卡 02）。迁移：`ai_business` 的卡片期间/年份可见性改用 `card_period`/`period_visible`，删除 `PERIOD_YEAR`、`_period_from_card`、`_period_visible`；`financial_analysis` 改用 `parse_period`/`registered_period`/`unit_parts`/`unit_label`/`currency_label`/`scope_label`/`scope_near`/`finite_decimal`/`financial_comparability`/`period_sort_key`，`_compare` 改为调用词表判定并按原因码映射回原有状态与完整原因句，删除旧 `_period_from_text`、`_card_period`、`PERIOD`、`GRAIN_RANK`、`_unit_parts`、`_unit_label`、`_finite_decimal`、`_scope_near`、`SCOPE_TOKEN`、`SCOPE_LABELS`、`CURRENCY_*`、`MAGNITUDE_LABELS`（数字格式、公式组装、`_select_pair`、`_extract_values` 留在金融；“从 A 增长到 B”的两金额区间守卫保留本地年份标记判断，期间解析不复制）；`industry_analysis` 改用 `parse_industry_period`/`unit_parts`/`finite_decimal`/`leading_number`/`period_sort_key`/`industry_shared_comparability`，在发布机构检查后调用共享判定，保留 `_caliber_text`、统计口径、单期/冲突分组与方向文案，删除 `_period`、`_period_rank`、`_unit_family`、`_currency`、`_decimal`、`_leading_number`、`MONTH_PERIOD`、`GRAIN_RANK`/`GRAIN_KIND` 与单位族集合，`period_key` 仍为 `{year, grain, label}`；`market_analysis` 改用 `parse_dates`/`date_label`/`cutoff_date`/`finite_decimal`/`not_after_cutoff`，删除 `DATE_PATTERNS`、`_dates`、`_parse_date`、`_date_label`、`_cutoff_date`、`_decimal`，保留 `_sentences`、指数配对、排除计数与渲染；`valuation_analysis` 改用 `unit_parts`/`unit_label`/`finite_decimal`/`parse_dates`/`date_label`/`cutoff_date`/`not_after_cutoff`，删除 `MAGNITUDE_LABELS`，保留 `_format_number`（仍来自金融）、`MARKET_CAP` 与行结构/区间/缺口；`growth_analysis` 的 `_period_rank` 改走 `period_sort_key`，仍保留来自行业的 `_caliber_text`。全部旧私有实现/常量已删除且无兼容再导出；`judgment_analysis`、`investment_framework`、`evidence_card`、`section_composition`、`numeric_evidence`、`langgraph_runner` 未改。

私有引用核对：以 AST 遍历 `ai_business`、五个分析模块、`judgment_analysis`、`investment_framework` 的 `from aika.<module> import`，跨模块私有名恰为 `_format_number`（valuation→financial）、`_caliber_text`（growth→industry）、`_metric`（judgment→growth）3 处；原 7 处（industry→financial 1、growth→industry 1、valuation→financial 2、valuation→market 3）归零。grep 核对 `_period_from_text`、`_card_period`、`PERIOD_YEAR`、`_period_from_card`、`_period_visible`、`_unit_parts`、`_unit_label`、`_unit_family`、`_period_rank`、`_dates`、`_date_label`、`_cutoff_date`、`_finite_decimal`、`_decimal`、`_leading_number`、`_scope_near`、`GRAIN_RANK`、`GRAIN_KIND`、`MONTH_PERIOD`、`DATE_PATTERNS`、`SCOPE_TOKEN`、`SCOPE_LABELS`、`CURRENCY_*`、`MAGNITUDE_LABELS` 在 `aika/`、`tests/`、`scripts/` 无残留（`aika/period_amount.py` 除外）。

严格保真基线：迁移前在 `783b684`（调用方仍为旧实现）上新增 `tests/test_comparability_fidelity.py` 和一个只调用公开 `analyze_*`/`render_*` 的临时捕获脚本，生成 `tests/fixtures/comparability_fidelity.json`（金融 8 组、行业 8 组、行情 4 组、估值 4 组，共 24 组，每组保存完整结构化结果与渲染正文）；在旧代码上运行新测试 `5 passed in 0.05s`，确认基线由改动前代码生成且通过，随后才迁移调用方；迁移后同一测试逐字通过。语料覆盖工单所列全部分支：金融期间不同、币种不同、合并范围不同、外币首期、上期为零、上期为负、多句同期冲突（另加同年不同季度缺陷①现状）；行业统计单位不同、发布机构不同、期间口径不同、统计口径变化、统计口径未标注、同期冲突、单期（另加同长度季度缺陷①现状）；行情同日冲突、缺少日期、截止后排除、单期；估值同日冲突、缺少日期、截止后排除、单期财务输入可复算。既有 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json` 与既有测试断言未改且全部通过。

缺陷①保留：词表显式保留金融按期间标签（同年第一季度 vs 第三季度仍判 `period`）与行业按期间长度（同长度季度可比）；`tests/test_comparability_fidelity.py` 直接断言两侧现状。`tests/test_financial_analysis.py` 新增 `test_formula_period_labels_stay_recognized_by_numeric_evidence`，由实际 `analyze_financials` 输出断言年度/季度/半年度/前三季度公式标签匹配 `numeric_evidence.PERIOD_CHANGE`，且不同年份同季度公式仍被 `period_change` 判支持；`numeric_evidence` 未改。缺陷②（同句其他科目金额绑定）本卡未修，由卡 03 交付；不统一“不可比”文案、不改 D-064 判定、不做汇率换算。

登记与文档：`tests/conftest.py` 的 `TEST_CATEGORIES` 增加 `"test_comparability_fidelity.py": "offline"`；`docs/project-tracking/init.sh` 的 `directed_tests` 在 `tests/test_investment_fidelity.py` 后加入 `tests/test_comparability_fidelity.py`；更新 `docs/ARCHITECTURE.md`（词表职责、两个值、消费方、严格保真证据、残留 3 处引用与归属候选、缺陷①保留、缺陷②由卡 03 交付）与 `docs/QUALITY.md`（本批记录、保真基线、命令与计数、未验证范围）。

定向测试（18 个文件，离线命令）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_period_amount.py tests/test_comparability_fidelity.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_section_composition.py
```

结果 `340 passed in 541.31s`（0:09:01）：`test_period_amount` 64、`test_comparability_fidelity` 5、`test_investment_fidelity` 1、`test_ai_business` 24、`test_financial_analysis` 20（既有 19 + 新增 1）、`test_industry_analysis` 15、`test_market_analysis` 15、`test_growth_analysis` 14、`test_valuation_analysis` 15、`test_judgment_analysis` 13、`test_framework_analysis` 16、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_section_composition` 9；`-m offline --collect-only -q tests/test_comparability_fidelity.py` 收集 5 项；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过；既有测试断言未改。

未验证范围：按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行）；`web/` 无改动未跑前端 lint/build；未连接真实数据源、真实模型或真实浏览器，未验证真实年报/行业统计/行情句式与真实模型质量；缺陷①修复与缺陷②行为变更分别留给后续独立工单与卡 03。

2026-12-15 审查后更正：原文“六个分析模块（金融、行业、行情、估值、成长）”“六个模块与 `ai_business`”“六个分析模块”计数有误，实际消费 `period_amount` 的是五个分析模块（金融、行业、行情、估值、成长）与 `ai_business`（共六个文件）；已按实际代码更正 What to build、验收项与私有引用核对段，仅改表述，不改实现、测试与当时验证结果。

2026-12-15 批次收尾/审查复核：本卡迁移、私有引用收口与严格保真基线记录不变；审查修复 `d4b76ad` 已将消费方计数更正为“五个分析模块与 `ai_business`（共六个文件）”、“同句其他科目（营业成本）的不同期间金额”措辞（见上条）。复核（`6dc1bfd..9d99de8`）Standards 0 硬违规/2 判断项、Spec 0 硬违规/3 条低风险残余边界（均不阻塞）；未修项为 `DisclosureAmount` 技术债、非递归括注正则与残余边界、缺陷①后续独立工单。全量验证（`9d99de8`/代码 `d4b76ad`）：`init.sh check` 1273 passed/29 skipped、`init.sh test` 1703 passed/58 skipped，均退出 0；浏览器投资子集首轮 1 failed 后隔离复跑与两次整组 9 passed（时序抖动、非本批改动）；`git diff --check` 通过；未推送。细节见 `docs/QUALITY.md` 批次收尾节与 `docs/ARCHITECTURE.md` 审查复核补充。
