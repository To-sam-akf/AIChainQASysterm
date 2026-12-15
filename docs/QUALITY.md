# 质量与验证边界

本文件说明验证命令、安全边界和已知限制。带日期的历史结果只适用于其记录的代码与配置；任务进展记录保存在对应规格或实施记录中。

## 常用验证命令

按 Matt Pocock skills 中适用的工作流选择验证范围；下列脚本是仓库命令入口，不定义额外开发流程。

## 已观察到的真实边界

- 离线 QA 5 题 smoke 有告警；它是探索性程序评分，不是独立准确率。
- 前端 build 有图谱 chunk 大于 500 kB 的告警。
- 历史 P5 记录：实际 PostgreSQL 检索与外部 LLM 的 API 两轮研究/选定成果复用；配置为单公司、RAG 检索、每任务最多 3 次模型调用，数值核验保留 warn，不能据此宣称研究准确率或完整多检索器已验收。具体配置、失败与调用记录见 [旧交接归档](project-tracking/archive/legacy-harness/HANDOFF.md)。
- P12已运行真实浏览器三公司恢复链路及最终报告后的成果追问；补验同一子任务的真实语义结果进入合并候选，共享原文经审核至最终引用。流式过慢后人工中断、显式恢复完成，研究质量仍warn/partial；只验收约定的P0核心行为，不证明语义独立增量贡献或研究质量全通过。动态资料完整写入生命周期、Neo4j和生产部署未验收。
- 浏览器测试依赖单独启动的 Vite 与 Chrome/Chromium。布局和交互用例拦截 API；P9/P10 另含真实本地 HTTP + 假模型/检索器 + 实际 LangGraph 的继续用例，仍不是真实外部服务验收。
- 没有 Git 元数据的副本会让实验快照测试失败。

## 命令

`init.sh status|doctor|check|test|e2e|eval-smoke|eval-full|web-check|offline-api|web`；`setup` 安装锁定依赖。

- `check`：定向 Python 回归 + `git diff --check`；`web/` 有改动时追加前端 lint/build，并按风险路径追加 fault 类别。
- `test`：pytest 全量（外部集成按测试自身条件跳过），按需使用。
- `e2e`：需要 `AIKA_WEB_TEST_URL` 和浏览器。
- P11 恢复故障矩阵、真实 TCP 子进程边界及浏览器拦截范围见 [故障注入与定向回归](../plan/archive/p0/p11故障注入与定向回归.md)。恢复、覆盖/核验和独立研究兼容回归纳入默认 `check`；浏览器仍需显式 `e2e`。
- `eval-smoke` / `eval-full`：离线 demo/QA/Agent，不含付费 A/B/E/F 实验。
- 输出写临时目录，不迁移数据库。`check`/`test` 可能生成缓存与构建产物，介意时在隔离副本执行。

## 不可放宽的验证安全边界

- 离线命令显式清空 `TEST_DATABASE_URL`、`DATABASE_URL`、模型与 embedding 配置，防止 `.env` 把真实库带回来。直接跑 pytest 时，未显式启用破坏性测试也会清空数据库地址并禁用 PostgreSQL。
- 离线命令同时清空 `KNOWLEDGE_GRAPH_ENABLED`、`KNOWLEDGE_GRAPH_VIEW_ENABLED`、`QA_DYNAMIC_GRAPH_ENABLED`，防止本机 `.env` 的动态图/QA 动态读取开关泄漏进测试；`.env` 的其他键由 `setdefault` 保留，不会覆盖显式空值。
- 破坏性 PostgreSQL 测试默认跳过：只有显式 `--allow-destructive-postgres`，且启动前 `TEST_DATABASE_URL` 为本机、无 URL 参数、库名 `aika_test_*`，并显式提供名称不同且可解析的 `DATABASE_URL` 时才运行；普通目标未知或同名一律拒绝，即使主机或端口不同。名称检查不能证明库是空的，执行者仍须确认是专用临时库。本轮未连接真实数据库。
- QA CLI `--mode diagnostic` 只检查报告完整性，不把 fail/warn 当运行失败；`regression` 要求无 fail 且总分不低于 0.35，可保留 warn；`acceptance` 还要求无 warn、完整题集（无 limit）和可读取的持久报告。空、缺失、不一致或未识别结果均失败；其他套件仅支持诊断模式。smoke/full 是诊断，退出 0 不代表质量验收。
- 真实集成、正式对照实验和付费模型调用需要单独授权；正式对照必须冻结配置、数据与评分口径，并防止评测数据泄漏。

## 技术债务（记录，不阻塞）

- 图谱包体积告警、QA smoke 告警、依赖升级。
- P12补验实测大工作区细粒度流式落盘缓慢，活动SSE时SIGTERM等待超时；本轮经SIGKILL后标准显式恢复完成，未修生产性能或优雅退出行为。


P6 离线故障覆盖预算预占后的真实子进程 SIGKILL、跨 attempt 预算重建与重复操作、逐路 receipt、半草稿替换、并发答案预留以及管理只读核对；这些验证只证明适配器和存储机制，完整图恢复 worker/API 与真实模型/资料生命周期仍待后续阶段。新增预算、查询复用和管理用例纳入默认 check。


P7 在离线假模型/检索器下实际执行 StateGraph，从初始及每个节点检查点重建；独立子进程 SIGKILL 后重启覆盖并行查询部分成功、完整草稿后和发布前。通过 fsync JSONL 调用记录、receipt/对象哈希和账本核对未重做已提交成果。新增 DTO、路由、图接续、进程和来源失效测试进入默认 check。内部同步入口不是 HTTP/Web/恢复 worker 验收；本轮未调用真实模型、数据库或浏览器。


P8 增加本地启动零外部调用、请求幂等/并发、启动与补偿存储故障、关闭等待和脱敏诊断测试；独立子进程分别发送 SIGTERM/SIGKILL，再由新进程启动 lifespan 并 ASGI POST resume，覆盖部分查询、完整草稿后、发布前，核对 fake 调用、对象哈希和账本，并隔离复制目录验证恢复。ASGI HTTP 是离线集成，不是真实网络部署、模型/数据库或浏览器验收。资料处理线程也须在引擎释放前退出。


P9/P10 定向协议测试验证 GET 重放前后文件与模型/检索计数不变、仅 POST 继续、原子快照与事件交错、四类终态、成果边界/来源有效性、脱敏及隔离备份。浏览器覆盖按需读取/稳定引用、选中成果追问、超时同请求重试、刷新不执行、去重/版本缺口/旧快照、移动端布局，并用真实本地 HTTP 分开发送 terminal 和 final 证明订阅不会提前结束。协议测试纳入默认 check；浏览器纳入显式 e2e。


## P12 发布与真实验收（2026-12-05）

### 最新补验

本次约定P0核心行为闭环已验收，见 [最终报告后追问补验](../plan/archive/p0/p12最终报告后追问补验.md)。实际Chromium先确认父报告completed、选择三公司笔记、同会话追问；正常semantic8条结果进入候选合并，共享原文经审核/摘要至E4，7条独有语义候选未最终采用。最终completed/partial、warn原文摘录和真实缺口，不能解释为完整研究质量或独立增量贡献通过。

用户另授累计60模型/24embedding，原44/2计入，实际54/3；每任务12不变。prepare冻结额度及同inode原账本历史前缀，真实启动不接受覆盖。中断流式usage unknown仍计额；已知模型331194 tokens（53/54响应）、embedding4131 tokens（3/3响应），费用unknown。

慢流式保存150字后SIGTERM等待超时，再SIGKILL；显式恢复原子任务从generate_answer走既有非流式路径，仅新增1次模型，5份receipt和查询/摘要/成功操作保持，生产流式代码未改。父任务、用户会话、193当前对象及共享引用血缘经独立审查；读重放/完成POST及799文件新目录关闭恢复回滚新增调用0。默认check493 passed（315.16s）、定向63 passed，前端lint/build通过；独立工具/协议41项、8进程争额、半流/图恢复10项及真实证据/回滚核对通过。未重跑全量pytest或显式假服务e2e。

首轮新测试HTTP预期错误、check退出143、初次映射审计及Python缓存回滚断言失败均保留，修正探针后复测通过，不把失败算通过。流式性能/关闭等待及图谱大chunk告警保留；动态资料完整写入、Neo4j、生产部署未验收。

### 首轮历史记录（44/2，以下不覆盖最新补验）

恢复开关默认关闭，定向用例验证客户端构造前拒绝、二次准入、完成/请求幂等、动态来源不泄漏、目录隔离和公开投影。既有恢复机制测试通过显式 fixture 开启；默认关闭用例不使用该 fixture，不以全局开启掩盖部署默认值。验收工具、请求上限跨进程账本、完整目录备份恢复进入默认 check；浏览器另验证关闭时计划/成果可见且无继续执行。

真实验收配置冻结三家公司 2025 年报、2026-05-15 截止，以及代码/资料/环境模板、模型/embedding、执行器版本和上限。真实入口只读专用本地数据库，核对三公司原文检索块、embedding 索引标识与全库快照；发出物理请求前落盘计数，失败/unknown/重试不退额。本轮已获付费及专用环境授权并实际运行；累计44次模型、2次embedding请求，usage分别222791/3784 tokens，费用未知，不提供成功率或准确率。操作见 [P12 交接](../plan/archive/p0/p12真实验收与回滚交接.md)，结果和原始失败边界见 [真实验收结果](../plan/archive/p0/p12真实集成验收结果.md)。

真实浏览器已覆盖查询和完整草稿后SIGKILL、显式恢复、DB故障503及安全下一步、引用回查、完成请求/事件重放和关闭开关的读取导出。3份初始成功receipt复用，草稿恢复后模型调用0，最终207对象哈希一致；报告为warn/partial。已做从blocked父成果发起同会话第二轮并完成，但用户维持48次上限，最终报告完成后的再次追问未运行；语义检索成功来自早期失败任务，最终任务未派发语义检索，**P0尚未全部闭环**。动态资料写入生命周期、Neo4j、生产部署仍未验证。

最终默认check482 passed（322.29s），最新打包定向34 passed（28.44s），前端lint/build通过。e2e9 passed（26.27s）是独立假服务验证，不替代真实浏览器证据。真实失败包、错误探针及其修正日志保留；完整目录非覆盖恢复及独立只读审查通过。关闭演练的新完成请求只追加审计，不能将其误写成整份会话字节不变；研究、预算、成果和原备份保持。未重跑全量pytest，既有大chunk及websockets弃用告警保留。

## 重构 p7～p10 的离线边界

离线入口显式 `QA_MODE=demo`，仍清空数据库、模型及 embedding 配置；机制测试可显式注入假客户端并声明 fixture 数据身份，不能据此声称真实后端已验收。研究模式的每次新准入/显式继续只读复检所选数据库，不发送模型或 embedding 探测请求。embedding 未启用时，PostgreSQL 就绪检查不要求向量索引；专用语义工具沿用需要向量能力的默认检查。

运行器退役与模式/来源身份调整须分别记录兼容范围。缺字段、损坏对象、未知版本和配置不一致不得通过改写冻结配置恢复；默认关闭恢复、GET/SSE 无研究及迟到回写拒绝继续作为交付门槛。完整目录恢复只以第三个新目录执行，原目录/备份以全量哈希核对。历史结果保持，真实 PostgreSQL/Neo4j 和模型链路另行授权。

默认check在本轮增加离线模式/配置测试与PostgreSQL行映射/能力选择测试，保留既有恢复故障矩阵；其中真实PostgreSQL集成仍由安全fixture默认跳过。此增加不改变付费实验或真实服务的单独授权要求。


## 重构 p13 的 HTTP 路由边界（2026-12-06）

路由按领域搬迁后，交付证据以三项为准：拆分前后 35 条 (method,path) 与 27 个 OpenAPI path 集合完全一致；88 个原 `aika/api.py` 顶层函数/类主体在规范化 `api_deps`/`api_projection`/`api_knowledge`/`api_streaming` 引用后 AST 完全一致；指定六文件定向测试 93 passed，进程级 lifespan/恢复与导入守卫 47 passed，默认 `init.sh check` 598 passed、1 skipped（真实 PostgreSQL）、306.93s。`init.sh` 的 directed_tests 选择未因搬迁减少，恢复故障矩阵仍在默认门槛内。本轮为离线假模型/检索与本地进程验证，未运行真实浏览器 e2e、真实 PostgreSQL/Neo4j/模型或部署回滚；Web 无改动，前端 lint/build 跳过。


## 重构 p14 的任务执行与成果构建边界（2026-12-06）

成果构建统一入口为 `aika/research_outputs.build_research_outputs`，被 Web QA、runner 支持代码和 Core CSV 后端复用；旧 `aika.research_agent` 仅为同一对象的薄重导出，29 个原定义 AST 完全一致。独立研究任务继续使用自己的 ResearchAgent/JSONL 存储，不获得会话检查点或恢复资格；Core/MCP 子进程导入测试确认不加载 Web API、QAEngine、PostgreSQL 检索、embedding/模型或 scripts/tests。验证为七文件定向 71 passed、QAEngine 消费者冒烟 16 passed、默认 `init.sh check` 599 passed、1 skipped（真实 PostgreSQL）329.79s。SQLite 后端与 `aika.report` 的共享边界保持不变；未运行真实服务、浏览器 e2e 或部署回滚。


## 重构 p15 的前端会话/订阅边界（2026-12-06）

`useResearchWorkspace` 集中研究执行相关前端状态与请求身份，`App.tsx` 保留展示状态，`researchEvents.ts` 保持唯一事件合并实现。验证使用 `init.sh web-check`（eslint + tsc + vite build）与隔离 Vite/Chrome 的 `init.sh e2e`：浏览器拦截全部 API，覆盖刷新不 POST、会话切换只读、断线重放游标、继续请求同 request_id 重试、终态与 final 区别、成果选择追问；一条用例使用本地真实 HTTP + 假引擎。默认 `init.sh check` 599 passed、1 skipped（真实 PostgreSQL）320.64s，并执行了 Web lint/build。保留 GraphExplorer 大 chunk 与 websockets 弃用告警；未运行真实模型/数据库/部署回滚。


## 重构 p16 的前端展示与样式边界（2026-12-06）

展示组件按区域拆分后，`App.tsx` 仅 277 行；`styles.css` 作为有序聚合入口，规则按原顺序迁移并以拼接字节一致校验，避免级联变化。验证使用 `init.sh web-check`（eslint/tsc/vite build）和隔离 Vite/Chrome 的 `init.sh e2e` 11 passed（桌面/移动端、面板开关、原文、引用定位、成果选择、刷新/切换只读、断线重放、同请求重试）；构建产物 CSS 49.99kB、index JS 239.52kB，GraphExplorer 1,509.01kB 的体积告警保留。浏览器 API 全部拦截，一条为本地真实 HTTP + 假引擎；未运行真实模型/数据库/部署回滚。


## 测试风险分类（2026-12-06）

pytest 分类由 `tests/conftest.py` 的单一映射在收集阶段附加，标记声明在 `pyproject.toml`；未映射模块默认 `core`，不会因 marker 静默漏跑。当前收集 1044 项，`-m core|offline|fault|eval|browser` 均有明确结果，未分类集合为 0。分类不改变默认执行集合；`init.sh check` 仍按原 directed_tests 选择，扩展分类供日常快速检查、故障专项和按需诊断使用。

- `core`：快速确定性单元/契约测试，无本地服务、子进程信号或浏览器。
- `offline`：假客户端、ASGI 或本地 HTTP/fixture 的离线集成。
- `fault`：子进程、信号、生命周期与恢复故障；含 budget/workspace 的崩溃子集（这些文件同时标 offline）。
- `browser`：需要 `AIKA_WEB_TEST_URL` 与 Chrome/Chromium 的 Playwright 用例。
- `integration`：真实 PostgreSQL/外部服务或浏览器显式 opt-in，不进入默认离线门槛。
- `eval`：评测、benchmark、打包和开发工具测试。

本轮审计：740 个顶层测试函数无跨文件重名，未发现可安全合并的重复用例；legacy 相关用例均断言当前拒绝/兼容行为（retired runner/workflow 拒绝、旧 JSON 只读、旧来源脱敏），退役专属测试未发现，故未删除。`tests/test_database_test_safety.py` 的数据库隔离与 `conftest.py` 的显式恢复 fixture 保持不变。


## 重构 p19 的脚本与安装边界（2026-12-06）

`scripts/README.md` 提供按用途分组的显式工具索引；`migrate_postgres.py` 可在不触发迁移的情况下 `--help`。安装边界写入 README：轻量 MCP/CLI、完整 Web `[full]`、开发 `uv sync --frozen --all-extras --dev`、PDF `[pdf]`；optional dev 与 dependency-group dev 保留为同一套 pip/uv 兼容入口并由打包测试同步校验。验证：指定五文件 57 passed（0.61s）；六个脚本 help、`aika --help`、`main.py api --help` 退出 0；`uv lock --check` 解析 79 包；`uv build --out-dir /tmp/p19-final/dist` 实际生成 0.1.4 sdist+wheel，校验核心依赖仅 jinja2/mcp/pydantic、extras dev/full/pdf、示例知识包、bundled skill 和 `aika` 入口。构建只写临时目录，未覆盖既有 0.1.3 `dist/`；未安装/连接真实数据库或模型。


## 重构 p20/p21 的最终离线边界（2026-12-06）

最终 check 退出 0：directed 599 passed、1 skipped（358.39s），风险检测触发完整 fault 90 passed（201.86s），web lint/build 通过；全量离线 `init.sh test` 1033 passed、12 skipped（335.79s，1 真实 PostgreSQL + 11 浏览器未设 URL）；隔离 Vite/Chrome e2e 11 passed（30.40s）；备份恢复 2 passed；恢复/查询复用/来源失效/重复请求定向 61 passed（53.50s）。独立审查无阻断，S1（持久预留与非标准代理客户端重试边界）与 S2（来源全部失效后的恢复投影）作为 should-fix 未在结构重构中修改，需后续单独立项并配定向测试。真实模型/embedding/PostgreSQL/Neo4j/部署链路未授权、未运行，整体保持待验证；离线/假服务结果不能替代真实集成或质量验收。


## 会话模式与成果读取验收（2026-12-13）

`tests/test_session_context.py` 进入默认check和offline分类，覆盖普通请求不构造研究引擎/数据库/worker、POST/SSE幂等、公司别名原顺序、当前纠正、歧义和partial待答、缓存损坏重建、完整表格、哈希/会话隔离、依赖来源撤销、读取前重复拒绝、轮数/token上限、规范请求恢复零额外模型、三目录恢复与原件字节保持、多父映射和依赖冲突拒绝。固定11题序列检查输入与同步/流式风格提示，不将假模型文本作为真实回答质量评分。

