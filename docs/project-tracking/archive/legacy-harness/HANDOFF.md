# 当前交接

## 2026-12-14 单股研究入口 01

- 全量 init.sh test 在修复前启动，1427 passed、49 skipped、2 failed、2 warnings（630.55s）。失败项为路由清单与普通消息幂等重放。已同步清单并在请求签名前去除空单股字段，两项均在修复后定向复测通过，未重跑全量。

- 模式：Standard。[01 单股研究入口](../../.scratch/investment-agent/issues/01-entry.md)已完成。使用本地扩展目录（缺文件时读内置公司），研究开启且未引用成果时可登记任务。仅展示任务信息，无模型与检索。02 可开始。
- Chrome 390px 隔离演示通过。静态审查后修复重开表单残留与误报角色协作、研究完成。前端 lint、类型检查及构建通过，GraphExplorer 有大包告警。定向 36 passed，2 条 websockets 弃用告警。未提交、未推送。

## 2026-12-14 本地工程技能与单股研究任务

- 模式：Explore。已配置本地 Markdown 跟踪、默认分诊标签和单一领域文档。已发布[12 张本地任务卡](../../.scratch/investment-agent/README.md)，规格链接复用原文。01 可开工，02 完成后 03 至 06 可并行。未实施业务功能或运行测试。

## 2026-12-14 投资研究 Agent 首期技术规格

- 模式：Explore。按 D-060 整理[单股研究技术规格](../../plan/investment-agent/首期技术规格.md)。接口与验收方案为设计提案，未实施、未运行测试。项目未指定 Issue 跟踪器和分诊配置，尚未发布。

## 2026-12-14 投资研究 Agent 方向确认

- 模式：Explore。用户确认首期产品边界：A 股、用户指定单只 AI 产业链股票、按需深度报告；基本面默认 1–3 年，短期事件独立看 1–3 个月。报告带大盘/行业背景，不输出独立大盘方向，不做个性化仓位或交易执行。
- 公司事实以正式披露为先，所有证据按分析时点截断并保留所属期/披露日；AI 业务关联按披露收入、可核实产品/供货、概念性提及分级。关键资料不足可输出“证据不足”。
- 投资框架由用户定义和版本化，单次明确选择；未选择时使用透明的通用研究模板，不自动融合策略。行业主题、风格/因子、公司属性、景气周期可组合；景气以行业适配的来源指标呈现，不使用不透明总分。
- 新增 [需求文档](../../plan/investment-agent/投资属性Agent助手-需求开发文档.md)、根目录 [GLOSSARY](../../GLOSSARY.md) 和 D-060；plan 索引已更新。具体框架规则、估值方法、市场状态模型、行情/行业数据源、持续监控和其他风格仍后置。
- 本轮仅做需求与领域建模文档；未改业务代码、功能状态或数据，未运行测试/服务，未调用模型或数据库，未提交/推送。工作树中原有动态图谱删除与归档改动保留。

## 2026-12-14 动态图谱与硅基流动抽取模型配置

- 模式：Strict。按用户要求补齐本机 `.env`（不提交、不回显密钥）：启用 `KNOWLEDGE_GRAPH_ENABLED`，动态图复用现有 Neo4j 连接但使用独立 `dynamic_knowledge` namespace；配置 `KNOWLEDGE_GRAPH_VIEW_ENABLED=true`、`KNOWLEDGE_GRAPH_AUTO_ACCEPT=true`，读库写入独立 `QA_DYNAMIC_GRAPH_*`。预算设为每任务 100 次调用/1,200,000 输入字符/4,096 输出 token，provider window 262,144、margin 8,192。
- 抽取模型改为硅基流动 `Qwen/Qwen3.8-27B`（`https://api.siliconflow.cn/v1`），通过 `KNOWLEDGE_GRAPH_LLM_*` 只覆盖抽取，不改变研究问答的 DeepSeek 配置。用该 key 调用 `/v1/models` 验证模型在账号可用；未发起付费 chat completion。模型文档标注 256K 上下文、默认 thinking 模式，因此 `llm_client` 在 SiliconFlow 且 thinking 关闭时显式发送 `enable_thinking=false`，避免抽取请求进入默认推理模式；新增 `tests/test_llm_client.py` 用例。
- 因本机 `.env` 已启用动态图/QA 动态读取，`init.sh offline` 显式清空 `KNOWLEDGE_GRAPH_ENABLED`、`KNOWLEDGE_GRAPH_VIEW_ENABLED`、`QA_DYNAMIC_GRAPH_ENABLED`，并使用 `setdefault` 不会覆盖这些空值，避免真实配置泄漏进离线测试。
- 最终默认 check 退出 0：定向 992 passed/29 skipped（597.06s）、完整 fault 209 passed/1266 deselected（333.70s）、前端 lint/build 通过；原始日志归档 `plan/dynamic-knowledge-graph/evaluation/runs/20261214-check02/`。
- 本轮无真实模型调用、无数据库迁移、无提交/推送。启用仍待本机 PostgreSQL/Neo4j 启动后执行 `scripts/migrate_postgres.py`、`scripts/dynamic_graph_admin.py init-constraints` 并重启后端。20～50 份真实文档质量评测按用户决定暂缓。

## 2026-12-14 默认自动接受与统一图谱视图

- 模式：Strict。按“普通用户不会逐条审核”和“上传文档的图谱应在现有图谱里可见”的决定：`KNOWLEDGE_GRAPH_AUTO_ACCEPT` 改为默认 `true`，在 `persist_candidates` 同一实体锁事务内接受通过版本原文/页码/区间哈希校验的候选，写 `policy:auto-accept-v1` 审计；新增 `KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES` 谓词白名单（未知谓词构造时拒绝），设 `false` 可恢复全人工审核。
- 新增 `aika/dynamic_graph_view.py`：`GET /api/graph/*` 在动态图服务启用时把当前 head 的已确认、已接受、未撤销动态关系去重合并到 curated CSV 之后（`origin=dynamic`），`/api/graph/summary` 返回 `dynamic_view` 状态与计数；不修改 `data/curated`，动态视图故障只降级 curated 并报告 unavailable。研究问答仍用 `QA_DYNAMIC_GRAPH_*` 独立只读 reader。
- 验证：离线动态图+检索专项 93 passed/29 skipped（1.24s），新增 view/factory/execution 定向 20 passed（0.52s）；前端 GraphExplorer 增加 Institution/Person/Standard 标签。代码冻结后默认 check 退出 0：定向 992 passed/29 skipped（597.06s）、完整 fault 209 passed/1266 deselected（333.70s）、前端 eslint/tsc/build 通过。`test_dynamic_graph_postgres.py` 已补白名单与统一视图真实 PG 用例，但本机临时 PG/Neo4j 已清理，**本轮未执行真实双库测试**，需重建隔离服务后补跑；未调用真实模型/embedding、未写共享数据库、未提交或推送。
- 仍未验收：真实模型抽取质量/用量（额度用尽）、生产账号/网络隔离、更大规模/并发性能、完整研究执行与独立人工复核。目标保持 active。

## 2026-12-14 自动接受策略与迁移回滚脚本隔离

- 模式：Strict。发现并修复一个真实缺陷：`003_dynamic_graph_rollback.sql` 原先与 `003_dynamic_graph.sql` 同在 `db/migrations/`，标准 `migrate_database` 会按序执行全部 `*.sql`，导致建表后立即删表。现回滚脚本移至 `db/rollback/`，迁移运行器在连接数据库前拒绝文件名含 rollback/`_down` 的脚本，并新增仓库目录守卫测试；历史文档引用同步。
- 新增显式策略 `KNOWLEDGE_GRAPH_AUTO_ACCEPT=true`（默认 false）：`persist_candidates(auto_accept=True)` 在同一实体锁事务内接受通过版本原文/页码/区间哈希校验的候选，实体提升 resolved，写 actor=`policy:auto-accept-v1` 审计；同 generation 幂等，合并实体/原文不匹配仍拒绝；界面保留撤销/拒绝。真实 PG 测试验证无需人工审核即可投影 ready；离线测试验证默认关闭与调用顺序。策略不代表抽取质量达标，启用前仍需冻结样本评测。
- 验证：真实双库专项 23 passed（10.14s），离线动态图专项 81 passed/26 skipped（1.60s）；代码冻结后默认 check 退出 0：定向 985 passed/27 skipped（672.04s）、完整 fault 209 passed（375.37s）、前端 lint/build 通过。未调用真实模型/embedding、未写共享数据库、未提交或推送。
- 说明：`.env` 中的 `NEO4J_*` 是静态研究图谱/Neo4j 通用连接，不会自动用于动态图写入；动态图需要单独的 `KNOWLEDGE_GRAPH_*` 与只读查询 `QA_DYNAMIC_GRAPH_*`，且当前本机 5432/7687 未监听。

## 2026-12-14 按用户决定收尾（隔离验收）

- 模式：Strict。用户明确“以当前范围收尾”：代码实现与离线/隔离环境验收以现有记录为准；P1 生产图数据/独立标注、P3/P9 真实模型质量与用量、P10 生产双库/账号网络权限/完整回滚演练、独立人工复核保留为未验收，不再在本次范围推进。功能默认关闭，迁移与 Neo4j 唯一约束需显式执行。
- 最近冻结源码默认 check 退出 0：定向 978 passed/26 skipped（619.20s）、完整 fault 209 passed（348.58s）、前端 lint/build 通过；隔离 PG+Neo4j 真实专项 22 passed、浏览器 5 passed、离线动态图 76 passed/25 skipped；评分重算与归档报告字节一致。详细证据与验收对照见 `plan/dynamic-knowledge-graph/实施记录.md`。
- 收尾处理：停止本次使用的隔离 PostgreSQL（127.0.0.1:55439）与 Neo4j（bolt://127.0.0.1:57687）进程，保留 `/tmp/aika-graph-services-hMDAKU` 下数据与探针报告供复查；测试 Vite 已停止。未提交、未推送、未写共享/生产数据库，未调用真实模型/embedding。
- 后续若继续：需用户另行授权模型额度或提供生产类 PG/Enterprise Neo4j 环境、独立人工复核与回滚演练窗口；恢复时从隔离目录重启服务并复跑真实专项。

## 2026-12-14 评分可复现与评测文档更正

- 模式：Strict。`aika/eval/dynamic_graph.py` 的 `score()` 现统一输出 `alignment_policy` 与 `annotation_status`（后者取 gold 冻结标注状态），使文档记录的 `score_dynamic_graph.py` 命令可直接复现探针报告，不再依赖 `score_dynamic_graph_probe.py` 事后补字段。用 `corpus.json`、`gold.json`、`20261213-probe01/scored/predictions.json` 重算，输出与归档 `report.json` **字节一致**（实体 P=5/6、R=5/10，关系 P=2/3、R=2/5，证据 P/R=0，待审 100%，5 次调用/5,921 tokens 均一致）。
- 修正 [`evaluation/README.md`](../../plan/dynamic-knowledge-graph/evaluation/README.md) 中“当前没有真实预测结果”的过期表述，改为记录已授权的 5 次真实探针基线、合成标注与不可外推边界。新增评分字段测试。
- 验证：离线动态图专项 76 passed/25 skipped（1.38s）；代码冻结后默认 check 退出 0：定向 978 passed/26 skipped（619.20s）、完整 fault 209 passed（348.58s）、前端 lint/build 通过；未调用模型、未写共享库、未提交推送。

## 2026-12-14 Neo4j Community 权限隔离探针

- 模式：Strict。在隔离的 Neo4j Community 5.26 副本启用 auth（独立 conf/data/logs/run，bolt://127.0.0.1:57688，密码仅本机设置）验证权限边界：`CREATE USER` 可用，`GRANT ROLE` 返回 `UnsupportedAdministrationCommand`；新建用户 `roles=null`，普通会话仍可写；只有客户端 `default_access_mode='READ'` 的写尝试被 `Neo.ClientError.Statement.AccessMode` 拒绝。结论：Community 无服务器端 RBAC，生产只读隔离需 Enterprise RBAC 或独立只读实例/网络策略；应用已使用 READ 会话和独立只读配置，但不能宣称数据库强制只读。探针后已删除临时用户并停止该实例，报告见 `plan/dynamic-knowledge-graph/evaluation/runs/20261214-auth-probe/`。
- 本轮未改业务代码与测试；未调用真实模型/embedding、未写共享数据库、未提交或推送。默认 check 最近一次仍为本轮开始前的冻结源码 exit 0（978 passed/26 skipped、fault 209 passed、web 通过）；文档改动不触及代码。目标保持 active。

## 2026-12-14 隔离读写权限边界

- 模式：Strict。新增真实双库用例：在隔离 PostgreSQL 创建仅 `USAGE`+`SELECT` 的登录角色，`DynamicGraphQuery` 可完成 head/证据/原文核验查询，而 `INSERT`/`UPDATE` 均被数据库以 `InsufficientPrivilege` 拒绝；结束时清理角色与 schema。Neo4j 查询会话均显式 `default_access_mode='READ'`，但测试实例仍关闭 auth，因此 Neo4j 角色级权限、生产网络/账号隔离未验收。
- 验证：真实双库专项 22 passed（9.24s），离线动态图专项 76 passed/25 skipped（1.18s）。代码冻结后默认 check 退出 0：定向 978 passed/26 skipped（623.48s）、完整 fault 209 passed（347.99s）、前端 lint/build 通过；仍未调用真实模型/embedding、未写共享库、未提交推送。
- 目标保持 active：真实模型质量（额度用尽）、生产权限/网络隔离、更大规模与并发性能、完整研究执行和独立人工复核仍未完成。

## 2026-12-14 审计导出、真实 QA 证据卡与查询延迟诊断

- 模式：Strict。新增 `aika/dynamic_graph_export.py` 与 `scripts/export_dynamic_graph_audit.py`：按资料或全量导出任务/head/证据/断言/实体/outbox 状态/预算/操作/审核/目录修订/合并/版本原文块计数，显式省略抽取快照、outbox payload、模型响应、版本原文和证据引用原文；默认拒绝覆盖输出，超限标 `limits.truncated`，不替代 `pg_dump`。真实 PG 测试验证脱敏、按文档范围、limit 截断与非法 limit 拒绝。
- 新增真实双库 QA 证据卡用例：在隔离 PG+Neo4j 上发布已审核关系后，经真实 `query_graph` → `cards_from_graph_records` → `graph_source_status`，核对 document/version/chunk 原文引用与来源有效性。新增 `scripts/benchmark_dynamic_graph_query.py`（只接受本机 `aika_test_*`、固定 57687、显式 `--allow-destructive`），4 文档 3 轮：1 跳中位 36.4 ms/轮（9.1 ms/文档）、2 跳 124.8 ms/轮（31.2 ms/文档），原始结果在 `evaluation/runs/20261214-query01/`。
- 验证：真实双库专项 21 passed（9.03s），离线动态图专项 76 passed/24 skipped（1.12s）；查询诊断与回滚/审计导出均只在本机隔离合成数据运行。代码冻结后默认 check 退出 0：定向 978 passed/25 skipped（639.33s）、完整 fault 209 passed（348.03s）、前端 lint/build 通过；未调用真实模型/embedding，未写共享数据库、未提交或推送。
- 新增后仍未验收：真实模型质量（额度用尽）、生产权限隔离、更大规模/并发/真实网络延迟、完整研究执行与独立人工复核。目标保持 active。

## 2026-12-14 增量图谱收尾：回滚、真实双库、浏览器与最终门槛

- 模式：Strict。新增 `db/rollback/003_dynamic_graph_rollback.sql`（显式运维回滚，只删除 003 创建的任务/证据/outbox/目录等对象与 `knowledge_versions` 两列，不触碰文本资料、版本原文和 `rag_chunks`），并在真实 PostgreSQL 测试中执行 002→003→回滚→重新 003，确认资料行、原文块和检索块保持，删除钩子在未迁移 schema 退化为 no-op。补资料列表原文/语义/图谱三状态浏览器用例。
- 验证：冻结源码默认 check 退出 0（`init.sh` sha256 `e3fecb52…`）：定向 978 passed/22 skipped（640.25s），风险触发完整 fault 209 passed/375.81s，前端 eslint/tsc/build 通过；首轮同源码因后台 shell 解析到 Windows `npm` 在 web-check 失败 exit 1，固定 Linux nvm PATH 后重跑，未把环境失败当代码失败。隔离临时 PG14.2+Neo4j5.26 真实专项 18 passed（9.94s，含回滚、批次事务回滚、丢回执、SIGKILL 恢复、删除/撤审过滤）；隔离 Vite/Chrome 浏览器 5 passed（13.48s，含 390px）；离线动态图专项 76 passed/21 skipped（1.31s）。
- 文档同步：实施记录按 P1～P10 更新证据与未验边界；ARCHITECTURE 新增动态图谱边界，QUALITY 新增测试/真实环境边界，DECISIONS D-055 记录双存储与来源协议，features.json 新增 F11，plan 索引与 README 更新启用/回滚说明。
- 未完成/未验收：真实模型结构化抽取质量与精确用量（已授权探针额度用完，本轮零模型调用）、生产 PG/Neo4j 读写权限隔离、扩大规模与查询/研究性能、完整研究执行/恢复端到端、独立人工标注复核、完整生产回滚演练。目标保持 active；下一步需用户就模型额度或生产类双库授权后继续，不以离线/合成结果宣称业务验收。
- 本轮临时双库仅本机合成测试，未写共享数据库、未提交或推送；真实服务与浏览器链路均非生产验收。隔离 PG（127.0.0.1:55439）与 Neo4j（bolt://127.0.0.1:57687）仍在 `/tmp/aika-graph-services-hMDAKU` 运行供后续复用，测试 Vite 5187 已停止；停止服务时用该目录下 `pg_ctl -D pgdata stop` 与 `neo4j-community-5.26.0/bin/neo4j stop`。

## 2026-12-13 增量/全量写入成本实测

- 模式：Strict。新增benchmark_dynamic_graph显式命令，仅允许专用本机57687与aika_test命名空间，限制2～10文档/1～10轮；独立图初始化后交替测量一文档增量和同规模全量重建，直接观察实际Cypher执行次数，清理仅限自建namespace。
- 实际4文档/3轮，v2逐轮核对当前有效断言集合均4条；增量每轮5条Cypher，全量21条，中位耗时约0.0226/0.1013秒。仅Neo4j writer microbenchmark，初始化/核验读不在测量内，不代表端到端/生产收益。原始v1和补有效集合核验的v2结果均保留在evaluation/runs/20261213-restore01，未覆盖历史结果。
- 当前模型额度已用完，本轮零模型调用。默认check session53587进入fault追加阶段，仍无整体退出码；目标active，完整验收核对与回滚/文档收尾尚未完成。

## 2026-12-13 真进程终止与 PostgreSQL 副本恢复

- 模式：Strict。新增真实worker SIGKILL验收：子进程执行实际Neo4j写入，观察REMOTE_COMMITTED后终止；PG仍writing，启动标记后按原outbox/generation恢复ready，原文查询与关系数=1，禁止重调抽取。真实dual专项6 passed（3.84秒），日志real-worker-kill.log。
- 专用临时PG通过pg_dump生成独立归档，恢复到新aika_test_graph_restore_20261213_01数据库，未覆盖源库。实际比较付费探针schema中16张表的规范化行哈希全部相等，含5个预算/5个操作及模型快照；报告evaluation/runs/20261213-restore01/postgres-restore.json。只证明逻辑恢复，不冒称断电持久性/生产扩展验收。
- 付费额度已用完，本轮零模型调用。默认check session53587仍须核对终态及入口校验；目标active，完整验收/文档状态与独立收尾仍有工作。

## 2026-12-13 授权真实模型探针与首轮基线

- 模式：Strict。用户已单独授权5次物理模型请求/合计输入≤20万字符/每次输出≤4096token/零embedding。本轮一次执行完成，session95536终态成功；deepseek-chat实际5次、输入18,886字符、total tokens5,921，额度已用完，不得自动重试或重跑。
- 新增run_dynamic_graph_probe与probe_sample，复用PG任务预算/操作快照；默认preview零请求，运行须显式--run与专用本地TEST_DATABASE_URL。probe语料不读gold；原始结果后读标注评分。PG替身专项9 passed（3.35秒），真实探针5份均partial，候选数1/1/0/1/0。
- 严格冻结评分：实体P83.3%/R50%，关系P66.7%/R40%，精确证据区间P/R0%，待审100%，耗时中位约1.25秒。否认缺召回、简称未自动对齐、完整区间不匹配均如实保留；不据此开启自动接受或宣称质量达标。
- 原始产物已复制到plan/dynamic-knowledge-graph/evaluation/runs/20261213-probe01及hash清单；未覆盖历史结果。额外评分工具只在模型结束后对齐reference ID，不将gold传回模型。
- 默认check session53587仍需核对，入口冻结未改。完整目标active，真实质量/权限与最终验收仍有边界，不将5份合成测试视为业务验收完成。

## 2026-12-13 投资属性 Agent 助手需求梳理

- 模式：Explore。按用户确认的方向新增 [`投资属性 Agent 助手需求开发文档`](../../plan/investment-agent/投资属性Agent助手-需求开发文档.md)，并在 plan 索引登记。愿景为以证据研究 A 为基础，逐步发展策略评估 B 与投资建议 C；首期聚焦中国 A 股的 AI 产业链和红利。
- 投资体系由用户主导，Agent 协助整理、审查和提出候选改进；外部策略经修改、规则审查、历史回测及用户确认后才可正式纳入。策略可独立选择或显式组合，冲突并列呈现；是否纸面跟踪逐策略决定。红利规则尚未预设。
- 市场分析需覆盖多个期限，以多空情景加当前证据偏向表达；每套策略声明自身投资周期。首阶段 C 仅为关注/回避机会判断，说明逻辑、风险和触发条件，买卖区间/持有/组合建议后置。
- 本轮仅新增需求文档、索引和交接；未改业务代码、功能状态或历史实验，未运行测试/服务，未调用模型或数据库，未提交推送。策略 schema、数据源与口径、标的池、期限、回测指标及首版规则仍待方案设计。

## 2026-12-13 业务本体与附加服务降级

- 模式：Strict。动态schema显式枚举允许的实体/关系类型；新增Company供应商/客户、Institution发布/开发、Person任职等受控方向签名，不改静态CSV本体。抽取策略dynamic-graph-v3、查询策略v3，避免旧缓存混用。QA非供应链查询不再用静态推断谓词误筛动态图新类型。
- 动态查询改为独立惰性只读能力；附加动态图失败不会使已就绪静态图/PG RAG准入整体失败。能力状态明确unavailable，检索时返回脱敏RetrievalFailure并记录缺口，不冒充空图、不启用写客户端。核心必需服务原准入保持。
- 验证：本体/抽取/query/QA/config17 passed（0.45秒）；config/query/offline21 passed（0.73秒）；全动态图71 passed/15 skipped（0.97秒，含需显式的PG/双库/浏览器）。diff空白与bash-n通过。
- 新默认check已启动：session53587，/tmp/aika-graph-stable-check-f3jma9/check.log；wrapper保存exit_code、入口sha256及结束校验。本轮不修改入口，先核对活句柄再继续。目标active，真实provider质量与完整权限/生产检索/回滚验收仍未完成。

## 2026-12-13 模型窗口预检与合并恢复分支保护

- 模式：Strict。GraphCallLimits新增可冻结context_window/context_margin，正式factory要求显式KNOWLEDGE_GRAPH_CONTEXT_WINDOW，按完整消息UTF8字节+输出预留+margin做保守输入预检，不宣称精确tokenizer。超窗在预占/物理调用前拒绝；预算表保存策略，重试不能换窗口。budget/factory6 passed（0.10秒）。
- 独立复核重新核对后撤回旧锁环判断；但发现catalog merge可与写图发布/失败outbox重放竞态。现_ensure_idle在目录锁下拒绝active任务和当前可恢复pending/delivering/failed outbox，防止旧payload合并后发布ready。merge/revert同用该边界，不改历史事实。
- 真实PG专项8 passed（2.95秒），参数化正常writing及failed_delivery分支，合并被拒且目录/审计保持；日志/tmp/aika-graph-services-hMDAKU/real-merge-replay-guard.log。离线merge/budget9 passed（0.20秒）。已请求独立确认恢复分支，暂无最终结论。
- 目标active。完整check需冻结入口重跑，真实provider质量、生产扩展/权限、完整回滚等未完成；未调用模型或写共享库。

## 2026-12-13 真实合并/查询反例与检查退出结果

- 模式：Strict。默认check最终exit_code=2；日志/tmp/aika-graph-final-check-jsxbdp/check.log：定向969 passed/1 skipped（600.70秒）、fault209 passed（352.73秒）、前端lint/tsc/build通过，最后报init.sh unexpected EOF。运行期间入口脚本曾被修改，当前bash -n通过；不把组件成功当整轮通过，不推测其他失败原因。后续冻结入口重跑最终门槛。
- 新增真实PG反例验证：合并使旧dg失效，审核旧断言不能复活merged实体；显式撤销合并恢复目录，catalog revision递增且历史断言数不变。PG专项6 passed（2.07秒），日志real-merge.log。
- 新增真实Neo查询反例：已确认commit旁注入排序更靠前的未发布邻边，limit=1仍返回正确已确认原文关系。双库专项5 passed（3.48秒），日志/tmp/aika-graph-services-hMDAKU/real-limit.log。
- 已请求独立复核上一轮5项修复，尚未收到新结论。目标active，真实provider质量与最终检查/回滚等仍未完成。

## 2026-12-13 独立复核追加缺陷修复

- 模式：Strict。独立只读复核发现5项阻断并逐项修复：evidence_uid与evidence_record纳入dg独立依赖；source_dependencies识别裸dg列表，历史投影统一收集；graph_source_status核对两端resolved状态，避免合并源历史证据仍valid；人工接受拒绝merged实体复活；查询在PG端先筛已确认清单、主体/别名、审核、谓词与时期，再将精确断言ID交Neo4j限量，避免邻边抢占LIMIT导致误报空图。
- 验证：source/history/context/invalidation29 passed（1.39秒）；真实PG+双库9 passed（4.16秒），日志/tmp/aika-graph-services-hMDAKU/review-fixes-real.log。新增UID差异/裸依赖继承断言通过；真实全故障/所有新增反例覆盖仍需扩大，不能仅据回归称独立复核通过。
- 默认check session34945尚未取得退出码，且源模块已进一步修改；最终须验证最新树。目标active，真实provider质量、生产扩展/权限和最终验收仍有缺口。

## 2026-12-13 有界分批与真实事务回滚

- 模式：Strict。Neo4j writer增加1～1000可配置batch_size（默认256），实体/关系批次共享单事务提交标记；默认文档总记录上限4000，覆盖现有1000候选最多2000实体的受限规模。回执仅全部批次成功后完成；仍按不可变outbox/generation重放。
- 离线projection6 passed（0.04秒）；真实双库专项3 passed（1.86秒），每批强制1条，包括真实实体写后关系写前注入异常、事务回滚后namespace零对象、相同清单重试成功，以及原有幂等/回执丢失恢复。
- 日志/tmp/aika-graph-services-hMDAKU/real-batching.log；PG/Neo隔离实例继续保留。默认check session34945的fault部分进度34%以上，尚无总体退出码；新增批次代码不在旧定向模块加载快照，最终须补对应验证。
- 目标active，真实provider质量/完整API链路/生产检索扩展与权限、回滚演练及最终复核尚未完成。未调用模型或写共享数据库。

## 2026-12-13 抽取原文对齐策略修正

- 模式：Strict。移除让模型计算SHA256的要求；模型只给精确quote，服务端计算hash，缺索引时仅在原文唯一匹配下定位，重复片段无明确索引则拒绝。提供了索引仍严格验证，不静默修正错误定位。抽取/快照策略升级dynamic-graph-v2，避免旧操作缓存混用。
- 验证：extraction/execution/factory10 passed（0.11秒）；最终动态图集合64 passed/9 skipped（0.94秒，7真实数据库+2浏览器需显式环境）。此前真实双库7项结果仍保留，不将本轮skip当新真实验收。
- 默认check定向969 passed/1 skipped（600.70秒），随后追加完整fault仍在运行（session34945、PID6535）；未取得总体退出码。启动后源码变化，最终将按source_hashes核对并补定向，不提前报最终通过。
- 目标active，真实provider输出质量仍未运行/未授权；独立复核、完整验收与回滚等仍待完成。PG/Neo隔离服务保持供后续测试，未调用模型。

## 2026-12-13 真实双库写入/查询/丢回执恢复

- 模式：Strict。在既有临时隔离目录解压Java17与Neo4j Community5.26.0，console session46116；127.0.0.1:57687，HTTP关闭，128～256MiB堆/64MiB页缓存。仅合成测试数据，测试实例auth关闭，不代表生产读写权限隔离验收。首次配置重复项启动失败，修复临时配置后Bolt就绪。未系统安装或接触原数据库。
- 真实PG专项扩至5项通过（1.77秒），新增真实query SQL/source核验、多来源删一留一、撤审失效和文本新版本待审保留旧图。
- 新增dual_store真实Neo4j测试及单独端口/显式测试授权门槛。最终PG+双库7 passed（3.16秒）：实际唯一约束、幂等写入、真实查询原文、保留远端边时来源撤销过滤、显式GC，以及真实Neo成功后模拟回执丢失，按原outbox/generation恢复且零模型调用。
- 日志/tmp/aika-graph-services-hMDAKU/real-combined.log。PG PID4993、Neo4j session46116保留用于后续验收；后续先核对存活。默认check session34945尚需等待；目标active，真实provider质量、完整生产检索扩展/权限隔离、独立复核与回滚仍未完成。

## 2026-12-13 隔离 PostgreSQL 真实 SQL 验证

- 模式：Strict。在/tmp/aika-graph-services-hMDAKU下载并解压Ubuntu PostgreSQL14.2基础包（缓存更新包下载404，基础包成功），未系统安装。临时pgdata在同目录，仅127.0.0.1:55439，测试用户graph_test、专用aika_test_dynamic_graph数据库；未接触现有/共享数据库。服务通过pg_ctl启动，后续用该目录pg_ctl status核对，不重复创建。
- 新增真实SQL专项，沿用destructive_postgres_url及显式--allow-destructive-postgres安全门槛，每例独立schema并清理；执行002/003迁移两遍验证幂等，rag_chunks仅建必要测试表，不代表生产BM25/vector迁移通过。
- 实际结果：3 passed（0.92秒），覆盖真实PG任务/快照/证据/人工审核后投影确认、unknown预算不重复物理调用、删除后迟到generation拒绝。Neo4j仍为独立待验边界，无真实模型调用。首轮pool open默认告警已改为显式open=True，后续组合重跑。
- 日志/tmp/aika-graph-services-hMDAKU/postgres-tests.log；默认check session34945仍需后续核对。目标active，隔离PG保留供后续故障矩阵使用；真实双库/模型质量及最终门槛未完成。

