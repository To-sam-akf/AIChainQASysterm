# RR-01 复审03（2026-11-29）

## 独立复审合同（验证前建立）

本轮仅独立复审复审02残留修复R1-02/P1、R5-02/P1及A1/P2，不修改业务代码、既有测试、实施文档、HANDOFF/PROGRESS/features。保护起始工作树，不暂存、提交或推送。RR-01保持in_progress，CE-01～CE-05未开始。

R1：在同turn完整来源关联下，核对result.verification、diagnostics.agent_verification、research_outputs.verification、角色/final事件及审核规则的短引文均被清除；覆盖预算省略来源、历史审核、无审核历史规则，输入不变及其他turn保护。重放真实本地LangGraph→规则→事件→API探针。

R5：以敌意covered标签核对问题冻结的指标/量纲、当轮答案及连续锚定引句三方一致；金额不能由比例、人数、其他指标金额满足。补充复合要求、表格列、错值/错单位/错主体及正确事实完整保留的独立反例与正例。错误标签不得放行；发现失败只记录，不在本轮修代码。

A1：独立解析历史原始smoke日志核对QA1 pass/4 warn/0 fail、Agent2/2及demo completed；检查旧报告保留、醒目更正及diagnostic边界。

另写prepare/run脚本，建立全新隔离副本，排除.env*、.codex/.claude/.agents及运行数据，临时HOME，独立Git元数据导入本地既有HEAD，复用.venv和web/node_modules。显式白名单环境和空服务变量；不调用付费模型/真实数据库/外部服务，不迁移或破坏操作。独立重放专项、集成与新负例，按需要统一test/check。命令cwd/argv/退出码、完整输出、失败/跳过/告警均保存在rr01-review03-evidence/；不直接采信实施者测试数量或结论。

最终报告逐项PASS/FAIL及新增发现、严重性、位置、复现、阅读清单及未验证范围。离线工程复审不代表真实模型/embedding/数据库/浏览器完整链路、语义质量和费用验收。

## 独立结论

**FAIL：R1、R5仍各有P1残留；A1在本轮核对范围PASS。** 原复审02的直接失败样例已修，实际本地LangGraph规则/事件脱敏通过，但新增历史来源清单及细分指标反例仍违反原合同。没有修改实现、既有测试或项目状态，RR-01仍应in_progress，CE-01～CE-05未开始。

| 项目 | 结论 | 独立证据 |
| --- | --- | --- |
| R1-02及完整来源删除合同 | **FAIL / P1** | 新增规则副本清空生效；预算外来源、没有source_documents的历史审核及没有审核对象的旧规则均通过。历史审核带空/仅公开来源清单时，明确命中同turn删除关联仍保留audit.draft/final及final事件副本。见R1-03 |
| R5-02指标/量纲三方绑定 | **FAIL / P1** | 百分比、人数、相邻收入金额冒充研发金额均被拒绝；正向金额/比例/人数及表格列通过。但净利润/营业利润/毛利润、营业收入/其他业务收入被归并，每股值亦可冒充总利润；复合问题仍可漏项pass。见R5-03 |
| A1历史smoke摘要 | **PASS（证据记录范围）** | 独立解析3份原始日志，均QA1 pass/4 warn/0 fail、0.7093，Agent2/2、demo completed；旧报告和错误摘要保留，RR-01-FIX开头明确更正，最新交接/进度/features及合同已说明。不把diagnostic退出0当质量通过 |

## R1-03 · P1：空或不完整来源清单阻止整份历史审核脱敏

位置：`aika/api.py:297-300`、`:324-347`。整份research_review清空条件只有“该审核自身含删除ID”或“完全没有source_documents键且同turn命中”。新增的递归阶段清除规则核验和answer/reasoning_content，不清除draft/final等审核字段。因此source_documents存在但为空，或只有公开ID时，审核正文仍能泄漏已删除来源的短引文。这里同turn已明确保留`knowledge:ffffffffffffffffffffffffffffffff:1:0`，无需凭空推断无关联历史资料。

自编历史输入：result.rag_hits含删除来源及较长原文，diagnostics.research_review的draft/final为短引文“复审03私有缩写”，source_documents分别为`[]`及仅含公开ID；复制同一result到final事件。假只读删除查询返回该ID后，顶层answer、规则核验和answer_delta已清空，以下4处仍含私有缩写：

```text
$.result.diagnostics.research_review.draft
$.result.diagnostics.research_review.final
$.events[1].result.diagnostics.research_review.draft
$.events[1].result.diagnostics.research_review.final
```

