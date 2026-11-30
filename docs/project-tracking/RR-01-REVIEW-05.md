# RR-01 复审05（2026-11-29）

## 独立复核合同（验证前建立）

本轮延续复审04的独立审查上下文，仅继承审查记忆，没有继承实施对话，不宣称新会话。复核第三次实施的R5-04a未识别复合指标逐项保留和R5-04b第二指标分母归属，核对R1/A1维持。先查Git状态，读取最新合同/修复说明/followup2差异及冻结哈希；复审04 FAIL报告及全部封存证据不变。

另建全新隔离副本，排除.env*、个人配置/缓存/构建/运行数据，临时HOME，独立Git导入既有本地HEAD，复用依赖，显式白名单环境及空数据库/模型变量。原样运行复审04的22项、复审03的23项、指定五文件pytest及原LangGraph集成；独立补少量未知指标顺序与第二指标分母归属负例/正确邻项对照。保存真实argv/cwd/环境/退出码和完整输出；原始smoke顶层JSON与更正独立核对，不采信实施者测试数量。

仅新增本报告与rr01-review05-evidence目录，不修改业务/既有测试/实施文档/旧审查材料/项目状态，不暂存提交推送，不派子代理，不调用付费模型/真实数据库，不迁移或破坏操作。发现残留仅报告，不修代码；本轮不重复全仓统一入口或前端构建。逐项给出PASS/FAIL、严重性、位置、复现及边界；RR-01继续in_progress，CE-01～CE-05未开始，离线复核不代表完整RR-01、真实服务或语义质量验收。

## 独立结论

**FAIL：R5-04a、R5-04b原样例已修复，但各仍有一类P1残留；R1/A1在本轮限定范围维持PASS。** 本轮新10项为5 PASS/5 FAIL。其中4项缺所问指标/总额却仍Q1=covered、审核和真实确定性规则均pass且无边界提示；另1项正确邻项被误降unknown/warn。不能用原22/23项及132项回归通过推断完整合同满足。

| 项目 | 结论 | 本轮独立证据 |
| --- | --- | --- |
| R5-04a未识别复合指标逐项保留 | **FAIL / P1（R5-05a）** | 原销售费用顺序和替代指标3例已拒绝；但销售成本置前或居中仍被静默丢弃，2项FAIL。销售成本置后且带金额、单独询问、管理费用置前对照3项PASS |
| R5-04b第二指标分母归属 | **FAIL / P1（R5-05b）** | 原每股/人均紧贴指标2例已拒绝；带“的”的常见限定写法仍截断，2项错误放行及1项邻收入误降。每股基本净利润负例及正确邻项正例2项PASS |
| R1删除来源副本 | PASS（限定本地范围） | 原22/23项的历史清单、嵌套事件、输入不变/其他turn保护全部通过；原QAEngine→LangGraph→规则/角色事件→API集成PASS，leaked_paths=[]，llm_calls.total=0 |
| A1历史记录 | PASS（记录范围） | 本轮独立解析6份原始顶层QA/Agent JSON：QA1 pass/4 warn/0 fail、score=0.7093，Agent2/2、demo completed；更正和旧错误摘要保留，不把diagnostic退出0当质量通过 |

## R5-05a · P1：未识别指标缺少枚举词时仍被静默丢弃

位置：`aika/agents/research_review.py:221-230`，特别是`:226`。本次保留unknown仍取决于局部分句出现`金额|多少|数值|几亿|几万|费用|支出|投入|经费|开支`。复合问题中“金额分别是多少”位于末尾时，前部的销售成本没有这些字词，未生成任何约束；居中时亦如此。整份问题已有已识别指标，因此末尾无约束兜底也不触发。

| 问题 | 答案（来源同句去掉[E1]） | 结果 |
| --- | --- | --- |
| 公司甲销售成本和净利润金额分别是多少？ | 公司甲净利润12亿元[E1]。 | Q1 covered；audit/rules pass，无边界提示；冻结约束仅净利润money |
| 公司甲净利润、销售成本和营业利润金额分别是多少？ | 公司甲净利润12亿元，营业利润20亿元[E1]。 | 同样双pass；冻结约束仅净利润/营业利润money，遗漏销售成本 |

`unknown_cost_before_known`、`unknown_cost_between_known`为FAIL。对照`unknown_cost_after_known`与`unknown_cost_standalone`因销售成本所在分句含金额而能保持unknown；`unknown_fee_before_known`也能保持unknown。可见本次实现已修销售费用原样例，但未满足“调换顺序也不丢未识别指标”的合同。这里不要求系统解析或回答销售成本，最低要求是无法识别时保留unknown而非完整覆盖pass。本轮未修代码。

## R5-05b · P1：带“的”的分母修饰语仍分给前一个指标

位置：`aika/agents/research_review.py:198`、`:207-215`及`:264-265`。DENOMINATOR_PREFIX只允许分母后有空白及基本/稀释/摊薄，未匹配“每股的”“人均的”。第二指标从净利润处起切，分母落入前一营业收入片段，造成总净利润错误放行，同时前一营业收入可被污染。

问题为`公司甲净利润金额是多少？`：

| 答案（来源为同句连续完整原文） | 结果 |
| --- | --- |
| 公司甲营业收入100亿元 每股的净利润12元[E1]。 | Q1 covered，audit/rules pass，无边界提示 |
| 公司甲营业收入100亿元 人均的净利润12万元[E1]。 | 同上 |

`second_per_share_de`、`second_per_person_de`均FAIL。另用完全相同的第一句询问`公司甲营业收入金额是多少？`，明确的营业收入100亿元反被判unknown，audit/rules warn（`correct_neighbor_de` FAIL，错误降级本身为P2影响，和P1共享同一分母归属根因）。正文保留且edits=[]，不把它说成删文问题。

