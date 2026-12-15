# 02: 八节 renderer 迁移到研究行

**What to build:** 把八个确定性小节 `render_*_section` 的**全部证据/结果/推断/缺口/说明型行**迁移到 `research_rows` 的行构造器与引用/来源/声明式计算辅助：事实行、计算行、推断/条件行、缺口行、说明/边界行，内联依据项、观察值文本、`[E#]` 引用与 `（来源：…）` 来源尾，财务期间变化与估值区间两种声明式可复算行。标题、前言、`###` 子标题、分组标签、框架规则/情景外壳、空行与排列顺序仍留在各小节；`render_*_section(analysis)` 公开签名不变，八节渲染正文与 `result.<section>`/诊断/引用顺序/缺口措辞逐字不变。先向 `tests/test_research_rows.py` 追加 renderer 结构断言（红：八节仍手写引用/来源尾与声明形状），再逐节迁移至绿；本卡保留全部 8 个旧兼容测试与四份 fidelity fixture（不改断言/fixture），不删测试、不改分析判定/结果/组合/核验/发布/`strip_*_claims`/runner/台账。

**Blocked by:** [01 研究行词表与格式函数模块](01-research-rows-module.md)

**Status:** ready-for-agent

- [ ] 先向 `tests/test_research_rows.py` 追加结构断言并见红：八节模块不再自行拼接 `（来源：…）` 与 `[E…]` 引用尾（`strip_*_claims` 中识别 `[E#]` 的正则除外）；`公式：`/`区间复算` 声明形状字面量只出现在 `research_rows`；八节模块导入 `aika.research_rows` 并调用行构造器/引用尾辅助；行模块仍零 `aika` 导入、不含 `## ` heading。断言须稳定且不误伤 strip 正则（实现可用 AST 或等价源码谓词，并在 Comments 记录判定方式）。
- [ ] 逐节迁移 `aika/ai_business.py`、`aika/financial_analysis.py`、`aika/industry_analysis.py`、`aika/market_analysis.py`、`aika/growth_analysis.py`、`aika/valuation_analysis.py`、`aika/judgment_analysis.py`、`aika/investment_framework.py` 的渲染路径：证据事实用 `fact_row`；方向/点数/PE/规则状态等派生结果用 `calculation_row`；财务 computed 指标用 `period_change_rows`；估值 computed 区间用 `valuation_range_row`；成长链“联系（推断）”与 judgment 条件情景用 `inference_row`；`资料缺口`/`趋势缺口`/`区间变化缺口` 与 ai_business 裸缺口语义用 `gap_row`；方法边界、估值方法/假设/条件/局限/输入时点、框架元数据与规则字段、判断信心依据/触发/失效/周期关系等用 `note_row`；内联依据项、事件文本、观察值/序列条目用 `cited_item` 与 `source_tail` 组合；`公式：`/`区间复算` 形状不得在 renderer 重新实现。各节特殊点按规格第 3 节：ai_business 裸缺口；financial 指标多状态分支；industry `caliber_text` 与嵌套行；market 区间变化/缺口标签与序列；growth `风险` 只出现在带证据事实行、`（事实）/（计算）/（推断）` 标签保真；valuation 方法块/冻结输入/当前市盈率/区间；judgment `###` 子标题与条件情景/内联项；framework 规则/依据/记录块。
- [ ] 标题/前言/`###`/分组标签/框架规则与情景外壳/空行与顺序留在小节；`render_*_section`、`analyze_*`、`strip_*_claims` 公开签名与行为不变；不读证据卡、不把分析判定/结果构造/诊断投影/草稿清理/组合/核验/发布职责迁入行模块；不修改 `verification.py`、`research_publication.py`、`numeric_evidence.py`、`section_composition.py`、runner、台账、发布合同与 Web。
- [ ] 严格保真：`tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json`、`research_ledger.json` 与既有断言不改；八节渲染正文、`result.<section>` 键值/顺序、紧凑诊断、`model_claims_removed`、引用顺序与缺口措辞逐字不变；8 个旧兼容测试与既有小节行为测试继续通过（本卡不删除它们）。
- [ ] 结构断言转绿；定向离线测试（八节测试 `test_ai_business`、`test_financial_analysis`、`test_industry_analysis`、`test_market_analysis`、`test_growth_analysis`、`test_valuation_analysis`、`test_judgment_analysis`、`test_framework_analysis`；`test_investment_fidelity`、`test_section_composition`、`test_comparability_fidelity`、`test_research_ledger`、`test_research_rows`）通过、`git diff --check` 通过；勾选验收项并在 Comments 记录结构断言红绿、逐节迁移与特殊保真点、命令与计数、未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments
