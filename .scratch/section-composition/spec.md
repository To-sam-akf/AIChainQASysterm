# 小节追加器组合：研究回答 = 模型草稿 + 有序确定性小节

2026-12-15 · 依据架构扫描候选 01（`/tmp/architecture-review-20261215-055427.html`）与 grilling 决定（Q1–Q7）。

## Problem Statement

单股研究的最终回答由模型草稿与八个确定性小节组成。每个小节模块目前同时拥有三件事：分析（`analyze_*`）、渲染（`render_*`）与“先移除模型越界主张（`strip_*_claims`）、再按固定顺序追加”的协议（`append_*_section`）。这条协议又由 `langgraph_runner._verify_answer_node` 逐节抄写：正常路径 8 段 strip/append 接线，核验失败重建后再抄 8 个 heading 字面量与 8 次兜底重追加。heading 字面量因此分布在三类位置（7 个 `SECTION_TITLE` 常量、`ai_business` 内联、runner 8 处）；每加一节要在模块、runner 与测试多处同步。

架构报告候选 01 指出：协议没有唯一落点，顺序与去重只存在于语句顺序里。`docs/QUALITY.md` 已将 `_verify_answer_node` 反复增加分析块的重复结构记为“留待后续”，本次偿还其中“追加器接线”的债。难点是严格保真：现状的 strip/append 并不是统一的“每节 strip 后立刻追加”——`ai_business`、`market`、`industry`、`financial` 四节 strip 后立即追加，`growth`、`valuation`、`judgment`、`framework` 四节先全部 strip、最后再统一追加。后续 strip 会压掉已追加小节内部空行，并可能命中其边界措辞（例如 growth 的“不构成目标价”），因此组合顺序本身也是用户可见行为的一部分，不能顺手“归一化”。

## Solution

新增 `aika/section_composition.py`，由它拥有“研究回答 = 模型草稿 + 一组有序确定性小节，每节先清掉模型越界主张”这件事：

- `compose_research_answer(answer, analyses)` 按现状精确复刻的交错顺序执行 strip 与追加，返回组合后的回答与各节 `model_claims_removed` 计数。
- `ensure_research_sections(answer, analyses)` 用于核验失败重建后的兜底补追加：只按 heading 是否已存在于回答中补缺失小节，顺序固定、不重复追加、不再次 strip。

八个 section module 只保留分析、render 与禁用主张表（strip），heading 改为各自私有；不再导出 `append_*_section` 与公开 heading。runner 仍按原顺序调用八个 `analyze_*` 并保留 diagnostics 手工投影，但正常 strip/append 与兜底重追加都改为调用组合 module。行为严格保真：固定语料下的组合后回答（含现状的空行与顺序痕迹）、各节计数、兜底补追加结果、结构化字段与诊断投影逐字不变。

## User Stories

1. 作为维护者，我希望“先清模型越界主张、再按固定顺序追加、兜底不重复追加”的协议只住在一个命名 module 里，以便加一节或调整顺序时不必同时改八个模块与 runner 的八段接线。
2. 作为维护者，我希望 runner 不再抄写 heading 字面量，以便 heading 只在拥有该小节的模块里维护一次。
3. 作为维护者，我希望每个 section module 只回答“怎么渲染”和“哪些主张不能留在回答里”，以便分析模块不被通用回答编排协议绑住。
4. 作为维护者，我希望兜底补追加的去重和顺序由组合 module 统一负责，以便核验失败重建后的小节列表不再与正常路径各自演化。
5. 作为维护者，我希望正常路径与兜底路径共用同一份有序小节表，以便顺序只存在一个落点。
6. 作为分析者，我希望组合后的用户可见回答、结构化结果与诊断计数逐字不变（含既有空行与顺序），以便既有 01–10 验收结论无需改写。
7. 作为复核人，我希望有一份固定语料下的组合后回答基线（含模型越界主张被清理的计数与兜底补追加结果），以便追加器搬迁是否改变行为一眼可查。
8. 作为复核人，我希望现有单股研究测试逐字通过，且既有按 heading 切片的断言无需修改，以便审查集中在追加器搬迁本身。
9. 作为复核人，我希望有自动化断言确认 section module 不再导出 append/heading，以便“不再导出”不是仅靠人工 grep 的约定。
10. 作为未来重构者，我希望组合 module 与证据卡读取器相互独立，以便候选 03（研究 ledger）可以复用组合边界而不把读卡与回答编排混在一起。
11. 作为未来维护者，我希望 `GLOSSARY.md` 定义“确定性小节”与“研究回答组合”，`DECISIONS.md` 记录本次的顺序保真、heading 归属与模块边界，以便后续候选沿用同一词汇与约束。
12. 作为复核人，我希望 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录组合 module 的职责、保真证据与未验证范围，以便后来者知道哪些已知债已偿还、哪些仍保留。

