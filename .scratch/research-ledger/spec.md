# 单股研究台账：一个 ledger 代替八段 analyze 接线

2026-12-15 · 依据架构扫描候选 03（`/tmp/architecture-review-20261215-055427.html`）与 grilling 决定（Q1–Q4）。

## Problem Statement

单股研究在 `verify_answer` 阶段用八个确定性小节（业务与 AI 业务关联、大盘环境、行业景气、财务与确定性计算、经营、竞争与成长、估值依据、投资研究结论与多空情景、投资框架与规则适用）从最终选定的时点合格证据生成回答、`result.<section>` 与 `result.diagnostics`。当前 `_verify_answer_node` 按手写顺序逐个调用八个 `analyze_*`，手工把前序结果传给后序小节（`judgment` 吃前序 6 个结果，`growth` 吃行业与金融，`valuation` 吃金融，`framework` 吃行业与金融），再手工构造供 `section_composition` 使用的 `analyses` 映射；节点内还手写了第二个投影，把每个分析结果压成约 160 行的紧凑诊断。测试为了取得后段小节，也在 `test_judgment_analysis.py`（3 处 5～7 连）、`test_growth_analysis.py`（3 处 3 连）与 `test_investment_fidelity.py`（完整 8 连）各自手搭同一份依赖顺序。

结果是同一份 DAG 与同一份诊断投影散落在 runner、诊断块与测试中：新增或调整一个小节要在多处同步，`verify_answer` 大部分行是接线，`result.diagnostics` 没有唯一落点，后段小节的测试也在重复“先算前序”的编排而不是验证小节本身。`docs/QUALITY.md` 已把 `_verify_answer_node` 重复结构记为留待后续；01（小节组合器，D-071）与 04（期间与金额词表，D-072）已抽走共享的回答组合与期间/金额职责，候选 03 是队列中下一项。

重构必须严格保真：D-062～D-072 冻结了各小节正文、`result.<section>` 键值、诊断投影、引用顺序与缺口措辞，本次至少保证对外可观察的回答、结构化结果与诊断逐字不变，不顺手修已知缺陷（如缺陷①同年不同季度），也不混入候选 05/06。

## Solution

新增独立应用层模块 `aika/research_ledger.py`，由它拥有“冻结的单股研究范围 + 时点合格证据卡 → 八节分析、结构化结果与紧凑诊断”这件事：

- `build_research_ledger(scope, cards, *, service_failures=())` 读取任务受理时冻结的单股研究范围，把证据卡冻结为同一顺序列表，按现有参数与依赖顺序调用八个公开 `analyze_*`，返回冻结的 `ResearchLedger` 值。
- `ResearchLedger` 暴露三件事：`analyses`（供 `section_composition` 使用的八键分析映射）、`result_entries`（按现有写入顺序的 `result.<section>` 完整条目）、`diagnostics(claims_removed)`（按现有写入顺序的紧凑诊断投影，`model_claims_removed` 来自组合计数）。
- `_verify_answer_node` 只保留台账构建、组合器调用、核验失败重建补追加、资料缺口、覆盖限制、核验、发布、trace 与检索结果/失败缺口写入的现有顺序；删除八段 analyze 调用、`analyses` 手工构造、八个局部变量与整段诊断投影，改为在现有位置写入台账条目。
- 八个 `analyze_*`、`render_*`、`strip_*_claims` 继续公开，各节判定与渲染逻辑仍留在各自模块；生产代码只有台账调用 `analyze_*`。
- `test_judgment_analysis.py`、`test_growth_analysis.py` 与 `test_investment_fidelity.py` 的手搭调用链改为经台账取得分析，断言不变；新增 `tests/test_research_ledger.py` 与固定语料黄金 fixture（由改动前代码生成），钉住台账的结果与诊断投影。
- 一并偿还 D-072 记在候选 03 的 `_metric` 私有引用：迁到财务分析模块成为公开函数 `metric_entry`，`growth_analysis` 与 `judgment_analysis` 改为从金融导入，行为不变；迁移后分析模块间跨模块私有引用只剩候选 05 的 2 处。

## User Stories