真实Chrome开关验收位于 `test_research_browser.py`，随显式e2e运行：首次默认关、显式请求字段、普通历史标识、刷新保存选择、在途模式冻结与既有成果/恢复协议。关闭模式返回旧动态研究时不打开数据库，相关正文暂时隐藏；独立GET仍按既有来源规则核验。

完整物理请求的条件pin与选证预检使用相同装配，精确文本token计数仅在匹配计数器可用时声明；默认仍为带余量估算。真实模型窗口必须显式配置，读取和记忆水位都随新任务冻结。旧任务缺新策略版本只读，不靠改写指纹续跑。真实模型/embedding同配置对照需另行授权，离线回归、浏览器及恢复通过不能替代真实质量/费用/性能验收；本轮证据见[实施记录](../plan/archive/session-memory-and-answer-style/实施记录.md)。


## 普通模型对话（2026-12-13）

普通链路定向运行 `tests/test_ordinary_chat.py`、`tests/test_session_context.py`、`tests/test_api.py`、`tests/test_research_protocol.py`，普通模型测试纳入默认 check。使用 fake-client 或拦截 requests 的离线配置，不读取付费模型来判断自然度；研究引擎、来源服务、数据库、embedding、成果读取与核验使用 fail-fast 替身。覆盖上下文/输出预算、配置缺失、provider/429/超时、空答/截断、并发幂等、GET/导出/SSE 重放、本地真实 TCP 断线续订和真实 SIGTERM/SIGKILL 后的普通轮终态。普通请求含动态研究历史时，旧研究来源未经查询即隐藏；独立读取研究历史仍保留既有来源保护。

前端在独立 5179 Vite 实例运行研究/工作区浏览器用例，验证普通标签、无研究面板、错误、安全新请求重试、开关按轮冻结与刷新。API 全部拦截或接本地假模型服务，不能替代真实 provider 质量/费用验收。本次用户明确选择仅离线验证，P10 不执行；真实模型请求数为 0。最终数字与原始日志见 `plan/archive/ordinary-chat/实施记录.md`。


## 聊天内研究清单（2026-12-13）

清单从现有研究 snapshot 派生，沿用原 reducer 的版本/attempt/seq 规则。隔离 Vite/Chromium e2e 最终 20 项通过，补齐依赖展示后定向 5 项通过；覆盖折叠真实隐藏、状态计数、补检增删、成果跳转、不可用证据、普通/旧任务兼容与刷新。默认 check 907 passed、1 真实 PostgreSQL skipped，前端 lint/build 通过。浏览器使用 API 拦截及既有本地 HTTP 假引擎；没有真实 provider/数据库或人工屏幕阅读器验收。失败、修正及门禁首轮中断见 [实施记录](../plan/archive/inline-research-todo/聊天内可折叠研究任务清单-操作文档.md) 和同目录 validation.log。


## 动态知识库增量图谱（2026-12-14）

离线专项由 `tests/test_dynamic_graph_*.py` 与 `tests/test_dynamic_knowledge.py` 组成，默认 check 直接执行；真实 PostgreSQL/Neo4j 与浏览器用例按文件映射为 integration/browser，需显式门槛。定向覆盖模型候选合同、原文定位/哈希、快照复用、预算预占与 unknown、实体精确解析/合并/撤销、outbox 幂等、回执丢失重放、head/generation 切换、来源撤销、查询过滤与 QA 证据卡、历史投影、配置惰性装配、评测评分和 CLI 边界。

真实集成只在隔离实例运行：`test_dynamic_graph_postgres.py` 需 `--allow-destructive-postgres`、本机专用 `aika_test_*` 库和名称不同的 `DATABASE_URL`，每例独立 schema，重复执行 002/003 验证 additive 幂等，并用 `db/rollback/003_dynamic_graph_rollback.sql` 验证回滚只删除图对象、文本资料/版本原文/`rag_chunks` 保持且可重新迁移；`test_dynamic_graph_dual_store.py` 另需 `AIKA_TEST_NEO4J_URI` 指向 `bolt://127.0.0.1:57687` 的专用测试实例，覆盖真实 Cypher 唯一约束/批次回滚/幂等/丢回执/SIGKILL 后恢复/查询原文核验。两者都不是生产权限、规模或持久性验收。

浏览器用例 `test_dynamic_graph_browser.py` 需要隔离 Vite 与 Chrome，API 全部拦截：详情三状态、审核理由/原文、同版本重试、390px 无横向溢出，以及资料列表原文/语义/图谱三状态独立显示。没有真实 provider、数据库、屏幕阅读器或生产部署验收。

质量评测语料/标注在 `plan/dynamic-knowledge-graph/evaluation/`，评分工具只读原始预测、不把 gold 回传模型；已授权的 5 次真实模型探针额度已用完，实体/关系准确率基线仅是合成样本、不得当作业务质量结论。真实模型结构化质量、生产只读/写权限隔离、完整研究执行性能与回滚演练仍需单独授权和专用环境。

动态图运维工具单独验证：`scripts/export_dynamic_graph_audit.py` 与 `aika/dynamic_graph_export.py` 在真实 PG 测试中确认只导出元数据、拒绝覆盖与非法 limit、按文档过滤并正确标记截断；`scripts/benchmark_dynamic_graph_query.py` 只能在显式 `--allow-destructive`、本机 `aika_test_*` 与固定测试 Neo4j 端口运行，结果写入新文件并附范围说明。审计导出不是备份替代，延迟诊断不是生产性能承诺。

权限边界在隔离环境单独验证：真实双库测试创建仅 SELECT 的 PostgreSQL 登录角色，确认动态查询可用而写入被拒；Neo4j 读客户端全部使用 `READ` 访问模式。另在隔离 Neo4j Community 5.26 启用 auth 的探针中确认 `GRANT ROLE` 不受支持、无角色用户仍可写，`READ` 拒绝写只发生在客户端会话层；该探针证明 Community 无法提供服务器端只读隔离，生产需 Enterprise RBAC 或独立只读实例/网络策略。测试 Neo4j 主实例仍关闭 auth，生产网络隔离和凭证管理未验收。

自动接受策略单独验证：`test_real_postgres_auto_accept_projects_without_manual_review` 在真实 PG 确认策略接受后无需人工审核即可投影为 ready、重复执行不重复审计、实体提升为 resolved；`test_dynamic_graph_execution.py` 确认开关默认关闭，启用时把 `auto_accept=True` 传入 `persist_candidates` 的同一事务。该测试不证明真实模型抽取质量；启用前仍需冻结样本评测。迁移目录守卫测试确认 `db/migrations` 只含前向迁移、回滚脚本在 `db/rollback`，且运行器在连接前拒绝 rollback 命名脚本。

自动接受与统一视图（2026-12-14）：`test_dynamic_graph_execution.py`/`test_dynamic_graph_factory.py` 离线验证自动接受默认开启、可被环境关闭、谓词白名单去重且未知谓词在构造时拒绝。`test_dynamic_graph_view.py` 离线验证精确原文切片、curated 与动态关系去重、`origin=dynamic`、视图开关默认跟随动态图服务、数据库故障降级为 curated 且状态 unavailable。`test_dynamic_graph_postgres.py` 新增白名单只接受 `HAS_PRODUCT`/保留 `SUPPLIES` 待审、统一视图只投影当前 head 已接受关系的真实 PG 用例，但本机隔离 PostgreSQL/Neo4j 已被清理、本轮未执行，不能声称真实双库通过；需按记录重建隔离服务后补跑。离线动态图+检索专项 93 passed/29 skipped（1.24s）；代码冻结后默认 check 退出 0：定向 992 passed/29 skipped（597.06s）、完整 fault 209 passed/1266 deselected（333.70s）、前端 lint/build 通过。自动接受策略不代表真实模型质量达标；生产启用前仍需冻结样本评测。

## 单股研究时点与证据过滤（2026-12-14）

`tests/test_as_of_investment.py`、`tests/test_stock_entry.py` 纳入默认 check，覆盖会话消息入口按冻结 `as_of` 启动研究、同一公告披露前后与当日先后不明边界、证据所属期/公开时间/来源版本/定位保留、更正版本不覆盖旧证据、图谱与补检、会话旧成果与显式成果导入、发布前证据及摘要时点复核。受控假模型记录全部物理请求文本，确认未来原文不进入请求/答案/诊断；测试使用本地合成语料与离线服务替身，不连接真实模型、数据库或外部数据源。

`AIKA_WEB_TEST_URL=http://127.0.0.1:5179` 隔离 Vite 验证新增浏览器用例 `test_investment_stock_scope_is_visible_in_session_entry` 通过，页面显示冻结标的、北京时间时点、双周期、模板及研究答案；该用例拦截 API，不替代真实后端浏览器验收。`npm --prefix web run lint` 与 `npm --prefix web run build` 通过（保留 GraphExplorer 大 chunk 告警）。

最终离线 `init.sh test`：1431 passed，50 skipped（2 个既有 websockets 弃用告警）；`tests/test_as_of_investment.py` 单列通过。过程记录：一次全量运行中 `test_research_runtime.py::test_raw_graph_records_cannot_bypass_scoped_model_context` 因既有 5 秒等待超时失败一次，单独重跑及后续最终全量均通过；另有 `test_rd_evidence.py`、`test_source_metadata.py` 的旧日期截止兼容回归在实现中途暴露并已修正。相关测试首次全量运行中的两次失败均保留在提交前修正记录中，不计为通过。未验证真实数据源历史版本库、真实模型请求边界或模型预训练知识无未来信息。

## 公司业务与 AI 关联分析（2026-12-14）

`tests/test_ai_business.py` 纳入默认 check 与 offline 分类，覆盖会话消息入口的披露收入、产品供货、概念提及、未知四类样本，正式披露 AI 占比/分母（含 `占营业收入100亿元的12%` 与 `占营业收入的比例为12%，营业收入为100亿元` 等句式）、仅金额披露、无分母占比不展示占比、研发投入/总资产等无关占比不归到 AI 收入、分部/产品总额不换算为 AI 收入、第三方收入/供货/概念线索与公司事实分列且不提升公司级“可核实”分级、模型自行输出 AI 收入/占比时被清理或仅保留正式披露匹配（支持的同比增长表述保留）、时点前后证据与回答变化、普通研究不追加小节、旧 `EvidenceCard` DTO 缺少 `source_type` 时仍可解码，以及 `claims_safe` 在只有业务证据时不被“收入/占比/风险”缺口措辞翻转。会话入口同步、流式 `/messages/stream`、GET 会话、任务研究快照、`export?format=md|json` 均验证用户可见小节与结构化结果一致。测试使用受控假模型与本地合成语料，不连接真实模型、数据库或外部数据源；共享会话构造器置于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_ai_business_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示分级、正式 AI 收入占比与分母、第三方线索分列和口径边界，刷新后仍可见；该用例拦截 API，只验证前端 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。结构化 `result.ai_business_association` 与诊断摘要只经 API/JSON 暴露，聊天与投研页面的用户可见入口是回答正文。

最终离线 `init.sh test`：1456 passed，51 skipped（2 个既有 websockets 弃用告警，耗时 770.36s）；`tests/test_ai_business.py` 单列 24 passed；受影响定向回归（时点、入口、工作区、核验、发布合同、图谱状态、来源元数据、专业问答、P0 基线等）通过；`git diff --check` 通过；隔离 Vite + Chrome `init.sh e2e` 25 passed。未验证真实年报中 AI 专项收入/占比披露的完整句式覆盖、真实模型生成与质量、真实数据源版本历史、动态知识来源、单公司多业务线独立分级、结构化结果的独立 UI 面板；旧代码读取含 `source_type` 的新 DTO 未做双向兼容，回退需使用隔离目录。

## 单股财务分析与确定性计算（2026-12-15）

`tests/test_financial_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口的营业收入 1 亿元 → 12,000 万元同口径增长 20%（原值、单位、公式、结果与来源 `[E1]`）、归母净利润与经营现金流三类指标、下降/持平、年度与同季度同比、不同币种、不同期间长度、不同合并范围、零分母、上期负值、外币同币种首期不计算、缺少可比上期、所属期未标注、无财务数据缺口、第三方财务数值只列线索不参与计算、模型自行写出的 35% 增速被移除而正式复算的 20% 保留、分析时点前后、普通研究不追加小节，以及渲染小节可被 `verify_answer_support` 核验且 `claims_safe` 通过。`numeric_evidence.period_change` 只承认显式“（本期 − 上期）÷ 上期 = 增速”并绑定同公司、明确且有序会计期间的引用原值；既有 `test_source_free_formula_or_cross_period_math_cannot_self_validate` 仍保证通用跨期算式不能被自证。会话同步、流式 `/messages/stream`、GET、任务研究快照与 `export?format=md|json` 共用同一正文，结构化结果另存 `result.financial_analysis` 与紧凑诊断。测试使用受控假模型与本地合成语料，不连接真实模型、数据库或外部数据源。

新增浏览器用例 `test_investment_financial_section_is_visible_and_survives_refresh` 在隔离 Vite 5179 下验证回答区显示财务小节、公式、增长 20%、不可比原因与零分母说明，刷新后仍可见；用例拦截 API，只验证 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_financial_analysis.py` 19 passed；受影响既有定向回归三批 106 + 116 + 206 = 428 passed、0 failed（覆盖数值核验、AI 关联、时点、入口、发布合同、专业问答、运行/恢复、P0 基线、计划与选证等）；`git diff --check` 通过；隔离 Vite + Chrome `init.sh e2e` 26 passed。未验证真实年报财务表与附注句式覆盖、真实数据源、真实模型质量、外币/跨准则口径、上期为负或非年度期间的业务口径，也未验证结构化 `result.financial_analysis` 的独立 UI 面板。

## 单股行业景气分析（2026-12-15）

