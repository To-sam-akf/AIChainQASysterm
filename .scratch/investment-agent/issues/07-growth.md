# 07: 竞争与成长分析

**What to build:** 结合公司、财务和行业证据解释竞争优势与增长限制。

**Blocked by:** [03 公司业务与 AI 关联分析](03-business.md)、[04 财务分析与确定性计算](04-finance.md)、[05 行业景气分析](05-industry.md)

**Status:** ready-for-agent

- [x] 逐项展示需求、订单、收入和利润的联系及依据，区分事实与推断。
- [x] 行业增长但公司订单缺证时标明断点，展示竞争风险与反证。
- [x] 通过会话入口演示上述行为，记录用户可见结果及验收证据。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。会话入口提交单股研究后，在“财务与确定性计算”小节之后追加确定性的“经营、竞争与成长”小节，并在 `result.growth_analysis` 与 `result.diagnostics.growth_analysis` 保存结构化结果；小节在核验、答案覆盖与发布合同之前生成，因此回答、SSE `final`、会话 GET、任务研究快照及 Markdown/JSON 导出使用同一正文。四个环节按“需求 → 订单 → 收入 → 利润”逐项展示并标注性质：需求（事实）取自已生成的行业景气分析，只使用同指标、同发布机构、同统计口径的两期观察值；订单（事实）取公司正式披露中不含风险/反向措辞的订单、中标、合同与交付语句，并移除金额以免把未核验数字写成事实；收入与利润（计算）取自确定性财务分析的原值与方向。收入/利润只写原值、期间与方向，百分比与公式留在“财务与确定性计算”小节，避免重复的无公式计算触发既有数值核验。环节之间的“联系”一律标为推断，只陈述已核验事实的方向关系，不构成因果证明。

第一项验收（逐项展示联系与依据、区分事实与推断）：合成语料“据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。……第四季度……1,500万台。”加公司年报（业务与产业链、新签订单/在手订单/批量交付、2024 年度营业收入 1 亿元 → 2025 年度 12,000 万元、归母净利润 5,000 万元 → 8,000 万元、竞争与毛利率压力）在会话入口显示“需求（事实）：行业景气指标‘AI服务器出货量’上升（同指标、同发布机构、同统计口径）；发布机构：国家统计局；统计口径：中国大陆、规模以上。期间与可比值：2025年第三季度 1,200万台 [E2]；2025年第四季度 1,500万台 [E2]”“订单（事实）：公司正式披露：公司新签订单持续增加；在手订单充足 [E1]”“收入（计算）：2024年度 1亿元（10,000万元） → 2025年度 12,000万元，同期方向：增长（公式与复算见“财务与确定性计算”小节） [E1]”“利润（计算）：2024年度 5,000万元 → 2025年度 8,000万元，同期方向：增长”以及“联系（推断）”三条：“不构成需求转化为订单的因果证明”“公开证据无法确认收入增量全部来自这些订单”“不能仅据此确认利润变化来自收入变化”。结构化链为 `demand.status=up`、`order.status=evidence`、`revenue/profit.status=computed` 且方向为增长，`links[*].kind=inference`、`links[*].status=linked`、`breakpoints=[]`；`diagnostics.growth_analysis` 另存链路状态、联系状态、断点/风险/反向证据计数与模型清理数。

第二项验收（行业增长但公司订单缺证时标明断点，展示竞争风险与反证）：同一行业增长语料下，公司年报有业务与财务但无订单证据时，回答显示“断点与增长限制：行业需求上升但缺少公司订单证据，无法确认需求传导至订单；待验证：新签订单、在手订单、中标或供货合同。”且“订单（事实）：缺少公司正式披露的订单证据”“资料缺口：缺少公司正式披露的订单证据”，同时分列“竞争风险（公司正式披露）：公司面临市场竞争加剧和价格战风险 [E1]（来源：2025年年度报告）”与“反向证据（公司正式披露）：毛利率存在下降压力 [E1]”，`links` 中 `demand→order` 为 `breakpoint`、`diagnostics.breakpoint_count>=1`。补充边界：行业指标只有单期时需求标“方向未确认”（`demand.status=no_direction`）而公司与财务事实保留，不以单期数据断言行业增长；收入增长而利润下降时记为反向断点“收入未同步转化为利润，利润端存在反向证据”；缺少财务数据时保留小节并报“缺少可复算的收入/利润同期变化”缺口；第三方研报的订单/供货句只列为“订单（第三方线索，不作为公司事实）”，不提升为公司事实；没有竞争/反向证据时只报“本次可用证据中未检索到相关披露，不能据此认为不存在”，不把未披露解释为不存在；订单句中的金额（如“5亿元”）被移除，不写入未核验金额；模型自行写出的“建议买入，目标价 50 元 / 上涨概率 70% / 成长评分 85 分 / 订单增长 30%”在追加小节前被移除（`model_claims_removed=4`），确定性小节保留；分析时点 2026-04-10 不显示 2026-04-11 发布的行业统计（需求记为缺口），2026-04-12 可见。

第三项验收（通过会话入口演示并记录用户可见结果及验收证据）：`tests/test_growth_analysis.py` 共 13 passed，覆盖同步 `/messages`、流式 `/messages/stream`、GET 会话、任务研究快照、`export?format=md|json` 共用同一正文，四环节性质与三条推断联系、需求上升缺订单断点、需求方向未确认、收入增长利润下降反向断点、财务缺失、第三方订单线索、模型建议/概率/评分/订单增速清理、时点前后、普通研究不追加小节、无风险证据缺口、订单金额不伪造，渲染小节经 `verify_answer_support` 核验为 pass 且 `claims_safe` 通过。直接受影响的既有会话/分析用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py` 连同新文件 96 passed；其中 `test_financial_analysis.py::test_missing_financial_data_is_reported_as_a_gap` 原先把“财务小节之后到全文末尾”整体当作财务小节来断言不含“增长”，新增合法小节后该切片扩大到成长小节，改为按下一个 `## ` 标题截断以只断言财务小节本身（断言意图不变）。运行/图执行定向 `tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 60 passed；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 134 passed。浏览器在隔离 Vite 5179（`npm --prefix web run dev -- --host 127.0.0.1 --port 5179 --strictPort`，未触碰既有 5174 服务，跑完已停止）运行投资研究相关用例 `-k "investment_"` 6 passed，含新增 `test_investment_growth_section_is_visible_and_survives_refresh`，确认回答区显示四环节与性质标签、推断联系、断点与增长限制、竞争风险与反向证据、方法边界且刷新后仍可见（拦截 API，不替代真实后端验收）。`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动未跑前端 lint/build。未验证真实订单/合同披露句式与合同履约、真实数据源、真实模型质量、订单金额与合同执行口径的确定性核验，以及结构化 `result.growth_analysis` 的独立 UI 面板；需求方向依赖既有行业景气分析，因此其机构白名单与两期同口径局限同样适用；本卡未重构四个模块重复的 `strip_*_claims` 循环与 `ai_business` 私有辅助复用。
