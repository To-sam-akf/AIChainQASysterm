# RR-01 复审08（2026-11-29）

## 定向独立复核合同（验证前建立）

延续独立审查上下文，仅继承审查记忆，不继承实施对话。先查Git状态，阅读最新合同复审07补充、RR-01-FIX-02第六次节、followup5实施差异/冻结哈希和当前实现。复核R5-07a数字分母/已完成前项边界与前后邻项，R5-07b采购额不得被台数替代或计数分支跳过，同时核对R1/A1。保留复审04/05/06/07所有封存FAIL。

先写合同，再建立全新隔离副本，不复用旧副本；排除.env*、个人配置、缓存/构建/运行数据，独立Git导入本地既有HEAD、临时HOME、依赖复用、显式白名单空数据库/模型环境。原样执行07/06/05/04/03探针10/10/10/22/23项，八文件pytest、原LangGraph脱敏探针、原始QA/Agent JSON及冻结哈希审计，独立补少量对应边界/正向对照。07的既有qualitative_income_source失败保留，逐项区分原脚本退出码、修复范围和既有限制，不用pytest成功冒充原脚本退出0。

所有真实argv/cwd/环境/退出码/完整输出存新证据；任何残留只报告严重性/位置/复现，不修代码。只新增本报告和rr01-review08-evidence，不改旧材料、业务、既有测试、实施文档或状态，不暂存提交推送、不派子代理；无付费模型/真实数据库/迁移/破坏操作。不重复全仓test/check或前端构建。RR-01保持in_progress，CE未开始；本轮不代表完整RR-01、真实服务或语义质量验收。

## 独立结论

**FAIL：R5-07a原数字分母样例已修，千位逗号分母仍有1项P1残留，并造成共享根因的1项P2正确邻项误降。R5-07b采购额在本轮范围PASS，R1/A1限定范围PASS。** 新增10项8 PASS/2 FAIL。原07脚本严格保持退出1、9 PASS/1 FAIL，仅剩既有qualitative_income_source；没有把其称为十项通过。其余原10/10/22/23项全通过，八文件实际148 passed。

| 项目 | 结论 | 独立证据 |
| --- | --- | --- |
| R5-07a数字分母/完成前项边界 | **FAIL / P1（R5-08）** | 每10/100名及表头数字分母被正确拒绝；完成的每10名员工12万元不污染后一营业收入，前净利润也保持可用。但每1,000名员工仍替代总净利润，见下节 |
| 正确邻项 | P2（同R5-08根因） | 同句营业收入100亿元在千位逗号分母前被误降unknown/warn；其他新前后邻项正例通过 |
| R5-07b采购额/金额量纲 | PASS（本轮探针范围） | 原采购额台数负例通过；新增采购额金额正例、单独采购额、12台反例与来源错单位均符合预期，正文/零编辑保留 |
| 原07定性对照 | **保留FAIL，既有规则限制** | 唯一FAIL为qualitative_income_source，initial_rules=final_rules=fail，Q1unknown/auditwarn；与P1修复及新失败分开记录，不改判据、不扩其他任务 |
| R1脱敏 | PASS（限定本地范围） | 所有原历史来源结构/输入及跨turn保护通过；原实际LangGraph脱敏PASS、leaked_paths=[]、llm_calls.total=0 |
| A1记录 | PASS（记录范围） | 独立解析11份原始顶层QA/Agent JSON，均QA1/4/0、0.7093，Agent2/2，demo completed；保留历史摘要更正与diagnostic边界 |

## R5-08 · P1：千位逗号把分母切成两个分句

位置：`aika/agents/research_review.py:198-199`、`:206`、`:211-225`。完整量值和分母首个计数的正则已明确支持`,\d{3}`，但此前_metric_segments无条件按英文逗号断句，DENOMINATOR_PREFIX也禁止逗号；因此这些正则拿不到完整的“每1,000名员工”。第一片段留下“每1”污染前收入，第二片段净利润重新开始且不含分母。

同一合法连续来源原句：`公司甲营业收入100亿元 每1,000名员工的净利润12万元。`

答案仅增加[E1]，其余逐字相同：`公司甲营业收入100亿元 每1,000名员工的净利润12万元[E1]。`

| 问题 | 期望 | 实际 |
| --- | --- | --- |
| 公司甲净利润金额是多少？ | unknown、非pass；不从每千人值推算总额 | Q1 covered、audit pass、初始/最终真实规则pass，无边界提示（P1） |
| 公司甲营业收入金额是多少？ | covered/pass，100亿元是独立正确前项 | Q1 unknown、audit warn、初始规则pass→最终warn（共享根因P2） |

`grouped_number_denominator`与`previous_total_before_grouped_denominator`均FAIL。两项都保留正文且edits=[]；不能把误降级说成删文。首项不是量值换算请求，也不要求支持特殊指标推断，分母无法保留时应保守unknown。

新增对照：不带千位逗号的每100名员工、表头每100名员工净利润均拒绝总额；研发投入每10名员工12万元之后的营业收入100亿元可pass；净利润12亿元在每10名员工研发投入之前亦可pass。以上8项PASS与2项FAIL全部在[additional.log](rr01-review08-evidence/additional.log)，[脚本](rr01-review08-evidence/additional-probes.py)完整保留。使用真实verify_answer_support及故意返回supported/covered的受控模型，连续完整引句/原文偏移/当轮位置合法；没有伪造规则pass，不调用真实模型。

## 原07失败与pytest通过的独立判断

原07脚本未改动，原样执行确为**退出1、9 PASS/1 FAIL**。`numbered_denominator`与`equipment_purchase_amount`两项原P1现PASS；唯一FAIL为qualitative_income_source：既有初始metric_support fail，审核另冻结营业收入money，纯定性来源回答不能覆盖，最终fail/warn及正文边界保留。复审07已诊断其既有规则限制，本轮不将该限制认定为两项原P1未修，也不称它已通过。

`tests/test_rr01_review07_regressions.py`明确断言原进程退出1、唯一失败名称、初始/最终fail及9/1汇总；它没有修改旧探针或弱化两项P1。因此八文件148 passed与原脚本退出1可以同时成立，含义分别为“期望的工程合同/已知限制记录一致”和“原探针完整通过仍未满足”，不能互相替换。另有新R5-08安全残留，本轮总体FAIL无须依赖该既有限制。

## 全新环境与实际命令

本轮延续独立审查上下文，不继承实施对话。先写合同，再建立新副本`/tmp/aika-rr01-review08-set5rbjb/repo`，HOME为同级home，不复用旧副本。排除.env*、个人.codex/.claude/.agents、缓存/构建/运行数据及依赖实体，复用现有.venv与web/node_modules。独立Git init/fetch本地既有HEAD/read-tree，HEAD为`0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`；不新建提交或写用户index/引用，不安装依赖。

业务执行全部由run.py显式白名单环境运行，等同env -i：临时HOME/PYTHONPATH，空TEST_DATABASE_URL/DATABASE_URL及模型/embedding/Neo4j配置，QA_DISABLE_POSTGRES=true、QA_GRAPH_BACKEND=csv。完整真实argv/cwd/环境/退出码/耗时和原始日志索引见[commands.jsonl](rr01-review08-evidence/commands.jsonl)，准备命令/输出为prepare-commands.jsonl，初始/复制清单保存哈希。

| 本轮实际执行（副本内） | 退出码 | 实际结果及日志 |
| --- | ---: | --- |
| 未修改复审07 additional-probes.py | **1** | **9 PASS/1 FAIL**，唯一既有定性限制，original07.log |
| 未修改复审06 additional-probes.py | 0 | 10 PASS，original06.log |
| 未修改复审05 additional-probes.py | 0 | 10 PASS，original05.log |
| 未修改复审04 additional-probes.py | 0 | 22 PASS，original04.log |
| 未修改复审03 independent-probes.py | 0 | 23 PASS，original03.log |
| pytest -q -rs tests/test_rr01_review07_regressions.py tests/test_rr01_review06_regressions.py tests/test_rr01_review05_regressions.py tests/test_rr01_review04_regressions.py tests/test_rr01_review03_regressions.py tests/test_rr01_review02_regressions.py tests/test_rr01_review_regressions.py tests/test_research_review.py | 0 | **148 passed，7.34s**，targeted.log；无skip、未显示告警 |
| 原复审02 integrated-redaction-probe.py | 0 | PASS、leaked_paths=[]、llm_calls.total=0，integrated.log；本地真实执行器/规则/角色事件/API，检索/生成/删除查询受控 |
| 新增additional-probes.py | **1** | **8 PASS/2 FAIL**，additional.log；1项P1及共享根因的1项P2邻项影响 |
| 自编audit.py | 0 | 11份原始smoke、8份冻结代码/测试、6份原脚本及旧封存材料匹配，audit.log及对应JSON |

不重复全仓test/check或前端构建，未运行新的smoke/e2e/eval-full；未用实施者148/240/710数量替代本轮独立运行。历史QA4 warn、图谱包告警与真实服务未验/跳过限制保留，原07的既有限制也没有隐藏。

## A1、冻结材料、阅读与范围

本轮audit.py以JSONDecoder.raw_decode独立读取混合CLI顶层QA/Agent对象：此前10份smoke及followup5/eval-smoke.log共11份，均QA1 pass/4 warn/0 fail、score0.7093、Agent2/2、demo completed；原始SHA-256、summary和engine_status为smoke-audit.json。合同/修复说明及最新HANDOFF/PROGRESS/features仍保留更正，历史3/2错误摘要未覆盖，不将diagnostic退出0称质量通过。

followup5/code-hashes.json中的api.py/research_review.py及6份新增专项测试共8份当前冻结哈希匹配；执行的5份原探针与集成脚本共6份和源文件逐字相同，见code-probe-hash-audit.json。复审04/05/06/07封存23/24/26/30份全部一致，见review04/05/06/07-preservation.json；初始/最终scope快照亦保护各封存清单及此前全部旧材料。

已读本轮Git状态、最新完成合同复审07补充、RR-01-FIX-02第六次节、followup5实施差异/冻结哈希、当前分母/完成量值/金额冻结/覆盖实现及test_rr01_review07_regressions。根AGENTS、接手规则、QUALITY、历史合同报告与旧实现/测试在延续独立上下文已读，并本轮原样执行/哈希核对；没有将整个已有Git差异当本轮实施。

本轮只新增RR-01-REVIEW-08.md与rr01-review08-evidence；最终scope-check.json核对既有文件、HEAD/index，未改业务、既有测试、实施文档、旧材料或项目状态。不暂存提交推送、不派子代理。

未验证真实LLM/embedding/PostgreSQL/Neo4j/浏览器到后端链路、模型语义质量/错误率、费用、真实超时重试或部署。源删除使用本地假只读查询，集成只证明真实本地执行及副本传播；文本守卫不能证明自然语言事实真值。**本轮仅为定向离线独立FAIL，不等于完整RR-01、真实服务或语义质量验收；RR-01持续in_progress，CE未开始。**
