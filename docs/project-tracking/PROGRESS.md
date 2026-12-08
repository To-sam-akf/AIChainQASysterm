# 项目进度

更新时间：2026-12-08。本文件只保留里程碑级摘要；Harness V1 之前的逐次交付记录见 [archive/PROGRESS-20261130-v1.md](archive/PROGRESS-20261130-v1.md)。

| 日期 | 里程碑 | 结果 |
| --- | --- | --- |
| 2026-12-08 | 改进执行p1：隔离与新驱动基线 | Explore完成完整会话/工作区备份与恢复闭包、新config/代码与数据pins、synthetic/历史夹具分离；12正式B/C轮中3完整/9截尾，C/B完整门槛不可判。15轮正确性及历史哈希、12防护反例、78定向测试通过；check既有data空白阻断。业务/历史原件不改、外部付费调用0，见[报告](../../plan/remediation-p1/report.md)。 |
| 2026-12-06 | 重构 p7～p10：普通运行器收敛、恢复兼容及显式模式/来源 | Strict完成：普通研究统一LangGraph、research/demo和按需服务准入、图谱无隐式切换；最终check 521 passed、1 skipped（真实 PostgreSQL；309.35s）。独立审查及完整目录恢复/回滚通过，旧缺身份任务只读；真实服务未重验，p11待实施。见[阶段记录](../../plan/reconstruct/2026-12-05construct.md#p7p10-实施记录2026-12-06) |
| 2026-12-06 | 重构 p4～p6：测试/开发支持与共享运行器能力 | R2 完成，R3 的 p6 完成：测试工具导入归位、观察/备份脱离测试依赖、LangGraph 解除 legacy 继承；399 passed/7 浏览器 skipped、46 passed、153 passed，默认 check 498 passed。独立审查和新旧检查点隔离恢复/回滚通过；legacy/workflow 尚保留，真实服务未重验。见[实施记录](../../plan/reconstruct/2026-12-05construct.md) |
| 2026-11-27 | 前端研究工作台重构与会话置顶 | 工作台、Inspector、置顶接口落地；图谱包体积告警保留 |
| 2026-11-27 | 功能二多 Agent 协作 AG-01～AG-07 | 已实现；真实 PostgreSQL 与模型闭环未验收 |
| 2026-11-28 | Brownfield Harness V1 | 统一入口、架构/质量/审计文档、功能清单与任务门禁 |
| 2026-11-28 | H01～H04 修复与两轮独立复审 | 数据库安全、评测门禁、安装器隔离、任务门禁 |
| 2026-11-30 | Lightweight Harness V2 | 取消阶段合同、WIP 与强制独立审查，改为目标级授权 + 三档风险模式 |
| 2026-11-30 | 移除 RR-01 实验残留 | 工作树回到 `main` 内容；RR-01 保留在 `rr01/fix-qualitative-income-p2-20261130` 分支 |
| 2026-12-02 | p1 执行路径与 P0 样本冻结 | [执行路径与样本](../../plan/p0/p1执行路径与验收样本.md)及离线探针落地；逐公司缺口仍未闭环，未实现恢复，真实集成待验收 |
| 2026-12-02 | p2 共同研究状态 | [状态合同](../research-state.md)、会话校验及只读兼容接点落地；通过独立审查，图检查点与恢复执行仍待后续实施 |
| 2026-12-02 | p3 原子检查点与工作区 | 不可变成果先写后引用、增量账本与 receipt、完整性拒绝及显式删除重试落地；SIGKILL 存储故障验证，图恢复 worker/API 待后续实施 |
| 2026-12-02 | p4 持续研究计划 | 默认 LangGraph 接入逐公司/时期覆盖、有界定向补检与 partial 比较；冻结三公司样例自动补 B 收入达 11/12，C 风险缺口保留；该阶段完整恢复当时待 P7 |
| 2026-12-03 | p5 稳定证据与按需上下文 | 默认会话接入工作区、稳定引用、来源有效性、摘要检查和同会话显式复用；离线三公司11/12，真实单公司RAG/模型两轮完成且保留数值核验告警；独立审查和隔离恢复演练完成，图执行继续与选择界面后置 |
| 2026-12-03 | p6 持久化预算和操作账本 | 冻结预算预占、跨批次操作键、逐路 receipt、草稿 generation 与管理只读核对落地；内部图恢复已接 P7，HTTP/worker 仍待 P8/P9 |
| 2026-12-03 | p7 从已提交阶段继续图执行 | 严格 DTO、显式入口、原子节点/publish 与内部同步接续；真实子进程验证并行查询/完整草稿/核验后恢复；来源失效默认缺口报告；HTTP/worker/Web 后置 |
| 2026-12-04 | p8 服务生命周期与明确恢复状态 | 本地扫描与损坏隔离、最小POST恢复与幂等领取、受管关闭落地；离线SIGTERM/SIGKILL后POST继续及备份恢复演练通过；完整P9/P10与真实服务验收后置 |
| 2026-12-04 | p9/p10 公开协议与研究工作区 | 只读快照/成果/事件、显式继续、统一脱敏、计划与工作区、成果追问落地；本地 HTTP/假服务浏览器验证通过，完整真实服务验收仍待后续 |
| 2026-12-04 | p11 故障注入与定向回归 | 13 类矩阵、真实 TCP kill/restart/POST 恢复、两次重启与页面草稿替换补齐；定向/check 448 passed、e2e 8 passed、全量 924 passed/9 skipped；独立审查与隔离恢复演练通过，真实外部服务仍待 P12 |
| 2026-12-05 | p12 发布控制、真实验收准备与回滚交接 | 默认关闭开关、隔离会话目录、冻结资料/代码/模板、物理调用跨重启上限、专用只读库验收入口及全目录非覆盖备份落地；离线机制已验证，真实集成待验收，P0整体未完成；实际验证见HANDOFF |
| 2026-12-05 | p12真实集成与回滚 | 实际Chromium→FastAPI→LangGraph→专用PostgreSQL/模型，两处SIGKILL恢复、DB失败503、安全下一步、完成幂等/重放、原文回查与关闭恢复的非覆盖回滚已验；44模型/2embedding，报告warn/partial；check482/e2e9，独立只读审查通过。用户维持48上限，完成后的再次追问未运行，语义成功来自较早未发布任务，P0仍未全部闭环。见[结果](../../plan/p0/p12真实集成验收结果.md) |
| 2026-12-05 | p12最终报告后追问补验 | 约定P0核心行为闭环验收完成：completed父报告后选择成果、同任务真实semantic共享原文经合并/审核至E4、人工中断后显式恢复发布；warn/partial原文摘录及缺口保留。累计54/3（授权60/24），check493/定向63，独立审查及799文件回滚通过；见[补验结果](../../plan/p0/p12最终报告后追问补验.md) |

## 当前未完成

- 本次约定P0核心行为闭环已验收；研究质量仍warn/partial，数值/年份/单位和资料缺口、慢流式/关闭等待保留。动态资料完整写入生命周期、Neo4j、生产部署未验收；精确范围见HANDOFF及P12补验结果。
- 正式量化对照与独立测试集（F08）：未开始，需单独授权。

## 记录方式

里程碑完成时在这里加一行；过程细节留在交接和归档，不再逐轮复制到本文件。

## 2026-12-06 重构 p11 完成

Strict：生成失败策略集中，正式研究不转模板，断流保存incomplete半稿/unknown预占，仅显式预算内重试；证据不足和核验收缩行为保持。独立审查及完整目录副本恢复通过。默认check551 passed、1 skipped（真实PG）312.19s，浏览器10 passed、2条现有依赖弃用告警。源码并行修补导致的首轮P0哈希失败保留，冻结后完整重跑通过。详见HANDOFF及重构p11实施记录；真实服务及部署回滚未验证。

## 2026-12-06 重构 p12 完成

Standard：QAEngine上下文、HYDE/检索、生成及答案图提取为四个显式依赖模块；内部消费者更新，旧方法/导入保持兼容。算法、提示、预算和恢复策略不变。49个迁移定义主体与六个核心入口保持性核对通过。最终定向172 passed35.83s，默认check597 passed、1 skipped（真实PG）313.41s；未跑真实服务/浏览器/全量pytest。基线两项p11遗留测试合同已修正，失败日志保留。详见HANDOFF和重构p12实施记录。


## 2026-12-06 重构 p13 完成

Strict：`aika/api.py` 按领域拆为 `aika/api_routes/` 七个路由模块，依赖/工厂/错误映射归 `api_deps`，脱敏与导出投影归 `api_projection`，SSE 归 `api_streaming`，资料命令归 `api_knowledge`；`aika.api` 只保留装配与兼容重导出。35 条路由及 27 个 OpenAPI path 集合与拆分前一致，88 个原顶层定义主体 AST 一致；六文件定向 93 passed，进程级恢复 47 passed，默认 check 598 passed、1 skipped（真实 PG）306.93s。未运行真实服务、浏览器或部署回滚，未提交或推送。详见 HANDOFF 与重构 p13 实施记录。


## 2026-12-06 重构 p14 完成

Standard：成果构建职责迁入 `aika/research_outputs.py`（29 个定义、30 个公开名字），旧 `aika/research_agent.py` 仅保留同一对象的薄重导出；任务执行与独立 JSONL 存储仍在 `aika/agents/research_agent.py`。QAEngine、agent_support、Core CSV 后端和测试导入改指新模块；SQLite/MCP 保留自身实现与轻量边界。29/29 定义 AST 一致，七文件定向 71 passed，QAEngine 消费者冒烟 16 passed，默认 check 599 passed、1 skipped（真实 PG）329.79s。未运行真实服务、浏览器或部署回滚，未提交或推送。详见 HANDOFF 与重构 p14 实施记录。


## 2026-12-06 重构 p15 完成

Standard：新增 `web/src/hooks/useResearchWorkspace.ts` 集中会话加载/切换、任务订阅、显式继续、成果选择与追问提交，`App.tsx` 2586→2267 行；`researchEvents.ts` 合并算法不变，request_id/seq/revision/sessionStorage 重试语义保持。`web-check` 通过；隔离 Vite + Chrome e2e 11 passed（2 条既有 websockets 警告，含新增切换只读用例）；默认 check 599 passed、1 skipped（真实 PG）320.64s。API 全部拦截，未运行真实外部服务，未提交或推送。详见 HANDOFF 与重构 p15 实施记录。


## 2026-12-06 重构 p16 完成

Standard：`App.tsx` 2267→277 行，展示组件按区域迁入 `web/src/components/`，共享格式化/标签/类型归入小模块；`styles.css` 按原顺序拆为 13 个组件样式文件并保持拼接字节一致。`web-check` 通过，隔离 Vite + Chrome e2e 11 passed（2 条既有 websockets 警告，28.62s）；GraphExplorer 1,509.01kB >500kB chunk 警告保留。未运行真实服务/Python check（仅前端改动），未提交或推送。详见 HANDOFF 与重构 p16 实施记录。


## 2026-12-06 重构 p17 完成

Standard：为 1044 项测试增加 core/offline/fault/browser/eval 分类（tests/conftest.py 单一映射，未分类 0；integration 保留为真实服务/浏览器 opt-in）。实跑 core 347 passed+1 skipped（16.13s）、offline 373 passed（120.43s）、fault 90 passed（183.95s）、eval 272 passed（14.12s）、database safety 14 passed。740 个顶层测试无重名，无安全合并/删除项；legacy 拒绝/兼容用例保留。README/QUALITY 增加分类命令与边界。未提交或推送。详见 HANDOFF 与重构 p17 实施记录。


## 2026-12-06 重构 p18 完成

Standard：`init.sh` 统一 smoke/eval-smoke/full-fault/category/check；daily smoke 仅离线 demo，QA/Agent 小样本诊断移至 `eval-smoke` 与每周/手动 quality-diagnostics workflow。check 在风险路径变更时自动追加完整 fault（本地与 CI 同一逻辑，`AIKA_DIFF_BASE` 传递 CI 基线）；CI 改为 check+smoke，不再重复跑 full pytest/task-gate/QA/Agent/单独前端构建。smoke、eval-smoke、category core（347+1 skipped 15.44s）、eval gate（13 passed）通过；调整后 check 599 passed+1 skipped（304.15s）后触发 fault 90 passed（182.52s），web lint/build 通过。未把诊断退出解释为质量通过；未提交或推送。详见 HANDOFF 与重构 p18 实施记录。


## 2026-12-06 重构 p19 完成

Standard：新增 `scripts/README.md` 分组入口说明；仅给 `migrate_postgres.py` 补安全 `--help`。README 明确轻量 MCP/完整 Web/开发/PDF 安装边界；optional dev 与 dependency-group dev 保留双入口，新增打包测试锁定同步；依赖版本与 uv.lock 未变，`uv lock --check` 解析 79 包通过。指定五文件 57 passed（0.61s）；六个脚本 `--help`、`aika --help`、`main.py api --help` 均退出 0；临时目录实际构建 0.1.4 sdist+wheel，wheel 含示例包/bundled skill/`aika` 入口与 dev/full/pdf extras，基础依赖仅核心三项。既有 `dist/` 未覆盖；未连接真实数据库/模型，未提交或推送。


## 2026-12-06 重构 p20/p21 完成

p20（Strict，离线）：最终 check 599 passed+1 skipped（358.39s）+风险触发 fault 90 passed（201.86s）+web build；全量离线 1033 passed、12 skipped（335.79s）；隔离 Vite/Chrome e2e 11 passed（30.40s）；备份恢复 2 passed；恢复/查询复用/来源失效/重复请求定向 61 passed（53.50s）。真实模型/数据库/Neo4j/部署未授权、未运行，整体保持待验证。p21：README/ARCHITECTURE/QUALITY/DECISIONS/HANDOFF/PROGRESS/操作步骤同步；S1/S2 与真实集成列为未完成项，未提交或推送。