`tests/test_industry_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口（同步 `/messages` 与流式 `/messages/stream`）的“行业景气”小节：据国家统计局两期同口径出货量显示细分行业、指标适用理由、发布机构、统计口径、期间与可比值及“方向：上升”，并断言无跨指标景气总分；单期数据保留事实但只给趋势缺口、不输出方向；统计口径变化（中国大陆 → 全球）保留两期事实并说明“统计口径不同、未给出方向”；同一指标不同单位或不同发布机构不比较；同一期间不同数值记为冲突且不给方向；缺少发布机构的数据只保留事实、记为缺口且不提升为可核验指标；券商等非白名单发布机构只列为第三方线索；没有任何行业指标证据时只显示细分行业与缺口，不伪造指数或景气数字；模型自行写出的“行业景气总分 85 分 / 综合景气指数 120 点”在追加小节前被移除（`model_claims_removed=2`）而确定性小节保留；分析时点 2026-04-10 不显示 2026-04-11 发布的行业数据，2026-04-12 可见；普通研究不追加小节；未收录细分行业的公司只报缺口；渲染小节可被 `verify_answer_support` 核验且 `claims_safe` 通过。会话 GET、任务研究快照与 `export?format=md|json` 使用同一正文，`result.industry_analysis` 与紧凑诊断另存。测试使用受控假模型与本地合成语料，不连接真实模型、数据库或外部数据源；共享会话提交辅助位于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_industry_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示细分行业、指标、发布机构、统计口径、两期取值、方向、单期趋势缺口与“不生成跨指标景气总分”，刷新后仍可见；该用例拦截 API，只验证前端 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_industry_analysis.py` 15 passed；直接受影响的既有会话/分析用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py` 53 passed；核验、研究计划/选证、发布合同与专业问答定向 `test_agent_verification.py`、`test_research_runtime.py`、`test_research_plan.py`、`test_publication_contract.py`、`test_professional_qa.py`、`test_research_selection_audit.py` 160 passed；隔离 Vite + Chrome 运行 `-k "investment_"` 4 passed。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动因此未跑前端 lint/build。未验证真实统计机构版本、真实研报与年报中的指标句式覆盖、真实模型质量、百分比/环比换算口径、跨指标景气判断；问句中出现“指标”会触发既有通用指标覆盖格（`metric-*`）在计划层无法收口，本轮未改该既有计划与发布规则，验收问句使用“行业景气与变化”；结构化 `result.industry_analysis` 暂无独立 UI 面板。

## 单股大盘环境分析（2026-12-15）

`tests/test_market_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口（同步 `/messages` 与流式 `/messages/stream`）的“大盘环境”小节：两期以上冻结指数序列显示指数名称、观察区间、逐期取值/引用/来源，并只对区间首尾给已发生的点值变化与上升/下降方向（回答不含百分比，百分比只存结构化结果）；单期只保留事实并给“不能计算区间变化”的区间变化缺口；同一日期不同取值记为冲突且不计算变化；缺少来源或日期的行情只保留事实并记缺口；卡片虽在截止前发布但内嵌晚于分析时点的行情日期会被排除（回答只说明排除条数，不显示取值/日期），证据层发布时点在 2026-04-11 的数据在 2026-04-10 不出现、2026-04-12 可见；没有行情时只给“缺少可核验的大盘指数行情”及影响说明并保留业务小节；选中读取失败的 csv 图后端会真实产生 `service_unavailable`，回答显示服务故障与影响、仍保留已取得行情与业务小节，`diagnostics.retrieval_outcomes` 与 `research_outputs.evidence_gaps` 同时记录；证据中的大盘预测句不当作行情，模型写出的点位预测或无序列支撑点位在追加小节前被移除（`model_claims_removed=2`）；同一句出现多个指数名时按顺序配对点值，只作为背景提及、没有自己点值的指数不会被借用其他指数的取值，部分配对的指数列表整体留空而不再猜测；普通研究不追加小节；渲染小节可被 `verify_answer_support` 核验且 `claims_safe` 通过。会话 GET、任务研究快照与 `export?format=md|json` 使用同一正文，`result.market_analysis` 与紧凑诊断另存。测试使用受控假模型与本地合成语料，不连接真实行情供应商、数据库或外部数据源；共享会话提交辅助位于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_market_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示观察区间、指数序列、点值变化、来源、截止后行情排除说明、服务故障与方法边界，刷新后仍可见；该用例拦截 API，只验证前端 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_market_analysis.py` 14 passed（批次收尾新增指数点值配对回归后为 15 passed）；直接受影响的既有会话/分析用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py` 连同新文件 82 passed；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 134 passed；投资研究相关浏览器用例 `-k "investment_"` 5 passed；`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动因此未跑前端 lint/build。未验证真实行情供应商时间戳、复权/停牌口径、交易日历、真实模型质量与结构化 `result.market_analysis` 的独立 UI 面板；证据同句同时含行情与预测时，预测句之后的行情取值会被保守跳过，同句较早的行情仍保留。

## 单股竞争与成长分析（2026-12-15）

`tests/test_growth_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口（同步 `/messages` 与流式 `/messages/stream`）的“经营、竞争与成长”小节：合成语料显示需求（事实，机构统计出货量两期同口径上升）、订单（事实，公司正式披露新签订单/在手订单/批量交付）、收入（计算，2024 年度 1 亿元 → 2025 年度 12,000 万元，同期方向增长）与利润（计算，5,000 万元 → 8,000 万元），三条联系均为推断且只陈述方向关系（“不构成需求转化为订单的因果证明”“无法确认收入增量全部来自这些订单”“不能仅据此确认利润变化来自收入变化”）；行业需求上升但公司无订单证据时记为断点并显示“缺少公司订单证据、无法确认需求传导至订单”与待验证事项，同时分列公司正式披露的竞争风险与反向证据；行业指标只有单期时需求标“方向未确认”而订单等其他事实保留；收入增长、利润下降时记为反向断点“收入未同步转化为利润”；缺少财务数据时保留小节并报“缺少可复算的收入/利润同期变化”缺口；第三方订单线索单列且不提升为公司事实；没有竞争/反向证据时只报缺口并明确“不能据此认为不存在”；模型自行写出的“建议买入，目标价 50 元 / 上涨概率 70% / 成长评分 85 分 / 订单增长 30%”在追加小节前被移除（`model_claims_removed=4`）而确定性小节保留；订单句中的金额被移除、不把未核验订单金额写入事实；分析时点在行业统计发布前时需求记为缺口、发布后可见；普通研究不追加小节；渲染小节可被 `verify_answer_support` 核验且 `claims_safe` 通过。会话 GET、任务研究快照与 `export?format=md|json` 使用同一正文，`result.growth_analysis` 与紧凑诊断另存。测试使用受控假模型与本地合成语料，不连接真实模型、数据库或外部数据源；共享会话构造器位于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_growth_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示四环节与性质标签、推断联系、断点与增长限制、竞争风险与反向证据、方法边界，刷新后仍可见；该用例拦截 API，只验证前端 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_growth_analysis.py` 13 passed；直接受影响的既有会话/分析用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py` 连同新文件 96 passed（其中 `test_missing_financial_data_is_reported_as_a_gap` 的切片改为按小节标题截断，因为财务小节之后新增了合法的小节）；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 134 passed；`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动因此未跑前端 lint/build。未验证真实订单/合同披露句式、真实数据源、真实模型质量、订单金额与合同履约的确定性核验、结构化 `result.growth_analysis` 的独立 UI 面板；需求方向依赖既有行业景气分析，因此行业指标白名单与两期口径的既有局限同样适用。

## 单股研究批次收尾（2026-12-15）

03～06 之后的批次收尾对固定点 `8f24467..ccdd9bb`（04/05/06 三张单股研究工单）做了 Standards 与 Spec 双轴审查，只修审查发现的问题、未扩功能：

- `aika/market_analysis.py`：同一句出现多个指数名时，点值只与本句内按顺序配对的指数绑定；只作为背景提及、没有自身点值的指数不再借用后续指数的取值，部分配对的指数列表整体留空而不猜测。该缺陷会把别的指数点值写成某指数行情、属于“不伪造指数”边界，已修并新增回归 `test_an_index_without_its_own_quote_never_borrows_a_later_index_value`，`tests/test_market_analysis.py` 由 14 增至 15 passed。
- `tests/test_financial_analysis.py`：改为复用 `tests/support/investment.py::submit_stock_turn`，删除重复的会话入口/SSE `final` 解析；移除对 `tests.test_numeric_evidence.TABLE` 的跨测试模块导入，改为本地最小语料，符合 ARCHITECTURE“测试模块不再互相导入工具、公共辅助归入 `tests/support/`”的约定。测试数仍为 19 passed。
- 文档一致性：DECISIONS `D-063` 与 ARCHITECTURE 财务小节日期统一为 2026-12-15（与提交及工单一致）；ARCHITECTURE 大盘环境小节从文末移到其余单股分析小节之后；QUALITY/ARCHITECTURE 增补指数点值配对说明。
- 审查未修并记录：① `financial_analysis._compare` 按期间标签而非期间长度比较，同年不同季度（如 2025 年第一季度 vs 第三季度）被标为“期间不同”，会抑制本可比较的期间变化；修它需要让 `numeric_evidence` 的原文数量识别带季度粒度并同步改动共享核验层，超出本批范围。② 同一句里其他科目金额会被绑定到前一个财务指标标签（如“营业收入为 1 亿元，营业成本为 6,000 万元”记为同一期间不同数值的冲突），行为保守、不会产生虚假增速，但口径提示不准确。③ 三个新模块直接复用 `ai_business`/`financial_analysis` 的私有辅助函数，形成跨模块私有耦合（D-063～D-065 已声明复用而非重复实现）。④ `strip_*_claims` 的逐行/逐句过滤循环在四个分析模块重复，提取公共函数会改动既有 `ai_business` 及其测试，按“不顺手重构”保留。⑤ 大盘服务故障提示取自所有检索失败（不限于行情检索），措辞已用“可能不完整”限定。
- 全量验证：`./docs/project-tracking/init.sh check` 退出 0，定向 1075 passed、29 skipped（工作树已提交修复，`changed_paths` 为空因此未追加 fault 类别与前端命令；`web/` 无改动）；`./docs/project-tracking/init.sh test` 退出 0，全量 1505 passed、54 skipped（含 2 条既有 websockets 弃用告警）；`git diff --check` 通过。以上为离线假模型/合成语料、API 拦截浏览器用例与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；三张工单原记录的未验证范围不变。

## 单股估值依据分析（2026-12-15）

`tests/test_valuation_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口（同步 `/messages` 与流式 `/messages/stream`）的“估值依据”小节：以明确标注的“市盈率区间示例法”（`formal_use=false`）从冻结输入复算区间上下界——合成语料“2025 年度归母净利润 10 亿元”与“2026 年 4 月 10 日总市值 500 亿元”显示输入时点、冻结输入（标注事实）、来源与引用、当前市盈率 50 倍、标为计算的区间复算 `2025年度 10亿元 × 15 倍 → 150亿元` 与 `× 25 倍 → 250亿元`、示例倍数区间 15–25 倍（非市场校准）、区间适用条件、局限与“示例不自动用于正式研究/不构成目标价”；缺少总市值行情、缺少归母净利润、归母净利润为负（方法不适用）、行情缺少日期、同一日期取值冲突、只有截止后行情时省略区间并列出对应缺口，不显示区间数字；晚于分析时点的行情被排除（卡片截止前发布、内嵌行情日期在截止后的情形同样排除并只说明排除条数），截止前最近一条行情决定输入时点与当前市盈率（4 月 8 日 400 亿元对应 40 倍，4 月 10 日 500 亿元对应 50 倍）；第三方行情来源作为行情输入保留并标注来源；模型写出的目标价、合理估值区间、市盈率倍数、概率与买入建议在追加小节前移除（`model_claims_removed` 计数）而确定性小节保留；普通研究不追加小节；渲染小节经 `verify_answer_support` 为 pass 且 `claims_safe` 通过。会话 GET、任务研究快照与 `export?format=md|json` 使用同一正文，`result.valuation_analysis` 与紧凑诊断另存。为避免无来源计算值触发既有数值核验，`numeric_evidence.valuation_range` 只接受同时声明“示例方法”与“复算”、财务原值可按明确所属期对齐的“下界/上界 <期间> <原值> × <倍数> 倍 → <结果>”形状；结果与原值乘示例倍数不一致时记为 unsupported，未声明该形状的算式不被接受，通用 `arithmetic`/`period_change` 不变。测试使用受控假模型与本地合成语料，不连接真实行情供应商、数据库或外部数据源；共享会话构造器位于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_valuation_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示示例方法、输入时点、冻结输入与来源、区间复算结果、示例边界与“不自动用于正式研究”，刷新后仍可见；该用例拦截 API，只验证前端 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_valuation_analysis.py` 15 passed；直接受影响的既有会话/分析/数值核验用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_growth_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py`、`tests/test_numeric_evidence.py` 连同新文件 174 passed（其中 `test_market_analysis.py::test_declining_range_reports_a_negative_change_without_a_forecast` 的“预测”断言切片改为按下一个 `## ` 标题截断，因为大盘小节之后新增了合法小节，断言意图不变）；核验、发布合同、专业问答、研究计划与选证定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py` 134 passed；运行/图执行定向 `tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 60 passed；投资研究相关浏览器用例 `-k "investment_"` 7 passed；`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动因此未跑前端 lint/build。未验证真实行情供应商时间戳与总市值口径、真实模型质量、DCF/可比公司等正式估值方法、结构化 `result.valuation_analysis` 的独立 UI 面板；总市值只接受证据原文直接给出且带明确日期的口径，未解析收盘价与总股本相乘；示例区间为演示用途，不构成正式估值结论。

## 单股研究结论与多空情景（2026-12-15）

`tests/test_judgment_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口（同步 `/messages` 与流式 `/messages/stream`）的“投资研究结论与多空情景”小节：合成语料在“估值依据”之后显示中长期基本面“方向：偏多；研究信心：高”并列出依据（行业景气方向、营业收入与归母净利润同期方向）、反证、触发与失效条件；短期事件以公司正式披露的正面事件给出偏多方向与信心；收入增长而利润下降且公告“部分在手订单被取消”时，中长期仍为偏多、短期为偏空，回答显示“短期利空与长期改善并存”并同时渲染“偏多情景（条件性）/偏空情景（条件性）”，`cycle_relation.status=coexist`；同一期间营业收入存在不同数值时中长期标“方向：证据不足；省略方向与研究信心”，保留“核心财务证据在同一期间存在不同数值”与财务小节中的口径冲突事实，短期判断不受影响；同一事件主题同时出现“新签订单持续增加”与“部分在手订单被取消”时短期标证据不足、保留两条事实且长期判断保留；缺少全部方向信号时两个周期均标证据不足，回答不含“方向：中性”或任何“研究信心：高/中/低”，不以中性填充未知；平证据（收入、利润、行业指标均持平）给出有依据的“方向：中性；研究信心：中”而非未知填充；公告发布在分析时点之后时不进入短期事件、发布后可见；模型写出的“研究结论评分 85 分 / 上涨概率 70% / 目标价 60 元 / 建议买入 / 预计大盘将上涨”在追加小节前移除（`diagnostics.judgment_analysis.model_claims_removed>=1`）而确定性小节保留；确定性小节不含百分比或概率、目标价与交易建议，仅保留方法边界；普通研究不追加小节；渲染小节经 `verify_answer_support` 为 pass 且 `claims_safe` 通过。会话 GET、任务研究快照与 `export?format=md|json` 使用同一正文，`result.judgment_analysis` 与紧凑诊断另存。为不在没有任何风险披露时触发既有 `risk_support` 硬核验，用户可见小节不使用“风险”一词（改用“反证/竞争证据”），共用核验、计划与发布闭包未改。测试使用受控假模型与本地合成语料，不连接真实模型、数据库或外部数据源；共享会话构造器位于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_judgment_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示中长期与短期方向/信心、依据、反证、触发与失效条件、多空情景、“短期利空与长期改善并存”与方法边界，刷新后仍可见；该用例拦截 API，只验证前端 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_judgment_analysis.py` 12 passed；直接受影响的既有会话/分析/数值核验用例 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_growth_analysis.py`、`tests/test_valuation_analysis.py`、`tests/test_stock_entry.py`、`tests/test_as_of_investment.py`、`tests/test_numeric_evidence.py` 连同新文件 186 passed（其中 `test_industry_analysis.py` 四处“方向：”断言改为按“## 行业景气”到下一个 `## ` 标题的小节切片，因为结论小节之后会合法地出现“方向：”，断言意图不变）；核验、发布合同、专业问答、研究计划与选证定向及运行/图执行定向 `tests/test_agent_verification.py`、`tests/test_publication_contract.py`、`tests/test_professional_qa.py`、`tests/test_research_plan.py`、`tests/test_research_selection_audit.py`、`tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 194 passed；投资研究相关浏览器用例 `-k "investment_"` 8 passed；`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动因此未跑前端 lint/build。未验证真实模型质量、真实事件披露句式、真实数据源，以及结构化 `result.judgment_analysis` 的独立 UI 面板；短期事件方向依赖关键词识别，未覆盖全部真实公告语气，用户投资框架（10）对结论的影响仍待实现。

## 单股用户投资框架与规则适用（2026-12-15）

`tests/test_framework_analysis.py` 纳入默认 check 与 offline 分类，覆盖会话入口（同步 `/messages` 与流式 `/messages/stream`）的“投资框架与规则适用”小节：未选择框架时显示通用研究模板并分别记录行业主题、投资风格/因子、公司属性、行业景气度四个维度；选择 `ai-chain-growth@v1` 时逐条显示规则的观察项、状态（满足/未满足/证据不足）、依据与未满足条件，并说明规则对前文结论的影响，四个维度独立、`composite_score=None`；平证据与国有企业语料给出未满足状态且保留已核验依据（营业收入/净利润持平、公司属性为国有企业），缺少财务、公司属性或行业景气证据时为证据不足而非满足；`framework_id` 与 `framework_version` 必须成对，未知标识、未知版本与已退役 `v0` 返回 422 且不创建任务，同一 `request_id` 重试返回原任务、改变框架版本触发 409；准入时冻结规则快照，注册表升级或退役后旧任务 GET、Markdown/JSON 导出与任务研究快照仍按原 `v1` 呈现，直接分析只读冻结快照、不回查注册表；流式、GET、Markdown/JSON 导出与任务研究快照共用同一正文；普通研究不追加小节；模型写出的“框架评分 90 分 / 策略得分 88 分 / 上涨概率 70% / 目标价 60 元 / 建议买入”在追加小节前移除（`model_claims_removed` 计数）而确定性小节保留；确定性小节无百分比、目标价与交易建议；渲染小节经 `verify_answer_support` 核验且 `claims_safe` 通过。会话 `result.framework_analysis` 与紧凑诊断另存，旧任务缺少框架字段时按通用模板读取，未改 schema/runner/codec/计划与审计规则闭包。测试使用受控假模型与本地合成语料，不连接真实模型、数据库或外部数据源；共享会话构造器位于 `tests/support/investment.py`。

浏览器侧新增 `test_investment_framework_section_is_visible_and_survives_refresh`，在隔离 Vite 5179 下验证回答区显示框架名称与冻结版本、四个维度标题、满足/未满足/证据不足状态、依据与未满足条件、对结论的影响与方法边界，刷新后仍可见且不触发 POST；该用例拦截 API，只验证 Markdown 渲染与持久化回答，不替代真实后端浏览器验收。

最终定向：`tests/test_framework_analysis.py` 16 passed；既有单股分析套件 `tests/test_ai_business.py`、`tests/test_financial_analysis.py`、`tests/test_industry_analysis.py`、`tests/test_market_analysis.py`、`tests/test_growth_analysis.py`、`tests/test_valuation_analysis.py`、`tests/test_judgment_analysis.py` 113 passed；直接受影响的入口、时点、数值核验、核验、发布合同、专业问答、研究计划与选证定向（含新文件）223 passed；运行/图执行定向 `tests/test_agent_runner.py`、`tests/test_research_agent.py`、`tests/test_agent_phase3.py`、`tests/test_p0_baseline.py`、`tests/test_offline_demo.py`、`tests/test_generation_policy.py` 60 passed；隔离 Vite 5179 运行投资研究相关浏览器用例 `-k "investment_"` 9 passed（含新增框架用例；跑完已停止该实例，未触碰既有 5173/5174 服务）；`git diff --check` 通过。按批次约定未在本步运行全量 `init.sh test`（留待批次统一执行），`web/` 无改动因此未跑前端 lint/build。未验证 Web 框架选择表单项、真实用户框架定义与框架编辑器、真实模型质量、公司属性披露句式覆盖与真实数据源；框架规则只解释结论在所选版本下的适用范围与待验证条件，不改变确定性判断方向，也不构成策略表现或收益概率验证。

## 单股研究批次收尾（07～10，2026-12-15）

07～10 四张单股研究工单之后的批次收尾对固定点 `7a65100..9dbad36` 做了 Standards 与 Spec 双轴审查（委派深度为 0，两轴由同一 agent 顺序完成，未跳过任一轴），只修审查发现的问题、未扩功能：

