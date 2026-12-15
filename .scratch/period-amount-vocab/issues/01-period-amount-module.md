# 01: 期间与金额词表模块与单元测试

**What to build:** 新增 `aika/period_amount.py`，以两个冻结值（披露期间、披露金额）与纯函数拥有单股确定性小节共用的期间/金额词表：期间解析（金融文本期间、行业月期间优先、卡片期间标签、注册纯财年、年份可见性）、期间粒度/长度/标签/排序；单位/币种/量级/单位族拆分与显示标签；合并范围窗口读取；统一有限 Decimal 转换与前导数字；行情日期解析/标签/截止日与“不晚于截止日”判定；金融跨期资格判定与行业方向共享维度判定（返回状态与原因码，不返回用户句子）。行为逐字保留现状语义（裸年份不解析、最后匹配优先、卡片标题年份不计入可见性、金融按期间标签、行业按期间长度）。本卡不迁移任何调用方、不删除旧私有实现、不改既有测试与 fixture；新增 `tests/test_period_amount.py` 只经公开接口覆盖规格 Testing Decisions 的词表行为并先红后绿，登记到测试分类与默认定向清单。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] 按规格第 1 节新增 `aika/period_amount.py`：两个冻结值（披露期间、披露金额）与 `ComparisonVerdict`；纯函数接口覆盖期间解析/标签/可见性/排序、单位/币种/量级/单位族/标签、合并范围、Decimal/前导数字、日期/截止日/不晚于截止日、金融跨期资格与行业共享维度判定；不读证据卡正文/引用/归属、不持有 heading、不渲染小节、不感知 `result.*` 或诊断结构；卡片期间辅助只经证据卡读取器的 `card_field` 读取声明字段。
- [x] 金融判定按规格顺序与原因码短路（`period`→`currency`→`scope`→`foreign_currency`→`zero_denominator`→`negative_prior`→`comparable`），期间比较故意按标签相等（保留缺陷①现状语义：2025 年第一季度 vs 2025 年第三季度仍判 `period`）；行业共享判定按 `unit`→`currency`→`period`（期间长度）短路，同长度不同季度可比；module 不返回完整用户句子。
- [x] 新增 `tests/test_period_amount.py`，只 import 公开接口、不 import 私有名、不互相 import 测试工具；覆盖规格 Testing Decisions 所列全部公开行为与特殊语义（含单位/币种/量级矩阵、非法日期与空截止日、排序稳定并列、两类判定的优先级与并列场景），实现前先运行见红、实现后转绿。
- [x] 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。
- [x] 未迁移调用方、未删除任何旧私有实现或常量、未改既有测试与 fidelity fixture；定向测试通过、`git diff --check` 通过；勾选验收项并在 Comments 记录行为、命令、测试计数与未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。新增 `aika/period_amount.py`：以两个冻结值 `DisclosurePeriod`（年份、规范粒度、展示标签；`kind`/`rank`/`sort_key`）、`DisclosureAmount`（原值文本与 Decimal 数值、单位、币种、量级、基准值、所属期间、合并范围；scope 由调用方经 `scope_near` 填入）与 `ComparisonVerdict`（`status`/`reason_code`）拥有词表。纯函数接口：`parse_period`、`parse_industry_period`、`card_period`、`registered_period`、`period_visible`、`period_sort_key`；`unit_parts`、`unit_label`、`currency_label`、`scope_label`、`scope_near`、`finite_decimal`、`leading_number`；`parse_dates`、`date_label`、`cutoff_date`、`not_after_cutoff`；`financial_comparability`、`industry_shared_comparability`。判定只返回状态与原因码，不返回用户句子、不做算术/公式/渲染；卡片期间与可见性只经 `aika.evidence_card.card_field` 读取声明字段；不持有 heading、不感知 `result.*`/诊断、不读引用/归属。`financial_comparability` 按 `period`→`currency`→`scope`→`foreign_currency`→`zero_denominator`→`negative_prior`→`comparable` 短路，期间比较按 grain 标签（2025 年第一季度 vs 第三季度仍 `period`）；`industry_shared_comparability` 按 `unit`→`currency`→`period`（grain 种类）短路，同长度不同季度可比；发布机构、统计口径、方向判断与全部文案留在各小节。为卡 02 迁移兼容，期间排序键接受 `DisclosurePeriod` 或 `{year, grain, label}` 映射，两类判定接受冻结值或现有行映射形态。逐字保留既有特殊语义：裸年份与单独 `YYYY年` 不解析（后者与旧实现一致）、最后显式匹配优先、`YYYYQn`、行业月期间优先并回退、卡片 period 原样优先/来源唯一年份/正文最后年份、注册期间仅纯财年、标题年份不计入可见性、非法日期忽略、空截止日与北京时间换算、24/16 字符合并范围窗口及最早关键字优先、排序稳定并列。未迁移调用方、未删除旧私有实现/常量、未改既有测试与 fidelity fixture（`_format_number`、`_caliber_text`、`_metric` 原样保留）。