## 2026-12-13 资料列表三状态与浏览器定向

- 模式：Strict。列表批量读取当前文档版本的图任务状态（不读快照/不逐份发查询），独立显示原文/语义/图谱状态。图谱来源表不可用或恢复失败时只标图谱不可用，不影响原文ready。缺任务但存在请求意图显示可重试失败。
- 新增dynamic_graph_browser，纳入browser分类和显式e2e入口。隔离Vite5187/Chrome拦截API，审核理由/原文查看/预期状态提交/同版本显式重试与390px宽度无横向溢出2 passed（4.56秒）；本轮Vite已停止，不影响其他服务。初次写测试误在web工作目录导致文件未创建，已在根目录创建并实际执行通过。
- lifecycle/资料8 passed（0.82秒）；web-check eslint/tsc/build通过，既有图谱大chunk告警保留。均离线/fake API，非真实双库浏览器验收。
- 默认check session34945仍活跃，/tmp/aika-graph-final-check-jsxbdp/check.log进展22%以上；本轮修改发生在启动后，最终须核对源码差异，不能将其无条件视为最终源码全通过。
- 目标active，真实模型与双库质量/故障/回滚和最终完整审查仍未完成。

## 2026-12-13 动态图谱评分工具与最终门槛重跑

- 模式：Strict。新增aika/eval/dynamic_graph.py、只读score_dynamic_graph CLI和evaluation corpus/gold/manifest。语料与开发标注分文件；loader拒绝嵌入gold，比较须同语料哈希/评分版本/完整样本集合。实体、关系（含极性和时间）、证据定位单独评分；用量未知保持null、结果须显式状态。不调用模型/数据库，不覆盖既有报告。
- 样本为合成开发标注，未独立人工复核；披露日期明确在原文中，不能作为真实抽取准确率报告。当前没有真实预测或质量基线，未伪造模型结果。
- 验证：新增eval4 passed（0.14秒）；全动态图专项62 passed（1.09秒，后续对eval增加显式结果/有限数值校验后再跑eval4通过）；diff空白检查通过。
- 默认check重新启动：session34945，/tmp/aika-graph-final-check-jsxbdp/check.log；结束时wrapper保存exit_code。source_hashes.json记录业务/测试/前端/迁移等源码身份，尚未取得最终结果。后续先核对该handle，不能无故重启重复检查。
- 目标active，真实模型/双库、独立样本审核、浏览器/回滚与最终检查结果仍未完成。

## 2026-12-13 实体合并与撤销的数据边界

- 模式：Strict。新增dynamic_graph_merges与合并审计表：同类型且外部ID无冲突的人工等价合并、来源实体保留merged身份、目标登记来源别名；拒绝链式合并，旧历史断言/证据保持。撤销恢复原目录状态但修订号继续递增，后续目录修改时拒绝覆盖式回退。CLI新增merge/revert-merge；本轮只运行帮助，不写数据库。
- 新增task_assertions(task,generation,assertion)成员表，构建投影只使用当前generation实体解析产生的断言，防止合并/撤销后旧断言混进新投影。解析、审核、合并统一先取实体目录锁再取任务锁；锁顺序尚需真实PG并发验证。
- 验证：merge/store/resolution11 passed，补回滚保护后merge/store/catalog11 passed；最终全动态图专项58 passed（1.05秒），diff空白检查通过。均为离线验证，不证明数据库事务、Cypher或真实质量。
- 目标active，真实合并/回滚/并发、质量冻结评测、浏览器/双库验收与最终默认check仍待完成。未执行迁移/模型调用/提交推送。

## 2026-12-13 目录审计与中断检查核对

- 模式：Strict。新增/补齐 GraphCatalog 权威别名及外部ID修订审计、CAS修订号、当前修订撤销；不改写历史断言/证据。aliases_normalized索引接入查询，Neo4j使用PG解析出的稳定entity_id过滤，避免权威别名被节点显示名称过滤掉。新增catalog维护CLI，实际只运行--help。
- 验证：恢复后重新运行全动态图专项52 passed（1.15秒）；随后catalog/query/resolution11 passed（0.27秒），包含过期修订撤销拒绝。集合重叠不累加。diff空白检查通过；数据库SQL/实际目录写入未验。
- 上轮默认check的原handle6287已缺失，ps也无运行进程；原日志停约71%且无总结/退出码，不能记通过或继续声称仍运行。未据此伪造失败原因。后续最终工作树须重新完成默认门槛。
- 独立复核followup因工具返回usage limit而未完成，上一批已出具的缺陷仍按记录处理；本次没有新的独立通过结论。
- 目标active。实体合并/拆分、质量冻结评测、真实服务/浏览器/回滚等尚未完成；目录修订不代表实体治理全闭环。

## 2026-12-13 动态图谱显式远端清理

- 模式：Strict。新增writer.collect_projection与store.collect_obsolete：限定旧/撤销且非当前head的confirmed/cancelled投影，锁住文档并复核generation/namespace后远端幂等删除。共享实体有任何连接即保留，孤立清理限1000；PG仅成功后记录collected_at，远端结果未知可重试。未由查询/启动自动触发。
- 新增scripts/dynamic_graph_admin.py，提供显式init-constraints与collect-obsolete命令；本轮只运行--help（无服务初始化），未运行实际维护/迁移。
- 验证：store/projection8 passed（0.10秒），覆盖head变化拒绝、namespace隔离、远端失败不记GC完成；diff空白通过，真实Cypher/并发和GC恢复未验。
- 默认check handle6287仍运行，日志已到63%以上；过程源码持续变化，不作为最终工作树完整验收。目标active，实体合并回滚/质量基线/真实双库等仍未完成。

## 2026-12-13 图谱请求恢复状态与配置说明

- 模式：Strict。mark_interrupted包含queued任务；丢入队但版本graph_requested=true时，状态读取显示queued阶段可重试失败，不自动创建worker或调用模型。图谱恢复故障独立标记，图谱接口拒绝服务，文本资料恢复仍可继续。
- 定向service/store/资料14 passed（0.80秒）。默认check handle6287仍存活（PID12923/12931），日志已进展至23%以上；启动后源码变化，仅作过程回归，不作最终源码验收。
- 新增同目录实施记录，按P1～P10列出现有代码与未完成/未验证事项；.env.example列出独立写库/只读查询和明确额度，默认关闭。本机.env保持。
- 目标active，实体治理/GC/质量基线、真实故障/浏览器/回滚及最终check尚未完成。

## 2026-12-13 图谱历史来源展示与交付检查启动

- 模式：Strict。历史公开投影增加动态图源实时核验，撤审/不可用时隐藏回答、证据与事件派生内容；仍有效的旧图谱按独立来源身份判断，避免文本active_version变化触发错误stale提示。文本重试新建版本在启用服务时继承graph_requested。
- 验证：history/资料/protocol定向24 passed（19.31秒）；新增动态图测试纳入init.sh check默认集合，dynamic_graph路径纳入完整fault风险触发。
- 默认check已启动，实际运行handle为6287，日志/tmp/aika-dynamic-graph-check.log，尚未完成；它启动时尚无本轮后续投影/重试和门禁更新，最终结果只能作为过程中基线。最终源码仍需完成对应定向及完整交付检查，不预报通过。
- 目标active，尚缺重启请求衔接、实体治理/GC/质量基线和真实双库验收。现有工作树与历史结果保持。

## 2026-12-13 动态图谱截止日与有界扩展

- 模式：Strict。关系候选日期限定 ISO YYYY-MM-DD，拒绝含糊日期/倒置有效区间。reader 支持谓词过滤、截止日与1～3跳有界扩展；披露时间未知/晚于截止日的关系不用于该截止日回答，否认关系保留但不作正向扩展。每跳最多20实体前沿、总证据数受limit限制，Neo4j/PG有查询超时并检查遍历时限；无跨请求缓存。
- QA供应链查询最多2跳，复用 requested_cutoff 解析显式截至日期与计划谓词过滤；配置身份的查询策略版本升为dynamic-query-v2。关系方向仍逐边保留，不将多跳路径伪装成直接关系。
- 验证：query/models/dynamic QA10 passed（0.30秒），随后补hydration/总遍历时限检查待下轮组合回归。尚未验证真实SQL/Cypher时间语义/规模性能，目标保持active。

## 2026-12-13 上传图谱处理显式选择

- 模式：Strict。上传请求/UI 新增 graph_requested（默认 false），按 knowledge_versions 保存请求意图。文本索引事务完成后独立提交图任务；队列失败记录 graph_schedule_error/独立任务 queued 阶段失败，不将文本 ready 改成失败。未配置服务的显式图谱上传在写文档前拒绝。
- 验证：服务/资料/API 21 passed（1.27 秒），补配置边界后服务专项7 passed（0.64秒）；web-check eslint/tsc/build通过，既有GraphExplorer大chunk告警保留。集合重叠不相加，未做真实上传/模型/数据库集成。
- 仍待：文本重试中新建版本的图谱请求继承、重启时已完成文本但尚未图谱入队的状态核对、完整列表状态整合；时期多跳、实体治理、来源全链路验证及质量/真实双库/完整门槛也未完成。目标保持active，未执行迁移/付费调用/提交推送。

## 2026-12-13 动态查询正式装配与配置身份

- 模式：Strict。QAConfig 支持显式 QA_DYNAMIC_GRAPH_ENABLED，启用要求 PostgreSQL、独立 QA_DYNAMIC_GRAPH_URI/USER/PASSWORD/DATABASE、NAMESPACE、DATA_VERSION；不复用写账号。QA services 正式装配只读 reader，读连接及来源表检查不调用模型/写库；后续准入重复检查，关闭时释放 reader。
- 数据源 endpoint/database/namespace/data version/策略版本的脱敏哈希纳入 public_values 与 SAFE_CONFIG_KEYS，恢复配置比较可观察数据源切换；默认关闭时不新增指纹键。未更改本机启用配置。
- 验证：配置/查询/能力8 passed；首轮命令引用不存在test_qa_services未运行。扩大offline demo后1 failed/20 passed，暴露显式demo加载dotenv改变环境；改为demo不加载dotenv后四文件21 passed（0.83秒）。无真实服务验收。
- 完整目标仍active；真实双库环境不可用，时期/多跳、全链路来源投影、实体治理、评测/回滚、完整check与独立复核仍有工作。

## 2026-12-13 动态图谱证据独立来源协议

- 模式：Strict。新增 dynamic_graph_sources.py 与 evidence.source_id，稳定 dg_ 身份绑定 task/assertion/evidence；动态图证据卡携带独立 graph_source_dependency（已确认清单哈希/原文哈希）。研究 source_dependencies 与 live_source_status 接通图来源，不再把旧 active 图错误等同于旧文本 active_version；读取仍核对图 head、实时审核/删除状态及原文哈希。
- 修复独立审查追加问题：query hydration 只返回 confirmed outbox payload 的 assertion/evidence 清单成员，防止接受新证据却未提交图版本时提前可查；审核提交后发送 sources_changed 通知。选定成果额外来源核验统一使用 source_dependencies，以保留图来源身份。
- 验证：source/query/dynamic QA/研究失效/context 五文件 30 passed（1.57 秒），覆盖文本版本独立性、撤审失效、删除、清单外新证据拒绝。均离线 fake/Mock，尚不证明真实数据库/历史浏览器完整投影安全。迁移未执行。
- 完整目标 active。正式 reader 装配与配置冻结、全链路来源审计、时期/多跳、实体治理、质量评测与真实隔离双库验收/完整check仍待完成。

## 2026-12-13 Strict 独立审查与一致性修复

- 模式：Strict。按仓库要求启动独立只读审查。修复三项阻断：KnowledgeBase.recover 接通图任务中断标记（不自动执行）；writer 写入前检查三项 Neo4j 唯一约束（缺少即拒绝，不自动建约束）；无已接受关系且仍有待审证据的新版本只标 partial，不切换 head 或撤销旧来源。
- 验证：projection/service/资料/API 23 passed（1.34 秒）；新增 source/store/约束/启动扫描定向最终11 passed（0.61 秒，集合重叠不相加），diff 空白检查通过。均为离线 fake/Mock；不把 SQL 分支断言当真实事务验证。
- 独立审查另外确认两项未解决阻断：动态图旧 head 版本会被现有 live_source_status(active_version) 拒绝；同版本撤销审核未进入持久来源依赖检查/变更通知，历史证据可能继续 valid。下一步优先修改图谱证据来源身份和核验协议，再做正式装配。
- 环境只读检查：无 postgres/initdb 可执行文件；docker 客户端存在但 /var/run/docker.sock 不存在，daemon不可用。未创建/修改数据库，也未调用模型；真实隔离双库验证条件尚缺，尚有代码工作可继续，目标保持 active。

## 2026-12-13 动态关系进入研究证据卡

- 模式：Strict。QAEngine 支持显式注入 dynamic_graph_query，qa_retrieval 在所选静态图谱之外读取动态原文关系，动态故障记录 errors 缺口而不伪报空图；不切换静态后端。动态记录映射为现有 graph cards，保留 document_id/chunk_id/semantic_ref_id/version/source_url，供统一证据与引用核验消费；否认极性用显式否认关系标签避免作为正向事实展示。
- 本步仅完成注入边界，正式环境 reader 装配、配置指纹/数据版本冻结、研究来源状态（尤其旧 active 图版本）仍需闭环。当前不自动启用额外研究服务或外部调用。
- 验证：dynamic QA/专业QA/能力回归最终 25 passed（1.40 秒）；首轮2 failed/23 passed，新增测试缺 QuestionPlan.answer_type，修正夹具后通过。diff 空白检查通过；未验真实服务或最终投研质量。
- 目标保持 active，仍有正式装配/来源协议、时期多跳查询、实体治理、全量要求审计与真实隔离验收、独立审查及完整check未完成。

## 2026-12-13 动态图谱有界查询与来源复核

- 模式：Strict。新增 dynamic_graph_query.py：PostgreSQL 选择当前已确认 head 的候选 commit、Neo4j 只读有界一跳召回，再查询当前来源/审核/撤销状态并复核原文区间哈希；结果携带 chunk ref_id、文档版本和引用原文。错误经既有 RetrievalFailure 脱敏分类，不冒充空图。投影节点增加规范化名称用于实体过滤。
- 验证：query/projection 7 passed（0.21 秒）。查询首轮2 failed/1 passed，原因是 Mock 不支持上下文管理器，改用 MagicMock 后通过；均为离线替身，不代 SQL/Cypher 真实服务验收。
- 尚未装配查询到研究工具/统一证据流；时期过滤、多跳、缓存和历史来源投影仍待完成。真实双库、独立审查与完整门槛未运行；目标保持 active。

## 2026-12-13 动态图谱候选审核入口

- 模式：Strict。新增候选证据只读与人工审核 API（graph/candidates、graph/review），以及对应详情 UI。展示主体/谓词/客体、页码和原文引用；接受/拒绝/撤销审核须填写理由并带预期状态。当前本地单用户 actor=local-user，不代表多用户身份认证。
- Store 在当前来源/generation 锁下回查原文哈希，保存 knowledge_graph_reviews 审计；接受显式确认对应实体与来源证据，未知模型别名/外部 ID 不提升为权威。审核后任务 stale，显式重试复用快照重建投影；审核时拒绝运行中任务。实体合并/拆分及完整撤销回滚仍待补，不把本步称为完整实体治理。
- 验证：API/服务 14 passed（1.07 秒），含先核对资料可见性、预期审核状态传递与删除来源404；web-check eslint/tsc/build通过，既有图谱大chunk告警保留。审核 SQL 尚未真实数据库验证，浏览器交互未验。
- 目标保持 active：仍须来源保护的动态图查询/研究证据接入、版本切换细节、上传选项、真实数据库故障矩阵、质量评测与独立审查；未执行迁移或模型调用。

## 2026-12-13 动态图谱版本原文留存与删除

- 模式：Strict。迁移草案新增 knowledge_graph_source_chunks，图谱任务入队时在来源锁下复制对应版本原文块；抽取/候选复核改查此版本化留存，避免文本新版本替换 rag_chunks 后丢失图谱证据定位。仍需补新旧版本查询可见性与异步切换的完整验收。
- 新增 dynamic_graph_lifecycle.revoke_graph_source，接入 KnowledgeBase.delete 的同一事务：先撤销 head/evidence 并取消待投递，再清除抽取快照、模型缓存响应与留存 chunk；已有数据库未迁移时只检查表存在并跳过图表操作。图谱服务关闭后仍执行已存在图谱来源撤销。Neo4j 异步 GC 尚待实现，默认查询必须用来源过滤，不能信任留存远端投影。
- 详情图谱状态绑定当前所读 document version，避免历史版本原文旁错显示 active_version 的图谱状态。
- 验证：生命周期/资料/API/factory 19 passed（1.21 秒）。SQL 行为使用 mock 验证，不代真实数据库并发/删除验收；前端版本字段修正尚未单独重跑 web-check。目标保持 active，未执行迁移/付费调用/提交推送。

## 2026-12-13 动态图谱服务装配与详情状态

- 模式：Strict。新增 `dynamic_graph_factory.py`，显式 KNOWLEDGE_GRAPH_ENABLED 开启后才创建独立写库 driver，要求 KNOWLEDGE_GRAPH_NEO4J_URI/USER/PASSWORD/DATABASE、NAMESPACE、MAX_CALLS/MAX_INPUT_CHARACTERS/MAX_OUTPUT_TOKENS。模型沿用 LLM 配置但每物理请求限制1次，关闭 thinking、固定输出上限、仅 stop 接受完整响应；构造不执行迁移/模型调用。配置失败保留独立文本资料服务，图谱接口报告未配置。
- 知识库依赖装配 graph_service，shutdown 先停止新执行并排空后关闭 driver。新增 DocumentGraphStatus，资料详情按文档版本轮询独立图谱状态/数量，提供显式构建与失败重试。默认关闭；本轮未修改本机启用配置。
- 验证：factory/service/资料/API 20 passed（1.19 秒）；web-check 的 eslint、TypeScript 和 Vite build 通过，既有 GraphExplorer 大 chunk 告警保留。未做浏览器真实交互或真实模型/双库集成。
- 剩余仍有审核与回滚、上传选择/版本删除并发闭环、统一研究检索和来源核验、真实数据库故障测试/完整check/独立审查。目标保持 active，未迁移数据库、未付费调用、未提交推送。

## 2026-12-13 动态图谱显式 API 与有界调度

- 模式：Strict。新增 `dynamic_graph_service.py`：显式请求入队、受限线程/队列、同任务在途去重、shutdown 排空、公开状态白名单。KnowledgeBase 支持注入 graph_service 并关闭排空；默认尚未装配图谱服务。
- 知识库新增 GET/POST `/api/knowledge/documents/{document_id}/graph`，版本必须显式且为正；先检查资料可见性，未配置返回 graph_not_configured 503，队列满/关闭返回可重试 503。未启动默认图谱付费调用，上传选择和前端仍待接入。
- 验证：七文件图谱专项 24 passed（0.93 秒）；既有资料/API 首轮 14 passed/1 failed，原因是新增两路由需更新精确路由集合断言。补齐集合为38条后，资料/API/服务专项 18 passed（1.21 秒，集合重叠不相加）；diff 空白检查通过。
- 尚缺：实际服务/provider/预算装配、审核、版本/删除并发与来源保护闭环、前端和研究检索、真实隔离双库验收及独立审查。数据库迁移未执行，目标保持 active。

## 2026-12-13 动态图谱持久调用预占

- 模式：Strict。新增 `dynamic_graph_budget.py` 与迁移草案中的 graph budgets/operations 表：任务级模型和预算冻结、物理调用前预占、按输入哈希复用成功响应、unknown/reserved 禁止自动重发、异常不退额度、usage 数字白名单。图谱任务没有 conversation 身份，采用 PostgreSQL 图任务账本，不伪造会话研究任务或修改历史会话账本。
- Executor 增加按当前 task/generation 构造预算调用器的工厂接口；尚未装配实际 provider 与后台服务。预算采用调用数、输入字符数及输出 token 上限，输入字符不是精确 token 计数；后续需补模型窗口/token 策略和真实 provider 单物理请求约束。
- 验证：六文件专项累计 21 passed（0.12 秒），编译及 diff 空白检查通过；新增预算测试验证缓存零调用、先预占后调用及 unknown 不重试。数据库并发/崩溃和真实 provider 尚未验证；未执行迁移或真实模型调用。
- 目标继续 active：仍需审核及实体合并回滚、后台装配/生命周期/API/前端/检索、数据库故障验证与真实集成、独立审查。未提交推送。

## 2026-12-13 动态图谱任务执行与投递恢复

- 模式：Strict。新增 `dynamic_graph_execution.py` 显式任务体，串联抽取、快照、候选持久化、投影准备、outbox 投递与回执确认。未确认 outbox 优先使用原 payload/generation 重放，不重新抽取；完整快照重试不再调用模型。实际 budgeted_call 尚需接入持久预算执行器，后台调度与 API 尚未接入。
- Store 增加任务读取、可恢复 outbox 读取、投递计数、安全失败分类，以及仅从 accepted evidence + resolved 实体构造投影。SQL 尚未在数据库运行，不能宣称完整生命周期可用。
- 验证：五文件专项累计 18 passed（0.12 秒），覆盖丢回执重放、不重复模型、失败不切换 head、停止后零执行、先准备后投递，以及既有合同/抽取/消歧/投影；使用 Mock/fake，不替代真实 PostgreSQL/Neo4j 验收。编译与 diff 空白检查通过。
- 剩余：持久模型调用账本、实体/来源审核与回滚、后台调度、版本/删除并发、API/前端和统一研究证据查询、真实隔离双库/预算授权与独立审查。目标保持 active，未迁移数据库、未调用真实模型、未提交推送。

## 2026-12-13 动态图谱实体解析与证据持久化

- 模式：Strict。新增 `dynamic_graph_resolution.py`，仅从已解决的权威实体目录按外部 ID/精确名称/登记别名复用；拒绝跨类型、外部 ID 冲突和模型自报别名合并。歧义/新实体以来源范围 ID 保留待审，后续须通过审阅进入权威目录才能跨文档复用。
- Store 新增 `persist_candidates`：锁住来源与 generation、读取持久快照、回查当前原始 chunk 的版本/页码/区间哈希，再持久实体、断言和 evidence links。实体目录变更显式序列化；实际 SQL 尚未在 PostgreSQL 验证。
- 自检补上每份 evidence 的独立 review_status，避免旧断言已接受导致新来源未经审阅进入投影；存在待审证据的提交显示 partial。迁移草案尚未执行，无历史数据库改写。
- 验证：四个动态模块专项累计 14 passed（0.06 秒），Python 编译与 diff 空白检查通过。实体审核/合并回滚、持久预算、运行时/API/前端/查询以及真实双库验收和独立审查仍待完成，目标保持 active。

## 2026-12-13 动态图谱投影与 outbox 基础

- 模式：Strict。新增 `dynamic_graph_projection.py`：不可变写入清单、namespace/实体引用校验、提交哈希/回执校验及独立 Neo4j 写适配器。显式初始化唯一约束；写入不切换查询可见性，需 PostgreSQL head 与来源核验配合。事务标记用于重复投递/丢回执后核对，未复用只读研究客户端或静态 CSV 装载。
- `dynamic_graph_store.py` 新增 outbox 准备、已接受断言的证据检查、回执确认后 head 切换及按文档撤销逻辑。尚未接入实体消歧、资料生命周期及查询，数据库 SQL/真实 Neo4j 一致性尚未验收。
- 验证：合同、抽取、投影专项累计 10 passed（0.05 秒）；模块编译与 diff 空白检查通过。投影测试使用 fake transaction，仅证明参数和重放分支，不证明真实事务/约束。未迁移数据库，未调用模型或真实图服务。
- 后续继续：实体解析/证据持久化与审核、预算抽取执行、outbox 执行与故障恢复、生命周期/API/前端/研究检索、真实隔离集成及独立审查；完整目标保持 active。

## 2026-12-13 动态图谱抽取与持久任务基础

- 模式：Strict。新增 `dynamic_graph_extraction.py`：按文档版本冻结输入、chunk/响应/候选数量限额、稳定物理操作键、页码和原文定位校验、重复候选去重，模型输出无权自行接受关系。调用器须由后续持久预算执行器提供，本轮没有模型调用。
- 新增 `dynamic_graph_store.py`：PostgreSQL 任务入队、领取 generation、来源行锁与 active version 核对、快照提交及启动中断标记。尚未接入运行服务；未执行迁移，存储 SQL 未做真实数据库验证，不将语法编译通过作为数据库正确性证据。
- 验证：模型合同与抽取专项 6 passed（0.12 秒），新增模块 Python 编译及 git diff --check 通过。尚需实现并验证 outbox/Neo4j、预算与抽取执行器、实体消歧、生命周期、查询/API/前端及完整故障矩阵；完整目标继续 active。

## 2026-12-13 动态知识库增量图谱实施启动

- 模式：Strict（双存储一致性、来源撤销及研究边界）。用户已授权完成需求和操作文档的开发目标，目标保持 active。
- 已新增 `aika/dynamic_graph_models.py`：稳定任务/断言/证据身份、类型方向校验、版本绑定及原文位置/哈希核验。新增 additive 迁移草案 `db/migrations/003_dynamic_graph.sql`，覆盖任务、active head、实体、断言、多来源证据和 outbox；尚未执行数据库迁移，尚无运行时接入。
- 定向验证：`tests/test_dynamic_graph_models.py` 首轮 1 failed/2 passed，暴露超出原文长度的切片边界；补显式范围校验后重跑结果见本轮工具输出。此基础阶段不能作为完整图谱功能交付。
- 后续：实现持久任务与 outbox 协议、受控抽取与消歧、独立 Neo4j 适配器、生命周期和来源过滤、API/前端及查询整合，完成故障测试和独立审查。真实模型额度与共享数据库迁移遵循单独授权要求。未调用模型或数据库、未提交推送，已有工作树差异保留。

## 2026-12-13 动态知识库增量图谱操作文档

- 模式：Explore（基于需求与当前实现设计操作方案）。新增[动态知识库增量图谱建设操作文档](../../plan/dynamic-knowledge-graph/动态知识库增量图谱建设-操作文档.md)，将需求 G0～G6 展开为 P1～P10，覆盖现状基线、数据合同、版本化抽取、实体消歧、PostgreSQL outbox/Neo4j 幂等投影、更新/删除撤销、API/界面、研究查询、分层质量评测与隔离双库验收/回滚。
- 现状边界：动态资料当前写 PostgreSQL RAG；图谱研究侧显式选择 CSV 或只读 Neo4j；动态写图状态和协议尚未实现。文档明确不改写 curated CSV、不把图谱失败伪装成 RAG 失败、不宣称跨库原子事务。
- 本轮仅新增操作文档及本交接记录；保留开工前工作树中的既有改动。未改业务代码/功能状态/历史实验，未运行测试或服务，未调用模型/数据库，未提交或推送。文档章节与链接做静态自检。

## 2026-12-13 聊天内研究任务清单归档

- 模式：Standard。按用户授权完成[操作文档 P1～P8](../../plan/archive/inline-research-todo/聊天内可折叠研究任务清单-操作文档.md)：回答正文下方可折叠真实计划、完成比例、补检父项/依赖、部分覆盖/失败/中断/来源提示、缺口/证据直接定位成果。复用现有 snapshot 与 reducer，无后端协议或研究执行变更；用户手动选择按当前任务保持，完成态默认摘要，普通/无计划不展示空清单。
- 验证：最终默认 check 退出 0（907 passed、1 真实 PostgreSQL skipped，615.29 秒；lint/build 通过）；隔离 Vite/Chromium e2e 20 passed，最后补齐依赖展示后定向 5 passed。集合重叠不累加；完整 pytest 未单独运行。保留既有图谱大 chunk、websockets 告警。首轮 check 143 中断及两次测试失败/修正原输出见归档目录 validation.log，未冒称通过。
- 用户确认 Inline Research To Do 已完成，需求、操作文档和验证日志整体移入 `plan/archive/inline-research-todo/`；同步更新 plan、QUALITY 和交接索引。原验证边界和历史日志保持。

## 2026-12-13 聊天内研究任务清单操作文档

- 模式：Explore（需求拆解与实施设计）。编写 P1～P8 操作步骤，补充业务背景、当前前后端状态链路、字段核对、组件交互、实时事件/恢复、可访问性、定向验证与交付边界；文档现位于归档目录。
- 设计遵循 `turn.research_snapshot.plan.items` 为任务清单唯一来源，复用 `ResearchSummary`、`researchEvents.ts` reducer 与现有研究工作区导航；progress/role 事件只有在可稳定映射到计划项时才用于辅助描述，不改变真实计划状态。
- 本轮仅新增操作文档和本交接记录；工作树起始干净。未改业务代码、未运行测试或服务、未调用模型/数据库、未提交或推送。

## 2026-12-13 长期研究计划归位

- 模式：Standard（计划文档分类与链接维护）。用户澄清长期研究内容整体已在前后端实施和检查，虽有部分链路未完整闭环，但接受当前效果且不再继续执行文档中的后续步骤。故将三份文档保留在 [`plan/archive/long-time-research/`](../../plan/archive/long-time-research/恢复与持久化性能验证操作方案.md)，并在归档索引说明阶段收尾及边界；P10未运行、p1～p16不代表逐步执行等历史事实保留。修正相关链接；未运行测试、未提交或推送。

## 2026-12-13 plan 目录整理