- 成长反证误分类（已修）：`growth_analysis.COUNTER_TERMS` 原先用“库存/应收账款/毛利率”这类不带方向的名词作为反向证据关键词，正面的公司披露（“公司毛利率提升至 35%，库存周转加快，应收账款回收改善”）会被渲染成“反向证据（公司正式披露）”，并计入 `counter_evidence_count`、把 judgment 的长期信心从高降为中。改为只匹配带负向方向的措辞（`库存积压/高企/上升/增加/过剩`、`应收账款上升/增加/恶化`、`毛利率下降/下滑/承压/减少/收窄`），新增回归用例 `test_positive_margin_and_inventory_clauses_are_not_counter_evidence`；`tests/test_growth_analysis.py` 由 13 增至 14 passed（工单 07 记录的 13 为该步历史结果）。
- 研究信心依据措辞（已修）：`judgment_analysis._confidence` 的“中”档依据原先固定写“存在反向信号或断点”，而实际也可能只是 AI 业务关联仅为概念性提及或核心方向信号覆盖不完整。改为按实际原因分列覆盖不足（“AI 业务关联仅为概念性提及，覆盖不足”“核心方向信号覆盖不完整”），中档措辞改为“证据覆盖基本完整，但存在反向信号、传导断点或覆盖不足”；新增回归用例 `test_confidence_basis_reports_coverage_when_no_counter_evidence_exists`；`tests/test_judgment_analysis.py` 由 12 增至 13 passed（工单 09 记录的 12 为该步历史结果）。
- 框架断言收紧：`test_rendered_framework_section_is_verifiable_and_publishable` 原先接受 `{"pass","warn"}`，实测为 `pass`，改为断言 `pass`，与其余分析小节的验收口径一致（用例数不变）。
- Spec 轴核对：07 的四环节性质与推断联系、需求上升缺订单断点、第三方订单线索单列、订单金额移除；08 的示例方法与冻结输入复算、缺失方法/行情/财务输入时省略区间、截止后行情排除与同日冲突；09 的偏多/中性/偏空与高/中/低信心、依据/反证/触发/失效条件、不用中性填充未知、核心冲突标证据不足并保留事实、短期利空与长期改善并存且不给概率；10 的通用模板、逐条依据与未满足条件、四维度独立不混合评分、缺失配对字段与未知/退役版本 422 且不创建任务、准入冻结规则快照、注册表升级或退役后旧任务仍用原版本——逐条与工单一致，未发现未满足的验收项，也未发现测试造假（新增用例均通过会话入口或公开分析函数断言用户可见输出与结构化结果，浏览器用例为手写正文的 Markdown 渲染断言且不替代后端验收）。
- 审查未修并记录：① `_sorted_citations` 在四个新模块各有一份等价实现，`strip_*_claims` 的行内过滤循环同样重复；提取公共函数会改动既有 `ai_business` 及其测试，按“不顺手重构”保留（与 D-066～D-069 声明的复用口径相邻）。② `judgment_analysis` 直接 import `growth_analysis` 的私有 `_metric`，属已声明的跨模块私有复用。③ `langgraph_runner._verify_answer_node` 再增四个分析块的重复结构，抽取会改动既有核验节点，留待后续。④ 关键词启发式仍有边界情况：如“亏损收窄”会被“收窄”当作反向证据、“未发生重大诉讼”不会被 `_clause_negated` 排除；工单已记录“真实公告语气未验证”。⑤ 规格报告表格“摘要”行要求列出框架版本或通用模板，本批只在“投资框架与规则适用”小节呈现该信息，独立摘要小节不在 07～10 工单验收范围（11/12 未完成），未新增。
- 全量验证：`./docs/project-tracking/init.sh check` 退出 0，定向 1133 passed、29 skipped（已提交修复，`changed_paths` 为空因此未追加 fault 类别与前端命令；`web/` 无改动）；`./docs/project-tracking/init.sh test` 退出 0，全量 1563 passed、58 skipped（含 2 条既有 websockets 弃用告警）；`git diff --check` 通过。首轮 `check` 曾出现 `tests/test_research_resume_http_process.py::test_tcp_service_death_and_post_resume[9-partial-query-query_wave]` 失败，隔离复跑该文件 8 passed，判定为当时并行执行其他 pytest 造成的资源/时序抖动，随后无并发重跑全量通过。以上为离线假模型/合成语料与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；四张工单原记录的未验证范围不变；本批浏览器用例未重跑（需单独的 Vite 与 Chrome 环境），沿用工单记录的历史结果。

## 证据卡读取器批次（卡 01，2026-12-15）

`aika/evidence_card.py` 建立单股确定性分析共享的证据卡读取边界：来源常量 `SOURCE_COMPANY`/`SOURCE_THIRD_PARTY` 与 `source_class`（原 `ai_business.classify_source`，优先级链与回退不变）、卡片字段/正文/来源/引用读取（`card_field`、`card_text`、`source_text`、`citation`）、引用排序与有序去重（`citation_order`、`sorted_citations`），以及冻结 `ResearchScope` 与归属函数（`company_names`、`belongs_to`、`scope_cards`）。`ai_business` 与七个分析模块改为从该模块导入；四份 `_sorted_citations` 副本删除并收为 `sorted_citations`；七个 `analyze_*` 删除无人传入的 `aliases` 参数（`analyze_market` 原本不接收该参数），`ai_business` 不再有旧读卡私有名再导出。读卡文本原语（`_sentences`/`_clauses`/`_clause_negated`/`_clean_clause` 及年份/数字正则）在卡 01 仍留在 `ai_business`，由卡 02 迁入；期间、单位、行情日期与指标类跨模块私有引用未动。`ResearchScope` 承载公司名、全称与代码，公司目录查询失败时 `company_names` 保持仅用公司名与全称的回退。

保真证据：固定合成语料（9 张证据卡，含公司别名、公司字段缺失按正文归属、第三方线索、行业统计、行情与截止后排除、其他公司排除、引用编号 E10）下，八个小节的渲染正文与排序后 JSON 结果在迁移前捕获并写入 `tests/fixtures/investment_fidelity.json`，迁移后 `tests/test_investment_fidelity.py` 逐字通过；`tests/test_evidence_card.py` 覆盖来源分类优先级与回退、`card_text` 回退、`ResearchScope` 冻结与归属、`scope_cards`、`sorted_citations`、`company_names` 目录别名与失败回退。本次未改 `schema`/runner/codec/计划与审计规则闭包，未动 D-062～D-069 决策文本，未顺手修已知期间可比性、同句科目绑定等缺陷。

测试调整：仅 `tests/test_ai_business.py::test_source_type_classification_and_fallbacks` 的来源分类 import 从 `aika.ai_business` 改到 `aika.evidence_card`，`SOURCE_COMPANY`/`SOURCE_THIRD_PARTY`/`classify_source` 改为 `source_class`，断言逐条不变；其余既有测试无改动或放宽。新测试模块已登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。

最终定向（离线环境变量，命令见下）：`tests/test_evidence_card.py` 8 passed、`tests/test_investment_fidelity.py` 1 passed；既有单股分析套件 `test_ai_business` 24、`test_financial_analysis` 19、`test_industry_analysis` 15、`test_market_analysis` 15、`test_growth_analysis` 14、`test_valuation_analysis` 15、`test_judgment_analysis` 13、`test_framework_analysis` 16 连同新文件合计 140 passed；连同 `test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_research_plan` 44、`test_research_selection_audit` 34，共 347 passed。命令：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_evidence_card.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_research_plan.py tests/test_research_selection_audit.py
```

`git diff --check` 通过；`bash -n docs/project-tracking/init.sh` 通过。按批次约定本步未运行全量 `init.sh test`（批次结束统一执行）；`web/` 无改动，未跑前端 lint/build 与浏览器投资子集。会话入口与诊断投影未单独新增会话级黄金用例，由既有会话入口用例（同步/流式、GET、任务研究快照、导出及各自 `result.<section>`/诊断断言）在断言不变的情况下覆盖；未验证真实数据源、真实模型质量与真实浏览器，也未验证卡 02 的文本原语迁移。

## 证据卡读取器批次（卡 02，2026-12-15）

读卡文本原语归位：`ai_business` 的 `_sentences`/`_clauses`/`_clause_negated`/`_clean_clause` 及清理依赖的 `YEAR_TOKEN`/`NUMBER_TOKEN`/`BARE_NUMBER` 迁入 `aika/evidence_card.py`，公开为 `sentences`/`clauses`/`clause_negated`/`clean_clause`，切分与清理行为逐字不变；`ai_business` 删除原实现与常量、不保留兼容再导出，仅保留内部 `_negated_before` 与期间解析 `PERIOD_YEAR`；`ai_business`、`growth_analysis`、`valuation_analysis`、`judgment_analysis` 改为从读取器导入（`growth_analysis` 仍导入公开业务词表 `RISK_TERMS`）。`ai_business` 已无跨模块私有引用，分析模块间剩余 10 处私有引用只属期间/单位/行情日期/指标类，留给候选 03/04；`market_analysis` 自有区间切句 `_sentences` 与本次迁移无关。`tests/test_evidence_card.py` 新增四条文本原语行为用例（8→12 条），覆盖句末标点/换行切句与空段丢弃、中英文逗号分句、否定短语与肯定句区分、Markdown/年份/数字/尾随连接词清理；保真测试与 fixture 未改。

保真与测试证据：实施前在 `9d3bfe0` 上先跑保真与定向基线（18 个文件 347 passed，其中 evidence_card 8、保真 1）；先写新用例见红（`ImportError`），再迁移见绿；迁移后同一 18 文件定向命令 351 passed（新 evidence_card 12、保真 1，其余既有计数不变：ai_business 24、financial 19、industry 15、market 15、growth 14、valuation 15、judgment 13、framework 16、stock_entry 3、as_of_investment 7、agent_verification 9、publication_contract 27、numeric_evidence 63、professional_qa 20、research_plan 44、research_selection_audit 34）。运行命令同卡 01 的离线 18 文件定向命令（完整命令见卡 02 工单 Comments）。既有测试无需任何 import/断言调整（文本原语原本没有测试从 `ai_business` 导入），未放宽或删除断言；既有会话入口用例（同步/流式、GET、任务快照、md/json 导出与各节 `result.<section>`/诊断断言）未改断言通过。本卡未新增测试模块，`tests/test_evidence_card.py` 与 `tests/test_investment_fidelity.py` 沿用卡 01 在 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` `directed_tests` 中的登记。`git diff --check` 通过。未改 `schema`/runner/codec/计划与审计规则闭包、未改 D-062～D-070 决策文本，未顺手修已知缺陷；按批次约定本步未跑全量 `init.sh test`（批次结束统一执行），`web/` 无改动、未跑浏览器投资子集；未连接真实数据源/真实模型/真实浏览器。

## 证据卡读取器批次收尾（2026-12-15）

证据卡读取器两张工单之后的批次收尾对固定点 `9e9d85e..790cbef` 做了 Standards 与 Spec 双轴审查（委派深度为 0，两轴由同一 agent 顺序完成，未跳过任一轴），只修审查发现的问题、未扩功能：

- 审查未发现需修复的代码缺陷：八节渲染正文、`result.<section>` 键值、引用顺序、缺口措辞与诊断投影在重构前后一致。独立复核在基线 `9e9d85e` 上重跑当前保真测试，`tests/fixtures/investment_fidelity.json` 的期望与基线输出逐字一致；迁移后 `tests/test_investment_fidelity.py` 通过。另用 33 组额外合成语料（含空语料、全量语料、多来源/多公司/无公司字段/第三方/行情/行业/财务/事件/文本原语）对比 `9e9d85e` 与 `790cbef`，八个 `analyze_*` 的结构化结果与 `render_*` 正文全部一致；400 张随机卡片与 314 段文本上读取器纯函数与旧私有实现输出一致；会话入口对比中 `answer` 与 `result` 除计时、请求摘要与工件引用（随计时/内部哈希变化）外逐项一致（含 `result.diagnostics` 各分析投影）。
- 结构清理复核：`ai_business` 无跨模块私有引用、无旧读卡私有名的兼容再导出；仓库内旧私有读卡实现与四份 `_sorted_citations` 均已删除；八个 `analyze_*` 均不接收 `aliases`；分析模块间仅剩规格列出的 10 处期间/单位/行情日期/指标类私有引用（`growth_analysis`→`industry_analysis` 2、`industry_analysis`→`financial_analysis` 1、`judgment_analysis`→`growth_analysis` 1、`valuation_analysis`→`financial_analysis` 3、`valuation_analysis`→`market_analysis` 3）。新测试模块已登记到 `tests/conftest.py` 的 `TEST_CATEGORIES` 与 `docs/project-tracking/init.sh` 的 `directed_tests`；既有测试仅 `tests/test_ai_business.py` 的来源分类 import 与 `source_class` 改名发生调整，断言未放宽或删除。
- 审查观察（未修，属固定点前文本或覆盖边界）：① 规格 Problem Statement/Implementation Decisions 与 `D-070` 写“八个 `analyze_*` 带 `aliases`”，实际为七个（`analyze_market` 原本不接收）；实现、工单与 ARCHITECTURE/QUALITY 记录为“七个删除 + market 原无”，本次未改固定点前的规格与决策文本。② 规格批次收尾写固定点 `bf88bc6`，本次按审查指令使用 `9e9d85e`（`bf88bc6..9e9d85e` 仅含设计与任务卡文档提交）。③ 保真 fixture 未直接钉住 `result.diagnostics` 投影；诊断投影代码未改，既有会话断言与本轮会话对比（除计时与内部哈希）均一致，但仍非永久黄金用例。④ 被删除的私有名与 `aliases` 参数没有自动化“缺席”回归断言，本轮以 grep/AST 核对。
- 全量验证：`./docs/project-tracking/init.sh check` 退出 0，定向 `1146 passed, 29 skipped`（1158.54s；`web/` 无改动因此跳过前端 lint/build）；`./docs/project-tracking/init.sh test` 退出 0，全量 `1576 passed, 58 skipped`（1217.99s；2 条既有 websockets 弃用告警）；`git diff --check` 通过。隔离 Vite（`npm --prefix web run dev -- --host 127.0.0.1 --port 5179 --strictPort`）运行 `AIKA_WEB_TEST_URL=http://127.0.0.1:5179` 的 `tests/test_research_browser.py -k "investment_"`：`9 passed, 18 deselected, 0 skipped`（20.40s）；跑完已停止该实例，未触碰既有 5173/5174 服务（5174 既有监听保持）。
- 未验证范围：以上为离线假模型/合成语料、API 拦截浏览器用例与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；两张工单原记录的未验证范围不变。

## 研究回答小节组合批次（2026-12-15）

卡 01 新增 `aika/section_composition.py`，由内部有序小节表拥有“研究回答 = 模型草稿 + 八个确定性小节”协议：`compose_research_answer(answer, analyses)` 复刻 `_verify_answer_node` 原有交错顺序（`ai_business`、`market`、`industry`、`financial` 逐节 strip 后立即追加，`growth`、`valuation`、`judgment`、`framework` 先全部 strip 再按序统一追加），缺键或 `None` 整节跳过，返回组合回答与各节 `model_claims_removed`；`ensure_research_sections(answer, analyses)` 在核验失败重建后以各节 `render_*` 首行 heading 的子串判断补追加缺失小节，不 strip、不重复。模块不读证据卡、不调用 `analyze_*`、不持有 heading 字面量，与证据卡读取器独立。

卡 02 将 runner 接入组合模块：`_verify_answer_node` 仍按原顺序、原参数调用八个 `analyze_*`，不再导入或调用 `append_*_section` 与 `strip_*_claims`；分析后构造八键 `analyses` mapping，正常路径调用一次 `compose_research_answer`，核验失败重建后调用一次 `ensure_research_sections`；无研究范围分支不调用组合函数。诊断手工投影的键、顺序、结构与取值来源不变，八节 `model_claims_removed` 改为从组合计数 mapping 读取；资料缺口、覆盖限制、核验、发布与 trace 未改。八个 section module 删除 `append_*_section` 且无兼容再导出，7 个公开 `SECTION_TITLE` 与 `ai_business` 内联 heading 收为私有 `_HEADING`；`analyze_*`/`render_*`/`strip_*_claims` 保留且行为不变，render 首行与七个 `section_title` 值逐字不变，`ai_business` 结果仍无 `section_title`。未引入 ledger/analyze DAG，未修 `strip_*_claims` 内部重复循环与已知缺陷。

保真证据：`tests/fixtures/investment_fidelity.json` 与既有测试断言均未改。卡 01 在改动前用既有 `render_*`/`strip_*_claims`/`append_*_section` 捕获 `tests/fixtures/section_composition.json`（含主草稿组合回答与计数、倒序/缺键/`None` 跳过场景、空/仅空白/尾随空白/同名 heading 草稿变体、兜底输入与期望），期望不由新组合实现生成；`tests/test_section_composition.py` 原 7 条覆盖六组行为，卡 01 定向命令记录为 358 passed（详见工单 01 Comments）。卡 02 追加两条：八个 section module 的公开导出缺席断言（不存在 `append_*_section`、公开 heading 与 `SECTION_TITLE`，`analyze_*`/`render_*`/`strip_*_claims` 仍可调用），以及会话级核验失败重建回归（受控模型返回“2026 年机柜出货量 999 台”等未被任何 strip 清理的不可核验数值，首次核验失败后由 `build_evidence_limited_answer` 重建为引用摘录，`ensure_research_sections` 补齐八节；该引用摘录按既有发布合同不计已答覆盖格，任务在 publish 被阻断，回归从 verify 阶段持久化检查点断言重建回答八节各一次、顺序正确、旧数值不出现，且第二次核验为 pass）。在改动前 HEAD `6370fb5` 的临时 worktree 运行这两条：导出缺席断言失败（`append_ai_business_section` 仍存在），会话兜底回归通过；改动后 9 passed。

核对结果：仓库代码、测试与脚本中 `append_*_section` 仅作为新增缺席断言的期望名出现，无定义、调用或 import 残留；无公开 `SECTION_TITLE`（各模块私有 `_HEADING`）；`aika/langgraph_runner.py` 与 `aika/section_composition.py` 无八个小节 heading 字面量；`ai_business` 分析结果无 `section_title`，其余七节 `section_title` 与 render 首行和保真 fixture 逐字一致。历史规格、`D-071` 与工单文本中对旧结构的描述未改。

定向命令（离线环境变量，与工单 02 一致）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_section_composition.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_research_plan.py tests/test_research_selection_audit.py
```

结果 348 passed in 568.47s（0:09:28）：`test_section_composition` 9、`test_investment_fidelity` 1、`test_ai_business` 24、`test_financial_analysis` 19、`test_industry_analysis` 15、`test_market_analysis` 15、`test_growth_analysis` 14、`test_valuation_analysis` 15、`test_judgment_analysis` 13、`test_framework_analysis` 16、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_research_plan` 44、`test_research_selection_audit` 34；既有测试断言未改且全部通过。`git diff --check` 通过；`bash -n docs/project-tracking/init.sh` 通过。按批次约定本步未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集，`web/` 无改动因此未跑前端 lint/build。未验证真实模型、真实数据源与真实浏览器；会话级重建后因既有发布合同阻断，最终发布正文不可见，兜底补追加由检查点断言、`ensure_research_sections` 固定语料单测与组合基线共同覆盖；`result.diagnostics` 投影未新增永久黄金用例，由既有会话断言与本次定向测试覆盖。

## 研究回答小节组合批次收尾（2026-12-15）

小节追加器组合两张工单之后的批次收尾对固定点 `d33bbf4`、HEAD `d2963b6` 做了 Standards 与 Spec 双轴审查，并在工作树干净、代码提交 `2c63c9c`/`7c0abb4` 后执行全量验证；审查只读、未触发代码修改，因此本批没有审查修复提交。相关提交：规划固定点 `d33bbf4`，实现提交 `2c63c9c`（工单 01）、`7c0abb4`（工单 02），规划状态提交 `6370fb5`（进入工单 02）、`d2963b6`（实现完成、进入审查）、`f5c5c65`（审查完成，本收尾基线）。本次收尾仅追加文档记录，未改代码、测试、fixture、spec、`D-071`、GLOSSARY 与计划视图。