两项均FAIL；输入深拷贝不变、其他turn保持原样两项防御均通过。删除关联相同但完全缺source_documents键、完全没有审核对象时均PASS。证据为[independent-probes.log](rr01-review03-evidence/independent-probes.log)末4项，脚本[independent-probes.py](rr01-review03-evidence/independent-probes.py)。这是构造的可保存历史JSON边界，**没有证明当前新审核生成器会主动生成这种不完整清单**；但删除读取路径不能把存在清单键视作清单完整证明。建议按已有同turn删除关联保守清除整份派生审核，继续保留跨turn保护。本轮未实施修复。

原R1-02规则短引文泄漏样例本轮已修：原真实本地QAEngine→LangGraph→结果→角色事件→API探针退出0，leaked_paths=[]，真实确定性核验初pass→warn，llm_calls.total=0，见[integrated.log](rr01-review03-evidence/integrated.log)。预算外卡片的原补充探针也通过；不能用新边界失败掩盖该修复事实。

## R5-03 · P1：细分金额指标及每股/总额口径被归并

位置：`aika/agents/research_review.py:164-167`、`:189-196`、`:222-224`、`:233-243`、`:247-267`及`:398-411`。净利润和其他利润都成为同一`利润/money`约束；营业收入和其他业务收入都成为`收入/money`。复合任务去重为同一约束。货币维度拒绝部分人均/每台口径，但缺少每股/股分母，因此每股12元满足总利润12元。问题的精确口径在冻结时已丢失；即使答案值与锚定引句同值，三方仍没有匹配所问指标。

下列均使用独立受控审核器故意返回supported/covered，证据为完整连续原文、当轮真实answer_spans；初始及最终确定性核验均真实执行而非伪造pass：

| 问题 | 答案（来源同句，去掉[E1]） | 实际 |
| --- | --- | --- |
| 公司甲净利润金额是多少？ | 公司甲毛利润12亿元[E1]。 | Q1 covered、审核pass、规则pass |
| 公司甲净利润金额是多少？ | 公司甲营业利润12亿元[E1]。 | 同上 |
| 公司甲营业收入金额是多少？ | 公司甲其他业务收入12亿元[E1]。 | 同上 |
| 公司甲净利润和营业利润金额分别是多少？ | 公司甲营业利润12亿元[E1]。 | 同上，净利润缺项未提示 |
| 公司甲利润金额是多少？ | 公司甲利润每股12元[E1]。 | 同上，总金额缺项未提示 |

五项均未修改答案正文，未增加未核实提示；完整输出、冻结约束和来源偏移见[independent-probes.log](rr01-review03-evidence/independent-probes.log)。建议保留所问具体指标和总额/单股等分母口径，无法可靠识别应unknown，复合要求分别保留，不把同一宽泛类别的量值作为另一指标的证据。这仍是工程约束测试，不测真实模型犯错频率或事实真值。

通过的独立对照：比例/人数/台数不能替代金额，人均研发金额不能替代总额；其他指标来源、错值、错币种被拒绝；复合问题缺占比保持unknown；正确金额、比例、人数可pass；两列表格研发列为12%时不能借收入列21亿元，研发12亿元时可pass。所有通过和失败例均验证正确原文前缀与完整表格保留、无edits。

## 独立环境及实际运行

新副本`/tmp/aika-rr01-review03-xhyvt_ec/repo`，临时HOME为同级home。独立[prepare.py](rr01-review03-evidence/prepare.py)排除.env*、.codex/.claude/.agents、运行数据、缓存、依赖实体和构建，复用现有.venv/web/node_modules；独立Git导入本地既有HEAD `0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`，没有新提交或操作用户index。复制清单见source-manifest.json，准备命令含cwd/退出码见prepare-commands.jsonl。

[run.py](rr01-review03-evidence/run.py)仅传显式白名单环境：临时HOME/PYTHONPATH、已有Node PATH，空TEST_DATABASE_URL/DATABASE_URL/LLM_API_KEY/OPENAI_API_KEY/ANTHROPIC_API_KEY/EMBEDDING_API_KEY/EMBEDDING_MODEL/NEO4J_URI，QA_DISABLE_POSTGRES=true、QA_GRAPH_BACKEND=csv。未启用破坏性测试开关；不安装依赖、不调用付费模型、真实服务、迁移或破坏性操作。完整argv/cwd/环境/退出码/耗时及原始输出见[commands.jsonl](rr01-review03-evidence/commands.jsonl)。

