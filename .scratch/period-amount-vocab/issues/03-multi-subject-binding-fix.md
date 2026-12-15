# 03: 同句多科目金额绑定修复（缺陷②）

**What to build:** 金融小节为已跟踪财务指标（营业收入、归母净利润、经营活动产生的现金流量净额）收集金额时，采用经用户确认的保守其他科目规则：在“当前指标标签之后、某金额之前”的文本中出现与当前指标不同的已识别财务科目时，该金额不再绑定到当前指标；未识别科目维持现状绑定。其他科目为唯一常量的保守词表（至少覆盖成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金），当前指标名称本身不触发排除。当前指标自身的无数字限定/释义/别名括注（如“（以下简称净利润）”“（以下简称现金流）”“（扣除股份支付费用后）”“（不含营业成本）”）按当前指标自身限定处理，不触发排除；判定前仅忽略“不含阿拉伯数字（0-9）且含限定/别名标记（以下简称、简称、下称、即、扣除、剔除、去除、不含、不包含、含、包括、其中）”的括注，含数字括注（如“（其中营业成本为6,000万元）”）与无上述标记的括注不豁免、仍走保守判定。结果：如“2025年度营业收入为1亿元，营业成本为6,000万元”不再报“同一期间存在不同数值”冲突（只有一期时记单期缺口）；两期营业收入都明确时正常复算增速并写公式；三期间同指标各自明确时取最近两期、不静默改算旧期间；同一指标多期金额、范围表述、已跟踪三指标分隔与多句同期冲突行为不变；不产生虚假增速。误报冲突消失使原本由冲突触发的判断小节“证据不足”改为按 computed 信号判断，这是可接受且需记录并钉住的下游变化。新增回归（金融直接分析与会话入口；补判断小节的直接分析断言），更新文档记录。只改金融小节金额绑定；不改词表判定、`_select_pair` 规则、`numeric_evidence` 或 `D-063` 文本。

**Blocked by:** [02 调用方迁移、私有引用收口与严格保真](02-consumer-migration.md)

**Status:** ready-for-agent

