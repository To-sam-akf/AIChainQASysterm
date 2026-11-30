# RR-01 复审07（2026-11-29）

## 定向独立复核合同（验证前建立）

延续已有独立审查上下文，仅有审查记忆、不继承实施对话。先查Git状态，阅读最新合同复审06补充、RR-01-FIX-02第五次节、followup4差异/冻结哈希和当前实现；保留复审04/05/06封存FAIL及原探针。本轮复核R5-06a量化任务触发整题逐项unknown/单独数额问法，R5-06b通用每…分母及正确邻项，另核对显式设备金额优先默认计数，R1/A1维持。

先写合同，再建立自己的全新隔离副本，排除.env*、个人配置、运行数据/缓存/构建，独立Git导入本地既有HEAD、临时HOME、依赖复用，白名单环境及空数据库/模型配置。原样重放复审06/05/04/03各10/10/22/23项，七文件pytest、原真实LangGraph脱敏脚本及原始smoke JSON/冻结哈希审计；自编少量量化任务、通用分母、金额量纲/正确邻项/定性对照。真实argv/cwd/完整环境/退出码/原始输出保存新目录。发现残留只报告严重性/位置/复现，不修代码。

仅新增RR-01-REVIEW-07.md与rr01-review07-evidence，不改旧报告、业务、既有测试、实施文档或HANDOFF/PROGRESS/features；不暂存提交推送、不派子代理、不调用付费模型/真实数据库、不迁移/破坏操作。不重复全仓统一test/check或前端构建，不采信实施者测试数量。RR-01保持in_progress，CE-01～CE-05未开始；定向离线独立结果不等于完整RR-01、真实服务或语义质量验收。

## 独立结论

**FAIL：原R5-06a/06b直接样例已修，仍有两项可独立复现的P1残留。** 新10项为7 PASS/3 FAIL：2项是缺少总额/采购额仍审核与真实规则双pass；另1项为受既有规则影响的定性对照失败，单独记录，不归为本次新增P1或要求扩展其他任务。四轮原65项和七文件143项回归均通过，不能替代新增边界。R1/A1限定范围维持PASS。

| 项目 | 结论 | 独立证据 |
| --- | --- | --- |
| R5-06a量化任务逐项unknown及单独数额 | PASS（本轮探针范围） | 原10项及新single_unknown_sum、unknown_compound_no_quantifier均保持unknown，不依赖原金额/多少字样；当前已识别指标触发整题保护生效 |
| R5-06b通用每…分母/正确邻项 | **FAIL / P1（R5-07a）** | 每位技术人员调整后的分母被拒绝、邻项营业收入可pass；但每10名员工的净利润仍被当作总净利润，见下节 |
| 设备金额/量纲 | **FAIL / P1（R5-07b）** | 显式“设备金额”12台负例与12万元正例通过；同样明确询问“设备采购额”时，设备任务被计数分支跳过而双pass |
| 定性对照 | 数据中心PASS；收入来源对照FAIL且受既有规则限制 | 数据中心技术路线可pass。营业收入来源初始真实规则已metric_support=fail，审核另冻结money导致unknown；不能据此声称本轮引入定性回归，未扩为新实施要求 |
| R1来源删除 | PASS（限定离线范围） | 原历史来源清单/嵌套事件/输入及其他turn保护均通过；原LangGraph实际集成无泄漏、模型调用0 |
| A1记录 | PASS（记录范围） | 10份原始smoke顶层JSON均QA1/4/0、0.7093，Agent2/2、demo completed；更正及旧摘要保留，diagnostic不等同质量通过 |

## R5-07a · P1：带数量的每…分母仍截断

位置：`aika/agents/research_review.py:198`、`:208-216`、`:277-279`。通用DENOMINATOR_PREFIX仍禁止修饰语中出现数字。遇到“每10名员工”，从每到指标前缀之间的10使分母匹配失败；员工又被识别成独立人数指标，后面的净利润片段丢掉整个分母，后续money过滤看不到“每”。

