# 研究行词表：把核验验收形状写进渲染 interface

2026-12-15 · 依据架构扫描候选 05（`/tmp/architecture-review-20261215-055427.html`）与 grilling 决定（Q1–Q8，全部按推荐项）。

## Problem Statement

单股研究的八个确定性小节各自把分析结果手写成 Markdown 行：带引用的事实行、可复算的公式行、缺口行、方法/边界说明行、内联依据项与观察值文本，全部由各 `render_*_section` 用局部 `f-string` 拼出。它们必须同时满足一组没有写在任何地方、只存在于 8 个手抄 `verifiable_and_publishable` 兼容测试与 D-065/D-068 散文里的验收口径：

- 引用必须写成 `[E#]` 且只引用证据包中存在的编号，来源以现有 `（来源：…）` 形式附后；
- 财务跨期计算必须把 `公式：` 与可被 `numeric_evidence.period_change` 识别的“（本期 − 上期）÷ 上期 = 增速”形状放在同一行，方向与百分比才被支撑；
- 估值区间必须把 `示例方法`、`复算` 与可被 `numeric_evidence.valuation_range` 识别的“下界/上界 <期间> <原值> × <倍数> 倍 → <结果>”形状放在同一行；
- 小节作者手写的说明/缺口/派生行不能出现百分比或“风险”等风险触发词，否则会在没有对应证据时触发数值或风险硬核验；来自证据原文的引用事实则可以合法包含这些词；
- 8 个测试各自用不同语料重复“渲染 → 核验 → `claims_safe`”，是这条 interface 唯一成文的住址。

同时，八节分析模块之间还残留 2 处跨模块私有引用：`_format_number`（valuation→financial）与 `_caliber_text`（growth→industry）。它们不是核验规则，而是被结果串与渲染共用的显示格式函数；D-072/D-073 已把这两处归给候选 05。八节正文、`result.<section>`、诊断、引用顺序与缺口措辞自 D-062～D-073 起被冻结，并有四份固定语料 fixture 逐字钉住，因此本次是保持用户可见内容不变的渲染侧重构。

## Solution

新增纯呈现词表模块 `aika/research_rows.py`，让“核验能过的行形状”第一次成为可复用、可测试的代码：

- 它拥有五类研究行的构造：**事实行**、**计算行**、**推断/条件行**、**缺口行**、**说明/边界行**；拥有内联依据项、观察值文本、引用/来源尾与 `[E#]` 引用格式；拥有财务期间变化与估值区间的**声明式可复算行**形状；拥有说明/缺口/派生行不得手写百分比与风险触发词的约束；并承载从既有模块迁出的两个纯格式函数 `format_number` 与 `caliber_text`。
- 八节 `render_*_section` 的**所有证据/结果/推断/缺口/说明型行**改由该模块构造；标题、前言、`###` 子标题、分组标签、框架规则/情景外壳、空行与顺序仍由小节自己排布。`render_*_section(analysis)` 公开签名不变，渲染正文逐字不变。
- 核验规则本身一字不改：`aika/agents/verification.py`、`aika/research_publication.py`、`aika/numeric_evidence.py` 不动；核验容忍度在渲染侧 `research_rows` 与契约测试里编码。`strip_*_claims` 仍在各节，`aika/section_composition.py` 与 runner 不动。
- 8 个手抄兼容测试收成 **1 个契约测试**：用既有 `tests/fixtures/investment_fidelity.json` 固定语料一次构建研究台账，遍历八节断言 `verification["status"] == "pass"` 且 `claims_safe` 为真；仅保留确有独立语义的 **judgment 无风险证据**边界用例。四份 fidelity fixture 与既有断言不改。
- `format_number`/`caliber_text` 迁入 `research_rows` 作为公开纯函数，`financial_analysis`/`industry_analysis`/`valuation_analysis`/`growth_analysis` 改为从该模块导入，不保留旧私有别名或再导出；八节分析模块间跨模块私有 import 归零。

## User Stories

