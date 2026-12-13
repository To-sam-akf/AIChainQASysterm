# AIKA 代码重构计划

日期：2026-12-05  
状态：2026-12-06 已完成 p1～p10（R0～R3 完成，R4 的 p9/p10 完成）；p11～p21 待实施。普通 legacy/workflow 已退役。  
当前模式：Strict（p7～p10 运行器、恢复、模式和来源语义；独立审查及隔离恢复/回滚完成）；后续按各阶段实际影响选择模式。

## 1. 目标与范围

本次重构围绕三个目标展开：收敛研究执行路径、清除失效旧代码、降低维护与验证成本。保留证据驱动投研的主要能力，包括产业链分析、公司比较、风险识别、资料管理、报告生成、引用回查和显式中断恢复。

默认保留两类交付入口：

- Web/API：React → FastAPI → 会话任务 → QAEngine → LangGraph → 检索、生成、核验与成果保存。
- MCP/CLI：通过 AIKA Core 的 SQLite/CSV 等实现提供本地研究工具、索引与安装能力。

独立研究任务继续保留入口，逐步复用共同研究能力，不在本轮直接删除其 API、任务存储或报告功能。MCP/SQLite 是已有交付能力，不因它与 Web 使用不同存储就视为冗余。

本计划不包含新的业务功能、数据库迁移、分布式调度、鉴权系统或整套技术栈替换。历史实验结果、原始调用账本、冻结资料与哈希清单保持原样。

## 2. 当前基线与主要问题

以下数字来自本轮静态统计，包含注释和空行，不是覆盖率、性能指标或预计可删除量。

| 范围 | 当前规模 | 主要观察 |
| --- | --- | --- |
| `aika/` | 131 个 Python 文件，约 4.3 万行 | Web、工具包、评测与历史兼容逻辑位于同一包下 |
| `tests/` | 77 个 Python 文件，约 1.7 万行，包含辅助文件 | 24 个文件有 52 处对其他 `test_*.py` 模块的导入 |
| `scripts/` | 30 个 Python/脚本文件，约 5000 行 | 数据处理、评测、阶段验收工具混放 |
| `qa_engine.py` | 2707 行 | 配置装配、历史处理、检索、生成与 workflow 职责集中 |
| `web/src/App.tsx` | 2586 行 | 会话状态、订阅、交互和多类详情展示集中 |
| 默认本地 `check` | 显式列出 32 个测试文件 | 已覆盖多层恢复和阶段验收，需按风险重新组织 |

业务与技术基线见 [架构现状](../../../docs/ARCHITECTURE.md)、[质量与验证](../../../docs/QUALITY.md)、[研究状态说明](../../../docs/research-state.md) 和 [当前交接](../../../docs/project-tracking/HANDOFF.md)。

2026-12-05 基线耦合：`LangGraphAgentRunner` 继承 `AgentRunner`，复用规划、结果组装及其他方法；集中协调器也从 `agent_runner.py` 导入状态和合并函数。2026-12-06 p6 已将共享能力提取并解除继承；旧导入兼容和 legacy 分支仍保留，不能直接删除该文件。

## 3. 保留、清理与隔离的原则

| 对象 | 处理方向 | 条件与边界 |
| --- | --- | --- |
| 无调用的旧函数 | 优先核实后删除 | 检查仓库引用、动态调用、对外导出和包接口 |
| legacy Agent、固定 workflow | 逐步退役为目标 | 先提取共用能力，再核对调用方、评测用途和冻结配置兼容性 |
| 正式研究中的隐式服务降级 | 收紧 | 服务不可用明确返回原因，已有成果继续可读 |
| 离线演示和模板回答 | 集中到显式演示模式 | 避免混入普通研究路径；保留无外部服务的开发方式 |
| 证据不足、核验失败后的结论收缩 | 保留 | 缺口、warn/partial 与来源约束属于业务语义 |
| 核心单元测试与集成测试 | 保留并整理 | 保障数值、引用、预算、数据与恢复，不按名称批量删除 |
| 重复或阶段性实现探针 | 逐项合并、改写或移出默认检查 | 先确认替代测试覆盖同一风险；保留可复现的历史材料 |
| Smoke | 统一入口、调整频率 | 区分启动检查、质量诊断和真实集成 |
| 评测与阶段验收脚本 | 与业务运行隔离 | 优先整理依赖和运行入口，不一次性搬迁整套评测平台 |
| 历史实验结果与清单 | 保持原样 | 不以代码整理为由删除、覆盖或重写 |

## 4. 分阶段实施

顺序：R0 → R1 → R2 → R3 → R4 → R5 → R6 → R7。每个阶段保持可运行，只在该阶段的验证通过后继续；提交和推送仍按项目授权规则执行。

### R0：确认基线与实际调用边界（Standard）

1. 查看工作树，保留既有修改及未跟踪资料；记录当前代码版本。
2. 核对 Web 会话、独立研究、MCP/CLI、评测脚本的调用路径与配置入口。
3. 对 R1 清理候选建立简短的引用核对记录，直接记在本计划或交接，不新增固定套装文件。
4. 使用隔离会话目录和临时夹具，运行与候选相关的定向测试；实施前运行一次现有 `init.sh check`，保留实际通过、失败及跳过情况。
5. 记录相关检查耗时，供后续比较；不沿用历史通过数量作为当前结果。

完成条件：明确各入口仍需保留的行为、清理候选的调用者及可重复执行的离线验证方式。未运行真实服务时明确记录未验证。

#### R0 核查记录（2026-12-06）

**代码与工作树。** 模式：Standard。已阅读根 `AGENTS.md`、最新交接、`docs/ARCHITECTURE.md`、`docs/QUALITY.md` 及相关实现，并执行 `./docs/project-tracking/init.sh status`。代码版本为 `main` 的 `ea0a8d4303c5973e75c6211ae661e741cd9d0a2a`，Python 3.11.15。开工既有差异为 `docs/project-tracking/HANDOFF.md` 新增 20 行，以及未跟踪的 `plan/archive/reconstruct/` 两份计划和 `plan/抽取优化/` 两份用户资料。验证后工作树状态一致；本次仅在原计划、操作步骤与交接中归档结果，保留既有内容。

**业务与入口。** AIKA 面向 AI 算力产业链证据投研，提供产业链分析、公司比较、风险审查与报告，保留原文引用、数值核验和缺证时的 warn/partial。四类入口均保留：