- 模式：Standard（文档与计划归档）。将已完成的 P0、性能 P7～P9、重构、持久化改进 P1/P6～P16 与会话记忆计划移至 `plan/archive/`，保留原方案、脚本、数据、失败记录和验证结果；同步修复项目内链接及归档脚本的仓库根路径引用。
- 新增 [plan 索引](../../plan/README.md) 与 [归档索引](../../plan/archive/README.md)。三个待实施需求和用途待确认的零散计划留在原位置；普通聊天阶段已在本轮完成后归档。`reconstruct` 中 P20 真实集成仍未执行，归档不代表所有目标已验证。
- 未删除实验数据；未运行测试、未提交或推送。开工时已有的 `docs/imgs/front.png` 修改与 `docs/imgs/icon.png` 保持不动。

## 2026-12-13 普通聊天模型回答实施完成

- 模式：Standard。已执行普通聊天手册 P1～P9：研究关闭时使用独立轻量 LLM，有限同会话上下文、明确纠正与现有窗口/输出预算；普通受管任务复用幂等/持久事件/SSE，错误、截断、取消和重启按真实状态保存。无研究引擎、检索/图谱/数据库/embedding、成果读取或核验调用；研究开关仍唯一决定路径，旧研究来源保护保留。
- 界面与历史侧栏显示普通对话/失败/中断，隐藏研究专属面板与证据入口；普通失败的新请求重试即使开关已打开也保持普通模式。新增普通取消接口；已发出 HTTP 请求按原超时/返回排空，不承诺取消 provider 消费，usage 未知保留 unknown。
- 验证：默认 check 退出 0（902 passed / 1 真实 PostgreSQL skipped；追加完整 fault 209 passed / 1148 deselected；lint/build 通过）。最终源码另跑七文件 98 passed、独立 Vite/Chromium 15 passed；包括真实本地 TCP 断线、SIGTERM/SIGKILL 后中断、迟到拒绝、零研究副作用和 usage 隐私字段过滤。集合重叠不相加；既有大 chunk/websockets 告警保留，全量 pytest 未单独运行。早期夹具/路由/请求默认字段/本地代理探针失败与最终结果见[实施记录](../../plan/archive/ordinary-chat/实施记录.md)及其 validation.log。
- 用户明确选择“仅完成离线验证”，P10 不执行；真实 provider 自然度、时延、费用未验。本轮真实模型/embedding 调用 0，未写共享数据库、未提交或推送，开工前文档及历史日志改动保留。
- 本地前端 `127.0.0.1:5173` 保持运行；确认无活动任务后，后端优雅重启加载最终代码（PID 257650，`/tmp/aika-ordinary-main-api-final.log`）。OpenAPI/新增取消路由、会话列表、前端及 Vite 代理只读检查均 200；未提交真实聊天。隔离测试 Vite 5179 已停止。

## 2026-12-13 普通聊天模型回答操作手册

- 模式：Explore（仅新增操作文档）。在 `plan/archive/ordinary-chat/普通聊天模型回答-操作手册.md` 按 P1～P10 规划普通消息分流、独立轻量 LLM 客户端、上下文与预算、SSE/幂等/持久化、界面、自动化验证及单独授权后的真实模型验收。核心边界是研究关闭时使用已配置模型但不启用任何研究/检索工具。
- 本轮仅写操作手册并更新交接，未改业务代码、未调用模型/数据库、未运行测试、未提交推送。

## 2026-12-13 普通聊天模型回答需求

- 模式：Explore（仅新增需求文档）。在 [普通聊天模型回答需求](../../plan/archive/ordinary-chat/普通聊天模型回答需求.md) 明确研究关闭时使用已配置 LLM 进行自然对话，但不启用研究、检索、图谱、RAG、embedding、成果读取或证据核验工具；普通回答需说明时效/来源边界，研究开关仍由用户显式控制。
- 文档记录了当前根因、模式边界、模型预算、前后端状态、错误处理和验收场景。仅写需求与交接，未改业务代码、未调用模型/数据库、未运行测试，未提交推送。

## 2026-12-13 Main 本地服务重启

- 模式：Standard（仅重启 Main 本地前后端）。前端 `127.0.0.1:5173`、后端 `127.0.0.1:8000` 已从 Main 当前提交 `34888a6` 重启；页面、API、Vite API 代理均 HTTP 200。OpenAPI 确认 `MessageCreateRequest.research_enabled` 存在且默认 `false`。
- 重启前会话概览没有 pending/running 任务；未完成列表的5项均为 blocked/interrupted/failed。重启后研究服务按需初始化，状态显示 `not_checked`；未触发模型/embedding请求或数据库写入。运行日志在 `/tmp/aika-main-restart-20261213-cflb7ffo` 与 `/tmp/aika-main-restart-20261213-web-sp76maqk`。
- 浏览器 `localStorage` 的 `aika.research.enabled` 保持用户原设置，不因重启清除；若要按普通会话测试“你好”，需在输入区切换“研究流程：关”。

## 2026-12-13 会话记忆与研究成果按需读取操作文档

- 模式：Explore（仅基于现有需求编写操作方案）。新增[会话短期记忆与研究成果按需读取操作文档](../../plan/archive/session-memory-and-answer-style/会话短期记忆与研究成果按需读取-操作文档.md)，按 p1～p9 拆分入口基线、研究开关、回答风格、成果索引/读取、结构化记忆、统一 token 预算、恢复/来源撤销与分层验收。
- 设计约束：首期研究模式默认关闭；后端在研究准入/任务创建前分流，模式及记忆、预算、读取结果在任务中冻结；普通消息不暗中调用研究链；partial/warn/blocked/失败不冒充完整报告。涉及持久状态、来源和恢复的实际实现采用 Strict，真实模型/embedding 验收另行授权。
- 本轮仅新增操作文档并更新交接，未改业务源码、功能状态或实验结果；未调用模型/数据库、未运行测试/服务、未提交推送。验证限文档结构、链接和 diff 空白自检。

## 2026-12-12 会话研究模式显式开关需求补充

- 模式：Explore（仅更新需求文档与交接）。按用户决定，在[会话记忆与回答风格需求](../../plan/archive/session-memory-and-answer-style/会话短期记忆与研究成果按需读取及回答风格需求.md)增加输入区“研究流程：关/开”双态控件：首期默认关闭；关闭走普通会话、不创建研究执行或调用检索，打开进入现有 LangGraph 研究流程，目标输出为带证据核验、类似研究报告的结果；partial/warn/blocked/失败仍按真实状态展示。
- 明确前后端分流必须发生在研究服务准入、任务创建及 worker 启动前；模式按轮冻结，提交/重放/恢复可追溯，运行中切换仅影响后续消息。研究开关与回答格式分开控制。已补开发步骤和关闭/打开、执行中切换、刷新重放验收场景。
- 本轮只改需求文档和本交接，未改业务源码、功能状态或既有实验文件；未调用模型/数据库，未运行测试或服务验收，未提交推送。保留开工前已有的 HANDOFF 修改、资料发现需求及实验日志；后续实施仍按 Strict 处理持久状态和恢复兼容。

## 2026-12-12 需求驱动的资料发现与入库需求

- 模式：Standard（本轮仅新增需求文档）。新增[需求驱动的资料发现与入库需求](../../plan/need-driven-document-capture/需求驱动的资料发现与入库需求.md)，提出用户按需触发公开资料发现、确定性候选自动入库、歧义候选待选、一次性采集与显式持续关注分离，以及临时/活跃/归档三层生命周期和资源配额。
- 设计边界：复用现有 `knowledge_base.py` 的公开 URL、PDF/网页解析、版本、RAG chunks、embedding 与删除生命周期；自动搜索、关注项、归档和容量治理均标记为待开发。不得默认启动时爬取、绕过付费/登录限制或改写静态 curated CSV。实施需先确认来源授权、归档政策和预算。
- 本轮仅新增需求文档与交接记录；未改业务源码/功能状态、未调用模型或数据库、未运行测试或服务验收、未提交推送。验证限文档链接、空白和相关 diff 自检。

## 2026-12-12 本机输出额度调整

- 模式：Standard（仅本机配置）。按用户要求将 `.env` 的 `LLM_MAX_TOKENS` 从4096提高到16384，思考开关和档位仍由用户在页面设置；不改源码默认值或历史实验配置。
- 已生效：后端优雅重启（PID18705），前后端只读HTTP检查均200；离线请求参数确认为16384，Low参数可正常传递，研究上下文输出预留同步为16384；LLM客户端/上下文定向28项通过。未发起付费模型请求，实际正文输出待用户重试验证；提高额度不保证首字更快。本机.env不进入Git。用户随后确认当前版本效果良好并授权同步main，本轮将16384额度写入.env.example以便新环境复现，源码兜底值保持不变；仅提交示例配置与交接记录，历史本地实验日志保留。


## 2026-12-12 GitHub同步及main合并准备

- 用户授权同步当前项目并合并main，本轮纳入P15/P16、图谱概览、curated/verified更新和新增需求，完整检查日志保留本地。API/图谱与预算21项、前端lint/build通过，默认check仍被原六个CSV空白阻断。中文提交说明保留P16业务blocked及完整成功发布未验证边界。归档整理待合并后处理。

## 2026-12-12 本地前后端预览已启动

- 模式：Standard（运行服务与只读就绪检查）。前端http://localhost:5173，后端http://127.0.0.1:8000，PID分别11644/11643；以.env的research配置运行，D继续关闭。现有aiqasys-postgres与aiqasys-neo4j容器启动，研究服务require_ready只读检查通过，未发送模型或embedding推理请求。
- 前后端/前端代理status均200，Chrome页面与输入框正常，无pageerror。启动前完整会话备份与服务日志/进程信息/截图在`/home/sanmu/.codex/experiments/aika-preview-20261212T221233`。服务保留运行供用户查看，首次研究准入会在后端缓存中正式装配客户端；未修改功能代码或模型额度。

## 2026-12-12 聊天内研究任务清单需求

- 模式：Standard（本轮仅 UI 需求文档，实施时复用现有持久研究状态）。新增[聊天内可折叠研究任务清单需求](../../plan/archive/inline-research-todo/聊天内可折叠研究任务清单需求.md)，定义聊天回答下方的可折叠研究清单、真实计划状态/计数、补检子项、缺口跳转、完成后摘要、无计划时隐藏及可访问性。
- 设计约束：以 `turn.research_snapshot.plan.items` 为唯一任务清单来源，沿用 `plan_updated` 与现有 reducer 的 attempt/revision/seq 防回退；角色事件只作细节，不伪造待办或进度。
- 本轮只新增文档，未改前端或协议。7 条文档本地链接和空白检查通过；未运行测试、lint/build 或真实 API/SSE 验收。

## 2026-12-12 动态知识库增量图谱需求

- 模式：Strict（需求设计触及 PostgreSQL/Neo4j 一致性、来源撤销和动态写入权限；本轮仅文档）。新增[动态知识库增量图谱建设需求](../../plan/dynamic-knowledge-graph/动态知识库增量图谱建设需求.md)，要求按文档版本增量抽取实体/关系、绑定原文证据、幂等写入并支持更新/删除撤销、失败重试及问答检索引用；明确不全量重建，也不修改静态 curated CSV。
- 现状核对：动态资料目前进入 PostgreSQL 原文/`rag_chunks`，可选为当前文档 chunks 算 embedding；没有自动图谱抽取。Neo4j QA 客户端只读，`kg_loader.py` 是静态 CSV 装载流程，不等同动态增量写图。需求中将此列为待开发，并要求先做 schema/隔离探针。
- 本轮只新增需求文档，未写数据库或模型、未改业务源码/功能状态、未触碰用户既有 P15 修改，未提交推送。10 个文档内本地链接及空白检查通过；未运行业务测试或真实服务验收。

## 2026-12-12 会话记忆与回答风格需求文档

- 模式：Explore（仅静态核对与需求编写）。新增[会话短期记忆与研究成果按需读取及回答风格需求](../../plan/archive/session-memory-and-answer-style/会话短期记忆与研究成果按需读取及回答风格需求.md)，覆盖会话增量记忆、统一 token 预算、本地成果按需读取与取消固定七栏目回答；包含开发顺序、验收场景及恢复/来源边界，全部新增能力标为待开发。
- 现状更正：历史摘要在存在较早消息时即可触发；默认研究入口只冻结最近一条已完成用户问题，不能把完整历史压缩策略视为所有入口均已接通。已有成果工作区与显式导入可复用，新增目标是自动发现与受控读取。
- 本轮不改业务源码、功能状态或既有 P15 内容；未调用模型/数据库、提交或推送。验证仅检查新增文档的本地链接与空白；未执行业务测试、真实模型验收或默认 check（既有 CSV 空白阻断见 P14）。后续实施需重新读取最新交接，涉及持久状态与恢复时采用 Strict。

## 2026-12-12 P15完成、P16真实链路实测交付

- 模式：Strict。P15修复Store发布正文/结果与已核验final脱节，拒绝伪造终态及发布附加正文。最终15份受审源码pins一致，三种独立异常写盘前拒绝，合法complete/partial专项通过，独立审查无剩余阻断。
- P15最终定向467 passed（216.95s）、串行TCP恢复11 passed（83.25s）、发布/审计/选证92 passed、Chrome最终12 passed（31.34s），lint/build通过；集合重叠不合计。默认check退出2，六个既有data CSV空白在pytest前阻断，原失败保留。完整新目录恢复182文件/130manifest基线、43文件/41manifest审计成果，计划/预算/receipt/对象/事件/合同保持；旧版3b6c532拒绝新合同写，四开关重放一致且线程订阅归零。旧格式及合成schema1/2读取/导出、拒绝执行和字节保持通过。见[P15报告](../../plan/archive/remediation-p15/report.md)，D-052。
- P16用户授权真实调用并委托自定预算，冻结24模型/2embedding请求、40万token、10元及30分钟。首轮11次请求因1024输出上限截断；全部真实usage返回后，只结算已知请求、unknown继续预占，在新v3目录继承原账本前缀与原截止/总上限，预先安排4096上限C/D两次新任务。无额度清零或原结果覆盖。额度7项反例通过。
- 最终累计23次物理模型请求、0embedding，23份usage合计148250 token，按保守33元/百万token换算占用4.892250元。所有阶段最高保守预占9.103512元，全部账本前缀满足限额，实际账单金额未知。各次发送前加锁/fsync预占，账本缺失/前缀改变拒绝新增请求。
- v3真实模型+冻结CSV图谱+HTTP/SSE/Chrome两组流都stop正常结束，完整草稿C3334/D3292字与持久事件、磁盘、HTTP、快照及真实DOM一致。两组均在verify_answer因来源/答案覆盖缺口成为blocked，完整成功发布及完整任务耗时未验证，指标为null，未套完整提速结论。D只实验启用，默认关闭，原250ms sink保持。PostgreSQL未运行，本轮embedding与PG关闭，动态来源撤销、远程代理和生产部署未覆盖。
- 新副本分别97/90manifest对象通过，C1～430游标216后继续217～430、D1～150游标76后继续77～150连续无重复；GET/导出执行引擎0调用、恢复关闭POST503，原件/副本/资料及原物理账本保持。采样双端前后7次配对时钟/RTT/漂移，观察器干扰明确列出，DOM不冒称物理屏幕。
- 证据根`/home/sanmu/.codex/experiments/aika-p15-AmG8AA19`与P16的`aika-p16-20261212-v2`、`aika-p16-20261212-v3`。原0预占就绪失败、截断结果和核验工具失败保留；两轮冻结工具副本与哈希核对通过。原始正文/provider片段/截图只在本机，仓库交付配置/汇总/核验/trace索引，见[P16报告](../../plan/archive/remediation-p16/report.md)。采样服务与本轮Vite已退出，最终语法/JSON/113条链接、相关diff空白及冻结哈希检查通过。未提交推送或生产部署。

## 2026-12-12 P14 完成：逐项与组合统一复测

- 模式：Explore（隔离实验、计量和报告，不改业务源码）。保留C，D默认false；仅实验D启用64字符/100ms，原250ms sink不变。冻结1811片/2903字、20/s和5/s、180/422秒保护、真实fsync及B/C、C/D交替三轮。无付费模型、共享数据库、提交推送或部署。
- 主矩阵114轮：45完整、69保护截尾，正常记录运行错误0；20/s 6完整/51截尾、5/s 39完整/18截尾。保存拖尾与完整消费分列，截尾下界不代完整中位。194个含预热/短探针/补充的有收尾记录核验通过，不能称194轮全正文完整；45完整正文两方哈希、其中15个C传输三方一致，历史、research除revision、预算/receipt/manifest、身份/seq/revision/原对象保持。
- 结论：5/s C→D保存拖尾7.163→0.612秒（少6.552秒/91.46%），触发冻结拖尾候选；完整消费369.193→362.645秒仅1.77%，未达30%。20/s D三轮完整、C均截尾，不能计算相对改善。D继续关闭；首批等待约100ms、最大最老片段136.95ms及超调/易失边界保留。5/s合并事件873/870/871，但commit/fsync中位448/1792与C相同，不冒称同比降写。
- SSE线程使5/s心跳p95中位约1152→23ms，健康失败1397→0，前后C均截尾，不称持久化提速。锁外快照后5/s C全完整；通知本轮没有吞吐改善，首字/锁等待有所下降。同期P1→组合5/s B完整消费只少0.057秒、范围重叠；P1 C均截尾无完整中位。正确性/安全/尾刷桥接及6轮合成审计成本单列，报告保留待更多复测与真实集成边界。
- **真实中断及恢复**：原PID24899/24900消失，原因未知，旧journal仅留证。旧57轮20/s全部保留作主数据，旧5/s四轮一律补充；新19预热+完整57轮5/s整块重采，选择规则先冻结，不挑结果。恢复PID32428已正常complete，不再等待或重启。旧`100-5-B-1`无收尾、时间未知、缺9份trace，另列意外中断，不混入69保护截尾。
- 证据：实验根`/home/sanmu/.codex/experiments/aika-p14-20261211T155718Z`；[报告](../../plan/archive/remediation-p14/report.md)与同目录results含config、epoch2/recovery-plan、114逐轮/38汇总/40比较、阶段效应、trace、194核验和审计/边界元数据。1326份主trace哈希保持、主缺失0、中断缺失9；原输出曾有列表别名误标primary缺失，保留原件并追加`final-results-v2`更正元数据，统计未变。业务源码及原9工具/恢复冻结工具保持。
- 验证：工具最终8 passed（0.03s），正式前当前尾刷/身份/故障60 passed、19兼容短探针、真实本机HTTP重连/受控写入间SIGKILL共4例通过。原27,744文件/2069阶段源文件哈希保持；1718保护文件、备份与新恢复各182文件/130manifest核验通过。默认check退出2：task-gate通过，仍被既有6个CSV空白在pytest前阻断；未改CSV。最终12份Python语法、16份结果JSON、92条本地链接及相关空白/元数据/业务文件集合检查通过，证据见results，不宣称全量pytest或生产验收。
- 范围完成，仅P14；未做P15/P16、冷缓存/慢磁盘/跨FS、真实模型/数据库/浏览器与研究质量重验，功能状态未变化。下一步依用户指令；不自动启用D或进入付费确认。

## 2026-12-11 P13 完成：独立小片段合并，D 默认关闭

- 模式：Strict（独立定时发射、generation 隔离及关闭尾刷涉及并发一致性；定向验证、独立审查及新目录恢复）。范围仅 P13，C 保留，D 默认关闭，64 字符/100ms，原 250ms sink 不变；先验证完整性、尾刷与身份隔离，再串行同期性能比较。保留既有改动及历史结果，不提交推送、不调用付费服务、不写共享数据库。
- 接线：`AIKA_STREAM_COALESCE_ENABLED=false` 保留 C；D 每任务一条独立定时线程，生产时绑定 attempt/generation，阶段/发布/关闭刷两层；每个合并发射保留 callback 与 sink 两次活动检查、Store核验/来源与真实fsync。sink接受即转交所有权，取消不清有效关闭尾部、不重复发射；unknown不重试。schema v3/runner v2/codec v1、HTTP及状态枚举不变。
- 最终源码 `final-source-v2` 的 C/D 同组各151 passed（121.01s/125.24s），集合不相加；Strict独立审查两项关闭反例修复后及统计/trace核验无剩余阻断。16轮最终短验证完整，正式4预热+12完整输入串行3093.01秒，运行错误0；正式9完整/3截尾，32轮完整状态/已提交前缀、身份/历史/原对象核对通过，9轮全正文三方2903字哈希一致，3779条保存→接收时序关联。
- 性能：20/s C三轮180秒截尾、D三轮完整（消费中位91.339秒、拖尾0.832秒），缺C完整中位不评百分比。5/s各3完整，保存拖尾2.896→1.033秒（减少1.864秒/64.35%，触发拖尾候选），完整消费364.898→363.035秒仅0.51%，未满足完整消费30%线。D发射1811→256/256/257（20/s）、902/902/904（5/s）；当前5/s因背压也合并，历史不合并结果不改写，不冒称当前不合并。
- 风险/保护：首批adapter额外等待约100ms，实测最老片段发射最大156.96ms、定时超调56.96ms，不能将100+250ms当丢失上限，D继续默认关闭。1706原文件保持，原备份与新恢复各182文件/130manifest核验；不以回读证明断电持久性。默认check仍退出2，被既有6个CSV空白在pytest前阻断；task-gate、最终语法/JSON/相关非data空白/新增文件及文档链接检查通过，未改CSV。旧smoke/失败/副本均保留。
- 交付：[P13报告及复现](../../plan/archive/remediation-p13/report.md)、同目录冻结配置/逐轮/summary/trace索引/完整性结果；原始正文和全部日志只留 `/home/sanmu/.codex/experiments/aika-p13-20261211T141024Z`。长期决策D-050。未执行真实模型/embedding/数据库、浏览器、全量pytest、部署或P14～P16；离线/本机HTTP不代真实集成与投研质量验收。

## 2026-12-11 持久化改进 P11/P12 完成：提交通知与尾部恢复

