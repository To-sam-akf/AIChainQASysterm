# 项目进度

更新时间：2026-12-13。本文件只保留里程碑级摘要；Harness V1 之前的逐次交付记录见 [archive/PROGRESS-20261130-v1.md](archive/PROGRESS-20261130-v1.md)。

| 日期 | 里程碑 | 结果 |
| --- | --- | --- |
| 2026-12-13 | 普通聊天模型回答离线交付 | 完成手册 P1～P9：独立无工具 LLM、有限上下文与预算、受管普通任务/SSE/幂等、取消/中断和错误 UI；check 退出 0（902 passed/1真实PG skipped，fault209 passed），最终定向98及浏览器15通过，lint/build通过。用户选择仅离线，P10不执行，真实模型0次；本地服务已加载，无提交推送。见[实施记录](../../plan/archive/ordinary-chat/实施记录.md)。 |
| 2026-12-12 | P16真实模型到浏览器实测 | 累计23模型/0embedding、usage148250 token，最高保守预占9.103512元，在原额度与截止内。1024截断首轮保留，4096复测两组模型stop正常结束，3334/3292字与事件/保存/HTTP/DOM一致。业务verify_answer因来源/答案缺口blocked，完整发布及任务耗时待验证；新副本430/150事件重连连续、GET不执行、恢复关闭503。见[P16报告](../../plan/archive/remediation-p16/report.md)。 |
| 2026-12-12 | P15独立审查与兼容回滚交接 | 修复Store正文/终态与发布合同绑定，独立反例闭环；最终定向467、TCP恢复11、浏览器12通过，lint/build通过；旧版拒绝新合同写，四开关重放/线程清理及完整新目录恢复保持。默认check仍被旧CSV空白阻断。见[P15报告](../../plan/archive/remediation-p15/report.md)。 |
| 2026-12-12 | P14逐项与组合统一复测 | 冻结114主轮45完整/69截尾，194有收尾记录及27,744原文件保持；原进程意外中断留证，5/s整块重采，旧4轮补充/中断缺9 trace单列。5/s C/D拖尾7.163→0.612秒（91.46%候选），完整消费仅1.77%；20/s C截尾无完整比例。SSE线程改善调度，通知本轮无吞吐收益，D继续默认关闭。工具8项通过，check仍被旧CSV阻断；见[报告](../../plan/archive/remediation-p14/report.md)。 |
| 2026-12-11 | P13独立小片段合并：C对照、D默认关闭 | Strict实现、独立审查及最终C/D各151项通过；64字符/100ms+原250ms sink，关闭尾部所有权/身份隔离保持。32轮状态/前缀核对、1706文件与182文件恢复保持；正式12轮9完整/3截尾，20/s D全排空而C均截尾，5/s拖尾2.896→1.033秒但完整消费仅0.51%改善；首批约100ms等待/超调保留，未评生产可用。check仍有旧CSV空白阻断；见[报告](../../plan/archive/remediation-p13/report.md)。 |
| 2026-12-11 | 持久化改进P11/P12：提交通知与尾部恢复 | Strict实现与独立审查通过；版本通知/1秒补读心跳、5秒尾刷和真实线程排空、generation隔离及完整流式输出复用。核心85项、最终fault188 passed、扩展831 passed/1 skipped、浏览器12项；182文件双副本/130 manifest及1700保护哈希保持。默认check仍被旧CSV空白阻断；最终fault和读盘诊断见[报告](../../plan/archive/remediation-p11-p12/report.md)。 |
| 2026-12-09 | 改进执行p9/p10：SSE线程调度与一致快照 | Strict完成；有界2线程/4队列/8连接，取消不提前归还运行容量；锁内独立JSON/健康前缀、锁外核验投影，增量保留实时来源脱敏。64短轮全排空，p9改善调度但拖尾上升，p10同期拖尾6.084→1.713/4.130→0.657秒，不外推完整长研究。81项组合、1孤立结果、162生命周期回归及独立600/2422组差分通过；182文件副本恢复和1662保护哈希保持。默认check仍被旧CSV空白阻断；见[报告](../../plan/archive/remediation-p9-p10/report.md)。 |
| 2026-12-09 | 改进执行p7/p8：Store局部复用与错误传播 | Strict完成；单点会话读取32→24/字节少25%，verify40/fsync32保持。正式56轮无运行错误，完整长轮8排空/16截尾，不评整体提速；取消/完整性/写入/unknown分开传播、计量尾部，同目录隔离未确认提交且不降级发布。最终fault129 passed/1093 deselected，独立审查无阻断，1619保护文件及182文件三副本核验保持。check仍被旧CSV空白阻断；未运行真实服务/提交推送。见[p7](../../plan/archive/remediation-p7/report.md)、[p8](../../plan/archive/remediation-p8/report.md)。 |
| 2026-12-09 | 改进执行p6：局部状态复用 | Standard完成event阶段判断与_invoke冻结配置的紧邻复用；8次event的state16→8/get24→16/会话decode40→32，verify/提交/fsync保持；8预热+24短重放全部正确，C拖尾仍约数秒，不评整体提速。directed740 passed/1真实PG skipped、fault93 passed（集合重叠），旧attempt/停机/CAS/并发及坏对象拒绝保持；1619保护文件哈希不变，check既有CSV空白阻断。见[报告](../../plan/archive/remediation-p6/report.md)，p7未实施，未调用真实服务或提交推送。 |
| 2026-12-09 | 改进执行p4/p5：覆盖优先选证与安全发布 | Strict完成统一 cell 支持补选/唯一支持保护、10,000 状态有界修复、卡片与完整请求 token 双预算、已有支持摘要复用及独立答案覆盖；新发布合同允许全研究项 completed 的真实 partial，拒绝伪造/漏挂 gap 和不安全答案。directed 723 passed/1真实PG skipped、fault 93 passed、最终当前源码82专项通过，集合重叠不相加；独立审查无阻断，45文件/43条目隔离恢复及1633历史/数据/fixture哈希保持。check既有CSV空白阻断，真实服务未验，详见[当前合同](../research-selection-audit.md#p4-最终选证与-p5-发布合同2026-12-09)及HANDOFF。 |
| 2026-12-08 | 改进执行p3：阶段审计持久化与按需查询 | Strict接入review/最终选证/最终请求、正式对象与来源解析、精确审计链及最终核验引用；新旧合同分离，内部查询+既有GET，普通SSE不解析审计正文且保留字节哈希。定向197、安全216、最终专项30及完整fault90通过（集合重叠），独立复审无阻断；182文件/176对象/1图的隔离恢复与原件哈希保持，阶段成本单列。默认check仍因既有CSV空白退出2；真实服务未授权/未验，p4/p5未实施。见[合同](../research-selection-audit.md)及HANDOFF。 |
| 2026-12-08 | 改进执行p2：覆盖与证据审计合同 | Standard新增独立v1模型、冻结要求/规则身份、六集合与投影一致性、原因码及上下文/独立答案核验校验；不接入运行器/写盘/发布。34新合同+52既有定向用例共86 passed，默认check既有CSV空白阻断；p1/历史/用户数据哈希不变，见[合同](../research-selection-audit.md)。 |
| 2026-12-08 | 改进执行p1：隔离与新驱动基线 | Explore完成完整会话/工作区备份与恢复闭包、新config/代码与数据pins、synthetic/历史夹具分离；12正式B/C轮中3完整/9截尾，C/B完整门槛不可判。15轮正确性及历史哈希、12防护反例、78定向测试通过；check既有data空白阻断。业务/历史原件不改、外部付费调用0，见[报告](../../plan/archive/remediation-p1/report.md)。 |
| 2026-12-08 | 改进方案操作步骤（未执行） | 新增[16步操作文档](../../plan/archive/long-time-research/持久化性能与研究正确性改进执行步骤.md)，每步含操作细节与验收成果；覆盖正确性、状态/SSE/合并分步复测、Strict审查与回滚及待授权真实确认。仅文档，业务/证据哈希保持；格式/链接通过，默认check既有空白阻断。 |
| 2026-12-08 | 持久化性能与研究正确性改进设计（未实施） | 完成[方案](../../plan/archive/long-time-research/持久化性能与研究正确性改进方案.md)：覆盖选证/上下文追踪、统一partial合同、局部状态复用、SSE有界异步与版本通知、未提交尾部/generation边界；I1～I7分步、Strict审查/回滚和定向矩阵。仅文档，业务与历史证据哈希保持；check既有空白阻断，真实验证仍未授权。 |
| 2026-12-08 | 性能验证P10：真实链路待授权 | 仅完成安排与状态收尾：真实全链路待验证、未授权/未运行，模型/embedding及费用授权0，不继承历史额度。未启动或重启服务/开启恢复/重提任务；后续专用目录与端口、请求前持久预算硬限额、HTTP/浏览器/可选代理与时钟误差、正文/恢复保护见[操作方案p10](../../plan/archive/long-time-research/恢复与持久化性能验证操作方案.md#p10按需安排真实链路确认)。P1～P9离线交付保持。 |
| 2026-12-08 | 性能验证P9：冻结门槛与最终诊断 | Explore归纳45实际轮次/36正式轮，确认受测持久化消费瓶颈及SSE竞争证据；D仅20/s前缀改善。C/B与D/C完整时间门槛因截尾均不可判，未评上线可用。唯一[report.md](../../plan/archive/perf-p9/report.md)配config/summary/trace，逐项建议附来源/持久化/恢复保护；5边界测试通过，check既有空白阻断。未改业务、未调用付费服务。 |
| 2026-12-08 | 性能验证P8：正确性、重连/中止与发布缺陷 | Explore完成60轮正文/历史/账本/对象/协议核对，正式C/D仅前缀、不评完整交付可用；D静态副本实际HTTP游标重连330事件/1424字符不变。99字符受控SIGKILL保留34、未提交丢65，非完整恢复；独立复现partial发布校验冲突不修复，权威文件不变。67 passed，check既有空白阻断；[报告](../../plan/archive/perf-p8/README.md)。 |
| 2026-12-08 | 性能验证P7：成本分解与单变量规模 | Explore完成B/C/D历史exclusive归因与trace映射；固定样本及synthetic事件/对象两轴共290计时，verify随引用对象增长、decode随事件增长，限制warm-cache。78 passed；check仍被既有数据空白阻断。C/D未记录读取总量，只给verify闭包推导下界。无业务优化/付费调用，见[报告](../../plan/archive/perf-p7/README.md)。 |
| 2026-12-07 | 性能验证P6：粒度与提交频率C/D | Explore完成12轮同期C/D，均按上限unfinished。20/s合并输出1811→696～698，同窗多保存中位860字、首次接收多约92毫秒，处理/校验/提交/fsync次数每原始片段降约六成；5/s不合并、无稳定吞吐收益，首次多约144毫秒。真实定时最大等待约162毫秒，超调保留。21732映射/7902已收原始片段核对通过，正式仅接收前缀验收；原件/P1～P5保持，check被既有数据空白问题阻断。未改生产逻辑，P7未执行。 |
| 2026-12-07 | 性能验证P5：活动HTTP SSE增量 | Explore完成3次心跳参照+12次同期轻量B/C。同窗口C−B保存侧锁等待中位+8.96秒（20/s）/+17.70秒（5/s），保存少1943/1915字；C六轮均unfinished，不估算完整排空。1517正文事件核对通过，服务端投影/心跳延迟显著可见、yield后本机接收很快；原件/历史保持，check被既有数据空白问题阻断。结果路径见HANDOFF，P6未执行。 |
| 2026-12-07 | 性能验证P4：持久化整体成本A/B | Explore完成18轮隔离真实文件对照；20/s A及时排空、正式B均180秒unfinished；5/s B均完成，排空中位1.13秒/范围0.67～33.44秒。最少计时B仍未完成，包装影响明显；完整正文/历史/引用对象及原件核对通过，check被既有数据空白问题阻断。原始与汇总见HANDOFF所列P4目录；P5～P10未执行，无真实模型/数据库/SSE。 |
| 2026-12-06 | 重构 p7～p10：普通运行器收敛、恢复兼容及显式模式/来源 | Strict完成：普通研究统一LangGraph、research/demo和按需服务准入、图谱无隐式切换；最终check 521 passed、1 skipped（真实 PostgreSQL；309.35s）。独立审查及完整目录恢复/回滚通过，旧缺身份任务只读；真实服务未重验，p11待实施。见[阶段记录](../../plan/archive/reconstruct/2026-12-05construct.md#p7p10-实施记录2026-12-06) |
| 2026-12-06 | 重构 p4～p6：测试/开发支持与共享运行器能力 | R2 完成，R3 的 p6 完成：测试工具导入归位、观察/备份脱离测试依赖、LangGraph 解除 legacy 继承；399 passed/7 浏览器 skipped、46 passed、153 passed，默认 check 498 passed。独立审查和新旧检查点隔离恢复/回滚通过；legacy/workflow 尚保留，真实服务未重验。见[实施记录](../../plan/archive/reconstruct/2026-12-05construct.md) |
| 2026-11-27 | 前端研究工作台重构与会话置顶 | 工作台、Inspector、置顶接口落地；图谱包体积告警保留 |
| 2026-11-27 | 功能二多 Agent 协作 AG-01～AG-07 | 已实现；真实 PostgreSQL 与模型闭环未验收 |
| 2026-11-28 | Brownfield Harness V1 | 统一入口、架构/质量/审计文档、功能清单与任务门禁 |
| 2026-11-28 | H01～H04 修复与两轮独立复审 | 数据库安全、评测门禁、安装器隔离、任务门禁 |
| 2026-11-30 | Lightweight Harness V2 | 取消阶段合同、WIP 与强制独立审查，改为目标级授权 + 三档风险模式 |
| 2026-11-30 | 移除 RR-01 实验残留 | 工作树回到 `main` 内容；RR-01 保留在 `rr01/fix-qualitative-income-p2-20261130` 分支 |
| 2026-12-02 | p1 执行路径与 P0 样本冻结 | [执行路径与样本](../../plan/archive/p0/p1执行路径与验收样本.md)及离线探针落地；逐公司缺口仍未闭环，未实现恢复，真实集成待验收 |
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
| 2026-12-05 | p12真实集成与回滚 | 实际Chromium→FastAPI→LangGraph→专用PostgreSQL/模型，两处SIGKILL恢复、DB失败503、安全下一步、完成幂等/重放、原文回查与关闭恢复的非覆盖回滚已验；44模型/2embedding，报告warn/partial；check482/e2e9，独立只读审查通过。用户维持48上限，完成后的再次追问未运行，语义成功来自较早未发布任务，P0仍未全部闭环。见[结果](../../plan/archive/p0/p12真实集成验收结果.md) |
| 2026-12-05 | p12最终报告后追问补验 | 约定P0核心行为闭环验收完成：completed父报告后选择成果、同任务真实semantic共享原文经合并/审核至E4、人工中断后显式恢复发布；warn/partial原文摘录及缺口保留。累计54/3（授权60/24），check493/定向63，独立审查及799文件回滚通过；见[补验结果](../../plan/archive/p0/p12最终报告后追问补验.md) |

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


## 2026-12-13 显式研究模式、短期记忆与成果读取完成（离线）

Strict：完成今日操作文档p1～p9；Web/API逐轮研究开关默认关闭，来源约束记忆与全会话成果身份冻结接入研究图，模型有界选节读取及原始证据/引用复用，完整请求预算与旧策略只读门槛保持。默认check884 passed/1 skipped、自动fault207 passed、全量离线1318 passed/15 skipped，Chrome14 passed，新专项29 passed，机制+TCP36 passed；集合重叠。独立只读审查无剩余阻断，隔离三目录恢复/已提交结果复用与原件字节保持通过。真实模型/embedding质量和费用对照未另行授权、未运行；未提交推送或替换主服务。配置、失败日志、回滚及限制见[实施记录](../../plan/archive/session-memory-and-answer-style/实施记录.md)、D-053与HANDOFF。

## 2026-12-14 动态知识库增量图谱收尾（隔离验收）

Strict：功能代码与隔离环境验收完成，用户决定按当前范围收尾。默认 check exit 0（定向 978 passed/26 skipped 619.20s、fault 209 passed 348.58s、web lint/build 通过）；隔离 PG14.2+Neo4j5.26 真实专项 22 passed（迁移/回滚/审计导出/批次回滚/丢回执/SIGKILL/删除撤审过滤/QA 证据卡/PG 只读角色）；浏览器 5 passed（列表三状态、390px）；离线动态图 76 passed/25 skipped；真实探针评分可复现（与归档报告字节一致）。真实模型质量、生产权限/网络、完整回滚演练与独立人工复核明确列为未验收，需另行授权。详见 HANDOFF 与 `plan/dynamic-knowledge-graph/实施记录.md`。

## 2026-12-14 自动接受策略、迁移回滚脚本隔离与独立抽取模型

Strict：修复回滚脚本误入 `db/migrations` 导致标准迁移会建表后立即删表的缺陷；回滚脚本移至 `db/rollback/`，迁移运行器在连接前拒绝 rollback 命名脚本并加目录守卫测试。新增 `KNOWLEDGE_GRAPH_AUTO_ACCEPT=true`（默认 false）在同一实体锁事务内自动接受通过原文校验的候选并写审计；新增 `KNOWLEDGE_GRAPH_LLM_*` 可单独指定抽取模型（回退 `LLM_*`）。默认 check exit 0（985 passed/27 skipped 672.04s、fault 209 passed 375.37s、web 通过）；真实双库 23 passed、离线动态图 81 passed/26 skipped。未调用真实模型/embedding，未提交或推送。

## 2026-12-14 动态图谱默认自动接受与统一视图

Strict：`KNOWLEDGE_GRAPH_AUTO_ACCEPT` 默认开启，通过原文/页码/区间哈希校验的候选在同一实体锁事务内自动接受并写 `policy:auto-accept-v1` 审计，支持 `KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES` 白名单与 `false` 回退人工审核。新增 `aika/dynamic_graph_view.py`，图谱浏览把当前 head 的已接受动态关系去重合并到 curated 视图（`origin=dynamic`），summary 报告 `dynamic_view` 状态；不修改 curated 文件。默认 check 退出 0：定向 992 passed/29 skipped（597.06s）、完整 fault 209 passed/1266 deselected（333.70s）、web lint/build 通过；离线动态图+检索专项 93 passed/29 skipped（1.24s）。新增真实 PG 白名单/统一视图用例因本机隔离服务已清理未执行。未调用真实模型/embedding，未提交或推送。