| 入口与调用者 | 运行器和调用路径 | 存储、配置与边界 |
| --- | --- | --- |
| Web 会话：React/Vite → FastAPI 消息、流式与恢复 API | `conversation_tasks` → `QAEngine` → `QAAgent` → 默认 `LangGraphAgentRunner` / 集中协调器；知识管理命令另经 `knowledge_base` | 会话 JSON 是唯一进度权威，成果与图检查点先落对象再引用；目录由 `CONVERSATION_DATA_DIR` 控制，默认 `data/conversations`。原文/结构化/语义检索使用 PostgreSQL，图谱使用 CSV/Neo4j；限单用户、单后端进程写同一目录 |
| 独立研究：`POST /api/agent/tasks`、`main.py agent` | `agents/research_agent.ResearchAgent` → `QAAgent` → 所选 Agent 或 workflow；包装五类任务并生成报告 | `AgentTaskStore` 追加 JSONL，默认 `data/agent_tasks/agent_tasks.jsonl`；API 使用 `AGENT_TASK_DIR`，CLI 使用 `--task-dir`。复用 QAEngine 服务配置，但不使用会话研究状态、持久预算或检查点恢复 |
| MCP/公开 CLI：第三方 Agent → FastMCP；安装后的 `aika` 命令 | `aika_mcp.server` → handlers → AIKA Core 后端；`aika_cli` 提供样例、索引、诊断及安装 | SQLite FTS5 / CSV；请求指定 backend/home/profile，`AIKA_HOME` 默认 `~/.aika`、profile 默认 sample，CSV 使用 `AIKA_CORE_DATA_DIR/GRAPH_DIR/RESEARCH_DIR`。auto 有 SQLite 索引时选 SQLite，否则带告警回落 CSV；不经 Web 会话运行器。反证审查的 `AIKA_EVIDENCE_UX_LLM_MODE` 默认 auto，配置模型时可能调用 LLM，不能将整个 MCP 入口视为纯离线 |
| 评测：`main.py eval`、smoke 与专用评测脚本 | QA benchmark 调用 QAEngine，RAG 使用专用检索评测器，Agent 评测调用 ResearchAgent；A/B/E/F 使用实验专用路径 | QA/RAG 报告由 `EvalRunStore` 保存 JSONL，API 使用 `EVAL_RUN_DIR`，CLI 使用 `--report-dir`；Agent 使用 `--task-dir`。题集、limit、评分模式、模型/embedding 及实验冻结配置各自控制；诊断退出 0 不等于研究质量验收，不把评测期望字段送入研究上下文 |

**配置与恢复。** 仅核对上述非敏感配置，未输出密钥或数据库地址：

- `QA_ENABLE_AGENT` 默认 true；QAEngine 当前只把字面值 false 当作关闭，API 的布尔解析另支持 0/no/off，存在解析口径差异，本步只记录。关闭 Agent 后仍可进入固定 workflow，并保留答案核验。
- `QA_AGENT_RUNNER` 默认 langgraph，显式 legacy 仍可达；非法值目前归一化为 langgraph。默认 LangGraph 继承 `AgentRunner`，不能通过移除选择器直接删除其实现文件。
- `QA_GRAPH_BACKEND` 在代码与 `.env.example` 中默认 auto；auto/neo4j 会尝试 Neo4j，失败时仍可能保留 CSV。README 的默认 CSV 表述与该默认配置存在差异。本机 `.env` 在本次所查开关中仅显式设置该值为 csv；进程环境未设置这些开关。离线检查显式强制 csv，不触发该自动选择。
- `QA_RESEARCH_WORKSPACE_ENABLED` 默认 true，仅默认 LangGraph 会话创建持久研究工作区；关闭停止新建，已有成果继续兼容读取/导出。`QA_RESEARCH_RESUME_ENABLED` 默认 false，本机未另设；该准入开关独立于冻结配置指纹，经受控关闭/重启生效，客户端构造前与领取 attempt 前均检查。
- 新会话恢复状态为 schema v3 / runner v2 / codec v1；启动只本地扫描并标记 interrupted，不自动研究。显式 POST resume 校验请求身份、检查点、revision、配置/模型/版本及来源，复用成功查询、完整草稿与累计预算；GET/SSE 不执行研究，完成结果幂等返回。旧格式只读兼容，不猜测续跑位置；恢复不能切换到 legacy/workflow。独立研究 JSONL 与 MCP 索引不充当会话恢复权威。

**清理判断。** 用 `rg -n -w` 核查完整符号，并检查模块导入、包导出、字符串引用、业务/脚本/测试及文档使用；静态搜索不能证明仓库外没有使用者。

| 分类 | 对象 | 本次证据与后续边界 |
| --- | --- | --- |
| 可清理（仓库内候选） | QA 的 `build_answer_prompt`、`build_evidence`、`fallback_answer`；报告的 `markdown_compare_table`、`markdown_risks`、`markdown_gaps`、`markdown_executive_page`、`markdown_coverage_audit`、`markdown_evidence_summary`、`markdown_evidence_appendix` | 业务、脚本、测试及包导出中仅发现这 10 个函数的定义，文档提及来自重构计划；未发现动态字符串调用。留到 p2/p3 逐项清理，本步不删除 |
| 需要迁移调用者 | legacy `AgentRunner`、共享状态/合并函数、固定 workflow | `QAAgent` 的同步/流式分支可选 legacy；LangGraph 继承并导入旧运行器，集中协调器导入状态与合并函数，结果/评测模块及多份测试也有引用。`test_agent_runner.py` 和 `test_rag_qa.py` 保留 legacy/workflow 行为测试；架构与研究状态文档仍说明兼容路径。先迁移共用能力与有效调用者 |
| 对外兼容待处理 | `PostgresResearchBackend` 占位类 | 四个方法仅抛出 `NotImplementedError`，仓库内未发现业务实例化或专属测试，但 `backends/__init__.py` 仍导入并列入 `__all__`，历史设计资料也提及文件。外部使用未知，p3 明确兼容处理后再决定；不得误删实际工作的 `postgres_retrieval.py` |

`graphrag.py` 仍被工具、协调器与结果模块使用；报告的 `build_research_outputs` 同时被 QA、legacy 与 Core CSV 后端调用。上述文件及 MCP/SQLite、独立研究和评测入口继续保留，不能按名称整体退役。