- 审查结论：Standards 轴 0 硬违规、2 条轻微判断项；Spec 轴 0 硬违规/缺失、3 条记录性观察；两轴通过。
- 未修观察（Standards，2 条轻微判断项，均非阻塞、保留为后续小改进，未发现功能缺陷）：① `aika/section_composition.py` 中 `compose_research_answer` 与 `ensure_research_sections` 重复“缺键/`None` 跳过”判断，未抽取公共辅助；② `ensure_research_sections` 的缺键/`None` 分支缺少直接单测，现有用例覆盖固定语料兜底、已有 heading 跳过、空 render 跳过与再次调用幂等，但未直接以缺键/`None` 输入断言该函数行为。
- 未修观察（Spec，3 条记录项，均未改变行为）：① runner 删除了 3 条解释 strip 顺序的注释；该顺序及其理由（前四节 strip 后立即追加、后四节先全部 strip 再统一追加，后续 strip 会压缩前四节空行）已保留在 `aika/section_composition.py` 的 `_SECTIONS` 注释与交错实现中，历史规格、`D-071` 与工单文本未改。② `result.diagnostics` 未新增永久黄金用例，由既有会话断言与本次定向测试覆盖；诊断手工投影的键、顺序、结构与取值来源未改。③ 会话级核验失败兜底回归最终 `status=blocked`（既有发布合同不将纯引用摘录计作已答覆盖格），回归从 verify 阶段持久化检查点断言重建回答以“回答边界：”开头、`2026`/`999` 不出现、八节 heading 各出现一次且按固定顺序、第二次核验为 `pass`；未改发布合同。
- 全量验证：`./docs/project-tracking/init.sh check` 退出 0，定向 `1155 passed, 29 skipped`（1153.50s，约 19:13；`web/` 无改动因此跳过前端 lint/build）；`./docs/project-tracking/init.sh test` 退出 0，全量 `1585 passed, 58 skipped`（1161.53s，约 19:21）；两次运行均有 2 条既有 websockets 弃用告警；`git diff --check` 通过；未推送。隔离 Vite 5179 与 Chrome 运行 `AIKA_WEB_TEST_URL=http://127.0.0.1:5179 .venv/bin/python -m pytest -q tests/test_research_browser.py -k "investment_"`：`9 passed, 18 deselected`（18.90s）；跑完已停止该 5179 实例。
- 未验证范围：以上为离线假模型/合成语料、API 拦截浏览器用例与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；真实模型、真实数据库、真实数据源未验证，两张工单原记录的未验证范围不变。`check` 的 29 skipped 与 `test` 的 58 skipped 均为既有 opt-in/条件跳过项（如真实 PostgreSQL、浏览器未设 URL 等），本批未新增或解除跳过。浏览器投资子集只验证 Markdown 渲染与刷新后持久化，不替代真实后端浏览器验收。

## 期间与金额词表批次（卡 02：调用方迁移与严格保真，2026-12-15）

卡 01 新增 `aika/period_amount.py`（`DisclosurePeriod`、`DisclosureAmount`、`ComparisonVerdict` 与期间/金额/日期/两类可比性纯函数）；卡 02 将 `ai_business` 与 `financial_analysis`、`industry_analysis`、`market_analysis`、`valuation_analysis`、`growth_analysis` 改为消费该词表，删除旧期间/单位/币种/Decimal/合并范围/行情日期/截止日私有实现与常量且不保留兼容再导出：`ai_business` 删除 `PERIOD_YEAR`、`_period_from_card`、`_period_visible`；`financial_analysis` 删除 `_period_from_text`、`_card_period`、`PERIOD`、`GRAIN_RANK`、`_unit_parts`、`_unit_label`、`_finite_decimal`、`_scope_near`、`SCOPE_TOKEN`、`SCOPE_LABELS`、`CURRENCY_*`、`MAGNITUDE_LABELS`（两金额“从 A 增长到 B”区间守卫保留本地年份标记判断，期间解析不复制）；`industry_analysis` 删除 `_period`、`_period_rank`、`_unit_family`、`_currency`、`_decimal`、`_leading_number`、`MONTH_PERIOD`、`GRAIN_RANK`、`GRAIN_KIND`、单位族集合；`market_analysis` 删除 `DATE_PATTERNS`、`_dates`、`_parse_date`、`_date_label`、`_cutoff_date`、`_decimal`；`valuation_analysis` 删除 `MAGNITUDE_LABELS` 并改走词表单位/Decimal/日期/截止日；`growth_analysis` 的 `_period_rank` 改走 `period_sort_key`。各模块保留领域提取、状态/文案、算术、公式、行结构与渲染（行业 `period_key` 仍为 `{year, grain, label}`、金融 `prior/current` 公开字段与估值/行情行键不变）。分析模块间“引期、引单位、引行情日期”的 7 处私有 import 归零；迁移后以 AST 核对五个分析模块、`ai_business`、`judgment_analysis`、`investment_framework` 的跨模块私有 import，剩余恰为 3 处：`_format_number`（valuation→financial，归属候选 05 渲染核验/格式词汇）、`_caliber_text`（growth→industry，归属候选 05）、`_metric`（judgment→growth，归属候选 03）；grep 核对被删除私有名/常量在 `aika/` 与 `tests/` 无残留引用。`judgment_analysis`、`investment_framework`、`evidence_card`、`section_composition`、`numeric_evidence`、`langgraph_runner` 未改。

保真证据：迁移前在提交 `783b684`（旧实现）上经公开 `analyze_*`/`render_*` 捕获固定合成语料下不可比分支的完整结构化结果与渲染正文，写入 `tests/fixtures/comparability_fidelity.json`，新增 `tests/test_comparability_fidelity.py`（只 import 公开入口，不 import 私有名）逐字断言；语料覆盖金融 8 组（期间不同、同年不同季度、币种不同、合并范围不同、外币首期、上期为零、上期为负、多句同期冲突）、行业 8 组（统计单位不同、发布机构不同、期间口径不同、同长度季度、统计口径变化、统计口径未标注、同期冲突、单期）、行情 4 组（同日冲突、缺少日期、截止后排除、单期）与估值 4 组（同日冲突、缺少日期、截止后排除、单期财务输入可复算），共 24 组。迁移前在旧代码上运行该新测试 `5 passed in 0.05s`（含缺陷①两侧语义断言：金融同年第一季度 vs 第三季度仍 `not_comparable`、行业同长度季度给出方向）；迁移后同一测试逐字通过。既有 `tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json` 与既有测试断言未改且全部通过。缺陷①（同年不同季度）本次不修：词表显式保留金融按期间标签、行业按期间长度，`tests/test_comparability_fidelity.py` 钉住两侧现状；`tests/test_financial_analysis.py` 新增 `test_formula_period_labels_stay_recognized_by_numeric_evidence`，由实际 `analyze_financials` 输出断言年度/季度/半年度/前三季度公式标签匹配 `numeric_evidence.PERIOD_CHANGE`，且不同年份同季度公式仍被 `period_change` 判支持；`numeric_evidence` 未改，修复留作后续独立工单（需其识别季度粒度并改动共享核验层）。缺陷②（同句其他科目金额绑定）本卡未修，由卡 03 交付；`D-072` 的既有判定文本未重写。

测试与登记：新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（`"test_comparability_fidelity.py": "offline"`）与 `docs/project-tracking/init.sh` 的 `directed_tests`（`test_investment_fidelity.py` 之后）。离线定向命令（18 个文件）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_period_amount.py tests/test_comparability_fidelity.py tests/test_investment_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_section_composition.py
```

结果 `340 passed in 541.31s`（0:09:01）：`test_period_amount` 64、`test_comparability_fidelity` 5、`test_investment_fidelity` 1、`test_ai_business` 24、`test_financial_analysis` 20（既有 19 + 新增兼容回归 1）、`test_industry_analysis` 15、`test_market_analysis` 15、`test_growth_analysis` 14、`test_valuation_analysis` 15、`test_judgment_analysis` 13、`test_framework_analysis` 16、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_section_composition` 9；既有测试断言未改。`-m offline --collect-only -q tests/test_comparability_fidelity.py` 收集 5 项；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。按批次约定本卡未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行），`web/` 无改动因此未跑前端 lint/build；未验证真实数据源、真实模型质量与真实浏览器，真实数据源/模型/前端边界不变。

## 期间与金额词表批次（卡 03：同句多科目金额绑定修复，2026-12-15）

本批唯一行为变更：`aika/financial_analysis.py` 新增唯一常量 `OTHER_SUBJECT_KEYWORDS`（保守词表：成本、费用、利润、毛利、研发、资产、负债、权益、现金流、应收、应付、存货、股本、分红、市值、订单金额、合同金额、税金）与 `_names_other_subject`；`_extract_values` 对每个候选金额只检查“当前已跟踪财务指标标签之后、该金额之前”（`window[:match.start()]`）的文本，命中词表即不绑定到当前指标，词表外的未识别科目维持原绑定。当前指标名称本身不触发排除：`window` 从标签 `end` 之后开始，标签内的“利润”“现金流”等不进入判定；同句再次出现当前指标、范围“从 A 增长到 B”守卫、已跟踪三指标分隔与多句同期冲突均维持既有 occurrence 边界与区间逻辑。审查后修复补充限定括注裁定：判定其他科目之前，先从窗口文本中忽略 `（...）`/`(...)` 括注里“不含阿拉伯数字（0-9）且含限定/别名标记”的项，标记集中为唯一常量 `QUALIFIER_PARENTHETICAL_MARKERS`（以下简称、简称、下称、即、扣除、剔除、去除、不含、不包含、含、包括、其中）；`（以下简称净利润）`、`（以下简称现金流）`、`（扣除股份支付费用后）`、`（不含营业成本）` 等当前指标自身的限定/释义/别名括注按当前指标自身限定处理，不视为其他科目金额；含数字括注（如 `（其中营业成本为6,000万元）`）与无上述标记的括注不豁免、仍走其他科目判定（这类括注位于金额之前时仍会保守排除其后金额）。效果：`2025年度营业收入为1亿元，营业成本为6,000万元` 不再报“同一期间存在不同数值”冲突（只有一期时记 `single` 单期缺口）；两期营业收入都明确时照常复算增速并写公式；三期间同指标各自明确时取最近两期（2023/2024/2025 的 20% 不再被静默改算成旧期间的 25%）；其他科目金额不再被用来生成虚假增速。未改 `_select_pair` 的冲突判定、`_compare`、`aika/period_amount.py`、`numeric_evidence`、`D-063` 文本与其它分析模块；`D-072` 仅修正消费方计数表述（五个分析模块与 `ai_business`，共六个文件）并补记限定括注裁定，既有判定文本不变；既有 `FINANCE_CONFLICT` 类多句同期冲突（两处“2025年度营业收入”）仍按现状报冲突。

TDD 红绿证据：首轮先在 `tests/test_financial_analysis.py` 追加 27 条回归（18 条科目词汇参数化 + 9 条场景/会话入口），在未改代码上运行：18 条参数化科目用例 `18 failed`；场景/会话用例 `5 failed, 4 passed`（4 条为既有行为保持用例：未识别科目、同指标多期/范围、多句同期冲突、当前指标标签不排除自身）。实现后 27 条 `27 passed`，整文件 `47 passed in 64.22s`。审查后修复（限定括注豁免）：先追加 20 条回归（14 条限定/别名括注标记参数化 + 6 条场景与边界），在修复前 HEAD 上运行 `18 failed, 2 passed`（2 条为含数字括注与无标记无数字括注的保守边界用例，按预期通过）；实现后 20 条 `20 passed`，整文件 `67 passed`（`in 68.00s`）。`tests/test_judgment_analysis.py` 新增 1 条直接分析断言固定下游结果：修复前基线 `4d3eb79` 上同一语料为 `revenue=conflict`、`long_term=insufficient_evidence/financial_conflict`、周期关系 `indeterminate`；修复后 `revenue=computed 20%`、`long_term=judged/偏多/中`、周期关系 `aligned`。既有 20 条金融断言与首轮 27 条缺陷②回归未改且全部通过；既有固定语料中不存在由其他科目误报冲突导致的输出，因此没有需要说明的既有断言变化。`tests/fixtures/investment_fidelity.json`、`tests/fixtures/section_composition.json`、`tests/fixtures/comparability_fidelity.json` 的期望均未改并逐字通过（`test_investment_fidelity` 1、`test_section_composition` 9、`test_comparability_fidelity` 5）。新增回归覆盖：其他科目金额不再误报冲突；两期当前指标明确时复算 `20%`/`25%` 并写公式；单期记单期缺口而非冲突；词表外“其他收益”维持绑定（仍报同期冲突）；同句其他科目（营业成本）的不同期间金额（`2024年度营业成本` 出现在 `2025年度营业收入` 句中）不再产生旧代码会算出的 `66.67%` 虚假增速；同指标多期与范围表述不变；两处“2025年度营业收入”仍报冲突；当前指标标签（含“利润”“现金流”）不排除自身金额；无数字限定/别名括注（含半角括号）不再误伤当前指标金额——单期净利润简称、两期净利润简称复算 `25%`、三期间取最近两期 `20%` 不静默改算旧期间、现金流简称复算下降 `12.5%`、`（扣除股份支付费用后）` 复算 `25%`、`（不含营业成本）` 两期 `25%` 与三期间 `20%`；含数字括注（`（其中营业成本为6,000万元）` 位于金额前）与无标记无数字括注（`（营业成本）`）仍保守排除；两条 `submit_stock_turn` 会话入口断言用户可见正文（`## 财务与确定性计算`）与 `result.financial_analysis`、诊断投影一致，成本金额不出现在正文、无冲突/虚假增速。

下游判断小节行为变化（误报冲突修复带来的可接受变化，已记录）：缺陷②使原本由同句其他科目金额误报冲突触发的“证据不足”消失。例：`公司2024年度营业收入为1亿元，营业成本为6,000万元；2025年度营业收入为12,000万元，营业成本为7,000万元。` 旧（`4d3eb79`）`revenue=conflict` → 中长期判断 `insufficient_evidence`、`conflict.code=financial_conflict`、判断小节显示“方向：证据不足……核心财务证据在同一期间存在不同数值”、周期关系 `indeterminate`；新 `revenue=computed 20%` → `long_term=judged/偏多/中`、依据含“营业收入同期方向增长”、周期关系 `aligned`（短期事件同为偏多）。该下游结果由 `tests/test_judgment_analysis.py::test_other_subject_cost_amounts_no_longer_leave_the_long_term_judgment_insufficient` 直接分析断言钉住，`judgment_analysis` 未改代码。

定向测试（18 个文件，离线命令）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_financial_analysis.py tests/test_period_amount.py tests/test_comparability_fidelity.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_judgment_analysis.py tests/test_ai_business.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_framework_analysis.py tests/test_valuation_analysis.py tests/test_growth_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py
```

结果 `388 passed in 575.12s`（0:09:35）：`test_financial_analysis` 67（既有 20 + 首轮 27 + 审查后修复 20）、`test_period_amount` 64、`test_comparability_fidelity` 5、`test_investment_fidelity` 1、`test_section_composition` 9、`test_judgment_analysis` 14（既有 13 + 下游断言 1）、`test_ai_business` 24、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_growth_analysis` 14、`test_industry_analysis` 15、`test_market_analysis` 15；既有测试断言未改。`--collect-only` 收集 388 项且分文件计数与运行一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。审查后修复同时更正文档计数与措辞：消费 `period_amount` 的是五个分析模块与 `ai_business`（共六个文件；`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`valuation_analysis`、`growth_analysis`），`2024年度营业成本` 改称“同句其他科目（营业成本）的不同期间金额”而非“词表外成本”，并在 02 Comments、D-072 与本卡记录更正。未新增测试模块，因此无需改 `tests/conftest.py` 的 `TEST_CATEGORIES` 或 `docs/project-tracking/init.sh` 的 `directed_tests`。按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行），`web/` 无改动因此未跑前端 lint/build；未验证真实数据源、真实模型质量与真实浏览器；缺陷①修复（同年不同季度、`numeric_evidence` 季度粒度）仍留待后续独立工单。

## 期间与金额词表批次收尾：审查、修复、复核与全量验证（2026-12-15）

期间与金额词表三张工单（卡 01 词表模块 `008eeab`、卡 02 调用方迁移 `4d3eb79`、卡 03 缺陷②行为修复 `64d9e50`）实现完成后，对固定点 `327f4e4`、初轮 HEAD `6dc1bfd` 做了 Standards 与 Spec 双轴审查；审查修复提交 `d4b76ad` 后，在 `6dc1bfd..9d99de8`（工作树干净）完成复核，并由 lead 在复核基线 `9d99de8`（代码为 `d4b76ad`，无并发负载）上执行全量验证。规划状态提交 `6dc1bfd`、`9d99de8`、`928c2c2` 分别记录实现完成与进入审查、复核修复后的计划视图、审查与复核完成；本收尾基线为 `928c2c2`。本次收尾仅追加文档记录，未改代码、测试、fixture、spec、`D-072` 既有正文、GLOSSARY 与 plan.json/plan.html，也未重新运行全量测试；以下验证计数沿用 lead 的实际执行结果。

- 初轮审查与修复（`327f4e4`..`6dc1bfd`）：Standards 轴 0 硬违规、3 条判断项；Spec 轴发现 1 项硬违规——缺陷②的保守其他科目规则误伤当前指标自身的简称/限定括注（如 `（以下简称净利润）`、`（以下简称现金流）`、`（扣除股份支付费用后）`、`（不含营业成本）`），导致应复算的增速丢失，三期间时甚至会静默改算旧期间（复现：单期 `single`→`missing`；两期 `computed 25%`→`single`；三期间 `computed 20%`→`computed 25%`；现金流简称与两项限定括注同类）。修复提交 `d4b76ad` 在 `aika/financial_analysis.py` 新增 `QUALIFIER_PARENTHETICAL_MARKERS` 与 `_without_qualifier_parentheticals`：判定其他科目之前，忽略“不含 0-9 数字且含限定/别名标记”的括注；含数字括注与无标记无数字括注仍保守。`tests/test_financial_analysis.py` 新增 20 条括注回归（修复前 `18 failed, 2 passed`，修复后整文件 `67 passed`）；`tests/test_judgment_analysis.py` 新增 1 条直接分析断言（`14 passed`）；文档计数统一更正为“五个分析模块与 `ai_business`（共六个文件）”，`2024年度营业成本` 改称“同句其他科目（营业成本）的不同期间金额”；`D-072`、spec 与 02/03 工单已同步更新（本收尾不改这些文件）。
- 复核结论（`6dc1bfd..9d99de8`，工作树干净）：Standards 轴 0 硬违规、2 条判断项——`DisclosureAmount` 仅测试使用、生产仍传行 dict；括注正则 `_PARENTHETICAL` 非递归。Spec 轴 0 硬违规、3 条低风险残余边界观察（均不阻塞）：
  1. 嵌套括注仍可能误删当前指标金额（如 `净利润（以下简称“净利润”（归母口径））`），以及未闭合括号；建议记录或后续处理。
  2. 金额写在含数字限定括注内（如 `营业收入（扣除股份支付费用后为1亿元）`）仍保守排除——这是“含数字括注不豁免”裁定的字面结果。
  3. 标记子串边界：`即`/`含` 会命中“即使”等复合词；`（其中营业成本）`、`（含营业成本）` 按裁定视为当前指标限定；结果与 `783b684` 基线一致、无虚假增速；建议作为已接受的保守性让渡记录。
- 全量验证（`9d99de8`，代码 `d4b76ad`，无并发负载）：`./docs/project-tracking/init.sh check` 退出 0，`1273 passed, 29 skipped`，2 条既有 websockets 弃用告警，1128.96s；`web/` 无改动，跳过前端 lint/build。`./docs/project-tracking/init.sh test` 退出 0，`1703 passed, 58 skipped`，2 条既有 websockets 弃用告警，1213.32s。隔离 Vite 5179 + Chrome 运行 `AIKA_WEB_TEST_URL=http://127.0.0.1:5179 .venv/bin/python -m pytest -q tests/test_research_browser.py -k 'investment_'`：首轮整组 `1 failed`（`test_investment_industry_section_is_visible_and_survives_refresh`，`.answer-text` 未显示“行业景气”），该用例隔离复跑通过，随后两次整组均 `9 passed, 18 deselected`（17.28s / 17.13s）；判为 Vite/浏览器冷启动时序抖动，非本次改动（`web/` 与 `industry_analysis.py` 均未改），跑完已停止 5179 实例。`git diff --check` 通过；未推送；未连接真实模型、数据库或外部数据源。
- 失败重跑说明（如实记录）：修复前 `6dc1bfd` 的首次 `check` 运行曾出现 1 例无关时序失败 `tests/test_research_query_reuse.py::test_timed_out_query_late_result_cannot_commit`（50ms 超时窗口内 `StopIteration`）；该用例隔离复跑 5/5 通过；修复后无并发重跑 `check`/`test` 全绿；该次 `check` 之后的 `init.sh test` 未运行。上述两例失败均按时序抖动记录，不视为本次改动缺陷；最终结果以修复后重跑为准。
- 未修项与归属：`DisclosureAmount` 仅测试构造、生产仍传行 dict，保留为后续技术债（未改 `aika/period_amount.py`）；非递归括注正则与上述 3 条残余边界记录为已接受现状，嵌套括注/未闭合括号与括注内金额写法如需处理另开后续小改进；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单，`tests/test_comparability_fidelity.py` 与 `tests/test_financial_analysis.py` 的兼容回归钉住现状。
- 未验证范围：全量验证为离线假模型/合成语料、API 拦截的浏览器用例与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；真实模型、真实数据库、真实数据源未验证；`check` 的 29 skipped 与 `test` 的 58 skipped 均为既有 opt-in/条件跳过项（如真实 PostgreSQL、浏览器未设 URL 等），本批未新增或解除跳过；浏览器投资子集只验证 Markdown 渲染与刷新后持久化，不替代真实后端浏览器验收。三张工单原记录的未验证范围不变。

