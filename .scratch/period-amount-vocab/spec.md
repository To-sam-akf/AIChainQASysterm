# 期间与金额词表：单股确定性小节的披露期间/金额与可比性边界

2026-12-15 · 依据架构扫描候选 04（`/tmp/architecture-review-20261215-055427.html`）与 grilling 决定（Q1–Q7）。

## Problem Statement

单股研究的确定性小节反复回答两个基础问题：一段证据说的是哪个**披露期间**、**披露金额**是多少（原值、单位、币种、量级、合并范围），以及两期数值能否相比。这些能力目前散落在分析模块中，规则本身没有唯一住处：

- 期间解析有 5 份：`ai_business` 的卡片期间与年份可见性（`_period_from_card`、`_period_visible`、`PERIOD_YEAR`）、`financial_analysis` 的期间文本解析与注册期间（`_period_from_text`、`_card_period`、`PERIOD`、`GRAIN_RANK`）、`industry_analysis` 的月/季度期间与排序（`_period`、`_period_rank`、`MONTH_PERIOD`、`GRAIN_RANK`/`GRAIN_KIND`）、`market_analysis` 的行情日期（`_dates`、`_parse_date`、`_date_label`、`_cutoff_date`、`DATE_PATTERNS`）。
- 单位/币种拆法有 3 份：金融的元/万/亿与币种（`_unit_parts`、`_unit_label`、`CURRENCY_*`、`MAGNITUDE_LABELS`）、行业的单位族/币种（`_unit_family`、`_currency`、`MONEY_UNITS`/`PERCENT_UNITS`/`INDEX_UNITS`）、估值的量级映射（`_amount`、`_display_amount`、`MAGNITUDE_LABELS`）。
- Decimal 转换有 4 份：金融 `_finite_decimal`、行业 `_decimal` 与 `_leading_number`、行情 `_decimal`（以及各处内联 `Decimal(...)`）。
- “两个期间能否相比”这条核心规则（期间粒度、币种、单位量级、合并范围、截止日）用形状不同的 period key 在各模块重算：金融按期间标签（`grain` 相等），行业按期间长度（`grain kind` 相等）；合并范围、截止日与单位量级规则也各自实现。

结果是规则只能从实现里读出来，并且 `docs/QUALITY.md` 记录的两个已知用户可见缺陷没有唯一修复处：① 同年不同季度（如 2025 年第一季度 vs 第三季度，都是 3 个月）被按期间标签判“期间不同”，抑制本可比较的期间变化；② 同一句中其他科目金额（如“营业收入为 1 亿元，营业成本为 6,000 万元”）被绑定到前一个财务指标标签，记为“同一期间存在不同数值”的冲突。

## Solution

