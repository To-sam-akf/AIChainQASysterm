# RR-01 复审04（2026-11-29）

## 独立复核合同（验证前建立）

本轮只定向复核复审03后第二次修复R1-03/P1、R5-03/P1及A1记录纠错。先检查Git状态并阅读交接、功能状态、接手规则、完成合同、复审02/03、修复02和质量文档；当前代码及followup差异为核对对象，不将整个已有Git差异当作本轮。

R1须清除同turn明确删除关联的全部派生审核/规则/事件副本，包括空、仅公开和不完整历史来源清单；输入对象及无关联turn不变。R5须保留具体利润/收入指标与复合任务，拒绝每股/人均/每台等分母替代总额，表格须绑定实际列与表头；同时保留正确事实、完整表格及正向对照。A1须从原始smoke顶层JSON独立核对1 pass/4 warn/0 fail及更正说明，不把diagnostic退出0当质量通过。

建立全新隔离副本，排除.env*、个人配置和运行数据，独立Git元数据导入既有本地HEAD；临时HOME，复用现有依赖，显式白名单环境、空数据库和模型变量。实际运行复审03未修改23项脚本、原LangGraph集成脚本、四个指定pytest文件及独立新增边界/正向探针。完整argv/cwd/环境/退出码/输出保存rr01-review04-evidence。发现新失败只记录、不修实现。

仅新增本报告和本轮证据；不改业务代码、既有测试、实施文档或HANDOFF/PROGRESS/features，不暂存提交推送，不派子代理。不调用付费模型、真实数据库、迁移或破坏操作。RR-01继续in_progress，CE-01～CE-05未开始。最终逐项PASS/FAIL、严重性、位置、复现与未验证边界如实记录；本轮不代表真实服务、语义质量或完整RR-01验收。


## 独立结论

**FAIL：R1-03在本轮离线复核范围PASS；R5仍有两类P1残留；A1在证据记录范围PASS。** 上一轮23项直接复现已修复，不能因此推断完整指标覆盖合同通过。本轮新22项为17 PASS/5 FAIL，5个失败均表现为遗漏所问总金额却仍Q1=covered、audit=pass、真实确定性规则=pass，正文没有边界提示。

| 项目 | 结论 | 独立证据 |
| --- | --- | --- |
| R1-03历史来源清单/所有副本脱敏 | PASS（限定离线范围） | 原23项中4种历史来源结构通过；新增4项从嵌套final事件关联删除来源，审核清单空/仅公开/混合/None均清除私有短引句；输入不变且公开turn不变；原实际LangGraph集成leaked_paths=[]、llm_calls.total=0 |
| R5-03具体利润/收入分开 | 原失败样例PASS；整体合同FAIL | 原脚本全部23 PASS；新增6种具体金额正例、两个已识别指标的复合正反例通过，但未识别金额指标混合与第二指标前缀仍双pass，见R5-04a/b |
| 表格/正确事实保持 | PASS（探针范围） | 新4种表格对照保持完整表格与零编辑，正确总金额表格可covered；原两列表格正反例也通过。分母表头仅有数字的3例不能单独区分“单位未解析”与“分母被拒绝”，不据此声称表头分母完整验收 |
| A1历史smoke更正 | PASS（记录范围） | 独立解析5份原始顶层JSON，QA1 pass/4 warn/0 fail、score=0.7093，Agent2/2，demo completed；更正文档及旧错误摘要保留。未把diagnostic退出0称质量通过 |

## R5-04a · P1：复合问题含未识别金额指标时静默丢项

代码位置：`aika/agents/research_review.py:215-218`、`:235-242`及`:285-292`。`_quantity_constraints`只在整份constraints为空时添加“未识别金额指标”；复合任务已有净利润时，销售费用既可能被继承为上一指标，也可能被直接忽略。最终只剩净利润money约束，任务关键词又不含销售费用，敌意covered标签因此可放行。

| 问题 | 答案（来源同句去掉[E1]） | 实际 |
| --- | --- | --- |
| 公司甲净利润和销售费用金额分别是多少？ | 公司甲净利润12亿元[E1]。 | Q1 covered；audit/rules pass；无边界提示 |
| 同上 | 公司甲净利润12亿元，管理费用20亿元[E1]。 | 同上，错误费用指标也不阻止pass |
| 公司甲销售费用和净利润金额分别是多少？ | 公司甲净利润12亿元[E1]。 | 同上，调换顺序仍漏项 |

三项均应unknown/非pass，并保留净利润事实。独立脚本`compound_unknown_missing`、`compound_unknown_wrong_indicator`、`compound_unknown_first`全部FAIL；冻结约束都仅为`[{"metric":"净利润","dimension":"money"}]`。这是原“复合任务逐项保留、未识别金额unknown”合同中的残留，不是新增功能要求。建议逐项保留无法识别的金额请求，不能因另一已识别指标存在而吞掉。本轮未修代码。

## R5-04b · P1：同分句第二指标前的分母前缀被截去

代码位置：`aika/agents/research_review.py:200-209`、`:246-257`。本次前缀保留仅针对`index==0`；第二个指标仍从`match.start()`切片，`每股`/`人均`被分给前一指标，净利润片段变成无分母的金额。答案和来源使用同一逻辑，三方匹配无法发现所问总金额缺项。

问题均为`公司甲净利润金额是多少？`；来源是对应完整连续原句，答案仅增加[E1]：

| 答案 | 实际 |
| --- | --- |
| 公司甲营业收入100亿元 每股净利润12元[E1]。 | Q1 covered；audit/rules pass；无边界提示 |
| 公司甲营业收入100亿元 人均净利润12万元[E1]。 | 同上 |

