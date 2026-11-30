# RR-01 复审06（2026-11-29）

## 定向独立复核合同（验证前建立）

延续复审04/05的独立审查上下文，仅有审查记忆，不继承实施对话，不宣称新会话。本轮复核第四次修复R5-05a未解析数值任务逐项保留、R5-05b完整分母修饰语归属及正确邻项保护，并核对R1/A1维持。先检查Git状态，阅读最新完成合同、RR-01-FIX-02第四次节、followup3实施差异/冻结哈希及当前实现；保留复审03/04/05所有FAIL与原探针。

先写本合同，再建立自己的全新隔离副本，不沿用旧副本；排除.env*、个人配置、运行数据和缓存/构建，临时HOME、独立Git导入本地既有HEAD、复用依赖。业务执行白名单环境、空数据库/模型变量。原样运行复审05的10项、复审04的22项、复审03的23项；六文件pytest；原实际LangGraph脱敏脚本；自编少量未知指标前/中/后、非费用指标/常见数量问法及完整分母/正确邻项对照；独立解析原始smoke JSON及核对冻结哈希。

真实argv/cwd/环境/退出码/完整输出与失败跳过边界存rr01-review06-evidence。若有残留，只报告位置/复现/严重性，不修实现。仅新增本报告与本轮证据，不改既有业务、测试、实施文档、旧报告或项目状态，不暂存提交推送、不派子代理。不调用付费模型/真实数据库、不迁移/破坏操作，不重复全仓test/check或前端构建。RR-01持续in_progress，CE-01～CE-05未开始；本轮离线独立结果不等于完整RR-01、真实服务或语义质量验收。

## 独立结论

**FAIL：原R5-05a/05b直接样例已修；同一逐项覆盖及分母口径合同仍各有P1残留（R5-06a、R5-06b）。R1/A1限定范围维持PASS。** 原10/22/23项全部PASS，六文件实际137 passed；新增10项为7 PASS/3 FAIL。3项失败均有合法完整引句及当轮答案位置，真实规则初始/最终pass，审核pass、Q1 covered，缺少所问指标/总额却没有边界提示；正文原样保留，edits=[]。

| 项目 | 结论 | 本轮独立证据 |
| --- | --- | --- |
| R5-05a未知数值任务逐项保留 | **FAIL / P1** | 金额/多少/几元问法下未知总资产前部/中部及专利数后部均能保持unknown；但改为明确询问“数额分别是”时，前后两种顺序仍遗漏总资产而双pass，见R5-06a |
| R5-05b完整分母归属 | **FAIL / P1** | 原“每股的/人均的”及扩展“每股经调整后的”已拒绝，正确邻项可pass；但“每名员工的”仍可替代总净利润，见R5-06b |
| 正确信息及邻项 | PASS（探针范围） | 新增扩展每股修饰语与每名员工对应前项营业收入均covered/pass；礼貌主体上下文正确剔除且净利润可pass；所有10项保留正文、无编辑 |
| R1删除来源副本 | PASS（限定离线范围） | 原22/23项中历史空/仅公开/混合来源、嵌套事件、输入不变/其他turn保护全部通过；原本地QAEngine→LangGraph→规则/角色事件→API脱敏PASS，leaked_paths=[]，llm_calls.total=0 |
| A1历史记录 | PASS（记录范围） | 独立读取8份原始smoke顶层JSON，QA1 pass/4 warn/0 fail、0.7093，Agent2/2、demo completed；更正及旧错误摘要保留，diagnostic退出0未当质量通过 |

## R5-06a · P1：明确数额问法仍不触发全问题数量约束

位置：`aika/agents/research_review.py:221`、`:224-238`、`:260-262`。第四次实现对全问题的数量请求仍使用`金额|多少|数值|几`枚举；“数额分别是”不匹配，未识别总资产的局部分句也不含费用类词，因此既不解析也不保留unknown。整题已有净利润约束，最后兜底同样不触发。

| 问题 | 答案（来源同句去掉[E1]） | 实际 |
| --- | --- | --- |
| 公司甲总资产和净利润数额分别是？ | 公司甲净利润12亿元[E1]。 | Q1 covered，审核/规则pass，无边界提示；冻结约束仅净利润money |
| 公司甲净利润和总资产数额分别是？ | 同上 | 同上，调换顺序仍漏总资产 |

新增`asset_before_sum`、`asset_after_sum`均FAIL。对照金额/多少/几元问法，未知指标分别在前/中/后时的`asset_before_money`、`asset_middle_countword`、`patent_after_howmany`均PASS并保持unknown。这里不要求解析或回答总资产，只要求明确数额任务无法证明覆盖时非pass；属于已有“全问题明确询问数量/金额，各非空任务必须解析或unknown”合同。只记录，不修代码。

## R5-06b · P1：每名员工分母被指标切片丢失

位置：`aika/agents/research_review.py:198`、`:205-215`及`:272-274`。分母起点仍限于每人/股/台/吨/户/件/套、人均等枚举，不含常见“每名员工”。METRIC_PATTERN又会把“员工”识别为人数指标，净利润片段从净利润处开始，分母在两个阶段均未保留/拒绝。

问题：`公司甲净利润金额是多少？`

答案：`公司甲营业收入100亿元 每名员工的净利润12万元[E1]。`

来源：`公司甲营业收入100亿元 每名员工的净利润12万元。`

新增`per_employee_total`实际Q1=covered、audit=pass、初始/最终真实规则=pass，终稿与答案逐字相同、edits=[]。所问总净利润没有依据，不应以每名员工12万元满足。对应`per_employee_neighbor`询问同一句中的营业收入100亿元可pass（PASS）；每股经调整后的写法负例及正确邻项对照也PASS，说明不能将本次已修事实隐藏。

复现全部通过真实verify_answer_support，受控审核器故意返回supported/covered，但引用ID、连续完整引句、原文偏移和当轮answer_spans均合法；未伪造确定性pass、不调用真实模型。新增[脚本](rr01-review06-evidence/additional-probes.py)与[10项完整输出](rr01-review06-evidence/additional.log)保存问题、冻结约束、来源、偏移、终稿和edits。发现残留后没有改实现、测试或探针判据。

## 全新隔离副本与本轮实际执行

延续独立审查上下文，不继承实施对话。先写合同，再用本审查者的准备流程建立新副本`/tmp/aika-rr01-review06-6w3a70iz/repo`，HOME为同级home；未复用任一旧副本。排除.env*、个人.codex/.claude/.agents、缓存、构建、依赖实体及会话/任务/日志/反馈等运行数据；复用既有.venv及web/node_modules。独立Git init/fetch本地既有HEAD/read-tree，HEAD为`0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`，不新建提交或改变用户index/引用，不安装依赖。

全部业务命令通过本轮run.py显式白名单环境执行，等同env -i：临时HOME/PYTHONPATH，空TEST_DATABASE_URL/DATABASE_URL及模型/embedding/Neo4j变量，QA_DISABLE_POSTGRES=true、QA_GRAPH_BACKEND=csv。真实argv/cwd/完整环境/退出码/耗时与完整日志索引为[commands.jsonl](rr01-review06-evidence/commands.jsonl)，准备命令/输出另存prepare-commands.jsonl；源文件与复制清单保存哈希。

| 本轮实际执行（副本内） | 退出码 | 结果及完整日志 |
| --- | ---: | --- |
| 未修改复审05 additional-probes.py | 0 | 10 PASS/0 FAIL，original10.log |
| 未修改复审04 additional-probes.py | 0 | 22 PASS/0 FAIL，original22.log |
| 未修改复审03 independent-probes.py | 0 | 23 PASS/0 FAIL，original23.log |
| pytest -q -rs tests/test_rr01_review05_regressions.py tests/test_rr01_review04_regressions.py tests/test_rr01_review03_regressions.py tests/test_rr01_review02_regressions.py tests/test_rr01_review_regressions.py tests/test_research_review.py | 0 | **137 passed，5.29s**，targeted.log；无skip、未显示告警 |
| 原复审02 integrated-redaction-probe.py | 0 | PASS、leaked_paths=[]、llm_calls.total=0，integrated.log；真实本地执行器/规则/事件/API，生成/检索/删除查询受控 |
| 本轮新增additional-probes.py | **1** | **7 PASS/3 FAIL**，additional.log，归并为上述2类P1 |
| 自编audit.py | 0 | 8份原始smoke、6份当前冻结代码/测试哈希、4份原脚本及复审04/05封存材料均匹配，audit.log及相应JSON |

没有重复全仓统一test/check、前端构建或运行新smoke/e2e/eval-full；不把实施者229/3skip、699/3skip或原10项结论当本轮证据。历史QA4 warn、图谱包告警及真实服务未验边界保留，未据此宣称无告警或完整质量通过。

## A1、冻结哈希与阅读完成

本轮audit.py独立按JSONDecoder.raw_decode读取混合CLI中的顶层QA/Agent对象，解析rr01-fix-evidence、rr01-review02-evidence、rr01-review03-evidence、rr01-fix02-evidence及其followup/followup2、followup3/eval-smoke.log、followup3/eval-smoke-final.log共8份原始日志。均QA1/4/0、0.7093，Agent2/2、demo completed；原始SHA-256、summary和engine_status保存为smoke-audit.json。合同、修复说明及最新HANDOFF/PROGRESS/features仍明确更正，历史错误3/2及失败报告未被替换。

当前followup3/code-hashes.json的api.py、research_review.py及4份新增专项测试共6份哈希全部匹配；副本实际执行的3轮原探针及集成脚本共4份与源文件逐字一致，见code-probe-hash-audit.json。复审04封存23份和复审05封存24份材料全部原样，见review04-preservation.json/review05-preservation.json；源快照还保护复审03全部材料与封存哈希清单本身。

已读本轮Git状态、最新reviewer-completion-contract顶部复审05补充、RR-01-FIX-02第四次节、followup3实施差异与冻结哈希、实际当前分段/冻结/覆盖实现及test_rr01_review05_regressions；其余根AGENTS、接手规则、QUALITY、此前报告/合同/相关实现和旧专项测试在延续的独立审查上下文已读，本轮原样执行并核对。没有把整个已有Git差异当本轮实施范围。

仅新增RR-01-REVIEW-06.md与rr01-review06-evidence/；最终scope-check.json核对已有文件、HEAD/index，未改业务代码、既有测试、实施文档、项目状态或旧报告。不暂存提交推送、不派子代理。

未验证真实LLM/embedding/PostgreSQL/Neo4j/浏览器到后端完整链路、模型语义质量/准确率、真实超时重试、费用或部署。删除来源采用本地假只读查询，集成只证明本地真实执行及副本传播；文本/指标守卫不是自然语言真值证明。**本轮是定向离线独立FAIL，不能宣布完整RR-01、真实服务或语义质量验收；RR-01持续in_progress，CE-01～CE-05未开始。**
