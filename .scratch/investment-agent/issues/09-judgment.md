# 09: 投资研究结论与多空情景

**What to build:** 综合研究结果，分别呈现中长期基本面和短期事件情景。

**Blocked by:** [06 大盘环境分析](06-market.md)、[07 竞争与成长分析](07-growth.md)、[08 估值依据分析](08-valuation.md)

**Status:** ready-for-agent

- [x] 展示偏多、中性或偏空及高、中、低研究信心，列出依据、反证、触发与失效条件，不给未经校准的概率。
- [x] 验证短期利空与长期改善并存。核心冲突时保留事实并标证据不足，省略受影响方向和信心。
- [x] 通过会话入口演示上述行为，记录用户可见结果及验收证据。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。会话入口提交单股研究后，在“估值依据”小节之后追加确定性的“投资研究结论与多空情景”小节，并在 `result.judgment_analysis` 与 `result.diagnostics.judgment_analysis` 保存结构化结果；小节在核验、答案覆盖与发布合同之前生成，因此回答、SSE `final`、会话 GET、任务研究快照及 Markdown/JSON 导出使用同一正文。分析只综合前文已核验的确定性小节，输出两个独立判断：中长期基本面与短期事件。中长期方向只由行业需求方向（行业景气分析）、营业收入与归母净利润同期方向（确定性财务分析）按确定性符号汇总，AI 业务关联只作覆盖与依据、不单独改变方向；短期方向只由公司正式披露的正面/负面事件汇总，第三方事件线索单列且不参与方向。每个周期展示方向（偏多/中性/偏空）与定性研究信心（高/中/低）并说明覆盖、反证与断点，同时列出依据、反证、触发条件与失效条件；短期事件另列“偏多情景（条件性）/偏空情景（条件性）”，并只引用“大盘环境”小节的方向作为事件背景、不重复点值。只有全部核心方向信号已知且相反方向互相抵消时才输出中性，未知不得用中性填充；同一期间财务数值冲突、同一事件主题正负披露并存、缺少全部方向信号等核心冲突或缺失时，该周期标“证据不足”、省略其方向与信心并保留已核验事实，另一周期不受影响。

第一项验收（展示偏多/中性/偏空及高/中/低信心，列出依据、反证、触发与失效条件，不给未经校准概率）：合成语料（公司主营业务、AI 服务器已批量供货、新签订单与在手订单、2024→2025 年度营业收入 1 亿元→12,000 万元且归母净利润 5,000 万元→8,000 万元；国家统计局两期同口径出货量 1,200 万台→1,500 万台；上证指数两期点值）在会话入口显示“### 中长期基本面”“方向：偏多；研究信心：高”“依据（事实/计算）：……行业景气指标方向上升……营业收入同期方向增长……归母净利润同期方向增长”“反证：本次可用证据中未检索到反证，不能据此认为不存在”“触发条件：……”“失效条件：……”，结构化 `horizons.long_term.signals={demand:up,revenue:增长,profit:增长}`、`confidence=high`；同时显示“### 短期事件”与偏多方向；平证据语料（收入、利润、行业指标均持平）给出“方向：中性；研究信心：中”，证明中性只来自已核验的持平证据而非未知填充。确定性小节不含百分比或概率、目标价与交易建议，仅保留方法边界“不生成跨维度总分、目标价、交易建议或独立大盘预测”；模型写出的“研究结论评分 85 分 / 上涨概率 70% / 目标价 60 元 / 建议买入 / 预计大盘将上涨”在追加小节前移除（`diagnostics.judgment_analysis.model_claims_removed>=1`）而确定性小节保留。

第二项验收（短期利空与长期改善并存；核心冲突时保留事实并标证据不足、省略受影响方向和信心）：收入增长而利润下降的语料加入公司临时公告“部分在手订单被取消”后，中长期仍为偏多（存在利润反向信号，信心降为中），短期为偏空，回答显示“短期利空与长期改善并存：中长期基本面方向为偏多，短期事件方向为偏空；两个周期分属不同维度，不互相抵消，也不合并为单一评分”，`cycle_relation.status=coexist`，并同时渲染偏多与偏空两个条件情景。核心冲突一：同一期间营业收入分别披露 12,000 万元与 13,000 万元时，中长期显示“方向：证据不足；省略方向与研究信心”“原因：核心财务证据在同一期间存在不同数值，可能改变中长期基本面方向”，同时保留“保留的已核验事实”和财务小节中的口径冲突事实，短期判断不受影响。核心冲突二：同一事件主题同时出现“公司公告新签订单持续增加”与“部分在手订单被取消”时，短期标证据不足并保留两条事实，长期判断保留。缺少全部方向信号时两个周期均标证据不足，回答不含“方向：中性”与任何“研究信心：高/中/低”。公告发布于分析时点之后时不进入短期事件（证据层排除），发布后可见。小节用词不使用“风险”以避免无风险披露时触发既有 `risk_support` 硬核验，共用核验、计划与发布闭包未改。

第三项验收（通过会话入口演示并记录用户可见结果及验收证据）：`tests/test_judgment_analysis.py` 共 12 passed，覆盖同步 `/messages`、流式 `/messages/stream`、GET 会话、任务研究快照、`export?format=md|json` 共用同一正文，方向/信心/依据/反证/触发/失效条件、短期利空与长期改善并存、多空情景、中长期核心冲突、短期事件主题冲突、缺失证据不填中性、平证据给中性、截止后事件排除、模型评分/概率/目标价/建议/大盘预测清理、确定性子节无概率与数字、普通研究不追加小节；渲染小节经 `verify_answer_support` 为 pass 且 `claims_safe` 通过。直接受影响的既有会话/分析/数值核验用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_growth_analysis.py`、`tests/test_valuation_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py`、`tests/test_numeric_evidence.py` 连同新文件 186 passed（其中 `test_industry_analysis.py` 四处“方向：”断言改为按“## 行业景气”到下一个 `## ` 标题的小节切片，因为结论小节之后会合法地出现“方向：”，断言意图不变）；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 与运行/图执行定向 `tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 194 passed。浏览器在隔离 Vite 5179（`npm --prefix web run dev -- --host 127.0.0.1 --port 5179 --strictPort`，未触碰既有 5173/5174 服务，跑完已停止）运行投资研究相关用例 `-k "investment_"` 8 passed，含新增 `test_investment_judgment_section_is_visible_and_survives_refresh`（拦截 API，不替代真实后端验收）。`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动未跑前端 lint/build。未验证真实模型质量、真实事件披露句式与真实数据源；短期事件方向依赖关键词识别，未覆盖全部真实公告语气；结构化 `result.judgment_analysis` 暂无独立 UI 面板；用户投资框架（10）对结论的影响仍待实现。
