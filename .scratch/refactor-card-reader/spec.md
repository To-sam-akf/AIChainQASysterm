# 证据卡读取器：单股分析共享读取边界

2026-12-15 · 依据架构扫描候选 02（`/tmp/architecture-review-20261215-055427.html`）与 grilling 决定（Q1–Q8）。

## Problem Statement

单股研究的确定性小节由九个模块组成（`ai_business`、六个分析模块与 `investment_framework`），它们都要回答同一组基础问题：一张证据卡的正文是什么、引用编号是什么、它属于公司正式披露还是第三方线索、它是不是本次研究公司的证据、引用应按什么顺序排列。这些事实目前只以 `ai_business` 的私有函数存在：21 个私有名被外部 import，共有 54 处跨模块私有 import，其中 44 处指向 `ai_business` 的读卡函数；引用排序已在四个模块各抄一份；七个 `analyze_*` 还带着一个没有任何调用方传入的 `aliases` 参数（`analyze_market` 原本不接收）。于是 `ai_business` 事实上成了八个模块的隐式基类，读卡规则没有唯一的落点，加一节新的确定性分析就要再抄一遍。

## Solution

给证据卡读取一个有名字的 module：一个冻结的研究范围值与一组纯函数，回答“这张卡是什么、来自哪里、属于谁、如何引用”。九个分析模块改为消费这个接口；`ai_business` 回到普通调用方的位置。读卡文本原语（句子、分句、否定判断、清理）在同一 module 归位，引用排序收成一份，无人使用的 `aliases` 参数删除。重构严格保真：用户可见的小节正文、结构化结果、诊断投影、引用顺序与缺口措辞逐字不变。

## User Stories

1. 作为维护者，我希望读取一张证据卡的正文、引用编号与来源文本时只有一个命名入口，以便新写一节确定性分析时不必去翻 `ai_business` 的私有函数。
2. 作为维护者，我希望判断一张卡是公司正式披露还是第三方线索的规则只住在读取器里，以便来源分类优先级只有一处可改。
3. 作为维护者，我希望“这张卡是否属于本次研究的公司”由读取器结合研究范围判断，以便公司归属规则不与各分析模块的业务判断混在一起。
4. 作为维护者，我希望引用编号的排序只实现一次，以便四份等价副本不再各自漂移。
5. 作为维护者，我希望读卡的句子与分句切分、否定判断和文本清理由同一读取器提供，以便各分析模块只在读取器之上写业务规则。
6. 作为维护者，我希望八个 `analyze_*` 的分析范围参数只包含真实需要的字段，以便接口宽度与实际输入一致。
7. 作为分析者，我希望重构前后的每节正文与结构化结果逐字一致，以便已记录的验收结论不需要改写。
8. 作为复核人，我希望有一份固定语料的保真测试把每节渲染正文与关键结果键钉住，以便迁移是否改变行为一眼可查。
9. 作为复核人，我希望现有全部测试在迁移后继续通过，且只有 import 路径、被删参数和重复实现相关的改动，以便审查集中在搬迁本身。
10. 作为未来的重构者，我希望 `GLOSSARY.md` 定义“证据卡”，以便后续候选（小节组合、期间词表、ledger）共用同一词汇而不各自发明。

## Implementation Decisions

### 1. 模块与接口

新增 `aika/evidence_card.py`，承载证据卡读取。接口为纯函数加一个冻结值；不引入 Reader 类或缓存值对象：

- `SOURCE_COMPANY`、`SOURCE_THIRD_PARTY` 两个来源类别常量随 module 迁移；来源分类函数由 `classify_source` 更名为 `source_class`，语义与优先级链不变。
- 读卡：卡片正文（`card_text`，按既有顺序取 `evidence`、`text`、`evidence_span` 并合并空白）、卡片字段读取（`card_field`，用于读取 `period` 等声明字段）、来源文本、引用编号（`citation`）。
- 引用：引用排序（`citation_order`）与有序去重后的引用列表（`sorted_citations`）。
- 公司归属：`ResearchScope` 承载公司名、公司全称与股票代码；`company_names` 由公司名、全称与公司目录别名组成；`belongs_to` 判定单卡归属；`scope_cards` 过滤本次研究的证据卡。公司目录查询失败时保持现有回退行为。
- 文本原语：`sentences`、`clauses`、`clause_negated`、`clean_clause` 以及清理所需的年份、数字正则常量归入同一 module；只在 `ai_business` 内部使用的否定前缀判断可以留在原处或一并归位，但不得改变行为。

### 2. 调用方与兼容

- 八个分析模块与 `ai_business` 一律改为从 `aika/evidence_card.py` 导入，不再从 `ai_business` 或其它分析模块借用这些名字。
- 不保留旧私有名的兼容再导出；`ai_business` 继续拥有 AI 关联分析业务函数（`analyze_ai_business`、`render_ai_business_section`、`strip_ai_revenue_claims` 等），不再是读取器。
- 只测试 `classify_source` / `SOURCE_*` 的用例改从新 module 导入并改用 `source_class`；其他测试只改 import 路径与删除的 `aliases` 参数。
- `_scope_cards` 的参数改为接受 `ResearchScope`；各 `analyze_*` 内部构造或传递该值。

### 3. 清理范围