1. 作为维护者，我希望八个确定性小节的依赖顺序只在研究台账一处定义，以便调整顺序或新增小节时不必同时改 runner、诊断投影和测试。
2. 作为维护者，我希望紧凑诊断投影只住在研究台账里，以便诊断字段与结果字段不再由两份代码各自维护。
3. 作为维护者，我希望研究台账是独立的应用层模块，输入为冻结的单股研究范围、时点合格证据卡与行情服务失败，输出有序小节分析、结构化结果与紧凑诊断，不依赖 runner 状态，以便测试可以直接驱动它。
4. 作为维护者，我希望八个确定性小节（AI 业务、行情、行业、金融、成长、估值、判断、框架）的判定逻辑仍留在各自模块，台账只负责按依赖顺序调用与投影，以便小节仍可独立演进与测试。
5. 作为维护者，我希望 `analyze_*`、`render_*`、`strip_*_claims` 继续公开，直接单函数测试与保真测试可以继续调用，以便重构不破坏既有模块 interface。
6. 作为复核人，我希望单股研究在重构前后的用户可见回答、`result.<section>` 键值与写入顺序、紧凑诊断键值与写入顺序、`model_claims_removed`、引用顺序与缺口措辞逐字不变，以便既有报告、导出、前端复核与验收结论无需改写。
7. 作为复核人，我希望正常组合、核验失败重建后的兜底补追加、同步/流式会话、GET、任务研究快照与 Markdown/JSON 导出继续使用同一已核验内容，以便发布语义不受重构影响。
8. 作为复核人，我希望 `_verify_answer_node` 继续控制资料缺口、覆盖限制、核验与重建、兜底补追加、发布与 trace 的现有顺序，以便台账不吞掉发布与核验职责。
9. 作为复核人，我希望台账不复制回答组合的追加顺序、不读证据卡正文/归属、不决定资料缺口/覆盖/核验/发布，以便 D-070/D-071 的边界不被越过。
10. 作为复核人，我希望 runner 不再直接导入或调用 `analyze_*`，八个 result 键与诊断投影只出现在台账，以便 DAG 与投影不会再次分叉。
11. 作为复核人，我希望 `test_judgment_analysis.py` 与 `test_growth_analysis.py` 不再手搭 5～7 连/3 连调用，`test_investment_fidelity.py` 不再手搭完整 8 连，而是经台账取得分析，以便测试验证真实接线而不是重复编排。
12. 作为复核人，我希望既有 `tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json` 与既有测试断言不改且全部通过，以便保真由改动前基线而非新实现自证。
13. 作为复核人，我希望新增 `tests/test_research_ledger.py` 与 `tests/fixtures/research_ledger.json`，由改动前代码在固定语料上生成期望，逐字钉住两个范围场景下的八节结果与诊断投影（含通用模板/选定框架、`as_of` 截止、行情服务失败、非零且逐节不同的 `model_claims_removed`）。
14. 作为复核人，我希望台账测试只经公开接口断言，不重新手搭分析链，并且若台账漏传 `as_of`/`framework`/`service_failures`、错配依赖或改错结果/诊断顺序，测试会失败。
15. 作为复核人，我希望台账对证据卡输入只消费一次、顺序不变、不修改范围映射或卡片，以便“冻结范围与时点合格证据卡”的输入语义明确。
16. 作为维护者，我希望 D-072 记在候选 03 的 `_metric`（judgment→growth）私有引用在本批偿还，迁到数据拥有者财务分析模块成为公开查询函数 `metric_entry`，`growth_analysis` 与 `judgment_analysis` 从金融导入，以便判断小节只通过财务结果与公开查询读取指标。
17. 作为复核人，我希望八节分析模块间的跨模块私有引用只剩 `_format_number`（valuation→financial）与 `_caliber_text`（growth→industry）2 处（候选 05），并有自动化边界断言，以便“私有引用收口”不是仅靠人工 grep。
18. 作为维护者，我希望新测试模块登记到测试分类与默认定向清单，以便台账与边界断言进入默认离线门槛。
19. 作为未来重构者，我希望 `D-073` 与 `GLOSSARY.md` 记录“单股研究台账”的定义、边界、严格保真、测试迁移与 `_metric` 处置，以便候选 05/06 沿用同一词汇与约束。
20. 作为复核人，我希望 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 记录台账职责、唯一 DAG/诊断投影归属、测试迁移、保真证据、测试命令与计数、残留私有引用与未验证范围，以便后来者知道哪些债已偿还、哪些仍保留。
21. 作为复核人，我希望本次不修改 `section_composition`、`evidence_card`、`period_amount`、`numeric_evidence`、`schema`/codec/研究计划/审计规则闭包/发布合同与 Web 前端，不修缺陷①，不混入候选 05/06，以便变更面严格限定在候选 03 与已确认的 `_metric` 收口。

## Implementation Decisions

### 1. 研究台账模块与公开接口