对照每股基本净利润时，负例被拒绝且前项营业收入可covered/pass，`second_per_share_basic`、`correct_neighbor_basic`均PASS。新失败不是抽象内部函数推断：每项都实际运行verify_answer_support，使用合法当轮answer_spans和连续完整来源引句/原文偏移，由受控审核器故意返回supported/covered以检查工程拦截。没有调用真实模型，也没有伪造规则pass。

完整10项输入、输出、冻结约束、来源偏移、终稿及零编辑均保存在[additional.log](rr01-review05-evidence/additional.log)；自编[additional-probes.py](rr01-review05-evidence/additional-probes.py)未削弱原脚本。本轮只报告，未修改业务实现、既有测试或旧探针。

## 隔离环境与实际执行

本轮沿用独立审查上下文，而非新会话。先写本报告合同，再从当前冻结源建立**新副本**`/tmp/aika-rr01-review05-awa2cxtp/repo`，HOME为同级`home`；未沿用复审04/实施者副本。准备脚本复用本审查者前轮安全流程、改为新的目录/独立Git分支；复制当前源，排除.env*、.codex/.claude/.agents、依赖实体、缓存、构建及会话/任务/日志/反馈等运行数据。独立Git init/fetch本地既有HEAD/read-tree，HEAD为`0739f0b9bc837b52f6c4e6d6588bc82b8fb1ce1f`；复用现有.venv和web/node_modules，未安装依赖，未新建提交或改用户index/引用。

全部业务执行通过[run.py](rr01-review05-evidence/run.py)显式白名单环境，等同env -i：临时HOME/PYTHONPATH，空TEST_DATABASE_URL/DATABASE_URL及模型/embedding/Neo4j变量，QA_DISABLE_POSTGRES=true、QA_GRAPH_BACKEND=csv。实际argv/cwd/完整环境/退出码/耗时及完整输出索引见[commands.jsonl](rr01-review05-evidence/commands.jsonl)，准备命令及输出为prepare-commands.jsonl，复制哈希清单为copy-manifest.json。

| 本轮实际命令（副本内） | 退出码 | 结果与日志 |
| --- | ---: | --- |
| 未修改复审04 additional-probes.py | 0 | **22 PASS/0 FAIL**，original22.log |
| 未修改复审03 independent-probes.py | 0 | **23 PASS/0 FAIL**，original23.log |
| pytest -q -rs tests/test_rr01_review04_regressions.py tests/test_rr01_review03_regressions.py tests/test_rr01_review02_regressions.py tests/test_rr01_review_regressions.py tests/test_research_review.py | 0 | **132 passed，4.71s**，targeted.log；无skip，未显示告警 |
| 原复审02 integrated-redaction-probe.py | 0 | PASS，无泄漏/模型调用0，integrated.log；本地真实执行器、规则、角色事件和API，检索/生成/删除查询受控 |
| 新增additional-probes.py | **1** | **5 PASS/5 FAIL**，additional.log；2类P1残留及共享根因的1项正确邻项误降级 |
| 自编audit.py | 0 | 六份原始smoke核对、当前冻结代码/测试哈希、3份原探针及复审04封存材料匹配；audit.log、smoke-audit.json、code-probe-hash-audit.json、review04-preservation.json |

未重复全仓test/check或前端构建，未运行新的smoke/e2e/eval-full；不把实施者694/3skip、132 passed或22 PASS冒充本轮证据。历史QA4 warn、前端图谱包体积告警及真实服务未验边界仍保留；本轮未重新验证或消除历史告警/跳过项。

## 原始日志、阅读与保护范围

audit.py独立解析rr01-fix-evidence、rr01-review02-evidence、rr01-review03-evidence、rr01-fix02-evidence及其followup/followup2六份eval-smoke.log，按JSONDecoder.raw_decode逐个读取顶层对象，辨认QA/Agent summary。六份均QA1/4/0、0.7093，Agent2/2、demo completed；原始哈希与engine_status随summary保存。最新合同/修复说明及交接/进度/features仍明确更正，旧3/2摘要和独立FAIL材料保留，无“退化”或diagnostic等同质量通过的结论。

本轮已读Git状态、最新完成合同、RR-01-FIX-02最新第三次实施节、followup2/research_review.py.implementation.diff及code-hashes.json、当前指标分段/冻结/覆盖实现和新test_rr01_review04_regressions.py；其余相关实现、四份旧专项测试、R1/A1及旧复审文档在延续的独立审查上下文已阅读，并通过本轮原样执行和冻结哈希核对。未把整个工作树差异当本轮实施。

复审04封存清单23份材料（含FAIL报告、17/5原输出及脚本）全部哈希一致，见review04-preservation.json；复审04封存哈希清单本身及其余原文件由最终scope-check.json保护。当前followup2冻结的api.py/research_review.py及3份专项测试共5份哈希匹配；执行的3份旧探针与原文件逐字一致。

只新增本报告及rr01-review05-evidence目录。最终scope-check.json核对既有文件、HEAD和index，没有修改业务/既有测试/实施文档/旧报告/状态文件。未暂存、提交或推送，不派子代理。

未验证真实LLM/embedding/PostgreSQL/Neo4j/浏览器到后端链路、模型语义质量/错误频率、费用、真实超时重试或部署。源删除是本地假只读查询，集成验证本地真实执行与副本传播；文本和指标守卫不是自然语言真值证明。**本轮FAIL仅为定向离线独立复核结论，不是RR-01完整、真实服务或语义质量验收；RR-01保持in_progress，CE-01～CE-05未开始。**
