# 03: 同句多科目金额绑定修复（缺陷②）

**What to build:** 金融小节为已跟踪财务指标（营业收入、归母净利润、经营活动产生的现金流量净额）收集金额时，采用经用户确认的保守其他科目规则：在“当前指标标签之后、某金额之前”的文本中出现与当前指标不同的已识别财务科目时，该金额不再绑定到当前指标；未识别科目维持现状绑定。其他科目为唯一常量的保守词表（至少覆盖成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金），当前指标名称本身不触发排除。结果：如“2025年度营业收入为1亿元，营业成本为6,000万元”不再报“同一期间存在不同数值”冲突（只有一期时记单期缺口）；两期营业收入都明确时正常复算增速并写公式；同一指标多期金额、范围表述、已跟踪三指标分隔与多句同期冲突行为不变；不产生虚假增速。新增回归（金融直接分析与会话入口；必要时补判断小节的直接分析断言），更新文档记录。只改金融小节金额绑定；不改词表判定、`_select_pair` 规则、`numeric_evidence` 或 `D-063` 文本。

**Blocked by:** [02 调用方迁移、私有引用收口与严格保真](02-consumer-migration.md)

**Status:** ready-for-agent

- [x] 在金融小节实现保守规则：其他科目词表为唯一常量；判定只看“当前指标标签之后、该金额之前”的文本；当前指标名称不触发排除；未识别科目保持原绑定；同一指标的多期金额（同句多次出现当前指标）与范围/同比表述（“从 1 亿元增长到 12,000 万元”）仍按现状解析；不改 `_select_pair`、词表判定与 `numeric_evidence`。
- [x] 回归覆盖：其他科目金额不再误报冲突；两期当前指标都明确时复算增速并写公式；单期当前指标加其他科目记单期缺口而非冲突；未识别科目维持保守绑定（用不属词表的科目语句钉住）；同指标多期/范围表述行为不变；多句同期冲突（两处“2025年度营业收入”）仍报冲突；不产生虚假增速；至少一条会话入口断言用户可见正文与结构化结果一致。
- [x] 既有全部单股研究测试与 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json`、`tests/fixtures/comparability_fidelity.json` 断言不变且全部通过；若既有断言确因原误报冲突而变化，须在 Comments 逐条说明且只涉及误报场景。
- [x] 更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录本次唯一行为变更、规则、测试命令与计数、未验证范围；定向测试与 `git diff --check` 通过；勾选验收项并在 Comments 记录；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成（卡 03）。唯一行为变更：`aika/financial_analysis.py` 新增唯一常量 `OTHER_SUBJECT_KEYWORDS`（保守词表：成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金）与 `_names_other_subject`；`_extract_values` 对每个候选金额只检查“当前已跟踪财务指标标签之后、该金额之前”（`window[:match.start()]`）的文本，命中词表即不绑定到当前指标，词表外的未识别科目维持原绑定。当前指标名称本身不触发排除：`window` 从标签 `end` 之后开始，标签内的“利润”“现金流”等不进入判定；同句再次出现当前指标、范围“从 A 增长到 B”守卫、已跟踪三指标分隔与多句同期冲突均维持既有 occurrence 边界与区间逻辑。未改 `_select_pair` 的冲突判定、`_compare`、`aika/period_amount.py`、`numeric_evidence`、`D-063` 文本、其它分析模块与 `D-072` 既有文本；`docs/project-tracking/DECISIONS.md` 未改。

TDD 红绿：先在 `tests/test_financial_analysis.py` 追加 27 条回归（18 条科目词汇参数化 + 9 条场景/会话入口），在未改代码上运行：18 条参数化科目用例 `18 failed`；场景/会话用例 `5 failed, 4 passed`（4 条为既有行为保持用例：未识别科目、同指标多期/范围、多句同期冲突、当前指标标签不排除自身）。实现后 27 条 `27 passed`，整文件 `47 passed in 64.22s`（既有 20 条未改且全部通过）。

回归覆盖：其他科目金额不再误报冲突（单期 `single` 单期缺口）；两期当前指标明确时复算 `20%` 并写公式；单期当前指标加其他科目记单期缺口而非冲突；词表外“其他收益”维持保守绑定（仍报同期冲突）；词表外不同期间成本（`2024年度营业成本` 出现在 `2025年度营业收入` 句中）不再产生旧代码会算出的 `66.67%` 虚假增速；同指标多期与范围表述（`从1亿元增长到12,000万元`）行为不变；两处“2025年度营业收入”仍报冲突；当前指标标签（含“利润”“现金流”）不排除自身金额；两条 `submit_stock_turn` 会话入口断言用户可见正文（`## 财务与确定性计算`）与 `result.financial_analysis`、诊断投影一致，成本金额不出现在正文、无冲突/虚假增速。既有单股研究测试与三个 fidelity fixture 的断言未改；既有固定语料中不存在由其他科目误报冲突导致的输出，因此没有因“原误报冲突”而需修改的既有断言（逐条说明项为空）。

文档：`docs/ARCHITECTURE.md` 新增卡 03 节（唯一行为变更、规则与边界、回归与验证），`docs/QUALITY.md` 新增卡 03 节（规则、TDD 红绿证据、命令与计数、未验证范围）。未新增测试模块，`tests/conftest.py` 与 `docs/project-tracking/init.sh` 无需改动。

定向测试（18 个文件，离线命令）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_financial_analysis.py tests/test_period_amount.py tests/test_comparability_fidelity.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_judgment_analysis.py tests/test_ai_business.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_framework_analysis.py tests/test_valuation_analysis.py tests/test_growth_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py
```

结果 `367 passed in 570.50s`（0:09:30）：`test_financial_analysis` 47（既有 20 + 新增 27）、`test_period_amount` 64、`test_comparability_fidelity` 5、`test_investment_fidelity` 1、`test_section_composition` 9、`test_judgment_analysis` 13、`test_ai_business` 24、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_growth_analysis` 14、`test_industry_analysis` 15、`test_market_analysis` 15；既有断言未改且全部通过；`--collect-only` 收集 367 项且分文件计数与运行一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。

未验证范围：按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行），`web/` 无改动未跑前端 lint/build；未连接真实数据源、真实模型或真实浏览器，未验证真实年报对“简称/其他科目”等复杂句式的表现；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍保留为后续独立工单。