新增 `aika/period_amount.py`：一个 module 拥有“披露期间”与“披露金额”两个值，以及它们何时可比——期间解析、粒度/长度与排序；单位/币种/量级/合并范围拆分；数值转换；行情日期与截止日；金融跨期资格与行业方向的共享维度判定。五个分析模块与 `ai_business`（共六个文件；`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`valuation_analysis`、`growth_analysis`）改为消费该词表；各小节保留自己的领域提取（指标词表、金额/指标正则、发布机构/统计口径）、渲染与措辞，只问可比性结果。

经用户确认的范围与行为：

- **严格保真**：所有用户可见小节正文（含标题、条目、引用编号、来源、缺口与“不可比”措辞及顺序）、`result.<section>` 键值、诊断投影、引用顺序逐字不变；不统一各节“不可比”文案；不引入跨币种汇率换算；不改 D-064 的判定结果。
- **修复缺陷②**：同一句中当前财务指标标签之后出现其他已识别财务科目时，其后金额不再绑定到前一指标；未识别科目维持现状。用户可见变化仅限：不再把其他科目金额误报为当前指标的同期冲突；两期当前指标都明确时照常复算增速。
- **缺陷①本次不修**：词表显式保留金融按期间标签、行业按期间长度的现状语义，在 `D-072`/`QUALITY.md` 记为后续独立工单（修它需 `numeric_evidence` 识别季度粒度并改动共享核验层）；只加回归钉住金融小节期间标签可被现有公式语法识别，不改 `numeric_evidence`。
- **跨模块私有引用**：本次让“引期、引单位、引行情日期”的 7 处归零；保留 `_format_number`（valuation→financial）、`_caliber_text`（growth→industry）、`_metric`（judgment→growth）3 处并在 `QUALITY.md` 记录归属候选。

## User Stories

1. 作为维护者，我希望解析披露期间（年度、半年度、前三季度、季度、月度、卡片期间）只有一个命名入口，以便新增或修正期间口径时不必翻五个模块。
2. 作为维护者，我希望单位、币种、量级的拆分与显示标签只有一份实现，以便“亿元/万元/美元/港元”的口径只在词表里定义。
3. 作为维护者，我希望有限 Decimal 转换与行情日期/截止日解析归入同一词表，以便数值与日期解析不再各自复制。
4. 作为维护者，我希望“披露期间”是带年份、粒度、标签与先后次序的值，以便排序、同长度判断与期间标签比较都问同一个值。
5. 作为维护者，我希望“披露金额”携带原值、单位、币种、量级、合并范围与所属期，以便两期是否可比由金额值本身回答。
6. 作为维护者，我希望金融跨期资格（期间标签、币种、合并范围、首期人民币、上期为零/为负）与行业方向的共享维度（单位、币种、期间长度）由词表 module 判定，以便 D-063 与 D-064 的共享可比性规则只有一处实现；各 section 只把判定映射为现有状态与文案。
7. 作为维护者，我希望词表明确保留金融按期间标签、行业按期间长度的现状差异并注明已知债，以便修复缺陷①时只需改一处判定并配合共享核验层。
8. 作为维护者，我希望 `ai_business` 的卡片期间标签与年份可见性也消费词表，以便卡片期间读取只有一种规则、读卡仍走证据卡读取器。
9. 作为维护者，我希望迁移后分析模块之间不再有期间、单位、行情日期的私有引用，以便模块边界与扫描报告的清单一致；剩余 3 处引用有明确归属记录。
10. 作为复核人，我希望所有既有单股研究测试、`tests/fixtures/investment_fidelity.json` 与新增的可比性保真基线在迁移后逐字通过，以便确认搬迁没有改变用户可见内容。
11. 作为复核人，我希望有一份固定语料钉住各节不可比分支的完整原因措辞与状态（期间/币种/合并范围/外币/零/负上期；单位/发布机构/期间口径/统计口径/口径未标注/冲突/单期；行情日期与截止日等），以便严格保真不是靠人工目测。
12. 作为分析者，我希望同一句出现“营业收入为 1 亿元，营业成本为 6,000 万元”时不再被误报为同期冲突；两期营业收入都明确时正常输出增速与公式，以便用户可见的口径提示准确。
13. 作为复核人，我希望缺陷②修复保持保守：同一指标的多期金额、范围表述（“从 1 亿元增长到 12,000 万元”）、已跟踪的三大指标分隔与未识别科目维持原行为，不产生新的虚假增速或虚假绑定。
14. 作为分析者，我希望金融小节的期间标签继续被现有数值核验识别，以便缺陷①留作后续工单期间已有正文不被错误标记为无来源。
15. 作为复核人，我希望 `numeric_evidence`、`schema`、runner、codec、研究计划与审计规则闭包、`section_composition`、`evidence_card` 均未被本次改动，以便候选 03/05/06 的边界不被侵入。
16. 作为未来重构者，我希望 `D-072` 与 `GLOSSARY.md` 记录披露期间、披露金额、可比性的含义与本次边界，以便候选 03（研究 ledger）、05（渲染器核验 interface）、06（DTO 可选字段）沿用同一词汇。
17. 作为复核人，我希望 `ARCHITECTURE.md` 与 `QUALITY.md` 记录词表 module 的职责、保真证据、测试命令与计数、缺陷决策、残留引用与未验证范围，以便后来者知道哪些债已偿还、哪些仍保留。
18. 作为复核人，我希望新测试模块登记到测试风险分类与默认定向测试清单，以便它们进入默认离线门槛。

## Implementation Decisions

### 1. 词表 module 与公开接口

新增 `aika/period_amount.py`，以纯函数加两个冻结值实现（沿用 `ResearchScope` 的值对象先例），不引入类层次、缓存或状态对象；它**不读取证据卡正文/引用/来源归属**，卡片期间辅助只通过证据卡读取器的 `card_field` 读取声明字段，不重造读卡原语；它不持有 heading、不渲染小节、不调用 `analyze_*`、不感知 `result.*` 或诊断结构。接口包含：

- 值 **`DisclosurePeriod`**：年份、规范粒度（`annual`、`half`、`nine_months`、`quarter_1`..`quarter_4`、`month_1`..`month_12`，缺失时为空）、展示标签；提供粒度种类（quarter/half/nine_months/annual/month/空）与排序秩。排序秩按统一月份顺序（季度 3 个月、半年 6、前三季度 9、年度 12、月 n），与现状两份 `GRAIN_RANK` 的排序结果完全一致（现状金融表在相同粒度上的序关系与行业表相同）。
- 值 **`DisclosureAmount`**：原值文本/数值（Decimal）、单位、币种（CNY/USD/HKD/空）、量级（1/10,000/100,000,000）、基准值（Decimal）、所属期间与合并范围（`""`/`consolidated`/`parent`，默认空；由合并范围辅助从原文窗口读取后填入）。
- 值 **`ComparisonVerdict`**：状态与原因码；状态为 `comparable` / `not_comparable` / `zero_denominator`，原因码为 `""` 或下文的码。module 只返回判定与原因码，不返回完整用户句子。

**期间解析**（行为逐字保留，包括既有特殊语义）：

- 文本期间按“最后一个带 `年` 或 `Q[1-4]` 显式标记的年份+期间词”解析；裸年份（如“2024年营业收入”中的 `2024`）不构成期间（沿用现行为）；标签为 `YYYY年度`、`YYYY年上半年`、`YYYY年前三季度`、`YYYY年第一季度`..`第四季度`；`YYYYQn` 归为一季度..四季度。
- 行业口径的期间解析先尝试月期间（最后一个 `YYYY年M月`，标签 `YYYY年M月`、粒度 `month_M`），否则回退到上述文本期间。
- 卡片期间标签（`ai_business` 语义）：注册 `period` 字段原样优先；否则来源/标题字段中唯一确定年份时取该年份；否则正文最后一个年份；返回原始标签字符串（如 `2025` 或 `2025年度`），空时返回空串。
- 金融注册期间：仅当注册 `period` 字段是纯财年（`YYYY` 或 `YYYY年/年度`）时得到 `YYYY年度` 期间值，否则空。
- 期间可见性：期间标签中的年份必须出现在卡片的 `evidence`/`evidence_span`/`text`/`source` 字段之一（不含标题），保持既有“标题年份不破坏数值核验”的行为。
- 排序键：接受期间值或现有 `{year, grain, label}` 映射形态，返回 `(year, 月序秩)`，供行业观察排序与成长的需求指标排序使用；相同秩的稳定性与现状一致。

**单位/币种/量级/合并范围/数值**：

- 单位拆分返回币种、量级与单位族（`money`/`count`/`percent`/`index`）；金额单位集合沿用现状（元、万元、亿元、美元、万美元、亿美元、港元、万港元、亿港元）；百分比单位（`%`、`％`、`个百分点`）与指数单位（`点`）保持现状；其余为计数。
- 币种：美元→USD、港元→HKD、其余金额→CNY、非金额→空；量级：含“亿”→100,000,000、含“万”→10,000、否则 1。显示标签（`元/万元/亿元/美元/万美元/亿美元/港元/万港元/亿港元`）、币种中文标签（人民币/美元/港元）与合并范围标签（合并口径/母公司口径/未标注）由词表提供；各节现有文案用到的标签逐字不变（行业原因中仍使用原始币种代码，不强制改用中文标签）。
- 数值转换统一为“去除千分位逗号、仅接受有限 Decimal”的转换；另提供“取前导数字再转换”的辅助给行业景气分数守卫使用。既有调用点输入（无逗号/带逗号）下的结果必须与现状相同。
- 合并范围辅助保留现状的窗口（金额前 24 字符、后 16 字符）与“母公司/合并”关键字判定，返回 `parent`/`consolidated`/空。

**行情日期与截止日**：

- 日期解析保留现有中文日期与 `YYYY-MM-DD`/`YYYY/MM/DD` 形态，按文本出现位置排序，非法日期忽略；日期标签为 `YYYY年M月D日`。
- 截止日解析沿用 `aika.as_of.parse_cutoff` 的北京时间语义，返回日期或空；非法/空输入回退为空且不抛错。
- 提供“该日期是否不晚于截止日”（截止日为空视为不晚于）的判定；行情与估值各节保留各自的排除计数、缺口与措辞。

**可比性判定**：

- 金融跨期资格（D-063）：按现状顺序判定并短路：期间标签不相等（`grain` 不等）→ `period`；币种不同 → `currency`；两侧合并范围都已标注且不同 → `scope`；上期币种非人民币 → `foreign_currency`；上期基准值为零 → `zero_denominator`；上期为负 → `negative_prior`；否则 `comparable`。状态映射为 `not_comparable`（`period`/`currency`/`scope`/`foreign_currency`/`negative_prior`）、`zero_denominator`、`comparable`。此处的期间比较故意使用标签相等而非期间长度相等，以保留缺陷①的现状语义；行业侧继续使用期间长度。
- 行业方向共享维度（D-064 的期间/单位/币种部分）：按现状顺序判定并短路：单位（原始单位字符串）不同 → `unit`；币种不同 → `currency`；期间长度（粒度种类）不同 → `period`；否则 `comparable`。发布机构检查在调用该判定之前、统计口径检查在之后，均由行业模块完成并保持现有顺序与文案。
- module 不负责金融增速的算术/公式/数字格式（留在金融小节），也不负责行业的单期/冲突分组、统计口径、发布机构、方向判断（留在行业小节）；section 将原因码映射回现有状态与完整原因句。

### 2. 调用方与迁移边界

- **`ai_business`**：`_period_from_card`、`_period_visible`、`PERIOD_YEAR` 迁入词表；期间标签与可见性改为调用词表。AI 收入金额/占比正则、`_revenue_prose`、`_snippet`/`_share_window`/`_extract_share`、`RISK_TERMS` 等业务词表与渲染留在原处。`ai_business` 仍不读取其他分析模块的私有名。
- **`financial_analysis`**：`_period_from_text`、`_card_period`、`PERIOD`、`GRAIN_RANK`、`_unit_parts`、`_unit_label`、`_finite_decimal`、`_scope_near`、`SCOPE_TOKEN`、`CURRENCY_PREFIX`/`CURRENCY_LABELS`/`MAGNITUDE_LABELS` 的职责迁入词表；`AMOUNT`、`METRIC_DEFS`、`RANGE_CONNECTOR`、`GROWTH_CLAIM`、`PERCENT`、`_format_number`、`_format_percent`、`_display_value`、`_public_value`、`_select_pair`、`_extract_values`、`_compare` 的状态/文案/算术、`_metric_line`、`render_*`、`strip_*_claims` 留在金融小节。`_compare` 改为调用词表判定并按原因码保留现有状态与原因句；数字格式与公式组装仍在金融小节（`_format_number` 仍被估值引用，见第 4 节）。
- **`industry_analysis`**：`_period`、`_period_rank`、`_unit_family`、`_currency`、`_decimal`、`_leading_number`、`MONTH_PERIOD`、`GRAIN_RANK`/`GRAIN_KIND`、单位族集合迁入词表；`INDICATOR_DEFS`、`AMOUNT`、`_segments`、`_indicator_matches`、`_subject_token`、发布机构/统计口径辅助（含 `_caliber_text`）、`_observations` 的行结构与 `period_key` 的 `{year, grain, label}` 形状、`_compare` 的单期/冲突/发布机构/统计口径/方向判断与文案留在行业小节。行业 `_compare` 在发布机构检查后调用词表共享判定，再执行口径与方向判断。
- **`market_analysis`**：`_dates`、`_parse_date`、`_date_label`、`_cutoff_date`、`_decimal`、`DATE_PATTERNS` 迁入词表；`_sentences`（行情按字符区间切句）、指数配对、预测过滤、`_change`/`_signed`、行结构、排除计数与渲染留在行情小节；截止判断改用词表辅助。
- **`valuation_analysis`**：改用词表的单位拆分、Decimal、日期/标签/截止日与单位标签；`_format_number` 继续来自金融（保留引用）；`MARKET_CAP`、`_amount` 的行结构、`_market_observations`、`_select_market`、`_financial_entry`、`_display_amount` 的显示结果、区间与缺口逻辑留在估值小节。
- **`growth_analysis`**：`_period_rank` 改为词表排序键；`_caliber_text` 继续来自行业（保留引用）；其余不变。
- **`judgment_analysis`、`investment_framework`**：不改为消费词表（只消费前序分析结果）；`_metric` 仍为判断对成长的保留引用。
- **`evidence_card`、`section_composition`、`numeric_evidence`、`langgraph_runner`**：不改。
- 旧私有实现迁移后删除，**不保留兼容再导出或包装**。迁移后分析模块之间不再有对期间、单位、行情日期辅助的私有 import；剩余的 3 处私有引用必须是 `_format_number`（valuation→financial）、`_caliber_text`（growth→industry）、`_metric`（judgment→growth），并在 `QUALITY.md` 记录归属候选 05/03/后续。
- 各 `analyze_*` 参数、调用顺序、返回的 `result.<section>` 键值、`section_title`、诊断投影均不变；module 不读写这些结构。

### 3. 严格保真边界

固定语料与既有会话入口下，以下内容逐字不变：

- 八节渲染正文（标题、条目、引用编号、来源、缺口、不可比原因句与顺序）、组合后回答与追加顺序；
- `result.<section>` 键与值（含行业 `period_key` 的映射形状、金融 `prior/current` 公开字段、估值/行情行键、`gaps`、`citation_ids` 等）与 `result.diagnostics` 投影；
- 同步/流式会话回答、GET、任务研究快照与 Markdown/JSON 导出共用的正文；
- 全部既有测试断言与 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json` 不变。