## Implementation Decisions

### 1. 组合 module 与公开接口

新增 `aika/section_composition.py`，以纯函数加内部有序小节表实现，不引入类、缓存或新的状态对象；它不读取证据卡、不调用 `analyze_*`、不修改任何分析结果，与 `aika/evidence_card.py`（D-070）相互独立。接口为：

- `compose_research_answer(answer, analyses) -> tuple[str, dict[str, int]]`：`analyses` 是以小节键 `ai_business`、`market`、`industry`、`financial`、`growth`、`valuation`、`judgment`、`framework` 为键的 mapping；缺键或值为 `None` 的小节整节跳过（不 strip、不追加、不计入返回的计数）；其余值原样传给该节的 strip 与 render。返回组合后的回答与各节 `model_claims_removed` 计数 mapping，键与 `analyses` 的小节键一致，且只包含本次处理的小节。
- `ensure_research_sections(answer, analyses) -> str`：按同一有序表为缺失小节补追加；只处理非 `None` 的分析，不 strip、不返回计数；若某节 render 为空则跳过。

小节顺序固定为：`ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework`。顺序由组合 module 的小节表决定，不由调用方语句顺序或 `analyses` 的 mapping 插入顺序决定。

正常组合精确复刻现状的交错顺序：

1. 前四节（`ai_business`、`market`、`industry`、`financial`）按顺序逐节 strip，随后立刻追加该节渲染结果；
2. 后四节（`growth`、`valuation`、`judgment`、`framework`）按顺序逐节 strip，但暂不追加；
3. 所有 strip 完成后，再按顺序追加后四节。

这样保留两个既有用户可见行为：后续 strip 会压掉已追加前四节内部空行（因此最终回答中前四节标题后没有空行、节间只有一个换行），而后四节在全部 strip 之后追加，保留完整空行与边界措辞。不得改成“每节 strip 后立即追加”或“全部 strip 后全部追加”，否则固定语料下的组合回答与计数会变化。

追加语义沿用原 `append_*_section`：渲染结果为空则不追加；否则对已有回答做 `rstrip`，非空时以两个换行连接，空草稿时直接返回小节文本。正常路径对传入的每节无条件 strip 并追加一次，不按模型草稿中是否已有同名 heading 去重（保持现状：草稿自带同名标题时仍会出现重复标题）。

兜底补追加沿用现状判定语义：取得该节渲染文本的首行作为 heading，按“heading 是否为当前回答的子串”判断是否已存在；存在则跳过，不存在则按顺序追加。保持字符串包含语义（不做行首解析），不重复追加，不重新 strip，不改变已有内容。

### 2. heading 与导出归属

heading 留在拥有该小节的 section module：

- 八个模块各自持有私有的小节 heading 常量（`ai_business` 目前的内联字面量也收为私有常量），`render_*` 仍以该 heading 作为输出首行；不再公开导出 heading（`SECTION_TITLE` 一类的公开名消失）。
- 七个分析结果中的 `section_title` 字段与值逐字不变；`ai_business` 的分析结果仍不新增 `section_title` 字段。
- 组合 module 不持有任何 heading 字面量；兜底去重从 render 首行取得 heading。runner 不再出现任何小节 heading 字面量。

八个 section module 删除 `append_*_section`，不保留兼容再导出或包装函数；`analyze_*`、`render_*`、`strip_*_claims` 继续保留且行为不变。`strip_*_claims` 内部的逐行/逐句过滤循环仍留在原模块（既有保留债，不在本次收口），section module 仍导出 strip 函数供组合 module 与既有测试使用。

### 3. runner 接入

`_verify_answer_node` 的内部处理改为：