## 单股研究台账批次（卡 02：runner 接入、测试链迁移与诊断投影收口，2026-12-15）

卡 01 已完成（`2beddc8`）：新增 `aika/research_ledger.py`（`build_research_ledger(scope, cards, *, service_failures=())` / `ResearchLedger`，八键 `analyses`、按旧 `result` 写入序的 `result_entries` 与同序 `diagnostics(claims_removed)`）、由改动前代码捕获的 `tests/fixtures/research_ledger.json`、只经公开接口断言的 `tests/test_research_ledger.py`（8 条），并登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。本卡（02）将 `_verify_answer_node` 改为台账驱动、迁移三条测试链、补 runner/台账边界结构断言并更新架构/质量记录；`_metric` → `metric_entry` 仍归卡 03，本卡未做。

实现：`_verify_answer_node` 保留 `retrieval_outcomes`/`retrieval_failures` 计算、`claims_removed` 初始化与 `if scope:` 守卫；`ledger = None`，有研究范围时延迟导入 `build_research_ledger` 与组合器，`build_research_ledger(scope, evidence_cards, service_failures=retrieval_failures)` 构建台账，正常路径 `compose_research_answer(answer, ledger.analyses)` 取得回答与逐节计数；核验失败重建后的兜底改为 `if ledger is not None: answer = ensure_research_sections(answer, ledger.analyses)`；在现有 `diagnostics = result.setdefault("diagnostics", {})` 位置写入 `result.update(ledger.result_entries)` 与 `diagnostics.update(ledger.diagnostics(claims_removed))`。删除八段 `analyze_*` 延迟导入/调用、八个分析局部变量、手工 `analyses` 与整段 `result`/`diagnostics` 手工投影；资料缺口、覆盖限制、核验与重建、`session.finalize`、发布、trace、`retrieval_outcomes`、失败缺口写入与其余诊断键的键值/顺序不变；无研究范围分支不构建台账、不调用组合函数；`retrieval_failures` 仍在 runner 筛选后传入。`_verify_answer_node` 由 418 行降为 189 行，runner 由 1245 行降为 1016 行。生产代码中调用八个 `analyze_*` 的只有 `aika/research_ledger.py`（`grep -rn 'analyze_ai_business|analyze_market|analyze_industry|analyze_financials|analyze_growth|analyze_valuation|analyze_judgment|analyze_framework' aika/ --include=*.py | grep -v 'def analyze_' | grep -v research_ledger.py` 无命中）；runner 不再导入/调用任何 `analyze_*`，AST 字符串字面量不含八个 result 键与 `model_claims_removed`。八节判定、渲染、heading、组合规则（D-071）、`schema`/codec/研究计划/审计规则闭包/发布合同与 `analyze_*`/`render_*`/`strip_*` 公开接口未改。

测试链迁移（仅改取得分析的方式，断言与既有 fixture 不改）：`tests/test_judgment_analysis.py` 3 处（`test_confidence_basis_reports_coverage_when_no_counter_evidence_exists` 5 连、`test_other_subject_cost_amounts_no_longer_leave_the_long_term_judgment_insufficient` 5 连、`test_rendered_judgment_section_is_verifiable_and_publishable` 7 连）、`tests/test_growth_analysis.py` 3 处（`test_order_amounts_are_not_fabricated_in_the_rendered_fact`、`test_positive_margin_and_inventory_clauses_are_not_counter_evidence`、`test_rendered_growth_section_is_verifiable_and_publishable` 3 连）与 `tests/test_investment_fidelity.py` 的 `_sections()` 完整 8 连改为 `build_research_ledger(...)` 经 `ledger.analyses` 取得分析；scope 按测试所需构造：judgment 前两条与 growth 三条为 `{"company": "浪潮信息"}`，judgment 第 3 条为 `{"company": "浪潮信息", "as_of": as_of}`，fidelity 为 `company`/`full_name`/`stock_code`/`as_of=AS_OF`/`framework=resolve_framework("ai-chain-growth", "v1")` 且保留 `SERVICE_FAILURES`。三个文件仅替换 import 与链式调用，断言行与 `tests/fixtures/` 未改（`git diff --stat` 无 fixture 变更）；直接单函数测试、`test_analysis_reads_the_frozen_snapshot_after_registry_changes`、framework/valuation/comparability 短链与 `tests/test_section_composition.py` 保留未动。

仅测试输入变化（规格第 4 节已确认，生产路径不受影响）：judgment 的 `test_confidence_basis...` 与 `test_other_subject_cost...` 原先直接调 `analyze_judgment` 时只传 `ai_business`/`industry`/`financial`/`growth`，`market`/`valuation` 为 `None`；改经台账后实际传入真实空结果——`market` 无指数（`indices=[]`、`excluded_count=0`、缺口“缺少可核验的大盘指数行情。”）、`valuation` 市场输入缺失（`inputs.market.status="missing"`、`range.status="omitted"`、缺口“缺少可核验的行情（总市值）输入，未给出区间。”）。由此两用例的 `judgment["gaps"]` 新增“缺少可核验的大盘环境区间变化。”与“估值依据不完整，本节不据此给出方向或区间。”，渲染小节新增大盘背景句；两条用例的既有断言（方向/信心/反证、revenue computed 20%、判断 status/direction/conflict、渲染句排除、周期关系）均未修改且逐项通过。第 3 个 judgment 用例原先已传真实 `market`/`valuation`，输入不变。生产 runner 始终传齐六个前置结果，无行为变化。

结构断言（`tests/test_research_ledger.py` 8→10 条）：`test_runner_ast_has_no_analyze_calls_and_no_section_or_diagnostics_projection` 解析 `aika/langgraph_runner.py` 的 AST，断言不导入/不调用八个 `analyze_*`（ImportFrom/Import 别名、Name、Attribute 均检查），字符串字面量不含八个 result 键与 `model_claims_removed`，且 runner 导入并调用 `build_research_ledger`；`test_ledger_owns_analyze_calls_and_projection_and_imports_only_public_sections` 断言台账的 `aika.*` 导入模块集合恰为八个分析模块、八个 `analyze_*` 均被调用、源码字面量持有八个 result 键与 `model_claims_removed`，不导入 `section_composition`/`evidence_card`/`period_amount`/`numeric_evidence`，且从 `aika.*` 导入的名字均不带前导下划线（覆盖分析模块私有名）。TDD 红绿：先写结构与迁移测试，在未改 runner 的 HEAD（`867537c`）上运行 `pytest -q tests/test_research_ledger.py tests/test_investment_fidelity.py` 得 `1 failed, 10 passed`（失败为 runner 结构断言：旧 runner 仍导入调用八个 `analyze_*` 且字面量含 result 键/`model_claims_removed`；台账结构断言因卡 01 台账已就位而直接通过，用于锁定边界）；同时先运行 6 个迁移用例 `6 passed in 0.72s`（确认仅测试输入变化下既有断言全通过）。改 runner 后 `tests/test_research_ledger.py tests/test_investment_fidelity.py tests/test_judgment_analysis.py tests/test_growth_analysis.py` 运行 `39 passed in 103.67s`（其中 `test_research_ledger.py` 单独 `10 passed in 0.46s`），结构断言转绿。

严格保真证据：固定语料基线 `tests/fixtures/research_ledger.json` 由改动前 runner 接线/投影捕获（卡 01），`tests/test_research_ledger.py` 对两场景 `result_entries`/`diagnostics(claims_removed)` 逐键逐值逐序断言（含嵌套 `metrics`/`indices`/`directions`/`chain`/`link_statuses`/`dimensions` 与非零 `model_claims_removed`）；`tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json` 与既有断言未改并逐字通过（`test_investment_fidelity` 1、`test_section_composition` 9、`test_comparability_fidelity` 5）。既有会话/核验/发布用例（同步/流式、GET、任务研究快照、Markdown/JSON 导出、核验失败重建补追加 `test_session_verification_failure_rebuild_reappends_missing_sections_once`、`test_publication_contract` 27 等）全部通过；小节键写入顺序仍为旧投影顺序：`result.update(ledger.result_entries)` 按台账的旧 `result` 写入序插入（financial 在 market 前），`diagnostics.update(ledger.diagnostics(claims_removed))` 同序插在既有诊断键之后、`retrieval_outcomes` 之前，`result`/`diagnostics` 其余键的顺序未动。缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍未修；分析模块间私有 import 仍为 3 处（`_format_number` valuation→financial、`_caliber_text` growth→industry、`_metric` judgment→growth），`_metric` → `metric_entry` 由卡 03 收口后保留的 2 处为 `_format_number` 与 `_caliber_text`（归候选 05）；本卡未改分析模块、`evidence_card`、`period_amount`、`section_composition`、`numeric_evidence`、`schema`/codec/研究计划/审计/发布逻辑与 Web 前端。

定向测试（19 文件离线命令）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_research_ledger.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_judgment_analysis.py tests/test_growth_analysis.py tests/test_framework_analysis.py tests/test_valuation_analysis.py tests/test_comparability_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_period_amount.py
```

结果 `398 passed in 532.20s`（0:08:52，退出 0，0 failed/0 skipped，本批输出无告警）：`test_research_ledger` 10（卡 01 既有 8 + 结构断言 2）、`test_investment_fidelity` 1、`test_section_composition` 9、`test_judgment_analysis` 14、`test_growth_analysis` 14、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_comparability_fidelity` 5、`test_ai_business` 24、`test_financial_analysis` 67、`test_industry_analysis` 15、`test_market_analysis` 15、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_period_amount` 64。同 19 文件 `--collect-only -q` 收集 `398 tests collected in 1.18s`，分文件计数与运行一致（逐文件均为上述数值）；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。未新增/删除测试模块，`tests/conftest.py` 的 `TEST_CATEGORIES` 与 `docs/project-tracking/init.sh` 的 `directed_tests` 沿用卡 01 登记（已含 `test_research_ledger.py`），本卡未改登记。

未验证范围：按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行）；`web/` 无改动因此未跑前端 lint/build；未验证真实数据源、真实模型质量与真实浏览器；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单；`_metric` → `metric_entry` 与跨模块私有 import 收口（保留 2 处归候选 05）留卡 03。

## 单股研究台账批次（卡 03：`_metric` 私有引用收口与边界断言，2026-12-15）

卡 03 偿还 D-072 记在候选 03 的最后 1 处私有引用：`growth_analysis._metric` 迁到数据拥有者 `aika/financial_analysis.py`，成为公开函数 `metric_entry(analysis, key)`，行为逐字迁自旧实现（`analysis` 非 mapping 返回 `None`；在 `analysis.get("metrics") or []` 中按 `str(metric.get("key") or "") == key` 返回首个匹配指标 mapping；缺失或 `metrics` 缺失返回 `None`）。`growth_analysis._financial_stage` 与 `judgment_analysis._financial_signal`/`_financial_conflict` 改为从 `aika.financial_analysis` 导入并调用 `metric_entry`；`growth_analysis._metric` 删除且不保留兼容再导出；`judgment_analysis` 不再从 `growth_analysis` 导入任何名字（导入行由 `from aika.growth_analysis import _metric` 改为 `from aika.financial_analysis import metric_entry`）。未改任何分析结果、渲染正文、诊断、引用顺序、判定或 `analyze_*` 签名；未改 `section_composition`、`evidence_card`、`period_amount`、`numeric_evidence`、fixture、既有断言与 Web 前端；未修缺陷①。

迁移后八节分析模块（`ai_business`、`financial_analysis`、`industry_analysis`、`market_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`investment_framework`）间跨模块私有 import 恰剩 2 处：`_format_number`（valuation→financial）与 `_caliber_text`（growth→industry），均按 D-072 归属候选 05；`aika/` 中旧 `_metric` 已无定义、导入或再导出（grep 核对），`judgment_analysis` 无任何 `aika.growth_analysis` 导入。`growth_analysis` 的模块 docstring 同步注明指标查找辅助来自金融小节。

新增测试与边界断言：`tests/test_financial_analysis.py` 新增 `metric_entry` 公开行为测试 5 条（参数化后 8 个用例，67→75）：命中、缺失 key（含空 key）、无 `metrics`（缺失/空列表/`None`）、非 mapping（`None`/字符串/列表/整数）、重复 key 取首个。`tests/test_research_ledger.py` 新增 3 条边界断言（10→13）：`test_cross_module_private_imports_are_only_the_two_remaining_candidates` 解析八个模块 AST，断言跨模块私有 import 集合恰为 `{('aika.valuation_analysis', 'aika.financial_analysis', '_format_number'), ('aika.growth_analysis', 'aika.industry_analysis', '_caliber_text')}`；`test_metric_entry_is_owned_by_financial_analysis_and_called_by_growth_and_judgment` 断言 `financial_analysis.metric_entry` 可调用、`__module__` 为 `aika.financial_analysis`、在金融模块顶层以 `def` 定义，且 growth/judgment 均从 `aika.financial_analysis` 导入并调用 `metric_entry`；`test_judgment_stops_importing_growth_and_metric_is_removed_without_reexport` 断言 judgment 不导入 `aika.growth_analysis` 的任何名字，且 growth/judgment 均无 `_metric` 属性（无残留、无兼容再导出）。

TDD 红绿：在迁移前 HEAD `4c808b4`（工作树加入新测试、尚未改实现）上运行：`tests/test_research_ledger.py` → `3 failed, 10 passed in 1.17s`（失败为跨模块私有 import 多出 `('aika.judgment_analysis', 'aika.growth_analysis', '_metric')`、`financial_analysis.metric_entry` 不可调用/不存在、judgment 仍从 growth 导入）；`tests/test_financial_analysis.py -k metric_entry` → `8 failed, 67 deselected in 1.16s`（均为 `ImportError: cannot import name 'metric_entry'`）。迁移后仅新边界/行为用例 `tests/test_research_ledger.py tests/test_financial_analysis.py -k "research_ledger or metric_entry or cross_module or judgment_stops or metric_entry_is_owned"` → `21 passed, 67 deselected in 1.05s`。随后运行完整 19 文件定向：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_research_ledger.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_judgment_analysis.py tests/test_growth_analysis.py tests/test_framework_analysis.py tests/test_valuation_analysis.py tests/test_comparability_fidelity.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_period_amount.py
```

结果 `409 passed in 558.58s`（0:09:18，退出 0，0 failed/0 skipped）：`test_research_ledger` 13（卡 02 的 10 + 新增 3）、`test_investment_fidelity` 1、`test_section_composition` 9、`test_judgment_analysis` 14、`test_growth_analysis` 14、`test_framework_analysis` 16、`test_valuation_analysis` 15、`test_comparability_fidelity` 5、`test_ai_business` 24、`test_financial_analysis` 75（既有 67 + 新增 8 用例）、`test_industry_analysis` 15、`test_market_analysis` 15、`test_stock_entry` 3、`test_as_of_investment` 7、`test_agent_verification` 9、`test_publication_contract` 27、`test_numeric_evidence` 63、`test_professional_qa` 20、`test_period_amount` 64。同 19 文件 `--collect-only -q` 分文件计数为 13/1/9/14/14/16/15/5/24/75/15/15/3/7/9/27/63/20/64，合计 409，与运行一致；`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过。未新增/删除测试模块，`tests/conftest.py` 的 `TEST_CATEGORIES` 与 `docs/project-tracking/init.sh` 的 `directed_tests` 沿用卡 01 对 `test_research_ledger.py` 的登记。

