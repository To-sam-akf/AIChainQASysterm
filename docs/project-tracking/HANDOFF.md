# 当前交接

## 2026-12-05 GitHub 同步

- 模式：Standard（提交已验证工作树与文档，不改变研究行为，不新增付费或数据库操作）。用户明确授权本次提交、推送及编写message。
- 范围：P1～P12累计的默认LangGraph研究恢复、共同工作区/计划/预算、API/Web成果追问、测试与验收文档；两份未跟踪的 `plan/抽取优化/` 文档与本轮无关，保留本地。原始付费调用账本、数据库dump、用户会话和.env不纳入Git。
- 同步：origin/main的3条新增历史与本地基线文件树一致，已fast-forward；95份目标文件已完成已知凭据/私钥扫描，无命中。提交主题采用 `feat(research): add durable recovery and verify P0 workflow`，推送回执以Git远端提交及本轮回复为准。
- 验证：沿用同一冻结运行代码已通过的check493项、前端lint/build及真实浏览器/独立审查证据；本轮没有重复付费验收或全量回归。提交前再核对task-gate与diff，保留warn/partial、流式性能与未验范围，不将行为验收扩展为研究质量全通过。

## 2026-12-05 P12 最终报告后追问补验（约定核心行为验收完成）

- 模式：Strict（累计付费额度接续、真实浏览器追问、完整目录回滚及独立只读审查）。本轮仅P0核心闭环；动态资料完整写入生命周期、Neo4j、生产部署继续未验收。详见 [补验结果](../../plan/p0/p12最终报告后追问补验.md)。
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
- 用户授权本轮相关付费服务及真实数据库写入，后明确**维持48次模型/24次embedding总上限，记录剩余未验收项**。实际44/2，每任务12上限不变；不再新增付费研究，不提交或推送，所有失败包保留。完整结果见 [P12真实集成结果](../../plan/p0/p12真实集成验收结果.md)。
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
- 业务/技术：AI 算力产业链证据投研；React→FastAPI 会话→QAEngine→默认 LangGraph 是本步链路，CLI 独立研究与 SQLite MCP 不是替代入口。完整操作、授权边界及核对口径见 [P12 真实验收与回滚交接](../../plan/p0/p12真实验收与回滚交接.md)。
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
- 业务/架构与矩阵：[P11 故障注入与定向回归](../../plan/p0/p11故障注入与定向回归.md)记录会话 LangGraph、独立研究与 MCP 的边界，13 类必需场景对应可运行入口、样本、命令与实际结果。新增 31 项后端用例、2 项浏览器用例。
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
- 已完成：[执行路径核对与验收样本](../../plan/p0/p1执行路径与验收样本.md)，可执行 `tests/p0_harness.py`，冻结输入 `tests/fixtures/p0_three_company/`（含配置、资料、独立判定与 SHA-256 manifest），以及 `tests/test_p0_baseline.py` 四项现状探针与夹具回归；新用例已加入 `init.sh check`。只新增文档、测试及检查入口，不修改业务代码和公共 API。
- 结果：当前宽查询首轮 coverage/verification 均 pass，独立口径仅 10/12，缺 B 收入与 C 风险；单独定向检索 B 收入后的资料并集为 11/12，仅缺 C 风险，不能说成自动补检已实现。假模型调用 7 次，无降级回退或执行错误。P0 阶段恢复未实现；SSE 关闭及重放为迭代器级探针，重启为 `recover_tasks()` 方法级模拟，未做真实进程重启或浏览器断网。
- 验证（实际运行，offline 环境）：新增测试 8 passed；`pytest -q tests/test_p0_baseline.py tests/test_conversation_roles.py tests/test_conversation_store.py tests/test_centralized_multi_agent.py tests/test_agent_phase3.py tests/test_agent_verification.py tests/test_professional_qa.py tests/test_research_agent.py tests/test_agent_tasks.py` 为 90 passed；`./docs/project-tracking/init.sh check` 退出 0（task-gate、diff 检查、46 passed，web 无改动跳过 lint/build）。补充错误时期/公司归属断言后定向重跑新增用例，8 passed。首次新文件空白检查把 `git diff --no-index` 正常差异退出码 1 误判为失败，已修正检查口径。
- 复现：文档提供临时目录 CLI 命令；本轮最终产物 `/tmp/aika-p1-final-TDAGVI/run`，Python 3.11.15 / LangGraph 1.2.4，内含 baseline/result/model_calls 与临时会话；报告记录输入、锁文件及代码哈希，两次规范化输出一致。临时目录不保证永久保留。
- 状态：p1 完成；更新 PROGRESS 的样本冻结里程碑。没有业务功能状态变化，不把本步改写为恢复能力已实现，不新增生效架构决策或修改 features.json。
- 下一步：后续跨模块恢复与状态持久化实施切换 Strict，原因是涉及核心执行与数据一致性，须安排独立审查及回滚演练；恢复粒度为阶段和已落盘查询成果，不恢复线程、连接或半个 token。真实公司/资料及模型集成仍待后续验收。
- 未执行：全量 pytest、前端/浏览器、真实 LLM/embedding/PostgreSQL/Neo4j、付费调用或数据库写入、提交/推送；用户已有修改保留。

## 2026-12-02 P0 操作文档设计

- 模式：Explore（阅读业务与技术实现，设计 `plan/p0` 操作文档；不修改业务代码、不执行模型或数据库调用）。
- 当前目标：为中断恢复、持续研究计划、研究工作区与长上下文管理设计共同状态与实施顺序，给出逐步操作和可检验的验收标准。
- 已完成：阅读 README、架构、质量边界及会话/研究/前端相关实现，新增 [P0 实施操作文档](../../plan/p0/实施操作文档.md)，共 12 步，每步包含操作细节和验收结果（待实施条件）。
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
