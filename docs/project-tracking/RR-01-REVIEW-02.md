# RR-01 R1～R6 独立复审（2026-11-29）

## 独立复审验收合同（先于验证建立）

本轮只审查当前工作树的 R1～R6 修复及其与既有核验、API 删除和流式事件的交互，不修改业务代码或既有测试。起始先执行 Git 状态及统一 status；保存初始状态、文件哈希及暂存区状态，保护已有改动。不暂存、提交或推送，不调用付费模型、不连接真实数据库，不运行迁移或破坏性操作。

验收逐项核对：R1 预算省略/空正文/原始候选来源及历史审核的删除关联，覆盖初稿、终稿、事件和规则快照；R2 单点修订保留正确事实、数字、引用及原文字节；R3 研究路径不经旧兜底删除正确子句或完整表格，规则失败不能被模型放行；R4 新增反证后以完整证据重新进行真实确定性核验，并如实处理异常和超时；R5 引句连续完整、来源偏移可重放，covered 绑定当轮答案位置和真实公司主体；R6 空格、换行及小数不能拼接数字。另审查旧断言调整是否符合原合同且维持失败判定和终稿一致性。

创建新的隔离工作树副本，排除 .env*、个人配置及运行数据，使用独立 Git 元数据和临时 HOME、白名单环境及空服务变量，复用已有依赖。独立重放原始探针、专项回归、统一 test/check/eval-smoke；自行编写补充负例，不直接采信历史 636 passed。保存实际命令、退出码、完整输出、失败、跳过和告警。负例失败同样是复审结果，不在本轮修复实现。

最终逐项给出 PASS/FAIL、代码位置、输入输出证据和未验证范围；更新交接、进度和功能状态，保留历史报告。离线复审不能代表真实模型、embedding、数据库、浏览器完整链路或独立语义质量验收。RR-01 完整验收前保持 in_progress；CE-01～CE-05 保持未开始，不冻结已验收基线。

## 结果

**FAIL：R1、R5 各残留 1 项 P1；另有 1 项 P2 证据摘要不一致。R2、R3、R4、R6 在本轮离线复审范围内 PASS。** 原始八项探针全部通过，但新增负例发现规则/事件副本漏脱敏，以及金额要求被其他量纲冒充覆盖。既有测试调整本身符合保留原文的合同，未发现通过改断言掩盖原六项直接复现；新增边界尚无足够保护。

本轮由独立审查上下文执行，只新增审查材料及更新项目跟踪，不修改业务代码或既有测试。RR-01 仍为唯一 `in_progress` 任务；CE-01～CE-05 未开始。没有执行真实服务或完整质量验收，不冻结已验收基线。

| 原问题 | 结论 | 实现位置与本轮证据 |
|---|---|---|
| R1 预算外来源、历史审核及所有副本脱敏 | **FAIL / P1** | `research_review.py:102,368` 的独立来源清单及 `api.py:296` 的整份审核删除生效，初稿/终稿/answer_delta、旧审核有同 turn 关联时也清空；但 `api.py:324` 仅继续清除答案字段，遗漏无来源 ID 的规则快照和角色事件短引文，见 R1-02 |
| R2 局部修订保留正确事实、数字及引用 | **PASS** | `research_review.py:133,413,449`：全部文字结构一致且单数字差异才修订；原连接词负例保留正文，补充完整复合句仅改99→20，邻句及其 `[E2]` 引用逐字保留，无法对齐不编辑 |
| R3 禁止旧兜底删除正确子句/表格 | **PASS** | `research_review.py:469`、`langgraph_runner.py:605,623`：研究审核已有审计时不进旧删句兜底；原4行表格及新增5行3列表格完整保留，规则 fail 及明确提示保留；专项流式终稿与审计一致 |
| R4 完整证据集合重新确定性核验 | **PASS** | `research_review.py:350,460,467`：即使答案未变，新增 raw 后也重新核验；原探针及预算外私有反证均实际复核1次，初始pass→warn且含路线冲突；重新核验异常不返回终稿。`langgraph_runner.py:577` 的初始规则仍保留 |
| R5 完整引句、来源偏移、当轮答案及任务覆盖 | **FAIL / P1** | `research_review.py:114,227,273` 的连续完整引句、来源切片和当轮定位有效；旧轮摘录、局部前后缀、遗漏真实公司均不能pass；但 `research_review.py:288` 把金额与百分比/人数等量纲共用，仍可漏答金额而pass，见 R5-02 |
| R6 空白拼数 | **PASS** | `research_review.py:114` 直接匹配实际来源，原 `1 0→10` 拒绝；补充制表、CRLF、小数空格负例均拒绝，精确带空白引句及偏移完整保留 |
| 旧测试断言调整 | **PASS（范围限定）** | 已取得修复前文件并核对其SHA-256与修复记录的before一致，逐项比较4个测试文件及探针；详见下节及 `test-assertion-diff.log`。PASS不代表补充边界已覆盖 |

