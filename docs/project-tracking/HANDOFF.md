# 当前交接

## 2026-12-08 p1 Git交付

- 模式：Standard（仅Git交付与范围核对，不重跑实验、不修改业务/数据）。用户授权只提交本轮p1及必要依赖；纳入p1工具/摘要证据、P9冻结阈值config，以及交接/进度的对应新增条目。
- `data/` CSV及JSONL、既有业务/前端和其余历史文档差异保留在本地，未纳入本次提交；本机完整会话备份、原始运行目录与会话正文不上传；两份含CSV原文的check压缩日志也保留本机，Git发布验证摘要及原哈希，见p1/GIT-PUBLICATION.md。
- 验证沿用p1的78项状态/工作区测试、12项防护测试和15轮（含idle）正确性/历史哈希核对；默认check退出2的既有data空白阻断如实保留。提交前另核对暂存范围、空白及发布摘要哈希。

## 2026-12-08 改进执行 p1 完成：隔离副本与未优化实现基线

- 模式：Explore（仅新增离线驱动、备份及基线；业务实现不改）。[报告及复现入口](../../plan/remediation-p1/report.md)配套README、新config/哈希、summary、诊断及trace索引；改进p1与历史性能P1～P9分别标识，后续p2～p16未实施。
- 当前HEAD `e79bd08484c3e03675fb3532e1701ee096ee741f`；新执行根 `/home/sanmu/.codex/experiments/aika-persistence-p1-20261208T041904539568Z`，正式轮 `p1-1796703648828909289`。完整会话/工作区普通复制、不同inode、全部字节回读及新目录读取/引用闭包通过；backup/只读保留，restore-check/为恢复验证副本。当前未提交差异、源码快照、输入/备份/历史全量清单均保留。config SHA-256 `014259d560073b743ac68473463e8bde6f3819bd7630b91e1f911eb26898c5ed`。
- 原P3实际1811片/2903字，seed1383事件/130 manifest/176引用对象；4636字核查报告单独哈希。性能只比较seed后的新增正文；synthetic新任务与历史缺陷独立副本分目录/清单封存，未向历史任务补造审计、未发布或升级合同。
- 新驱动固定实际源码及驱动pins，不关闭哈希检查、不改旧脚本。20/s、5/s各BC/CB/BC，共12正式轮，另4轮8片预热、6轮保护探针和3轮60秒idle；180/422秒上限、warm-cache、250ms原sink、完整校验/真实fsync和50ms心跳保持，计时包装及调用计数两组一致，所有业务优化开关关闭，D不运行。
- 基线结果：20/s六轮及5/s三轮C均unfinished，共9截尾；5/s三轮B全量2903字，生产362.034/362.004/362.007秒，保存拖尾0.835/0.866/1.398秒。正式C仅前缀通过，不当完整交付；C/B四项完整时间比较均not_evaluable，不以截尾下界代入完整中位。20/s C心跳p95约980～993ms，5/s C约1124～1139ms，保留同期锁/保存/SSE原始证据；不把跨历史阶段差异归因为优化。
- 验证：15轮（含idle）原始数据/正文/历史预算计划与对象/seq/event_id/revision及1597条新增正文SSE分段关联核对通过；备份/恢复/引用闭包与P1～P9原件/全部历史产物初末哈希保持。状态/工作区78 passed（4.88秒）；12项防护/信号/哈希/缺失fixture反例、预热及截尾探针通过。默认check退出2，既有data空白阻断于pytest之前，完整压缩日志见报告results/validation/，不记作通过。
- 失败保留：首次prepare误读不存在的tests/__init__.py；第一版计数器普通Lock存在SIGTERM重入风险，自检后对自身编排进程SIGINT受控中止，完整已完成轮与中止轮保留在旧新建根，不混入权威基线。新根采用RLock且受控信号测试通过，整套重新采集；不是隐去失败或拼接版本。
- 正式轮模型/embedding/数据库/外网调用及尝试0，仅本轮独占localhost SSE；负向自测故意拒绝单列。进程guard不是OS沙箱，来源有效性仅冻结fixture假设；未做真实服务/浏览器/部署验收，未启动或重启现有服务、未提交推送。features/DECISIONS不改。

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
- 证据与复现：`/tmp/aika-p7-p10-09um5r_o/`，详见[阶段实施记录](../../plan/reconstruct/2026-12-05construct.md#p7p10-实施记录2026-12-06)。退役前315份文件、差异与源码包/哈希保存；历史实验用原冻结版本、数据和评分在新目录复现，旧材料不改。既有p1～p6差异、两份用户抽取计划与冻结夹具保持；未调用真实服务、迁移数据库、提交或推送。

## 2026-12-06 重构 p4～p6：公共支持与运行器共享能力

- 模式：Strict（当前 p6 涉及运行器共享能力与恢复 DTO 类归属，需独立审查及隔离副本验证；已完成的 p4/p5 按 Standard 执行）。
- 已完成：p4/p5（R2）及 p6（R3 的共享能力提取）；p7～p21 待实施。43 项共享辅助定义/常量归入 `tests/support/` 的 14 个职责模块，原测试函数、断言与 fixture 保持；所有 `from tests.test_*` 工具借用（含子进程代码字符串）已迁移，三个测试模块的 `-m` 故障子进程入口继续保留。
- 开发工具：纯观察、保持性核查、哈希和完整目录备份移到 `scripts/support/`，测试与验收脚本共同使用；原测试观察模块退出。准备/观察/备份不再加载 pytest 或假模型，普通 API 导入不加载开发支持。新准备包冻结全部支持模块；额度、账本追加、失败/unknown 计额及旧 manifest/产物未改。
- 运行器：`agent_state.py` 唯一定义两类 DTO，旧路径重导出相同类；`agent_support.py` 提供显式规划、结果组装、计时与合并。LangGraph 不再继承/导入 legacy，legacy 仍保留原执行分支和薄包装。节点、操作身份、receipt、预算及 schema v3/runner v2/codec v1 未变。详情见[实施记录](../../plan/reconstruct/2026-12-05construct.md)，决策见 [D-031](DECISIONS.md#d-031运行器共享能力显式化与开发支持依赖归属2026-12-06)。
- 实际验证：p4 前后均收集 406 项，27 个来源/消费者文件 **399 passed、7 skipped（323.60s）**，跳过的是未配置 `AIKA_WEB_TEST_URL` 的浏览器用例；p5 两文件 **46 passed（81.46s）**；p6 指定六文件 **153 passed（43.11s）**；随后默认 check **498 passed（296.22s；命令总耗时 297.191s）**。均退出 0，未报告告警；check 的 task-gate/diff 通过，Web 无改动按脚本跳过前端 lint/build。未跑全量 pytest、真实浏览器或真实服务验收。
- Strict 验证：独立只读审查通过逻辑/DTO/节点与八个恢复存储文件保持性；三处旧检查点复制到新目录由新代码恢复完成，新增查询均 0，查询阶段新增假模型 json2/answer1，完整草稿后与发布前新增模型 0。原目录及备份分别 13/34/37 文件的哈希一致；实际加载 131 份原 Python 代码的隔离回滚也恢复了新 DTO 草稿检查点，新增模型/查询 0，34 文件原目录/备份保持。旧账本、成果、引用和收据由独立审查重新核对。
- 失败与证据：首轮 p4 收集因三处导入插入 fixture 装饰器之间而失败，修正后收集清单/原断言一致；失败日志保留。首轮副本探针正确被默认关闭恢复拒绝，失败目录保留；第二轮仅在探针进程局部开启恢复，原离线函数和用户 `.env` 不变。证据在 `/tmp/aika-reconstruct-z18xcbx4/`：`p4-*-collection*.log`、`p4-tests.log`、`p5-tests.log`、`p6-core-tests.log`、`p6-check.log`、`p6-copy-results.json`、`p6-rollback-results.json` 与 `p6-rollback.log`。
- 收尾与边界：AST/字节保持性、全部消费者收集执行、导入残留、文档链接/步骤/Bash 和差异检查通过。保留既有 p1～p3 改动、交接和用户资料；冻结测试资料、用户会话、调用账本、历史结果及 `.env` 保持。未连接真实数据库、调用付费模型、提交或推送；未开始删除 legacy/workflow。

## 2026-12-06 重构 p2/p3：失效辅助代码清理

- 模式：Standard（清理已核实的无调用函数，保留公开占位后端的弃用兼容入口）。
- 已完成：p2/p3（R1）。QA 清理 7 个无有效调用函数及孤立导入，报告清理七个旧 Markdown 拼装函数和十个孤立辅助函数；保留当前报告模型/渲染入口、公司表、覆盖率、风险和缺口逻辑。删除清单与保留原因见[原计划 R1 实施记录](../../plan/reconstruct/2026-12-05construct.md#r1-实施记录2026-12-06)。操作步骤现为 p1～p3 完成、p4～p21 待实施。
- 兼容：`format_history_for_prompt` 仍供旧 `chat_text` 接口使用；当前证据转换与专业回答降级保留。按用户选择保留 `PostgresResearchBackend` 原模块/包导出、构造参数和四个方法签名，仅实例化时以 stacklevel=2 发出 DeprecationWarning，方法仍明确抛出 NotImplementedError；普通导入不告警、不创建数据库客户端。正式 Web `PostgresRetrievalStore` 未改，决策见 [D-030](DECISIONS.md#d-030保留未实现-postgresql-core-后端的弃用兼容入口2026-12-06)；不承诺自动迁移或后续实现。
- 实际验证：修改前 p2 为 43 passed（2.36s）、p3 为 31 passed（1.33s）；各批修改后 p2 **43 passed（2.07s）**、p3 **35 passed（1.17s）**，命令总耗时分别 3.021s、1.726s，均退出 0，0 failed、0 skipped，未报告未捕获告警。p3 新增 4 项兼容用例，显式捕获弃用警告；新进程将 DeprecationWarning 视为错误的两种导入探针通过。日志在 `/tmp/aika-reconstruct-76zoLb/` 的 `p2-before.log`、`p3-before.log`、`p2-after.log`、`p3-after.log`，不据小样本耗时宣称性能提升。
- 自检：保留函数/类的 AST 与修改前一致，后端签名一致，被删函数无有效代码引用，孤立导入清理完毕；同名的其他模块实现保留。文档链接、步骤结构和 Bash 语法、`git diff --check` 与既有内容保持性检查通过；未重跑默认 check、全量 pytest、前端或真实集成，不将 p1 的 493 项结果算作本次代码验收。
- 边界：基于 `ea0a8d4303c5973e75c6211ae661e741cd9d0a2a` 和既有 p1 文档继续工作。保留全部原交接、R0 记录及用户未跟踪资料；未改运行器、恢复/持久化格式、`.env` 或历史实验产物，未连接真实数据库或调用付费模型，未提交或推送。下一步为 p4/p5 测试支持代码整理，尚未实施。

## 2026-12-06 重构 p1：调用边界与验证基线

- 模式：Standard（调用审计、一次离线默认检查与文档归档；不实施代码清理）。
- 已完成：根 AGENTS、最新交接、架构与质量说明阅读，`init.sh status`、四类入口与配置审计、清理候选引用核查；详情见[原计划 R0 核查记录](../../plan/reconstruct/2026-12-05construct.md#r0-核查记录2026-12-06)。[操作步骤](../../plan/reconstruct/2026-12-05construct-steps.md)中的 p1 完成，p2～p21 待实施。
- 代码基线：`main`，`ea0a8d4303c5973e75c6211ae661e741cd9d0a2a`，Python 3.11.15。开工已有 HANDOFF 新增 20 行、未跟踪的 `plan/reconstruct/` 与 `plan/抽取优化/`；原文和用户资料全部保留。本轮只更新原计划、操作步骤与本交接，不修改业务、测试或配置代码。
- 调用边界：保留 Web 会话 JSON/成果工作区、独立研究 JSONL、Core SQLite/CSV MCP/CLI 和独立评测入口。legacy/workflow 仍可达，默认 LangGraph 仍依赖 legacy 共享代码；10 个无仓库内调用的旧函数列为可清理候选，占位 `PostgresResearchBackend` 因包导出列为对外兼容待处理，本轮均未删除。图谱代码/示例默认 auto，本机 `.env` 为 csv；工作区默认开启、恢复默认关闭，独立研究未接入会话检查点恢复。
- 离线基线：已在项目根专用终端原样定义操作步骤中的 `offline_pytest`，临时根目录 `/tmp/aika-reconstruct-tWq90L`。实际执行一次 `CONVERSATION_DATA_DIR="$reconstruct_case_root/conversations" ./docs/project-tracking/init.sh check`：**493 passed，0 failed，0 skipped，未报告告警**，pytest 311.78s，整条 check 312.701s，退出码 0；Task gate、差异检查通过。Web 无改动，前端 lint/build 按脚本跳过。原始日志 `/tmp/aika-reconstruct-tWq90L/check.log`；本次是新运行结果，不继承历史验收。
- 隔离与边界：检查脚本清空数据库地址、模型/embedding 密钥与 embedding 模型，禁用 PostgreSQL 并强制 CSV；测试函数未全局开启恢复或破坏性数据库测试，恢复机制用例仍可通过各自 fixture 显式开启。未连接真实数据库、调用付费模型、修改 `.env`、覆盖历史报告/会话/账本、提交或推送。未运行全量 pytest、浏览器或真实服务验收。
- 文档收尾：相对链接、步骤编号与字段、离线函数 Bash 语法、既有内容保持性及 `git diff --check` 检查通过；仅文档回写，未重复默认检查。下一步可按 p2 范围处理 QA 旧辅助函数，修改前仅补跑相关离线测试；冻结夹具保持原样，输出继续放临时目录。

## 2026-12-05 重构操作步骤

- 模式：Explore（基于既有计划细化操作文档，本轮不实施重构）。
- 已完成：[重构操作步骤](../../plan/reconstruct/2026-12-05construct-steps.md)，将 R0～R7 拆为 p1～p21，每步采用“操作细节 / 验收成果”格式，说明目标文件、操作顺序、定向验证、兼容/回滚及真实集成授权边界；全部步骤待实施。
- 文档验证：p1～p21 编号连续且各含两类要求字段，1 个相对链接、46 个测试文件路径有效，1 段 Bash 语法与 `git diff --check` 通过；未执行文中测试。
- 范围：仅新增操作文档并追加本节，保留原计划、既有交接和用户未跟踪资料；未修改业务/测试/配置代码，未删除文件，未执行文中测试、模型或数据库操作，未提交或推送。

## 2026-12-05 重构计划

- 模式：Explore（将静态分析整理为实施计划，仅编写文档）。
- 已完成：[重构计划](../../plan/reconstruct/2026-12-05construct.md)，按 R0～R7 说明基线、无调用代码、测试公共支持、运行器收敛、降级策略、模块拆分、前端与 CI 整理；区分保留能力、清理候选及真实集成边界。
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