新增 `aika/research_ledger.py`，作为独立应用层模块，以冻结值对象与纯函数实现，不引入状态、缓存或 runner 依赖。它不渲染小节、不调用 `section_composition`、不读取证据卡正文/引用/归属、不负责资料缺口/覆盖/核验/发布、不感知 runner 状态；它只经八个公开 `analyze_*` 消费分析结果，不导入任何分析模块的私有名。

公开接口：

- `build_research_ledger(scope, cards, *, service_failures=()) -> ResearchLedger`：`scope` 是任务受理时冻结的单股研究范围映射（`investment_research` 记录）；`cards` 是时点合格证据卡序列；`service_failures` 是检索失败列表。
- `ResearchLedger` 为冻结值对象，暴露：
  - `analyses`：有序 mapping，键固定为 `ai_business`、`market`、`industry`、`financial`、`growth`、`valuation`、`judgment`、`framework`（按依赖/evaluate 顺序），值为对应 `analyze_*` 结果；即使某节结果为 `None` 也保留该键（与现状 runner 构造的 `analyses` 映射一致）。
  - `result_entries`：有序 mapping，键为 `result` 小节键，值为对应分析结果原对象（不复制、不转换）；`None` 的小节不出现。
  - `diagnostics(claims_removed)`：方法；返回有序 mapping，键与 `result_entries` 相同且顺序相同，值为该节的紧凑诊断（`None` 的小节不出现）；`claims_removed` 是按小节键（`ai_business` 等）索引的组合计数 mapping，缺失时按 0，投影中的 `model_claims_removed` 取自它；每次调用返回新的诊断字典，不修改分析结果或已存状态。

输入读取与冻结语义：

- `scope` 只读取 `company`、`full_name`、`stock_code`、`as_of`、`framework` 五个字段，并与现状 runner 使用同样的字符串归一化：`company`/`full_name`/`stock_code`/`as_of` 为空或缺失时为 `""`（`str(scope.get(...) or "")`），`framework` 原样取 `scope.get("framework")`（缺失时为 `None`，走通用模板）；`scope` 中的其他冻结字段（如 `fundamental_months`、`event_months`、`market`、`template_version`）不参与分析。台账不修改 `scope`。
- `cards` 在构建开始时冻结为同一顺序列表一次，供八个小节依次消费；不按公司/时点重排、不增删卡片、不修改卡片。**时点合格**由调用方负责（证据层已按时点筛选；行情/估值仍保留各自的小节内截止日排除）。
- `service_failures` 同样冻结一次，只传给 `analyze_market` 的 `service_failures` 参数；不写入诊断（诊断中的实际列表取自行情分析结果本身）。
- 若 `scope` 中 `company` 与 `stock_code` 都为空，八个 `analyze_*` 按现状返回 `None`：`analyses` 仍为八个键、值为 `None`，`result_entries` 与 `diagnostics(...)` 为空 mapping；runner 保留 `if scope:` 守卫，不会为假 `scope` 构建台账。

依赖顺序与参数接线（与现状 runner 逐项一致，不改任何 `analyze_*` 签名）：

- 顺序固定为 `ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework`。
- `ai_business`：`analyze_ai_business(company, cards, full_name=…, stock_code=…)`。
- `market`：`analyze_market(company, cards, full_name=…, stock_code=…, as_of=…, service_failures=…)`。
- `industry`：`analyze_industry(company, cards, full_name=…, stock_code=…)`（不传 `segment`，沿用模块默认；scope 无 segment 字段）。
- `financial`：`analyze_financials(company, cards, full_name=…, stock_code=…)`。
- `growth`：`analyze_growth(company, cards, full_name=…, stock_code=…, industry_analysis=…, financial_analysis=…)`。
- `valuation`：`analyze_valuation(company, cards, full_name=…, stock_code=…, as_of=…, financial_analysis=…)`。
- `judgment`：`analyze_judgment(company, cards, full_name=…, stock_code=…, as_of=…, ai_business=…, market_analysis=…, industry_analysis=…, financial_analysis=…, growth_analysis=…, valuation_analysis=…)`。
- `framework`：`analyze_framework(company, cards, framework=…, full_name=…, stock_code=…, as_of=…, industry_analysis=…, financial_analysis=…)`。

结果与诊断顺序：

- `analyses` 的键顺序按上述依赖顺序；`section_composition` 不依赖 mapping 插入顺序（它按自己的有序小节表迭代），但台账仍保持现状顺序。
- `result_entries` 与 `diagnostics(...)` 的键顺序按现状 runner 投影块的写入顺序冻结为：`ai_business_association`、`financial_analysis`、`market_analysis`、`industry_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`framework_analysis`（**financial 在 market 之前**）。结果与诊断必须使用这一顺序，不得改为依赖顺序。
- 结果键与小节分析键的对应：`ai_business_association` ← `ai_business`，`financial_analysis` ← `financial`，`market_analysis` ← `market`，`industry_analysis` ← `industry`，`growth_analysis` ← `growth`，`valuation_analysis` ← `valuation`，`judgment_analysis` ← `judgment`，`framework_analysis` ← `framework`。

紧凑诊断投影（逐键、逐顺序、逐默认值复刻现状 runner，不新增/删除/重命名键）：

- `ai_business_association`：`level`、`level_label`、`basis`、`basis_label`、`disclosed_ai_revenue`、`disclosed_ai_share`、`company_fact_count`、`third_party_lead_count`、`gaps`、`model_claims_removed`。
- `financial_analysis`：`version`、`metrics`（键为指标 `key`，值含 `status`、`change`、`reason`，取自各指标 `comparison`）、`third_party_lead_count`、`gaps`、`model_claims_removed`。
- `market_analysis`：`version`、`as_of`、`frozen`、`index_count`、`indices`（键为指数名，值含 `observation_count`、`change_status`、`direction`）、`excluded_observation_count`、`service_failure_count`、`service_failures`、`unattributed_count`、`gaps`、`model_claims_removed`。
- `industry_analysis`：`version`、`segment`、`indicator_count`、`directions`（键为指标名，值含 `status`、`direction`）、`third_party_lead_count`、`unattributed_count`、`composite_score`、`gaps`、`model_claims_removed`。
- `growth_analysis`：`version`、`chain`（键为环节 `stage`，值含 `status`、`direction`）、`link_statuses`（`from`/`to`/`status`）、`breakpoint_count`、`competitive_risk_count`、`counter_evidence_count`、`third_party_order_lead_count`、`gaps`、`model_claims_removed`。
- `valuation_analysis`：`version`、`method`（`name`/`status`/`formal_use`）、`market_input_status`、`financial_input_status`、`current_pe`、`range_status`、`range_reason_code`、`lower`、`upper`、`excluded_count`、`gaps`、`model_claims_removed`。
- `judgment_analysis`：`version`、`long_term`（`status`/`direction`/`confidence`/`conflict`/`fact_count`/`counter_evidence_count`/`gap_count`）、`short_term`（`status`/`direction`/`confidence`/`conflict`/`positive_event_count`/`negative_event_count`/`third_party_event_count`/`gap_count`）、`cycle_relation`、`gaps`、`model_claims_removed`。
- `framework_analysis`：`version`、`template_mode`、`framework_id`、`framework_version`、`frozen`、`dimension_count`、`dimensions`（键为维度 `key`，值含 `status`、`rule_count`、`record_count`、`gap_count`）、`rule_count`、`met_rule_count`、`unmet_rule_count`、`unknown_rule_count`、`composite_score`、`gaps`、`model_claims_removed`。

诊断中所有 `.get(...)` 的默认值（如 `framework_id` 默认 `""`、`frozen` 转 `bool`、`conflict` 取 `code` 默认 `""`、`gaps` 转 `list` 等）与现状逐项一致；投影实现可以组织为台账内的私有投影函数或表，但必须只有一份，且不得改变任何键序或值类型。

### 2. runner 接入边界

`aika/langgraph_runner.py` 的 `_verify_answer_node` 改为：

- 保留 `retrieval_outcomes`、`retrieval_failures` 的计算与 `diagnostics["retrieval_outcomes"]`、失败缺口写入；保留 `claims_removed: dict[str, int] = {}` 初始化。
- 删除八个 `analyze_*` 的延迟导入与调用、八个分析局部变量（`ai_association`…`framework_analysis`）、手工 `analyses` 构造与整段 `result`/`diagnostics` 小节写入；改为 `ledger = None`，在 `self.research_runtime is not None` 且 `scope` 为真时延迟导入 `build_research_ledger`，以 `build_research_ledger(scope, evidence_cards, service_failures=retrieval_failures)` 构建台账，并用 `compose_research_answer(answer, ledger.analyses)` 得到回答与 `claims_removed`。
- 核验失败重建后的兜底补追加保持 `build_evidence_limited_answer` 之后的位置，改为 `if ledger is not None: answer = ensure_research_sections(answer, ledger.analyses)`（无研究范围分支不调用，行为与现状一致）。
- 在现有 `diagnostics = result.setdefault("diagnostics", {})` 的位置，改为 `result.update(ledger.result_entries)` 与 `diagnostics.update(ledger.diagnostics(claims_removed))`（`ledger is None` 时不写入）；其后 `diagnostics["retrieval_outcomes"]`、失败缺口、`research_plan`、`research_context`、`selection_audit_metrics`、`citation_registry`、`research_progress`、`research_as_of`、`answer_generation`、runner 标志、`llm_calls`、`multi_agent`、`agent_budget` 等现有诊断写入的键、值与顺序全部不变。
- 资料缺口追加、覆盖限制与最终覆盖核验、`verify_answer_support` 调用、`safe_partial`/`session.finalize`、`build_agent_result`、trace 构造位置与顺序全部不变；`reconcile`/发布路径不变；`analyses` 只经 `ledger.analyses` 供组合与兜底使用。
- 组合器与台账均在节点内延迟导入，与现状分析模块/组合模块的延迟导入方式一致。
- 不把 `compose_research_answer`/`ensure_research_sections` 收进台账、不改变小节追加顺序（仍归 D-071 组合模块）、不重排或合并现有资料缺口/覆盖/核验/发布步骤、不改 `schema`/codec/研究计划/审计规则闭包/发布合同。

### 3. `_metric` 私有引用收口

- 在 `aika/financial_analysis.py` 新增公开函数 `metric_entry(analysis, key)`，行为逐字迁自 `aika/growth_analysis.py` 的 `_metric`：`analysis` 不是 mapping 时返回 `None`；否则在 `analysis.get("metrics")` 中查找 `key` 匹配的第一个指标并返回该指标 mapping；缺失时返回 `None`。
- `growth_analysis` 的 `_financial_stage` 与 `judgment_analysis` 的 `_financial_signal`/`_financial_conflict` 改从 `aika.financial_analysis` 导入 `metric_entry`；删除 `growth_analysis._metric`，不保留兼容再导出。
- 不改任何分析结果、渲染正文、诊断、引用顺序或判定；`judgment_analysis` 不再从 `growth_analysis` 导入任何名字。
- 迁移后八节分析模块（`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）间跨模块私有 import 恰为：`_format_number`（valuation→financial）、`_caliber_text`（growth→industry），均按 D-072 归属候选 05；`_metric`（judgment→growth）消除。

### 4. 严格保真边界

固定语料与既有会话入口下，以下内容逐字不变：

- 八节渲染正文（标题、条目、引用编号、来源、缺口、不可比原因句与顺序）、`result.<section>` 键值与写入顺序、紧凑诊断键值与写入顺序、`model_claims_removed`、引用顺序与缺口措辞；
- 正常组合后的完整回答（含现状空行/顺序痕迹）、核验失败重建后的兜底补追加结果、同步/流式会话、GET、任务研究快照与 Markdown/JSON 导出共用的正文；
- 既有测试断言（含 `tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json` 的期望）不变且全部通过；不新增或删除任何 `result`/诊断字段，不改变字段类型与默认值，不统一文案，不改变 D-062～D-072 的任何判定。

不顺手修复任何缺陷或保留债：缺陷①（同年不同季度、`numeric_evidence` 季度粒度）、`strip_*_claims` 循环重复、`DisclosureAmount` 技术债、非递归括注正则、`_format_number`/`_caliber_text`、`market._sentences`/`industry._segments` 等领域切分、兜底按 heading 子串判断等均保持原状。

已知且可接受的**仅测试输入**变化：`test_judgment_analysis.py` 的 3 处直接调用改用台账后，`analyze_judgment` 收到的 `market_analysis`/`valuation_analysis` 由 `None` 变为真实空结果（可能多出大盘背景缺口句与顶层估值缺口），测试断言必须按现状逐条确认仍通过；若某条既有断言因此失败或需要修改，不得自行改断言，须走中转协议请用户确认。生产路径不受影响。

### 5. 测试迁移与边界断言

- 保持 `analyze_*`/`render_*`/`strip_*` 公开；生产代码只有台账调用 `analyze_*`。
- 迁移 `tests/test_judgment_analysis.py` 的 3 处直接链（`test_confidence_basis_reports_coverage_when_no_counter_evidence_exists`、`test_other_subject_cost_amounts_no_longer_leave_the_long_term_judgment_insufficient`、`test_rendered_judgment_section_is_verifiable_and_publishable`）、`tests/test_growth_analysis.py` 的 3 处直接链（`test_order_amounts_are_not_fabricated_in_the_rendered_fact`、`test_positive_margin_and_inventory_clauses_are_not_counter_evidence`、`test_rendered_growth_section_is_verifiable_and_publishable`）与 `tests/test_investment_fidelity.py` 的 `_sections()` 完整 8 连：经 `build_research_ledger` 取得对应分析（scope 由测试所需字段构成；fidelity 保留 `AS_OF`、`SERVICE_FAILURES` 与 `resolve_framework("ai-chain-growth", "v1")`），其余断言与 fixture 不变。
- 保留直接单函数测试、`test_analysis_reads_the_frozen_snapshot_after_registry_changes` 的单模块契约测试、`test_framework_analysis.py`/`test_valuation_analysis.py`/`test_comparability_fidelity.py` 的 2～3 连单节前置输入测试与 `test_section_composition.py` 不改。
- 新增结构断言：runner 不直接从八个分析模块导入或调用 `analyze_*`；runner 的 AST 中不出现八个 result 键字面量或 `model_claims_removed` 字面量；台账源码持有这些键，确保 DAG 与诊断投影唯一。
- 新增 `_metric` 收口断言：`metric_entry` 的公开行为（命中/缺失/非 mapping/首个匹配）与八节分析模块跨模块私有 import 恰为两处（候选 05）。

### 6. 文档、切分与交付

规划阶段（本批规划提交）新增 `D-073`（研究台账边界、严格保真、测试迁移、`_metric` 处置与残留 2 处私有引用）与 `GLOSSARY.md` 的“单股研究台账（research ledger）”，并写入本功能 `README.md`、`spec.md` 与 `issues/`。实现工单更新 `docs/ARCHITECTURE.md`（台账职责、DAG、诊断投影归属、runner 接入、`_metric` 收口、残留私有引用与测试迁移）与 `docs/QUALITY.md`（本批记录、保真 fixture、命令与计数、未验证范围）；`D-062`～`D-072` 不重开。

分三张串行任务卡，每张卡使用全新上下文实现、结束前保持工作树干净并提交：

- **卡 01（研究台账模块与固定语料保真）**：新增 `aika/research_ledger.py`、`tests/test_research_ledger.py` 与由改动前代码捕获的 `tests/fixtures/research_ledger.json`；登记新测试模块到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`；不接 runner、不改分析模块/既有测试/fixture。
- **卡 02（runner 接入、测试链迁移与投影收口）**：`_verify_answer_node` 改为台账驱动；删除八段 analyze 调用、八个局部变量、手工 `analyses` 与诊断投影；迁移 judgment/growth/fidelity 三处测试链；补 runner 边界结构断言；更新架构/质量记录。阻塞于卡 01。
- **卡 03（`metric_entry` 收口）**：迁移 `_metric` → `financial_analysis.metric_entry`，更新 growth/judgment 导入与行为/边界断言；更新架构/质量记录（残留 2 处私有引用）。阻塞于卡 02。

批次收尾统一做双轴 code-review（以本批规划提交为固定点）、全量 `init.sh check`/`init.sh test` 与隔离 Vite 的投资研究浏览器子集；不推送、不改写历史。单卡不跑全量门槛，批次结束统一执行。

## Testing Decisions

- 测试只通过公开接口断言外部可观察行为：台账的 `build_research_ledger`、`ResearchLedger.analyses`/`result_entries`/`diagnostics`、`metric_entry`、`analyze_*`/`render_*`/`strip_*_claims`、会话入口（同步/流式、GET、任务研究快照、Markdown/JSON 导出）；不 import 新私有名，不互相 import 测试模块或测试模块内工具（公共辅助放 `tests/support/`）。
- 基线捕获（卡 01 实现前）：在未改动 runner/分析模块的当前代码（`39e5cb5`）上，用临时捕获脚本（不提交）构造固定合成语料与两个冻结范围场景，按现状 runner 的参数与依赖顺序调用八个公开 `analyze_*`，并把现状 `_verify_answer_node` 的 diagnostics 投影代码原样应用于这些结果和一组固定的 `claims_removed` 映射，生成 `tests/fixtures/research_ledger.json`。期望不得由新台账实现自证。fixture 结构：

  ```json
  {
    "scenarios": {
      "generic": {
        "scope": {"company": "...", "full_name": "...", "stock_code": "...", "as_of": "...", "framework": null, "...": "..."},
        "cards": [{"citation_id": "E1", "...": "..."}],
        "service_failures": [{"tool": "...", "backend": "...", "retrieval_outcome": "service_unavailable"}],
        "claims_removed": {"ai_business": 1, "market": 2, "industry": 3, "financial": 4, "growth": 5, "valuation": 6, "judgment": 7, "framework": 8},
        "result": {"ai_business_association": {}, "...": {}},
        "diagnostics": {"ai_business_association": {}, "...": {}}
      },
      "framework": {"scope": {"framework": {"id": "ai-chain-growth", "version": "v1", "...": "..."}, "...": "..."}, "...": "..."}
    }
  }
  ```

  固定语料至少覆盖：公司正式披露的 AI 收入与占比、两期财务原值、订单与竞争/反证披露、短期事件、公司属性；第三方 AI/订单/财务线索；官方两期行业指标、第三方行业线索、无发布机构数据；总市值与指数行情（含一处晚于分析时点）；服务失败输入。两个场景分别覆盖通用模板（`framework: null`，含 `as_of` 截止排除与 `service_failures`）与选定 `ai-chain-growth@v1`；`claims_removed` 逐节非零且互不相同；至少一个场景的 `scope` 含 `fundamental_months`/`event_months`/`market`/`template_version` 等额外冻结字段。期望的 `result`/`diagnostics` 键按现状写入顺序写入 JSON（`json.load` 保留顺序）。
- 新增 `tests/test_research_ledger.py`（只经公开接口与 fixture 断言）：
  1. 两个场景下 `ledger.result_entries` 与 `ledger.diagnostics(claims_removed)` 与 fixture 逐键、逐值、逐顺序一致（包括嵌套 `metrics`/`indices`/`directions`/`chain`/`link_statuses`/`dimensions` 与非零 `model_claims_removed`）；
  2. `ledger.analyses` 的键恰为八节、顺序为依赖顺序，且各值对应 `result_entries` 的分析（`None` 小节不进入结果/诊断）；
  3. `diagnostics({})` 的 `model_claims_removed` 全为 0、其余字段与 fixture 一致；`diagnostics` 不修改分析结果（可重复调用一致）；
  4. 以卡迭代器传入 `cards`、不修改 `scope`，结果与列表输入一致；只读取所需的五个 scope 字段（额外字段存在与否不改变结果）；最小 scope 缺失 `as_of`/`framework` 时按 `""`/通用模板默认，`company` 与 `stock_code` 都为空时八节为 `None` 且结果/诊断为空；
  5. 显式核对场景接线意图：通用模板 `framework_analysis` 诊断 `template_mode="generic"`、`framework_id=""`；选定框架场景含 `framework_id`/`framework_version`/`frozen=true`/四维度；含服务失败的场景 `service_failure_count` 与 `service_failures` 反映输入；`as_of` 截止场景 `excluded_observation_count` 反映被排除行情（结果/诊断已由 fixture 钉住，这些断言让意图可读）。
- 卡 02 追加结构断言：`aika/langgraph_runner.py` AST 中不导入/不调用八个 `analyze_*` 名；AST 字符串字面量中不出现八个 result 键或 `model_claims_removed`；`aika/research_ledger.py` 源码/符号持有八个 `analyze_*`、八个 result 键与 `model_claims_removed`，且不导入 `section_composition`、`evidence_card`、`period_amount`、`numeric_evidence` 或任何分析模块私有名。
- 卡 03 追加：`tests/test_financial_analysis.py` 新增 `metric_entry` 行为测试（命中、缺失 key、无 metrics、非 mapping、重复 key 取首个）；`tests/test_research_ledger.py` 新增跨模块私有 import 边界断言，八节分析模块间恰为 `_format_number`（valuation→financial）与 `_caliber_text`（growth→industry），且 `judgment_analysis` 不再从 `growth_analysis` 导入名字、growth/judgment 从 `financial_analysis` 导入公开 `metric_entry`。
- 既有测试作为保真 seam 全部保持断言不变并运行：`test_ai_business.py`、`test_financial_analysis.py`、`test_industry_analysis.py`、`test_market_analysis.py`、`test_growth_analysis.py`、`test_valuation_analysis.py`、`test_judgment_analysis.py`、`test_framework_analysis.py`、`test_comparability_fidelity.py`、`test_investment_fidelity.py`、`test_section_composition.py`、`test_stock_entry.py`、`test_as_of_investment.py`、`test_agent_verification.py`、`test_publication_contract.py`、`test_numeric_evidence.py`、`test_professional_qa.py`、`test_period_amount.py`、`test_research_ledger.py`。其中 3 个测试文件的直接链按第 5 节迁移，断言与 fixture 不改；既有会话入口用例覆盖同步/流式、GET、任务研究快照、导出、核验失败重建补追加与发布合同，不新增会话级黄金用例（结果/诊断投影由台账 fixture 与既有断言共同覆盖）。
- 先红后绿：卡 01 先捕获 fixture，再写测试（因 `aika.research_ledger` 不存在而 collection 失败/见红），再实现转绿；卡 02 在迁移测试前先核对断言，runner 接入后与既有会话测试一起转绿；卡 03 先加 `metric_entry`/边界断言并见红（现状 `_metric` 不在金融、私有 import 为 3 处），再迁移转绿。
- 登记：`tests/test_research_ledger.py` 加入 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。
- 离线命令沿用既有环境变量与卡片清单（在现有单股研究定向命令中加入 `tests/test_research_ledger.py`；卡 02/03 运行 19 文件清单），`git diff --check` 通过；卡 01 运行新测试与 `test_investment_fidelity`/`test_section_composition` 冒烟。批次收尾统一执行 `init.sh check`/`init.sh test` 与隔离 Vite 投资研究浏览器子集。全程离线假模型、合成语料；不连接真实模型、数据库或外部数据源，不改 Web/浏览器用例。

## Out of Scope

- 架构扫描的其它候选：05 渲染器核验 interface（含 `_format_number`/`_caliber_text` 等格式/行词汇）、06 DTO 可选字段自声明；已完成的 01/02/04 不重开。
- 已知缺陷与保留债：缺陷①（同年不同季度、`numeric_evidence` 季度粒度）、`DisclosureAmount` 技术债、非递归括注正则与残余边界、`strip_*_claims` 循环重复、`market._sentences`/`industry._segments` 等领域切分、兜底按 heading 子串判断、`_verify_answer_node` 之外不改的检索/计划/审计/发布逻辑。
- 改变任何用户可见内容、小节正文、`result.<section>` 键值或顺序、紧凑诊断键值或顺序、API 行为、导出行为或既有测试断言（测试链迁移只改测试取得分析的方式，不改断言与 fixture）。
- 把台账用于回答组合、资料缺口、覆盖、核验、发布、trace 或检索结果/失败缺口写入；把 `section_composition`/`ensure_research_sections` 收进台账；删除或改名 `analyze_*`/`render_*`/`strip_*`；改变小节追加顺序；把 `segment` 或新参数接入 `analyze_industry`。
- 新小节、新字段、新指标/币种/框架、`schema`/codec/研究计划/审计规则闭包/发布合同改动；Web 前端/UI 改动；真实数据源、真实模型、真实浏览器验收。

## Further Notes

- 扫描基线 `bf88bc6`；本功能规划固定点 `39e5cb5`（候选 04 批次收尾）；队列次序 02 → 01 → 04 → 03 → 05 → 06，本批只做 03 与已确认的 `_metric` 收口。
- 结构证据（规划固定点）：`_verify_answer_node` 中 analyze 块约 68 行、diagnostics 手工投影约 159 行；八个 `analyze_*` 的生产调用与诊断投影仅在此节点；`tests/test_judgment_analysis.py` 3 处 5～7 连、`tests/test_growth_analysis.py` 3 处 3 连、`tests/test_investment_fidelity.py` 1 处 8 连、`tests/test_framework_analysis.py` 1 处 3 连、`tests/test_valuation_analysis.py` 1 处 2 连、`tests/test_comparability_fidelity.py` 估值 1 处 2 连；跨模块私有 import 3 处（`_format_number`、`_caliber_text`、`_metric`）。
- 顺序证据：现状 `result`/`diagnostics` 的小节键写入顺序是 `ai_business_association` → `financial_analysis` → `market_analysis` → `industry_analysis` → `growth_analysis` → `valuation_analysis` → `judgment_analysis` → `framework_analysis`（financial 在 market 前）；`analyses` 构造顺序是 `ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework`。两者不同，台账分别保留；`section_composition` 的追加顺序仍由 D-071 小节表决定，台账不复制。
- 规划阶段新增 `D-073`、`GLOSSARY.md` 的“单股研究台账（research ledger）”；`D-062`～`D-072` 不重开；`D-072` 的 3 处私有引用归属中 `_metric` 由本批卡 03 收口，剩余 2 处归候选 05。
- 测试迁移只改变取得分析的方式；`test_investment_fidelity.py` 的 `_sections()` 改为台账后仍逐节比对原 fixture（期望不变），`test_judgment_analysis.py` 的 3 个直调用例改为真实完整接线（见第 4 节对测试输入变化的说明）。
