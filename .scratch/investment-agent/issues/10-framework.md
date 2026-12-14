# 10: 用户投资框架接入

**What to build:** 按用户指定的单个版本解释规则如何影响结论。

**Blocked by:** [09 投资研究结论与多空情景](09-judgment.md)

**Status:** ready-for-agent

- [x] 未选使用通用研究模板，选定后逐条显示依据和未满足条件，四个研究维度独立，不混合评分。
- [x] 缺失配对字段、未知或不适用版本返回 422。冻结规则快照，升级后原任务仍使用原版本。
- [x] 通过会话入口演示上述行为，记录用户可见结果及验收证据。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。会话消息入口的 `investment_research` 新增可选 `framework_id` 与 `framework_version`（必须同时提供或同时省略，省略时使用通用研究模板）；准入时把解析后的版本定义深拷贝为规则快照写入 `investment_research.framework`。`stock_entry` 只解析一次，未知标识、未知版本与已退役版本分别抛出 `UnknownFramework`/`NotApplicableFramework` 并由 HTTP 入口映射为 422，任务不会创建；同一 `request_id` 重试返回原任务，改变框架参数触发 409。`aika/investment_framework.py` 在 `verify_answer` 阶段于“投资研究结论与多空情景”之后追加确定性的“投资框架与规则适用”小节，只读取冻结快照、不回查注册表，因此后续注册表升级、修正或退役不影响已受理任务；旧任务缺少该字段时按通用模板读取。结构化结果保存在 `result.framework_analysis` 与 `result.diagnostics.framework_analysis`；小节在核验、覆盖与发布合同之前生成，回答、SSE `final`、会话 GET、任务研究快照与 Markdown/JSON 导出共用同一正文。四个研究维度（行业主题、投资风格/因子、公司属性、行业景气度）分别记录、互不折算；规则只说明结论在所选版本下的适用范围与待验证条件，不改变确定性判断方向，不生成跨维度总分或策略评分，也不输出目标价、收益概率或交易建议。注册表首期提供活跃版本 `ai-chain-growth@v1`（行业主题、营业收入与归母净利润同期增长、民营企业属性、行业景气方向上升四条规则）与已退役 `@v0`（保留用于历史任务回看与不适用版本验收）。

第一项验收（未选使用通用研究模板，选定后逐条显示依据和未满足条件，四个研究维度独立，不混合评分）：未提交框架参数的会话入口回答显示“框架：未选择，使用通用研究模板”“通用研究模板：是（透明呈现事实、推断与资料缺口，不作为经过验证的投资策略）”以及“### 行业主题”“### 投资风格/因子”“### 公司属性”“### 行业景气度”四个独立维度，结构化 `template_mode=generic`、`framework={}`、`composite_score=None`、`dimensions` 顺序固定。选择 `ai-chain-growth@v1` 后回答显示“框架：AI 算力产业链成长框架（版本：v1，规则快照已冻结）”，每条规则逐条给出“- 规则：……（指标：……）”“- 状态：满足”“- 依据：公司所处产业链环节：AI服务器（来源：公司目录）／营业收入同期方向增长（见“财务与确定性计算”小节）[E1]／公司正式披露：公司属性为民营企业 [E1]（来源：2025年年度报告）／AI服务器出货量方向上升（发布机构：国家统计局；统计口径：中国大陆、规模以上）[E2]”“- 未满足条件：无（已满足）”“- 对结论的影响：该规则已满足：前文结论在该维度上符合框架条件，不改变判断方向”，`rule_count=4`、`met_rule_count=4`、`composite_score=None`，诊断记录 `template_mode=framework`、`framework_id=ai-chain-growth`、`framework_version=v1`、`frozen=true`。平证据与国有企业语料显示“状态：未满足”，仍保留已核验依据并给出条件“需营业收入、归母净利润同期方向均为增长；当前为：营业收入增长、归母净利润持平”“公司属性需为民营企业；公司正式披露为：国有企业”“需至少一项可核验指标在可比期间方向为上升；当前为：AI服务器出货量持平”；缺少财务、公司属性或行业景气证据时显示“状态：证据不足”与“待补充可核验证据”，不以满足填充。

第二项验收（缺失配对字段、未知或不适用版本返回 422；冻结规则快照，升级后原任务仍使用原版本）：仅提交 `framework_id` 或仅提交 `framework_version` 返回 422 且提示“必须同时提供或同时省略”；`missing-framework@v1` 返回 422“未知投资框架”；`ai-chain-growth@v9` 返回 422“未知框架版本”；已退役 `ai-chain-growth@v0` 返回 422“该框架版本不适用”。四类失败均不创建任务（会话 `turns` 为空）。提交 `v1` 后把注册表 `v1` 的定义改名并改写规则文本模拟升级/修正，会话 GET、JSON 导出与任务研究快照仍显示原框架名称、原规则“营业收入与归母净利润同期方向均为增长”与原 `v1` 结果；再把 `v1` 标记为退役，旧任务继续显示“版本：v1，规则快照已冻结”，而新任务选择 `v1` 返回 422；另有直接用例验证 `analyze_framework` 只读冻结快照、注册表改动后仍按原定义评估。

第三项验收（通过会话入口演示并记录用户可见结果及验收证据）：`tests/test_framework_analysis.py` 共 16 passed，覆盖同步 `/messages`、流式 `/messages/stream`、GET 会话、任务研究快照、`export?format=md|json` 共用同一正文、通用模板、逐条依据与未满足条件、四维度独立、证据不足缺口、422 准入（含同步与流式）、`request_id` 幂等与 409 冲突、规则快照冻结与退役回看、模型框架评分/策略得分/概率/目标价/建议清理（`model_claims_removed>=1`）、确定性小节无百分比与评分、渲染小节经 `verify_answer_support` 为 pass 且 `claims_safe` 通过、普通研究不追加小节。直接受影响的既有单股分析套件 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_growth_analysis.py`、`tests/test_valuation_analysis.py`、`tests/test_judgment_analysis.py` 113 passed；入口、时点、数值核验、核验、发布合同、专业问答、研究计划与选证定向（含新文件）`tests/test_framework_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py`、`tests/test_numeric_evidence.py`、`tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 223 passed；运行/图执行定向 `tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 60 passed。浏览器在隔离 Vite 5179（`npm --prefix web run dev -- --host 127.0.0.1 --port 5179 --strictPort`，未触碰既有 5173/5174 服务，跑完已停止）运行投资研究相关用例 `-k "investment_"` 9 passed，含新增 `test_investment_framework_section_is_visible_and_survives_refresh`，确认回答区显示框架与冻结版本、四维度、状态、依据、未满足条件、对结论影响与方法边界且刷新后仍可见（拦截 API，不替代真实后端验收）。`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动未跑前端 lint/build。未验证：Web 端框架选择表单项（当前仍只提交股票与周期，可选框架只能经消息接口传入）、真实用户框架定义与框架编辑器、真实模型质量、真实公司属性披露句式与真实数据源；框架规则只解释结论在所选版本下的适用范围与待验证条件，不改变确定性判断方向，也不构成策略表现、收益概率或交易建议的验证；注册表仅有示例 `ai-chain-growth` 版本，`v0` 作为退役版本仅用于历史任务与 422 验收。