1. 作为维护者，我希望八节渲染器在构造证据事实、计算结果、推断、缺口与说明行时使用同一个研究行词表，以便新增或修改小节时不必反推核验规则、也不必再手抄 Markdown。
2. 作为维护者，我希望引用尾 `[E#]`、来源尾 `（来源：…）` 与内联依据项的格式只在一个模块里生成，以便所有小节引用格式一致且引用编号始终可被核验识别。
3. 作为维护者，我希望财务跨期变化与估值区间这两种“声明式可复算行”由专门构造函数生成其固定形状，以便公式、期间、操作数、结果与引用始终同行并持续被 `numeric_evidence` 识别。
4. 作为维护者，我希望作者手写的说明/缺口/通用派生行在构造时就被拒绝百分比与风险触发词，以便 D-065/D-068 的“不写百分比、回避风险字面”从散文变成代码约束。
5. 作为维护者，我希望来自证据原文的事实行与引用型推断/条件行仍可合法包含百分比与风险字面（例如引用的竞争风险披露），以便约束不会误伤被引用的事实。
6. 作为维护者，我希望缺口行可以携带既有允许的期间、条数或指标名，而不被简单禁止所有数字，以便现有缺口文案与保真基线不被破坏。
7. 作为维护者，我希望 `format_number` 与 `caliber_text` 成为 `research_rows` 的公开纯格式函数，并让金融、行业、估值、成长四个分析模块从它导入，以便两处跨模块私有引用收口且格式词表只有一个住处。
8. 作为维护者，我希望八节分析模块之间不再有任何跨模块私有 import，并希望公开跨模块引用（`RISK_TERMS`、`metric_entry`）保持不变，以便 D-072/D-073 记在候选 05 的残留债清零且不扩大公开面。
9. 作为维护者，我希望 `research_rows` 只依赖标准库、不导入任何 `aika` 模块，以便它保持为可被分析结果与渲染共同消费的纯呈现词表，不形成循环或层级倒置。
10. 作为维护者，我希望 `research_rows` 不持有小节标题、前言、分组、框架规则/情景外壳，以便 D-071 的 heading 归属与各节结构编排不被移动。
11. 作为维护者，我希望 `research_rows` 不读证据卡、不跑分析、不负责组合、核验、发布、结果/诊断投影或模型草稿清理，以便候选 01/02/03/04 的边界不被越过。
12. 作为复核人，我希望八节渲染正文（标题、条目、引用编号、来源、缺口、不可比原因句与顺序）逐字不变，以便 D-062～D-073 冻结的用户可见内容无需重新确认。
13. 作为复核人，我希望 `result.<section>` 键值、紧凑诊断、`model_claims_removed`、引用顺序与缺口措辞逐字不变，以便 API、导出、前端复核与既有报告不受影响。
14. 作为复核人，我希望 `tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json`、`research_ledger.json` 与既有断言一律不改且全部通过，以便保真由改动前基线证明而不是新实现自证。
15. 作为复核人，我希望 `verification.py`、`research_publication.py`、`numeric_evidence.py` 一字不改，以便普通问答与 D-063/D-065/D-067/D-068 的核验判定不被重开。
16. 作为复核人，我希望 `strip_*_claims`、`section_composition.py`、runner、发布合同与 `analyze_*`/`render_*_section`/`strip_*` 公开接口保持原样，以便候选 01/03 的边界与既有组合顺序不被改动。
17. 作为复核人，我希望 8 个手抄 `verifiable_and_publishable` 测试收成 1 个基于固定语料的契约测试，以便“八节都按构造通过核验与发布安全检查”只有一处成文断言。
18. 作为复核人，我希望保留 judgment 在**没有风险证据**时仍可被核验与发布安全检查接受的独立边界用例，以便 D-068 的“小节不用风险字面”约束仍有回归保护。
19. 作为复核人，我希望 ai_business 既有兼容用例允许 `warn` 的宽松断言在收成契约测试时统一为 `pass`（实测已 pass），以便八节验收口径一致。
20. 作为复核人，我希望新增研究行模块的单元测试覆盖：行构造的逐字输出、引用/来源尾、缺口/说明/派生行约束、声明式公式与区间行被 `period_change`/`valuation_range` 识别、`format_number`/`caliber_text` 行为，以及行模块零 `aika` 依赖。
21. 作为复核人，我希望结构断言钉住：引用/来源尾与声明式公式/区间行形状只在 `research_rows` 生成；八节分析模块无跨模块私有 import；`format_number`/`caliber_text` 由 `research_rows` 拥有并被四个消费模块导入；旧私有名无残留、无再导出。
22. 作为复核人，我希望既有 `tests/test_research_ledger.py` 只更新私有 import 边界与格式函数归属断言，其余结果/诊断/结构断言不改；既有小节行为测试、会话/核验/发布/导出测试全部通过。
23. 作为复核人，我希望新测试模块登记到离线测试分类与定向测试清单，以便新词表与契约进入默认离线门槛。
24. 作为复核人，我希望保持 valuation 的“当前市盈率”与 framework 未满足条件的“当前为”原样，并把时间一致性容忍度记为已知潜在触发点、留后续处理，以便本批不顺手修既有债、不改变用户可见文案。
25. 作为未来重构者，我希望 `GLOSSARY.md` 增加“研究行（research row）”术语，`DECISIONS.md` 增加 D-074 记录 interface、严格保真、测试收敛、两处格式引用处置与未修容忍度，以便后来者沿用同一词汇与边界。
26. 作为复核人，我希望 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录研究行边界、零私有引用、测试迁移、保真证据、命令与计数、未修项与未验证范围，以便候选 05 收口可追溯。
27. 作为未来重构者，我希望本批按“词表与格式函数 → 八节迁移 → 测试收敛与文档”串行拆卡，每张卡用全新上下文、TDD、结束提交，以便每次变更面可控可回滚。
28. 作为复核人，我希望本批不修改 `schema`/codec/研究计划/审计规则闭包/发布合同/Web 前端，不修缺陷①，不混入候选 06，不改变任何用户可见内容，以便变更面严格限定在候选 05 与已确认的两处格式引用收口。

## Implementation Decisions

### 1. `aika/research_rows.py`：研究行与呈现词表的公开接口

新增独立模块 `aika/research_rows.py`，作为**纯呈现词表**：只导入标准库（`decimal`、`typing` 等），不导入任何 `aika` 模块（分析、证据卡、核验、发布、数值证据、组合、runner、台账都不导入），不读证据卡、不跑分析、不持有小节 heading、不负责组合/核验/发布/结果与诊断投影/模型草稿清理。

公开接口（名称、语义与默认值即契约；未列出的私有辅助函数可自由组织）：

