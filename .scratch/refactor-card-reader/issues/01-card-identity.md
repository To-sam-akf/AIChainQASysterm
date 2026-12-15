# 01: 证据卡身份、出处与归属读取器

**What to build:** 证据卡的正文、字段读取、引用编号与排序、来源类别、公司归属与范围过滤由一个命名 module 提供；九个单股分析模块改用该 module，旧私有入口、四份引用排序副本与无人使用的 `aliases` 参数消失，行为逐字不变。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] 新增证据卡读取 module 与 `ResearchScope`，迁移身份/出处/来源分类/公司归属/有序引用；`ai_business` 的读卡私有名不再被其它模块引用，`classify_source` 更名 `source_class`，四份引用排序收为一份；八个 `analyze_*` 不再接收 `aliases`。
- [x] 写入固定语料的保真测试，钉住八个确定性小节正文与结构化结果；迁移前后逐字一致，所有既有测试（仅 import 与改名/删参调整）通过。
- [x] 通过会话入口演示行为不变并记录验收证据：勾选本卡、追加 Comments、更新 `ARCHITECTURE.md` / `QUALITY.md`，登记新测试模块。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。新增 `aika/evidence_card.py`，以纯函数加冻结 `ResearchScope(company, full_name, stock_code)` 提供证据卡读取边界：`SOURCE_COMPANY`/`SOURCE_THIRD_PARTY`、`source_class`（原 `ai_business.classify_source`，`source_type` → `kind` → `report_id` → 标题 → `source_tier`/`kind=graph` → 末级第三方回退的优先级链不变）、`card_field`（原 `_attr`）、`card_text`、`source_text`、`citation`、`citation_order`、`sorted_citations`、`company_names`、`belongs_to`、`scope_cards`。来源分类常量与标题/报告 ID 规则一并迁入；`ai_business` 与 `financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework` 均改为从新模块导入，旧私有读卡名不再跨模块引用，也没有兼容再导出；`ai_business` 继续只拥有 AI 关联分析业务函数。四份 `_sorted_citations` 副本删除并收为 `sorted_citations`；`analyze_ai_business`、`analyze_financials`、`analyze_industry`、`analyze_growth`、`analyze_valuation`、`analyze_judgment`、`analyze_framework` 删除无人传入的 `aliases` 参数及内部透传（`analyze_market` 原有签名不含该参数，保持不接收；八个 `analyze_*` 现在都不接收 `aliases`）。公司归属通过 `ResearchScope` 交给 `scope_cards`/`belongs_to`：`company_names` 由公司名、全称与公司目录别名组成，目录查询失败时回退到公司名与全称；`industry_analysis` 的公司指标排除改用 `company_names(scope)`；`market_analysis` 仍按既有语义读取全部证据卡，并构造冻结身份用于结果字段。读卡文本原语（`_sentences`/`_clauses`/`_clause_negated`/`_clean_clause` 与年份/数字正则）按工单切分仍留在 `ai_business`，由卡 02 迁移；期间、单位、行情日期与指标类跨模块私有引用未动。

第一项验收（身份/出处/来源分类/公司归属/有序引用迁移与清理）：`tests/test_evidence_card.py` 覆盖来源分类优先级与回退（`source_type` 优先、图类 kind、报告 ID、第三方/正式标题、`source_tier`、默认第三方）、`card_field`/`card_text`/`source_text`/`citation` 的回退与 Mapping/属性对象读取、`citation_order` 与 `sorted_citations` 的数值排序去重（E1、E2、E10）、`company_names` 的目录别名与失败回退、`ResearchScope` 冻结、`belongs_to` 的公司字段/正文/标题/来源判定，以及 `scope_cards` 对生成器输入与顺序的保留。保真测试的合成语料含别名公司卡、无公司字段按正文归属卡、第三方线索、官方与第三方行业指标、大盘行情与截止后排除、其他公司排除、引用编号 E10，迁移前已覆盖公司别名与范围过滤路径。

第二项验收（固定语料保真测试与既有测试通过）：先在基线 `9e9d85e` 上创建固定语料保真测试并跑绿，再开始迁移。语料为 9 张 `EvidenceCard` 与一个行情服务失败项，调用八个 `analyze_*`、`render_*` 与 `resolve_framework("ai-chain-growth", "v1")`；八个确定性小节的渲染正文与 `json.dumps(..., ensure_ascii=False, sort_keys=True)` 结构化结果在迁移前捕获到 `tests/fixtures/investment_fidelity.json`，迁移后 `tests/test_investment_fidelity.py` 逐字通过（包括八个确定性小节的渲染正文、结构化结果键值、引用顺序与缺口措辞）。保真测试只 import 公开入口，不引用任何将被移除的私有名；新测试不互相 import 工具。既有测试仅做一处机械调整：`tests/test_ai_business.py::test_source_type_classification_and_fallbacks` 的来源分类 import 改从 `aika.evidence_card` 并改用 `source_class`，六条断言逐条保持原意图，未放宽或删除任何断言；其余既有测试无需改动。新测试模块已登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。

第三项验收（会话入口行为不变与验收证据）：既有会话入口用例未改断言全部通过，覆盖同步 `/messages`、流式 `/messages/stream`、会话 GET、任务研究快照、`export?format=md|json` 共享正文，以及各小节 `result.<section>` 与诊断断言：`tests/test_ai_business.py` 24、`tests/test_financial_analysis.py` 19、`tests/test_industry_analysis.py` 15、`tests/test_market_analysis.py` 15、`tests/test_growth_analysis.py` 14、`tests/test_valuation_analysis.py` 15、`tests/test_judgment_analysis.py` 13、`tests/test_framework_analysis.py` 16，连同 `tests/test_evidence_card.py` 8、`tests/test_investment_fidelity.py` 1，合计 140 passed。离线定向命令：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_evidence_card.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_research_plan.py tests/test_research_selection_audit.py
```

最终结果 347 passed（含上列 140 及 `test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_research_plan` 44、`test_research_selection_audit` 34）；`git diff --check` 通过；`bash -n docs/project-tracking/init.sh` 通过。已更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md`（卡 01 批次记录）。按批次约定本步未运行全量 `init.sh test`（批次结束统一执行）；`web/` 无改动，未跑前端 lint/build 与浏览器投资子集。未验证真实数据源、真实模型质量与真实浏览器；诊断投影未单独新增会话级黄金用例，由上述会话入口用例的既有诊断断言覆盖；卡 02 的文本原语迁移与迁移后 `ai_business` 私有读卡名归零检查尚待卡 02 完成。

2026-12-15 批次收尾审查（固定点 9e9d85e）：本工单三项验收复核通过，未发现需修复的代码缺陷。独立复核在 `9e9d85e` 上重跑当前保真测试，fixture 与基线输出逐字一致；33 组额外合成语料下八个 `analyze_*` 结果与 `render_*` 正文与基线一致；旧私有读卡名无跨模块引用、无兼容再导出、四份 `_sorted_citations` 已删除、八个 `analyze_*` 均不接收 `aliases`。全量 `init.sh check`（1146 passed、29 skipped）与 `init.sh test`（1576 passed、58 skipped）退出 0，`git diff --check` 通过，隔离 Vite 5179 的浏览器投资子集 `-k "investment_"` 9 passed、18 deselected、0 skipped（跑完已停止实例，未触碰既有服务）。审查观察与未验证范围见 docs/QUALITY.md「证据卡读取器批次收尾」。