除第 4 节经确认的缺陷②修复外，不改变任何用户可见内容、API、结构化结果或判定结果；不统一文案、不新增字段、不改 D-064 的发布机构/统计口径/方向判定。

### 4. 缺陷②修复（经确认的唯一行为变更）

- 规则：金融小节为某个已跟踪财务指标（营业收入、归母净利润、经营活动产生的现金流量净额）收集金额时，若在“当前指标标签之后、某金额之前”的文本中出现其他已识别财务科目（与当前指标不同的科目词），则该金额不绑定到当前指标；未识别科目维持现状绑定。当前指标自身的多期金额（同一句内多次出现当前指标、范围/同比表述、“从 A 增长到 B”的两个金额）继续绑定，行为不变。
- 当前指标自身的无数字限定/释义/别名括注（如“（以下简称净利润）”“（以下简称现金流）”“（扣除股份支付费用后）”“（不含营业成本）”）按当前指标自身限定处理，不视作其他科目金额、不触发排除；判定前忽略的括注须同时满足“不含数字（0-9）”且含限定/别名标记（以下简称、简称、下称、即、扣除、剔除、去除、不含、不包含、含、包括、其中）。含数字括注（如“（其中营业成本为6,000万元）”）与无上述标记的括注不豁免，仍按保守规则判定。
- 其他科目词表为保守的常见财务报表科目关键词（至少覆盖：成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金），在金融小节内有唯一常量；上下文里出现当前指标名称不触发排除（例如“归属于上市公司股东的净利润”“经营活动产生的现金流量净额”本身）。
- 预期效果示例：`2025年度营业收入为1亿元，营业成本为6,000万元` 不再报“同一期间存在不同数值”冲突（只有一期时记为单期缺口）；两期营业收入都明确时正常复算增速并写公式；`营业收入从1亿元增长到12,000万元` 仍不产生增速。
- 只改金融小节的金额绑定；不改词表判定、不放松同指标多期/范围处理、不改 `_select_pair` 的冲突判定规则、不改 `numeric_evidence`。既有 `FINANCE_CONFLICT` 类多句同期冲突（如两处“2025年度营业收入”）仍按现状报冲突。
- 该行为变更记录在 `D-072`、`QUALITY.md` 与（如涉及）金融小节的架构记录；`D-063` 的既有判定文本不重写，`D-072` 说明本次是对其“口径冲突提示”的修正。