- 四个模块（`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）的 `_sorted_citations` 收编为读取器的 `sorted_citations`，删除四份副本。
- 七个接收 `aliases` 的 `analyze_*` 的参数及内部透传删除（`analyze_market` 原本没有该参数；改完后八个函数均不接收）；公司别名仍由读取器经公司目录发现，输出不变。
- 仅迁移本次界面内的读卡函数；仍留在分析模块之间的期间、单位、行情日期与指标私有引用（`financial_analysis`、`market_analysis`、`industry_analysis`、`growth_analysis` 之间的 10 处）留给候选 04 与候选 03，不在本次改动。

### 4. 交付切分

- 卡 01 交付“身份、出处与归属”：新增 `aika/evidence_card.py`（来源常量、`source_class`、读卡、引用、`ResearchScope`、`company_names`、`belongs_to`、`scope_cards`、`sorted_citations`），迁移 `ai_business` 与八个分析模块中属于该集合的引用，删除 `aliases` 参数与四份引用排序副本，并补模块单测与保真测试。
- 卡 02 交付“读卡文本原语归位”：把 `sentences`、`clauses`、`clause_negated`、`clean_clause` 及其正则常量迁入 `aika/evidence_card.py`，更新 `ai_business` 与使用这些原语的模块，删除原私有实现并补单测。
- 卡 02 阻塞于卡 01；每张卡结束都必须全部既有测试通过、工作树干净、已提交。

### 5. 严格保真

- 八个确定性小节的渲染正文（含标题、条目、引用编号、来源、缺口措辞与顺序）、`result.<section>` 键与值、`result.diagnostics` 中对应投影，以及与 03–10 的既有验收口径全部逐字不变。
- 不修改 `schema`、runner、codec、计划与审计规则闭包；不修改 D-062–D-069 的决策文本。
- 不顺手修复已知的期间可比性与同句科目绑定缺陷；不合并 `strip_*_claims` 循环、不集中 heading、不引入 ledger 或渲染器接口。
- 文档更新：`GLOSSARY.md` 已补“证据卡”，`DECISIONS.md` 已加 D-070；卡 01 负责 `ARCHITECTURE.md` 与 `QUALITY.md` 的记录；卡 02 追加批次记录；两张卡各自勾选验收项并在 Comments 记录行为、命令、测试计数与未验证范围。
- 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES` 与 `docs/project-tracking/init.sh` 的 `directed_tests`。

## Testing Decisions

- 测试只通过公开 interface 断言外部可观察行为：读取器的公开函数、`analyze_*`、`render_*`、`strip_*` 与会话入口；不 import 新的私有名，不互相 import 测试模块的工具。
- 保真测试先在基线上写绿：用固定合成语料调用八个 `analyze_*` 与 `render_*`，把每节正文与结构化结果序列化钉成精确期望，再迁移代码并保持逐字相同。它不依赖任何将被移除的私有名。
- `tests/test_evidence_card.py` 覆盖：来源分类的优先顺序与回退、`card_text` 的回退顺序、`ResearchScope` 归属判定与范围过滤、引用排序与去重、`company_names` 的目录别名与回退；卡 02 追加四种文本原语的行为用例。
- 既有测试只做 import 路径、`aliases` 删除与 `source_class` 改名相关调整；任何行为断言不得放宽或删除。若有测试必须调整，须在卡 Comments 说明原因并保持断言意图。
- 单卡验收：新测试文件与直接受影响的既有测试定向通过、`git diff --check` 通过；卡 02 额外确认 `ai_business` 私有读卡名在仓库内已无跨模块引用，且剩余跨模块私有引用只属于未纳入本次的期间/单位/行情/指标类。
- 批次收尾：`/code-review` 以本批基线 `9e9d85e` 为固定点做双轴审查与修复，随后 `init.sh check`、`init.sh test`；浏览器投资研究子集（`-k "investment_"`，隔离 Vite 5179）至少复验一次，记录实际结果与未验证范围。
- 全程离线假模型、合成语料与 API 拦截浏览器用例；不连接真实模型、数据库或外部数据源。

## Out of Scope

- 架构扫描的其它候选：01 小节追加器组合、03 研究 ledger、04 期间与金额词表、05 渲染器核验接口、06 DTO 可选字段自声明。
- 既有已知缺陷：同年不同季度被按期间标签判不可比、同句多科目金额绑定、问句含“指标”触发计划层覆盖格、`strip_*_claims` 循环重复、heading 字面量三处重复、分析模块间的期间/单位/行情日期私有引用。
- 任何用户可见内容、API、结构化结果键或行为变化；11/12 工单；真实数据源与真实模型验收。

## Further Notes

- 扫描基线 `bf88bc6`，实现基线（含规格与任务卡提交）`9e9d85e`；扫描报告 `/tmp/architecture-review-20261215-055427.html`（候选 02 为 Top recommendation，建议次序 02 → 01 → 04 → 03 → 05，06 随时）。
- 结构证据：跨模块 `from … import` 65 条，其中指向 `ai_business` 55 条；私有 54 处（44 处为读卡函数，10 处为期间/单位/行情/指标）；`_card_text`、`_citation`、`_citation_order`、`_source_text` 各被 7 个模块借用。
- 两张卡以全新上下文子代理串行实现，末尾统一审查；不推送、不改写历史。