- 问题：`公司甲净利润金额是多少？`
- 答案：`公司甲营业收入100亿元 每10名员工的净利润12万元[E1]。`
- 来源：对应整句去掉[E1]，连续完整、原文偏移合法。
- 实际：Q1 covered、audit pass、初始/最终真实规则pass，终稿逐字相同且edits=[]；总利润没有证据，没有未知提示。

`numbered_denominator` FAIL。这不要求进行人均或总额换算，分母有数字时无法证明总额就应unknown。原每名员工、每位技术人员及扩展修饰语的修复事实保留，不用新失败抹去；本轮不修代码。

## R5-07b · P1：采购额被设备默认计数分支直接跳过

位置：`aika/agents/research_review.py:246-253`。当前只有字面“金额”优先使用money；设备采购额含明确“额”却不含“金额”，落入数量metric。其文本又没有数量/台数等计数请求词，被continue忽略。由于segments非空，不进入未解析任务unknown分支；整题有净利润约束，所以最终缺项放行。

- 问题：`公司甲设备采购额和净利润金额分别是多少？`
- 答案：`公司甲设备12台，净利润12亿元[E1]。`
- 来源：对应整句去掉[E1]。
- 实际：冻结quantity_constraints仅`净利润/money`，采购额没有约束；Q1 covered、audit/初始规则/最终规则均pass，无边界提示，edits=[]。

`equipment_purchase_amount` FAIL。问“设备金额”的12台负例会正确unknown，12万元正例可covered，两个对照均PASS。这里最低要求是采购额无法识别就unknown，不要求新增财务指标推断；仍属用户原金额/量纲与逐项覆盖合同。本轮不修实现。

全部输入、冻结约束、来源偏移、终稿及编辑记录在[additional.log](rr01-review07-evidence/additional.log)，独立[脚本](rr01-review07-evidence/additional-probes.py)原样保留。两项P1使用真实verify_answer_support与受控错误模型supported/covered响应，引用/完整引句/当轮位置均合法；没有伪造确定性pass或调用真实模型。

## 定性对照的失败限制

`qualitative_income_source`询问`公司甲营业收入来源是什么？`，答案/来源为`公司甲营业收入来自服务器业务[E1]。`。新探针期望covered/pass，实际Q1unknown、审核warn、规则fail；必须如实保留为第3个FAIL，不能记作10项全通过。

但初始真实规则在研究审核前已经fail，不能用该样本断言“本轮新改动造成完整链路退化”。单独[control-diagnostic.log](rr01-review07-evidence/control-diagnostic.log)表明citation/company/numeric/semantic等pass，既有metric_support requested=true但supported_citation_ids=[]导致fail；当前冻结money约束也不能覆盖纯定性答案。此为受既有规则影响的对照观察，未指定为本轮P1或启动另一修复任务。数据中心技术路线对照则PASS，定性保护的验证范围以实际样例为限。

## 新隔离副本与实际执行

延续独立审查上下文，不继承实施对话。先写合同，再建立全新副本`/tmp/aika-rr01-review07-ztp9t1pm/repo`，HOME为同级home；不沿用旧副本。排除.env*、个人.codex/.claude/.agents、缓存/构建、运行数据及依赖实体；只复用现有.venv/web/node_modules。独立Git init/fetch既有本地HEAD/read-tree，HEAD为`0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`，无新提交、无用户index/引用写入，不安装依赖。

全部业务执行使用run.py显式环境白名单，等同env -i：临时HOME/PYTHONPATH，空TEST_DATABASE_URL/DATABASE_URL及模型/embedding/Neo4j配置，QA_DISABLE_POSTGRES=true、QA_GRAPH_BACKEND=csv。真实argv/cwd/完整环境/退出码/耗时及完整日志索引见[commands.jsonl](rr01-review07-evidence/commands.jsonl)，准备命令及输出另存prepare-commands.jsonl，文件哈希保存在初始/复制清单。

| 本轮实际命令（副本内） | 退出码 | 实际结果与完整日志 |
| --- | ---: | --- |
| 未修改复审06 additional-probes.py | 0 | 10 PASS，original06.log |
| 未修改复审05 additional-probes.py | 0 | 10 PASS，original05.log |
| 未修改复审04 additional-probes.py | 0 | 22 PASS，original04.log |
| 未修改复审03 independent-probes.py | 0 | 23 PASS，original03.log |
| pytest -q -rs tests/test_rr01_review06_regressions.py tests/test_rr01_review05_regressions.py tests/test_rr01_review04_regressions.py tests/test_rr01_review03_regressions.py tests/test_rr01_review02_regressions.py tests/test_rr01_review_regressions.py tests/test_research_review.py | 0 | **143 passed，6.28s**，targeted.log；无skip，未显示告警 |
| 原复审02 integrated-redaction-probe.py | 0 | PASS、leaked_paths=[]、llm_calls.total=0，integrated.log；真实本地QAEngine/LangGraph/规则/角色事件/API，检索/生成/删除查询受控 |
| 新增additional-probes.py | **1** | **7 PASS/3 FAIL**，additional.log；2项P1及1项受既有规则影响的定性对照失败 |
| control-diagnostic.py | 0 | 只诊断初始规则，metric_support fail，不伪装对照通过，control-diagnostic.log |
| 自编audit.py | 0 | 10份原始smoke、7份冻结代码/测试、5份原脚本及旧封存材料匹配，audit.log及相应JSON |

未重复全仓test/check、前端构建或运行新smoke/e2e/eval-full；没有采信实施者705/3skip、235/3skip或原10项数量替代本轮运行。历史QA4 warn、图谱包告警与真实服务未验/跳过边界保留，没有称为本轮已消除。

## A1、冻结哈希、阅读及范围保护

自编audit.py按JSONDecoder.raw_decode读取混合CLI中的顶层JSON，独立解析此前8份原始smoke及followup4/eval-smoke.log、eval-smoke-final.log，共10份，均QA1 pass/4 warn/0 fail、score0.7093，Agent2/2、demo completed；原始SHA-256、summary及engine_status在smoke-audit.json。合同/修复说明和最新HANDOFF/PROGRESS/features仍明确更正，历史错误摘要与各轮FAIL保留，不称质量退化或diagnostic等同质量通过。

当前followup4/code-hashes.json的api.py/research_review.py及5份新增专项测试共7份哈希匹配；实际执行的4份原探针与集成脚本共5份和源文件逐字一致，见code-probe-hash-audit.json。复审04/05/06封存23/24/26份材料全部一致，见review04/05/06-preservation.json；初始及最终scope清单亦保护旧封存哈希本身与其他旧报告。

本轮已读Git状态、最新合同复审06补充、RR-01-FIX-02第五次节、followup4实施差异/冻结哈希、当前指标/分段/冻结/覆盖实现及test_rr01_review06_regressions，另定向读既有verification规则定位定性对照限制。根AGENTS/接手规则/QUALITY/相关历史合同报告及旧测试在延续的独立审查上下文已读，并本轮原样运行/哈希核对；没有把整个已有Git差异当本轮实现。

本轮只新增RR-01-REVIEW-07.md及rr01-review07-evidence；最终scope-check.json核对既有文件、HEAD/index，未改业务、既有测试、旧报告、实施文档或项目状态。不暂存提交推送、不派子代理。

未验证真实LLM/embedding/PostgreSQL/Neo4j/浏览器到后端链路、语义质量/模型错误率、费用、真实超时重试或部署。来源删除是本地假只读查询，集成仅证明真实本地执行与副本传播；指标守卫及可控错误模型响应不能证明自然语言真值。**本轮是定向离线独立FAIL，不能宣布完整RR-01、真实服务或语义质量验收；RR-01持续in_progress，CE-01～CE-05未开始。**
