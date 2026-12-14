# 06: 大盘环境分析

**What to build:** 在个股报告中了解分析时点的大盘背景。

**Blocked by:** [02 分析时点与证据过滤](02-as-of.md)

**Status:** ready-for-agent

- [x] 以冻结指数序列展示观察区间、来源和变化，排除截止后行情，不给独立大盘预测。
- [x] 分别演示缺行情与服务故障，清楚标明影响，保留其他有效内容。
- [x] 通过会话入口演示上述行为，记录用户可见结果及验收证据。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。会话入口提交单股研究后，在“业务与 AI 业务关联”小节之后、行业景气小节之前追加确定性的“大盘环境”小节，并在 `result.market_analysis` 与 `result.diagnostics.market_analysis` 保存结构化结果；小节在核验、答案覆盖与发布合同之前生成，因此回答、SSE `final`、会话 GET、任务研究快照及 Markdown/JSON 导出使用同一正文。分析只识别明确的 A 股宽基指数名称（上证指数/深证成指/创业板指/沪深300 等，指数简称单独归一，不合并不同指数）与证据原文中带明确日期的收盘点值，按“同一指数、按日期排序”的冻结序列展示观察区间、每个观察值与来源/引用，并只对区间首尾给出已发生的点值变化（差值四舍五入到 0.01 点及上升/下降/持平方向；百分比只保存在结构化结果，不写入回答，避免无来源计算值触发既有数值核验失败）。

第一项验收（冻结序列、来源、变化、排除截止后行情、不给独立预测）：合成语料“2026年4月8日…3,150.20点；4月9日…3,180.55点；4月10日…3,215.43点”在会话入口显示“指数：上证指数”“观察区间：2026年4月8日 至 2026年4月10日”“指数序列：…”（逐项带引用）、“区间变化：3,150.20点 → 3,215.43点，变化 +65.23 点（上升）；仅描述区间内已发生行情”“来源：A股市场行情日报”及方法边界“不生成点位预测、涨跌判断或投资建议”；结构化结果为 `window`、`observations`、`change.status=range`、`direction=up`、`absolute=+65.23`、`percent=2.07`、`percent_label=+2.07%`、`frozen=true`。下降样本显示“变化 -150.00 点（下降）”，结构化 `percent=-4.55`。单期只有“区间变化缺口：只有单期行情，不能计算区间变化”；同一日期两个取值记为冲突且不计算变化；缺来源或日期的行情只保留事实并记缺口。截止后行情双重排除：证据层在 2026-04-10T18:00 前不显示 2026-04-11 16:00 发布的数据、2026-04-12 可见；即使卡片已在截止前发布，其中晚于分析时点的行情日期也会从序列排除（`excluded_count=1`），回答只写“已排除晚于分析时点的行情记录 1 条…”，结构化结果不含该日期与取值。模型写出的“预计上证指数将涨至4,000点，建议买入”“上证指数收于4,500点”被移除（`model_claims_removed=2`），与序列一致的“上证指数收于3,215.43点”保留；证据中的预测句（“预计…4,000点”）不被当作已发生行情。

第二项验收（缺行情与服务故障分别演示、保留其他有效内容）：缺行情时只显示“资料缺口：缺少可核验的大盘指数行情”“影响：无法说明分析时点的大盘背景，其他分析内容仍予保留”，业务小节仍保留，不伪造指数或行情数字；服务故障时用选中但读取失败的 csv 图后端真实触发检索失败（`RuntimeError` 被既有检索边界归一为 `service_unavailable`），回答显示“服务故障：csv 检索服务不可用（service_unavailable）；影响：本次行情证据可能不完整，未以推测指数或行情数字填充，其他有效内容保留”，仍保留已取得的 3,215.43点 与业务小节；`diagnostics.retrieval_outcomes` 与 `research_outputs.evidence_gaps` 同时记录 `service_unavailable`，回答不出现 provider 异常正文。

用户可见结果与验收证据：`tests/test_market_analysis.py` 共 14 passed，覆盖冻结序列/观察区间/来源/点值变化、下降样本、单期、同日冲突、卡片内截止后行情排除、证据层时点前后、缺行情、服务故障、模型预测清理、证据预测句、缺来源、渲染小节通过 `verify_answer_support`/`claims_safe`、普通研究不追加小节、同步与流式会话入口、GET、任务研究快照及 Markdown/JSON 导出。直接受影响的既有会话/分析用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py` 连同新文件 82 passed；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 134 passed；浏览器在隔离 Vite 5179 运行投资研究相关用例 `-k "investment_"` 5 passed（含新增 `test_investment_market_section_is_visible_and_survives_refresh`，确认回答区显示观察区间、指数序列、点值变化、来源、排除说明、服务故障与方法边界且刷新后仍可见；拦截 API，不替代真实后端验收）；`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`，`web/` 无改动未跑前端 lint/build。未验证真实行情供应商时间戳与复权/停牌口径、交易日历、真实模型质量、结构化 `result.market_analysis` 的独立 UI 面板；百分比仅存于结构化结果，回答只给点值变化与方向。

2026-12-15 批次收尾审查（固定点 8f24467）：本工单三项验收复核通过；审查发现并修复“同一句多个指数名时点值可能被借用给背景提及的指数”，新增回归用例后本模块 15 passed；全量 `init.sh check`（1075 passed、29 skipped）与 `init.sh test`（1505 passed、54 skipped）退出 0，`git diff --check` 通过。审查修复与未修范围见 docs/QUALITY.md「单股研究批次收尾」。