- `format_number(value: Decimal) -> str`：逐字迁自 `financial_analysis._format_number`：`quantize(Decimal("0.01"), ROUND_HALF_UP)`，千分位逗号保留最多两位小数并去掉尾随 `0` 与小数点；结果为空或 `"-"` 时返回 `"0"`。必须保留既有边界行为（含负零舍入结果，如 `Decimal("-0.004")` 仍得到 `"-0"`），不做顺手修正。
- `caliber_text(caliber: Mapping[str, Any]) -> str`：逐字迁自 `industry_analysis._caliber_text`：把非空的 `region` 与 `definition` 以 `、` 连接；两者都空时返回 `"未标注"`；不做额外 strip 或归一化。
- `citation_tail(citations: Iterable[str], *, space_before: bool = True) -> str`：跳过空值，按传入顺序拼成 `[E1][E2]`；`space_before` 为真且非空时前置一个空格。去重由调用方负责传入已排序/已去重的引用列表（逐项观察值重复引用同一卡时保持重复）。
- `source_tail(sources: Iterable[str]) -> str`：对来源字符串做 `strip`、跳过空值、按首次出现顺序去重，返回 `（来源：A、B）`；无来源返回空串。
- `attribution(citations=(), sources=(), *, space_before=True) -> str`：`citation_tail` 与 `source_tail` 的直接拼接（引用在前、来源在后，中间无空格）。
- `cited_item(text, *, kind="", citations=(), sources=(), space_before=True) -> str`：`text` + 可选 `（kind）` + `attribution`。用于内联依据项、观察值条目、事件行、框架记录等需要把引用/来源放在句内或条目尾的地方；`space_before=False` 用于既有 `text（事实）[E1]（来源：…）` 无空格形状。
- `fact_row(label, text, *, citations=(), sources=(), depth=0, attribution_after_stop=False, attribution_space=True, terminator="。") -> str`：**事实行**。格式为 `{"  " * depth}- {label：若 label 非空}{text}{attribution?}{terminator}`；`attribution_after_stop=True` 时改为 `text + terminator + attribution`（既有 `。 [E1]（来源：…）` 或 `。[E1]` 形状）；`attribution_space=False` 用于既有引用紧跟句号的形状。`label` 为空时只输出 bullet 与内容。`terminator=""` 用于内容自带句读或既有行无句号的场景。事实行不对内容做百分比/风险词限制，因为其内容可以来自证据原文或已核验计算。
- `calculation_row(label, text, *, citations=(), sources=(), depth=0, attribution_after_stop=False, attribution_space=True, terminator="。") -> str`：**计算行**（方向、点数变化、当前市盈率、规则状态等派生结果）。格式与 `fact_row` 相同；内容约束见下。
- `inference_row(label, text, *, depth=0, terminator="。") -> str`：**推断/条件行**（成长链“联系（推断）”、judgment 的偏多/偏空条件情景等）。格式为 `{"  " * depth}- {label：若 label 非空}{text}{terminator}`；可内嵌由 `cited_item` 构造的证据引文，因此不做风险词/百分比限制。
- `gap_row(reason, *, label="资料缺口", depth=0) -> str`：**缺口行**。格式为 `{"  " * depth}- {label：若 label 非空}{reason}`，不追加句号（现有缺口/趋势缺口文案自带句读）。`label=""` 用于 ai_business 既有裸缺口行；`label="趋势缺口"`、`label="区间变化缺口"` 用于行业/行情的既有缺口标签。允许期间、条数、指标名等既有内容，但不允许百分比与风险触发词。
- `note_row(label, text, *, depth=0, terminator="。") -> str`：**说明/边界行**（方法边界、前言式说明不归它、估值方法/假设/适用条件/局限、输入时点、框架元数据与规则字段、判断信心依据/触发/失效、周期关系等作者说明）。格式同 `inference_row`；做百分比/风险触发词约束。
- `period_change_rows(label, prior_period, prior_display, current_period, current_display, *, formula, change_label, direction, change, citations=(), sources=()) -> str`：**财务期间变化声明式可复算行**，返回两行字符串（首行事实 + 次行公式明细，以 `\n` 连接）：
  - 首行：`- {label}：{prior_period} {prior_display} → {current_period} {current_display}。 [E…]（来源：…）`（引用与来源尾规则同现有 `_metric_line` 的首行）；
  - 次行：`  公式：{formula}；{change_label}：{direction} {change}。 [E…]`（`公式：`、公式、变化标签、方向与百分比、引用必须在同一行；不重复来源）。
  - 该形状必须能被 `numeric_evidence.period_change` 识别为 supported，方向描述的百分比由同一行公式支撑；只允许在此声明式行内出现计算得到的百分比，不做通用百分比放行。
- `valuation_range_row(lower, upper, *, citations=()) -> str`：**估值区间声明式可复算行**。读取 `lower`/`upper` 中既有的 `operand.period`、`operand.raw`、`multiple`、`display`，输出既有 `- 区间复算（示例方法，计算）：下界 … × … 倍 → …；上界 … × … 倍 → …；示例区间不构成目标价。[E…]`（引用紧跟句号、无前导空格；`lower`/`upper` 可同时接受带额外字段的 mapping，不修改输入）。该形状必须能被 `numeric_evidence.valuation_range` 识别为 supported。
- 约束常量 `RISK_TRIGGER_WORDS = ("风险", "不确定", "波动", "违约", "不及预期")`（与 `claims_safe` 的风险断言词表一致；`反证` 不在其中，judgment 说明/推断行可合法写“反证”）。