保真与未改范围：`tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json`、`research_ledger.json` 与既有测试断言未改（`git diff --stat` 无 fixture 变更）；`test_judgment_analysis` 14、`test_growth_analysis` 14（含 3 处经台账的链）、`test_investment_fidelity` 1、`test_section_composition` 9、`test_comparability_fidelity` 5、`test_financial_analysis` 既有 67 条及会话入口/核验/发布用例全部通过。迁移只替换指标查找函数的来源与调用名，逐字行为一致；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍未修，候选 05 的 2 处私有引用未动，未混入候选 05/06。

文档：`docs/ARCHITECTURE.md` 的台账节更新“唯一归属与保留接口”（`metric_entry` 公开归属与行为、growth/judgment 导入、`_metric` 删除且无再导出、剩余 2 处私有 import 与候选 05）与“保真与未验证”（卡 03 新增测试与边界断言）；`docs/QUALITY.md` 追加本节。`D-072`/`D-073`、`GLOSSARY.md`、spec、工单 01/02 未改；未改 `schema`/codec/研究计划/审计规则闭包/发布合同。

未验证范围：按单卡约定未运行全量 `init.sh test`/`init.sh check` 与浏览器投资子集（批次收尾统一执行）；`web/` 无改动因此未跑前端 lint/build；未验证真实数据源、真实模型与真实浏览器；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单；剩余 2 处私有引用（`_format_number`、`_caliber_text`）与候选 05 渲染/格式词汇 interface 留待后续。

## 单股研究台账批次收尾：审查与全量验证（2026-12-15）

单股研究台账三张工单（卡 01 台账模块 `2beddc8`、卡 02 runner 接入与测试链迁移 `3323faa`、卡 03 `_metric` 收口 `69b4f3c`）实现完成后，对固定点 `7a4ecc3`、实现 HEAD `853a26f` 做了 Standards 与 Spec 双轴审查（`reviewer-research-ledger`，只读，未改代码）；审查后在 `853a26f`（代码为 `69b4f3c`，工作树干净、无并发重负载）由 lead 执行全量验证。规划状态提交 `853a26f`、`57db19d` 分别记录实现完成并进入审查、审查完成；本收尾基线为 `57db19d`。本次收尾仅追加文档记录，未改代码、测试、fixture、spec、`D-073` 既有正文、GLOSSARY 与 plan.json/plan.html，也未重新运行全量测试；以下验证计数沿用 lead 的实际执行结果。

- 审查结论（`reviewer-research-ledger`，固定点 `7a4ecc3`，实现 HEAD `853a26f`，只读）：Standards 轴 **0 硬违规**、4 条低风险判断项；Spec 轴 **0 硬违规**，无缺失/半成品/范围蔓延/实现错误，2 条低风险观察；两轴通过。
- Standards 判断项（4 条，均未修、不阻塞）：
  1. `diagnostics(claims_removed=None)` 的默认参数与 `build_research_ledger` 的 `scope = scope or {}` 超出 spec 的显式接口（Speculative Generality）；当前测试与调用方未依赖这些宽容入口。
  2. `_PROJECTIONS` 由 `_RESULT_DEFINITIONS` 再派生；新增小节时仍需同时修改八处 `analyze_*` 调用、`analyses` 字面量与结果/投影表（可维护性判断项）。
  3. 结构断言辅助 `_imported_names` 只遍历 `Import`/`ImportFrom`，属性式私有访问（如 `module._private`）与 `from . import` 相对形式可绕过（当前代码无此写法）。
  4. 冻结值对象 `ResearchLedger` 含 `MappingProxyType` 字段，`hash(ledger)` 会抛 `TypeError`（当前无调用方哈希）。
- Spec 观察（2 条，均未修、不阻塞）：
  1. `diagnostics()` 返回的 `service_failures` 为浅拷贝，嵌套 dict 与分析结果共享；旧 runner 投影同样浅拷贝（属严格保真保留行为、非回归），现有测试覆盖列表/指标 dict 层。
  2. 结构断言依赖 import 语句形态（同 Standards 判断项 ③）。
- 已核对（审查确认）：`tests/fixtures/research_ledger.json` 非自证——由固定点 `7a4ecc3` 的旧 runner 接线/投影复算，两场景 result/diagnostics 与 `EvidenceCard` 卡片输入逐字一致；测试链迁移未改断言与 fixture；`_metric` 收口无残留、分析模块间私有 import 恰剩 2 处；`result`/`diagnostics` 键序与旧投影逐字一致；无范围外改动；文档与计数同实现一致。
- 全量验证（`853a26f`，代码 `69b4f3c`，工作树干净、无并发重负载；reviewer 做定向测试期间 `check` 仍通过）：
  - `./docs/project-tracking/init.sh check`：退出 0，`1294 passed, 29 skipped`，2 条既有 websockets 弃用告警，1145.76s；`web/` 无改动，跳过前端 lint/build。
  - `./docs/project-tracking/init.sh test`：退出 0，`1724 passed, 58 skipped`，2 条既有 websockets 弃用告警，1206.53s。
  - 隔离 Vite 5179 + Chrome：`AIKA_WEB_TEST_URL=http://127.0.0.1:5179 .venv/bin/python -m pytest -q tests/test_research_browser.py -k 'investment_'` → `9 passed, 18 deselected`（19.71s）；跑完已停止该 5179 实例。
  - `git diff --check` 通过；未推送；未连接真实模型、数据库或外部数据源。
- 未修项与归属：缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单；剩余 2 处私有引用 `_format_number`（valuation→financial）与 `_caliber_text`（growth→industry）归候选 05；上述 4 条 Standards 判断项与 2 条 Spec 观察未修、仅记录，后续是否处理另行决定。
- 未验证范围：以上为离线假模型/合成语料、API 拦截浏览器用例与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；真实模型、真实数据库、真实数据源未验证；`check` 的 29 skipped 与 `test` 的 58 skipped 均为既有 opt-in/条件跳过项（如真实 PostgreSQL、浏览器未设 URL 等），本批未新增或解除跳过；浏览器投资子集只验证 Markdown 渲染与刷新后持久化，不替代真实后端浏览器验收。三张工单原记录的未验证范围不变。

## 研究行词表批次（卡 03：契约测试收敛与文档收尾，2026-12-15）

本批按 D-074 交付候选 05：卡 01 新增纯呈现词表 `aika/research_rows.py` 并收口两处格式函数（`34a566f`），卡 02 把八节 `render_*_section` 迁移到研究行（`59d1fa8`），卡 03 收敛契约测试并补文档（本节）。`research_rows` 只导入标准库（`decimal`/`typing`）、零 `aika` 导入、无 `## ` heading，不读证据卡、不跑分析、不持有 heading/前言/分组，不负责组合/核验/发布/`result` 与诊断投影/模型草稿清理；公开 `format_number`、`caliber_text`、`citation_tail`、`source_tail`、`attribution`、`cited_item`、`fact_row`、`calculation_row`、`inference_row`、`gap_row`、`note_row`、`period_change_rows`、`valuation_range_row` 与 `RISK_TRIGGER_WORDS`。八节 `render_*_section` 的全部证据/结果/推断/缺口/说明型行改由行构造器产出，标题、`##`/`###`、`INTRO` 前言、分组标签、框架规则/情景外壳、空行与排列顺序留在小节；`render_*_section` 公开签名与输出、`result.<section>` 键值/写入顺序、紧凑诊断、`model_claims_removed`、引用顺序与缺口措辞逐字不变。未改 `verification.py`、`research_publication.py`、`numeric_evidence.py`、`section_composition.py`、runner、台账、发布逻辑、`schema`/codec/研究计划/审计规则闭包与 Web；D-062～D-074 既有文本未改（D-074 保留卡 02 实现补充）。

守卫与允许例外：`note_row`/`gap_row`/`calculation_row` 在 label 或内容含 `%`/`％` 或 `RISK_TRIGGER_WORDS`（风险、不确定、波动、违约、不及预期，与 `claims_safe` 风险断言一致）时抛 `ValueError`；`fact_row`/`inference_row`/`cited_item`/`attribution` 不设守卫，事实行与引用型推断/条件行可合法内嵌含百分比或“风险”的证据原文；缺口行允许期间、条数、指标名等数字；`反证` 不在触发词内；时间触发词（当前/目前/现在/最新）不设守卫；`period_change_rows` 是唯一允许计算所得百分比的声明式行，`valuation_range_row` 使用“倍”。卡 02 的局部降级例外（用户裁定 A·保真优先）：`industry_analysis` 与 `investment_framework` 各设模块内私有 `_gap_row`/`_note_row`，默认仍调用 `gap_row`/`note_row`，仅在分析生成的证据派生字面（如两期渗透率 `12%`/`15％` 或“风险调整后”口径）触发 `ValueError` 时局部降级为无守卫 `fact_row`（缺口 `terminator=""`、说明沿用原 `terminator`，label/depth 不变），八节正文逐字不变；其他小节保持严格守卫。三处回归：`tests/test_industry_analysis.py` 的 `test_percent_unit_mismatch_gap_is_kept_verbatim_when_guarded_rows_would_reject_it`、`test_risk_word_caliber_gap_is_kept_verbatim_when_guarded_rows_would_reject_it` 与 `tests/test_framework_analysis.py` 的 `test_selected_framework_keeps_percent_unit_gap_in_condition_and_gaps`。

格式函数迁移与零私有引用：`format_number`（`quantize(Decimal("0.01"), ROUND_HALF_UP)`、千分位、去尾零与小数点、空或 `-` 返回 `"0"`、保留 `Decimal("-0.004") -> "-0"` 边界）与 `caliber_text`（`region`/`definition` 以 `、` 连接、空/缺字段返回 `"未标注"`、不额外 strip）逐字迁自 `financial_analysis._format_number` 与 `industry_analysis._caliber_text`，成为 `research_rows` 公开纯函数；`financial_analysis`/`valuation_analysis` 导入并调用 `format_number`，`industry_analysis`/`growth_analysis` 导入并调用 `caliber_text`；旧私有名删除且不保留兼容再导出（`financial_analysis._format_percent` 保留原位），结果串与渲染逐字不变。分析模块间既有 2 处私有引用（`_format_number` valuation→financial、`_caliber_text` growth→industry）归零，八节分析模块间跨模块私有 import 现为空集；`tests/test_research_ledger.py` 的 `REMAINING_PRIVATE_CROSS_IMPORTS` 更新为空集，并新增 `format_number`/`caliber_text` 归属、四个消费模块导入调用、旧私有名无残留/再导出、valuation 不导入 financial、growth 不导入 industry 的边界断言；公开跨模块引用 `growth_analysis` ← `ai_business.RISK_TERMS`、`growth_analysis`/`judgment_analysis` ← `financial_analysis.metric_entry` 保持。

测试收敛：8 个手抄兼容测试收成 1 个契约测试，并保留 judgment 无风险证据边界用例。新契约测试 `tests/test_investment_fidelity.py::test_eight_deterministic_sections_are_verifiable_and_publishable` 复用既有 `CARD_SPECS`/`COMPANY`/`_sections()`（一次台账构建八节），以 `QuestionPlan(question="单股研究", answer_type="research_report", companies=[COMPANY])` 逐节渲染并断言 `verify_answer_support(section, plan, cards, cards, question=plan.question)["status"] == "pass"`（失败信息带节名与 checks）且 `claims_safe(verification, section)`；不新造/复制语料、不改 `investment_fidelity.json`，既有 `test_eight_deterministic_sections_match_the_fixed_corpus_baseline` 未改。删除 7 个旧兼容测试：`tests/test_market_analysis.py::test_rendered_market_section_is_verifiable_and_publishable`、`tests/test_industry_analysis.py::test_rendered_industry_section_is_verifiable_and_publishable`、`tests/test_growth_analysis.py::test_rendered_growth_section_is_verifiable_and_publishable`、`tests/test_valuation_analysis.py::test_rendered_valuation_section_is_verifiable_and_publishable`、`tests/test_framework_analysis.py::test_rendered_framework_section_is_verifiable_and_publishable`、`tests/test_ai_business.py::test_render_section_and_verification_are_compatible_with_publication_rules`、`tests/test_financial_analysis.py::test_render_section_and_verification_are_compatible_with_publication_rules`；保留 `tests/test_judgment_analysis.py::test_rendered_judgment_section_is_verifiable_and_publishable`（语料不含风险证据，覆盖 D-068“不用风险字面”约束）；ai_business 原允许 `{pass, warn}` 的断言随旧用例删除，由契约统一为 `pass`（实测已 pass）。不属于这 8 个的既有验证用例（如 `test_title_year_only_does_not_break_numeric_verification`、`test_same_quarter_change_is_recomputed_and_publishable`、`test_added_section_does_not_flip_claims_safe_for_missing_metric_or_risk`）未动；除新增契约测试与删除 7 个用例外未改断言行与 fixture；`tests/test_research_rows.py` 121 条（卡 01 的 118 + 卡 02 的 3 条 renderer 结构断言）未改。既有 `tests/test_research_rows.py` 结构断言以 AST/源码谓词钉住八节不手写 `（来源：`/`来源：`、未转义 `[E`/`[{…}]` 引用 f-string 与 `公式：`/`区间复算` 声明形状、均导入并调用行构造器，行模块零 `aika` 导入/仅标准库/无 `## ` heading；`tests/test_research_ledger.py` 的 15 条断言（含台账结构、`metric_entry` 与格式函数归属）未改。

TDD 与保真：卡 01 先写 `tests/test_research_rows.py` 与台账新边界断言见红（收集期 `ModuleNotFoundError: aika.research_rows`；台账 `3 failed, 12 passed`）后实现转绿（`133 passed`）；卡 02 先加 3 条 renderer 结构断言见红（`2 failed, 119 passed`）再逐节迁移转绿（`121 passed`，加局部降级后仍 121）；卡 03 先加契约测试并在迁移后的当前实现/固定语料上直接通过（`tests/test_investment_fidelity.py` → `2 passed in 0.21s`），再删 7 个旧测试与收紧 ai_business 口径，未出现需改既有断言或 fixture 的情况。保真证据：四份 fidelity fixture（`tests/fixtures/investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json`、`research_ledger.json`）与既有断言在卡 01/02 全程未改，8 个旧兼容测试在卡 02 全程保留并通过（卡 02 20 文件 `535 passed`），卡 03 才收敛；`tests/fixtures/` 在卡 03 无改动。卡 02 另以 `git archive HEAD` 旧代码快照对比 47 个 renderer 分支用例、6 个 growth 边界与公开 `analyze_industry`/`analyze_framework` 的 `12%`/`15％` 与“风险调整后”场景，除一个不可由公开入口产生的非公开手造映射外逐字一致；八节正文、结果与诊断、引用顺序、缺口措辞继续由固定语料基线钉住。