- 模式：Strict（提交可见性、generation 与关闭尾刷涉及核心一致性；独立审查及隔离恢复）。保留用户既有改动和历史结果，未提交推送、无付费调用或共享数据库写入。
- P11：进程内单调 wake_version 无正文提示，原子提交/同步成功并释放全部嵌套会话锁后唤醒；通知失败不改变成功结果。先登记版本再读盘，原子比较版本与登记等待；默认独立 1 秒补读/心跳。事件、终态、删除/来源失效覆盖，旧 revision 来源变化仍脱敏；原有 2 线程/4 队列/8 连接、每连接 1 capture 保持，每订阅 1 排队唤醒，断开/失败/终态清理。
- P12：研究正文在生产上下文绑定 attempt/generation 后同步进入原 250ms sink，阶段完成/发布前显式尾刷；正常完成不能遗留正文队列。原子 replacement 切新身份并清空当前正文/结果，历史保留，旧上下文/来片与历史 generation 重新启用拒绝，旧来片不破坏当前有效缓冲。完整成功输出按原请求指纹复用，首轮流式、恢复同步不再重调假模型或增加其预占；unknown 不退额。
- 关闭：先冻结准入/新片段，默认固定 5 秒期限尝试有效缓冲。超限/线程启动失败报告未完成、继续 interrupted 与排空；会话锁等待后再检查发起写入期限，在途磁盘线程不假装取消。关闭自身显式等待 flusher，父 worker 先退出也不能重开或释放服务。分层计量仅进程内及无正文数量日志；强杀后未提交尾部未知，已提交 seq/正文/成果可恢复，不承诺逐 token 接续，无新持久日志。
- 验证：最终核心 85 passed（14.10 秒）、最终源码完整 fault 188 passed/1094 deselected（335.54 秒），前后业务 pins 一致；实际 Chromium 12 passed（31.97 秒，含后端事件→实际 reducer 对照和本机假服务 HTTP）。前端 lint/build 通过，保留旧大 chunk 与 websockets 弃用告警。扩展 831 passed/1真实 PG skipped（585.98 秒）启动早于最后加固，未把它记为最终源码重跑；集合重叠不相加。默认 check 退出 2，仍因用户既有 6 个 CSV 文件的空白阻断于 pytest 前，未修改 CSV；task-gate、语法、相关非 data 空白与链接检查通过。
- 独立 Strict 审查无剩余阻断；保留并修复 flusher 快照竞态、计量浅复制、跨传输成功输出重调和未启动线程登记等反例。新目录两份各182文件/130 manifest 条目只读核验通过，1700受保护文件保持；不以回读替代断电证明。
- 空闲读盘诊断：审查及正确性之后串行三对3.2秒窗口，原源码每轮28 capture→候选3，每轮均3次心跳，退出后后台项/连接/线程归零。各轮独立进程且包含首次投影初始化，只说明固定小数据空闲读取减少，不评正文吞吐、完整P3长重放或生产SLA；未实施P13/P14。
- 交付：[实施报告](../../plan/archive/remediation-p11-p12/report.md)、冻结配置/原始逐轮结果/汇总同目录；公开合同见 [恢复与尾部](../research-state.md#p11p12-提交通知与恢复承诺2026-12-11)，长期决策 D-049。全部原始审查/测试/备份/含CSV正文的check日志仅留 `/home/sanmu/.codex/experiments/aika-p11-p12-20261211T095626Z`。schema v3/runner v2/codec v1、HTTP路由与状态枚举保持；回退仍用独立目录，不覆盖新增成果。
- 未执行：真实模型/embedding/PostgreSQL/Neo4j、生产服务启动/部署或全量pytest。浏览器/本机HTTP及假模型不替代真实集成或投研质量验收。

## 2026-12-09 改进执行 p9/p10 完成：SSE 调度与一致快照

- 模式：Strict（SSE 并发、来源脱敏及未知提交前缀涉及核心一致性；独立审查与非覆盖恢复）。保留用户既有修改及历史结果，未提交推送。
- p9：专用 2 线程/4 物理队列项/8 连接，每连接 1 capture；1 秒心跳、100ms 补读、30 秒等待，建连过载 503/Retry-After。capture/投影/JSON 编码及订阅前置读取在线程运行；取消只注销等待，线程真实退出才归还容量。响应 finally 清租约，shutdown/submit 同锁，排空后关闭来源服务。原锁/提交保持。
- p10：原会话锁内捕获独立 JSON 与深复制的健康/unknown 确认前缀，锁外恢复视图和对象核验不回读新 task/get。增量仅公开投影新增事件；完整依赖/历史仍参与实时来源核验，无新增事件的来源变化、隐藏状态新提交及终态保留安全完整快照。schema v3/runner v2/codec v1、公开字段/游标/GET 不执行/来源政策保持，完整 OpenAPI 27 path/35 method-path 一致；不含 p11 通知/MVCC/提交合并。
- 两阶段各 8 预热+24 正式短轮，共64轮全部排空、运行错误0；原 P3 前8片/14字、20/s与5/s各B/C三对交替、250ms sink、50ms诊断心跳、真实fsync与180/422秒上限保持，正式轮无并行测试。p9 C调度p95约0.90→0.016～0.022秒，但保存拖尾增加0.9～1.0秒，不评整体提速。p10同期C拖尾中位20/s 6.084→1.713秒、5/s 4.130→0.657秒；投影约0.61→0.07秒，SSE锁持有总时长中位0.435→0.055/0.318→0.095秒。capture仍可能更慢、锁/GIL成本仍在；短样本不代完整1811片验收。实际提交批次数随调度变化，仍每提交5 verify/4 fsync，不能把整轮计数下降解释成降低核验。
- 探针：p9/p10 capture/投影各阻塞约2.25秒，均收到2次SSE心跳及健康响应；各120次断开重连运行≤2、排队≤4，释放后任务/连接归零；固定夹具RSS首尾增加约0.29/0.30MiB（含探针开销），仅证明固定数据规模下的资源有界。2MiB孤立结果确认在工作线程空闲时释放；慢view/verify/send期间N+1可提交，N的revision/seq和确认前缀不混合、不重复追加。
- 验证：主执行组合81 passed（21.29秒），孤立结果1 passed（0.20秒），扩展API/来源/生命周期/子进程边界162 passed（183.93秒）；集合可重叠，不相加。独立来源脱敏600组、增量/完整投影等价2422组通过，Strict审查最终无阻断，7业务源码pins保持。默认check退出2，仍因既有6个CSV空白在pytest前阻断；相关非data diff、task-gate、语法/链接检查通过，不改CSV、不冒称默认check通过。
- 保护/恢复：64轮完整research除revision外保持，历史前缀、唯一event_id、attempt/generation、顺序和原对象核对通过；1662个data/fixture/历史文件哈希保持。完整182文件备份、第二副本及新建恢复目录各130 manifest条目只读核验，原件及副本不变。回读不代断电持久性证明。
- 失败保留：独立审查发现的发送失败漏清连接、shutdown提交竞态已修；旧内嵌sink提取断言、两项缺省answer夹具断言、可选数据库导入guard拒绝及恢复输出越界guard拒绝均保留原失败日志后修正/重跑。健康统计剔除setup/关闭窗口、跨边界等待单列。报告/配置/trace索引见 [本轮报告](../../plan/archive/remediation-p9-p10/report.md)，完整原始材料与含CSV正文的check日志只留 `/home/sanmu/.codex/experiments/aika-sse-p9-p10-20261209T120531649096Z`；长期决策D-048。
- 未执行：真实模型/embedding/数据库/外网、浏览器、生产服务/部署、完整长重放或全量pytest。仅本机HTTP、离线假服务与隔离文件系统，不代真实来源服务或投研质量验收。付费调用0，未写共享数据库。

## 2026-12-09 改进执行 p7/p8 完成：局部读取复用与错误传播

- 模式：Strict。p7 仅在 Store 单次 commit 锁域内传递原会话、原状态和身份；公开 merge/CAS 重新读取、原/候选独立核验、workspace.verify/来源保护及 fsync 保持。外部配置回调退回完整加载，文件身份/唯一锁域/实际线程检查拒绝重入覆盖和复制 ContextVar 的跨线程使用。无 await、跨线程解锁或可供公开调用者伪造的 verified 参数。
- p7 单点 8 次 event：会话读取/解码32→24，字节223776→167832（减少25%），verify40、提交8、fsync32保持。真实8片B短轮20/s读取27→25、字节47151609→43735461；5/s读取32→29、字节49849034→45067921。每次提交少一次会话读取，仍5次verify/880次对象读取/11231110对象字节/4次fsync；不以少提交或少保存解释收益。
- p7 正式56轮（8预热+24短轮+24完整长轮），保持1811片/2903字符、20/s与5/s各B/C三对、250ms sink、50ms诊断心跳及180/422秒上限；无并行测试，7227.52秒，运行错误0。32预热/短轮均完成；完整24轮8排空/16 unfinished。20/s B基线2/3排空、候选0/3；5/s B两版各3/3，拖尾中位0.515→0.690秒；C全部截尾。没有整体提速结论，SSE拖尾/心跳阻塞未解决。确认保存与dump可见后缀分列，不用回读证明断电持久性。
- p8 区分取消/旧attempt、读取/校验、写入/同步及commit unknown；失败锁存，拒绝迟到片段和后续生成提交/发布，不降级为JSON/查询/缓存输出/生成回退。sink及执行器外部终止均记录本层待提交/拒绝片段和字符，事件缓冲仅成功后移除；存储故障优先于随后取消。未知提交在释放写锁前隔离，同目录包装器共享，回读仅核对可见性，不重放模型/事件/预算或补偿写入；GET/SSE只显示确认前缀和interrupted/unknown，不恢复已脱敏正文。schema v3/runner v2/codec v1、路由与任务状态枚举不变。
- 验证：最终同源码完整fault **129 passed、1093 deselected，299.72秒**，退出0及前后源码身份一致；独立p7审查48 passed，p8相关51 passed及最后7 passed（集合重叠，不合计），最终无阻断。完整directed首轮771 passed/1真实PG skipped/3 failed（700.85秒）：两项12秒进程边界超时、一项文案正则不匹配，最终fault相同场景通过；不冒称完整directed重跑全绿。默认check最终仍退出2，被既有6个CSV尾随空白阻断于pytest前，不改用户CSV、不记通过。
- 保护/恢复：56轮完整研究状态除revision不变，历史前缀、唯一event_id、attempt/generation/revision、预算/receipt/计划/manifest、原对象及SSE顺序/接收前缀核对通过；1619个受保护data/fixture/p1/历史P7～P9文件哈希保持。182文件备份、第二副本和第三恢复目录使用最终代码只读核验通过（各130 manifest条目/121条目content_hash）；原件和副本不变。
- 失败保留：初期锁域夹具字段/owner错误、旧取消异常断言、文案正则、同目录连续注入故障及取消审计错误禁止孤立对象的断言均保留原日志后修正；冷启动5秒用例超时只做额外线程诊断，对应完整directed通过，没有提高原门槛。与测试负载重叠的早期性能轮标为诊断，包含长轮超时/主动中止，不作正式时间证据；正式轮独立重跑。最小冻结目录辅助图诊断plan=None不用于图/性能验收。
- 交付：[p7报告](../../plan/archive/remediation-p7/report.md)、[p8报告](../../plan/archive/remediation-p8/report.md)及各自results；原会话、完整既有diff、独立增量diff和含CSV正文的默认check日志仅留 `/home/sanmu/.codex/experiments/aika-persistence-p7-20261209T054731275265Z`。最终Store SHA-256 `e2e6f4fadb81dd650cb4c37fbd1b448f29e95d48aae4cf5bdf3a914e6217ce73`。长期决策D-047；关闭/回退使用独立恢复目录，不覆盖新增用户成果。
- 未执行：真实模型/embedding/数据库/外网服务、浏览器、生产服务启动/重启/部署或全量pytest。仅本机HTTP、离线假服务与隔离文件系统，不替代真实集成或投研质量验收；后续p9及以后的SSE线程化/通知/合并改进未实施。付费调用0，未写共享数据库，未提交推送。用户既有差异保留。

## 2026-12-09 改进执行 p6 完成：局部状态复用

- 模式：Standard。仅消除 event 阶段判断及 LangGraph _invoke 冻结配置的紧邻重复读取；不新增 runtime 状态缓存、不跨操作复用、不改 Store 权威提交及取消/停机检查。begin_stage 保留；p7 及后续步骤未实施。用户原有差异保留，未提交推送。
- 单点实测：8 次 synthetic event 的 state16→8/get24→16/session decode40→32，require_active8、verify40、commit8、fsync32 均保持；真实 _invoke 装配 state/get/decode 各5→4，图执行替换、无模型调用。前置基线和同一最终源码的对称探针均保留。
- 短重放：原 P3 前8片/14字，20/s、5/s各B/C，8预热+24交替配对轮全部完成；保留原250ms sink、50ms心跳、真实fsync/完整验证/独立生产线程和180/422秒上限。B的20/s每轮少2次、5/s少3次state/get/session decode；对象decode、verify、提交和fsync保持。C整轮计数随capture/原sink提交次数变动，不作单点归因；重放替换_invoke，只证明event路径。
- 未解决拖尾：C保存拖尾中位20/s为4.946→5.842秒、5/s为3.885→3.701秒，范围重叠；候选心跳p95约0.997～1.228秒。Store重复加载/对象校验和SSE竞争仍在，不声称整体提速或完整1811片已排空。
- 验证：17项新增专项通过；完整directed **740 passed、1 skipped**（真实PG opt-in），626.28秒；完整fault **93 passed、1093 deselected**，350.36秒。集合重叠，不合计。覆盖旧attempt、停机/中断、持runtime锁时另一线程提交、有效并发正文不丢、严格CAS及活动检查后新attempt/中断/对象损坏仍拒绝。默认check仍被既有6个CSV尾随空白阻断于pytest前，退出2，不记作通过。
- 保护：当前源码/原差异、182文件完整会话备份及第三恢复副本、P3输入在 `/home/sanmu/.codex/experiments/aika-persistence-p6-20261209T025923180691Z`；两个副本Store读取及工作区核验通过（各130 manifest条目/121条目content_hash）。32轮正文/历史/预算/计划/manifest/对象/SSE顺序、唯一event_id与attempt/revision及状态除revision外不变核对通过，86正文SSE事件完成时序关联。1619受保护data/冻结fixture/p1及历史P7～P9文件哈希、最终源码/输入/历史pins保持。
- 失败如实保留：首轮相关模块35 passed/5 failed，为新增测试误认已有事件为空，改为前缀/新增正文核对后专项通过，业务不因此扩改；新摘要CSV默认CRLF触发自检，仅仓库新导出转LF，原始产物及旧数据不改，转换哈希单列。新增文件语法/JSON/空白、相关diff与文档链接检查通过。
- 交付：[报告及复现](../../plan/archive/remediation-p6/report.md)、配置/计数/哈希与trace索引在同目录results；原会话、完整diff及含CSV原文的默认check日志只留本机。配置SHA-256 `0e1fe4fcda6927ce81126732b77c1ec6548d08cfbb72cf480c0a74e899d28ce7`。无公开接口、schema、功能状态或长期架构决策变化，features/DECISIONS不改。
- 未执行：真实模型/embedding/数据库/外网、浏览器、生产服务、完整长重放或全量pytest；离线假服务与SnapshotSources不替代真实集成或当前来源有效性验证。付费及外部调用0，未写共享数据库。

## 2026-12-09 改进执行 p4+p5 完成：覆盖优先选证与安全发布

- 模式：Strict（最终上下文、发布合同与持久状态一致性；独立审查及隔离恢复验证）。目标内实现 p4，按用户确认扩展 p5；p6～后续性能步骤未实施。保留全部原工作树差异，不调用付费服务、不写共享数据库、不提交推送。
- 选证：统一公司、风险、比较、研发支持映射，复用原 requested_cells/supports_cell；接受且无拒绝/冲突、来源有效才可支持，UID 去重先于容量截断，多 ID 不联合供证。保留真实初选/排序，贪心及整组替换保护已有唯一支持，组合修复上限 10,000 状态；耗尽记 selection_omitted，不声称已证明预算不足。
- 预算：共用完整生成请求构造/计数，保留输出预留和余量；只复用已有单源 verified 且重新通过 cell/数值/语义检查的摘要，不裁切原文、不新增模型/检索/额度。summarize 冻结材料、日期及传输摘要；实际调用重读来源、硬计数和核对摘要。真实装配超限记录 card/context gap；空选证但已有合格材料时先提交审计再停止，不返回“知识库没有证据”。
- 发布：research_publication 共享判定 finalize/publish/ResearchState/Store，区分执行状态、报告 outcome、事实核验和独立答案覆盖。全研究项 completed 的真实受限 partial 可以发布，不伪造 blocked；complete 需最终选证/合格可见上下文/答案全部覆盖且无开放 gap。Store 重算实际答案覆盖和核验，拒绝伪造/漏挂 gap、错 owner/generation、孤立或拒绝来源观察、坏引用/来源及无实质安全答案。
- 兼容：schema v3/runner v2/codec v1、已有成果类型与 HTTP 路由保持。新任务冻结 final_selection_version=1、publication_contract_version=1，依赖 selection_audit_version=1，指纹禁止删除/降级；旧 p3 任务不升级/补造合同，领取 attempt 前拒绝不兼容续跑，读取/导出保持。无审计的 legacy 路径保留。边界及默认值见 [当前合同](../research-selection-audit.md#p4-最终选证与-p5-发布合同2026-12-09)、D-046。
- 质量：修复 demo 公司研究/比较模板，正文提供按公司归属的原文事实和引用，不再只列证据附录或泛化风险栏目；真实研究的摘录回退仍不算完整作答。缺少公司仅作为明确资料不足说明时不当成正面断言（词表别名仍受约束）。原 p0、三公司、比较和研发夹具、数据、评分与哈希未改。
- 验证：完整 directed 集合 723 passed、1 skipped（真实 PostgreSQL opt-in），562.25 秒；串行完整 fault 93 passed/1076 deselected，314.99 秒，含新增发布对象写失败/替换失败/替换后提交不确定三项。上述集合重叠，不合计为独立用例。directed 后仅补空选证收口及其 legacy 版本限制；该路径与公司 gap 针对性 2 passed，最终当前源码质量/恢复专项 82 passed（138.35 秒），运行前后 15 项 pins 一致，覆盖新增反例、全部阶段恢复、旧来源兼容、原 demo/运行期回归、原 p0 三公司重复评分及流式失败后显式继续。默认 check 退出 2，被既有 data CSV trailing whitespace 阻断于 pytest 前；不记作通过，未改用户 CSV。
- 独立审查最终无剩余阻断：当前 15 项源码哈希一致，独立纯选证 30 passed（0.22 秒）；此前 200 组确定性随机支持映射及阶段/状态/上下文 86 项检查另作辅助，不与最终数量相加。已修复审查发现的贪心新支持丢失、搜索同分不稳定、答案标签/附录假覆盖、研发精确叙述误判、缺口邻句掩盖断言、公司别名、孤立上下文观察、伪造/漏挂 gap、恢复传输/日期及不可装配未留 gap 等问题。
- 保护/恢复：基线、完整既有 diff、源码、日志和 pins 在 `/tmp/aika-p4-p5-20261208T141506Z`。隔离完整 synthetic 会话复制到 backup 和第三恢复目录，45 文件/43 manifest 条目、引用与合同逐字节/哈希/账本核验通过，原件及两个副本不变；不覆盖真实会话。1,633 个既有 data/历史实验/冻结 fixture 文件哈希保持，未新增 data 文件。rollback-check.json 保存范围；临时目录可能被清理。
- 失败如实保留：早期序列化/测试接口/冻结版本夹具及 demo 仅附录导致无安全答案等失败修复后复测；一轮 directed 为 719 passed/3 failed/1 skipped（两项 demo 行为、一项并行 fsync 下 5 秒等待超时），修复 demo、单独核对超时后串行重跑通过，不提高原测试等待门槛。早期 p0 新增年份说明触发无引用数字，已修正说明呈现并保持精确 cell/时期在 gap；传输恢复摘要问题亦已修复。原始默认 check 日志含 CSV 正文，仅留本机，不上传。
- 当前源码：runtime SHA-256 `47e105f76236d2cd18351a66dacf1f9335c7d8f2e081051230f8484d01158d01`，选证器 `44a29b0c51c4ac6eb12b40497cdc4b9c97fcf43887e6f9069c4981520df70c8a`，发布合同 `e3e52c68f9b64fa6d4b525eb69a2dac7d2ba611fa9ca657e0d2456682c3c1299`。当前测试入口纳入默认 directed/offline，发布 I/O 三项同时标为 fault。task-gate、相关 diff 空白、shell/源码语法及新增文档链接检查通过。
- 未执行：真实模型/embedding/PostgreSQL/Neo4j、浏览器、生产部署/服务重启、长时性能对照或全量 pytest；离线假服务不替代真实集成/投研质量或提速证明。未提交推送。

## 2026-12-08 改进执行 p3 完成：阶段审计持久化与按需查询

- 模式：Strict（阶段提交、恢复及发布前检查）。使用现有 note/coverage、schema v3/runner v2/codec v1；新任务冻结 `selection_audit_version=1`，不新增顶层状态字段或成果枚举。入口及兼容说明见[审计合同](../research-selection-audit.md#p3-运行边界与持久化)。p4选证优化、p5 complete/partial语义与后续性能步骤未实施。
- 接入 review、final selection 和最终请求装配；审核前冻结主 owner 要求及输入revision，supplement不增加要求；保存初选/截断及既有补选的真实连续集合。对象先写，review/selection随检查点原子引用，context先提交再允许物理模型调用；不在answer_delta重复写全文。
- 严格解析实际对象/哈希/已有UID/原文摘要及逐字段投影；绑定证据、摘要核验、gap、前序审计、独立答案核验和最终报告正式依赖。校验要求/owner/cutoff、精确阶段链、继承观察、attempt/generation及最终答案摘要。坏引用、缺对象、坏哈希、越界/失效来源、写入与提交不确定均拒绝推进或发布；控制异常不走模型降级。
- 实际材料分original/verified_summary/identity_only/missing，内联原文去重后仍可识别；仅血缘不贡献事实。单源摘要丢支持、上下文超限形成cell与成果可定位gap，多源摘要无法逐原文归属时保守标identity_only；无模型请求显式no_model_request、context=None，不把装配完成当物理请求成功。
- 内部 `query_selection_audits` + 既有artifact GET只读核验/脱敏，无新HTTP路由或前端改动。普通SSE/snapshot只投影manifest，不解析审计正文；仍读取字节核验SHA-256，未减少完整性保护或声称消除此类磁盘I/O。旧任务缺标记legacy/unknown不补造；新合同来源失效预检拒绝并保留原状态，旧合同原失效恢复另有兼容用例。
- 验证：定向197 passed（131.78秒，directed-v6.log）；安全回归216 passed（29.91秒，safety-v2.log）；最终p3专项30 passed（8.12秒，new-tests-final.log）；完整fault 90 passed/1022 deselected（290.35秒，fault-v1.log）。集合有重叠，不相加当独立用例总数。新增专项纳入默认directed_tests及offline分类；task-gate、相关diff空白和bash -n通过。
- 独立审查最终无阻断：独立29项专项及最终新增多源摘要用例1项通过。适配器最终SHA-256 `53f58b57eaf79363fd5048b66c0cc1f07fad8dc81c4b8f352206ad411936cb7d`，专项测试 `99dde0fce66bfdc0c53ea58814034f8f76e239f65a433d86457ebdca01bb6141`。审查发现的冻结时机、隐藏元数据、gap闭包、跨候选投影、链混接、要求删减、失效依赖及核验generation关联已修正并覆盖反例。
- 成本单独记录：最终源码单次synthetic诊断（非对照/性能基准，真实外部调用0）review/selection/context分别1对象、7026/16779/21212 canonical字节，boundary约32.77/49.84/105.43ms；前两者另有整阶段checkpoint提交33.32/40.93ms，context boundary内含提交43.76ms。input_freeze/build/write/resolve与失败数见runtime metadata及 `cost-summary-final.json`，不把整阶段提交算纯审计独占成本，不据此声称整体提速。
- 保护/回滚：原工作树diff、源码与清单在 `/tmp/aika-remediation-p3-20261208T132731Z`；159个data/历史文件哈希保持。完整会话普通复制到备份及第三目录，182文件/176对象/1图检查点只读核验通过，原目录/备份/恢复目录字节均不变；`rollback-check.json`保存摘要。未覆盖任何已有会话或历史实验。
- 默认 `init.sh check` 退出2：仍被既有data CSV trailing whitespace阻断于pytest之前，未算通过，原始 `default-check.log` 含CSV正文只保留本机。初期supplement重复cell、tuple哈希、恢复暂存对象未落盘、测试构造参数及历史坏草稿检查顺序等失败已修复；实施中追问失败和全部早期失败日志仍保留，不隐藏失败。独立定向/故障结果不能冒称默认check通过。
- 未调用真实模型/embedding/数据库/外网，未跑全量pytest、浏览器、长时性能或真实服务/部署验收，未启动/重启现有服务，未提交推送。p3仅本地假服务和隔离文件系统验收；后续真实集成需另行授权。长期决策D-045，features记录本轮离线边界。

## 2026-12-08 改进执行 p2 完成：覆盖与证据审计合同（未接入运行器）

- 模式：Standard。新增 `aika/research_selection_audit.py`，合同及调用说明见[research-selection-audit.md](../research-selection-audit.md)。仅合同/构造与校验/synthetic用例；不采集真实阶段、不写会话/工作区，不改选择策略、发布、SSE、ResearchState或公开API，p3～后续步骤未实施。
- 复用requested_cells/supports_cell，冻结完整要求、owner、plan revision、cutoff、问题摘要与规则版本/源码依赖/实际加载词表身份；未观察None和已观察为空分开，原始保存/审核接受/拒绝冲突/初选/最终卡片/可用上下文分开，degraded不等于拒绝。UID只接收已有身份，多个ID不能借主卡联合覆盖。
- 严格v1结构/原因码/引用及阶段链校验；判定绑定证据身份、cell、cutoff和字段投影摘要/对象定位，相同输入结果矛盾拒绝，投影变化保留字段差异。缺审核解释保持unknown，legacy未知不补造；容量与来源/选证遗漏/摘要支持丢失分别要求对应观察依据。选证覆盖与独立答案核验分开，定位字段不能当事实支持。
- 验证：新合同34项+既有研究计划/比较证据52项，共86 passed（11.38秒，`/tmp/aika-p2-final-acceptance-v2.log`）。涵盖拒绝/冲突/degraded、缺风险、同名不同年度/截止日、多ID主卡/同UID候选别名、输入投影变化、选证遗漏/等价替换、预算/来源/摘要、未知历史、JSON/规则版本/注册表/坏引用及不可变要求；新模块无生产调用入口。新用例加入init.sh directed_tests，脚本bash -n通过。
- 默认 `init.sh check` 退出2，仍被既有data/verified等CSV trailing whitespace阻断，未进入pytest，不记作通过；日志 `/tmp/aika-p2-check.log`。本轮初期夹具断言及Pydantic严格tuple JSON校验问题修正后重跑；失败及最终日志、初始HEAD/完整既有diff/保护哈希均保留于 `/tmp/aika-remediation-p2-20261208T124829Z`，不上传含CSV原文的日志。
- 自检：既有业务代码、data、p1及P7～P9保护文件字节无漂移；只追加对应交接/进度/D-044，未覆盖用户原改动。新合同的对象hash/已有UID/来源状态和核验引用由调用方提供，格式正确不证明真实存在/有效；p3必须解析验证。付费/外部服务调用0，未跑长时性能/全量回归/浏览器/真实服务，未提交推送；features不改，尚无生产审计功能完成声明。

## 2026-12-08 p1 Git交付

- 模式：Standard（仅Git交付与范围核对，不重跑实验、不修改业务/数据）。用户授权只提交本轮p1及必要依赖；纳入p1工具/摘要证据、P9冻结阈值config，以及交接/进度的对应新增条目。
- `data/` CSV及JSONL、既有业务/前端和其余历史文档差异保留在本地，未纳入本次提交；本机完整会话备份、原始运行目录与会话正文不上传；两份含CSV原文的check压缩日志也保留本机，Git发布验证摘要及原哈希，见p1/GIT-PUBLICATION.md。
- 验证沿用p1的78项状态/工作区测试、12项防护测试和15轮（含idle）正确性/历史哈希核对；默认check退出2的既有data空白阻断如实保留。提交前另核对暂存范围、空白及发布摘要哈希。

## 2026-12-08 改进执行 p1 完成：隔离副本与未优化实现基线

- 模式：Explore（仅新增离线驱动、备份及基线；业务实现不改）。[报告及复现入口](../../plan/archive/remediation-p1/report.md)配套README、新config/哈希、summary、诊断及trace索引；改进p1与历史性能P1～P9分别标识，后续p2～p16未实施。
- 当前HEAD `e79bd08484c3e03675fb3532e1701ee096ee741f`；新执行根 `/home/sanmu/.codex/experiments/aika-persistence-p1-20261208T041904539568Z`，正式轮 `p1-1796703648828909289`。完整会话/工作区普通复制、不同inode、全部字节回读及新目录读取/引用闭包通过；backup/只读保留，restore-check/为恢复验证副本。当前未提交差异、源码快照、输入/备份/历史全量清单均保留。config SHA-256 `014259d560073b743ac68473463e8bde6f3819bd7630b91e1f911eb26898c5ed`。
- 原P3实际1811片/2903字，seed1383事件/130 manifest/176引用对象；4636字核查报告单独哈希。性能只比较seed后的新增正文；synthetic新任务与历史缺陷独立副本分目录/清单封存，未向历史任务补造审计、未发布或升级合同。
- 新驱动固定实际源码及驱动pins，不关闭哈希检查、不改旧脚本。20/s、5/s各BC/CB/BC，共12正式轮，另4轮8片预热、6轮保护探针和3轮60秒idle；180/422秒上限、warm-cache、250ms原sink、完整校验/真实fsync和50ms心跳保持，计时包装及调用计数两组一致，所有业务优化开关关闭，D不运行。
- 基线结果：20/s六轮及5/s三轮C均unfinished，共9截尾；5/s三轮B全量2903字，生产362.034/362.004/362.007秒，保存拖尾0.835/0.866/1.398秒。正式C仅前缀通过，不当完整交付；C/B四项完整时间比较均not_evaluable，不以截尾下界代入完整中位。20/s C心跳p95约980～993ms，5/s C约1124～1139ms，保留同期锁/保存/SSE原始证据；不把跨历史阶段差异归因为优化。
- 验证：15轮（含idle）原始数据/正文/历史预算计划与对象/seq/event_id/revision及1597条新增正文SSE分段关联核对通过；备份/恢复/引用闭包与P1～P9原件/全部历史产物初末哈希保持。状态/工作区78 passed（4.88秒）；12项防护/信号/哈希/缺失fixture反例、预热及截尾探针通过。默认check退出2，既有data空白阻断于pytest之前，完整压缩日志见报告results/validation/，不记作通过。
- 失败保留：首次prepare误读不存在的tests/__init__.py；第一版计数器普通Lock存在SIGTERM重入风险，自检后对自身编排进程SIGINT受控中止，完整已完成轮与中止轮保留在旧新建根，不混入权威基线。新根采用RLock且受控信号测试通过，整套重新采集；不是隐去失败或拼接版本。
- 正式轮模型/embedding/数据库/外网调用及尝试0，仅本轮独占localhost SSE；负向自测故意拒绝单列。进程guard不是OS沙箱，来源有效性仅冻结fixture假设；未做真实服务/浏览器/部署验收，未启动或重启现有服务、未提交推送。features/DECISIONS不改。

## 2026-12-08 改进方案执行步骤完成（待执行）

- 模式：Explore（仅编写操作文档，不实施优化）。新增[分步执行文档](../../plan/archive/long-time-research/持久化性能与研究正确性改进执行步骤.md)，p1～p16均按“操作细节/验收成果”展开；原设计及实验操作方案增加入口，后续编号与历史P1～P10分别标识。
- 顺序：固定隔离/新驱动基线→覆盖审计/阶段持久化/覆盖优先选证→partial合同→局部状态复用/Store锁域复用/异常分类→SSE线程化/独立快照/版本通知→尾部与generation恢复→独立合并实验→逐项及组合复测→Strict审查/兼容/回滚交接→新授权下真实链路。核心改动每步完成必要审查才前进，不推迟到最后才审。
- 明确旧性能脚本绑定业务pins，需新驱动冻结新代码身份而非关哈希防护；原P3输入及原件不变，新合同正确性用独立synthetic夹具。保留先保存后发送、来源核验、真实fsync与预算/attempt隔离，未完成不当完整中位；新真实调用预算仍0、未授权未运行。
- 验证：16步连续编号且各有一组操作细节/验收成果，文档链接/空白/围栏检查通过；业务/前端及P7～P9证据逐项哈希保持。默认check退出2，既有data空白阻断于pytest之前，日志 `/tmp/aika-optimization-steps-check.log`；未运行实现测试/新实验/真实服务，未提交推送，features/DECISIONS不改。

## 2026-12-08 持久化性能与研究正确性改进设计完成（待实施）

- 2026-12-08补充：改进方案新增“1.1组合优化清单”，明确状态读取优化不是只复用一次变量；按I3→I4/I5→I6分步减少重复读取、SSE同步投影/锁内工作，再单独验证片段合并。每项给出保护要求及复测指标，组合后再比较整体拖尾，不承诺单点优化消除约7分钟后端保存拖尾。均待实施，未新增业务/性能/真实调用。 文档空白/链接自检通过；默认check仍因既有data空白退出2、未进入pytest，日志 `/tmp/aika-combined-check.log`。

- 模式：Explore（仅设计和代码路径核对；未来Store/恢复/事件/发布变更按Strict实施）。新增[改进方案](../../plan/archive/long-time-research/持久化性能与研究正确性改进方案.md)，原[实验操作方案](../../plan/archive/long-time-research/恢复与持久化性能验证操作方案.md)只增入口链接，P1～P10记录及未授权状态保持。
- 设计：稳定覆盖单元→候选/审核接受→初选与替换→最终支持→实际上下文→答案/gap审计，使用阶段note对象和正式依赖闭包，不在每个delta写全量追踪；覆盖优先且卡片/token有界，已有合格证据先补选，不将容量问题写成来源未披露。
- 正确性：执行status、报告outcome、答案verification分离；统一finalize/publish/state合同，允许全部研究项completed但报告存在可追溯最终缺口的安全partial，拒绝无gap/坏引用/未核验结果。新任务合同版本显式冻结，不伪造旧审计或自动重发历史任务。
- 性能与恢复：先require_active返回值局部复用，后Store锁域验证上下文；不缓存跨请求来源/对象完整性。SSE受控工作线程→一致独立快照→锁外投影，成功提交后版本通知、超时补读与独立心跳，明确丢通知/慢提交/慢send和在途任务上限；保留真实fsync和来源脱敏。只承诺已提交阶段/正文，未提交尾部计量，generation替换避免拼接旧草稿；D最后单独复测。
- 实施与验收：I1～I7分增量，附证据/覆盖/partial/取消与损坏/通知竞态/故障与回滚矩阵；同P3输入、P9门槛和保护上限复测，完整正确性先于速度评可用。真实模型/embedding/部署仍须新预算授权，未继承历史额度。
- 本轮验证：新方案链接/空白/围栏与合同关键项自检通过，业务代码/前端及P7～P9产物逐项哈希无变化；没有运行实现测试、新性能实验或真实服务。默认check退出2，既有data空白阻断于pytest之前，日志 `/tmp/aika-remediation-design-check.log`。未提交推送，features/DECISIONS不改；方案待实现，不将设计写成功能完成。

## 2026-12-08 性能验证 P10 状态收尾

- 模式：Explore（仅更新授权边界和后续真实验证安排，不执行真实实验）。
- 当前结论：**真实全链路待验证；未授权、未运行**。P1～P9离线交付保持；真实模型/embedding调用与费用授权为0，不继承P12等历史额度。没有启动/重启现有服务、开启恢复、重提原任务或创建新研究任务。
- 待执行条件及采集要求已补入[操作方案p10](../../plan/archive/long-time-research/恢复与持久化性能验证操作方案.md#p10按需安排真实链路确认)：先明确真实验证问题并取得独立预算，冻结专用会话目录/独占端口与全客户端请求前持久预占硬上限，再运行一次新任务；实际HTTP/浏览器及可选代理分段采样、跨进程/浏览器配对时钟校准误差、正文哈希与恢复/重放正确性另行验收。部署恢复开关及中止/恢复实验不因性能预算自动获授权。
- 无真实分段耗时、浏览器/代理对比或优化前后实测结果，不用模拟补齐；核心持久化/恢复语义若后续修改须Strict独立审查和回滚。未改业务、数据库或原数据，未提交/推送，features/DECISIONS不变。
- 文档验证：方案链接/空白与交接diff检查通过，P7～P9既有产物哈希逐项保持；文档变更未运行专项业务测试。默认check退出2，仍被既有data空白问题阻断于pytest之前，日志 `/tmp/aika-p10-doc-check.log`，未将其算作通过。

## 2026-12-08 性能验证 P9 完成

- 模式：Explore（仅归纳P1～P8既有证据，不新跑端到端或修改业务实现）。唯一P9报告：[report.md](../../plan/archive/perf-p9/report.md)，配套冻结config/config.sha256、45实际轮次summary.csv、trace.json与conclude.py；validation.log记录检查。诊断线在P9归纳前冻结，明确非历史实验前预注册、非SLA。
- 门槛：排空>2秒明显/>10秒优先；C/B完整排空或消费中位同时+20%/+1秒；D/C完整排空中位同时−30%/−1秒且全量正确；心跳p95>100ms。未完成只保留下界，不代入完整中位。6项C/B或D/C时间比较均not_evaluable；完整三次范围缺失，待更多复测。重叠判断方法事前写config，不根据结果改线。
- 四问结论：受测保存链路存在消费瓶颈，主20/s B到180秒仍未排空、生产实际约90.5秒，拖尾下界约89.5秒触发优先；最少计时B也未完成。主要成本含decode/事件索引/全工作区校验，非仅fsync。同期SSE锁等待/同窗口保存进度与约秒级心跳支持放大竞争，但完整20%时间门槛未证。D20/s有前缀进度收益、5/s无稳定收益，完整30%+1秒及全量正确性未证，不能评上线可用。
- 报告逐组列正式三次实际生产、排空/下界、心跳及范围；区分原2903字符与核查4636字符、A内存/B无客户端/C-D前缀，保留P8静态重连、SIGKILL未提交65字丢失和独立partial发布冲突边界。trace索引保留原trace哈希、截尾、失败及指标缺失；不把本机HTTP/离线结果当真实全链路验收。
- 建议：优先减少同revision重复状态读取、SSE同步投影与锁内工作，再单独验证有界批量；缩小工作区校验列较高风险。各建议分别定义来源有效性、先保存后发送、attempt/revision/账本/checkpoint恢复与游标重放保护，不减fsync或校验换速度。真正改核心持久化/恢复转Strict、独立审查及新目录回滚；真实模型/部署另列预算授权，不继承历史额度。
- 验证：P1原件/业务pins及P7/P8产物哈希保持；45原始trace当前存在（不代表每项细分指标已采集），36正式轮筛选与6项截尾判断核对通过；5项阈值边界/双条件/正确性/重叠/截尾单元测试通过，语法/新文件空白/链接自检通过。默认check退出2，既有data空白使其未进入pytest，原始日志路径及哈希保留。无新增模型/embedding/数据库/外网调用，未全量pytest/前端/真实服务，未提交推送；features/DECISIONS不改，P10未执行。

## 2026-12-08 性能验证 P8 完成

- 模式：Explore（历史正确性只读核对、独立D副本真实HTTP重连/中止边界、partial发布当前代码复现；不改业务实现）。[报告与脚本](../../plan/archive/perf-p8/README.md)，results/含60轮correctness.csv、两段实际SSE事件、SIGKILL观察、当前代码异常链及初末pins；最终副本 `/tmp/aika-p8-1796696187831176923`，临时文件可能清理。
- 正确性：P4/P5/P6权威及权威短探针共60轮逐项核对历史1383前缀、预算/计划/manifest及对象字节、连续seq/唯一event_id/新增revision与base_revision、持久正文与answer后缀、客户端逐事件分段内容。A只核对原记录内存哈希；B无客户端。完成短输入C/D三方哈希相等；正式C/D均只前缀验收，不评为完整交付可用；未用final补正文。2903字符原始流与4636字符核查报告分别哈希，不混淆。
- 重连：P6 `02-20-D-1`完整独立副本，after_seq1383收到3事件后关闭HTTP，再从1386重连，首条1387至1713，共330新增事件/1424正文字符与磁盘哈希一致；GET前后全目录字节不变、执行哨兵0。仅静态已保存前缀、生产SSE生成器的最小HTTP装配，无并发生产/完整lifespan/浏览器验收。
- 中止：新P3副本原run_stream+D适配器+原sink/runtime/store/fsync，64原片段/99字符；消费者在第十个D输出后非空sink缓冲处受控暂停，生产线程独立完成，再SIGKILL。重新读取保留34字符前缀、丢失65字符未提交尾部（2已进sink、63尚未接受），原状态仍running；不称完整恢复，也非随机mid-write故障或性能测量。
- 发布独立结论：原final_result4636字符调用真实publish，comparison outcome=partial但无未完成计划项，触发 `Partial outcome requires blocked items with explicit gaps`，外层ResearchPersistenceError。明确为“离线复现当前代码缺陷”，非历史现场堆栈；会话权威字节及原对象不变，新增2个未引用graph对象保留，不修复/屏蔽。
- 验证：独立verify通过重连内容/revision、磁盘前缀/尾部、不变量及发布异常；协议/状态/运行器67 passed（40.38s）。默认check退出2，既有data空白阻断于pytest之前，完整压缩日志保留。首次断言只检查包装异常外层而失败，修正核对异常链后重跑；失败及中间成功轮独立目录/摘要保留，最终数字只用权威轮。
- 安全：P1原件/业务pins初末保持，P7脚本/产物哈希无漂移；历史及本轮guard外部尝试0，新增模型/embedding/数据库/外网调用0，仅独占localhost SSE，进程防护非OS沙箱。未改用户数据或P1～P7结果，未全量pytest/前端/真实服务，未提交或推送，features/DECISIONS不变；P9待执行。

## 2026-12-08 性能验证 P7 完成

- 模式：Explore（只读历史成本归因、固定样本微观探针与 synthetic 单变量规模夹具；业务代码不改）。报告与复现脚本：[plan/perf-p7](../../plan/archive/perf-p7/README.md)，原始样本、成本/计数 CSV、哈希和验证日志在其 results/；最终临时夹具 `/tmp/aika-p7-20261208-b`，可能被清理。
- 历史证据：P4 六个 full B、P5 十二个 B/C、P6 十二个 C/D；逐轮 exclusive 排名附 B trace 行号或 P6 costs 下标/span_id。B（20/s）细分中位 decode 109.834秒、事件索引21.599秒；P6 C/D主要为runtime.state、workspace.verify、提交残余，非纯CPU。B有实读字节/对象次数；P5/P6未采完整读取计数，保留未知，P6仅另列已完成verify×176对象/2,246,222字节的推导下界，不当实测总量。锁等待/多线程/父span重叠不相加为墙钟。
- 固定样本：1383事件/130 manifest/176引用对象，操作预热1次后各测10次；decode中位16.796ms、model_validate0.694ms、verify24.342ms、atomic_write12.771ms。真实atomic_write只写临时目录，保持3次目录+1次文件fsync、回读比较及replace。计数另做不计时调用；微观数字不替代B/C端到端。
- 规模：没有可用的完整早期阶段会话快照，采用明确synthetic增量夹具，无manifest缩减/对象删除。对象组固定1383事件，引用对象176/306/566、verify中位23.876/29.518/39.230ms；事件组固定176引用对象，事件1383/2766/5532、decode14.534/19.231/31.164ms，verify约24ms持平。各组compact序列化一致，不能与真实pretty JSON直接比较；对象组共同目录保留566物理文件，结论仅针对引用规模。精确新增项/事件规则及哈希保留，synthetic不外推真实阶段或生产上限。
- 验证：290样本/29操作、七组合法状态及对象闭包、单变量条件、30历史轮次manifest与176对象哈希通过；原件/业务pins/P2/P3/P5/P6脚本与seed初末一致。定向workspace/state为78 passed（5.43s）；默认check退出2，既有data空白错误使其未进入pytest，完整压缩日志保留。首次副本目录继承只读权限而失败，仅调整新副本目录权限后在新目录完整重跑，失败日志不计最终样本。
- 边界：未测冷缓存、慢磁盘、跨文件系统、新父目录同步、断电持久性及生产/浏览器/真实外部服务；无模型、embedding、数据库、外部网络调用，进程guard非OS沙箱。本轮没有重跑完整B/C或改变P6 unfinished结论，没有生产优化或partial发布冲突修复；未全量pytest/前端、提交或推送。features/DECISIONS不改；P8待执行。

## 2026-12-07 性能验证 P6 完成

- 模式：Explore（同期C/D，D仅实验生产端64字符/100毫秒独立定时合并；业务代码不改）。权威目录 `/tmp/aika-stream-perf-yUs0ZU/runs/p6-1796654032021458733/`：summary.csv、配对表、fragment-mapping/fragment-latencies、event-latencies、selected-costs、report.md、verification及每轮原始证据。根p6-config.json冻结哈希；复现入口p6.py+p6_adapter.py，分析analyze_p6.py+p6_analysis_extra.py，报告report_p6.py。临时目录可能清理，先核验。
- 配置：P3完整新副本、1811原始片段/2903字、绝对生产计划，warm-cache不清缓存；原run_stream/250ms sink/runtime/完整状态与工作区校验/真实fsync/实际HTTP SSE不变，历史1383先追平。原始片段→合并事件→提交seq→HTTP完整片段接收以累计字符区间关联，业务事件载荷不加字段。队列事件与原始片段权重分别计数，适配器缓冲另列。
- 执行：20/s、5/s各C/D、D/C、C/D，共12正式轮次。全部按180/422秒unfinished，未延长保护上限；保存/接收前缀、剩余原始片段、排空下界保留。没有完整保存排空、完整HTTP尾延迟或正式全部接收文本哈希；生产端完整输出哈希不能替代接收验收。只终止本轮临时进程，副本仍running，无completed发布。
- 20/s：D输出696/696/698事件，较1811减少约61.6%；同180秒窗口保存正文配对增量中位+860字（+849～+862），原始处理/正文约2.5倍。共同原始片段前缀338～343片，p95中位C154.165秒、D48.045秒，配对差中位−105.599秒；仅同前缀、非全量p95。首次正文接收配对差中位+0.091804秒（+0.061972～+0.114913）。仍unfinished，不宣称全量完成提速。
- 5/s：D三次仍1811事件，没有合并；同422秒窗口保存字数配对差−15/−28/+52，中位−15；共同前缀p95差+8.980/+10.610/−20.383秒，不能宣称稳定吞吐改善。首次正文接收配对差中位+0.144005秒（+0.100746～+0.170859）。
- 等待：D按原始片段等权的主动等待p50约59毫秒（20/s）/104毫秒（5/s），逐轮p95约109/119毫秒。100毫秒是触发目标，实际最大等待约162毫秒，超调最高约62毫秒，如实保留；不声称硬实时上限。独立Condition线程触发，不依赖下一片段或SSE事件循环；尾部立即刷新，错误传递并join线程。
- 成本：20/s每已出队原始片段require_active中位约2.968→1.140、workspace.verify约2.420→0.930、fsync约1.936→0.744；提交数/片段同降约六成。同180秒绝对正文提交仍约165次，D用相近提交次数承载更多正文，不能声称绝对提交都下降或仅fsync致慢。P2调用图结合本轮选定inclusive/exclusive，状态读取/全对象校验/提交/同步整体密度下降；exclusive只扣选定子调用，非CPU，跨线程不能加成墙钟。5/s没有同类调用密度收益。
- 验证：10项适配器检查通过（含真实无后续片段定时、大小/到期竞争、Unicode/长片段、尾刷、异常和取消）；继承传输解析/心跳及4项负向隔离探针复测通过。冻结HTTP短探针 `p6-probe-1796653873669264219` 两速率C/D四次完整接收+一次超时通过；早期预探针保留。分析新增哈希列时一次语法错误已修正并完整复跑，原始实验不受影响，不将失败算通过。
- 独立核对：21732条原始片段映射、7902条已收到原始片段延迟、3148条已收到新增正文事件延迟通过；加权队列计数、嵌套计时父子/扣除关系、seq连续无重复/无resync、原历史/预算/计划/manifest/引用对象字节均保持。12轮适配器实际完整输出2903字且哈希与P3相同；正式客户端只验证前缀。原件和P1～P5 pins复核通过。
- 边界：允许的网络仅本实验localhost HTTP，无外部HTTP、模型、embedding或数据库调用；进程防护非OS沙箱，依赖导入期本机IPv6探测同P5。50ms心跳、初末/临近截止IPC校准及每秒CPU/RSS/load保留，日志内存缓冲后写出，无逐片段性能日志fsync。默认check在既有用户数据git diff --check空白问题处退出2，未到测试，根p6-check.log保留。未改用户数据/业务代码，未跑全量pytest/前端/真实服务，未提交或推送，features/DECISIONS不改。D仅实验适配，未交付生产优化/恢复语义验收；P7未执行。

## 2026-12-07 性能验证 P5 完成

- 模式：Explore（同期轻量B/C，实际localhost HTTP SSE与同进程Store/原会话锁；业务代码不改）。权威目录 `/tmp/aika-stream-perf-yUs0ZU/runs/p5-1796632584156676017/`：summary.csv、paired-differences/paired-summary、event-latencies.csv、report.md、verification.json及每轮原始证据；根p5-config.json冻结哈希，p5.py/p5_guard.py为执行脚本，analyze_p5.py/report_p5.py为派生工具。临时目录可能清理，先核验。
- 配置：P3完整新副本、1811片/2903字、warm-cache、不清缓存；相同原run_stream/sink/flush/runtime/真实fsync，C独立进程HTTP客户端，和保存线程共享后端进程Store及RLock。C从after_seq=0追平历史1383再启动生产，历史启动成本独立。无完整应用lifespan/扫描/真实外部依赖，无代理/重定向/自动重连；只允许独占127.0.0.1端口。先20/s后5/s，B/C、C/B、B/C；三次60秒无研究/无SSE心跳参照+12正式轮次，共15轮。
- 完成：20/s B/C各三次均180秒unfinished；5/s B三次完整保存，排空0.923026/0.851914/0.902804秒，C三次均422秒unfinished。没有完整C排空差值或完整HTTP尾延迟，不以出队或接收前缀当完成。超时只停各自临时进程，未延长上限；保存/接收前缀、未消费片段、等待下界保留，副本维持running。
- 增量：同窗口（20/s前180秒，5/s到B完成约363秒）C−B保存侧会话锁外层等待中位+8.959420秒/+17.703883秒；保存正文中位少1943/1915字。支持活动SSE放大竞争及降低保存进度，但不能将总损耗仅归因锁或fsync；投影CPU/GIL及处理变慢导致的批次变化也在链路内。P4完整包装仅历史参照，不直接相减；三对仅描述性中位/范围，不称统计显著。
- 延迟：1517条已接收新增正文事件按seq关联持久化、capture、公开投影、yield、ASGI send、HTTP完整解析。capture逐轮p50约0.27～0.30秒，公开投影约0.76～0.81秒；yield→解析逐轮p95约0.5～0.6毫秒，保存→解析逐轮p95约0.89～1.02秒。心跳p95：无负载中位约1.28毫秒，B约11～17毫秒，C约1.08～1.17秒，漏周期及尚未唤醒下界另列；主要可见延迟在服务端，不能解释为真实代理网络或浏览器性能。
- 校准/观测：生产前11次IPC往返，完成轮次结束后再校准，正式截尾轮次截止前约1秒校准后按时停止，clock.json明确after/near_cutoff。记录初末两端RTT误差及偏移变化；不将小于误差的延迟作精确解释。两组相同轻量包装，追踪内存缓冲后写出，无逐片段性能日志fsync；每秒CPU/RSS/load快照保存，残余计时开销未证明为零。
- 验证：冻结脚本权威6轮短探针（`p5-probe-1796632540022810108`）与逐事件核对通过，成功C收齐后显式关闭不等final。分块UTF-8/多行SSE、心跳漏周期、4项网络/目录外写入拒绝探针通过。早期支持脚本异常类型捕获错误及旧探针哈希漂移拒绝均保留，修正后复测，不算正式成功。全部15轮历史/预算/计划/manifest/引用对象字节及保存/接收前缀验证通过，接收seq连续无重复，resync/意外快照/缺号0；正式C仅前缀通过，未宣称全量送达。原件和P1～P4 pins不变，无遗留worker。
- 边界：允许的是本实验localhost HTTP；受保护执行无外部网络、模型、embedding或数据库调用。requests导入期本机IPv6能力探测先于进程防护，与P4一致；防护不是OS沙箱。默认check在既有用户数据的git diff --check空白问题处退出2，未到测试，根p5-check.log保留。未改用户数据，未跑全量pytest/前端/真实服务，未提交/推送，features/DECISIONS不改。P6及性能修复未执行。

## 2026-12-07 性能验证 P4 完成

- 模式：Explore（隔离 A/B 完整墙钟重放与真实文件保存；业务代码不改）。结果：`/tmp/aika-stream-perf-yUs0ZU/runs/p4-1796627038872483337/`，含 summary.csv、report.md、verification.json、每轮原始计数/追踪/批次/保存前缀。驱动 `p4.py`，派生汇总 `finalize_p4.py`，根 p4-config.json 记录哈希。临时目录可能清理，使用前核对。
- 18轮按固定顺序串行：20/s、5/s各组预热1次+正式3次；主负载额外完整/最少计时B各1次。1811原始正文片段/2903字符，每轮新完整P3副本、独立生产线程/无界Queue、warm-cache，无SSE。使用fixture有效180/422秒上限，P1历史配置保持。
- 20/s正式：A三次完整排空，中位0.000160秒（0.000090～0.000238），最大积压均1；B三次180秒unfinished，最大积压中位1007（1004～1008），保存2335/2349/2347字符。未完成轮次不估算完整消费/排空，保留观察下界、尚未消费片段与已保存前缀。
- 5/s正式：A/B均3/3完成；B排空中位1.129593秒（0.667257～33.441848），最大积压3/6/128。末轮波动较大，不能宣称低速稳定无积压；机器前后load平均值保留，无连续CPU/I/O采样，原因未定位。三次重复仅描述中位数/范围，不称统计显著。
- 观测开销：完整/最少计时B都180秒unfinished；完整出队1461、保存2345字符，最少出队1811、保存2894字符，后者出队进度+24.0%、保存字符+23.4%。最少计时仍在生产结束积压828片且末尾9字符未保存，支持当前保存链路整体跟不上20/s；追踪明显影响数值，不能将完整包装结果视作无观测开销成本，也不能仅归因fsync。
- 验证：3个成功短探针+1个超时探针；两次导入期IPv6探测被guard拦截的早期失败记录保留，setup加载顺序修正后通过。全部18轮计数轨迹、批次、历史事件、预算/计划/manifest、引用对象字节与保存前缀独立核对通过；完成B正文完整。原件、业务代码、P1/P2/P3 pins复核通过。受保护实验外部尝试/实际调用0；无模型、embedding、数据库或HTTP请求。只有每轮临时worker被停止。
- 门槛：默认init.sh check在既有用户数据的git diff --check空白问题处退出2，未执行到测试；日志根p4-check.log。未改用户数据，未重跑全量pytest/前端/真实服务。无业务功能或架构变化，features/DECISIONS不改；未提交或推送。下一步P5～P10未执行，未修性能或partial发布冲突。

## 2026-12-07 性能验证 P3 完成

- 模式：Explore（冻结离线重放夹具、原始片段生产器及小规模保存冒烟；不修改业务代码）。产物在 `/tmp/aika-stream-perf-yUs0ZU`：`p3-fixture/fixture.json`、fragments.jsonl、stream-metadata.json、只读seed、replay_fixture.py、verify_p3.py、p3-config.json，累计说明见 report.md。
- 来源纠正：指定923c操作是完整草稿；同任务/attempt/轮次唯一成功的answer流调用583c操作保存1814条原始记录，其中1811个正文片段拼接2903字符，与指定草稿逐字一致。3条空记录及finish/usage单独保存；635是历史落盘合并增量数，不是原始分片数。两种速率不使用历史created_at调度。
- 夹具完整保留1383条历史事件、130项manifest/176引用对象、answer、预算、计划及检查点；只在副本调整11个状态/attempt字段并记录差异。每组从同一只读模板复制，状态校验及工作区完整性通过。固定晚期负载，不是真实恢复；按新增事件/answer后缀验收。
- 两次独立冒烟通过，最新 `/tmp/aika-stream-perf-yUs0ZU/runs/p3-smoke-1796626380736383081/`：20/s前8片段、5/s前4片段和原末1片段实际保存正确；末尾强制flush保存尾片段，原历史/预算/计划/manifest保持。生产器独立线程与无界Queue，消费者不取也能结束；缺对象的负向副本在生产前拒绝。原件、业务代码、P2脚本哈希未变；外部尝试/实际调用0。
- 时限：1811片段在5/s下计划生产需362秒，P1原180秒总上限不可用。P1记录不改；P3在正式对照前固定有效上限 `max(180,ceil((N-1)/rate)+60)`，20/s为180秒、5/s为422秒，诊断阈值不改。
- 下一步：P4 A/B正式对照；P4～P10未执行，未完整墙钟重放1811片段、未测HTTP/SSE或修partial发布冲突。运行副本保持running，不伪造completed。临时目录可能清理，先核对p3-config与fixture哈希；未提交或推送。

## 2026-12-07 性能验证 P2 完成

- 模式：Explore（临时实验进程计时包装及合成冒烟，不修改业务模块）。P1业务代码哈希无漂移。
- 产物：`/tmp/aika-stream-perf-yUs0ZU/{instrumentation.py,verify_p2.py,p2-config.json}`；最新验收 `/tmp/aika-stream-perf-yUs0ZU/runs/p2-smoke-1796625447888797102/` 内有 call-map、trace.jsonl、timing-summary、acceptance；累计说明见根 report.md。
- 已验证：原run_stream线程/Queue、从原方法AST提取的sink/flush、实际runtime/store/workspace提交和fsync，以及原SSE生成器/公开投影。6个合成片段→2批→4条持久事件→4条客户端事件，12011条trace；片段/批次/seq/revision及文本哈希对应，原事件前缀和预算不变，代码及原件哈希不变。重入/竞争锁、异常传递、跨线程/task的exclusive归属通过。
- 首轮因历史样本source_dependencies为空而未触发来源span，验收失败记录保留；增加独立合成有效/缺失来源探针后复测通过，未向原样本补依赖。最新验收外部尝试0、实际模型/embedding/数据库/HTTP调用0。
- 边界：依赖工厂为离线快照，SSE仅同进程迭代器而非HTTP；跨进程握手未运行，未作跨进程延迟结论。只有合成6片段，不是P3完整重放或P4性能结果，未修partial发布冲突。临时文件回读可单独观测，字节比较留在atomic_write的exclusive残余中。
- 下一步：P3固定原始模型片段与正式重放夹具，再执行A/B/C/D；未来跨进程HTTP验证需安装防护并校准时钟。临时目录可能清理，先核对基线。未提交或推送。

## 2026-12-07 性能验证 P1 完成

- 模式：Explore（隔离样本、记录环境与验证离线边界；未执行性能对照，未修改业务代码）。
- 实验目录：`/tmp/aika-stream-perf-yUs0ZU`，包含 `config.json`、`source-hashes.json`、只读 `source/`、空 `runs/`、进程内防护及检查脚本、`isolation-check.json`、`report.md`。临时目录可能清理，后续先核对文件存在和哈希。
- 样本：附件与本地会话逐字节一致；复制前两秒及复制后核对原件未变，副本179文件、无硬链接。130条manifest、176个不同引用对象校验通过，110个available非检查点成果通过store读取。
- 隔离验证：样本读取阶段外部尝试0；9项主动负向探针全部在执行前阻止，实际模型/embedding/数据库/外部HTTP调用0。显式快照来源检查只是假设，不代表在线来源有效；进程内防护不是OS沙箱，未来每个实验worker必须安装，P1未开放本地SSE端口。
- 下一步：P2计时包装与P3重放夹具；P2～P10未执行，partial发布状态冲突未修。原数据/历史结果与既有工作树改动保留，未提交或推送。

## 2026-12-07 恢复与持久化性能验证方案

- 模式：Explore（只编写验证操作方案，不修改业务代码或执行性能实验）。
- 已完成：[恢复与持久化性能验证操作方案](../../plan/archive/long-time-research/恢复与持久化性能验证操作方案.md)，按 p1～p10 列明隔离副本、原始模型片段重放、分段计时、A/B/C/D 对照、正确性与真实验收边界。
- 当前仅为待实施方案；不得把前期只读观察或临时发布探针当成本方案已完成。原任务 partial 发布状态冲突与流式性能分开验证；未调用模型/embedding/数据库，未修改原会话或历史成果，未提交或推送。
- 下一步：按方案先完成离线样本固定与实验夹具，再测保存链路及活动 SSE 的增量成本；真实调用另需预算授权。

## 2026-12-06 上下文预算改为 token 口径（①+②）

- 模式：Standard（`estimate_tokens` 计量 + 默认窗口/余量 + 本地配置；未改检索、提示词、检查点/恢复格式、HTTP 与前端）。
- 问题：`estimate_tokens` 返回 UTF-8 字节数，等于把 1 字节当 1 token；默认窗口 32768 减 4096/1024/2048 后仅 25600 字节 ≈ 8~10k 真实 token。按 P12 实测，最重的 55302 单位请求被拒，任务在第一个大请求即 blocked（0/2、0 缺口）。
- 实施：`estimate_tokens` 改为 `ceil(utf8_bytes / 2.2)`（本仓库实测 2.4~3.4 字节/token；2.2 保持“只低估容量”的方向，空串返回 0）；`ContextBudget.from_env`、`QAConfig` 与 `TaskResearchRuntime.initial` 默认窗口改为 65536 token、余量 4096（可用 56320）；`.env` 显式写 `QA_RESEARCH_CONTEXT_WINDOW=65536`、`QA_RESEARCH_CONTEXT_MARGIN=4096`、`QA_MULTI_AGENT_MAX_LLM_CALLS=20`；`.env.example`、`docs/research-state.md`、D-043 同步。匹配 tokenizer 的 exact 路径与 `context_count_mode` 语义不变；旧任务冻结的 context_* 与新默认不同，按既有规则只读/不可恢复，不迁移、不改写指纹。
- 效果：同一 55302 单位请求按新口径约 25138 token，占默认可用量 45%；可用量由约 8~10k 真实 token 提升到 56320 token。P12 实测 40973/51372/55302 三个重请求在新口径下为 18624/23351/25138，均有 2 倍以上余量。
- 验证：`tests/test_research_context.py`+`tests/test_research_budget.py` 28 passed；六个研究模块 86 passed；`test_service_recovery*` 34 passed；完整定向 601 passed、1 skipped（330.23s，真实 PostgreSQL 跳过，exit 0）；`-m fault` 90 passed（193.73s，exit 0）。**默认 `init.sh check` 在 `git diff --check` 被工作区既有 `data/verified/relations.csv` 等用户数据改动的 trailing whitespace 阻断，未执行到测试段；该数据未改写，故以同脚本的 directed 列表与 fault 类别分别实跑代替，不把两者合并成一次 check 通过。**
- 边界：未调用真实模型/embedding/数据库；真实液冷任务能否完成仍待一次真实验收。③（候选截断、note 替代原文）与 ④（失败 gap 挂计划项、文案如实、恢复视图不覆盖原始原因）未实施；`KG_DATA_DIR` 已由用户改为 `data/curated`。
- 下一步：跑一次真实液冷任务（约 10 次调用），确认 `diagnostics.research_context` 最大 count/available ≤ 80%、任务 completed 且有 answer；随后做 ③④。

## 2026-12-06 重构 p21：文档、交接与最终结果收尾完成

- 模式：Standard。README 补充安装边界、测试分类、smoke/eval-smoke/check 与风险触发完整 fault 的入口；ARCHITECTURE 汇总 p13～p19 的 API/QA/成果/MCP/前端/脚本边界；QUALITY 记录 p20 结果与未完成风险；DECISIONS 记录 D-035～D-042；HANDOFF/PROGRESS/操作步骤/原计划同步到 p21。
- 最终结论：p1～p19 结构重构完成，p20 离线跨模块/回滚验证完成；**真实模型/embedding/PostgreSQL/Neo4j/部署链路未授权、未运行，整体保持待验证**。本次不把离线 e2e、假服务或退出 0 解释为研究质量/真实集成通过。
- 未完成/风险：真实集成（正常研究、选定后端故障、模型中断与显式恢复、原文回查、同会话成果追问）；动态资料完整写入、Neo4j、生产部署；S1 持久预留与第三方/代理客户端重试边界、S2 来源全部失效后的可恢复投影（独立审查 should-fix，已记录见 p20）；GraphExplorer >500kB chunk 与 websockets 弃用告警保留。
- 验证：最终 check 599 passed+1 skipped（358.39s）+风险触发 fault 90 passed（201.86s）+web build；全量离线 1033 passed、12 skipped（335.79s）；显式 e2e 11 passed（30.40s）；备份恢复 2 passed；恢复定向 61 passed（53.50s）。文档/链接/配置示例与 `git diff --check` 自检完成；工作树、用户资料、历史实验和既有差异保留，未提交或推送。
- 下一步：若需真实集成，另获模型额度、专用数据库/embedding 与部署授权，按 p20 第 5～6 项重新冻结资料/配置/上限与评分口径后执行；S1/S2 作为后续核心行为修复单独立项并配定向测试。

## 2026-12-06 重构 p20：跨模块离线验证、回滚与独立审查（真实集成待授权）

- 模式：Strict（离线部分）。最终 `check` 退出 0：directed 599 passed、1 skipped（358.39s）；风险检测触发完整 fault 90 passed（201.86s）；web lint/build 通过；Task gate/diff 通过。全量离线 `init.sh test` 1033 passed、12 skipped（335.79s；1 真实 PostgreSQL + 11 浏览器未设 URL）。隔离 Vite+Chrome 显式 e2e 11 passed（30.40s，2 条既有 websockets 弃用警告）。
- 恢复/回滚：完整目录备份/恢复用例 2 passed（11.25s，source/backup 字节保持）；中断/继续、查询复用、来源失效、重复请求定向 61 passed（53.50s）；临时会话目录与调用计数/账本/对象哈希由既有用例核对。未执行真实模型/数据库/Neo4j/部署回滚；未覆盖真实外部链路。
- 独立审查：无阻断问题；两项 should-fix 留作未完成项，未在本结构重构中修改。S1：持久预留“一次预留=一次物理请求”仅对 `OpenAICompatibleClient` 以复制并设置 attempt limit 保证，其他同接口代理/注入客户端仍可能使用默认重试；出厂装配始终为 OpenAICompatibleClient，故当前链路安全。S2：来源全部失效且 resume 启用时，`activate_resume` 已提交失效状态后抛出 `source_deleted`，失败投影仍可能 can_resume=True；再次继续会以空候选进入 summarize 并浪费一次模型调用，但不会发布错误报告或超额，且需显式开启恢复。两者均记录了具体代码位置与边界，后续作为核心行为修复单独立项。
- 真实集成：未获模型额度/专用数据库/embedding/部署授权，未运行正常研究、后端故障、模型中断恢复、原文回查、同会话成果追问；真实链路状态保持“待验证”。本轮未提交或推送。
- 收尾：PR/branch 文档、p21 收尾与最终风险清单同步；工作树、用户资料、历史实验、`dist/` 旧包保持。

## 2026-12-06 重构 p19：开发脚本、依赖与安装边界整理完成

- 模式：Standard。新增 `scripts/README.md`，按数据准备/索引、评测诊断、证据审校/成果、验收支持分组说明 30 余个显式脚本；注明不自动执行、真实数据库/模型/download 仍需授权、`support/` 不加载 pytest/假模型。仅对 `scripts/migrate_postgres.py` 增加安全的 `--help`（argparse 在 load_dotenv/migrate 前），其余脚本入口与调用者未移动。根 README 增加“安装边界”：轻量 MCP/CLI（jinja2/mcp/pydantic，SQLite/CSV）、完整 Web `[full]`、开发 `uv sync --frozen --all-extras --dev`、PDF `[pdf]`，并链接 scripts 索引。
- 依赖：`[project.optional-dependencies].dev` 与 `[dependency-groups].dev` 经核对内容一致，保留为 pip/uv 双入口并加注释；新增打包测试要求二者同步、full 含 fastapi/uvicorn/langgraph/psycopg/playwright，pdf 含 playwright，console script 为 `aika = aika.aika_cli:main`。未改动依赖版本、未升级依赖栈，`uv.lock` 未变；`uv lock --check` 解析 79 包通过。
- 验证：指定五文件 **57 passed（0.61s）**；`migrate_postgres.py`、`prepare_stage1_data.py`、`build_rag_index.py`、`build_embedding_index.py`、`evaluate_qa.py`、`build_sample_pack.py` 的 `--help` 全部退出 0；`aika --help` 与 `main.py api --help` 退出 0。`uv build --out-dir /tmp/p19-final/dist` 实际生成 0.1.4 sdist+wheel（未覆盖仓库既有 0.1.3 `dist/`）；wheel 校验包含示例知识包与 bundled skill、`aika` 入口、extras `dev/full/pdf`，基础依赖仅 jinja2/mcp/pydantic。日志 `/tmp/p19-final/`。
- 边界：未安装/连接真实数据库或模型，未改业务代码、安装方式或版本约束；构建仅写入临时目录，既有 `dist/` 未动。未提交或推送。p1～p19 完成，下一步 p20（真实集成仍需另授权）。
- 收尾：README、scripts 索引、ARCHITECTURE、DECISIONS D-041、PROGRESS、QUALITY、操作步骤及原计划 p19 记录更新；features.json 不改。

## 2026-12-06 重构 p18：统一 smoke、check 与 CI 入口完成

- 模式：Standard。`init.sh` 成为 smoke/检查/分类的唯一实现：`smoke` 仅运行确定性离线 demo 主链路；`eval-smoke` 保留 QA limit 5 + Agent limit 1 的小样本诊断并按需/定期运行；新增 `full-fault` 与 `category <core|offline|fault|browser|eval|integration>`。`check` 继续 task-gate + diff + directed_tests + web-check，并在检测到 `aika/research_*`、`conversation_*`、`task_lifecycle`、`api*`、`qa_engine/services/config`、`llm_client`、`langgraph_runner`、`agents/` 等风险路径变更时自动追加完整 fault 类别；`AIKA_FULL_FAULT=1/0` 可显式覆盖，CI 用 `AIKA_DIFF_BASE` 复用同一判断。
- CI：`.github/workflows/ci.yml` 改为调用 `init.sh check`（fetch-depth: 0、传递 PR base/commit 前的 base）与 `init.sh smoke`，移除独立的 full pytest、task-gate、demo/QA/Agent 重复步骤与单独 frontend build（check 在 web 变更时执行 lint/build）；新增 `.github/workflows/quality-diagnostics.yml` 每周定时 + 手动触发 `init.sh eval-smoke` 和 `tests/test_eval_quality_gate.py`，保留 `qa_quality_exit` 对缺失/空/不一致报告的拒绝行为。
- 验证：`smoke` 退出 0（离线 demo 产物生成，默认 KG_DATA_DIR=data/curated）；`eval-smoke` 退出 0（小样本诊断，不当作质量验收）；`category core` 347 passed、1 skipped（15.44s）；`tests/test_eval_quality_gate.py` 13 passed（0.31s）。调整后的 `check` 退出 0：先 599 passed、1 skipped（304.15s），风险检测实际触发“追加完整 fault”，再 90 passed（182.52s），随后 web lint/build 通过；Task gate/diff 通过。两段结果分别记录，不合并成单一通过数；GraphExplorer >500kB chunk 警告保留。日志 `/tmp/p18-final/{smoke,eval-smoke,category-core,eval-gate,check}.log`；两个 workflow YAML 已解析校验。
- 对比 p1 同环境：p1 check 493 passed、311.78s；本轮 directed 599+90 分两段执行，时间增加来自新增测试和风险触发的完整 fault，未把退出 0 解释为研究质量通过。
- 边界：未运行真实模型/数据库/浏览器或部署；未改业务代码、测试断言或恢复/数据库安全 fixture；未提交或推送。p1～p18 完成，下一步 p19。
- 收尾：README、QUALITY、DECISIONS D-040、PROGRESS、操作步骤及原计划 p18 记录更新；无功能状态变化，features.json 不改。

## 2026-12-06 重构 p17：测试风险分类完成

- 模式：Standard。在 `pyproject.toml` 声明 `core/offline/fault/browser/eval` 标记，并在 `tests/conftest.py` 用单一映射在收集阶段附加分类（未知模块默认 core）；既有 `integration` 保留为真实服务/浏览器显式 opt-in。分类不改变默认执行集合，也不关闭任何既有用例。
- 分类结果：共收集 1044 项，未分类 0；core 348（实跑 347 passed、1 skipped）、offline 373 passed、fault 90 passed、eval 272 passed、browser 11（独立 e2e 已验证）；budget/workspace 同时标 offline+fault。`tests/test_database_test_safety.py` 14 passed，数据库隔离与显式恢复 fixture 未改。
- 审计：740 个顶层测试函数无跨文件重名；未发现可安全合并的重复用例；legacy 相关用例均保护当前拒绝/兼容行为（retired runner/workflow 拒绝、旧 JSON 只读、旧来源脱敏），未发现退役专属测试，故本轮无删除/合并。README 与 QUALITY 增加分类命令、触发条件与边界说明。
- 验证日志 `/tmp/p17-tests/{core,offline,fault,eval,safety}.log`、收集日志 `/tmp/p17-*-collect.log`；本轮未重跑完整 check（marker/conftest 改动不影响业务代码，各类别已分别实跑）。未提交或推送。p1～p17 完成，下一步 p18。
- 收尾：DECISIONS D-039、PROGRESS、QUALITY、操作步骤及原计划 p17 记录更新；无功能状态变化，features.json 不改。

## 2026-12-06 重构 p16：前端展示组件、样式与类型拆分完成

- 模式：Standard。`App.tsx` 由 2267 行降至 277 行，只保留页面组合、路由级视图、Claim 修正状态更新与懒加载入口；展示组件迁入 `web/src/components/`：`Sidebar`、`ChatView`（含 Composer/MessagePair/Feedback/ThoughtProgress）、`DetailDrawer`、`ResearchOutputs`（报告/图表/表格/清单/Task 输出）、`VerificationPanel`、`EvidenceCards`（含 ClaimReview/JsonBlock/SubgraphMini）、`OverviewView`、`GraphCanvas`、`GeometricBackdrop`；共享格式化放 `markdown.tsx`、`conversationDisplay.ts`、`labels.ts`，跨区域 `View`/`DetailTab` 归入 `types.ts`。沿用既有 ResearchWorkspace/RoleWorkspace/Inspector，未替换 UI/状态库，未新增空转发组件。
- 样式：`styles.css` 整理为按组件导入的聚合入口，实际规则按原顺序拆到 `styles/{base,sidebar,layout,chat,detail,graph,overview,toast,responsive,knowledge,roles,research,history}.css`；脚本校验拼接字节与原文件完全一致，未复制规则或改变级联顺序。GraphExplorer 懒加载与独立 `graph-explorer.css` 未改。
- 验证：`init.sh web-check` 通过（eslint 无错误；tsc + vite build 成功；CSS 产物 49.99kB、index JS 239.52kB，GraphExplorer 1,509.01kB 的 >500kB chunk 警告保留）。隔离 Vite + Chrome 的 `init.sh e2e` **11 passed、2 条既有 websockets 弃用警告、28.62s**，覆盖桌面/移动端布局、面板开关、原文查看、引用定位、成果选择、刷新/切换只读、断线重放和同请求重试。本轮仅前端改动，未重跑 Python 定向/check；日志 `/tmp/p16-web-check.log`、`/tmp/p16-e2e.log`、`/tmp/p16-vite.log`。
- 边界：未改 HTTP API、后端、`researchEvents.ts` 合并算法、数据结构、依赖或构建工具；浏览器 API 全部拦截，一条为本地真实 HTTP + 假引擎，不是真实外部服务验收。未提交或推送。p1～p16 完成，下一步 p17。
- 收尾：ARCHITECTURE、D-038、PROGRESS、QUALITY、操作步骤及原计划 p16 记录更新；无功能状态变化，features.json 不改。

## 2026-12-06 重构 p15：前端会话、订阅与研究操作控制器完成

- 模式：Standard。新增 `web/src/hooks/useResearchWorkspace.ts`（414 行），集中会话加载/切换/新建/删除/置顶/重命名、状态/示例/角色引导、任务事件订阅、显式继续、成果选择与追问提交；`App.tsx` 由 2586 行降至 2267 行，只保留展示状态与页面编排。`request_id`（提交与恢复）、任务 ID、事件序号、snapshot revision/last_seq 防护、navigation epoch、`submissionAbort`、`resumePending`/`resumeRequests`+sessionStorage 同请求重试均原样迁移；事件合并仍在 `researchEvents.ts`，其导出与行为未改。
- 行为保持：刷新只读已有任务、切换会话取消旧订阅、迟到响应按 epoch/currentId 丢弃、任务终态与 `final` 结束后才停止订阅；无新增研究 POST 路径。成果选择在提交时作为 `source_task_id`/`artifact_ids` 传递，成功后清空。
- 验证：`init.sh web-check` 通过（eslint 无错误；tsc+vite build 成功，保留既有 GraphExplorer >500kB chunk 警告）。隔离 Vite（127.0.0.1:5199）+ Chrome 的既有 `init.sh e2e` **11 passed，2 条既有 websockets 弃用警告，27.07s**；新增会话切换只读用例（断言仅 GET `conversations/second`、无 POST/无 resume）。默认 `init.sh check` 退出 0：599 passed、1 skipped（真实 PostgreSQL）320.64s，含 web lint/build 与 Task gate/diff。日志 `/tmp/aika-p15-final/{web-check,e2e,check}.log`。
- 覆盖对应：刷新不 POST、超时后用同一 request_id、断线重放游标 3→7、草稿替换与计划保留、终态/final 区别、成果选择追问、会话切换只读均由浏览器用例覆盖；API 全部拦截，其中一条使用本地真实 HTTP + 假引擎，不是真实外部服务验收。
- 边界：未改 `researchEvents.ts` 合并算法、HTTP API、后端代码、依赖或构建配置；未运行真实模型/PostgreSQL/Neo4j 或部署回滚；未提交或推送。p1～p15 完成，下一步 p16。
- 收尾：ARCHITECTURE、D-037、PROGRESS、QUALITY、操作步骤及原计划 p15 记录更新；无功能状态变化，features.json 不改。

## 2026-12-06 重构 p14：研究任务、成果构建与 MCP 边界完成

- 模式：Standard。成果构建职责从 `aika/research_agent.py` 迁入新模块 `aika/research_outputs.py`（29 个函数/常量，30 个公开名字），成为 Web QA、LangGraph runner 支持代码与 Core CSV 后端的唯一共享入口；它只从已选证据生成 report/table/checklist/gaps/coverage，不执行任务、不写持久状态、不声称会话恢复。`aika/agents/research_agent.py` 继续只负责独立任务执行与 JSONL 任务存储；旧 `aika/research_agent.py` 改为显式薄重导出（同一函数对象），不是第二实现。QAEngine、agent_support、CSV 后端及测试导入改指新模块。
- 验证：29 个原定义主体 AST 完全一致、0 缺失；兼容包装 30 个名字与规范模块为同一对象；新增成果模块职责/兼容重导出测试及 Core/MCP 子进程轻量导入边界测试（禁止加载 `aika.api`、QAEngine、PostgreSQL 检索、embedding/模型与会话模块，也不加载 scripts/tests）。七文件定向 71 passed 2.25s（基线 69 passed 1.64s）；QAEngine 消费者冒烟 16 passed 1.22s；默认 `init.sh check` 退出 0：599 passed、1 skipped（真实 PostgreSQL），329.79s，Task gate/diff 通过，Web 无改动跳过 lint/build。日志 `/tmp/aika-p14-final/{static,check}.log`、`/tmp/aika-p14-seven.log`、`/tmp/aika-p14-extra.log`；改前备份与哈希 `/tmp/aika-p14-baseline/`、`/tmp/aika-p14-baseline.sha256`。
- 边界：SQLite 后端保留其不同证据结构的直接 report spec 构建，未强行统一；`aika.report` 继续拥有 spec/渲染。未改变 CSV/SQLite 实现、安装依赖、可选 PDF 边界、schema/runner/codec 或恢复策略；MCP/Core 不因重构连接 PostgreSQL、embedding 或模型。未运行真实服务、浏览器或部署回滚，未提交或推送。
- 收尾：ARCHITECTURE、D-036、PROGRESS、QUALITY、操作步骤及原计划 p14 记录更新；无功能状态变化，features.json 不改。p1～p14 完成，下一步 p15。

## 2026-12-06 重构 p13：按领域拆分 FastAPI 路由和依赖完成

- 模式：Strict（按 p13 说明上调：搬迁含 lifespan 依赖与释放顺序、后台任务提交/SSE 与会话写入路由）。`aika/api.py` 1233 行减至 169 行，仅保留 lifespan/create_app/app 与兼容重导出；35 条 `/api` 路由按领域移入 `aika/api_routes/`（system/evaluation/agent_tasks/conversations/knowledge/graph/research），聚合 router 保留 `prefix="/api"`。公共依赖、客户端缓存工厂、初始化注册表及错误映射唯一放在 `aika/api_deps.py`；来源脱敏与 Agent 导出投影在 `aika/api_projection.py`，SSE 在 `aika/api_streaming.py`，聊天式资料命令在 `aika/api_knowledge.py`。路由模块不互相导入、不反向导入装配模块；research_protocol/conversation_tasks/conversation_store/research_runtime 的懒导入改指规范模块，`aika.api` 保留旧名字兼容重导出。请求模型、URL/方法/状态码、错误映射、脱敏与 SSE 先落盘后发送语义不变，lifespan 释放顺序逐行保持并统一走 api_deps 缓存。
- 保持性：拆分前后 35 条路由与 27 个 OpenAPI path 集合一致；88 个原顶层定义的函数/类主体在规范化共享模块引用后 AST 完全一致；旧 `aika.api` 顶层定义名 0 缺失。新增 `tests/test_api.py::test_api_route_table_and_domain_modules_are_stable` 冻结路由表与领域归属。
- 验证：六文件定向 93 passed 33.55s（基线 92 passed 35.56s）；进程级恢复/故障及导入守卫 47 passed 189.19s；默认 `init.sh check` 退出 0：598 passed、1 skipped（真实 PostgreSQL），306.93s，Task gate/diff 通过，Web 无改动跳过 lint/build。日志 `/tmp/aika-p13-final/{process,check,static}.log`、`/tmp/aika-p13-six-final3.log`；基线日志 `/tmp/aika-p13-baseline-six.log`、路由/名称快照 `/tmp/aika-p13-baseline-api.json`、改前文件备份与哈希 `/tmp/aika-p13-baseline/`、`/tmp/aika-p13-baseline.sha256`。
- 失败保留：首轮进程恢复 10 failed/37 passed，原因是 lifespan 仍绑定重导出别名，测试补丁到 `api_deps` 后未生效；改为 lifespan 全走 `api_deps` 后 18 passed，完整组 47 passed。首轮六文件 1 failed/92 passed，原因是 conversation_tasks 历史过滤仍调用未限定的 `is_knowledge_command`；修正后 93 passed。原始失败日志 `/tmp/aika-p13-process.log`、`/tmp/aika-p13-six.log` 保留。
- Strict：独立只读审查无阻断问题，4 个非阻断 nit（未用导入、聚合循环变量、兼容名字面、测试直接读取别名）已闭环；补丁点约定为 `api_deps`/`api_projection`/`api_streaming`，测试断言与场景未改。
- 收尾：ARCHITECTURE、D-035、PROGRESS、QUALITY、操作步骤及原计划 p13 记录更新；无功能状态变化，features.json 不改。p1～p13 完成，下一步 p14。未运行真实模型/PostgreSQL/Neo4j、浏览器 e2e 或部署回滚；未提交或推送，保留既有工作树、用户资料、冻结夹具与 .env。

## 2026-12-06 重构 p12：QAEngine 能力拆分完成

- 模式：Standard（职责搬迁；预算、生命周期和状态提交保持现有归属）。
- 实施：上下文、HYDE/检索、生成及答案子图分别归入 qa_context/qa_retrieval/qa_generation/qa_answer_graph；显式依赖、不缓存客户端、不反向导入引擎。QAEngine约1800行降至约780行，保留公共入口与兼容薄委托；内部工具/共享支持/LangGraph/协调器/脚本及codec更新归属。独立研究继续走公共入口。HydeQuery新旧导入为同一类型，schema/runner/codec不变。
- 保持性：49个迁移定义的主体/常量AST保持（仅显式依赖替换及方法文档缩进调整）；六个原构造/就绪/生命周期/公共入口定义AST不变。p11失败、证据收缩、模型代理及恢复策略保持。新基线源码哈希覆盖四模块，不改历史清单。
- 验证：旧七文件73过/2失败29.49s，修正p11遗留测试合同后75 passed29.65s；上下文35 passed1.95s、检索39 passed2.15s、生成59 passed6.67s、图与跨模块72 passed6.87s；边界/演示/独立任务/实验68 passed7.14s；最终指定七文件加策略/预算/codec等172 passed35.83s。默认check完整退出0：597 passed、1 skipped（真实PG），313.41s；task-gate/diff通过，前端无改动跳过lint/build。
- 失败记录：成功流假模型漏结束标记、空正文旧测试仍期待隐式补调，已按p11合同更新，未改生产策略。新增codec身份测试首轮漏必需query_mode导致1失败，夹具修正后通过，日志保留于/tmp/aika-p12-*.log，实施记录在重构原计划。
- 收尾：架构、D-034、进度及p12状态更新；未发生业务功能状态变化，features.json不改。p1～p12完成，下一步p13。未运行真实服务、浏览器、全量pytest或部署回滚；保留原差异、用户资料、冻结夹具与.env，未提交或推送。

## 2026-12-06 重构 p11：生成失败与显式重试完成

- 模式：Strict（生成失败、持久预算与恢复边界；独立审查及隔离副本回滚）。
- 实施：统一 GenerationFailure 策略；正式研究不以模板替代模型失败，demo 才模板。无证据/指标缺口/核验后摘录和结论收缩保留。断流不补调同步，不把半稿作为完整草稿；incomplete草稿、脱敏真实错误与unknown消费保持。显式继续受原操作身份、预占及重试上限约束，SSE/GET恢复资格一致。独立JSONL任务保存失败证据，不新增恢复功能。
- 验证：用户指定六文件首轮68 passed105.31s；加入策略后的七文件87 passed112.74s；最后策略19 passed6.19s（含无正文错误不可变保存补丁）。演示/独立研究/运行器等53 passed1.51s；浏览器10 passed25.89s，2条既有websockets弃用告警。最终默认check退出0：551 passed、1真实PG skipped，312.19s；task-gate/diff通过，前端代码无改动跳过lint/build。
- Strict：独立审查问题全部闭环；独立四文件49 passed6.77s，最终策略与备份20 passed7.01s。中断完整目录备份并仅恢复到新目录继续，原目录/backup字节保持，旧unknown与incomplete对象保持，模型+1、检索+0；无正文真实错误在成功恢复后仍以原attempt的不可变缺口成果保留、哈希不变。
- 失败保留：首轮check520过/1跳/1失败320.01s，原因是检查期间源码修改令P0两次环境哈希不同；其独立重跑通过，冻结后完整check通过。早期新增测试暴露缺导入/网络分类，均已修复复验。日志在 /tmp/aika-p11-{check,check-final,final,policy-last,error-history,browser-final}.log；历史记录不删改。
- 边界：schema v3/runner v2/codec v1不变；新generation_failed恢复审计不承诺旧代码完整读取，回滚须隔离副本并保留兼容版本导出。未运行真实模型/数据库/部署回滚，未提交或推送，保留原工作树与历史实验。p1～p11完成，下一步p12。

## 2026-12-06 重构 p7～p10：运行器退役、模式与检索边界完成

- 模式：Strict（运行器退役、恢复兼容及显式模式/检索语义调整；独立审查与隔离回滚）。
- 实施：普通同步/流式/独立研究统一LangGraph；legacy/fixed workflow执行代码删除，DTO旧路径保留。配置/本地装配/就绪分离，QA_MODE=research|demo默认research；退役选择、图谱auto和失效目录明确报错。Neo4j无结果/故障不切CSV，检索错误分类和来源进入诊断/缺口；关键词能力不要求向量索引。
- 安全：启动仅标记；历史reader不构造研究引擎；显式恢复仍默认关闭并保留双重准入。新任务冻结模式/后端/来源身份，缺身份旧任务只读/导出，不改写历史指纹。真实PG/Neo4j/模型、生产部署与p11生成失败策略未验证/未实施。
- 验证：最终请求p7/p9/p10三组合并195 passed/1真实PG skipped24.00s；模式调整后恢复120 passed46.38s；消费者24 passed、RAG评测11 passed，最后offline守卫回归24 passed0.99s。check-v3已完整退出0（520 passed/1 skipped304.46s），之后补独立RAG评测offline/demo提前拒绝，最终check-v4完整退出0：521 passed、1 skipped（真实 PostgreSQL；309.35s）；task-gate/diff通过，Web无改动按脚本跳过前端lint/build。
- Strict：独立代码审查全部闭环；最终三处完整目录恢复、GET/SSE/导出及旧代码读取均独立复核。原/备份13/34/37文件、完成副本39文件保持；检索均新增0，查询阶段假模型json2/answer1，完整草稿后/发布前模型0；预算与receipt/引用保持。实际p6旧快照在新版均readiness前拒绝config_incompatible且可导出，p7旧代码读新成果只读reason=checkpoint_invalid。
- 失败保留：旧分支断言/夹具身份差异造成的失败已迁移修正；check-v2 Python520过1skip但中途更新shell导致末尾退出2，不算整条通过；旧快照首轮漏模板/错误导出方法名的失败保留。最终262份代码/脚本冻结哈希全程保持；check-v4完整通过，未删除失败记录。
- 用户配置：原.env的KG_DATA_DIR=data/curated_merged缺文件；直接demo明确退出2，没有回退。显式KG_DATA_DIR=data/curated的离线CLI实际退出0，独立任务completed，核验降级边界保留。README及offline-api显式声明目录，不修改.env。
- 收尾：p7～p10完成，p11～p21待实施；文档、环境示例、CLI帮助及状态说明同步。新增独立RAG诊断offline/demo守卫的两场景用例通过，独立审查1项通过；本轮未跑全量pytest或真实浏览器。
- 证据与复现：`/tmp/aika-p7-p10-09um5r_o/`，详见[阶段实施记录](../../plan/archive/reconstruct/2026-12-05construct.md#p7p10-实施记录2026-12-06)。退役前315份文件、差异与源码包/哈希保存；历史实验用原冻结版本、数据和评分在新目录复现，旧材料不改。既有p1～p6差异、两份用户抽取计划与冻结夹具保持；未调用真实服务、迁移数据库、提交或推送。

## 2026-12-06 重构 p4～p6：公共支持与运行器共享能力

- 模式：Strict（当前 p6 涉及运行器共享能力与恢复 DTO 类归属，需独立审查及隔离副本验证；已完成的 p4/p5 按 Standard 执行）。
- 已完成：p4/p5（R2）及 p6（R3 的共享能力提取）；p7～p21 待实施。43 项共享辅助定义/常量归入 `tests/support/` 的 14 个职责模块，原测试函数、断言与 fixture 保持；所有 `from tests.test_*` 工具借用（含子进程代码字符串）已迁移，三个测试模块的 `-m` 故障子进程入口继续保留。
- 开发工具：纯观察、保持性核查、哈希和完整目录备份移到 `scripts/support/`，测试与验收脚本共同使用；原测试观察模块退出。准备/观察/备份不再加载 pytest 或假模型，普通 API 导入不加载开发支持。新准备包冻结全部支持模块；额度、账本追加、失败/unknown 计额及旧 manifest/产物未改。
- 运行器：`agent_state.py` 唯一定义两类 DTO，旧路径重导出相同类；`agent_support.py` 提供显式规划、结果组装、计时与合并。LangGraph 不再继承/导入 legacy，legacy 仍保留原执行分支和薄包装。节点、操作身份、receipt、预算及 schema v3/runner v2/codec v1 未变。详情见[实施记录](../../plan/archive/reconstruct/2026-12-05construct.md)，决策见 [D-031](DECISIONS.md#d-031运行器共享能力显式化与开发支持依赖归属2026-12-06)。
- 实际验证：p4 前后均收集 406 项，27 个来源/消费者文件 **399 passed、7 skipped（323.60s）**，跳过的是未配置 `AIKA_WEB_TEST_URL` 的浏览器用例；p5 两文件 **46 passed（81.46s）**；p6 指定六文件 **153 passed（43.11s）**；随后默认 check **498 passed（296.22s；命令总耗时 297.191s）**。均退出 0，未报告告警；check 的 task-gate/diff 通过，Web 无改动按脚本跳过前端 lint/build。未跑全量 pytest、真实浏览器或真实服务验收。
- Strict 验证：独立只读审查通过逻辑/DTO/节点与八个恢复存储文件保持性；三处旧检查点复制到新目录由新代码恢复完成，新增查询均 0，查询阶段新增假模型 json2/answer1，完整草稿后与发布前新增模型 0。原目录及备份分别 13/34/37 文件的哈希一致；实际加载 131 份原 Python 代码的隔离回滚也恢复了新 DTO 草稿检查点，新增模型/查询 0，34 文件原目录/备份保持。旧账本、成果、引用和收据由独立审查重新核对。
- 失败与证据：首轮 p4 收集因三处导入插入 fixture 装饰器之间而失败，修正后收集清单/原断言一致；失败日志保留。首轮副本探针正确被默认关闭恢复拒绝，失败目录保留；第二轮仅在探针进程局部开启恢复，原离线函数和用户 `.env` 不变。证据在 `/tmp/aika-reconstruct-z18xcbx4/`：`p4-*-collection*.log`、`p4-tests.log`、`p5-tests.log`、`p6-core-tests.log`、`p6-check.log`、`p6-copy-results.json`、`p6-rollback-results.json` 与 `p6-rollback.log`。
- 收尾与边界：AST/字节保持性、全部消费者收集执行、导入残留、文档链接/步骤/Bash 和差异检查通过。保留既有 p1～p3 改动、交接和用户资料；冻结测试资料、用户会话、调用账本、历史结果及 `.env` 保持。未连接真实数据库、调用付费模型、提交或推送；未开始删除 legacy/workflow。

## 2026-12-06 重构 p2/p3：失效辅助代码清理

- 模式：Standard（清理已核实的无调用函数，保留公开占位后端的弃用兼容入口）。
- 已完成：p2/p3（R1）。QA 清理 7 个无有效调用函数及孤立导入，报告清理七个旧 Markdown 拼装函数和十个孤立辅助函数；保留当前报告模型/渲染入口、公司表、覆盖率、风险和缺口逻辑。删除清单与保留原因见[原计划 R1 实施记录](../../plan/archive/reconstruct/2026-12-05construct.md#r1-实施记录2026-12-06)。操作步骤现为 p1～p3 完成、p4～p21 待实施。
- 兼容：`format_history_for_prompt` 仍供旧 `chat_text` 接口使用；当前证据转换与专业回答降级保留。按用户选择保留 `PostgresResearchBackend` 原模块/包导出、构造参数和四个方法签名，仅实例化时以 stacklevel=2 发出 DeprecationWarning，方法仍明确抛出 NotImplementedError；普通导入不告警、不创建数据库客户端。正式 Web `PostgresRetrievalStore` 未改，决策见 [D-030](DECISIONS.md#d-030保留未实现-postgresql-core-后端的弃用兼容入口2026-12-06)；不承诺自动迁移或后续实现。
- 实际验证：修改前 p2 为 43 passed（2.36s）、p3 为 31 passed（1.33s）；各批修改后 p2 **43 passed（2.07s）**、p3 **35 passed（1.17s）**，命令总耗时分别 3.021s、1.726s，均退出 0，0 failed、0 skipped，未报告未捕获告警。p3 新增 4 项兼容用例，显式捕获弃用警告；新进程将 DeprecationWarning 视为错误的两种导入探针通过。日志在 `/tmp/aika-reconstruct-76zoLb/` 的 `p2-before.log`、`p3-before.log`、`p2-after.log`、`p3-after.log`，不据小样本耗时宣称性能提升。
- 自检：保留函数/类的 AST 与修改前一致，后端签名一致，被删函数无有效代码引用，孤立导入清理完毕；同名的其他模块实现保留。文档链接、步骤结构和 Bash 语法、`git diff --check` 与既有内容保持性检查通过；未重跑默认 check、全量 pytest、前端或真实集成，不将 p1 的 493 项结果算作本次代码验收。
- 边界：基于 `ea0a8d4303c5973e75c6211ae661e741cd9d0a2a` 和既有 p1 文档继续工作。保留全部原交接、R0 记录及用户未跟踪资料；未改运行器、恢复/持久化格式、`.env` 或历史实验产物，未连接真实数据库或调用付费模型，未提交或推送。下一步为 p4/p5 测试支持代码整理，尚未实施。

## 2026-12-06 重构 p1：调用边界与验证基线

- 模式：Standard（调用审计、一次离线默认检查与文档归档；不实施代码清理）。
- 已完成：根 AGENTS、最新交接、架构与质量说明阅读，`init.sh status`、四类入口与配置审计、清理候选引用核查；详情见[原计划 R0 核查记录](../../plan/archive/reconstruct/2026-12-05construct.md#r0-核查记录2026-12-06)。[操作步骤](../../plan/archive/reconstruct/2026-12-05construct-steps.md)中的 p1 完成，p2～p21 待实施。
- 代码基线：`main`，`ea0a8d4303c5973e75c6211ae661e741cd9d0a2a`，Python 3.11.15。开工已有 HANDOFF 新增 20 行、未跟踪的 `plan/archive/reconstruct/` 与 `plan/抽取优化/`；原文和用户资料全部保留。本轮只更新原计划、操作步骤与本交接，不修改业务、测试或配置代码。
- 调用边界：保留 Web 会话 JSON/成果工作区、独立研究 JSONL、Core SQLite/CSV MCP/CLI 和独立评测入口。legacy/workflow 仍可达，默认 LangGraph 仍依赖 legacy 共享代码；10 个无仓库内调用的旧函数列为可清理候选，占位 `PostgresResearchBackend` 因包导出列为对外兼容待处理，本轮均未删除。图谱代码/示例默认 auto，本机 `.env` 为 csv；工作区默认开启、恢复默认关闭，独立研究未接入会话检查点恢复。
- 离线基线：已在项目根专用终端原样定义操作步骤中的 `offline_pytest`，临时根目录 `/tmp/aika-reconstruct-tWq90L`。实际执行一次 `CONVERSATION_DATA_DIR="$reconstruct_case_root/conversations" ./docs/project-tracking/init.sh check`：**493 passed，0 failed，0 skipped，未报告告警**，pytest 311.78s，整条 check 312.701s，退出码 0；Task gate、差异检查通过。Web 无改动，前端 lint/build 按脚本跳过。原始日志 `/tmp/aika-reconstruct-tWq90L/check.log`；本次是新运行结果，不继承历史验收。
- 隔离与边界：检查脚本清空数据库地址、模型/embedding 密钥与 embedding 模型，禁用 PostgreSQL 并强制 CSV；测试函数未全局开启恢复或破坏性数据库测试，恢复机制用例仍可通过各自 fixture 显式开启。未连接真实数据库、调用付费模型、修改 `.env`、覆盖历史报告/会话/账本、提交或推送。未运行全量 pytest、浏览器或真实服务验收。
- 文档收尾：相对链接、步骤编号与字段、离线函数 Bash 语法、既有内容保持性及 `git diff --check` 检查通过；仅文档回写，未重复默认检查。下一步可按 p2 范围处理 QA 旧辅助函数，修改前仅补跑相关离线测试；冻结夹具保持原样，输出继续放临时目录。

## 2026-12-05 重构操作步骤

- 模式：Explore（基于既有计划细化操作文档，本轮不实施重构）。
- 已完成：[重构操作步骤](../../plan/archive/reconstruct/2026-12-05construct-steps.md)，将 R0～R7 拆为 p1～p21，每步采用“操作细节 / 验收成果”格式，说明目标文件、操作顺序、定向验证、兼容/回滚及真实集成授权边界；全部步骤待实施。
- 文档验证：p1～p21 编号连续且各含两类要求字段，1 个相对链接、46 个测试文件路径有效，1 段 Bash 语法与 `git diff --check` 通过；未执行文中测试。
- 范围：仅新增操作文档并追加本节，保留原计划、既有交接和用户未跟踪资料；未修改业务/测试/配置代码，未删除文件，未执行文中测试、模型或数据库操作，未提交或推送。

## 2026-12-05 重构计划

- 模式：Explore（将静态分析整理为实施计划，仅编写文档）。
- 已完成：[重构计划](../../plan/archive/reconstruct/2026-12-05construct.md)，按 R0～R7 说明基线、无调用代码、测试公共支持、运行器收敛、降级策略、模块拆分、前端与 CI 整理；区分保留能力、清理候选及真实集成边界。
- 状态：计划待实施；未修改业务/测试/配置代码，未删除文件，保留既有交接改动及用户未跟踪资料。未运行 pytest、smoke、模型或数据库调用，未提交或推送；文档链接与差异检查见本轮结果。

## 2026-12-05 重构前代码梳理

- 模式：Explore（业务背景、执行入口、测试分层与降级逻辑的静态分析；本轮不实施重构）。
- 范围：已阅读入口/架构/质量说明与 QA、LangGraph、会话恢复、独立研究、MCP/Core、前端和 CI 的相关实现；保留用户未跟踪的 `plan/抽取优化/`，仅追加本节交接。
- 结论：优先核对无调用的旧辅助函数、旧报告拼装及占位后端；收敛 legacy/workflow 前先提取 LangGraph 继承和导入的共用逻辑。测试应按业务风险与执行层次整理，保留引用/数值、预算、持久化、恢复及数据库隔离保障；smoke 可统一入口和按需运行，不能把诊断退出成功当质量验收。服务缺失时的模板回答和后端自动切换可考虑收紧，证据不足时保留缺口与核验行为。以上为建议，未形成新的生效架构决策。
- 验证：执行 `init.sh status`、源文件规模统计、AST/引用搜索及静态阅读；未运行 pytest、smoke、浏览器、模型或数据库调用。未修改业务/测试/配置代码，未删除历史实验资料，未提交或推送。

## 2026-12-05 GitHub 同步

- 模式：Standard（提交已验证工作树与文档，不改变研究行为，不新增付费或数据库操作）。用户明确授权本次提交、推送及编写message。
- 范围：P1～P12累计的默认LangGraph研究恢复、共同工作区/计划/预算、API/Web成果追问、测试与验收文档；两份未跟踪的 `plan/抽取优化/` 文档与本轮无关，保留本地。原始付费调用账本、数据库dump、用户会话和.env不纳入Git。
- 同步：origin/main的3条新增历史与本地基线文件树一致，已fast-forward；95份目标文件已完成已知凭据/私钥扫描，无命中。提交主题采用 `feat(research): add durable recovery and verify P0 workflow`，推送回执以Git远端提交及本轮回复为准。
- 验证：沿用同一冻结运行代码已通过的check493项、前端lint/build及真实浏览器/独立审查证据；本轮没有重复付费验收或全量回归。提交前再核对task-gate与diff，保留warn/partial、流式性能与未验范围，不将行为验收扩展为研究质量全通过。

## 2026-12-05 P12 最终报告后追问补验（约定核心行为验收完成）

- 模式：Strict（累计付费额度接续、真实浏览器追问、完整目录回滚及独立只读审查）。本轮仅P0核心闭环；动态资料完整写入生命周期、Neo4j、生产部署继续未验收。详见 [补验结果](../../plan/archive/p0/p12最终报告后追问补验.md)。
- 授权/用量：用户另授累计60模型/24embedding，原44/2计入；新增10/1，累计54/3，每任务12不变。模型已知usage331194 tokens（54响应中53份已知）、embedding4131 tokens；中断流式usage及费用unknown，不提供准确率/成功率。账本同inode追加，冻结时历史前缀保持；不提交或推送。
- 工具：prepare冻结可配置额度及继承账本，真实启动按manifest读取且不能覆盖；保留flock、发送前预占/fsync、unknown/重试计额及坏账本拒绝。HTTP API、状态格式、生产调度和流式代码未改。
- 真实顺序：新包完整复制首轮538文件；实际Chromium确认父任务378f7bbf49f64c81b7dfb5f261841de2已completed后，选择三家公司summary笔记，同会话20261205_165015_80a803e6仅提交一次追问，新任务ff9e8513b0274664baece9a6918d6699最终completed/partial、verification warn。25个父依赖因同hash/同evidence_uid去重为24个对象，来源映射完整，父任务/原会话/用户会话保持。
- 语义：正常调度实际返回8条语义结果并进入候选合并；共享chunk_c085b27fab7e16be→CA53E0A0DB3→review/summary→最终E4可追溯，最终retrieval_agent仍import。7条独有语义候选未最终采用，只证明同任务真实语义与发布贯通，不声称独立增量贡献或所有检索器均产生证据。
- 中断恢复：大工作区流式每小块约3～4秒落盘，150字后SIGTERM等待超时，再SIGKILL；完整失败包与半稿保留。启动只标记，页面显式继续从generate_answer走既有非流式路径，仅新增1次模型；5份receipt、已提交查询/摘要及成功操作保持，unknown旧消费和新generation保留，最终10/12。流式慢/关闭等待列技术债务。
- 质量/读取：最终为核验降级后的原文摘录和明确缺口，不是完整比较研究质量通过；193当前对象/35稳定引用可核对，E2/E4/E5/E27原文200。刷新、快照、事件、导出和完成POST200不增加研究操作/attempt/调用；允许完成请求审计追加。专用库正文/向量全库身份保持，仅准备时轮换既有专用reader凭据，未收录/迁移或写共享/生产库。
- 验证：默认check493 passed（315.16s），前端lint/build及task-gate/diff通过；定向63 passed（19.91s），独立41 passed、8进程争额及半流/图恢复10 passed。独立真实审查通过依赖去重、193对象/82处原文哈希、语义血缘和恢复保持性。未重跑全量pytest/显式假服务e2e；图谱大chunk告警保留。
- 失败/回滚：首轮新测试同步HTTP预期错误、首轮check退出143、首次映射审计错误及回滚Python缓存断言失败均留日志，不算通过。停止后端后799文件全量备份/恢复；新兼容代码235文件、恢复flag false、付费key清空下实际Chromium验证blocked503、completed200、原文/导出200，新增调用0，原目录/备份不变，仅恢复副本完成审计增加。
- 持久证据：`/home/sanmu/.local/state/aika/p12/post-completion-20261205-01/`，主要见acceptance-core.json、recovery-preservation.json、readonly-idempotence.json、reviewer-actual-core.log、rollback-v2/rollback-browser-result.json、final-report.md及final-verification.json。API/Vite/浏览器退出，专用容器停止，卷及原dump保留。
- 下一步：本次约定P0核心行为闭环已验收；研究数值/时期与缺证质量问题、流式性能/关闭等待仍保留。动态资料完整生命周期、Neo4j、生产部署另行安排。下文为历史记录，不覆盖本节最新范围；后续付费仍须明确额度，不能清零账本。

## 2026-12-05 P12 真实集成（部分验收，按上限收尾）

- 模式：Strict（真实付费调用、专用数据库准备、核心恢复及回滚；独立只读审查）。业务为AI算力产业链证据投研；实际入口React/Chromium→FastAPI→QAEngine→默认LangGraph→专用PostgreSQL/CSV图谱/真实模型，CLI/MCP和离线夹具不代替该链路。
- 用户授权本轮相关付费服务及真实数据库写入，后明确**维持48次模型/24次embedding总上限，记录剩余未验收项**。实际44/2，每任务12上限不变；不再新增付费研究，不提交或推送，所有失败包保留。完整结果见 [P12真实集成结果](../../plan/archive/p0/p12真实集成验收结果.md)。
- 资料/环境：中际旭创、新易盛、天孚通信2025年报，截止2026-05-15；deepseek-chat、Qwen/Qwen3-Embedding-8B/2048维，固定供应商修订号未知，schema v3/runner v2/codec v1。只读复制原停止卷到新专用容器/库 `aika-p12-real-20261205-01` / `aika_p12_real_20261205_01`（55432）。预检仅在专用库修复3个不同正文块并重建向量；研究使用只读角色。原卷/原用户会话哈希不变，最终全检索库/向量身份一致，没有二次收录。
- 真实结果：最终bundle-06同会话第二轮任务 `378f7bbf49f64c81b7dfb5f261841de2` 完成三公司比较，verification=warn、outcome=partial；各公司仍显示真实维度缺口，未改成全部完成。6张最终原文卡带2025时期、发布/下载时间、PDF版本哈希和chunk/URL；207当前对象、47稳定引用可回查。数值表格单位/年份列及研发/风险缺口保留，不声称准确率或成功率。
- 恢复：查询阶段3份成功receipt后SIGKILL，重启/刷新只标记；显式继续从query_wave复用。完整草稿落盘后再次SIGKILL，从verify_answer继续，生成草稿始终1份，恢复至最终全部操作账本相等（模型10/12），新增模型0。停止专用DB后真实POST503，页面原因、保存成果及安全下一步可见；预算/attempt/对象不变。恢复DB并重启后端清理旧池后显式继续完成。完成POST200、SSE/导出/刷新不增加研究操作；新完成请求可追加请求审计，不能宣称整份会话文件不变。
- 本轮修正：静态原文注册日期/版本按report/chunk身份绑定；补检先计算可负担波次再预占，优先完全缺证公司；综合摘要在原上限内保留已接受的各公司代表原文。上下文预算包含省略审计，JSON无损压缩、同请求相等字段位置投影，保留差异/来源检查/原对象/缺口/最终硬计数。核验失败保存checks及不可继续的真实原因；未放宽模型上限或质量门槛。
- 实际验证：最新默认check **482 passed（322.29s）**，task-gate/diff、前端lint/build通过；最新打包定向34 passed（28.44s）；显式e2e9 passed（26.27s，为假服务测试，与真实浏览器分开）。独立审查核对6组相邻保持性、草稿/操作账本、全部对象及最终原文。最后一轮收尾文档窄复核因审查代理额度中断，未算通过；文档由主执行自查，59条相对链接及AST/JSON、shell、task-gate/diff检查通过。未重跑全量pytest；图谱大chunk和e2e两条websockets弃用告警保留。早期真实上下文/缺证失败、测试前置条件和回滚探针失败均留原日志。
- 调用：44次模型/2次embedding物理请求均有HTTP响应；已知usage模型222791 tokens、embedding3784 tokens，费用未知。embedding一次用于专用库修复，一次为bundle-03实际语义查询；**最终bundle-06未派发语义检索**，不能宣称所有检索器在同一最终任务贯通。
- 回滚：完整538文件复制到新backup/restored目录，保留兼容代码/依赖/资料与完整哈希。实际Chromium在新restored-v3副本、恢复开关false/付费key清空下验证新恢复503、完成200、原文/导出200；新增外部调用0，原目录及备份不变，恢复副本仅完成审计变化，研究/成果/预算不变。临时API/Vite/浏览器均退出，专用容器停止、卷及最终dump保留，不用旧备份覆盖新增数据。
- 持久证据：`/home/sanmu/.local/state/aika/p12/real-20261205-01/` 的 `acceptance-summary.json`、`physical-calls.jsonl`、`bundle-06/observation-selected-*`、页面截图/文本、`final-report.md`、`final-verification.json`、`rollback-v3-browser-result.json`、完整会话备份/清单、`clone-final-p12.dump`及兼容代码。初始准备包另在 `20261205-vfg2eolh/`，不是最新真实结果。
- 下一步/未验收：**真实集成部分验收，P0尚未全部闭环**。已做从blocked父笔记选择成果的同会话第二轮并完成；**最终报告完成后再选择成果追问未运行**，按用户决定保留为未验收。后续须另获额度授权，保留累计账本、另冻配置后补齐该顺序场景。动态资料完整写入生命周期、Neo4j、生产部署未验收。下文为各阶段历史记录，不覆盖此最新范围。

## 2026-12-05 P12（实施准备完成，真实集成待验收）

- 模式：Strict（恢复执行准入与回滚边界；独立只读审查及隔离恢复演练）。保留全部 P1～P11 既有改动，未调用真实模型/embedding、未连接真实数据库、未迁移/收录、未提交或推送，未改写历史实验结果。
- 业务/技术：AI 算力产业链证据投研；React→FastAPI 会话→QAEngine→默认 LangGraph 是本步链路，CLI 独立研究与 SQLite MCP 不是替代入口。完整操作、授权边界及核对口径见 [P12 真实验收与回滚交接](../../plan/archive/p0/p12真实验收与回滚交接.md)。
- 已实现：`QA_RESEARCH_RESUME_ENABLED=false` 默认拒绝新恢复，预检前/领取前均检查；受控关闭重启生效，不进入任务配置指纹，不升级状态格式。旧请求/完成结果仍幂等返回，关闭不写研究失败或新 attempt。关闭错误不查询来源快照，动态来源无客户端构造/泄漏；普通读取/导出的来源规则保留。公开 recovery/快照及前端历史事件合并保持关闭投影，新增 `CONVERSATION_DATA_DIR` 隔离目录。
- 工具：`scripts/verify_p12_integration.py` 提供本地 prepare、offline、完整目录 backup、观察及单独授权后的真实 API 验收进程。冻结中际旭创/新易盛/天孚通信 2025 年报，截止 2026-05-15；最终包 22 份资料/元数据文件，原 PDF 与既有 SHA-256 一致。记录代码/锁文件/运行期元数据、schema v3/runner v2/codec v1，模型 deepseek-chat、embedding Qwen/Qwen3-Embedding-8B（2048维）、CSV 图谱；供应商固定修订号未知。每任务12次模型，总包48次模型物理请求/24次embedding请求是待授权上限，本轮未消费。
- 真实入口安全边界：固定服务目的地、禁止重定向，物理发送前锁定/追加/fsync计数，unknown与重试不退额，跨重启不重置；专用本地 `aika_p12_*` 库只读事务，核对实际只读状态、三公司正文/页码/来源、指定embedding的ready且非空向量，以及全库版本/向量身份。暂停仅在验收进程包装，生产API无故障参数。**该真实入口未运行，外部链路行为未验收**。
- 实际验证：最终 `init.sh check` **469 passed（290.14s）**，task-gate/diff与前端lint/build通过；显式 e2e **9 passed（24.68s）**；工具CLI offline **30 passed（58.75s）**，保留JUnit及完整测试目录，均为假模型/检索。最终发布/工具定向21 passed（6.70s）；最后元数据冻结补充后工具14 passed（3.09s）。AST/JSON、shell及56条文档相对链接检查通过。未跑全量pytest；图谱大chunk和2条websockets弃用告警保留。
- 实际失败与修正：首轮check **1 failed/466 passed（294.37s）**，同步入口先读取任务破坏既有并发冲突优先级，已修复并保留原断言；第二轮 **2 failed/467 passed（314.25s）**，追问子任务与公司比较在旧5秒等待截止失败，未改动单例复测2 passed（11.00s），落盘最终均completed。仅这两场景改为有界30秒并增加状态诊断，其他等待仍5秒，生产预算/时限未改；最后重新完整check通过，不将前两轮算作通过，不能确认fsync为唯一耗时原因。
- 独立只读审查：发布/工具19 passed（5.46s）、原幂等/关闭/GET安全4 passed（3.67s）；新增暂停/资料版本与发布窄复核9 passed（3.55s），同步冲突1 passed（0.36s）；最后等待边界/空向量3 passed（11.82s）。另4子进程争用额度只预占1次，重建仍受限。发现并修复关闭响应意外构造引擎、并发暂停标记竞争和模板未冻结；当前范围无剩余阻断。
- 离线观察/回滚：8组SIGKILL/SIGTERM原始前后观察覆盖query_wave、verify_answer、publish与completed，记录假模型/读取实际次数、成功receipt复用、对象哈希、预算与引用；完整草稿不重生成，GET与完成请求不增加调用。source→backup→restored只在restored继续，原目录/备份哈希不变。实际用户会话目录另完整复制备份并核对全部文件，未在用户会话执行研究。保留开工baseline与兼容读取代码/依赖/资料资源，不含私有.env；兼容代码完整清单为 `compatible-code-complete.sha256.json`。
- 持久证据：`/home/sanmu/.local/state/aika/p12/20261205-vfg2eolh/` 保存原始失败/通过日志、offline-final/cases检查点与完整账本、调用/观察、用户完整会话备份及哈希、baseline、compatible-code和最终 `final-bundle`。工作副本 `/tmp/aika-p12-vfg2eolh` 不保证永久保留；早期准备包对应当时代码，保留原样，后续真实验收只使用最终冻结包或另建新包。
- 下一步：**离线机制已验证，真实集成待验收**。P0-1/P0-2/P0-3尚缺三公司真实浏览器→API→LangGraph→模型/embedding/实际检索、两类中断、受控专用服务故障及同会话追问证据；按P12文档另获模型/费用及专用环境授权后执行。真实调用本轮未运行，usage/费用未知，不提供成功率/准确率；动态资料完整写入生命周期、Neo4j与生产部署也未验收。回退先关闭恢复、落盘退出、全目录备份；新格式隔离，不交给旧执行器，不以旧备份覆盖新增数据。

## 2026-12-04 P11（既定范围完成）

- 模式：Strict（故障恢复状态、预算预占与来源脱敏；独立只读审查及隔离恢复演练）。保留全部 P1～P10 既有改动，未调用付费模型、未写共享数据库、未提交或推送，未改写历史实验结果。
- 业务/架构与矩阵：[P11 故障注入与定向回归](../../plan/archive/p0/p11故障注入与定向回归.md)记录会话 LangGraph、独立研究与 MCP 的边界，13 类必需场景对应可运行入口、样本、命令与实际结果。新增 31 项后端用例、2 项浏览器用例。
- 覆盖：三公司六个 join/review/补检边界，半流重建、完整草稿已提交但节点未提交、上限/管理去重/六类损坏隔离/独立研究无恢复资格；真实 TCP 子进程由消息接口创建任务，SIGKILL/SIGTERM 覆盖部分查询、完整草稿、发布前及 publish 后，另验证两次重启与重试耗尽。按对象 SHA-256、节点/查询/模型调用、计划 revision、引用、receipt 与完整操作账本核对，不要求模型文本逐字相等。
- 修正测试证明强度：共享假模型补 chat_text 计数；删除来源检查在业务返回后断言全部实际模型入参，防止内部 assert 被回退吞掉；损坏注入避免 stale/running 掩盖目标原因；正常子进程关闭必须回收且 live_workers=false。新旧格式角色重启分开，原去重、迟到与脱敏安全断言保留。生产状态机/API/预算规则未改。
- 实际失败与修复：首轮完整定向 447 passed/1 failed（292.62s），既有三公司测试在 10s 完成等待处超时，最后进入 verify_answer、无 last_error。单例及 P0 基线复测 9 passed（27.04s）；仅将测试等待改为有界 30s 并增加诊断，未改生产查询时限或预算。原日志保留，不将其算作通过。
- 最终验证：完整定向 **448 passed**（292.02s）；默认 `init.sh check` **448 passed**（292.30s）且 task-gate/diff、前端 lint/build 通过；显式 `init.sh e2e` **8 passed**（22.63s）；离线全量 **924 passed、9 skipped**（306.11s）。全量跳过 1 项未显式启用的破坏性 PostgreSQL、8 项未设 URL 的浏览器，后者已由显式 e2e 覆盖。保留图谱大 chunk 和 2 条 websockets 弃用告警。
- 门禁：默认 check 增补新恢复文件及 agent_phase3/agent_verification/research_agent/agent_tasks；offline 额外清空 EMBEDDING_API_KEY。浏览器验证实际页面计划更新、双击继续、断线游标 3→7、草稿替换及旧快照；全部 API 拦截与仅 status/examples 模拟、其余转发本地假服务的 HTTP 用例分开标注。
- 独立审查：预算/迟到/脱敏 5 passed（0.97s），半流/管理/损坏隔离/来源删除 9 passed（20.30s），最终模型入参窄复核 1 passed（4.32s）；最后静态核对矩阵与启动 watcher，无剩余阻断。30s 测试等待调整也已独立核对，不能确认 fsync 是唯一耗时原因。
- 恢复/回滚：source→backup→restored 完整复制，仅 restored 继续，原目录/备份哈希不变。16 份最终观察样本、完整命令/退出码、JUnit、调用日志和聚合记录位于 `/tmp/aika-p11-a_noxmna`；开工代码副本为其 `baseline/`，临时目录不保证永久保留。本轮启动的 Vite 已关闭，不覆盖原会话、不删旧事件、不交给旧版本执行。
- 边界：以上仅为离线假模型/检索器、真实本地进程/HTTP 与浏览器机制验证；真实外部模型、PostgreSQL 动态资料全生命周期、embedding、Neo4j 和完整部署链路仍待 P12，P0 整体未验收。本轮全量后仅更新记录和静态核对，无新的业务代码改动。

## 2026-12-04 P9 + P10（既定范围完成）

- 模式：Strict（恢复并发、事件一致性及公开数据边界；独立只读审查与隔离恢复验证）。用户确认本轮合并 P10，消息摘要＋现有详情侧栏，成果选择复用输入框。
- 保留全部 P1～P8 既有改动；未调用付费模型、未写共享数据库、未提交或推送，未改写历史实验结果。
- 后端：统一 public_conversation/snapshot 投影；新增研究快照/公开成果读取，补齐 P8 POST resume 的快照与可读冲突/失败；GET 只读订阅改名但 URL 不变，来源检查不走 KnowledgeBase.recover。404/409/422/503 分别覆盖访问范围、版本/有效性冲突、非法参数和服务不可用。
- 原子事件：每次 revision 提交追加 research_state，计划/manifest/引用/报告指针追加索引差异；任务事件携带 status/outcome，seq 跨 attempt 递增，先保存后订阅。停止状态发送 research_snapshot/final；final 不代表研究成功。历史事件不改写，初始 revision=0 由快照表达。
- 来源与导出：公开投影隐藏图 DTO、操作输出、客户端/配置和凭据；按成果依赖闭包判定有效性，保留独立有效成果，历史撤销来源不永久隐藏重新生成的有效报告。导出含计划、引用、失败、恢复及导入记录；历史上下文仍仅 completed，删除还检查尚未退出的 worker。
- Web：快照后订阅、task+seq 去重、缺失 revision 重新取快照、generation_id 草稿替换、旧快照/旧 final 防护；订阅持续到 final，导航世代隔离迟到响应。摘要/计划卡片/按需成果/稳定引用/来源时间/缺口、继续与重新提交分离、网络未知同 request_id 核对、选中成果另建任务及父来源记录。
- 最终验证：默认 `init.sh check` **377 passed**（155.15s），前端 lint/build 通过；协议定向 **16 passed**（6.71s），显式浏览器 `init.sh e2e` **6 passed**（16.94s）。浏览器包含真实本地 HTTP + 假模型/检索 + 实际 LangGraph 的继续与 terminal/final 分块；刷新不增加模型/检索计数。
- 全量边界：离线全量 **892 passed、7 skipped**（179.66s）；跳过 1 项需显式开启的破坏性 PostgreSQL、6 项未设置浏览器服务的用例，后者已由上述显式 e2e 覆盖。全量之后增补历史失效源边界及报告指针/outcome/路径校验，分别由最终协议 16 项、默认 377 项及浏览器 6 项覆盖，未再次重跑全量。shell/编译/JSON、52 条文档相对链接、task-gate 与 git diff --check 通过。
- 独立审查：两轮只读审查、独立协议 15 passed（4.60s）、Node 缺版本/旧版兼容探针通过，已修复来源异常漏判、脱敏事件结构、终态提前取消、导航竞态及凭据字符串；范围内无剩余阻断。后续报告指针/outcome 与参数边界由最终回归覆盖。
- 恢复与回滚：协议用例 source→backup→restored 完整复制并核对原目录/备份字节、恢复后的公开快照；既有 P8 子进程备份恢复继续用例仍在默认 check。改动前代码副本 `/tmp/aika-p9-baseline-5idbim73`，临时目录不保证永久保留；不覆盖原会话、不删旧事件、不交给旧版本执行。
- 边界：浏览器/HTTP 使用本地假服务，不是真实外部模型/数据库完整验收；图谱包体积和 websockets 弃用告警保留。P11 完整故障矩阵与 P12 真实外部服务贯通未宣称完成，P0 整体仍未验收。

## 2026-12-04 P8 服务生命周期与恢复状态（既定范围完成）

- 模式：Strict（恢复领取、关闭与持久化隔离涉及核心执行状态；独立只读审查及隔离备份恢复演练）。
- 目标：本地启动扫描、受管恢复 worker、优雅关闭与最小 POST resume；完整事件协议/Web 按钮留 P9/P10。
- 保留现有 P1～P7 全部改动；不调用付费模型、不写共享数据库、不提交或推送。
- 已实现：lifespan 本地扫描后开放准入，按请求延迟构造引擎；逐任务中断/unknown 与损坏只读隔离，列表 recovery_diagnostics，初始 DTO 可继续、无检查点明确重新提交。公开派生 interrupted 与 stored_status 明确区分磁盘原状态，保留兼容原因与旧失败。
- 恢复：最小 POST resume；只读预检→runtime 准入锁/会话锁 CAS 领取→唯一受管 worker。turn.resume_operations 只追加参数/原 attempt 关联/失败审计，同请求变参 409，活动同基线复用，旧版本带 current，completed 不重开；预检失败不创建 attempt，启动失败立即关闭新批次，补偿无法落盘则 persisted=false/停止该会话准入。
- 关闭：会话/图流式线程、查询池、预检及资料处理均受管；停止准入和后续物理请求、同步保存最近已提交检查点对应的 interrupted，再等待执行退出后关闭资料服务/引擎。来源查询改为只读检索存储，不触发 KnowledgeBase.recover。未收到响应保留 unknown，不声称恢复半节点。
- 当前验证：最终默认 `init.sh check` **361 passed**（121.11s），web 未改动跳过 lint/build；兼容/恢复定向 **66 passed**（9.42s）。最终离线全量 **877 passed、3 skipped**（134.92s）；跳过 1 项需显式开启的破坏性 PostgreSQL、2 项浏览器服务。`git diff --check`、编译、shell/JSON 与 42 条文档相对链接检查通过。规划阶段 124 passed 仅为基线。
- 独立只读审查：最终窄复核 **49 passed**（43.30s），资料线程纳管、预检等待、同步关闭的原故障探针重跑通过，范围内无剩余阻断。实施中修复同步关闭竞态、失败补偿吞错、completed 请求未绑定参数、损坏元数据读崩、管理写入安全提示等；后续兼容原因优先级及额外损坏/预算/待启动关闭边界经自检与最终默认门槛覆盖。
- 真实本地进程：SIGTERM/SIGKILL 各覆盖部分查询、完整草稿后、发布前，重新启动 lifespan 后 ASGI POST resume；7 项含隔离备份恢复通过。调用计数证明成功查询 A 只读取一次，未返回 B 共两次；完整草稿不重生成，核验后不再模型调用。对象哈希/预算保留，关闭记录均无活动 worker。
- 恢复演练：临时 source→backup→restored 完整复制，恢复前全部文件 SHA-256 一致；仅 restored 继续，source/backup 字节不变。可复现入口 tests/test_service_recovery_process.py::test_service_backup_restore_preserves_original_directory；临时 pytest 目录不保证永久保留。
- 边界：全部为离线假模型/检索和本地真实进程/ASGI 机制，不是部署网络、真实模型/数据库/浏览器验收。完整 P9 事件/成果读取协议与 P10 Web 按钮后置；P0 整体未验收。

## 2026-12-03 P7 从已提交阶段继续执行（既定范围完成）

- 模式：Strict（图执行检查点、恢复入口和来源失效转换涉及核心状态；独立只读审查及隔离恢复演练）。保留 P1～P6 全部既有改动，未提交或推送。
- 交付：schema v3/runner v2、codec v1，应用层检查点沿用会话 JSON 单一权威和 StateGraph；START 按 next_node 进入原节点，verify_answer→publish→END。创建任务前冻结历史与导入输入；内部 execute_research_checkpoint 同步接续，不重新提交原问题，不创建恢复 worker/HTTP/Web 入口。
- DTO：逐类封闭 JSON codec 校验类型、必需字段、身份/配置/位置、有限数值；检索状态、结果、候选、证据及导入大字段分为私有不可变对象，manifest/依赖/哈希约束引用，不能公开读取或选择内部图对象。运行期工具、协调器、客户端、session、锁、回调和时钟重新构建，累计耗时与历史诊断接续；旧 v1/v2 只读保留，不自动转换。
- 原子性：节点内计划/provenance 暂存，成果/DTO 先落对象，再同锁提交检查点、归并后的计划 revision 与完成事件；预算/逐路 receipt 不被旧快照覆盖。恢复调度前排除合法成功查询，不启动其查询 worker 或补造执行事件；按 assignment ID 稳定合并。图内 publish 原子保存最终 turn/result/报告指针/outcome/终态与完成事件，图外不再二次发布或修改结果。
- 来源：专用 invalidated_artifacts 转换只撤销来源/依赖/receipt 关联的受影响完成项，保留旧对象、预算、轮次、receipt、E 编号及执行历史。按用户选择默认用有效证据生成缺口报告，不自动补检；尚无可核验证据时保存失效/缺口并 blocked，不能发布。资料服务 unavailable 不误判删除。旧 attempt 的节点、事件、流式队列/delta、模型/查询回调均拒绝越权回写。
- 验证：最终 `init.sh check` 退出 0，**327 passed**（89.25s）；离线全量 **843 passed、3 skipped**（100.89s）。跳过 1 项显式破坏性 PostgreSQL、2 项浏览器服务；Web 未改动，跳过 lint/build。初轮 322/838 通过后增加引用/早期来源失效故障用例，再以上述最终结果复核。shell/编译/JSON、文档相对链接与 git diff --check 通过。
- 真实进程机制：3 个独立子进程 SIGKILL/重启用例以 fsync JSONL 记录假服务调用；完整草稿后只核验，核验后只发布；并行 A receipt 已提交/B 查询中中断，A 读取总计 1 次，B 总计 2 次且 unknown.r0→succeeded.r1，轮次保持 1，A receipt/成果哈希不变。另实际 StateGraph 覆盖初始及所有节点边界、来源删除/服务失败/坏引用、写入失败、预算与完整草稿保留；均为离线假服务，不是 HTTP 或真实模型集成。
- 独立审查：发现并修复来源恢复写失败遗留 running、首次执行遗漏冻结历史、导入 provenance 先于对象提交、缓存查询虚构执行事件；后续复核私有分片引用和来源失效保护，独立非法预算/执行计数变更探针被拒绝。最后坏引用/早期来源删除/恢复集成定向 **25 passed**（25.67s），无新增阻断。
- 备份恢复：完整会话目录 34 个文件复制到 backup，再恢复到独立 restored；恢复前 SHA-256 一致。恢复后从 verify_answer 完成、答案重生成 0 次、预占 6→6/12、固定引用保持；原目录与备份字节不变。记录 `/tmp/aika-p7-restore-ztp72zak/result.json`，临时目录不保证永久保存。不用旧备份覆盖新增用户数据，不把新格式目录交给旧版本执行。
- 下一步：P8 服务关闭/恢复 worker 生命周期，P9 HTTP/事件协议，P10 Web 继续与工作区。未调用真实模型/embedding/数据库/浏览器，未迁移、未改写历史实验结果、未提交/推送；P0 整体及真实贯通仍未验收。

## 2026-12-03 P6 持久化预算与操作账本（既定范围完成）

- 模式：Strict（跨批次预算预占、操作去重和管理副作用边界；独立只读审查及隔离恢复演练）。保留全部 P1～P5 既有修改，未提交或推送。
- 实现：schema v2、稳定操作键/物理调用 retry_index、prepared/succeeded/failed/unknown；模型调用前单独提交预占，存储锁内同时校验总额和冻结答案预留。预算适配器从账本重建，不采用新默认额度；规划/改写/摘要/生成/核验共用入口，关闭默认研究客户端隐式重发。失败与 unknown 不退还；未获得 usage/cost 保持未知。
- 查询与成果：逐路原子提交 typed DTO、来源依赖、receipt 和操作成功状态；空结果与网络错误分开，合法 receipt 跨 attempt 复用，同轮不重复记账，未完成读取最多重试一次。超时关闭所属未结算模型调用为 unknown，拒绝迟到结算；完整草稿复用，半草稿以新 generation_id 替换并重新计模型预算。本地 publish 对 completed 只返回现有最终成果。
- 管理：turn.management_ledger 记录正常授权分支写前登记和 ID/期望版本；结果不明 blocked/operation_outcome_unknown。恢复核对只有 get/哈希候选读取；候选不能证明意图或版本一致，不调用 create/retry/delete/start，不新增收录工具、数据库约束或迁移。错误脱敏并保留安全核对步骤。
- 兼容：schema v1 只读保留，不自动转换；内存读取投影允许读取/选择旧成果，不授予执行权限。完整图 DTO、恢复 worker/API 和 Web 继续仍待 P7～P10，不能将本步适配器/子进程账本验证称为整图恢复验收。
- 已运行验证：最终默认 check **236 passed**（35.01s）；离线全量 750 passed、3 skipped（50.03s，1 项破坏性 PostgreSQL、2 项浏览器服务未启用）。全量后增加 direct reserve 与超时迟到防护，相关定向 33 passed；最终账本关闭防护后预算/查询定向 **17 passed**（2.61s）。shell/编译/JSON、29 条文档相对链接和 git diff --check 通过，Web 未修改。
- 独立审查：复现并修复多适配器答案预留竞态、查询自身来源依赖、可见草稿清空、错误脱敏、source_deleted 分类及精确计数器恢复；独立最终预算/查询/管理 37 passed，无剩余阻断。超时迟到补丁独立窄复核 **7 passed**（1.19s），无新增阻断；按审查建议增加已关闭账本状态检查，避免保护依赖内存超时集合，再由最后 17 项定向覆盖。
- 恢复演练：临时目录创建预算/成果、关闭 attempt，完整复制会话目录至 backup，再恢复到独立 restored；文件 SHA-256 完全一致，累计预占 1、余额 7 保持。记录 `/tmp/aika-p6-restore-2vvpqcx3/result.json`；原目录和备份未覆盖，临时目录不保证永久保存。真实子进程 SIGKILL 后多次扫描/重建也已纳入测试。
- 未执行：真实模型/embedding/数据库/浏览器集成、数据库迁移、历史实验改写、提交/推送。本轮只验证离线机制；P0 真实贯通仍待后续。

## 2026-12-03 P5 工作区、稳定引用与按需上下文（既定范围完成）

- 模式：Strict（核心状态、来源删除和模型输入边界；独立只读审查、隔离恢复演练）。保留全部 P1～P4 既有修改；用户已授权本任务模型和相关数据库操作，未提交或推送。
- 范围：默认 LangGraph 普通研究会话现在创建 `turn.research`；任务级适配器接计划、原文证据、结构化笔记、缺口、草稿、最终报告及阶段/receipt，先落对象再提交事件。使用已有模型预占/结算接口；P6 新账本语义和 P7/P8 图执行恢复仍后置，P5 中断不声称可恢复执行。
- 引用：UID 绑定原始定位、版本/片段哈希和页段，原文对象与来源索引分别保留；E 注册表只追加且提交时重算原文 UID。生成、摘要、按 UID 原文核验、JSON/Markdown 导出共用映射；派生 dossier/GraphRAG 不进入证据，Claim 只用有定位的 evidence_span。
- 上下文：按计划项/依赖读取成果，原文去重；不隐式注入历史报告，追问仅用必要的上一研究目标。所有默认图模型入口都检查最终请求，依次移除历史、结构投影非当前笔记和整条低相关证据；确定性重装不额外调用模型，仍装不下则 blocked/context_budget_exhausted 并保存缺口/诊断。默认 P0 保守窗口配置 32768、输出至少 4096、协议开销 1024、余量 2048，可用环境变量配置；未知模型窗口不声称精确 token 限制，匹配 tokenizer 可注入，否则 estimated。
- 摘要与来源：抽取式公司笔记检查引用/原文/数值单位/日期/未解决项，再沿用现有语义检查；未核回退结构化证据。递归登记查询/派生成果的动态来源依赖；已删除或无法核验时阻止缓存输入并整体隐藏派生输出，更新版本保留旧时间并标 stale。原始图谱记录不再绕过 manifest 拼入 P0 生成。
- 复用：消息请求可显式传 source_task_id + 非空 artifact_ids；只允许同会话非运行父任务和选中成果的必要依赖，创建新任务、记录父引用与本地映射并重新核验；父任务字节/状态不变。没有任意磁盘路径、跨会话记忆或新的选择界面。
- 最终验证：`init.sh check` 退出 0，**198 passed**，web 未修改跳过 lint/build；离线全量 **714 passed、3 skipped**（44.09s；1 项需显式破坏性 PostgreSQL 开关，2 项需浏览器服务）。最后统一 source_title 来源别名后定向 **2 passed**，`git diff --check`、shell 语法及 41 条文档相对链接检查通过。包含模型计数器不可用、低相关证据整条移除、坏注册表导出、嵌套/多来源失效、冲突条件、幂等导入、原始图谱旁路、关闭开关与中断迟到回写测试。
- 独立审查：多轮只读审查实际跑 38 项、2 项及最终 3 项窄回归；修复来源依赖漏记、派生内容误作证据、导入父 E 命名空间、来源元数据、错误原因、候选反向拼回、相关性排序、空哈希覆盖、原始图谱旁路及旧导入依赖丢失。最终审查范围内无剩余阻断；收尾别名集合/损坏登记/冲突笔记另经 3 项和 2 项独立窄回归复核。
- 真实集成：API（ASGI）→默认 LangGraph→实际 PostgreSQL（6189 块）→deepseek-chat，首轮单公司与选中摘要追问均 completed，父任务不变、导出成功。限定 RAG 检索、无 embedding/浏览器，每任务模型调用上限 3；两轮各 3 次，核验均 warn，保留数值核验缺口，不能称完全通过质量核验。该次记录 `/tmp/aika-p5-real-complete-C8xyF3/run/integration.json`。
- 调用与失败如实保留：本次实施累计实际模型 HTTP 请求 **24 次**（8+8+2+6）；前三次分别暴露引用接线错误和预算阻断，均保留原结果，未改写失败记录。本次继续时 Docker 一度不可用，启动需 sudo 密码；用户启动服务后恢复，预检失败未产生模型调用。实际两轮成功使用 65536 的显式测试上限，最终估算最大 46674/44764（可用 56320）；4 个可得 usage 样本中 UTF-8 字节估计/实际输入 token 为 3.214～3.510，无低估，流式 usage 不可得、费用未知。
- 回滚/恢复演练：离线端到端用例和实际成功工作区均复制整个会话目录到 backup，再恢复到独立 restore，核对全部文件 SHA-256、两任务注册表和累计账本；原目录/备份字节不变。实际记录 `/tmp/aika-p5-restore-il9uph0v/restore.json`，临时目录不保证永久保留。`QA_RESEARCH_WORKSPACE_ENABLED=false` 可停止新 P5 工作区创建，既有成果保留可读；不把新目录交给旧版本写入。
- 边界：真实验收未覆盖完整三公司多检索器浏览器链路，早期真实三公司请求的失败/预算限制未美化；三公司机制仍由冻结离线样例验证（11/12，仅 C 风险缺口）。未做数据库迁移、业务资料写入、真实 embedding/Neo4j、进程重启后图继续、提交/推送。后续按 P6～P10 推进，不宣称 P0 整体完成。

## 2026-12-02 p4 持续研究计划

- 模式：Strict（持续计划/覆盖判定与 P3 持久化边界涉及核心状态；独立审查及临时目录恢复演练）。
- 目标：按请求维度逐公司/时期核验，真实 assignment 关联交付计划，缺口定向补检及去重、16 项上限、部分比较；接当前 LangGraph 运行期计划与结果诊断，完整恢复 worker/API 仍留后续。
- 基线：相关 planner/协调/三公司/P2/P3 回归 97 passed；保留现有全部修改及冻结夹具，仅离线临时目录验证，不调用付费模型或真实数据库，不提交/推送。
- 已完成：`research_plan.py` 的确定性交付计划、逐公司/时期/请求维度矩阵、真实 assignment 多条目关联、starts/results/review reducer、稳定缺口去重、有界补检与部分比较；默认 LangGraph 使用运行期计划，最终诊断含 research_plan/research_progress（完成项/总项/缺口，不提供百分比）。新增字段有兼容默认值，路径 ID 校验不放宽。
- 覆盖与约束：复用年报比较、研发及数值核验，绑定实际数值行的公司/年份/单位/合并口径、叙述句局部年份；保留原始业务表格结构，稀疏表缺值不挪用上年金额。显式比例保留资本化/总投入/费用分子，单问资本化率不强加未知指标或金额。未知日期/数值格式保留缺口，未来已知发布日期候选排除；补检不能改写原目标或清空公司过滤。
- 执行：默认 16 项，轮次取 max_steps 与补检上限+1 较小值，共享模型预算及超时限制继续有效；相同输入无新增相关证据停止重查。receipt/结果只登记成果，review 决定公司完成；compare 须依赖 available 结果及明确缺口，partial 不伪造公司完成，最终选证损失进入报告限制和进度。
- 验收：冻结三公司资料/配置/评分口径未改；真实离线组件在两轮中自动补得 B 收入，独立证据为 **11/12**，仅 C 风险缺口；A/B completed、C blocked、compare completed/partial，进度 **4/6**。更新 P1 现状探针以反映新执行行为，历史结果与哈希清单未改写。
- 验证：新增 `test_research_plan.py` **44 项**（含查询错误/真实超时迟到、最终选证缺口、比例分子与资本化率）；已加入默认门槛。最终 `init.sh check` 退出 0，**168 passed**，web 未改动跳过 lint/build；最终离线全量 `pytest -q -rs` 为 **684 passed, 3 skipped**（27.08s）。跳过：1 项需显式开启的破坏性 PostgreSQL 测试、2 项需浏览器服务的测试。`git diff --check`、shell 语法和 16 条文档相对链接检查通过。
- Strict 独立只读审查完成：修复并复核年度错列、金额/比率单位、合并表上下文、局部叙述年份、依赖成果可用性、最终选证缺口、补检静态定义、公司范围和比例分子等问题；中途不匹配的旧行为/故障断言均已按最终语义复测。审查方核心定向 159 passed，最后比例补丁定向 **58 passed**，无剩余阻断发现；主执行最后相关定向 121 passed。
- 持久化/回滚演练：P3 适配先写成果再提交 plan/manifest/receipt；并发预占和 receipt 不被旧计划覆盖，失效 attempt/计划与磁盘错误拒绝且不前进。仅临时目录备份整个会话/工作区到隔离目录，恢复后核对计划、日志、引用和累计预算；原备份和原目录新增成果未覆盖。
- 收尾：持续计划说明、共同状态合同、ARCHITECTURE、D-021、PROGRESS、features F02 已更新；P4 完成。普通会话仍为旧格式，运行期结果诊断不是恢复权威；完整阶段 DTO/执行接续与 worker/API、Web 计划面板仍待 P7～P10，稳定引用/按需上下文接 P5。
- 未执行：真实 LLM/embedding/PostgreSQL/Neo4j、浏览器、完整图恢复 worker 的进程重启验收、付费/远程调用、提交/推送。历史实验资料保持原样。

## 2026-12-02 p3 原子检查点与工作区

- 模式：Strict（成果持久化、并发账本与删除一致性涉及核心数据；独立审查及临时目录故障/回滚演练）。
- 目标：会话 JSON 单一权威、不可变成果先写后引用、增量原子提交、明确损坏拒绝与显式删除重试；不接入恢复 worker/API。
- 基线：保留当前全部 P1/P2 未提交修改；实施前状态/存储/角色定向回归 60 passed。只用临时夹具，不调用付费模型或数据库，不提交/推送。
- 已完成：`research_workspace.py` 的规范 JSON 哈希对象、临时写入/校验/fsync/替换及路径校验；`research_checkpoint.py` 的 codec/类型化增量合并；Store 统一原子 transition、预算预占/结算、查询 receipt、阶段 checkpoint/plan revision 条件与 8 次本地 CAS 重试。旧快照保持严格 CAS，不覆盖新账本；完成事件与状态一起提交，缺对象/坏哈希/坏 JSON 拒绝恢复并保留文件。
- 生命周期：启动不清理 `.tmp` 或未引用对象；显式删除先写原会话删除标记，按 canonical ID 清理工作区及本会话根临时文件，最后删除 JSON。失败保留 pending/failed 标记、列表可见、再次删除重试；运行任务禁止删除，启动扫描不会自动清理。扫描失败有脱敏日志与本地 `recovery_diagnostics`。
- 验证：新增工作区/故障测试 39 项（含 6 个真实子进程 SIGKILL 边界），已加入默认门槛；更广定向回归 157 passed；最终 `init.sh check` 退出 0，124 passed，web 未改动跳过 lint/build；最终离线全量 `pytest -q` 为 **640 passed, 3 skipped**（27.31s）；`git diff --check` 与新增文件空白检查通过。早期 P2 索引夹具、阶段提交及 fsync 故障注入口径不匹配已修正，并以上述最终结果复核。
- Strict 独立只读审查完成，无剩余阻断。发现并修复别名删除漏清理、根临时文件残留、新目录同步与失败重试、深 JSON 隔离、阶段计划 guard、完成事件一致性及扫描失败可见性；审查方覆盖回归 104 passed，扫描补丁后状态/工作区 77 passed，最后目录同步补丁定向 3 passed。
- 回滚/删除演练：仅临时目录复制整个会话目录到备份，再恢复到另一个目录，核对原备份字节、manifest、哈希及累计预算；原目录的新结果未覆盖。临时会话删除故障/部分清理/JSON unlink 失败与重试通过，历史实验资料未触及。
- 收尾：状态合同、ARCHITECTURE、D-020、PROGRESS、features F02 更新。P3 完成；默认消息仍不自动创建 research，尚无图 DTO/节点接续、恢复 worker/HTTP 接口，不能宣称 P0 贯通。
- 未执行：真实服务 kill/restart 后的图执行接续、浏览器、真实 LLM/embedding/PostgreSQL/Neo4j、付费或远程调用、提交/推送。后续 p4/p5/p6 接计划/引用/上下文，p7 接运行器；接入方必须持久化预占后才调用模型，并在提交失败或不确定时停止后续节点。

## 2026-12-02 p2 共同研究状态

- 模式：Strict（新增共同状态模型及会话持久化校验，涉及核心执行与数据一致性；安排独立审查、临时目录回滚/兼容验证）。
- 当前目标：版本化 JSON 状态、研究计划/成果索引/预算、attempt 与 revision 提交隔离，以及旧格式与不兼容状态的只读边界；不提前实现图执行检查点或恢复 worker/API。
- 开工基线：`main` 落后 origin/main 3 个提交；已有 p1 的 HANDOFF/PROGRESS/init.sh 修改及 plan/、夹具/测试未跟踪文件全部保留；无暂存修改。
- 已完成：[P2 状态合同](../research-state.md)及 `aika/research_state.py`；会话 turn 可选 research，严格校验版本/分支/计划/引用/预算与历史错误，冻结公开配置及指纹，attempt/revision 隔离全部新格式执行提交；显式恢复仅转换状态与去重，不启动线程。旧格式不补造检查点；新格式扫描置 interrupted，不兼容/损坏文件只读；GET/导出附派生 recovery 信息。
- 验证：`tests/test_research_state.py` 新增 39 项，已加入默认门槛；主执行定向状态/会话/角色/API/p1 回归 75 passed；`./docs/project-tracking/init.sh check` 退出 0（task-gate、diff 检查、85 passed；web 未改动跳过 lint/build）。Strict 独立只读审查完成：修复并复核去重吞状态提交、旧批次预占结算、报告文本/草稿兼容、Markdown 配置只读口径等问题；审查者独立跑状态/存储/API，50 passed，无剩余阻断发现。
- 回滚验证：临时目录复制完整会话备份，扫描原目录后仅向另一个目录恢复，核对原备份字节及累计预算，保留原目录的新结果；未覆盖用户数据。不兼容版本/配置及损坏状态经读取、导出、扫描和写入拒绝后原文件字节不变。真实进程重启与图接续未验证。
- 收尾：ARCHITECTURE、DECISIONS D-019、PROGRESS、features F02 更新。F02 纠正为部分实现：事件重放可用，状态合同已落地，执行恢复不能标为已实现。
- 状态：P2 完成。用户已授权本任务数据库与相关 embedding 使用，但本步通过隔离离线测试完成，未调用数据库、embedding 或付费模型；未提交/推送，既有用户修改保留。
- 下一步：P3 成果字节/原子检查点与之后的运行器接入。当前正常消息提交仍不自动创建 research，默认执行路径仍按旧格式运行；没有 HTTP resume 或 worker 恢复。接入方必须传当前有效配置指纹；新预算的检索上限是含首轮的总次数，接现有补检上限 3 时需映射为 4。

## 2026-12-02 p1 执行路径与验收样本

- 模式：Explore（固化现状探针与合成三公司离线夹具；不修改业务执行或持久化逻辑）。
- 当前目标：核对会话、独立研究、MCP 的入口及存储边界，冻结 2025 年度、2026-05-15 截止的 P0 样本。
- 开工基线：`main` 落后 `origin/main` 3 个提交；用户已有 `HANDOFF.md` 未暂存修改和未跟踪的 `plan/` 两份文档，全部保留；无暂存修改。
- 已完成：[执行路径核对与验收样本](../../plan/archive/p0/p1执行路径与验收样本.md)，可执行 `tests/p0_harness.py`，冻结输入 `tests/fixtures/p0_three_company/`（含配置、资料、独立判定与 SHA-256 manifest），以及 `tests/test_p0_baseline.py` 四项现状探针与夹具回归；新用例已加入 `init.sh check`。只新增文档、测试及检查入口，不修改业务代码和公共 API。
- 结果：当前宽查询首轮 coverage/verification 均 pass，独立口径仅 10/12，缺 B 收入与 C 风险；单独定向检索 B 收入后的资料并集为 11/12，仅缺 C 风险，不能说成自动补检已实现。假模型调用 7 次，无降级回退或执行错误。P0 阶段恢复未实现；SSE 关闭及重放为迭代器级探针，重启为 `recover_tasks()` 方法级模拟，未做真实进程重启或浏览器断网。
- 验证（实际运行，offline 环境）：新增测试 8 passed；`pytest -q tests/test_p0_baseline.py tests/test_conversation_roles.py tests/test_conversation_store.py tests/test_centralized_multi_agent.py tests/test_agent_phase3.py tests/test_agent_verification.py tests/test_professional_qa.py tests/test_research_agent.py tests/test_agent_tasks.py` 为 90 passed；`./docs/project-tracking/init.sh check` 退出 0（task-gate、diff 检查、46 passed，web 无改动跳过 lint/build）。补充错误时期/公司归属断言后定向重跑新增用例，8 passed。首次新文件空白检查把 `git diff --no-index` 正常差异退出码 1 误判为失败，已修正检查口径。
- 复现：文档提供临时目录 CLI 命令；本轮最终产物 `/tmp/aika-p1-final-TDAGVI/run`，Python 3.11.15 / LangGraph 1.2.4，内含 baseline/result/model_calls 与临时会话；报告记录输入、锁文件及代码哈希，两次规范化输出一致。临时目录不保证永久保留。
- 状态：p1 完成；更新 PROGRESS 的样本冻结里程碑。没有业务功能状态变化，不把本步改写为恢复能力已实现，不新增生效架构决策或修改 features.json。
- 下一步：后续跨模块恢复与状态持久化实施切换 Strict，原因是涉及核心执行与数据一致性，须安排独立审查及回滚演练；恢复粒度为阶段和已落盘查询成果，不恢复线程、连接或半个 token。真实公司/资料及模型集成仍待后续验收。
- 未执行：全量 pytest、前端/浏览器、真实 LLM/embedding/PostgreSQL/Neo4j、付费调用或数据库写入、提交/推送；用户已有修改保留。

## 2026-12-02 P0 操作文档设计

- 模式：Explore（阅读业务与技术实现，设计 `plan/archive/p0` 操作文档；不修改业务代码、不执行模型或数据库调用）。
- 当前目标：为中断恢复、持续研究计划、研究工作区与长上下文管理设计共同状态与实施顺序，给出逐步操作和可检验的验收标准。
- 已完成：阅读 README、架构、质量边界及会话/研究/前端相关实现，新增 [P0 实施操作文档](../../plan/archive/p0/实施操作文档.md)，共 12 步，每步包含操作细节和验收结果（待实施条件）。
- 设计要点：会话默认 LangGraph 链路先贯通；以会话 JSON 为共同状态权威，成果对象先写后引用；显式阶段恢复与 SSE 重放分开；计划、稳定引用、按需上下文、预算账本、执行批次校验共同设计。独立研究入口等保留兼容边界，不宣称已支持恢复。
- 验证：文档 12 步格式与 17 条相对链接检查通过；`init.sh check` 退出 0（task-gate、diff 检查、38 passed；web 无改动跳过 lint/build）。首次格式检查因系统无 `python` 未运行，改用 `.venv/bin/python` 后通过。
- 下一步：按文档实施；核心恢复与持久化改动建议切换 Strict。此轮未实现业务能力，未运行真实集成、付费模型或数据库操作，未提交/推送；用户原有修改保留。

## 2026-12-02 对比研究

- 模式：Explore（只做架构与官方文档对照，不运行付费模型或修改业务代码）。
- 已完成：静态检查当前工作树的 Agent、会话、规划与上下文实现，并对照 Deep Agents 官方文档；结论在本次对话中。未运行真实集成或量化对照。
- 后续清单：根据用户要求整理到 [长程研究 Agent 优化清单](../../plan/长程研究Agent优化清单.md)，用于后续规划，不代表已立项或已完成。

更新时间：2026-11-30（Lightweight Harness V2）。本文件只保存最新状态；Harness V1 的旧规则与旧交接全文见 [archive/](archive/INDEX.md)。

## 当前目标

1. 把 Harness 从“阶段合同 + 独立审查 + 重复封存”改为轻量模式。
2. 把先前遗留的 RR-01 实验内容从本分支移除（该实验已迁到 `rr01/fix-qualitative-income-p2-20261130`）。

- 模式：Strict（改动约束任务执行、门禁，并删除大量历史文件）
- 状态：两项都已完成并验证，等用户复核

## 已完成

### Harness V2

- 根 [AGENTS.md](../../AGENTS.md)：目标级授权；Explore / Standard / Strict 三档；保留安全约束；普通任务不再要求独立合同、独立复审、多份证据封存。
- [docs/project-tracking/AGENTS.md](AGENTS.md)：保留全部架构约束，去掉 WIP=1、先写合同、强制独立审查。
- [QUALITY.md](../QUALITY.md)：按模式定义验证强度；区分阻断缺陷与技术债务；数据库与评测安全边界不变。
- [task_gate.py](task_gate.py)：只校验 ID 唯一、依赖存在且无环、状态合法、blocked 有原因、done 有证据、risk_mode 合法；删除 WIP、转换历史、`acceptance_contract`。
- [init.sh](init.sh)：移除 `verify-task`；`check` = task-gate + `git diff --check` + 定向回归，`web/` 有改动才 lint/build；新增 `web-check`。
- [features.json](features.json)：删除重复证据字段，改为结论 + 指针；任务新增 `risk_mode`。
- [DECISIONS.md](DECISIONS.md)：新增 D-018，逐条列出被替代的 V1 规则。

### 移除 RR-01

- 撤销 checkpoint `f0758d3`（原 HEAD）：删除 527 个新增文件（RR-01 审查/证据/合同、`aika/agents/research_review.py`、9 个 `test_rr01_*`、bad-case 分析、CE 计划、checkpoint 清单、`goldfish_review_report.md`），还原 30 个修改文件（`aika/api.py`、`aika/langgraph_runner.py` 等业务代码，README、.gitignore、compose、scripts），还原 5 个 `data/curated` 重命名。
- 工作树内容现在等于 `main` + 上面的 Harness V2，共 11 个文件不同。
- RR-01 实验完整保留在分支 `rr01/fix-qualitative-income-p2-20261130`（提交 `7007de6`，worktree `/home/sanmu/AIQASYS-rr01-p2`）。
- 索引已同步：`data/curated/*` 重新纳入跟踪（`main` 的 `.gitignore` 用 `data/*` 忽略它们，普通 `git add` 会漏掉，已用 `git read-tree main` 恢复）。

## 验证（本次实际运行）

工作目录 `/home/sanmu/AIQASYS`，分支 `checkpoint/rr01-offline-20261130`，未提交、未推送。

| 命令 / 检查 | 结果 |
| --- | --- |
| `git diff --stat main` | 只有 11 个 Harness V2 相关文件（+285 / −334） |
| `git diff --cached --stat main` | 同上；暂存区与工作树一致 |
| `git status` | 0 项未暂存；569 项已暂存（= 撤销 RR-01 + Harness V2）；未跟踪仅 `docs/project-tracking/archive/` |
| `init.sh check` | 退出 0：task-gate、`git diff --check`、定向回归 38 passed；`web/` 无改动，跳过 lint/build |
| `pytest -q`（全量） | **554 passed, 3 skipped**（20.29s） |
| `pytest -q tests/test_task_gate.py` | 4 passed |
| `bash -n docs/project-tracking/init.sh` | 退出 0 |
| `grep -r research_review` | 无残留引用 |
| 门禁负例：清单里 H02 改成 H01 | 退出 1，报 ID 不唯一、依赖环、未知依赖 |
| 门禁负例：两个 in_progress、无合同、无 history | 退出 0，确认 V1 约束已取消 |
| 文档相对链接检查 | 32 条，0 断链 |

未运行：前端 lint/build（`web/` 未改动）、`e2e`、`eval-smoke`。

## 下一步

1. 用户复核 Harness V2 口径，以及“已暂存”的范围（若同意即提交，不同意可 `git restore --staged .`）。
2. 需要时再开新的实验或功能任务；正式对照与付费运行前单独确认预算。

## 阻断

无。真实 LLM / embedding / PostgreSQL / 浏览器链路与正式量化对照属“未验证”，不是阻断项，需要时再安排。

## 本次未做

未改投研业务逻辑（RR-01 相关代码删除属于撤销，不是改写）、未调用付费模型、未提交、未推送。