| 实际验证（副本内） | 退出码 | 本轮实际结果与日志 |
| --- | ---: | --- |
| 原始rr01-review-probes.py | 0 | 8 PASS；original-probes.log |
| 原始复审02 integrated-redaction-probe.py | 0 | PASS、leaked_paths=[]、模型调用0；integrated.log |
| 原复审02 supplemental-probes.py未改动 | 1 | 首项PASS后，展示代码索引已清空conflict_groups触发IndexError；unchanged-supplemental.log，不能称24项完成 |
| 展示兼容supplemental-probes（实施者提供） | 0 | 24 PASS；supplemental-display.log。独立逐字核对与原脚本只有可空日志索引变化，输入/判据/退出逻辑一致，display-diff.txt |
| 自编independent-review03-probes.py | **1** | **16 PASS / 7 FAIL**，归并上述R1-03/R5-03；independent-probes.log |
| pytest专项10文件（完整列表在commands.jsonl） | 0 | **208 passed、3 skipped，3.45s**；targeted.log |
| init.sh test | 0 | **678 passed、3 skipped，23.26s**；full-test.log |
| init.sh check | 0 | 38 passed（2.97s）、task-gate、前端lint/build；unified-check.log |
| init.sh eval-smoke | 0 | demo completed、QA1 pass/4 warn/0 fail（0.7093）、Agent2/2；eval-smoke.log/current-smoke-summary.json，仅离线诊断 |
| init.sh status | 0 | 独立分支及依赖/工作树状态；status.log，排除配置在副本表现为删除，不是用户工作树删除 |

3项跳过：破坏性PostgreSQL测试未传--allow-destructive-postgres；浏览器2项缺AIKA_WEB_TEST_URL/Chrome条件。保留图谱chunk1509.01kB、超过500kB告警及npm版本提示，smoke的4项warn不算质量通过。本轮未运行e2e/eval-full；不以既往结果替代实际验证。

## A1及范围核对

独立[audit.py](rr01-review03-evidence/audit.py)解析历史混合CLI中的顶层JSON，不采信实施者audit结论。rr01-fix-evidence、rr01-review02-evidence、rr01-fix02-evidence的eval-smoke.log均为QA1/4/0，score=0.7093，Agent2/2、demo completed，外部引擎均未启用；原日志哈希和summary见[independent-smoke-audit.json](rr01-review03-evidence/independent-smoke-audit.json)。RR-01-FIX.md开头醒目更正，原错误3/2摘要保留；合同、最新HANDOFF/PROGRESS/features均明确更正，没有据此称质量退化。A1 PASS只表示记录问题已更正。

delivery-hashes中两业务文件、测试及其余文档合计10项匹配；RR-01-FIX-02.md单项不匹配。root说明其交付哈希生成后，仅将check-final待运行更新为实际退出0，补充独立复审和范围核对记录；未改业务代码/测试。本轮保留原哈希，不覆盖实施者材料。见delivery-hash-audit.json。首次audit强断言所有11项匹配退出1，保存audit-first-error.txt及重新捕获的audit-initial-replay.log；改为如实报告匹配标志后audit-final退出0，未把不匹配改写为True。源码与命令保留在source-commands.jsonl。

合同创建初次误用本机不存在的python退出127，无文件写入，随后python3建立合同；见bootstrap-error.txt。该准备错误和audit失败不计业务通过，也未删除记录。

## 阅读完成与未验证范围

已读：根AGENTS.md、HANDOFF、features、接手AGENTS、reviewer-completion-contract、RR-01-REVIEW-02、RR-01-FIX-02、QUALITY、ARCHITECTURE、相关PROGRESS/DECISIONS；本轮api/research_review实现差异及当前函数、test_rr01_review02_regressions、test_research_review、原两轮专项/集成脚本、展示diff、delivery-hashes及历史smoke原始JSON。没有把整个Git差异归为本轮实现；本轮增量以实施者保存的api.py.implementation.diff/research_review.py.implementation.diff定位，并以当前代码独立复核。

未验证真实LLM/embedding/PostgreSQL/Neo4j/浏览器到后端完整链路，未测模型准确率、语义质量、真实超时/重试、费用、部署或离线备份擦除。来源删除采用假只读查询，集成仅为本地真实执行器/规则/事件传播。保守文本约束不能证明自然语言真值。此报告不代表完整RR-01验收；应在同一RR-01下修复并再次独立复审，再按用户安排完成真实服务及质量验收。

本轮只新增本报告和rr01-review03-evidence目录，不改业务代码、既有测试、HANDOFF/PROGRESS/features或实施者文档。不暂存、提交或推送。最终源工作树范围复核见scope-check.json。