### 5. 缺陷①与期间口径（本次保留的已知债）

- 金融跨期资格保留“期间标签（grain）不相等即不可比”，行业方向保留“期间长度（粒度种类）不相等即不可比”；回归覆盖“2025 年第一季度 vs 2025 年第三季度在金融侧仍判期间不同、在行业侧同长度可比”的现状，并在 `D-072`/`QUALITY.md` 记录为后续独立工单（需 `numeric_evidence` 的季度粒度、公式对齐与共享核验层改动，且需重新确认同年不同季度的“同期变化”口径）。
- 新增一条兼容回归：金融小节渲染出的期间标签（年度、季度、半年度、前三季度等）能被 `numeric_evidence` 现有公式期间语法识别；对不同年份的同季度公式，`period_change` 仍判支持。只加测试，不改 `numeric_evidence`；不把共享核验层纳入本次改动。

### 6. 文档、切分与交付

- 规划阶段新增：`D-072`（词表边界、两个值与可比性归属、严格保真、缺陷②修复与缺陷①保留、残留引用）；`GLOSSARY.md` 的“披露期间”“披露金额”“可比性”；本功能 `README.md`、`spec.md` 与 `issues/`；更新计划视图由 lead 负责。
- 实现工单更新 `docs/ARCHITECTURE.md`（词表职责、两个值、消费方、保真证据、残留引用、缺陷决策）与 `docs/QUALITY.md`（本批行为、保真证据、测试命令与计数、未验证范围、已知债与归属）。
- 分三张串行任务卡，每张卡全新上下文实现、结束前工作树干净并提交：
  - **卡 01（词表 module 与单元测试）**：新增 `aika/period_amount.py` 与 `tests/test_period_amount.py`；登记新测试模块；不迁移任何调用方，旧私有实现保留，既有行为不变。
  - **卡 02（调用方迁移、私有引用收口与严格保真）**：五个分析模块与 `ai_business`（共六个文件）改用词表并删除旧实现；7 处跨模块私有引用归零；迁移前从现行代码捕获不可比分支的可比性保真基线（新增 fixture/测试），迁移后逐字通过；既有测试与既有 fidelity fixture 断言不改；新增“期间标签可被数值核验公式语法识别”的金融回归；更新架构/质量记录。阻塞于卡 01。
  - **卡 03（缺陷②：同句多科目金额绑定修复）**：在迁移后的金融小节实现保守的其他科目规则与回归（不再误报冲突、两期可复算、单期不报冲突、未识别科目维持现状、同句多期/范围行为不变、不产生虚假增速）；更新文档记录。阻塞于卡 02。既有 fidelity fixture 不变；如该修复使某些会话级预期变化，必须只涉及原本由误报冲突导致的输出，并在 Comments 说明。