- 仍在原位置按原顺序调用八个 `analyze_*`（顺序与参数不变），不再导入或调用八个 `append_*_section` 与 `strip_*_claims`。
- 分析完成后构造上述小节键的 `analyses` mapping，调用一次 `compose_research_answer` 得到回答与各节计数；原八个 `*_claims_removed` 局部变量收为一份计数 mapping（初始化空 mapping，供无研究范围分支与诊断安全读取）。
- 核验失败重建后的八段“若 analysis 非 None 且 heading 不在回答中则追加”改为一次 `ensure_research_sections(answer, analyses)`。
- diagnostics 手工投影保持原键、原顺序、原结构，只把 `model_claims_removed` 的取值来源改为组合返回的计数 mapping；分析结果与 `result` 字段装配、资料缺口、覆盖限制、核验、发布与 trace 均不改。
- 组合 module 在节点内延迟导入，与现状分析模块的延迟导入方式一致；无研究范围分支不调用组合函数，行为不变。

不引入研究 ledger、不把 `analyze_*` 调用收进组合 module、不重排或重写 diagnostics 投影、不修改 `schema`/runner/codec/计划与审计规则闭包。

### 4. 严格保真边界

固定语料与既有会话入口下，以下内容逐字不变：

- 组合后的完整回答文本，包括小节顺序、现状的空行形态与边界措辞；
- 八节各自的渲染正文（`render_*`）与结构化分析结果（`analyze_*`，含七节 `section_title`）；
- `result.<section>` 键与值、`result.diagnostics.<section>.model_claims_removed` 及其他诊断投影；
- 同步/流式会话回答、GET、任务研究快照与 Markdown/JSON 导出共用的正文；
- 引用顺序、缺口措辞与既有测试中的全部行为断言。

不顺手修复任何已知缺陷或现状痕迹：期间可比性、同句科目绑定、问句含“指标”的覆盖格、`strip_*_claims` 循环重复、前四节空行被后续 strip 压掉、兜底按 heading 子串判断等均保持原状。

### 5. 交付切分与文档

分两张串行任务卡交付，每张卡使用全新上下文实现、结束前保持工作树干净并提交：

- **卡 01（组合 module 与固定语料保真）**：新增 `aika/section_composition.py`、基线捕获的 `tests/fixtures/section_composition.json` 与 `tests/test_section_composition.py`，登记新测试模块；不接入 runner、不删除旧导出，既有行为不变。
- **卡 02（runner 接入与导出收口）**：`_verify_answer_node` 的正常与兜底路径改为组合调用；删除八个 `append_*_section` 与公开 heading、改为私有 heading；补导出缺席断言与会话级核验失败兜底回归；更新 `docs/ARCHITECTURE.md`、`docs/QUALITY.md` 本批记录。卡 02 阻塞于卡 01。

规划阶段新增 `D-071` 与 `GLOSSARY.md` 的“确定性小节”“研究回答组合”，并新增本功能的 `README.md` 任务索引；不改写 D-062～D-070 与 D-070 的读取器边界。新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的定向测试列表。批次收尾统一做双轴 code-review（以本批规划提交为固定点）、`init.sh check`、`init.sh test` 与隔离 Vite 5179 的浏览器投资研究子集 `-k "investment_"`，不推送、不改写历史。

## Testing Decisions

- 测试只通过公开接口断言外部可观察行为：组合 module 的两个公开函数、`analyze_*`、`render_*`、`strip_*_claims` 与会话入口；不 import 新的私有名，不互相 import 测试模块或测试模块内的工具。
- 基线捕获：实现前，用现有 `render_*`/`strip_*_claims`/`append_*_section` 按 runner 的现有交错顺序计算组合后回答与计数，用现有兜底顺序计算补追加结果，把固定语料下的草稿、期望回答、计数与兜底输入/期望写入新 fixture `tests/fixtures/section_composition.json`；既有 `tests/fixtures/investment_fidelity.json` 的八节期望不改。期望不得由新组合实现自证。
- 新增 `tests/test_section_composition.py`，固定语料的分析结果直接取自既有保真 fixture 的 `result` 字段（不重复手搭八连 analyze 调用链），覆盖：
  1. 精确顺序与逐字组合回答、各节 `model_claims_removed` 与基线 fixture 一致；
  2. 易被后续 strip 误删的确定性边界措辞（如 growth/valuation/judgment/framework 的“不构成目标价”与概率/交易建议边界）在组合后保留；
  3. `analyses` 缺键或为 `None` 时跳过该节，返回计数只含已处理小节，顺序仍由小节表决定（可用倒序 mapping 验证）；
  4. 空草稿、仅空白草稿与带尾随空白的草稿沿用原追加语义；
  5. 正常路径即使草稿已含同名 heading 也无条件追加（去重只属于兜底）；
  6. 兜底补追加与基线 fixture 一致：已有 heading 的小节跳过、缺失小节按固定顺序补入、不 strip、不重复。