- [x] 在金融小节实现保守规则：其他科目词表为唯一常量；判定只看“当前指标标签之后、该金额之前”的文本；当前指标名称不触发排除；未识别科目保持原绑定；同一指标的多期金额（同句多次出现当前指标）与范围/同比表述（“从 1 亿元增长到 12,000 万元”）仍按现状解析；不改 `_select_pair`、词表判定与 `numeric_evidence`。
- [x] 回归覆盖：其他科目金额不再误报冲突；两期当前指标都明确时复算增速并写公式；单期当前指标加其他科目记单期缺口而非冲突；未识别科目维持保守绑定（用不属词表的科目语句钉住）；同指标多期/范围表述行为不变；多句同期冲突（两处“2025年度营业收入”）仍报冲突；不产生虚假增速；至少一条会话入口断言用户可见正文与结构化结果一致。
- [x] 限定括注裁定（审查后修复）：当前指标自身的无数字限定/释义/别名括注（`（以下简称净利润）`、`（以下简称现金流）`、`（扣除股份支付费用后）`、`（不含营业成本）` 等）不触发其他科目排除，含数字括注（`（其中营业成本为6,000万元）`）与无标记无数字括注（`（营业成本）`）仍保守排除；单期简称保留、两期简称复算、三期间取最近两期不静默改算旧期间、现金流简称复算、`（扣除股份支付费用后）` 与 `（不含营业成本）` 两期/三期间回归齐备；判断小节下游变化（`revenue=conflict`/“证据不足” → `revenue=computed`/按信号判断、周期关系可比）由 `tests/test_judgment_analysis.py` 直接分析断言钉住并在 ticket、`QUALITY.md`、`ARCHITECTURE.md` 记录。
- [x] 既有全部单股研究测试与 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json`、`tests/fixtures/comparability_fidelity.json` 断言不变且全部通过；若既有断言确因原误报冲突而变化，须在 Comments 逐条说明且只涉及误报场景。
- [x] 更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录本次唯一行为变更、规则、测试命令与计数、未验证范围；定向测试与 `git diff --check` 通过；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成（卡 03）。唯一行为变更：`aika/financial_analysis.py` 新增唯一常量 `OTHER_SUBJECT_KEYWORDS`（保守词表：成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金）与 `_names_other_subject`；`_extract_values` 对每个候选金额只检查“当前已跟踪财务指标标签之后、该金额之前”（`window[:match.start()]`）的文本，命中词表即不绑定到当前指标，词表外的未识别科目维持原绑定。当前指标名称本身不触发排除：`window` 从标签 `end` 之后开始，标签内的“利润”“现金流”等不进入判定；同句再次出现当前指标、范围“从 A 增长到 B”守卫、已跟踪三指标分隔与多句同期冲突均维持既有 occurrence 边界与区间逻辑。未改 `_select_pair` 的冲突判定、`_compare`、`aika/period_amount.py`、`numeric_evidence`、`D-063` 文本与其它分析模块；`docs/project-tracking/DECISIONS.md` 当时未改（审查后修复修正 D-072 的消费方计数表述并补记限定括注裁定与下游变化，见下）。

TDD 红绿：先在 `tests/test_financial_analysis.py` 追加 27 条回归（18 条科目词汇参数化 + 9 条场景/会话入口），在未改代码上运行：18 条参数化科目用例 `18 failed`；场景/会话用例 `5 failed, 4 passed`（4 条为既有行为保持用例：未识别科目、同指标多期/范围、多句同期冲突、当前指标标签不排除自身）。实现后 27 条 `27 passed`，整文件 `47 passed in 64.22s`（既有 20 条未改且全部通过）。

回归覆盖：其他科目金额不再误报冲突（单期 `single` 单期缺口）；两期当前指标明确时复算 `20%` 并写公式；单期当前指标加其他科目记单期缺口而非冲突；词表外“其他收益”维持保守绑定（仍报同期冲突）；同句其他科目（营业成本）的不同期间金额（`2024年度营业成本` 出现在 `2025年度营业收入` 句中）不再产生旧代码会算出的 `66.67%` 虚假增速；同指标多期与范围表述（`从1亿元增长到12,000万元`）行为不变；两处“2025年度营业收入”仍报冲突；当前指标标签（含“利润”“现金流”）不排除自身金额；两条 `submit_stock_turn` 会话入口断言用户可见正文（`## 财务与确定性计算`）与 `result.financial_analysis`、诊断投影一致，成本金额不出现在正文、无冲突/虚假增速。既有单股研究测试与三个 fidelity fixture 的断言未改；既有固定语料中不存在由其他科目误报冲突导致的输出，因此没有因“原误报冲突”而需修改的既有断言（逐条说明项为空）。

文档：`docs/ARCHITECTURE.md` 新增卡 03 节（唯一行为变更、规则与边界、回归与验证），`docs/QUALITY.md` 新增卡 03 节（规则、TDD 红绿证据、命令与计数、未验证范围）。未新增测试模块，`tests/conftest.py` 与 `docs/project-tracking/init.sh` 无需改动。

定向测试（18 个文件，离线命令）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_financial_analysis.py tests/test_period_amount.py tests/test_comparability_fidelity.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_judgment_analysis.py tests/test_ai_business.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_framework_analysis.py tests/test_valuation_analysis.py tests/test_growth_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py
```

结果 `367 passed in 570.50s`（0:09:30）：`test_financial_analysis` 47（既有 20 + 新增 27）、`test_period_amount` 64、`test_comparability_fidelity` 5、`test_investment_fidelity` 1、`test_section_composition` 9、`test_judgment_analysis` 13、`test_ai_business` 24、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_growth_analysis` 14、`test_industry_analysis` 15、`test_market_analysis` 15；既有断言未改且全部通过；`--collect-only` 收集 367 项且分文件计数与运行一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。