- 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。
- 批次收尾统一做双轴 code-review（固定点为规划提交）、`init.sh check` 与 `init.sh test`；不推送、不改写历史。

## Testing Decisions

- 测试只通过公开 interface 断言外部可观察行为：词表 module 的公开函数/值、`analyze_*`、`render_*`、`strip_*_claims`、会话入口、数值核验公开入口；不 import 新私有名，不互相 import 测试模块工具（公共辅助放 `tests/support/`）。
- 新测试模块：
  - `tests/test_period_amount.py`：词表单测（公开值/解析/判定），覆盖期间解析的全部粒度、标签与既有特殊语义（裸年份不解析、最后匹配优先、Qn、月期间优先与回退、卡片期间与可见性、注册期间仅纯财年、排序与稳定并列）；单位/币种/量级/单位族/标签矩阵；Decimal 转换（千分位、有限性、非法值、前导数字）；合并范围窗口与优先级；日期解析/排序/非法日期、日期标签、截止日解析与“不晚于截止日”；金融判定各原因码、优先级与现状期间标签语义；行业共享判定各原因码、优先级与期间长度语义。
  - `tests/test_comparability_fidelity.py` + `tests/fixtures/comparability_fidelity.json`：固定合成语料下，迁移前从现行 `analyze_*`/`render_*` 捕获的不可比分支基线（至少：金融期间不同、币种不同、合并范围不同、外币首期、上期为零、上期为负、多句同期冲突；行业统计单位不同、发布机构不同、期间口径不同、统计口径变化、统计口径未标注、同期冲突、单期；行情/估值的同日冲突、缺少日期、截止后排除、单期），断言关键比较字典与完整原因句/渲染片段逐字一致。期望由改动前代码生成，不由新实现自证。
  - 缺陷②回归加在 `tests/test_financial_analysis.py`（必要时补 `tests/test_judgment_analysis.py` 的直接分析断言）：其他科目不再误报冲突、两期可复算、单期不误报冲突、未识别科目维持保守绑定、同指标多期/范围行为不变、无虚假增速。
  - 缺陷①的兼容回归单独加在 `tests/test_financial_analysis.py`：由实际 `analyze_financials` 输出验证年度/季度/半年度/前三季度公式中的期间标签匹配 `numeric_evidence.PERIOD_CHANGE`，且不同年份同季度公式仍被 `period_change` 判支持；不改 `numeric_evidence`。