**离线验证基线。** 已在项目根专用终端原样定义[操作步骤 p1](2026-12-05construct-steps.md#p1确认工作树调用边界与验证基线)中的 `offline_pytest`，临时根目录为 `/tmp/aika-reconstruct-tWq90L`；函数仅对单次命令设置隔离环境，不改 `.env`，不全局开启恢复，也不传 `--allow-destructive-postgres`。测试用例内的恢复 fixture 仍按各自需要显式开启。后续新终端须重新执行该原始定义，不能假定 shell 函数跨终端存在。

实际运行一次 `CONVERSATION_DATA_DIR="$reconstruct_case_root/conversations" ./docs/project-tracking/init.sh check`。现有脚本清空 `TEST_DATABASE_URL`、`DATABASE_URL`、`LLM_API_KEY`、`EMBEDDING_API_KEY`、`EMBEDDING_MODEL`，设置 `QA_DISABLE_POSTGRES=true`、`QA_GRAPH_BACKEND=csv`；`.env` 加载使用 setdefault，不能覆盖这些显式隔离值。结果如下：

| 检查 | 本次结果 |
| --- | --- |
| Task gate、`git diff --check` | 通过 |
| 默认定向 Python 回归（32 个文件） | 493 passed；0 failed、0 skipped，未报告告警；pytest 311.78s |
| 整条 check | 312.701s，退出码 0；无失败需要定位 |
| 前端 lint/build | Web 无改动，按脚本跳过；不是前端已验证 |
| 原始日志 | `/tmp/aika-reconstruct-tWq90L/check.log`，输出保留在临时目录 |

本步未另跑全量 pytest、候选专属补测、浏览器或真实集成；默认检查不覆盖全部 MCP/legacy 专属用例，后续相关修改前按 p2/p3 等步骤定向补跑。冻结夹具原样使用，未连接真实数据库、调用付费模型或改写历史报告、会话、调用账本与哈希清单；本次离线通过不替代真实服务验收。文档回写后只检查链接、结构、Bash 语法与差异，不重复已完成的默认检查。

### R1：清除无调用旧代码与无效占位（Standard）

优先检查以下候选：

- `aika/qa_engine.py`：`build_answer_prompt`、`build_evidence`、`fallback_answer` 等旧辅助函数。
- `aika/research_agent.py`：`markdown_compare_table`、`markdown_risks`、`markdown_gaps`、`markdown_executive_page`、`markdown_coverage_audit`、`markdown_evidence_summary`、`markdown_evidence_appendix` 等旧报告拼装函数。
- `aika/aika_core/backends/postgres_backend.py`：仅抛出 `NotImplementedError` 的占位实现及其包导出。

前两组在本轮业务、脚本、测试 Python 文件搜索中仅发现相关候选的定义；占位后端仍被 `backends/__init__.py` 导出。静态结果是清理线索，不足以证明外部使用者不存在。

实施时逐组核对并删除确定失效的函数、孤立导入和配置说明。涉及公开导出时明确兼容处理；有实际调用者的代码留待后续迁移。不在此阶段重写算法或修改状态格式。

完成条件：被删除符号在有效调用路径中无残留，相关 QA、报告和 MCP 定向测试通过，旧会话读取及报告主要字段保持兼容。

#### R1 实施记录（2026-12-06）

模式：Standard。p2/p3 已完成；在 R0 相同代码基线和已有文档上继续，先逐项核对调用、字符串/反射引用、真实导入来源、包导出及兼容说明，再清理确定失效的实现。没有按名称批量删除，同名的其他模块函数保留。

- **p2 删除：** `build_answer_prompt`、`build_evidence`、`fallback_answer`；额外确认失效的 `graph_records_to_subgraph`、`detect_unsupported_terms`，以及仅被旧检测器使用的 `normalize_for_support`、`unique_texts`，共 7 个函数。移除孤立的 `subgraph_edges` 导入；保留仍使用的提示模板、`NO_EVIDENCE_ANSWER`、`RELATION_LABELS`、`RagHit`、证据转换和 `answer_subgraph`。`format_history_for_prompt` 仍用于旧 `chat_text` 调用及历史格式化，不能因兼容名称而删除。
- **p3 删除：** 原计划列出的七个 `markdown_*` 函数，以及 `subject_label`、`report_subject_label`、`core_judgment`、`qualify_conclusion`、`industry_transmission`、`executive_answerable_items`、`agent_usability_label`、`report_usage_sentence`、`bullet_lines`、`escape_table_cell`，共 17 个函数。移除孤立 `defaultdict`、`report_title`、`report_usability` 导入和 `CLAIM_TYPE_LABELS`。报告继续由 `research_report` → `build_report_spec` → `report/` 渲染器生成；覆盖率、公司表、风险、缺口及其有效辅助代码保持。
- **公开兼容：** 按用户选择保留 `PostgresResearchBackend` 模块路径、`backends.__all__` 导出、构造参数、`retrieval_store` 属性及四个方法签名。实例化时发出 `DeprecationWarning`（stacklevel=2）；方法继续抛出 `NotImplementedError`，错误与文档明确弃用且未实现，移除未来实现承诺。不访问传入存储或创建客户端，普通导入不告警；正式 Web `PostgresRetrievalStore` 未改。详见[兼容决策 D-030](../../../docs/project-tracking/DECISIONS.md#d-030保留未实现-postgresql-core-后端的弃用兼容入口2026-12-06)。

原样使用 p1 的 `offline_pytest` 隔离函数，临时根目录为 `/tmp/aika-reconstruct-76zoLb`；未全局开启恢复或破坏性数据库测试。修改前与各批修改后的指定测试结果如下：

| 定向测试 | 修改前 | 修改后 | 修改后命令总耗时 |
| --- | --- | --- | --- |
| p2：RAG QA、专业 QA、运行器、答案核验四个文件 | 43 passed，2.36s | 43 passed，2.07s | 3.021s |
| p3：研究成果、报告模型/构建/渲染、Core、MCP 六个文件 | 31 passed，1.33s | 35 passed，1.17s | 1.726s |

四次命令均退出 0，0 failed、0 skipped，未报告未捕获告警；p3 增加的 4 项参数化用例覆盖两种公开导入、构造警告及其调用位置、传入存储不被访问、四个方法明确报未实现。另在新进程将 DeprecationWarning 视为错误验证普通导入通过。日志为临时目录中的 `p2-before.log`、`p3-before.log`、`p2-after.log`、`p3-after.log`；耗时仅记录实际值，不作性能结论。

自检确认保留函数和类的 AST、后端公开签名与修改前一致，被删符号无有效代码引用，导入清理完成；原 R0 记录、交接历史、操作要求和用户资料保持。文档链接、步骤结构、离线 Bash 语法及差异检查通过。未重跑默认 check、全量 pytest、前端或真实集成；未改运行器、恢复/持久化格式、`.env` 或冻结夹具，未连接真实数据库、调用付费模型或改写历史实验结果/账本。离线定向通过不扩大为真实服务验收，R2 及后续阶段仍待实施。

### R2：先整理测试公共代码（Standard）

1. 将被多处导入的假模型、检索器、会话构造器、等待函数和故障观察工具归入 `tests/support/` 或已有合适的辅助模块。
2. Fixture 保留在适当范围的 `conftest.py`；避免把所有辅助函数集中成另一个大文件。
3. 消除测试文件之间借用工具的交叉导入，优先解决恢复、会话与中央协调测试中的耦合。
4. 核对 `scripts/verify_p12_integration.py` 对测试辅助模块的依赖；通用验收辅助能力放到明确的开发工具位置，不让运行服务依赖 `tests/`。
5. 此阶段只搬公共支持代码，不同时删除断言或缩减场景，便于确认结构调整没有降低覆盖。

完成条件：测试公共工具有明确位置，相关测试行为保持一致，业务服务不新增对测试目录的依赖。

#### R2 实施记录（2026-12-06）

- 模式：Standard，p4/p5 已完成。在既有 p1～p3 工作树上按真实导入来源逐项提取，43 项定义/常量归入 `tests/support/` 的 14 个职责模块：API 假引擎/客户端、并发与检索假服务、会话请求/等待、原文与数值夹具、状态/工作区/预算/计划构造、图中断/文件调用记录和恢复观察。原测试函数与 fixture 不搬进支持模块；局部 autouse/anyio fixture 保持原作用域，根 conftest 的恢复开关 fixture 保留。
- 所有来源模块和消费者改为导入支持模块，含嵌入子进程代码字符串中的预算 runtime 导入；`from tests.test_*` / `import tests.test_*` 无残留。保留 `tests.test_research_resume_process`、`tests.test_service_recovery_process`、`tests.test_research_resume_http_process` 的 `-m` 故障入口，它们执行原有进程场景，不用于借用工具。
- 通用 `observe/assert_preserved/save_observations` 与 `sha/write_new/tree_hashes/backup` 原样提取到 `scripts/support/`，删除旧 `tests/research_fault_harness.py`；测试和 `verify_p12_integration.py` 直接使用开发工具模块。保留脚本既有文件/备份函数别名，准备/观察/备份不导入 pytest 或假模型，普通 API 不加载开发支持。显式 `--offline` 仍可运行 pytest；新准备包的 `code_hashes` 覆盖全部开发支持 `.py`，历史冻结清单不改写。
- 额度预占、追加/fsync、失败/unknown 计额、并发限制、真实执行与备份函数逻辑保持。新加三项离线用例检查脚本/API 的无测试依赖、无网络导入与本地备份，以及新开发模块改动会改变冻结代码身份。

验证：p4 迁移前后收集列表相同，共 406 项；27 个来源和消费者文件 399 passed、7 skipped（323.60s，整条命令 324.511s），7 项为浏览器环境未启用而跳过。p5 指定两文件 46 passed（81.46s，整条命令 82.330s）。均退出 0，未报告告警；原有测试断言、场景、夹具和支持函数体经 AST 比对保持，只有导入归属变化。首轮收集的三处 fixture 装饰器插入位置错误已修正，失败日志保留，不将首次失败计为通过。

日志在 `/tmp/aika-reconstruct-z18xcbx4/` 的 `p4-before-collection.log`、`p4-after-collection.log`（首次失败）、`p4-after-collection-fixed.log`、`p4-tests.log`、`p5-tests.log`；未运行真实验收入口、未改写历史账本/产物，真实服务仍未验证。

### R3：提取共享执行能力，再收敛运行器（Strict）

1. 从 `agent_runner.py` 提取 LangGraph 与其他调用者真正共用的状态、规划、结果组装和合并函数，优先复用已有模型/结果模块。
2. 让 `LangGraphAgentRunner` 通过明确依赖使用这些能力，解除对 legacy 执行器的继承。
3. 迁移集中协调器、评测代码和相关测试的引用，验证默认路径后再退役独立的 legacy 执行分支。
4. 核对固定 workflow 的调用者与实验用途。仅用于旧实验时保留复现入口或兼容包装，移出普通会话的运行器选择；仍被业务使用时先迁移调用方。
5. 清理失效的环境变量、选择器和专属测试；遇到已退役配置返回明确错误，不静默切换运行器。
6. 核对新旧实现的配置指纹。无法证明等价时拒绝旧检查点继续执行，保留读取、导出和另建任务能力，不修改历史冻结配置来绕过检查。

完成条件：默认会话只有一条清晰的研究编排路径；正常任务、同步/流式返回、报告与独立研究入口可用；无依赖 legacy 类的有效运行代码。恢复、预算、引用等关键行为通过定向验证和独立审查，并完成隔离目录回滚演练。

#### p6 实施记录（2026-12-06）

模式：Strict，p6 已完成，p7/p8 仍待实施，不将 R3 整体标为完成。实际继承审计发现 LangGraph 只复用 `__init__`、`_plan`、`_build_result`、`_record_timing`；共享规划与结果改为显式函数参数，不新增通用基类。

- `agent_state.py` 唯一定义 `AgentRetrievalState`、`AgentTraceStep`；`agent_support.py` 承载原步数归一化、规划、结果组装、计时、五个合并函数、补检问题与数值拒答判断。legacy 保留原执行分支、薄包装及旧 DTO/函数导入兼容；LangGraph 已解除其继承与导入。
- 协调器、结果 codec、评测和测试均迁到共享模块；类名、字段、类型、默认值与旧导入身份保持。新增两项 codec 用例验证旧导入与注册类为同一对象、类名 wire tag 和 JSON 往返稳定。
- StateGraph 方法除显式调用替换和初始化外经 AST 比对等价；八个恢复/存储/生命周期文件与本轮前逐字节一致。schema v3、runner v2、codec v1、配置指纹、检查点位置、操作键、查询收据、generation 与持久预算均未变。

验证：指定六文件 153 passed（43.11s，整条命令 43.844s）；随后默认 check 498 passed（296.22s，整条命令 297.191s），覆盖受影响恢复、进程中断与故障保障。两次均退出 0，0 failed、0 skipped，未报告告警；task-gate/diff 通过，Web 无改动，前端 lint/build 按脚本跳过。未重跑全量 pytest、真实浏览器或真实外部服务。

独立只读审查通过逻辑、DTO、冻结依赖与保持性复核。用提取前代码冻结的 query_wave / generate_answer / verify_answer 三处 interrupted 会话复制到新目录后，由新代码恢复完成；均新增检索 0，查询阶段新增假模型 json2/answer1，其余两阶段模型新增 0，原目录及备份 13/34/37 个文件哈希一致，原成果、引用、receipt、操作身份和预算保持。回滚目录的 131 份 Python 代码与提取前一致，实际用旧代码恢复新 DTO 草稿检查点，模型/检索新增 0，原目录与备份 34 文件保持；不使用旧备份覆盖新成果。

首轮副本探针未显式开启恢复，被默认关闭策略正确拒绝；失败目录 `p6-copies/` 保留。第二轮 `p6-copies-v2/` 仅在探针进程中局部开启，用户 `.env` 和原 `offline_pytest` 未改。完整代码备份、三处旧检查点及日志均在 `/tmp/aika-reconstruct-z18xcbx4/`，主要见 `before/`、`p6-before/`、`p6-core-tests.log`、`p6-check.log`、`p6-copy-results.json`、`p6-rollback-results.json`、`p6-rollback.log`；独立复核重新计算原目录/备份哈希与账本保持性，无阻断问题。部署结构与兼容代价见 [D-031](../../../docs/project-tracking/DECISIONS.md#d-031运行器共享能力显式化与开发支持依赖归属2026-12-06)。

### R4：明确运行模式与服务失败策略（Strict）

1. 将服务装配、配置解析和能力状态从 `QAEngine.from_env()` 中提取，集中定义正式研究与显式演示模式。
2. 正式研究按已选择的能力声明必需依赖。新任务提交或显式恢复时完成对应就绪检查，失败返回可操作的原因；可选能力未启用时不要求所有服务都可用。
3. 服务启动保持本地配置检查与恢复扫描边界，不因“严格启动”新增在线研究探测、付费请求或自动恢复。历史读取不应强制构造研究客户端。
4. 图谱后端显式选择；查询无结果与服务故障分别报告，普通研究不隐式从 Neo4j 切换到另一份 CSV 数据。
5. 无模型或模型失败时，正式研究报告生成失败并保留已检索证据；模板回答仅用于显式演示。业务层依据证据收缩结论的能力继续保留。
6. 流式失败集中采用一处策略：保留已收到内容和错误；需要重试时受同一持久预算及操作身份约束，不隐式增加模型消费。
7. 演示模式继续明确禁用真实数据库、模型和 embedding，不通过修改用户 `.env` 实现隔离。

完成条件：配置、状态接口、错误响应与页面提示一致；故障不会伪装成完整研究；启动/GET 不触发研究，关闭恢复时不新增 worker；预算和已有成果保持。用离线故障测试验证机制，真实服务行为留到另获授权后的集成验收。

### R5：按职责拆分 QAEngine 与 API（普通搬迁 Standard；涉及核心状态/生命周期时 Strict）

建议分离以下职责，目录和文件名以实际依赖确定，不预先建立通用框架：

- 配置和客户端装配。
- 对话历史压缩与追问补全。
- 图谱、原文、研究资料、语义检索适配。
- 答案生成、流式输出与统一失败策略。
- 报告和研究成果构建。
- FastAPI 的会话/研究、知识库、图谱及开发评测路由。

`QAEngine` 保留稳定调用入口并委托上述职责；运行器负责编排，适配器负责外部服务访问。将 `aika/research_agent.py` 的成果构建职责与 `aika/agents/research_agent.py` 的任务执行职责通过名称和位置区分。

保留 Web PostgreSQL 与 MCP SQLite 的具体实现，仅共享确实相同的证据、报告能力。不为统一名字强行引入多层抽象，也不在此阶段更改数据库或会话存储格式。

完成条件：API 路径、主要响应字段和包入口兼容；调用关系清楚；已拆出的职责不再在 QAEngine 或 API 中重复实现；受影响入口的定向测试通过。

### R6：拆分前端状态与展示（Standard）

1. 从 `App.tsx` 提取会话加载/切换、任务订阅、继续研究与成果选择相关的 hook。
2. 将聊天区域、消息、证据、核验、研究成果和诊断展示按现有职责拆分；沿用已有 `ResearchWorkspace` 等组件。
3. 集中 SSE 事件合并与去重逻辑，复用 `researchEvents.ts`，保留 `final` 与任务终态的区别。
4. 按组件整理样式与类型，不同时替换状态管理库、UI 框架或图谱库。

完成条件：lint/build 通过；定向浏览器验证刷新、断线重放、继续研究、成果追问和原文查看，确认没有重复 POST。浏览器使用假服务时如实标注，不算真实外部服务验收。

### R7：精简检查入口、测试分层与文档（Standard）

1. 统一 CI 与 `init.sh` 中重复维护的 smoke 命令，避免同一套参数维护两份。
2. 为测试标明关注点和执行条件：快速核心、离线集成、进程/故障、浏览器、真实服务、评测工具；先做轻量标记，按需再调整目录。
3. 将阶段性实现探针改为稳定行为断言；已有等价保障的重复用例再合并。legacy 专属测试随已退役实现移除，不能按文件名批量删除。
4. 日常 CI 保留核心测试、代表性的离线主链路与必要故障保障；较广的故障矩阵及浏览器按相关改动或显式命令运行。核心状态和生命周期改动仍须运行完整的相关故障检查。
5. QA/Agent 小样本质量诊断改为按需或定期执行；保留一条轻量主链路 smoke。诊断成功不解释为质量达标。
6. `init.sh check` 继续作为默认交付入口；变更其测试范围时同步说明覆盖依据与被移出的执行入口，避免仅为了缩短时间删保障。
7. 整理开发评测、数据处理和阶段验收脚本的入口说明；评测依赖不进入普通服务启动路径。清理重复依赖声明时保留锁文件与安装方式兼容。
8. 同步 README、ARCHITECTURE、QUALITY 与交接；已实施的长期决策才写入 DECISIONS。功能范围实际变化时再更新 features.json。

完成条件：每类检查有明确入口和边界，CI 不重复维护 smoke 流程，关键风险有可定位的保障，检查耗时按同一环境实测记录。历史评测口径和冻结产物保持原样。

## 5. 必须保留的验证行为

| 风险 | 需要保留的行为 |
| --- | --- |
| 研究结论失真 | 引用可回查；数值绑定正确公司、年份、单位和口径；缺证不虚构完成 |
| 重复执行与重复消费 | 同一请求幂等；GET/SSE 不研究；预占成功后才发送；unknown/重试照常计额 |
| 持久化损坏 | 对象先落盘后引用；原子提交；损坏/不兼容状态明确拒绝；迟到结果不得覆盖 |
| 中断恢复错误 | 启动只标记；显式恢复复用已提交查询和完整草稿；预算跨重启保持 |
| 来源失效与泄漏 | 删除来源后依赖失效、内容脱敏；不可用和已删除有不同语义 |
| 测试误接真实资源 | 默认隔离数据库、模型、embedding；保留破坏性数据库测试的专用库限制 |
| 前端重复提交 | 刷新、切换会话、重放不创建新研究；请求重试沿用请求身份 |
| 包入口退化 | MCP/CLI 安装、样例索引和研究工具的相关路径可用 |

重构优先复用现有保障。新增测试仅用于既有测试无法验证的风险或新行为，不为每个搬迁函数机械补测试。

## 6. 验证、回滚与完成口径

- 文档阶段：检查新增计划的相对链接、差异和格式，不调用模型或数据库。
- 实施阶段：先运行受影响模块的定向测试，再运行默认 `check`；只有确实跨模块的变更才扩大到全量 pytest。前端变更追加 `web-check` 和相关浏览器检查。
- Strict 阶段：按项目规则安排独立审查或用户指定的验证方式，并在隔离目录完成回滚/恢复演练。
- 真实集成：改动外部服务装配、检索或生成策略后，离线通过仍不能证明真实链路通过。另获付费额度及专用环境授权后验收；之前记录为未验证，不继承历史验收结果。
- 回滚：逐阶段控制改动范围，不把状态格式迁移混入代码搬迁。涉及会话时备份完整目录及对象/账本，只在新目录恢复副本；不得用旧备份覆盖新增成果。若旧版本不能读取新格式，使用兼容代码和隔离目录。
- 完成口径：依赖关系更清楚、正常研究路径更集中、隐式后端切换消除、重复旧代码清理、测试运行层次明确；同时核心业务与数据保障通过验证。删除行数、文件数和测试数量不作为独立验收指标。

## 7. 当前待实施事项

2026-12-06 已完成 p1～p10；p7/p8 的 R3 已完成，R4 的 p9/p10 已完成，p11～p21 待实施。下一步为 p11 生成失败、流式中断和模板策略，本轮不提前实施；状态格式版本保持，不扩大真实服务验收范围。

若未来决定停用 MCP/SQLite、独立研究、Neo4j 或整套评测平台，应作为功能范围调整单独记录，不能通过清理无用代码的名义直接移除。当前计划默认保留这些已有入口和能力。

### p7～p10 实施记录（2026-12-06）

模式：Strict。普通 QA 同步/流式及独立研究统一经 QAEngine→QAAgent→LangGraph；删除 legacy 与 fixed workflow 执行器，保留旧 DTO/共享符号重导出。退役参数只兼容接收 true/langgraph，false/legacy/未知值明确拒绝，不能改变历史实验名称与评分结论。A/B/E/F 仍使用独立实验入口，E/F 共用初稿和核验口径保持。

配置归 `qa_config.py`，本地装配/按需客户端与能力状态归 `qa_services.py`，只读检索错误归 `retrieval_errors.py`。`QA_MODE=research|demo` 默认 research，离线应用入口明确 demo；测试进程可显式注入假服务。研究每次准入只读复检所选数据库，不重复构造模型、不发送模型/embedding探测。未选能力不作为全局条件，关键词检索不要求向量索引。历史来源 reader 独立于研究引擎；启动只标记，恢复仍默认关闭并维持双重准入。

图谱默认 CSV，auto 明确拒绝；Neo4j 空/失败/超时不查询 CSV，CSV 路径无效不改读 verified。工具和协调器统一 success/empty/capability_disabled/timeout/service_unavailable，来源身份与故障进入诊断和缺口，保留部分证据形成 partial 的行为。新任务冻结 mode/backend/data_version，CSV 计算实际内容哈希；直接注入客户端默认空身份，需显式稳定版本才可继续。Neo4j 身份由明确数据版本声明，真实一致性仍未验收。

p6→p7 保持 schema v3/runner v2/codec v1 和执行图，三处旧检查点已实际恢复且经独立审查；p9/p10 后缺少必要模式/来源身份的旧检查点明确拒绝，不改写原冻结配置。最新版三边界完整目录 original→backup→restored 的恢复、关闭恢复后的 HTTP GET/SSE/导出、实际 p6 检查点拒绝均通过；13/34/37 个原文件及备份哈希不变，完成副本各39文件。检索新增均0，query_wave续接仅假模型json2/answer1，完整草稿后/发布前模型均0。原尝试/对象/receipt/引用/预算保持，临时旧格式/损坏/不兼容覆盖见测试。

实际结果：p7 基线六文件88 passed7.85s；p7扩展定向121 passed9.18s；p8首轮指定117 passed45.04s，模式/来源调整后120 passed46.38s；p9指定60 passed13.19s；p10首轮36 passed/1真实PG skipped2.77s。最终请求中p7/p9/p10三组去重合并195 passed/1真实PG skipped24.00s；另消费者24 passed0.80s、RAG评测11 passed0.73s。最终默认check结果待补，不将早先结果冒充最新全量验收。

独立审查已闭环：配置边界值与冻结投影归一化、默认空来源身份、重复准入的只读复检、公开GraphRAG超时脱敏，以及脚本客户端装配。独立离线44 passed/1真实PG skipped，另GraphRAG 1项、benchmark/旧检查点4项及P5退役1项通过。保留付费额度、账本预占/追加与unknown计额；新P12准备包冻结QA_MODE=research，旧manifest/包/历史产物不改。

失败如实保留：p7首次迁移1项旧单次查询断言失败；p8 check 496过/2旧分支角色断言失败，迁移为真实LangGraph事件+退役拒绝后角色24项过；首轮副本漏模板/导出方法名错误已保留并以v2重跑；p9初轮2项旧装配/统计断言失败已修；新模式合并回归首次有1项动态None模型需显式demo，修正后通过；最终check首轮7 failed/512 passed/1 skipped285.38s，原因是同一进程夹具创建/恢复端声明了不同版本。统一显式offline-fixture-v1后进程7项34.31s过，生产校验未放宽。后续check将另记实际结果。

历史复现入口：退役前源码和差异在 `/tmp/aika-p7-p10-09um5r_o/`，`before-p7-source.tar.gz`、对应SHA-256、`before-hashes.json`、`before.diff`、`git-head.txt`。初始315份文件保持；另补入报告模板（曾误拷一个新qa_config辅助模块，旧代码无引用，见snapshot-notes.txt）。复现历史实验应使用该实验原manifest对应版本、数据和评分，当前重构不能更新旧分数。

需要 Git 元数据时，在**新目录**创建历史固定提交的独立 worktree（本轮基线 `ea0a8d4303c5973e75c6211ae661e741cd9d0a2a`），对 p7 前基线应用 `before.diff`，再按冻结清单补齐原未跟踪源文件并验哈希；使用原实验冻结数据副本、依赖和临时输出目录。源码包不包含用户密钥或真实数据库/实验数据，也不代表已重跑任何付费实验。P5历史 `--rag-only` 明确退役并指向冻结旧版；新 `benchmark_qa_speed` 是标明 `retrieval_only_v1` 的直接检索诊断，不能与旧完整QA耗时混算。

证据：同一临时根下 `p7-*.log`、`p8-tests.log`、`p8-check.log`、`p8-copies-v2/`、`p8-rollback-read-result.json`、`final-p8-tests-v2.log`、`final-p7-p9-p10-named.log`、`final-directory-copies/result.json`、`final-check*.log`、`review-summary.txt`。用户.env、历史实验与冻结夹具保持，未连接真实服务、迁移数据库、提交或推送；p11生成/流式失败策略尚未实施。

离线CLI实测：直接继承本机.env的 `KG_DATA_DIR=data/curated_merged` 因目录缺文件返回退出2，未回退读取其他资料；失败日志 `cli-demo.log` 保留。随后显式 `KG_DATA_DIR=/home/sanmu/AIQASYS/data/curated` 的 demo --offline 退出0，真实本地CSV+确定性回答及独立任务完成（`cli-demo-curated.log`），未调用真实服务。README明确目录，offline-api在启动参数中选已声明的CSV目录（导出的KG_DATA_DIR优先，否则项目curated），不修改.env。

补充验证：最终代码/脚本冻结后，最后一轮 check 运行中（`final-check-v3.log`）。上一 v2 的 Python 部分520 passed/1真实PG skipped305.88s，但检查运行期间更新启动脚本导致 Bash 在末尾读取文件时退出2，整条命令不计通过；当前脚本 bash -n 与 diff 已通过。`final-code-hashes.json`用于确认最后一轮全程代码稳定。P7旧代码对最终新版三份完成副本亦实际读取/导出成功，39文件保持，旧策略因未知mode配置只读且reason为checkpoint_invalid，不能将其称为可继续执行。见 `final-old-reader-result.json`。

完整check v3在冻结代码下退出0：520 passed/1真实PG skipped304.46s，task-gate/diff通过，Web无改动按入口跳过前端构建。随后最后一轮消费者审计用假store暴露独立RAG评测的--offline守卫遗漏（构造尝试1，真实调用0）；已在dotenv/客户端前拒绝--offline，QA_MODE=demo也明确拒绝真实检索诊断，并共享normalize_mode。新回归24 passed0.99s，独立守卫用例1 passed0.35s；最终代码重新冻结到final-code-v4-hashes.json，最终check v4待结果，不把v3冒充后续修改的验收。

最终收尾：最新冻结代码的默认check-v4完整退出0，521 passed、1 skipped（真实 PostgreSQL；309.35s）；task-gate/diff、Bash语法及文档本地链接通过。262份代码/脚本哈希与最终冻结清单一致；独立代码与完整目录复核通过。p7～p10完成，p11～p21仍待实施。未将真实PG跳过、旧版只读兼容或离线确定性报告解释为真实研究质量通过。

## p11 实施记录（2026-12-06）

模式：Strict。生成失败统一到 generation_policy；正式研究缺模型、空正文、失败或不完整流停止，不以模板伪装成功；demo 才调用专业模板。保留无证据、指标缺口和核验失败后的摘录/结论收缩。流式失败不补调同步；半稿保存 incomplete draft，操作保持 unknown 与预占，显式继续经原预算/操作身份最多重建一次。失败原因 generation_failed 与证据缺口区分，SSE/GET 准入核对剩余额度和重试上限。独立 JSONL 失败仍保存证据、错误和诊断。

验证：实施前指定六文件64 passed101.12s；首轮68 passed105.31s；加入策略测试后的七文件87 passed112.74s；最终策略19 passed6.34s。相关演示/独立任务/运行器等53 passed1.51s；浏览器10 passed25.89s，保留websockets两条弃用告警。独立审查四文件49 passed6.77s，最后策略+备份20 passed7.01s，无剩余阻断。完整目录仅向restored副本继续，原目录/backup字节不变，unknown及半稿保持，模型+1、检索+0；最终默认check退出0：551 passed、1真实PG skipped，312.19s，task-gate/diff通过，前端无代码变化跳过lint/build。最后无正文错误历史保存补丁定向19 passed6.19s，独立探针确认恢复后原attempt错误成果哈希保持。

失败保留：首次check为520 passed、1 skipped、1 failed320.01s，失败为运行期间源码修补造成P0两次执行环境哈希不同，非研究结果差异；单独重跑1 passed19.44s，随后冻结源码重新check。日志 /tmp/aika-p11-check.log 与 /tmp/aika-p11-check-final.log。早期新增测试暴露缺导入及无正文网络错误分类，已修复并复验，日志保留。schema/runner/codec主版本不变，新增原因的旧版恢复审计读取不保证兼容；回退需隔离副本及兼容版本读取/导出。未调用真实服务、写共享数据库、提交或推送。

## p12 实施记录（2026-12-06）

模式：Standard。将上下文、HYDE/检索、生成和答案子图提取至 qa_context、qa_retrieval、qa_generation、qa_answer_graph；函数显式接收当前配置和客户端，不接收引擎或持有任务状态。QAEngine约1800行降至约780行，以构造和能力委托为主；工具、LangGraph、共享支持、集中协调器、开发脚本及codec显式迁移调用。旧私有方法与模块辅助导入保留兼容，HydeQuery新旧路径为同一类型。49个迁移定义的主体/常量AST保持（仅显式依赖替换，方法文档缩进调整），六个构造/就绪/生命周期/公共入口定义AST不变。新增基线源码摘要包含四模块，不改历史清单。

基线原指定七文件73 passed、2 failed29.49s：成功流夹具无结束标记、空正文测试仍期望隐式流转同步。按p11合同补正常stop，并断言类型化失败/证据诊断/仅stream，生产策略不变。修正后75 passed29.65s；上下文35 passed1.95s；检索39 passed2.15s；生成59 passed6.67s；答案图与跨模块72 passed6.87s；边界/演示/独立任务/实验68 passed7.14s；最终指定七文件及策略/客户端/预算/codec/边界172 passed35.83s。新增codec身份测试首轮漏必需query_mode导致1失败，夹具已修复，原日志保留。

最终默认check退出0：597 passed、1 skipped（真实PG），313.41s；task-gate/diff通过，Web无改动跳过lint/build。日志 /tmp/aika-p12-{baseline,context,retrieval,generation,graph,boundaries,boundaries-final,final,check}.log，原基线失败输出留于本轮工具记录。未执行真实服务、浏览器、全量pytest或部署回滚；预算/生命周期/状态提交/恢复策略无改动，schema/runner/codec不变。原工作树、用户资料、冻结夹具、历史结果与.env保留，未提交或推送。


## p13 实施记录（2026-12-06）

模式：Strict（按 p13 说明上调：搬迁含 lifespan 依赖与释放顺序、后台任务提交/SSE 与会话写入路由）。35 条 `/api` 路由按领域迁入 `aika/api_routes/{system,evaluation,agent_tasks,conversations,knowledge,graph,research}.py`，聚合 `APIRouter(prefix="/api")` 保持；请求模型随领域模块迁移。依赖 getter、缓存工厂、初始化注册表与错误映射唯一放在 `aika/api_deps.py`；`redact_deleted_sources` 与 Agent 导出投影放在 `aika/api_projection.py`；SSE 序列化/订阅放在 `aika/api_streaming.py`；聊天资料命令放在 `aika/api_knowledge.py`。`aika/api.py` 只保留 lifespan/create_app/app 与旧名字兼容重导出（169 行）。

保持性与验证：拆分前后 35 条路由、27 个 OpenAPI path 完全一致；88 个原顶层定义主体在规范化共享模块引用后 AST 一致、0 缺失；`aika` 内除 cli 的 uvicorn 字符串外不再有 `aika.api` 导入，路由模块不互相导入。初始化基线六文件 92 passed 35.56s；最终六文件 93 passed 33.55s（新增路由表/领域归属测试）。进程级恢复/故障及导入守卫 47 passed 189.19s；默认 check 退出 0：598 passed、1 skipped（真实 PostgreSQL）306.93s，Task gate/diff 通过，Web 无改动跳过前端 lint/build。独立只读审查无阻断问题，4 个非阻断 nit 已闭环。

失败保留：首轮进程恢复 10 failed/37 passed，原因是 lifespan 仍读取重导出别名而测试已补丁到 `api_deps`；改为 lifespan 全走 `api_deps` 后 18 passed、完整组 47 passed。首轮六文件 1 failed/92 passed，原因是 conversation_tasks 历史过滤仍调用未限定的 `is_knowledge_command`；修正后通过。失败日志 `/tmp/aika-p13-process.log`、`/tmp/aika-p13-six.log` 原样保留，不把失败轮算作通过。

边界：未调用真实模型/embedding/PostgreSQL/Neo4j，未运行浏览器 e2e 或部署回滚；`verify_p5/p12` 仅做静态与补丁点一致性修改，未运行真实入口。schema/runner/codec、预算、恢复策略、数据库与会话格式不变；未提交或推送，保留用户既有工作树、资料、冻结夹具和 `.env`。


## p14 实施记录（2026-12-06）

模式：Standard。`aika/research_agent.py` 的 report/table/checklist/gap 构建职责迁入 `aika/research_outputs.py`；旧模块改为薄兼容重导出，保留 30 个公开名字且与规范模块为同一对象。QAEngine、`agent_support`、Core CSV 后端及测试导入改指新模块。任务执行仍由 `aika/agents/research_agent.py` 的 ResearchAgent 负责，独立任务继续使用 JSONL 存储，未接入会话检查点或恢复资格。SQLite 后端保留其自身证据结构的 report spec 构建；`aika.report` 继续拥有 spec/渲染。新增 Core/MCP 子进程导入边界测试，确认不加载 Web API、QAEngine、PostgreSQL 检索、embedding/模型或 scripts/tests。

验证：29 个原顶层定义 AST 完全一致、0 缺失；兼容包装 30 个名字对象一致。基线七文件 69 passed 1.64s，修改后 71 passed 2.25s（新增成果模块职责/兼容与 Core/MCP 边界两项）；QAEngine 消费者冒烟 16 passed 1.22s。默认 check 退出 0：599 passed、1 skipped（真实 PostgreSQL）329.79s，Task gate/diff 通过，Web 无改动跳过前端 lint/build。

边界：未改变 CSV/SQLite 实现、安装依赖、可选 PDF 边界、schema/runner/codec、预算或恢复策略；MCP/Core 不因成果构建连接 PostgreSQL、embedding 或模型。未运行真实服务、浏览器 e2e 或部署回滚，未提交或推送。


## p15 实施记录（2026-12-06）

模式：Standard。新增 `web/src/hooks/useResearchWorkspace.ts`（414 行），把会话加载/切换/新建/删除/置顶/重命名、状态/示例/角色加载、活动任务订阅、显式继续、成果选择与追问提交集中到 hook；`App.tsx` 由 2586 行降至 2267 行。`request_id`、navigation epoch、`submissionAbort`、`resumePending`/`resumeRequests`、sessionStorage 同请求重试、`followResearchTask` 游标与 `final` 处理原样迁移；`researchEvents.ts` 未改，仍是唯一事件合并实现。

验证：`init.sh web-check` 通过（eslint 无错误；tsc + vite build 成功，保留既有 >500kB GraphExplorer chunk 警告）。隔离 Vite + Chrome 的 `init.sh e2e` 11 passed、2 条既有 websockets 弃用警告、27.07s；新增会话切换只读用例（仅 GET 第二会话，无 POST/resume）。既有用例覆盖刷新不 POST、继续超时同 request_id、断线重放 3→7、草稿替换/计划保留、终态与 final、成果选择追问。默认 check 退出 0：599 passed、1 skipped（真实 PostgreSQL）320.64s，Task gate/diff 及 web lint/build 通过。

边界：未改 HTTP API、后端、`researchEvents.ts` 合并算法、依赖或构建配置；浏览器 API 全部拦截，一条为本地真实 HTTP + 假引擎，不是真实外部服务验收。未运行真实模型/数据库/部署回滚，未提交或推送。


## p16 实施记录（2026-12-06）

模式：Standard。`App.tsx` 从 2267 行收窄到 277 行，展示组件迁入 `web/src/components/`：Sidebar、ChatView（含 Composer/MessagePair/Feedback/ThoughtProgress）、DetailDrawer、ResearchOutputs（报告/图表/表格/清单/Task 输出）、VerificationPanel、EvidenceCards（含 ClaimReview/JsonBlock/SubgraphMini）、OverviewView、GraphCanvas、GeometricBackdrop；共享 markdown 渲染、验证展示辅助和标签集中到 `markdown.tsx`/`conversationDisplay.ts`/`labels.ts`，`View`/`DetailTab` 归入 `types.ts`。既有 ResearchWorkspace/RoleWorkspace/Inspector 保持独立；未新增空转发组件，未替换 UI/状态/图谱库。

样式：`styles.css` 改为有序 `@import` 聚合入口，规则按原顺序拆到 `styles/{base,sidebar,layout,chat,detail,graph,overview,toast,responsive,knowledge,roles,research,history}.css`；拆分脚本校验拼接字节与原文件完全一致，未复制/重排规则。GraphExplorer 懒加载和独立 graph-explorer.css 未改。

验证：`init.sh web-check` 退出 0（eslint 无错误；tsc + vite build 成功；CSS 49.99kB、index JS 239.52kB，GraphExplorer 1,509.01kB chunk 警告保留）。隔离 Vite + Chrome 的 `init.sh e2e` 11 passed、2 条既有 websockets 弃用警告、28.62s，覆盖桌面/移动端布局、面板开关、原文查看、引用定位、成果选择与既有恢复/重放场景。本轮仅前端改动，未重跑 Python 定向或默认 check。

边界：未改 HTTP API、后端、`researchEvents.ts` 合并逻辑、数据结构、依赖和构建工具；API 全部拦截，一条为本地真实 HTTP + 假引擎，不是真实外部服务验收。未提交或推送。


## p17 实施记录（2026-12-06）

模式：Standard。`pyproject.toml` 声明 `core/offline/fault/browser/eval` 标记，`tests/conftest.py` 用单一文件映射在收集阶段附加，未知模块默认 core；既有 `integration` 保留为真实服务/浏览器显式 opt-in。映射不改变默认执行集合；预算/工作区文件同时标 offline+fault。README 与 QUALITY 补充每类命令、适用条件及与真实服务/诊断的边界。

收集：1044 项，未分类 0；core 348、offline 373、fault 90、eval 272、browser 11（有重叠）。实跑：core 347 passed、1 skipped（真实 PG，16.13s）；offline 373 passed（120.43s）；fault 90 passed（183.95s）；eval 272 passed（14.12s）；`tests/test_database_test_safety.py` 14 passed（0.46s）。日志 `/tmp/p17-tests/`，收集日志 `/tmp/p17-*-collect.log`。

审计与保留：740 个顶层测试函数无跨文件重名；未发现可安全合并的重复用例。legacy 相关用例均保护当前拒绝/兼容行为（retired runner/workflow、旧会话 JSON 只读、旧来源脱敏），不属于退役专属测试，故未删除。`conftest.py` 的数据库隔离、`--allow-destructive-postgres` 和显式恢复 fixture 未改。本轮未重跑完整 check；未提交或推送。


## p18 实施记录（2026-12-06）

模式：Standard。`init.sh` 统一 smoke/检查入口：`smoke` 只跑离线 demo；`eval-smoke` 保留 QA limit 5 + Agent limit 1 诊断；新增 `full-fault` 与 `category <name>`；`check` 保持 task-gate/diff/directed_tests/web-check，并在工作树、索引、未跟踪或 `AIKA_DIFF_BASE` 差异中发现 research/conversation/task_lifecycle/api/qa_engine/services/config/llm_client/langgraph/agents 风险路径时自动追加完整 fault，`AIKA_FULL_FAULT=1/0` 可覆盖。CI 改调 `init.sh check`/`smoke`（fetch-depth: 0、传递 base），删除重复的 full pytest/task-gate/demo/QA/Agent/单独前端构建；新增每周/手动 `quality-diagnostics.yml` 运行 eval-smoke 与 eval 质量门槛测试。

验证：smoke 退出 0（默认 KG_DATA_DIR=data/curated）；eval-smoke 退出 0（小样本诊断）；category core 347 passed、1 skipped（15.44s）；eval gate 13 passed（0.31s）。调整后 check 退出 0：directed 599 passed、1 skipped（304.15s），风险检测实际触发完整 fault 90 passed（182.52s），随后 web lint/build 通过；Task gate/diff 通过。两段结果分开记录，不合并为单一通过数。与 p1 同环境 493 passed/311.78s 对比，增量主要来自新增测试和风险触发的 fault。日志 `/tmp/p18-final/`。

边界：未改业务代码、测试断言或恢复/数据库安全 fixture；未运行真实模型/数据库/浏览器或部署；未提交或推送。CI workflow YAML 已解析校验。


## p19 实施记录（2026-12-06）

模式：Standard。新增 `scripts/README.md`，按数据准备/索引、评测诊断、证据审校/成果、验收支持分组列出显式脚本、授权边界与 `--help` 约定；仅对 `scripts/migrate_postgres.py` 增加 argparse `--help`（在 load_dotenv/migrate 之前解析），未移动其他脚本或调用者。根 README 增加安装边界：轻量 MCP/CLI、完整 Web `[full]`、开发 `uv sync --frozen --all-extras --dev`、PDF `[pdf]`，并链接脚本索引。

依赖：optional `dev` 与 dependency-group `dev` 内容一致，因 pip/uv 双入口保留；新增 `test_install_extras_and_dependency_group_stay_in_sync` 校验二者同步、full 含 fastapi/uvicorn/langgraph/psycopg/playwright、pdf 含 playwright、console script 入口。未改版本约束、未升级依赖栈，`uv.lock` 未变；`uv lock --check` 解析 79 包通过。

验证：指定五文件 57 passed（0.61s）；`migrate_postgres.py`、`prepare_stage1_data.py`、`build_rag_index.py`、`build_embedding_index.py`、`evaluate_qa.py`、`build_sample_pack.py` 的 `--help` 全部退出 0；`aika --help` 与 `main.py api --help` 退出 0。`uv build --out-dir /tmp/p19-final/dist` 实际生成 0.1.4 sdist+wheel，未覆盖仓库 0.1.3 `dist/`；wheel 校验包含示例知识包与 bundled skill、`aika` 入口、extras dev/full/pdf，基础 Requires-Dist 仅 jinja2/mcp/pydantic。日志 `/tmp/p19-final/`。

边界：未安装/连接真实数据库或模型，未改业务代码或安装方式；构建只写临时目录；未提交或推送。


## p20 实施记录（2026-12-06）

模式：Strict（离线）。最终 `check` 退出 0：task-gate/diff 通过，directed 599 passed、1 skipped（358.39s），风险路径检测触发完整 fault 90 passed（201.86s），web lint/build 通过。全量离线 `init.sh test` 1033 passed、12 skipped（335.79s；1 真实 PostgreSQL + 11 浏览器未设 URL）；隔离 Vite/Chrome e2e 11 passed、2 条既有 websockets 弃用警告（30.40s）；完整目录备份/恢复 2 passed（11.25s），source/backup 字节保持；中断/继续、查询复用、来源失效和重复请求定向 61 passed（53.50s）。日志 `/tmp/p20-final/`。

独立审查：无阻断问题。两项 should-fix 未在本轮修改：S1 持久预留的“一次预留=一次物理请求”仅对 `OpenAICompatibleClient` 复制并设置 attempt limit，其他同接口代理/注入客户端可能走默认重试（出厂装配始终为 OpenAICompatibleClient）；S2 来源全部失效且恢复启用时，失效状态提交后 `source_deleted` 失败投影仍可能 can_resume=True，再次继续以空候选进入 summarize 并多一次模型调用，但不会发布错误报告或超额，需显式恢复开启。两项均记录为后续核心行为修复项。

真实集成：未获模型额度、专用数据库/embedding/部署授权，未运行正常研究、后端故障、模型中断恢复、原文回查和同会话成果追问；真实链路保持待验证。未提交或推送。


## p21 实施记录（2026-12-06）

模式：Standard。更新 README 的安装边界/测试分类/check 与 smoke 入口及历史检查点说明；ARCHITECTURE 汇总 p13～p19 边界并追加重构收尾；QUALITY 记录最终离线结果、S1/S2 和真实集成边界；DECISIONS 记录 D-035～D-042；HANDOFF 增加 p20/p21 交接；PROGRESS 记录里程碑；操作步骤更新为 p1～p21 完成（p20 真实集成待授权）。未修改业务代码、测试断言、数据或历史证据；真实模型/数据库/Neo4j/部署未授权、未运行，整体保持待验证；S1/S2 保留为后续核心修复项。未提交或推送。