**内容约束（作者行守卫）**：`note_row`、`gap_row`、`calculation_row` 在构造时检查 `label` 与 `text`/`reason`：包含 `%` 或 `％`，或包含任一 `RISK_TRIGGER_WORDS` 字面时抛 `ValueError`（错误信息指出行种类与触发词）。`fact_row`、`inference_row`、`cited_item`、`attribution` 不施加该约束；`period_change_rows` 允许公式与结果中的 `%`（声明式可复算形状），`valuation_range_row` 使用 `倍`、不产生 `%`。理由：作者手写的说明/缺口/派生行不得手写百分比与风险触发词（D-065/D-068）；来自证据原文的事实、被引用的风险证据与条件情景可以合法包含这些词。时间触发词（`当前/目前/现在/最新`）**不**纳入守卫：Q8 已决定保持 valuation“当前市盈率”与 framework 未满足条件“当前为”原样，只记录时间一致性容忍度这一已知潜在触发点。

**行种类与格式表（实现对照）**：

| 现有行 | 归属行种 | 构造方式要点 |
| --- | --- | --- |
| `- 主营业务：… [E1]（来源：…）。`、`- 冻结输入（行情，事实）：… [E5]（来源：…）。` | 事实行 | `fact_row(label, text, citations=…, sources=…)` |
| `- 营业收入：… → …。 [E1]（来源：…）` 紧跟 `  公式：…；同期变化：增长 25%。 [E1]` | 计算行 | `period_change_rows(...)` |
| `- 区间复算（示例方法，计算）：下界 …；上界 …。[E1]` | 计算行 | `valuation_range_row(lower, upper, citations=…)` |
| `- 当前市盈率（计算）：… 对应 50 倍（…）。`、`  - 区间变化：…。[E5]`、`  - 方向：上升（同指标…）。`、`- 收入（计算）：…`、`- 方向：偏多；研究信心：中。` | 计算行 | `calculation_row(...)`（`attribution_after_stop`/`attribution_space`/`depth` 按现状） |
| `- 需求（事实）：…。期间与可比值：…。`、`- 订单（事实）：…`、`- 第三方线索：…`、`- 事实（公司正式披露的正面事件）：…`、`  - 期间与可比值：…` | 事实行 | `fact_row(...)`；句内引用由 `cited_item` 构造 |
| `- 依据（事实/计算）：…（事实）[E6]；…（计算）[E1]。`、`- 依据：…（事实）[E10]；…`、`- 记录：…（事实）[E10]。` | 事实行 + 内联依据项 | `fact_row` + `cited_item(..., kind="事实", space_before=False)` 以 `；` 连接 |
| `- 资料缺口：…`、`- {裸缺口}`、`  - 趋势缺口：…`、`  - 区间变化缺口：…` | 缺口行 | `gap_row(reason, label=…, depth=…)` |
| `- 方法边界：…`、`  - 公式：…。`、`  - 示例假设：…。`、`- 输入时点：…`、`- 框架：…`、`- 状态：满足。`、`- 未满足条件：…`、`- 对结论的影响：…`、`- 研究信心依据：…`、`- 触发条件：…`、`- 周期关系…` | 说明/边界行 | `note_row(label, text, depth=…, terminator=…)` |
| `- 需求 → 订单（推断，方向一致）：…`、`- 偏多情景（条件性）：依据：…；…。` | 推断/条件行 | `inference_row(label, text, terminator=…)`；句内引文由 `cited_item` 构造 |
| `- 订单（第三方线索，不作为公司事实）：…`、`- 第三方线索：…`、`- 未列入可核验序列：…`、`- 已排除…`、`- 服务故障：…`、`- 影响：…` | 事实/说明行 | 内容来自证据/派生事实时用 `fact_row`，纯边界说明用 `note_row`；按现状选择，保真优先 |

行构造器不负责：小节标题与前言（`## …`、`INTRO`）、`###` 子标题、分组标签（如“联系（推断）：”“断点与增长限制：”）、框架规则/情景外壳结构、空行与排列顺序、`strip_*_claims`、分析判定、结果/诊断投影。

### 2. 两个格式函数的收口

- `aika/research_rows.py` 成为 `format_number` 与 `caliber_text` 的唯一公开住处；实现逐字迁自既有私有函数，行为不变（含边界行为）。
- `financial_analysis` 删除 `_format_number`（`_format_percent` 仍为金融私有，保留原位、不改行为），其 `_display_value` 与 `_compare` 改为调用导入的 `format_number`。
- `valuation_analysis` 删除 `from aika.financial_analysis import _format_number`，改为从 `aika.research_rows` 导入 `format_number`；`_display_amount`、`_bound`、`multiples`、`current_pe` 的计算逐字不变。
- `industry_analysis` 删除 `_caliber_text`，其比较原因、指标 `caliber_text` 字段与渲染改为调用导入的 `caliber_text`。
- `growth_analysis` 删除 `from aika.industry_analysis import _caliber_text`，`_demand_stage` 改为调用从 `aika.research_rows` 导入的 `caliber_text`。
- 不保留 `_format_number`/`_caliber_text` 的兼容再导出；`valuation_analysis` 不再从 `financial_analysis` 导入任何名字，`growth_analysis` 不再从 `industry_analysis` 导入任何名字。
- 收口后八节分析模块之间跨模块私有 import 为**零**；仍保留的跨模块公开引用为 `growth_analysis` ← `ai_business.RISK_TERMS` 与 `growth_analysis`/`judgment_analysis` ← `financial_analysis.metric_entry`（D-073 既有行为，不在本批改动）。
- `tests/test_research_ledger.py` 的 `REMAINING_PRIVATE_CROSS_IMPORTS` 边界更新为空集，并补格式函数归属断言（`format_number`/`caliber_text` 定义于 `aika.research_rows`，由 financial/industry/valuation/growth 导入，无旧私有名残留）；该文件其余断言与 fixture 不改。