- 卡 02 追加导出缺席断言：八个 section module 不再有 `append_*_section` 与公开 heading 导出；并补一条会话级核验失败重建回归（可用受控模型返回不可核验数值触发兜底，断言重建后八节各出现一次、顺序正确、旧草稿中不可核验数值不出现；若实现时该路径无法稳定触发，则记录原因并确保由 `ensure_research_sections` 单测覆盖）。
- 既有分析/会话测试（`test_ai_business`、`test_financial_analysis`、`test_industry_analysis`、`test_market_analysis`、`test_growth_analysis`、`test_valuation_analysis`、`test_judgment_analysis`、`test_framework_analysis`、`test_stock_entry`、`test_as_of_investment`、`test_agent_verification`、`test_publication_contract`、`test_numeric_evidence`、`test_professional_qa`、`test_research_plan`、`test_research_selection_audit`）保持断言不变；既有 heading 切片站点不改。
- 单卡验收：新测试与直接受影响的既有测试定向通过、`git diff --check` 通过；卡 02 额外核对仓库内无 `append_*_section` 调用/定义、无公开 `SECTION_TITLE`、runner 与组合 module 无 heading 字面量，并确认 `ai_business` 结果仍无 `section_title`。卡 01 先见红（模块不存在）后转绿；基线 fixture 由改动前代码捕获。
- 批次收尾：`/code-review` 以本批规划提交为固定点做双轴审查与修复，随后 `init.sh check`、`init.sh test`；隔离 Vite 5179 上复验浏览器投资研究子集 `-k "investment_"`，记录实际结果与未验证范围。离线假模型、合成语料与 API 拦截，不连接真实模型、数据库或外部数据源。

## Out of Scope

- 架构扫描的其他候选：02 证据卡读取器（已完成）、03 研究 ledger 与统一 analyze 调用/diagnostics 投影重构、04 期间与金额词表、05 渲染器核验接口、06 DTO 可选字段自声明。
- 既有已知缺陷与保留债：期间可比性、同句多科目金额绑定、问句含“指标”触发计划层覆盖格、`strip_*_claims` 内部循环重复、兜底按 heading 子串判断（含 `###` 子标题可能命中 `##` 子串的现状）、前四节空行被后续 strip 压掉的现状。
- 追加协议语义变更：统一 strip/append 顺序、正常路径按 heading 去重、兜底 strip、改变空行或节间分隔、修改标题或正文内容。
- 任何用户可见内容、结构化结果键值、诊断投影、API 行为或测试断言放宽；11/12 工单；真实数据源与真实模型验收。

## Further Notes

- 扫描基线 `bf88bc6`；实现基线为本功能的规划提交（包含 spec、任务卡、`D-071` 与 `GLOSSARY.md` 更新，提交哈希待 lead 记录）。候选 02 的读取器边界已由 D-070 记录，本次不重开。
- 结构证据：八个 `append_*_section` 均为逐字相同的 6 行 pass-through；heading 字面量分布在 7 个 `SECTION_TITLE`、`ai_business` 内联与 runner 8 处；runner 正常路径 8 段 strip/append 加兜底 8 段重追加；`docs/QUALITY.md` 已记录 `_verify_answer_node` 重复结构“留待后续”。
- 顺序证据（grilling Q1）：固定语料下，若改为“每节 strip→append”，后续 strip 会删掉 growth 的“不构成目标价”等边界措辞并使 `model_claims_removed` 计数变化；若改为“全部 strip 再全部 append”，前四节空行形态会与现状不同。组合 module 的交错顺序与基线固定答案共同把这一行为钉住。
- 现有 `tests/test_*_analysis.py` 的 heading 切片断言不依赖被删除的导出，因此本次无需修改；新增组合测试以固定语料基线断言有序小节结果，不按 heading 切片。
- 全程离线假模型与合成语料；不推送、不改写历史、不调用真实模型/数据库/外部数据源。
