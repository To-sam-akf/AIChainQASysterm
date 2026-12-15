# 02: runner 接入与 append/heading 导出收口

**What to build:** `_verify_answer_node` 的正常 strip/append 与核验失败重建后的兜底补追加改为调用组合 module（正常一次 `compose_research_answer`，兜底一次 `ensure_research_sections`）；八个 `analyze_*` 仍按原顺序调用，diagnostics 手工投影与各节 `model_claims_removed` 数值不变。八个 section module 删除 `append_*_section`、heading 改为私有（render 首行仍是 heading，七个 `section_title` 值逐字不变，`ai_business` 结果不新增 `section_title`），不保留兼容再导出；runner 与组合 module 不再出现 heading 字面量。严格保真由既有会话入口测试与新增导出缺席/兜底断言钉住，并更新架构与质量批次文档。

**Blocked by:** [01 组合 module 与固定语料组合保真](01-composition-module.md)

**Status:** ready-for-agent

- [x] `_verify_answer_node` 正常路径调用一次 `compose_research_answer`、核验失败重建后的兜底调用一次 `ensure_research_sections`；八节分析计算仍按原顺序，diagnostics 的键、顺序、投影与 `model_claims_removed` 数值不变；资料缺口、覆盖限制、核验、发布与 trace 未改；无研究范围分支不调用组合函数。
- [x] 八个 section module 删除 `append_*_section` 且无兼容再导出；heading 改为私有，render 首行与七个 `section_title` 值逐字不变，`ai_business` 分析结果不新增 `section_title`；`analyze_*`、`render_*`、`strip_*_claims` 保留且行为不变；仓库内无 `append_*_section` 残留、无公开 `SECTION_TITLE`、runner 与组合 module 无 heading 字面量。
- [x] `tests/test_section_composition.py` 追加“不再导出 append/heading”断言与会话级核验失败兜底回归（按规格口径；若该路径无法稳定触发，记录原因并确认兜底由 `ensure_research_sections` 单测覆盖）；既有测试断言不变全部通过，定向测试与 `git diff --check` 通过；更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 本批记录；勾选验收项，在 Comments 记录行为、命令、测试计数与未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。`_verify_answer_node` 仍在原位置按原顺序、原参数调用八个 `analyze_*`（`ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework`），不再导入或调用 `append_*_section` 与 `strip_*_claims`；分析完成后构造八键 `analyses` mapping（`ai_business`、`market`、`industry`、`financial`、`growth`、`valuation`、`judgment`、`framework`），正常路径调用一次 `compose_research_answer` 得到回答与 `claims_removed`；核验失败重建后由一次 `ensure_research_sections(answer, analyses)` 取代原八段 heading 子串重追加；无研究范围分支下 `analyses` 为空，不调用任一组合函数。诊断手工投影的键、顺序、结构与取值来源均未改，只把八节 `model_claims_removed` 改为 `claims_removed.get(<节键>, 0)`；资料缺口、覆盖限制、核验、发布与 trace 未改。八个 section module 删除 `append_*_section` 且无兼容再导出；7 个公开 `SECTION_TITLE` 与 `ai_business` 内联 heading 收为各模块私有 `_HEADING`，`render_*` 首行不变；`analyze_*`、`render_*`、`strip_*_claims` 保留且行为不变，七个 `section_title` 值逐字不变，`ai_business` 分析结果仍无 `section_title`。未引入 ledger/analyze DAG，未修 `strip_*_claims` 内部循环、前四节空行与兜底按 heading 子串判断等已知现状。

第一项验收（runner 接入）：组合模块按固定小节表精确复刻原交错顺序（前四节 strip 后立即追加、后四节先全部 strip 再统一追加），正常路径调用一次、兜底调用一次；无研究范围分支不调用组合函数。既有会话入口断言（同步/流式、GET、任务研究快照、Markdown/JSON 导出、各节 `result.<section>` 与 diagnostics）未改且通过，`tests/fixtures/investment_fidelity.json` 与 `tests/fixtures/section_composition.json` 未改；`model_claims_removed` 数值由组合返回计数提供，与基线一致。

第二项验收（导出收口）：八个模块均已无 `append_*_section` 与公开 heading；`aika/langgraph_runner.py`、`aika/section_composition.py` 无八节 heading 字面量；`ai_business` 分析结果无 `section_title`，其余七节 `section_title` 与 render 首行逐字不变。仓库代码、测试与脚本中 `append_*_section` 仅作为新增缺席断言的期望名出现（无定义、调用或 import 残留）；`SECTION_TITLE` 仅作为新增缺席断言检查的旧公开名出现；历史规格、`D-071` 与工单文本中对旧结构的描述未改。