### 3. 八节 renderer 迁移边界

八节 `render_*_section(analysis)` 继续公开、签名不变、输出逐字不变；全部证据/结果/推断/缺口/说明型行改由 `research_rows` 的行构造器产出，引用/来源尾不再由小节手写。允许小节保留：`_HEADING` 与 `##` 标题、`INTRO` 前言、`###` 子标题、分组标签、框架规则/情景外壳与空行/排列；允许在计算行中把分析结果字段拼成 `text` 后交给行构造器（如当前市盈率、区间变化、市场价格/期间拼接），但引用/来源尾、`公式：`/`区间复算` 声明形状与缺口/说明约束不得在 renderer 内重新实现。

各节接管范围（保真实现时以现有输出为准；下列特殊点必须遵守）：

- **ai_business**：分级标题与事实行、主营业务/产业链位置/产品或供货/概念提及、正式披露的 AI 收入与占比、第三方线索、口径边界用 `fact_row`；缺口用 `gap_row(label="")`（保持裸缺口输出）；标题/空行留在小节。
- **financial**：指标行用 `period_change_rows`（computed）或 `fact_row`/`calculation_row`（single/conflict/not_comparable/missing 等，按现状）；第三方线索用 `fact_row`；缺口用 `gap_row`；前言与空行留在小节；删除 `_metric_line` 中自行拼引用/公式的部分（保留其判断分支与文案作为内容）。
- **industry**：细分行业、指标名、适用理由、发布机构、统计口径、期间与可比值、方向、趋势缺口、第三方线索、未列入可核验指标、资料缺口、方法边界分别用事实/说明/计算/缺口行；观察值条目用 `cited_item` + `source_tail` 组合；`caliber_text` 从行模块导入。
- **market**：指数/观察区间/指数序列/区间变化/来源/未列入可核验序列/已排除记录/影响/资料缺口/服务故障/方法边界分别用事实/计算/说明/缺口行；区间变化用 `calculation_row(..., attribution_after_stop=True, attribution_space=False)`，变化缺口用 `gap_row(label="区间变化缺口")`；指数序列用 `cited_item` 组合；标题/前言/空行留在小节。
- **growth**：需求/订单/第三方订单/收入/利润用事实行或计算行；联系（推断）用 `inference_row`；断点用说明行；依据摘要、竞争与反向证据用事实/说明行；缺口用 `gap_row`；方法边界用 `note_row`；观察值用 `cited_item`/`source_tail`；`风险` 只允许出现在带证据的事实行（如“竞争风险（公司正式披露）”），不得出现在说明/缺口/计算行。
- **valuation**：方法/公式/示例假设/区间适用条件/局限/方法适用性/输入时点用说明行；冻结输入（行情/财务）用事实行；当前市盈率用计算行；区间复算用 `valuation_range_row`；排除记录用说明/事实行；缺口用 `gap_row`；方法边界用 `note_row`；`format_number` 从行模块导入。
- **judgment**：方向/信心用计算行；信心依据、触发/失效、周期关系用说明行；依据/反证/保留的已核验事实/事件事实/事件线索/事件背景用事实行并使用 `cited_item` 生成内联依据项；资料缺口用 `gap_row`；条件情景用 `inference_row`（可含引用证据原文）；`###` 子标题、空行与“事件背景”等结构留在小节；短期的“事实（…）”/“事件线索”行按现状保真。
- **framework**：框架元数据、规则/状态/依据/未满足条件/对结论的影响、记录、缺口、方法边界分别用说明/计算/事实/缺口行；依据内联项用 `cited_item(..., kind=…, space_before=False)`；`###` 维度标题与空行留在小节。

结构断言（放进 `tests/test_research_rows.py`，可由实现选择 AST 或源码谓词，但须稳定且不误伤 `strip_*_claims` 的引用识别正则）：

- 八节模块不再自行拼接 `（来源：…）` 与 `[E…]` 引用尾（`strip_*_claims` 中识别 `[E#]` 的正则除外）；`公式：`/`区间复算` 声明形状字面量只出现在 `research_rows`；
- 八节模块导入 `aika.research_rows` 并调用行构造器/引用尾辅助；
- `aika/research_rows.py` 只导入标准库、不含任何 `aika` 导入，且不含小节 `## ` heading 常量。

### 4. 严格保真与不改动边界

固定语料与既有会话入口下，以下内容逐字不变：

- 八节渲染正文（标题、前言、条目、`###` 子标题、引用编号与顺序、来源、缺口与不可比原因句、空行与顺序）；
- 正常组合后的完整回答、核验失败重建后的兜底补追加结果、同步/流式会话、GET、任务研究快照与 Markdown/JSON 导出共用的正文；
- `result.<section>` 键值与写入顺序、紧凑诊断键值与写入顺序、`model_claims_removed`；
- 四份 fidelity fixture 与既有测试断言（除本规格明确要求的 7 个旧兼容测试删除、1 个契约测试新增、1 处边界断言更新、judgment 无风险用例保留、ai_business 兼容断言收紧为 pass 之外）。