未验证范围：按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行），`web/` 无改动未跑前端 lint/build；未连接真实数据源、真实模型或真实浏览器，未验证真实年报对“简称/其他科目”等复杂句式的表现；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍保留为后续独立工单。

2026-12-15 审查后修复（review-fix，Spec 硬违规）：审查发现卡 03 的保守其他科目规则在窗口 `window[:match.start()]` 内命中“利润/现金流/费用/成本”等词时，会把当前指标自身的简称/释义/限定括注误判为“其他科目”，导致应复算的增速丢失或改算旧期间：单期 `（以下简称净利润）` 由 `single` 变 `missing`；两期简称由 `computed 25%` 变 `single`（仅剩 2024 年度）；三期间（2023 年 8,000 万元、2024 年 1 亿元、2025 年 1.2 亿元）由 `computed 20%`（2024→2025）静默改为 `computed 25%`（2023→2024）；现金流简称、`（扣除股份支付费用后）` 与 `（不含营业成本）` 同类。按 lead 裁定修复：`aika/financial_analysis.py` 新增唯一常量 `QUALIFIER_PARENTHETICAL_MARKERS`（以下简称、简称、下称、即、扣除、剔除、去除、不含、不包含、含、包括、其中）与 `_without_qualifier_parentheticals`；`_names_other_subject` 判定前先从窗口文本忽略 `（...）`/`(...)` 中“不含阿拉伯数字（0-9）且含上述标记之一”的括注。`（不含营业成本）` 类限定括注按当前指标自身限定处理，不视为其他科目金额；含数字括注（如 `（其中营业成本为6,000万元）`）与无标记无数字括注（如 `（营业成本）`）不豁免、仍走保守判定。未改 `_select_pair`、`_compare`、`aika/period_amount.py`、`numeric_evidence`、`D-063` 文本、`judgment_analysis` 与其它分析模块。

TDD 红绿：先在 `tests/test_financial_analysis.py` 追加 20 条回归（14 条限定/别名括注标记参数化，含半角括号；6 条场景与边界），在修复前 HEAD（`6dc1bfd`）上运行 `18 failed, 2 passed`（2 条为含数字括注与无标记无数字括注的保守边界用例，按预期通过）；实现后 20 条 `20 passed`，整文件 `67 passed`（`in 68.00s`；既有 20 条与首轮 27 条未改且全部通过）。新增回归覆盖 reviewer 的 6 个复现例并固定恢复后的行为：单期净利润简称保留 `single 2025年度 5,000万元`；两期简称复算 `25%`；三期间取最近两期 `20%`（2024→2025）而不静默改算旧期间；现金流简称复算下降 `12.5%`；`（扣除股份支付费用后）` 复算 `25%`；`（不含营业成本）` 两期 `25%` 与三期间 `20%`；另钉住含数字括注 `（其中营业成本为6,000万元）` 位于金额前时仍保守排除（`missing`）与无标记 `（营业成本）` 仍保守排除。三个 fidelity fixture 期望与既有测试断言均未改。

下游判断小节行为变化（已记录、可接受）：缺陷②使原本由误报冲突触发的“证据不足”消失。`tests/test_judgment_analysis.py` 新增 `test_other_subject_cost_amounts_no_longer_leave_the_long_term_judgment_insufficient` 直接分析断言：对 `公司2024年度营业收入为1亿元，营业成本为6,000万元；2025年度营业收入为12,000万元，营业成本为7,000万元。`，修复前基线（`4d3eb79`）`revenue=conflict` → `long_term=insufficient_evidence`（`financial_conflict`）、周期关系 `indeterminate`；修复后 `revenue=computed 20%` → `long_term=judged/偏多/中`、依据含“营业收入同期方向增长”、周期关系 `aligned`（短期事件同为偏多）。`judgment_analysis` 未改代码；该变化已写入 `docs/QUALITY.md` 卡 03 节与 `docs/ARCHITECTURE.md` 卡 03 节。