定向测试（20 文件离线命令）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_research_rows.py tests/test_investment_fidelity.py tests/test_section_composition.py tests/test_comparability_fidelity.py tests/test_research_ledger.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_period_amount.py tests/test_numeric_evidence.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_professional_qa.py tests/test_stock_entry.py tests/test_as_of_investment.py
```

结果 `529 passed in 560.89s (0:09:20)`（退出 0，0 failed/0 skipped）。分文件：`test_research_rows` 121、`test_investment_fidelity` 2（原 1 + 契约 1）、`test_section_composition` 9、`test_comparability_fidelity` 5、`test_research_ledger` 15、`test_ai_business` 23（24−1）、`test_financial_analysis` 74（75−1）、`test_industry_analysis` 16（17−1）、`test_market_analysis` 14（15−1）、`test_growth_analysis` 13（14−1）、`test_valuation_analysis` 14（15−1）、`test_judgment_analysis` 14（不变）、`test_framework_analysis` 16（17−1）、`test_period_amount` 64、`test_numeric_evidence` 63、`test_agent_verification` 9、`test_publication_contract` 27、`test_professional_qa` 20、`test_stock_entry` 3、`test_as_of_investment` 7，合计 529（= 卡 02 的 535 + 契约 1 − 删除 7）；同 20 文件 `--collect-only -q` 分文件计数逐项一致。`git diff --check` 与 `bash -n docs/project-tracking/init.sh` 通过；`tests/conftest.py` 与 `init.sh` 定向清单沿用卡 01 登记（已含 `test_research_rows.py`）。卡 01/02 的定向计数分别为 13 文件 `336 passed` 与 20 文件 `535 passed`。

未修项与未验证范围：缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍未修，留后续独立工单；时间一致性容忍度（`temporal_consistency_check` 在证据来源年份跨 ≥2 年且正文出现“当前/目前/现在/最新”时给 `warn`，使 `claims_safe` 为假）仅记录不修：valuation“当前市盈率”与 framework 未满足条件“当前为”为已知潜在触发点，行模块不为时间词加守卫；行模块约束维持现状（守卫只及说明/缺口/通用计算行，事实/推断/引用行放行；卡 02 局部 `fact_row` 降级例外仅限行业与框架两模块，不改守卫、不扩大放行面）；未顺手修 `_format_percent` 边界、`DisclosureAmount` 技术债、非递归括注正则、`strip_*_claims` 循环重复、领域切分与兜底 heading 判断等既有债，未混入候选 06。按单卡约定，本卡未运行双轴 code-review、全量 `init.sh check`/`init.sh test` 与隔离 Vite 投资研究浏览器子集（由 lead 在批次收尾统一执行）；未运行定向 20 文件之外的其余测试（如 `test_research_browser`、Web/E2E 等）；`web/` 无改动未跑前端 lint/build；未验证真实数据源、真实模型与真实浏览器；离线假模型/合成语料验证不代表真实集成验收。

## 研究行词表批次收尾：审查与全量验证（2026-12-15）

研究行词表三张工单（卡 01 研究行模块 `34a566f`、卡 02 八节 renderer 迁移 `59d1fa8`、卡 03 契约收敛与文档 `13630f5`）实现完成后，对固定点 `76a1ca5`、实现 HEAD `71ce25e` 做了 Standards 与 Spec 双轴审查（`reviewer-renderer-interface`，只读，未改代码）；审查后在 `71ce25e`（代码为 `13630f5`，工作树干净、无并发重负载）由 lead 执行全量验证。规划状态提交 `3fb6397`、`6ea5eea` 记录进入工单 02/03，`71ce25e`、`f0e705d` 分别记录实现完成并进入审查、审查完成；本收尾基线为 `f0e705d`。本次收尾仅追加文档记录，未改代码、测试、fixture、spec、`D-074` 既有正文、GLOSSARY 与 plan.json/plan.html，也未重新运行全量测试；以下验证计数沿用 lead 的实际执行结果。

- 审查结论（`reviewer-renderer-interface`，固定点 `76a1ca5`，实现 HEAD `71ce25e`，只读）：Standards 轴 **0 硬违规**、7 条判断项；Spec 轴 **0 硬违规**，无缺失/半成品/范围蔓延，4 条低风险观察；两轴通过。审查未触发代码修改，本批没有审查修复提交。
- Standards 判断项（7 条，均未修、不阻塞）：
  1. 最严重：`aika/industry_analysis.py` 与 `aika/investment_framework.py` 的 `_gap_row`/`_note_row` 逐字重复；且 `except ValueError` 的捕获面宽于文档表述，会接住任意守卫 `ValueError`（如 `framework.name="风险偏好型框架"`、`method_note="方法含不确定边界"` 也会静默降级输出），并非只接证据派生字面。用户已裁定该局部例外（A·保真优先），故列为判断项；建议后续用专用 `ValueError` 子类或共享 helper 收紧。
  2. `research_rows.RISK_TRIGGER_WORDS` 与 `research_publication.claims_safe` 内联的风险词正则重复；测试只钉住字面，不钉住两处实现一致。
  3. 删除 7 个旧兼容测试后，`tests/test_valuation_analysis.py` 的 `_valuation_card` 成为未调用死 helper。
  4. 测试局部 `card()` 与既有 helper 重复（industry 有既有 `EvidenceCard` 辅助；framework 无既有辅助可接受；`tests/test_investment_fidelity.py` 契约测试再次构造 `EvidenceCard`）。
  5. 八节 renderer 中 `citations=[citation] if citation else []` 与 `sources=...` 约 11/9 处重复；`kind_labels` 在 `investment_framework`/`judgment_analysis` 重复定义。
  6. 测试辅助冗余/精度：`tests/test_research_ledger.py` 空集重复断言、`tests/test_research_rows.py` 重复覆盖 `-0.004 -> -0`、`_CITATION_FSTRING`/`_ATTRIBUTION_LITERAL` 覆盖有限。
  7. 历史批次“剩余 2 处私有引用归候选 05”的旧表述未加交叉引用；按 QUALITY 规则属历史记录，非现行矛盾，未改。
- Spec 观察（4 条，均未修、不阻塞）：
  1. `financial_analysis` computed 公式次行引用回退 `refs = citations or _citations([prior, current])`，对“`citations=[]` 且 prior/current 自带 `citation_id`”的手造映射与旧实现不同；公开入口必设 `citations`，固定语料/会话入口不变，已在工单 02 与 `QUALITY.md` 披露。
  2. 降级包装捕获面偏宽：未来静态文案含触发词会被静默降为 `fact_row`（当前静态文案不含触发词）；`_note_row` 保留原 `terminator`（现有命中本为 `""`，输出逐字一致）。
  3. 守卫使非行业/框架小节的手造 analysis 映射（note/gap/calculation 含 `%` 或风险词）由正常渲染变为抛 `ValueError`；公开路径触发点仅在行业/框架，属用户裁定局部例外的固有边界。
  4. 结构断言盲区：`.format` 式引用、拆分拼接、别名导入可漏检或误报；当前源码无此写法。
- 已核对（审查确认）：`research_rows` 零 `aika` 依赖、14 个公开接口、守卫与负零边界；八节迁移与四份 fidelity fixture 逐字一致；7 个旧兼容测试的删除范围与保留的 judgment 无风险证据边界用例均正确；契约测试逐节 `pass` 且 `claims_safe`；核验/发布/`numeric_evidence`/`section_composition`/runner/台账/Web 零改动；文档与计数一致。`git diff 76a1ca5..HEAD` 为 29 files, +1584/-514；`git diff 76a1ca5..HEAD -- tests/fixtures` 为空。
- 全量验证（`71ce25e`，代码 `13630f5`，工作树干净、无并发重负载）：
  - `./docs/project-tracking/init.sh check`：退出 0，`1414 passed, 29 skipped`，2 条既有 websockets 弃用告警，1178.19s；`web/` 无改动，跳过前端 lint/build。
  - `./docs/project-tracking/init.sh test`：退出 0，`1844 passed, 58 skipped`，2 条既有 websockets 弃用告警，1141.59s。
  - 隔离 Vite 5179 + Chrome：`AIKA_WEB_TEST_URL=http://127.0.0.1:5179 .venv/bin/python -m pytest -q tests/test_research_browser.py -k 'investment_'` → `9 passed, 18 deselected`（19.29s）；跑完已停止该 5179 实例。
  - `git diff --check` 通过；未推送；未连接真实模型、数据库或外部数据源。
- 未修项与归属：时间一致性容忍度（`temporal_consistency_check` 在证据来源年份跨 ≥2 年且正文出现“当前/目前/现在/最新”时给 `warn`，使 `claims_safe` 为假）仅记录不修：valuation“当前市盈率”与 framework 未满足条件“当前为”为已知潜在触发点；缺陷①（同年不同季度、`numeric_evidence` 季度粒度）仍留后续独立工单；`_format_percent` 边界、`DisclosureAmount`、非递归括注正则、`strip_*_claims` 循环重复、领域切分与兜底 heading 判断等既有债未动；上述 7 条 Standards 判断项与 4 条 Spec 观察未修/仅记录，后续是否处理另行决定。
- 未验证范围：以上为离线假模型/合成语料、API 拦截浏览器用例与本机进程验证，不代表真实数据源、真实模型质量或真实前端验收；真实模型、真实数据库、真实数据源未验证；`check` 的 29 skipped 与 `test` 的 58 skipped 均为既有 opt-in/条件跳过项（如真实 PostgreSQL、浏览器未设 URL 等），本批未新增或解除跳过；浏览器投资子集只验证 Markdown 渲染与刷新后持久化，不替代真实后端浏览器验收。三张工单原记录的未验证范围不变。

## DTO 可选字段自声明批次（卡 01，2026-12-15）

本批按 D-075 交付候选 06：把唯一针对具体 DTO 的 codec 例外（`decode_result` 的 `cls.__name__ == "EvidenceCard"` 与 `missing == {"source_type"}` 分支及注释）移回 DTO 声明。`aika/professional_qa.py` 的 `EvidenceCard` 新增 `@classmethod checkpoint_optional_fields(cls) -> dict[str, Any]` 返回 `{"source_type": ""}`；`source_type: str = ""` 字段定义、`to_dict()` 空值省略与 dataclass 字段集合不变，DTO 不 import codec。`aika/research_results.py` 新增模块私有 `_checkpoint_optional_fields(cls, names)` 读取并 fail-closed 校验声明：未定义方法视为无声明；同名属性不可调用、返回值非 mapping、键非字符串、或键不是该 DTO 真实字段（dataclass `fields` 或 BaseModel `model_fields`）时，每次解码该 DTO 都抛 `ValueError`（payload 字段齐全也校验）；未声明缺失（即使字段有默认值，如 `QuestionPlan.topics`）与未知/多余字段仍抛原 `ValueError("Missing or unexpected DTO fields")`；仅声明字段允许缺失并以声明默认值补入后再递归解码，已存在字段以 payload 为准；补齐后仍按既有顺序经过 `decode_result` 递归解码、`validate_type`、`_validate_counts` 与 `cls(**decoded)`/`cls.model_validate(decoded)`，声明默认值类型/计数不符时不单独读取期校验而是在使用时报 `ValueError`。dataclass 与 BaseModel 共用同一路径；`decode_result` 不再点名 `EvidenceCard`、`aika/research_results.py` 源码不再含 `source_type` 字面；`result_types()` allowlist（26 个 DTO，仍含 `EvidenceCard`）、`encode_result`、`validate_type`、`_validate_counts`、`_hints` 均未改；模块与 `decode_result` 文档以泛化措辞说明声明协议与约束。

改动范围与保真证据：生产代码仅改 `aika/research_results.py`（+38/-5）与 `aika/professional_qa.py`（+5/-0）；测试仅改既有 `tests/test_research_graph_state.py`（+238/-1，其中导入行 1 处调整），未新建测试文件，未改 `tests/conftest.py`、`docs/project-tracking/init.sh` 登记与既有断言/fixture；`docs/QUALITY.md` 本节定稿随本卡提交（D-075、GLOSSARY、`docs/research-state.md`、`docs/ARCHITECTURE.md` 草稿已在规划固定点 `102cdac` 写入，经核对与实现一致，D-062～D-074 既有正文未改）。行为保真：既有 `tests/test_ai_business.py::test_old_evidence_card_dto_without_source_type_is_still_decodable` 一字未改并通过（旧 `EvidenceCard` 缺 `source_type` 仍解码为 `""`、`to_dict()` 空值省略）；新检查点与 `encode_result` 仍写全字段（新增断言）；旧图检查点在 `raw_cards`、`evidence_cards`、`candidate_entries`、`candidates` 4 条嵌套路径删去 `source_type` 后经 JSON 往返仍解码等于 `graph()`、4 张恢复卡片 `source_type == ""`、再编码与 `encode_graph_state(graph(), **META)` 逐字一致且含 `source_type` 字段；旧图删除其余 32 个默认字段（`fields(EvidenceCard)` 中除 `source_type` 外的默认字段，测试断言恰为 32 个）逐一被 `decode_graph_state` 以 `Missing or unexpected DTO fields` 拒绝；真实 `EvidenceCard` 编码 payload 删除 `source` 被 `decode_result` 拒绝；既有 `test_corrupt_graph_checkpoint_is_rejected` 的 `pop('topics')`、往返、身份/配置绑定与 `test_query_result_codec_rejects_dynamic_types` 等断言未改并全部通过。结构断言仅针对 `aika/research_results.py` 源码与 `decode_result` 源码，并断言 allowlist 仍含 `EvidenceCard` 且为 26 个 DTO；未改 `validate_type`/计数校验/allowlist、从 dict 重建卡片路径（`research_audit_store`、`research_runtime.rehydrate`/导入卡片、`to_dict` 消费方）、`schema v3`/runner v2/codec v1、审计/计划/核验/发布/Web 与 D-062 语义；仅声明 `EvidenceCard.source_type`，未迁移其他 DTO、未修既有缺陷、未混入其他候选。

TDD 与新增测试：先改 `tests/test_research_graph_state.py` 见红（实现前：`9 failed, 58 passed`；失败项为 `EvidenceCard.checkpoint_optional_fields()` 协议断言、codec 结构断言、合成 dataclass/BaseModel 声明缺失解码、4 条坏声明参数化与声明默认值类型不符；既有旧检查点用例及旧图回归用例改造前已通过，作回归保护），再实现转绿（同文件 `67 passed in 0.30s`）。新增 11 个测试函数、14 条用例：协议断言 1、结构断言 1、旧图 `source_type` 缺失回归 1、其余 32 个默认字段缺失拒绝 1、真实 `EvidenceCard` 缺 `source` 拒绝 1、合成 dataclass（字段默认 `"current"` vs 声明 `"legacy"` 的缺失解码与再编码、未声明有默认值/必填字段缺失拒绝、多余字段拒绝）2、坏声明（指向不存在字段、不可调用、非 mapping、非字符串键）参数化 4、声明默认值类型不符仅在缺失使用时拒绝 1、合成 BaseModel（声明缺失解码、未声明缺失与多余字段拒绝）2。合成 DTO 通过测试内 `monkeypatch.setattr(aika.research_results, "result_types", lambda: {**原表, 合成类名: 合成类})` 临时进入 codec，monkeypatch 自动还原，生产 allowlist 与 `result_types()` 不变；测试不 import 私有名或其他测试模块。

定向命令（9 文件离线，基线 2026-12-15 收集 156 条）：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_research_graph_state.py tests/test_ai_business.py tests/test_research_query_reuse.py tests/test_source_metadata.py tests/test_qa_capabilities.py tests/test_research_resume.py tests/test_research_resume_integration.py tests/test_research_runtime.py tests/test_research_invalidation.py
```

结果 `170 passed in 124.95s (0:02:04)`（退出 0，0 failed/0 skipped）。分文件收集（`--collect-only` 2026-12-15，实现后）：`test_research_graph_state.py` 67（基线 53 + 新增 14）、`test_ai_business.py` 23（不变）、`test_research_query_reuse.py` 6、`test_source_metadata.py` 4、`test_qa_capabilities.py` 3、`test_research_resume.py` 14、`test_research_resume_integration.py` 21、`test_research_runtime.py` 26、`test_research_invalidation.py` 6，合计 170（基线 156 + 新增 14，与运行一致）。`git diff --check` 通过；`bash -n docs/project-tracking/init.sh` 通过；未新增/删除测试模块。既有 `tests/test_ai_business.py` 未出现在本卡改动文件中（断言与 fixture 未改）。

未验证范围与批次收尾：按单卡约定，本卡未运行全量 `init.sh check`/`init.sh test` 与隔离 Vite 投资研究浏览器子集（由 lead 在批次收尾统一执行：以规划固定点 `102cdac` 的双轴 code-review、全量 `init.sh check`/`init.sh test`、隔离 Vite 投资研究浏览器子集；不推送、不改写历史）；未运行定向 9 文件之外的其余测试；`web/` 无改动因此未跑前端 lint/build；未连接真实模型、数据库或外部数据源，真实旧数据文件未重放，旧检查点由编码后删字段的合成 payload 模拟；离线假模型/合成语料验证不代表真实集成验收。未修既有缺陷，D-062～D-074 未重开，其他候选未混入。

## DTO 可选字段自声明批次收尾：审查与全量验证（2026-12-16）

DTO 可选字段自声明单卡（卡 01，代码 `42d12af`）实现完成后，对规划固定点 `102cdac`、实现 HEAD `47555af` 做了 Standards 与 Spec 双轴审查（`reviewer-dto-optional-fields`，只读，未改代码）；审查后在 `47555af`（代码为 `42d12af`，工作树干净、无并发重负载）由 lead 执行全量验证。规划提交 `102cdac` 发布规格与任务卡，`42d12af` 为实现、`47555af` 记录实现完成并进入审查、`230e05f` 记录审查完成；本收尾基线为 `230e05f`。本次收尾仅追加文档记录，未改代码、测试、fixture、spec、GLOSSARY、`D-062`～`D-074` 与 plan.json/plan.html，也未重新运行全量测试；以下验证计数沿用 lead 的实际执行结果。

- 审查结论（`reviewer-dto-optional-fields`，固定点 `102cdac`，实现 HEAD `47555af`，只读）：Standards 轴 **0 硬违规**、3 条判断项 + 1 条边界观察；Spec 轴 **0 硬违规**，协议/旧分支、fail-closed、保真、测试 seam、计数全部通过，4 条低风险文档/过程观察；两轴通过。审查未触发代码修改，本批没有审查修复提交。
- Standards 判断项（3 条 + 1 条边界观察，均未修、不阻塞）：
  1. 合成 dataclass/BaseModel 的 `pop`/解码/再编码测试形状重复。
  2. `evidence_card_nodes`/`evidence_cards` 两个遍历 helper 并存；用途不同，可接受。
  3. `test_codec_has_no_evidence_card_specific_branch` 名称只体现“codec 无 EvidenceCard 特定分支”，未体现该测试同时断言 allowlist 身份与数量。
  4. 边界观察：若 `checkpoint_optional_fields` 可调用但签名错误（如漏 `@classmethod`），`declaration()` 抛 `TypeError` 而非 `ValueError`；仍 fail-closed，但错误类型不统一，spec 未枚举该形态。
- Spec 观察（4 条低风险文档/过程观察，均未修、不阻塞）：
  1. D-075 缺“未验证范围”（spec 要求记录）；属文档缺口、无行为影响，本次收尾已在 D-075 末尾补记。
  2. 工单 Comments 的红/绿记录未给完整命令/env（绿命令与 env 在 `QUALITY.md`）；本次收尾在工单 Comments 补全引用。
  3. D-075、`GLOSSARY.md`、`docs/research-state.md`、`docs/ARCHITECTURE.md` 在规划固定点 `102cdac` 已定稿，未随实现提交 `42d12af` 改动，故不在固定点 diff 内；内容已核对一致，属过程记录观察。
  4. 声明默认值的计数校验分支无专门回归；实现与探针已覆盖，spec 只要求类型不符用例。
- 已核对（审查确认）：`EvidenceCard.checkpoint_optional_fields() == {"source_type": ""}`；DTO 不 import codec；`aika/research_results.py` 无 `source_type` 字面、不点名 `EvidenceCard`、allowlist 仍为 26 个且含 `EvidenceCard`；旧检查点与旧图 4 条嵌套路径缺失解码为 `""`、其余 32 个默认字段缺失仍拒、`QuestionPlan.topics` 缺失仍拒、多余字段仍拒；合成 DTO 仅经临时 `monkeypatch` 覆盖 `result_types()` 并自动还原；测试 9 文件收集 170（67/23/6/4/3/14/21/26/6）；`tests/test_ai_business.py`、`tests/conftest.py`、`docs/project-tracking/init.sh` 未改，无新测试文件。
- 全量验证（`47555af`，代码 `42d12af`，工作树干净、无并发重负载）：
  - `./docs/project-tracking/init.sh check`：退出 0，`1428 passed, 29 skipped`，2 条既有 websockets 弃用告警，1162.21s；`web/` 无改动，跳过前端 lint/build。
  - `./docs/project-tracking/init.sh test`：退出 0，`1858 passed, 58 skipped`，2 条既有 websockets 弃用告警，1193.78s。
  - 隔离 Vite 5179 + Chrome：`AIKA_WEB_TEST_URL=http://127.0.0.1:5179 .venv/bin/python -m pytest -q tests/test_research_browser.py -k 'investment_'` → `9 passed, 18 deselected`（19.88s）；跑完已停止该 5179 实例。
  - `git diff --check` 通过；未推送；未连接真实模型、数据库或外部数据源。
- 未修项与归属：上述 Standards 判断项与 Spec 观察均未修、仅记录（D-075 未验证范围由本次收尾补记）；只声明 `EvidenceCard.source_type` 一个字段，未迁移其他 DTO；时间一致性容忍度、缺陷①（同年不同季度、`numeric_evidence` 季度粒度）、`DisclosureAmount`、非递归括注正则、`strip_*_claims` 循环重复等既有债未动；后续是否处理另行决定。
- 未验证范围：以上为离线假模型/合成语料、API 拦截浏览器用例与本机进程验证，不代表真实模型质量或真实前端验收；真实模型、真实数据库、真实外部数据源未验证；真实旧检查点文件未重放，旧检查点由编码后删字段的合成 payload 模拟；真实浏览器端到端未验证（浏览器投资子集为 API 拦截用例）；`check` 的 29 skipped 与 `test` 的 58 skipped 均为既有 opt-in/条件跳过项，本批未新增或解除跳过。卡 01 原记录的未验证范围不变。