不修改：`aika/agents/verification.py`、`aika/research_publication.py`、`aika/numeric_evidence.py`、`aika/section_composition.py`、runner、`analyze_*`/`render_*_section`/`strip_*_claims` 公开签名与行为、`strip_*_claims` 逻辑、`result`/诊断字段与类型、`schema`/codec/研究计划/审计规则闭包/发布合同、Web 前端；不修缺陷①（同年不同季度、`numeric_evidence` 季度粒度）、时间一致性容忍度、`_format_percent` 边界、`DisclosureAmount` 技术债、`strip_*_claims` 循环重复、领域切分与兜底 heading 判断等既有债；不混入候选 06。

### 5. 测试收敛、seam 与 TDD

**契约 seam（1 个契约测试）**：在 `tests/test_investment_fidelity.py` 新增 1 个测试（建议名 `test_eight_deterministic_sections_are_verifiable_and_publishable`），使用该文件既有 `CARD_SPECS` 固定语料与 `_sections()`（一次台账构建、八节渲染），以 `QuestionPlan(question="单股研究", answer_type="research_report", companies=[COMPANY])` 逐节断言 `verify_answer_support(section, plan, cards, cards, question=plan.question)["status"] == "pass"` 且 `claims_safe(verification, section)`。固定语料（选定 `ai-chain-growth@v1`，含服务失败与 `as_of` 排除）已实测八节全部 pass 且 claims_safe。

**保留的独立边界用例**：保留 `tests/test_judgment_analysis.py` 的 `test_rendered_judgment_section_is_verifiable_and_publishable`（其语料不含风险证据，覆盖 D-068 的“不用风险字面”约束）；仍断言 `verification["status"] == "pass"` 与 `claims_safe`。

**删除的 7 个旧兼容测试**：

- `tests/test_market_analysis.py::test_rendered_market_section_is_verifiable_and_publishable`
- `tests/test_industry_analysis.py::test_rendered_industry_section_is_verifiable_and_publishable`
- `tests/test_growth_analysis.py::test_rendered_growth_section_is_verifiable_and_publishable`
- `tests/test_valuation_analysis.py::test_rendered_valuation_section_is_verifiable_and_publishable`
- `tests/test_framework_analysis.py::test_rendered_framework_section_is_verifiable_and_publishable`
- `tests/test_ai_business.py::test_render_section_and_verification_are_compatible_with_publication_rules`
- `tests/test_financial_analysis.py::test_render_section_and_verification_are_compatible_with_publication_rules`

不属于这 8 个的既有验证用例不动（如 `test_ai_business.py::test_title_year_only_does_not_break_numeric_verification`、`test_financial_analysis.py::test_same_quarter_change_is_recomputed_and_publishable`、`tests/test_ai_business.py::test_added_section_does_not_flip_claims_safe_for_missing_metric_or_risk` 等）。ai_business 兼容用例原先允许 `{pass, warn}`，随测试删除由契约测试统一断言 `pass`（实测已 pass，属仅测试断言收紧，无行为变化）。

**模块 seam（新测试模块）**：新增 `tests/test_research_rows.py`，只经 `aika.research_rows` 公开接口与 `aika.numeric_evidence` 公开函数断言，不 import 测试模块或私有名：

1. 行构造逐字输出：事实/计算/推断/缺口/说明行在顶层与嵌套深度、有无标签、引用/来源尾在句号前/后、空格/无空格、空终止符等组合下与既有格式一致；裸缺口、`趋势缺口`/`区间变化缺口` 自定义标签、说明行与推断行格式。
2. 引用/来源/内联项：`citation_tail` 空格与顺序、跳过空值；`source_tail` 去重与顺序；`attribution`；`cited_item` 的 `（kind）` 位置与 `space_before` 两种形状；观察值条目组合。
3. 约束：`note_row`/`gap_row`/`calculation_row` 对 `%`/`％` 与 `RISK_TRIGGER_WORDS` 抛 `ValueError`（label 与内容分别覆盖）；`fact_row`/`inference_row` 可合法包含这些字面；含数字/期间/条数的缺口行允许；`反证` 允许出现在说明/推断行。
4. 声明式可复算形状：`period_change_rows` 产出的公式行被 `numeric_evidence.period_change` 识别（给定证据文本与 `quantities`），方向百分比被支撑；`valuation_range_row` 产出的行被 `numeric_evidence.valuation_range` 识别；形状或结果不一致时不被识别（负面用例）。
5. `format_number`（0、整数、小数、千分位、半入、尾零、负数、负零近似等既有行为）与 `caliber_text`（两字段、单字段、空/缺字段 → 未标注、不 strip）的公开行为。
6. 结构：`aika/research_rows.py` 零 `aika` 导入、不含 `## ` heading；八节模块不再手写引用/来源尾与声明形状、导入并调用行辅助（见第 3 节）；`format_number`/`caliber_text` 归属与四个消费模块导入由 `test_research_ledger.py` 边界断言覆盖。
7. 登记：`tests/conftest.py` 的 `TEST_CATEGORIES` 新增 `"test_research_rows.py": "offline"`；`docs/project-tracking/init.sh` 的 `directed_tests` 加入 `tests/test_research_rows.py`。

**TDD 与既有测试**：