## 残留问题与可重放证据

### R1-02 · P1：规则核验及角色事件的无来源标识短引文仍泄露

位置：[`api.py:311`](../../aika/api.py#L311)、[`api.py:324`](../../aika/api.py#L324)；交互来源为 [`verification.py:393`](../../aika/agents/verification.py#L393)、[`agent_runner.py:678`](../../aika/agent_runner.py#L678)、[`agent_runner.py:705`](../../aika/agent_runner.py#L705)、[`research_agent.py:82`](../../aika/research_agent.py#L82)、[`langgraph_runner.py:265`](../../aika/langgraph_runner.py#L265)。

`conflict_claim` 只保留短引文、标题、claim/citation等，不保留 `semantic_ref_id`。新增反证进入真实确定性核验后，冲突短引文随 `verification` 被复制到结果、diagnostics、研究输出和角色事件。API虽然发现独立来源清单并清空整份 `research_review`，后续只清除 `answer`、`reasoning_content` 和 `answer_delta.content`；缺来源ID的冲突对象不会进入证据脱敏分支。

独立补充负例将私有LPO反证排除在模型卡片预算之外（`ReviewLimits(cards=1)`），保留公开CPO原卡，实际规则由pass变warn；构造同等存储结构后，审核与终稿正确脱敏，但 `result.verification`、`diagnostics.agent_verification`、角色事件及final事件中的 `conflict_groups[0].claim_b.evidence` 均仍含私有原文。历史审核补充同 turn 的原 `rag_hits` 关联后，同样漏清这些规则副本；本轮不假定无任何存留来源关联的历史记录能够被凭空识别。

另以**实际 QAEngine→LangGraph→结果构建→角色事件→API脱敏**复现，而非仅手工拼装审核对象。固定本地原文检索器和生成结果，真实规则不模拟；LLM为None，`llm_calls.total=0`。问题 `浪潮信息未来产品风险？`，原答案 `浪潮信息CPO产品存在风险[E1]。`，反证为 `浪潮信息LPO私有替代风险。`，动态来源 `knowledge:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee:1:0`。假只读查询返回该来源已删除后：

```text
counter_searches[0].status = completed
initial_status = pass; final_status = warn
review_scrubbed = true; answer_scrubbed = true
仍泄露“浪潮信息LPO私有替代风险”的路径：
$.turns[0].result.research_outputs.verification.conflict_groups[0].claim_b.evidence
$.turns[0].result.verification.conflict_groups[0].claim_b.evidence
$.turns[0].result.diagnostics.agent_verification.conflict_groups[0].claim_b.evidence
$.turns[0].events[14].verification.conflict_groups[0].claim_b.evidence
```

实际输出见 [`integrated-redaction.log`](rr01-review02-evidence/integrated-redaction.log)，脚本见 [`integrated-redaction-probe.py`](rr01-review02-evidence/integrated-redaction-probe.py)；该脚本退出1是合同不满足，没有启动异常。预算外与历史记录证据见 [`supplemental-probes-v2.log`](rr01-review02-evidence/supplemental-probes-v2.log)。输入对象深拷贝不变的防御检查通过。

影响：会话读取、导出及SSE重放会继续向客户端返回已删除来源的冲突引文。R1的直接复现已修，但“规则快照和事件副本全部脱敏”尚未完成。建议后续修复让所有派生核验副本保留来源关联，或在相关turn命中删除时保守脱敏整个派生核验结构；不能只遍历答案键或匹配完整原文。本轮未修复。

### R5-02 · P1：金额要求能被百分比或人数满足，完整缺项答案仍pass

位置：[`research_review.py:280`](../../aika/agents/research_review.py#L280)、[`research_review.py:288`](../../aika/agents/research_review.py#L288)。

当任务含“金额/多少”时，当前要求只是在关联答案文本里找到任意 `亿|万|元|%|台|个|倍|GB|…` 量值。它不要求量纲匹配金额，任务关键词也只提取“研发”等少量词。因此，带完整引句及真实当轮答案定位的错误covered标签，仍可绕过金额覆盖检查。

本轮两个独立输入均使用实际 `verify_answer_support`，未伪造规则pass；本地受控审核返回supported及covered（验证错误模型响应的工程约束，不测量真实模型频率）：

| 问题 | 答案（来源原文同句，仅无引用） | 实际规则 | 实际审核 |
|---|---|---|---|
| 公司甲研发投入金额是多少？ | 公司甲研发投入占比10%[E1]。 | pass | pass；Q1/Q2/Q3全部covered |
| 公司甲研发投入金额是多少？ | 公司甲研发团队有10个成员[E1]。 | pass | pass；Q1/Q2/Q3全部covered |

两份答案都缺少所问金额，且无“未知/缺口”提示，来源也没有金额；这里不要求从百分比或人数推算金额。实际输出与完整来源/答案偏移见 [`supplemental-probes-v2.log`](rr01-review02-evidence/supplemental-probes-v2.log) 的 `amount_requires_money_*`。其余完整引句、偏移、旧轮定位和真实公司名负例通过，不掩盖上述残留。建议后续按问题冻结指标及单位需求，证据仅支持其他指标时将金额要求保留unknown/missing，而非任意量值即covered。本轮未修复。

### A1 · P2：修复交付的smoke摘要与原始JSON不一致

`RR-01-FIX.md`、HANDOFF/PROGRESS/features及合同交付摘要记录QA“3 pass/2 warn”；但其保存的 `rr01-fix-evidence/eval-smoke.log` 的summary实际为 **1 passed、4 warned、0 failed、overall_score=0.7093**。本轮独立运行的 [`eval-smoke.log`](rr01-review02-evidence/eval-smoke.log) 也是1/4/0和0.7093，故不能把本轮结果称为从3/2退化，也不能沿用3/2摘要。Agent仍为2/2，demo仍completed；退出0属于diagnostic，不代表质量通过。

历史报告按用户要求保留，本轮最新交接、进度及功能状态已注明正确结果和该差异。此项是证据记录问题，不把它归为R1～R6的业务根因。核对工具首次仅看到输出尾部时曾在进度更新沿用3/2，检查原始JSON后已明确更正，最终报告以原始summary为准。

## 旧测试与探针调整复核

从历史独立副本只读取得修复前材料；4个测试及探针的SHA-256均与 `rr01-fix-evidence/source-hashes.json` 的before相符，当前文件也全部与其after相符。历史副本仅用于比较，全部验证仍使用本轮新副本。完整diff保存在 [`test-assertion-diff.log`](rr01-review02-evidence/test-assertion-diff.log)。

- `test_agent_runner.py`：无证据模板从“必须移除”改为保留且必须显示核验失败；保留原fail、缺口和evidence_count=0检查。无依据数字从“必须删除且unsupported为空”改为原文与正确公司/产品保留、无编辑、unsupported非空及明确fail。这与R2/R3合同一致。
- `test_rag_qa.py`：保留无证据原模板并要求失败提示，证据数组仍须为空，未把结果改为pass。
- `test_reviewed_stream.py`：从“999必须消失”改为保留原文和无编辑、明确fail及边界；仍检验不单独透传草稿、可见终稿=result.answer=审核final。专项异常核验不泄露草稿的检查保留。
- `test_research_review.py`：受控成功响应新增当轮完整 `answer_spans`，旧成功路径须符合新增定位合同；没有删去原验证。独立补充的旧轮摘录负例仍被拒绝。
- 原探针：只增加合法响应的答案定位，R6将原非法引句被明确 `ValueError` 拒绝作为满足不变量；输入和合同判据未弱化。为避免仅采信适配后的脚本，本轮还重放了**未经改动的修复前脚本**：退出1，前7项PASS，最后R6因未捕获正确拒绝的ValueError中止，未输出汇总；不是“八项全部运行完成”。当前适配脚本退出0、8 PASS，补充独立空白负例也通过。

尚有覆盖缺口：已有source retention测试只断言审核/答案和有限事件副本，不含真实规则冲突结构；金额负例只防无量值和年份，未防错量纲。这是本轮两项残留的原因，不把旧测试调整本身判为违规。

## 本轮隔离环境与实际命令

起始先执行 `git status --short --branch`、`init.sh status`；HEAD `0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`，分支main，暂存区为空，已有多项业务/数据/配置差异。先写本报告中的复审合同，再创建新副本 `/tmp/aika-rr01-review02-8jf5jdd1/repo`，临时HOME为同级home。排除 `.env*`、`.codex/.claude/.agents`、依赖实体、缓存、构建和会话/任务/日志/反馈运行目录；保留当前研究/样例数据，复用现有 `.venv` 和 `web/node_modules` 路径。独立 `git init` 后从用户仓库本地fetch现有HEAD并设置副本review02分支，没有新建提交或改用户Git元数据。

全部验证由 [`run.py`](rr01-review02-evidence/run.py) 使用显式白名单环境执行，等同env -i：独立HOME/PYTHONPATH、已有Node PATH、空TEST_DATABASE_URL/DATABASE_URL/LLM_API_KEY/EMBEDDING_API_KEY/EMBEDDING_MODEL，`QA_DISABLE_POSTGRES=true`、`QA_GRAPH_BACKEND=csv`，未启用破坏性测试开关。环境、cwd、每条argv、退出码及耗时见 [`commands.jsonl`](rr01-review02-evidence/commands.jsonl)，原始输出均存同目录。未安装依赖。

| 实际命令（副本内，统一上述环境） | 退出码 | 本轮结果 |
|---|---:|---|
| `.venv/bin/python docs/project-tracking/rr01-review-probes.py` | 0 | 原始探针适配版8 PASS / 0 FAIL，`original-probes.log` |
| `.venv/bin/python -m pytest -q -rs tests/test_rr01_review_regressions.py tests/test_research_review.py tests/test_reviewed_stream.py tests/test_investment_risk_retrieval.py tests/test_agent_verification.py tests/test_numeric_evidence.py tests/test_semantic_evidence.py` | 0 | 163 passed，2.17s；`targeted.log` |
| `./docs/project-tracking/init.sh test` | 0 | **636 passed、3 skipped，21.17s**；`full-test.log`，这是本轮运行结果 |
| `./docs/project-tracking/init.sh check` | 0 | task-gate、38 passed（2.96s）、lint/build、diff检查；`unified-check.log` |
| `./docs/project-tracking/init.sh eval-smoke` | 0 | demo completed、QA 1 pass/4 warn/0 fail，Agent 2/2；`eval-smoke.log`；离线诊断 |
| `.venv/bin/python docs/project-tracking/supplemental-probes.py` 首次 | **1** | 20 PASS/4 FAIL；`supplemental-probes.log`。初版历史例没有显式同turn来源关联，不能证明历史关联分支，故补齐关联再重放，初次输出不作为该分支验收证据 |
| 同一补充脚本第二次 | **1** | **20 PASS/4 FAIL**，两项删除副本负例、两项金额量纲负例；`supplemental-probes-v2.log`。未修改业务代码或降低断言 |
| `.venv/bin/python docs/project-tracking/integrated-redaction-probe.py` | **1** | 真实本地LangGraph交互复现漏脱敏，1项FAIL；`integrated-redaction.log` |
| `.venv/bin/python -m pytest -q -rs tests/test_postgres_retrieval.py tests/test_workspace_browser.py` | 0 | 3 passed/3 skipped；PostgreSQL1因未启用破坏性开关，浏览器2因缺AIKA_WEB_TEST_URL/浏览器条件；`skipped-reasons.log` |
| `./docs/project-tracking/init.sh e2e` | **2** | 缺AIKA_WEB_TEST_URL，在启动浏览器测试前拒绝；`e2e-boundary.log`，不计通过 |
| `.venv/bin/python docs/project-tracking/original-probes-before-fix.py` | **1** | 前7项PASS，最后非法引句被ValueError拒绝，旧脚本未捕获而中止；`unchanged-original-probes.log` |

补充脚本源码见 [`supplemental-probes.py`](rr01-review02-evidence/supplemental-probes.py)。可在新建同样隔离副本后直接用白名单环境执行该文件；本轮复制至副本 `docs/project-tracking/supplemental-probes.py` 运行。历史未改动脚本亦保存在证据目录。`source-manifest.json` 保存副本建立时1634个文件的哈希，`source-hashes.json`核对修复交付哈希；`initial-status.txt`为写合同后的状态快照（最先的原始Git状态另见会话工具输出）。

告警：图谱chunk **1509.01 kB**、超过500kB；npm版本更新提示；离线QA四项warn。没有将它们视为无告警验收。只读检查中一条rg因包含不存在的 `aika/research_outputs.py`/`aika/agents/evidence.py` 返回2，已按实际 `research_agent.py` 等路径读取；一次比较脚本因历史探针实际名为 `rr01_review_probes.py` 而FileNotFound退出1，定位后重跑并核对全部before哈希成功。首次交付文档diff检查退出2，提示PROGRESS末尾多余空行，已清除后重查。它们是检查命令失误，未修改被审文件，亦未隐藏为通过。

## 验证边界与交接

未执行真实LLM、embedding、PostgreSQL、Neo4j、浏览器到真实后端的完整链路、独立语义质量评审、模型错误率、真实超时/重试与费用测量。没有运行eval-full；本轮不以离线smoke代表完整质量验收。引句完整性、文本/单位约束和规则核验均不能单独证明自然语言事实真值。模拟来源删除使用本地假只读查询，未连接数据库；集成复现只验证本地调用与副本传播。

最终范围核对见 [`scope-check.json`](rr01-review02-evidence/scope-check.json)：建立副本时的1634份文件中，仅本轮报告、HANDOFF、PROGRESS、features的内容变化，其余1630份哈希一致，无初始文件丢失或意外变化。修复交付的全部after哈希匹配，业务代码及既有测试未改，用户HEAD未变，暂存区仍为空。最终task-gate及diff检查通过，见 `final-checks.log`。

本轮新增报告及证据，更新HANDOFF/PROGRESS/features；保留原RR-01-REVIEW、RR-01-FIX、goldfish报告和历史探针JSONL。未暂存、提交或推送。下一步处理R1-02/R5-02并重新独立复审；真实服务及完整质量验收仍需按用户安排进行。完整验收前RR-01持续in_progress，CE-01～CE-05未开始。
