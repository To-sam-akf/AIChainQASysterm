# 02: 读卡文本原语归位

**What to build:** 读卡用的句子切分、分句、否定判断与文本清理（连同清理依赖的年份/数字正则）迁入证据卡读取 module；`ai_business` 与借用这些原语的分析模块改用新入口，原私有实现删除，行为逐字不变。

**Blocked by:** [01 证据卡身份、出处与归属读取器](01-card-identity.md)

**Status:** ready-for-agent

- [x] 文本原语与常量迁入证据卡读取 module，`ai_business` 与相关分析模块从新 module 导入，旧私有实现删除；`ai_business` 私有读卡名在仓库内不再有跨模块引用，剩余跨模块私有引用仅为未纳入本次的期间/单位/行情/指标类。
- [x] 文本原语补行为用例，保真测试保持逐字一致，所有既有测试通过（仅 import 调整）。
- [x] 通过会话入口演示行为不变并记录验收证据：勾选本卡、追加 Comments、追加 `ARCHITECTURE.md` / `QUALITY.md` 批次记录，登记新测试模块。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。读卡文本原语归位：`ai_business` 的 `_sentences`、`_clauses`、`_clause_negated`、`_clean_clause` 迁入 `aika/evidence_card.py`，改为公开函数 `sentences`、`clauses`、`clause_negated`、`clean_clause`；清理依赖的 `YEAR_TOKEN`、`NUMBER_TOKEN`、`BARE_NUMBER` 三个正则常量一并迁入，切分/清理规则与输出逐字不变（句末标点与换行切句、中英文逗号分句、否定短语判断、Markdown 标记/年份/数字/尾随连接词清理）。`ai_business` 删除上述原私有实现与常量、不保留兼容再导出，只保留仅在内部使用的否定前缀判断 `_negated_before` 与期间解析用 `PERIOD_YEAR`；`ai_business`、`growth_analysis`、`valuation_analysis`、`judgment_analysis` 均改为从 `aika.evidence_card` 导入文本原语（`growth_analysis` 仍从 `ai_business` 导入公开业务词表 `RISK_TERMS`）。`market_analysis` 自有的 `_sentences` 是按字符区间返回的行情句切分器，不是本次迁移的读卡原语，保持原状。迁移后 `ai_business` 已无跨模块私有引用（AST 检查），分析模块间剩余 10 处私有引用均为未纳入本次的期间/单位/行情日期/指标类：`growth_analysis`→`industry_analysis` 2 处、`industry_analysis`→`financial_analysis` 1 处、`judgment_analysis`→`growth_analysis` 1 处、`valuation_analysis`→`financial_analysis` 3 处、`valuation_analysis`→`market_analysis` 3 处，按规格留给候选 03/04。

第一项验收（文本原语迁移与清理）：`tests/test_evidence_card.py` 由 8 条增至 12 条，新增 `sentences`、`clauses`、`clause_negated`、`clean_clause` 四种原语的行为用例，覆盖终止标点/换行切分与空段丢弃、中英文逗号分句、否定短语与肯定句区分（含“尚未形成”等既有口径）、Markdown/竖线/年份/带单位数字/千分位/百分比/裸数字/尾随连接词清理及空输入。先写用例在迁移前跑红（`ImportError`：新公开名尚未存在），迁移后转绿；保真测试未改断言，迁移前基线 `9d3bfe0` 上 `tests/test_evidence_card.py` + `tests/test_investment_fidelity.py` 9 passed，迁移后 13 passed。

第二项验收（保真与既有测试）：固定合成语料保真测试 `tests/test_investment_fidelity.py` 沿用卡 01 的 `tests/fixtures/investment_fidelity.json`，只 import 公开 `analyze_*`/`render_*`，不引用任何被移除的私有名；迁移前在 `9d3bfe0` 上复跑 18 个定向文件 347 passed（含保真 1 与 evidence_card 8），迁移后同一命令 351 passed（含保真 1、evidence_card 12），八个确定性小节渲染正文与排序后 JSON 结构化结果逐字一致。既有测试未做任何调整（文本原语原本没有测试从 `ai_business` 导入；无断言放宽或删除、无 import 改动），全部通过；既有会话入口用例未改断言通过，覆盖同步 `/messages`、流式 `/messages/stream`、会话 GET、任务研究快照、`export?format=md|json` 共享正文，以及各小节 `result.<section>` 与诊断断言（`test_ai_business` 24、`test_financial_analysis` 19、`test_industry_analysis` 15、`test_market_analysis` 15、`test_growth_analysis` 14、`test_valuation_analysis` 15、`test_judgment_analysis` 13、`test_framework_analysis` 16）。

第三项验收（会话入口、文档与登记）：上述会话入口用例经 `build_stock_session`/`submit_stock_turn` 走公开会话入口，文本原语通过 `ai_business`/`growth_analysis`/`valuation_analysis`/`judgment_analysis` 进入用户可见小节，行为未变；本卡未新增测试模块，`tests/test_evidence_card.py` 与 `tests/test_investment_fidelity.py` 已在卡 01 登记于 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`，登记保持有效无需改动。已追加 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 卡 02 批次记录；本卡仅勾选验收项并追加本 Comments，未改动 01 卡既有验收结论。

定向命令：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_evidence_card.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_research_plan.py tests/test_research_selection_audit.py
```

结果 351 passed；`git diff --check` 通过。受影响的测试调整：无既有测试改动；仅 `tests/test_evidence_card.py` 新增 4 条行为用例并增加对应公开名 import。

未验证范围与边界：按批次约定本步未运行全量 `init.sh test`（批次结束统一执行）；`web/` 无改动，未跑前端 lint/build 与浏览器投资子集；未连接真实数据源、真实模型或验证真实浏览器；未顺手修已知期间可比性、同句科目绑定、`strip_*_claims` 循环重复、heading 重复与 `market_analysis` 行情日期私有引用等范围外事项；文本原语与保真测试为离线合成语料验证，不等于真实公告语气覆盖。

2026-12-15 批次收尾审查（固定点 9e9d85e）：本工单三项验收复核通过，未发现需修复的代码缺陷。文本原语与旧私有实现在 314 段随机/边界文本上输出一致；`ai_business` 已无跨模块私有引用，分析模块间剩余 10 处私有引用均为未纳入的期间/单位/行情日期/指标类；四份 `_sorted_citations` 与旧私有实现已删除，八个 `analyze_*` 均不接收 `aliases`。保真 fixture 与基线逐字一致；全量 `init.sh check`（1146 passed、29 skipped）与 `init.sh test`（1576 passed、58 skipped）退出 0，`git diff --check` 通过，隔离 Vite 5179 浏览器投资子集 `-k "investment_"` 9 passed、18 deselected、0 skipped。审查观察与未验证范围见 docs/QUALITY.md「证据卡读取器批次收尾」。