- 卡 01 先写 `tests/test_research_rows.py` 与 `test_research_ledger.py` 的新边界断言（先红：模块/公开函数不存在、私有 import 仍为 2、旧私有名仍存在），再实现模块与迁移格式函数转绿；既有金融/行业/估值/成长/台账/fidelity 测试作为保真回归。
- 卡 02 先在 `tests/test_research_rows.py` 追加 renderer 结构断言（先红：八节仍手写引用/公式/来源尾），再逐节迁移，四份 fidelity fixture 与既有 8 个（迁移后仍保留）兼容测试持续通过，最后结构断言转绿。本卡不删旧测试。
- 卡 03 先加入契约测试并确认通过，再删除 7 个旧测试、确认 judgment 无风险用例保留且通过；更新文档与测试计数。既有断言与 fixture 不改。
- 每张卡运行定向离线测试并 `git diff --check`；批次收尾统一做双轴 code-review（固定点为规划提交）、全量 `init.sh check` / `init.sh test` 与隔离 Vite 投资研究浏览器子集；不推送、不改写历史。

### 6. 文档、决策与交付切分

- 规划阶段（不提交，由 lead 管理）新增：本 `spec.md`、`README.md`、`issues/01..03`、`GLOSSARY.md` 的“研究行（research row）”术语、`DECISIONS.md` 的 **D-074**。
- 实现工单更新 `docs/ARCHITECTURE.md`（新增“研究行词表：渲染器核验 interface（D-074）”边界、行种类与守卫、零私有引用、`format_number`/`caliber_text` 归属、八节迁移、测试收敛与契约）与 `docs/QUALITY.md`（本批记录、保真证据、命令与计数、未修时间容忍度与缺陷①、未验证范围）；`D-062`～`D-073` 不重开。
- 分三张串行任务卡，每张用全新上下文、TDD、结束前保持工作树干净并提交：
  - **卡 01（研究行词表与格式函数模块）**：新增 `aika/research_rows.py` 与 `tests/test_research_rows.py`（行/守卫/声明形状/格式函数/零 aika 导入），迁移 `_format_number`/`_caliber_text` 到 `research_rows` 并更新四个分析模块与 `tests/test_research_ledger.py` 边界断言；登记新测试模块；不改八节 renderer 的其余渲染逻辑、不改既有 fixture/断言、不改核验层。
  - **卡 02（八节 renderer 迁移到研究行）**：八节 `render_*_section` 改用行词表与引用/来源/声明式计算辅助；追加 renderer 结构断言（先红后绿）；保持八节正文与四份 fixture 逐字不变；保留全部旧测试；不改分析判定/结果/组合/核验/发布。
  - **卡 03（测试收敛、契约与文档收尾）**：在 `tests/test_investment_fidelity.py` 新增 1 个八节契约测试；删除 7 个旧兼容测试并保留 judgment 无风险用例；更新 `docs/ARCHITECTURE.md`、`docs/QUALITY.md`；运行定向测试清单与收集计数；卡 02 阻塞本卡。
- 依赖顺序：01 → 02 → 03（串行）。

## Testing Decisions

- 测试只通过公开接口断言外部可观察行为：新模块的 `research_rows` 公开函数；八节 `render_*_section` 输出；`verify_answer_support`、`claims_safe`、`numeric_evidence.period_change`/`valuation_range`/`quantities`、`format_number`/`caliber_text`；以及既有会话/组合/台账公开入口。不 import 私有名，不互相 import 测试模块或测试模块内工具（公共辅助放 `tests/support/`，本批不需要新增公共辅助）。
- 最高 seam 是固定语料契约测试：`tests/test_investment_fidelity.py` 的八节固定语料一次构建台账，逐节过核验与发布安全检查；它同时复用现有 `investment_fidelity.json` 的正文/结果基线，不新造语料、不自证。
- 模块 seam 是 `tests/test_research_rows.py`：行构造逐字输出、约束、声明式形状与 `numeric_evidence` 的直接对接、格式函数行为、零 `aika` 导入与 renderer 结构断言；先于实现写测试。
- 既有测试既作保真 seam 也作回归：`test_investment_fidelity.py`、`test_section_composition.py`、`test_comparability_fidelity.py`、`test_research_ledger.py`、`test_ai_business.py`、`test_financial_analysis.py`、`test_industry_analysis.py`、`test_market_analysis.py`、`test_growth_analysis.py`、`test_valuation_analysis.py`、`test_judgment_analysis.py`、`test_framework_analysis.py`、`test_period_amount.py`、`test_numeric_evidence.py`、`test_agent_verification.py`、`test_publication_contract.py`、`test_professional_qa.py`、`test_research_browser.py`（批次收尾隔离 Vite 子集）等；除本规格列出的测试删除/新增/边界更新外，断言不改。
- 测试命令沿用既有离线环境变量与定向清单（在现有 19 文件定向命令中加入 `tests/test_research_rows.py`；卡 01 运行新模块 + 台账 + 四个分析模块 + fidelity/composition/comparability；卡 02 运行八节测试 + 三份 fidelity + 台账；卡 03 运行 19 文件清单与 `--collect-only` 计数）。卡 03 的定向清单至少覆盖：`test_research_rows`、`test_investment_fidelity`、`test_section_composition`、`test_comparability_fidelity`、`test_research_ledger`、`test_ai_business`、`test_financial_analysis`、`test_industry_analysis`、`test_market_analysis`、`test_growth_analysis`、`test_valuation_analysis`、`test_judgment_analysis`、`test_framework_analysis`、`test_period_amount`、`test_numeric_evidence`、`test_agent_verification`、`test_publication_contract`、`test_professional_qa`、`test_stock_entry`、`test_as_of_investment`。
- 离线假模型、合成语料；不连接真实模型、数据库或外部数据源；不改 Web/浏览器用例（浏览器 fake payload 不依赖真实 renderer 输出）。批次收尾统一全量 `init.sh check`/`init.sh test` 与隔离 Vite 投资研究浏览器子集。