第三项验收（测试与文档）：`tests/test_section_composition.py` 由 7 条增至 9 条，新增八个 section module 的“不再导出 append/heading”断言与会话级核验失败重建回归。回归用受控模型返回“1. 浪潮信息主营业务为AI服务器 [E1]。2. 浪潮信息 2026 年机柜出货量将达到 999 台 [E1]。”——该数值主张不被任何 `strip_*_claims` 清理，首次核验因 `2026`、`999 台` 无来源失败，`build_evidence_limited_answer` 将回答重建为引用摘录，`ensure_research_sections` 按固定顺序补齐八节；该引用摘录按既有发布合同不计已答覆盖格，任务在 publish 被阻断（`status=blocked`、`报告未通过核验，草稿、证据和缺口已保存`），因此回归通过 verify 阶段持久化检查点断言重建回答：以“回答边界：”开头、`2026`/`999` 不出现、八个 heading 各作为独立行恰好出现一次且位置按固定顺序排列、第二次核验为 `pass`。开始实现前在 `6370fb5` 的临时 worktree 运行这两条新用例：导出缺席断言先红（`append_ai_business_section` 仍存在），会话兜底回归通过；改动后 9 passed。

定向命令（离线环境变量）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_section_composition.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_research_plan.py tests/test_research_selection_audit.py
```

结果 348 passed in 568.47s（0:09:28）：`test_section_composition` 9、`test_investment_fidelity` 1、`test_ai_business` 24、`test_financial_analysis` 19、`test_industry_analysis` 15、`test_market_analysis` 15、`test_growth_analysis` 14、`test_valuation_analysis` 15、`test_judgment_analysis` 13、`test_framework_analysis` 16、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_research_plan` 44、`test_research_selection_audit` 34；既有测试无断言改动。`git diff --check` 通过；`bash -n docs/project-tracking/init.sh` 通过。已更新 `docs/ARCHITECTURE.md`“研究回答小节组合（2026-12-15）”与 `docs/QUALITY.md`“研究回答小节组合批次（2026-12-15）”，记录行为、保真证据、命令、计数与未验证范围。

未验证范围：按批次约定本步未运行全量 `init.sh test`/`init.sh check` 与隔离 Vite 的浏览器投资子集（批次收尾统一执行），`web/` 无改动因此未跑前端 lint/build；未连接真实模型、真实数据源或真实浏览器；会话级重建路径因既有发布合同阻断而无法得到完成态发布正文，兜底补追加由该检查点断言与 `ensure_research_sections` 固定语料单测共同覆盖；`result.diagnostics` 投影未新增永久黄金用例，由既有会话断言与本次定向测试覆盖。

2026-12-15 批次收尾（固定点 `d33bbf4`、审查 HEAD `d2963b6`、收尾基线 `f5c5c65`）：本工单验收通过 Standards 与 Spec 双轴复核，未发现硬违规、缺失或需修复的代码缺陷；审查只读，未产生修复提交。相关提交：本工单实现 `7c0abb4`、工单 01 实现 `2c63c9c`、规划固定点 `d33bbf4`、规划状态提交 `6370fb5`/`d2963b6`/`f5c5c65`。批次全量验证：`init.sh check` 退出 0（1155 passed、29 skipped，1153.50s，约 19:13）；`init.sh test` 退出 0（1585 passed、58 skipped，1161.53s，约 19:21）；两次运行均有 2 条既有 websockets 弃用告警；隔离 Vite 5179 + Chrome 的 `tests/test_research_browser.py -k "investment_"` 9 passed、18 deselected（18.90s，跑完已停 5179）；`git diff --check` 通过；未推送；`web/` 无改动，未跑前端 lint/build。仍未修的观察（未阻塞验收）：runner 删除了 3 条解释 strip 顺序的注释，理由已保留在 `aika/section_composition.py` 的 `_SECTIONS` 注释与交错实现中；`result.diagnostics` 未新增永久黄金用例，由既有会话断言与定向测试覆盖；会话级核验失败兜底回归最终 `status=blocked`（既有发布合同），改从 verify 阶段持久化检查点断言；组合模块重复“缺键/`None` 跳过”逻辑与 `ensure_research_sections` 缺键/`None` 分支缺直接单测，保留为后续小改进。未验证范围与审查结论详见 docs/QUALITY.md「研究回答小节组合批次收尾」。