- 既有测试与 fixture 作为保真 seam：`tests/test_ai_business.py`、`test_financial_analysis.py`、`test_industry_analysis.py`、`test_market_analysis.py`、`test_growth_analysis.py`、`test_valuation_analysis.py`、`test_judgment_analysis.py`、`test_framework_analysis.py`、`test_investment_fidelity.py`、`test_section_composition.py`、`test_evidence_card.py` 断言不改、全部通过；`tests/fixtures/investment_fidelity.json` 与 `tests/fixtures/section_composition.json` 不改。
- 直接分析分支矩阵优先用本地合成卡片与 `analyze_*`（先例：`test_industry_analysis.py` 的 `_industry_card`、`test_financial_analysis.py` 的直接分析用例）；用户可见/会话入口复用 `tests/support/investment.py` 的 `build_stock_session`/`submit_stock_turn`。
- 定向测试命令沿用既有离线环境变量与卡片清单（在现有单股分析定向命令中加入新测试模块），`git diff --check` 通过；按批次约定单卡不跑全量 `init.sh test`，批次收尾统一执行 `init.sh check`/`init.sh test`。
- 全程离线假模型、合成语料；不连接真实模型、数据库或外部数据源，不改 Web/浏览器用例。

## Out of Scope

- 架构扫描的其它候选：03 研究 ledger 与统一 analyze 调用/诊断投影、05 渲染器核验 interface、06 DTO 可选字段自声明；已完成的 01/02 不重开。
- 缺陷①的修复与 `numeric_evidence` 的季度粒度/共享核验层修改；同年不同季度的“同期变化”口径变更。
- 统一各节“不可比”文案、改变既有原因句/状态/缺口措辞，或改变 D-064 的发布机构/统计口径/方向判定。
- 跨币种汇率换算、新币种、新指标/财务科目、新小节、新 DTO 字段、schema/runner/codec/研究计划/审计规则闭包/发布合同改动。
- `_format_number`、`_caliber_text`、`_metric` 的迁移（保留并记录）；`strip_*_claims` 循环与 heading/组合逻辑；`section_composition`、`evidence_card` 文本原语与读卡行为；`market._sentences`、`industry._segments` 等领域切分。
- 真实数据源、真实模型、真实浏览器验收；Web 前端与 UI 改动。

## Further Notes

- 扫描基线 `bf88bc6`；本次规划固定点 `5f73434`（D-071 批次收尾）；扫描报告 `/tmp/architecture-review-20261215-055427.html`（候选 04，建议次序 02 → 01 → 04 → 03 → 05，06 随时）。
- 结构证据（规划基线）：跨模块私有引用 10 处，候选 04 覆盖 7 处（`industry→financial` 1、`growth→industry` 1、`valuation→financial` 2、`valuation→market` 3）；保留 3 处（`valuation→financial` 的 `_format_number`、`growth→industry` 的 `_caliber_text`、`judgment→growth` 的 `_metric`）。`ai_business` 已无跨模块私有引用；读卡文本原语在 `evidence_card`，本次不重复造。
- 规划阶段新增 `D-072` 与 `GLOSSARY.md` 的“披露期间”“披露金额”“可比性”；`D-062`–`D-071` 不重开；不推送、不改写历史。
- 待后续候选处理：候选 03 吸收 `_metric`/诊断投影；候选 05 处理渲染核验 interface（可含 `_format_number`/`_caliber_text` 等格式/行词汇）；缺陷①作为独立工单排在候选 04 之后。