两项分别为`second_metric_prefix_per_share`、`second_metric_prefix_per_person`，均FAIL。不是用孤立内部函数判失败：实际`verify_answer_support`执行，受控审核器故意返回supported/covered，来源引句为整句，所有当轮answer_spans及原文偏移合法，结果仍双pass。相同每股限定置于首个指标时被拒绝（PASS），证明漏项与切片位置相关。建议将每个指标的前置分母口径保留并绑定到该指标，无法证明总额时unknown。本轮未修代码。

完整5个失败输入/输出、冻结约束、审核原文位置、终稿和edits在[additional.log](rr01-review04-evidence/additional.log)；脚本[additional-probes.py](rr01-review04-evidence/additional-probes.py)可在隔离副本原样重放。17项PASS也保留，不用新失败否定已修复的具体指标区分与脱敏结果。

## 独立环境与实际执行

先写合同，再用本轮自编[prepare.py](rr01-review04-evidence/prepare.py)建立全新副本`/tmp/aika-rr01-review04-zz50xtix/repo`，临时HOME为同级`home`；没有沿用实施者或上一复审副本。排除.env*、.codex/.claude/.agents、依赖实体、缓存、构建及会话/任务/日志/反馈等运行数据。独立git init/fetch本地既有HEAD/read-tree，HEAD为`0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`；只复用现有.venv及web/node_modules。没有创建提交、改用户Git引用或暂存区。

业务执行全部通过[run.py](rr01-review04-evidence/run.py)的显式环境字典，等同env -i；临时HOME/PYTHONPATH，空TEST_DATABASE_URL/DATABASE_URL及模型/embedding/Neo4j变量，QA_DISABLE_POSTGRES=true、QA_GRAPH_BACKEND=csv。准备阶段只做文件与本地Git操作，不执行业务。每次实际argv/cwd/环境/退出码/耗时及完整输出索引见[commands.jsonl](rr01-review04-evidence/commands.jsonl)，准备命令及完整输出见prepare-commands.jsonl；源文件初始快照及副本清单另存source-before.json/copy-manifest.json。

| 实际执行（副本内） | 退出码 | 本轮实际结果 |
| --- | ---: | --- |
| 未改动复审03 independent-probes.py | 0 | 23 PASS/0 FAIL；original23.log |
| 未改动复审02 integrated-redaction-probe.py | 0 | PASS、leaked_paths=[]、llm_calls.total=0；integrated.log；真实本地QAEngine/LangGraph/规则/角色事件/API，检索/生成和删除查询受控 |
| pytest -q -rs tests/test_rr01_review03_regressions.py tests/test_rr01_review02_regressions.py tests/test_rr01_review_regressions.py tests/test_research_review.py | 0 | **130 passed，3.96s；零跳过、未显示告警**；targeted.log |
| 新增additional-probes.py | **1** | **17 PASS/5 FAIL**；additional.log；失败归为R5-04a/b，未修改输入或判据重跑为通过 |
| 自编audit.py | 0 | 历史5份smoke原始JSON一致；当前业务代码、指定新增测试哈希及原两脚本匹配；audit.log、smoke-audit.json、code-probe-hash-audit.json |
| init.sh status | 0 | 本轮独立副本状态、HEAD及依赖检查；status.log |

按定向范围没有重复全仓test/check/eval-smoke或前端构建，没有运行e2e/eval-full；实施者692/3skip及上一复审全量结果未冒充本轮实际结果。历史前端包体积告警、QA4 warn及真实服务跳过边界仍保留，本轮没有重新验证或消除它们。

## A1、阅读完成及范围

自编audit.py从混合CLI文本按raw_decode跳过非JSON并逐个读取顶层对象，分别识别QA及Agent summary，独立核对rr01-fix-evidence、rr01-review02-evidence、rr01-review03-evidence、rr01-fix02-evidence及其followup的eval-smoke.log。五份均1/4/0、0.7093，Agent2/2、demo completed，engine_status外部LLM/embedding/数据库均未启用。原始日志SHA-256及summary保存在smoke-audit.json；未覆盖任何历史日志或复审03的16/7结果。RR-01-FIX、合同及最新HANDOFF/PROGRESS/features已明确更正，历史3/2文字保留且没有称本轮退化。

已读：根AGENTS.md；HANDOFF/features/接手AGENTS/reviewer-completion-contract/RR-01-REVIEW-02/RR-01-REVIEW-03/RR-01-FIX-02；QUALITY；相关PROGRESS/DECISIONS条目；本轮followup两份implementation.diff及code-hashes；实际api.py脱敏函数、research_review.py实现、四份指定测试及原23项/真实LangGraph集成脚本、历史audit与smoke原始顶层JSON。没有将整个Git diff视作本轮实现。四份实施冻结code-hashes及两份执行脚本均匹配。

本轮只新增RR-01-REVIEW-04.md及rr01-review04-evidence目录；最终scope-check.json核对已有Git可见文件哈希、HEAD及index，业务代码、既有测试和项目状态文件均未由本复审修改。未暂存、提交、推送，不派子代理。

未验证真实LLM/embedding/PostgreSQL/Neo4j/浏览器到后端完整链路、语义质量/准确率、费用、真实超时重试或生产部署。源删除使用假只读查询，集成仅证明本地真实执行器及副本传播。保守指标约束和受控错误模型响应不能证明自然语言真值或实际模型错误频率。**本报告不是完整RR-01或真实服务/语义质量验收；RR-01保持in_progress，CE-01～CE-05未开始。**
