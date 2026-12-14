# 08: 估值依据分析

**What to build:** 查看估值方法、输入时点、假设与区间适用条件。

**Blocked by:** [04 财务分析与确定性计算](04-finance.md)

**Status:** ready-for-agent

- [x] 用明确标注的示例方法和冻结输入复算区间上下界，展示来源与假设。
- [x] 缺少方法、必要行情或财务输入时省略区间并列出缺口，示例不自动用于正式研究。
- [x] 通过会话入口演示上述行为，记录用户可见结果及验收证据。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。会话入口提交单股研究后，在“经营、竞争与成长”小节之后追加确定性的“估值依据”小节，并在 `result.valuation_analysis` 与 `result.diagnostics.valuation_analysis` 保存结构化结果；小节在核验、答案覆盖与发布合同之前生成，因此回答、SSE `final`、会话 GET、任务研究快照及 Markdown/JSON 导出使用同一正文。分析只使用分析时点合格证据：方法为明确标注的“市盈率区间示例法”（版本 example-pe-range-v1，`formal_use=false`），财务输入取确定性财务分析中最近一期归母净利润原值（保留所属期、单位、引用与来源），行情输入取分析时点前最近一个带明确日期、来源与引用的总市值行情，区间按“股权价值下界 = 归母净利润 × 15 倍、上界 = × 25 倍”复算；回答同时展示输入时点、当前市盈率（仅作冻结输入对照）、示例假设、区间适用条件、资料缺口与方法边界，并明确示例不自动用于正式研究、不构成目标价、估值结论、高估或低估判断或交易建议。

第一项验收（示例方法与冻结输入复算区间上下界，展示来源与假设）：合成语料“公司 2024 年度归母净利润 5,000 万元、2025 年度归母净利润 10 亿元”加“截至 2026 年 4 月 10 日收盘总市值 500 亿元”在会话入口显示“示例方法：市盈率区间示例法（示例方法，非正式研究结论，版本 example-pe-range-v1）”“输入时点：行情 2026年4月10日；财务 2025年度”“冻结输入（行情，事实）：2026年4月10日 总市值 500亿元 [E2]（来源：A股市场行情日报）”“冻结输入（财务，事实）：2025年度 归属于上市公司股东的净利润 10亿元 [E1]（来源：2025年年度报告）”“当前市盈率（计算）：行情 2026年4月10日 总市值 500亿元 ÷ 财务 2025年度 归母净利润 10亿元 对应 50 倍”“区间复算（示例方法，计算）：下界 2025年度 10亿元 × 15 倍 → 150亿元；上界 2025年度 10亿元 × 25 倍 → 250亿元”以及示例假设（15–25 倍为非市场校准参数）、区间适用条件与“局限：示例倍数区间为非市场校准参数……”；结构化结果为 `method.status=example_defined`、`formal_use=False`、`inputs.market.status=frozen`、`inputs.financial.period=2025年度`、`current_pe.value=50`、`range.status=computed`、`lower.display=150亿元`、`upper.display=250亿元`。为让复算结果通过既有数值核验，`numeric_evidence.valuation_range` 只接受同时声明“示例方法”与“复算”、且财务原值可按明确所属期在引用证据中对齐的“下界/上界 <期间> <原值> × <倍数> 倍 → <结果>”形状；结果不一致记为 unsupported，未声明该形状的算式不被接受，通用 `arithmetic`/`period_change` 不变。

第二项验收（缺少方法、必要行情或财务输入时省略区间并列出缺口，示例不自动用于正式研究）：缺少总市值行情时显示“估值区间（省略）：缺少可核验的行情（总市值）输入，未给出区间”并列出缺口，不显示 150/250 亿元；缺少归母净利润时显示“缺少可核验的归母净利润输入”缺口；归母净利润为负时方法标记 `not_applicable` 并显示“缺少可适用的估值方法：归母净利润为负或为零，市盈率示例方法不适用”；行情缺少日期时显示“行情输入缺少明确日期”；同一日期两个总市值取值时显示“行情输入存在冲突”且不给出区间；卡片在截止前发布但内嵌行情日期晚于分析时点时被排除（`excluded_count=1`，回答只说明排除条数、不显示其取值），只有截止后行情时区间省略；截止前最近一条行情决定输入时点与当前市盈率（2026 年 4 月 8 日 400 亿元对应 40 倍，2026 年 4 月 10 日 500 亿元对应 50 倍）；模型写出的“目标价 60 元 / 合理估值区间 40 至 50 元 / 当前市盈率 30 倍 / 上涨概率 70% / 建议买入”在追加小节前被移除而确定性小节保留（`model_claims_removed` 计数）；普通研究不追加小节。

第三项验收（通过会话入口演示并记录用户可见结果及验收证据）：`tests/test_valuation_analysis.py` 共 15 passed，覆盖同步 `/messages`、流式 `/messages/stream`、GET 会话、任务研究快照、`export?format=md|json` 共用同一正文，示例方法与冻结输入复算、缺失行情/财务、方法不适用、缺日期、同日冲突、截止后行情排除与证据层时点前后、第三方行情来源、模型估值主张清理、普通研究不追加小节；渲染小节经 `verify_answer_support` 为 pass 且 `claims_safe` 通过，`numeric_evidence.valuation_range` 有专门回归。直接受影响的既有会话/分析/数值核验用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_growth_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py`、`tests/test_numeric_evidence.py` 连同新文件 174 passed（其中 `test_market_analysis.py::test_declining_range_reports_a_negative_change_without_a_forecast` 的“预测”断言切片改为按下一个 `## ` 标题截断，因为大盘小节之后新增了合法小节，断言意图不变）；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 134 passed；运行/图执行定向 `tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 60 passed。浏览器在隔离 Vite 5179（`npm --prefix web run dev -- --host 127.0.0.1 --port 5179 --strictPort`，未触碰既有 5174 服务，跑完已停止）运行投资研究相关用例 `-k "investment_"` 7 passed，含新增 `test_investment_valuation_section_is_visible_and_survives_refresh`（拦截 API，不替代真实后端验收）。`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动未跑前端 lint/build。未验证真实行情供应商时间戳与总市值口径、真实数据源、真实模型质量、DCF/可比公司等正式估值方法、结构化 `result.valuation_analysis` 的独立 UI 面板；总市值只接受证据原文直接给出且带明确日期的口径，未解析收盘价×总股本；示例区间为演示用途，不构成正式估值结论。