文档计数与措辞更正：实际消费 `aika.period_amount` 的是五个分析模块与 `ai_business`（共六个文件：`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`valuation_analysis`、`growth_analysis`）；已把 `docs/ARCHITECTURE.md`、`docs/QUALITY.md`、`docs/project-tracking/DECISIONS.md` D-072、`.scratch/period-amount-vocab/spec.md`、`issues/02-consumer-migration.md` 中“六个分析模块与 ai_business”“六模块与 ai_business”等表述改为准确计数，并在 02 Comments 记更正说明。`2024年度营业成本` 的“成本”在 `OTHER_SUBJECT_KEYWORDS` 内，已把 `docs/ARCHITECTURE.md`、`docs/QUALITY.md` 与本文件中“词表外不同期间成本”改为“同句其他科目（营业成本）的不同期间金额”。D-072 同时补记限定括注裁定与下游变化，既有判定文本未重写；spec 第 4 节补记限定括注裁定；本文件 What to build 与验收项同步补记裁定。

定向测试（18 个文件，文件集合同首轮，顺序按 lead 指定）：结果 `388 passed in 575.12s`（0:09:35）：`test_financial_analysis` 67（既有 20 + 首轮 27 + 审查后修复 20）、`test_judgment_analysis` 14（既有 13 + 下游断言 1）、`test_period_amount` 64、`test_comparability_fidelity` 5、`test_investment_fidelity` 1、`test_section_composition` 9、`test_ai_business` 24、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_growth_analysis` 14、`test_industry_analysis` 15、`test_market_analysis` 15；既有断言未改且全部通过；`--collect-only` 收集 388 项且分文件计数一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。未跑全量 `init.sh test`/`init.sh check` 与浏览器（lead 在提交后统一重跑）；未连接真实数据源、真实模型或真实浏览器。

未修审查记录项：Standards 判断项“`DisclosureAmount` 仅测试使用/生产仍传行 dict”按审查记录保留为后续技术债，本轮未改 `aika/period_amount.py`。

2026-12-15 批次收尾/审查复核：上条审查后修复（`d4b76ad`）已解决 Spec 硬违规；修复后复核（`6dc1bfd..9d99de8`，工作树干净）Standards 0 硬违规/2 判断项（`DisclosureAmount` 仅测试构造/生产传行 dict；括注正则 `_PARENTHETICAL` 非递归）、Spec 0 硬违规/3 条低风险残余边界（均不阻塞：嵌套括注与未闭合括号、含数字限定括注内金额仍保守排除、`即`/`含` 子串标记与“其中/含营业成本”按限定处理；与 `783b684` 基线一致、无虚假增速，作为已接受保守性让渡）。全量验证（`9d99de8`/代码 `d4b76ad`，无并发负载）：`init.sh check` 1273 passed/29 skipped（1128.96s）、`init.sh test` 1703 passed/58 skipped（1213.32s），均退出 0、各 2 条既有 websockets 弃用告警；浏览器投资子集首轮 1 failed 后隔离复跑与两次整组 9 passed（17.28s/17.13s，判为 Vite/浏览器冷启动时序抖动、非本次改动，5179 已停）。修复前 `6dc1bfd` 首次 check 的 `test_research_query_reuse.py::test_timed_out_query_late_result_cannot_commit` 时序失败已隔离复跑 5/5 通过，修复后无并发重跑全绿，该次 check 后未运行 `init.sh test`。上条“未修审查记录项”保持有效；未修项为 `DisclosureAmount` 技术债、非递归括注正则与 3 条残余边界、缺陷①归后续独立工单。细节见 `docs/QUALITY.md` 批次收尾节与 `docs/ARCHITECTURE.md` 审查复核补充。