## Out of Scope

- 改变任何用户可见内容：八节渲染正文、`result.<section>`、诊断、引用顺序与缺口措辞、API/导出行为、Web 文案；统一行格式/文案/来源/公式显示；重生成任何 fidelity fixture 或更新既有断言（除本规格列明的测试删除/新增与边界断言）。
- 修改核验规则：`aika/agents/verification.py`、`aika/research_publication.py`、`aika/numeric_evidence.py`；新增公式识别、修改百分比/风险/时间容忍度；重开 D-063/D-065/D-067/D-068。
- 修改 `strip_*_claims` 逻辑或位置、`aika/section_composition.py`、runner、台账、发布合同、`schema`/codec/研究计划/审计规则闭包；把 heading/前言/分组/规则外壳迁入行模块；把模型草稿清理或核验/发布/组合职责迁入行模块。
- 修复既有债：时间一致性容忍度（“当前”触发点）、缺陷①（同年不同季度、`numeric_evidence` 季度粒度）、`_format_percent` 边界、`DisclosureAmount` 技术债、非递归括注正则、`strip_*_claims` 循环重复、`market._sentences`/`industry._segments` 等领域切分、兜底按 heading 子串判断。
- 架构扫描其它候选：06 DTO 可选字段自声明；已完成 01/02/03/04 不重开。
- 新小节、新字段、新指标/币种/框架、Web 前端/UI 改动、真实数据源、真实模型、真实浏览器验收、性能优化。

## Further Notes

- 扫描基线 `bf88bc6`；本功能规划固定点 `773a8a4`（候选 03 批次收尾，工作树干净、领先 origin 46 个提交；规划新增文件未提交）。队列次序 02 → 01 → 04 → 03 → 05 → 06，本批只做候选 05 与 D-072/D-073 记在其名下的 2 处格式引用收口。
- 扫描报告写“7 个同名 `test_rendered_*_is_verifiable_and_publishable`”；实际为 **8 个**手抄兼容测试：6 个同名（judgment、market、industry、framework、growth、valuation）+ ai_business 与 financial 各 1 个 `test_render_section_and_verification_are_compatible_with_publication_rules`。本规格按实际 8 个处理。
- 已实测（只读临时脚本，无仓库改动）：固定语料 `investment_fidelity.json` 的 E1–E10 在 `ai-chain-growth@v1` 下由 `build_research_ledger` 产出八节；以 `QuestionPlan(question="单股研究", answer_type="research_report", companies=["浪潮信息"])` 逐节核验，八节全部 `status == "pass"` 且 `claims_safe == True`。因此单一契约测试的固定语料确实可行。
- 两处私有引用现状：`financial_analysis._format_number` 被 financial 的 `_display_value`/`_compare` 与 valuation 的 `_display_amount`/`_bound`/`multiples`/`current_pe` 使用；`industry_analysis._caliber_text` 被 industry 的比较原因/指标 `caliber_text`/渲染与 growth 的 `_demand_stage` 使用。二者都是纯显示格式，不是核验规则；迁入 `research_rows` 后结果串逐字不变。
- 现有“缺口行”并非严格无数字：行业单期缺口含期间（如“只有2025年第三季度单期取值”），行情/估值排除行含条数（如“已排除…1 条”）；但现有缺口/说明/方法边界行没有任何作者手写 `%`，也没有 `风险`/`不确定`/`波动`/`违约`/`不及预期` 字面；带 `风险` 的证据引文只出现在事实行（如 growth 的“竞争风险”行）与 judgment 条件情景/反证等引用型行。因此守卫只约束说明/缺口/通用计算行，不约束事实/推断行，也不禁止缺口里的数字。
- 时间一致性容忍度：`verification.temporal_consistency_check` 在证据来源年份跨 ≥2 年且正文出现“当前/目前/现在/最新”时给 `warn`，会使 `claims_safe` 为假；现状 valuation 的“当前市盈率”与 framework 未满足条件的“当前为”是潜在触发点（既有、非候选 05 引入）。按 Q8 只记录、不修、不改文案；在 D-074 与 `docs/QUALITY.md` 记录为后续债。
- 行模块的零 `aika` 依赖是设计约束：它可被分析结果构造与渲染共同消费而不形成分析↔渲染循环；`format_number`/`caliber_text` 因此归它而非数据拥有者。若实现发现某行必须依赖领域分析结果才能正确构造，应回到规格层面讨论，而不是把分析逻辑塞进行模块。
- 规划阶段新增 `D-074`、`GLOSSARY.md` 的“研究行（research row）”；`D-062`～`D-073` 不重开。D-072/D-073 记录的 2 处私有引用由本批清零；`growth_analysis` ← `ai_business.RISK_TERMS` 与 `growth_analysis`/`judgment_analysis` ← `financial_analysis.metric_entry` 是公开引用，保持现状。