测试与先红后绿：新增 `tests/test_period_amount.py`（64 条，只 import 公开接口与值，不 import 私有名、不互相 import 测试工具）。实现前运行离线新测试在 collection 阶段得到 `ModuleNotFoundError: No module named 'aika.period_amount'`；实现后 `64 passed in 0.07s`。覆盖：三值冻结与默认值、`DisclosurePeriod` 粒度种类/秩/排序键；金融文本期间全粒度与标签、裸年份/`YYYY年`/`YYYY年Qn` 拒绝、最后匹配；行业月期间优先/回退/非法月；卡片期间优先级与标题年份；注册期间纯财年；可见性字段与标题排除；排序键映射/值一致、月序秩并列与升降序稳定；九种金额单位/百分比/指数/计数（含万/亿计数）单位拆分矩阵；单位/币种/合并范围标签；合并范围 24/16 窗口边界与最早关键字；千分位、有限性、非法值与负号前导数字；中文/ISO/斜杠日期、乱序与非法日期、日期标签；北京时间截止日与空/非法回退、不晚于截止日边界；金融全部原因码/优先级/标签语义/行映射；行业 `unit`/`currency`/`period` 优先级/期间长度语义/行映射且忽略发布机构与统计口径。

登记与验证：`tests/conftest.py` 的 `TEST_CATEGORIES` 增加 `"test_period_amount.py": "offline"`；`docs/project-tracking/init.sh` 的 `directed_tests` 在 `test_ai_business.py` 后加入 `tests/test_period_amount.py`。离线定向命令：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_period_amount.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_evidence_card.py tests/test_stock_entry.py
```

结果 `220 passed in 427.31s`（含新测试 64 passed）；`-m offline --collect-only tests/test_period_amount.py` 收集 64 项；`bash -n docs/project-tracking/init.sh` 与 `git diff --check` 通过；既有测试断言与 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json` 未改。另以未提交的临时只读脚本核对新旧实现（不进入门槛）：旧 `_period_from_text`/`_period` 在人工语料 + 5000 个随机组合串上一致；旧 `_period_from_card`/`_period_visible`/`_card_period` 在卡片/正文语料上一致；旧 `_unit_parts`/`_unit_family`/`_currency`/`_scope_near`/`_decimal`/`_finite_decimal`（无逗号输入）/`_leading_number`/`_dates`/`_date_label`/`_cutoff_date` 一致；`financial_comparability` 与旧 `_compare` 的 176,400 组行组合一致，`industry_shared_comparability` 与旧 `_compare`（同发布机构、同口径）的 28,224 组组合一致；金融期间排序与旧 `GRAIN_RANK` 在 5,000 组随机集合上顺序一致。这些脚本仅作核对，未提交；本卡提交的 seam 为 `tests/test_period_amount.py`，卡 02 另交付 `tests/test_comparability_fidelity.py`。

未验证范围：本卡按要求不迁移调用方，新 module 尚未被 `analyze_*`/`render_*`/会话入口消费，端到端行为与 `result.<section>`/诊断/文案保真由卡 02 迁移与保真基线覆盖；未改 `numeric_evidence`，期间标签兼容回归留在卡 02；缺陷①、缺陷②均未修（分别为后续独立工单与卡 03）；未更新 `docs/ARCHITECTURE.md`/`docs/QUALITY.md`（卡 02）；按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器用例；未连接真实模型、数据库或外部数据源。

2026-12-15 批次收尾/审查复核：本批三张工单已完成双轴审查、审查修复（`d4b76ad`，仅涉及 `aika/financial_analysis.py`、测试与文档，未改本卡 `aika/period_amount.py`）、复核（`6dc1bfd..9d99de8`）与全量验证（`9d99de8`/代码 `d4b76ad`，无并发负载）。复核结论：Standards 0 硬违规/2 判断项、Spec 0 硬违规/3 条低风险残余边界（均不阻塞）；未修项为 `DisclosureAmount` 仅测试构造/生产传行 dict、非递归括注正则与 3 条残余边界、缺陷①归后续独立工单（本卡原记录与未验证范围不变）。全量：`init.sh check` 1273 passed/29 skipped（1128.96s），`init.sh test` 1703 passed/58 skipped（1213.32s），均退出 0；浏览器投资子集首轮 1 failed 后隔离复跑与两次整组 9 passed（17.28s/17.13s，判为 Vite/浏览器冷启动时序抖动、非本次改动）；`git diff --check` 通过；未推送、未连接真实模型/数据库/外部数据源。细节与失败重跑说明见 `docs/QUALITY.md` 的“期间与金额词表批次收尾：审查、修复、复核与全量验证”节与 `docs/ARCHITECTURE.md` 审查复核补充。
