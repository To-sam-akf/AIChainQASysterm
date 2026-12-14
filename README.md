# AIKA

面向 AI 算力产业链的证据驱动投研问答系统，结合 Agent、RAG 和知识图谱，支持产业链分析、公司对比、风险识别与研究报告生成。研究结果附带证据引用，可通过 MCP 和 Skill 接入第三方 Agent。

## 项目展示

### 前端页面

![问答与证据引用](docs/imgs/front.png)

### 知识图谱

![知识图谱](docs/imgs/KG.png)

### agent问答展示

![Question](docs/imgs/question.png)
![Question](docs/imgs/answer.png)

## 量化评估（探索性）

以下结果来自 2026 年 11 月对 **50 道开发题**的单轮实验，题目涵盖事实查询、公司比较、数字口径和资料不足；资料截止 2026-05-15，生成模型为 `deepseek-chat`。这是开发过程中的观察，**不是独立测试或产品准确率**：部分评分仍待核，部分专家意见尚未映射到评分，数值可能变化。

图中比较了四种回答方式：

| 方案 | 回答方式 | 用来观察什么 |
|---|---|---|
| **A：直接回答** | 模型只根据问题和自身已有知识回答，不检索项目资料。 | 没有外部资料时的回答情况。 |
| **B：基础检索** | 先检索一次相关资料，再让模型根据检索结果回答。 | 简单使用检索资料后的回答情况。 |
| **E：Agent 初稿** | Agent 规划问题、检索并检查资料，必要时补充检索，然后生成初稿；不对最终答案进行检查和修改。 | 完整检索流程生成的原始回答。 |
| **F：Agent 最终回答** | 使用与 E **同一份初稿和证据**，再检查最终答案，必要时修改或收缩表述。 | 最终答案检查与干预带来的变化。 |

B 与 F 对比的是整个回答流程，不能把差异归因于某一个组件；E 与 F 共用初稿，因此适合观察最后检查和干预的整体作用。

![探索性回答质量：按方案比较关键要点、引用及任务可用率，图中标有题数和待核数量](docs/imgs/eval-quality.png)

![探索性方法比较：E 到 F 的同题可用性改善、持平、退步及待比较题数](docs/imgs/eval-ablation.png)

![探索性质量与耗时：各方案要点覆盖、耗时中位数及范围](docs/imgs/eval-tradeoff.png)

本轮每方案 20 题、运行失败 0；费用未知。评分口径、待核范围、配置和局限见[详细报告](docs/eval-pilot/report.md)。

## 主要功能

- **证据驱动问答**：结合原文检索、结构化 Claim 和知识图谱，生成带引用的回答。
- **投研 Agent**：支持任务规划、证据检索和研究报告生成。
- **MCP / Skill**：在 Claude Code 或 Codex 中调用本地投研工具。
- **Web 开发界面**：查看对话、证据、图谱和 Agent 任务，适合本地调试与演示。

技术栈：Python、LangGraph、FastAPI、React、SQLite、PostgreSQL / ParadeDB、Neo4j。

## 快速体验 MCP

需要 Python 3.11 或更新版本。安装后使用内置示例数据创建本地 SQLite 索引，无需启动数据库或 Web：

```bash
pip install aika-research-mcp
aika init --sample
aika build-index
aika doctor
aika demo
```

接入 Codex 或 Claude Code（需先安装对应宿主）：

```bash
# Codex
aika mcp install --host codex --scope user --with-skill

# Claude Code
aika mcp install --host claude-code --scope user --with-skill
```

重启宿主后，可尝试：`使用 $aika-research 分析液冷产业链，要求保留 citation id。` 示例知识包仅用于功能体验，不代表完整投研覆盖。

Web 聊天输入区提供“研究流程：关/开”，首次默认关闭。普通消息只在本地保存；需要检索、引用和核验时打开后提交。研究模式按问题组织答案，简单追问不再固定生成七栏目。会话记忆、同会话成果按需读取及验证边界见[实施记录](plan/archive/session-memory-and-answer-style/实施记录.md)。

## 安装边界

- **轻量 MCP/CLI**：`pip install aika-research-mcp` 安装 `jinja2`、`mcp`、`pydantic` 等核心依赖，使用 SQLite/CSV，不需要 FastAPI、PostgreSQL、Neo4j、模型或 embedding。
- **完整 Web**：`pip install 'aika-research-mcp[full]'` 增加 FastAPI、uvicorn、psycopg、Neo4j、LangGraph、PDF 解析等依赖，再按 Web 开发版安装前端；PDF 导出单独使用 `[pdf]` extra（Playwright/Chromium）。
- **开发环境**：`uv sync --frozen --all-extras --dev`；`[project.optional-dependencies].dev` 与 `[dependency-groups].dev` 是同一套兼容入口（pip 与 uv），由打包测试校验保持同步。
- 数据准备、索引、评测、验收脚本的入口与授权边界见 [scripts/README.md](scripts/README.md)。

## 运行 Web 开发版

需要 Python 3.11+、[uv](https://docs.astral.sh/uv/)、Node.js 22+ 和 npm。在项目根目录安装依赖：

```bash
uv sync
cd web
npm ci
cd ..
```

先以离线模式启动，适合查看界面和截图。分别在两个终端运行：

```bash
# 终端 1：后端，使用 CSV 图谱，不调用 LLM 或 PostgreSQL
QA_MODE=demo QA_GRAPH_BACKEND=csv KG_DATA_DIR=data/curated \
  uv run python main.py api --host 127.0.0.1 --port 8000 --reload
```

```bash
# 终端 2：前端
cd web
npm run dev
```

打开 <http://localhost:5173>，后端状态可在 <http://127.0.0.1:8000/api/status> 查看。离线模式的检索和回答能力有限；Web 是本地开发测试台，请勿直接暴露到公网。

### 使用完整检索与模型

1. 准备 Docker 和 Docker Compose；如尚无 `.env`，执行 `cp .env.example .env`，然后配置 `LLM_API_KEY`，并按所用服务调整 `LLM_BASE_URL`、`LLM_MODEL`。
2. 启动数据库、执行迁移并导入本地检索数据：

   ```bash
   docker compose up -d postgres
   uv run python scripts/migrate_postgres.py
   uv run python scripts/bootstrap_postgres_retrieval.py
   ```

   导入需要本地已有 `data/rag/documents.jsonl` 和 `data/curated/` 数据；原文 RAG 数据不随公开示例知识包提供。数据准备和索引构建见[详细文档](docs/README-extended.md)。语义检索还需配置 Embedding 服务并构建向量索引。
3. 分别启动后端和前端：

   ```bash
   # 终端 1
   uv run python main.py api --host 127.0.0.1 --port 8000 --reload
   ```

   ```bash
   # 终端 2
   cd web
   npm run dev
   ```

`QA_MODE=research`（默认）要求有效的生成模型和所选检索服务；`QA_MODE=demo` 固定 CSV 与确定性回答，不构造真实数据库、LLM 或 embedding 客户端。现有离线 CLI 与 `init.sh offline-api` 使用 demo，无需修改用户 `.env`。配置、状态读取和服务启动不探测研究服务；提交新研究或显式继续时才执行就绪检查，缺少依赖返回明确的 503。模型和 embedding 不发送收费探测请求。

`QA_GRAPH_BACKEND` 默认 `csv`，也可显式选择 `neo4j`；历史 `auto` 需要改为原先实际使用的后端，不能自动判断。Neo4j 空结果仍为空，失败报告服务不可用，不转查 CSV。`KG_DATA_DIR` 缺少文件时报告原因，不再改用另一份资料目录。PostgreSQL 由 `QA_DISABLE_POSTGRES` 控制，未启用的 embedding/Neo4j 不作为研究准入条件；模型和 embedding 的实际调用可能产生费用。

普通研究统一使用 LangGraph。`QA_ENABLE_AGENT=false`、`QA_AGENT_RUNNER=legacy` 和未知选择值均报错；旧 `true/langgraph` 仅作兼容接收。历史对照实验使用其冻结旧版、数据与评分口径在隔离目录复现，不能将新运行器结果沿用旧结论。

正式研究生成失败时保存检索证据及脱敏错误；流式中断保留已保存半稿和未知消费，不显示为核验完成。系统不会在断流后自动补发同步请求；需要重试时，通过“继续研究”核对原预算及重试上限。模板回答仅用于显式 demo；证据不足时的缺口提示、摘录及结论收缩仍保留。

恢复保证覆盖成功提交的阶段、成果和正文；到达模型客户端、入队或 sink 接受的尾部尚未可靠保存，异常退出时可能丢失。继续研究会优先复用完整成功输出，否则从检查点生成新草稿，并保留旧历史。正常完成要求尾刷成功；优雅关闭默认尝试尾刷 5 秒，超时报告未完成并等待真实磁盘线程退出。见[恢复承诺与配置](docs/research-state.md#p11p12-提交通知与恢复承诺2026-12-11)。

`QA_RESEARCH_RESUME_ENABLED` 仍默认关闭。新任务冻结模式、后端与数据身份（CSV 为两份文件的内容摘要；Neo4j 需明确的 `QA_GRAPH_DATA_VERSION`，其真实版本一致性仍需专门验收）。没有必要身份或不能证明语义等价的旧检查点返回 `config_incompatible`，仍可读取、导出或选择成果另建任务，不改写旧冻结配置。


## 动态知识库

完整 PostgreSQL 检索模式下，先执行 `uv run python scripts/migrate_postgres.py`，然后启动后端和前端，在侧栏选择“知识库”。支持收录文本、可提取文字的 PDF 和公开网页，查看状态及原文，编辑标题、标签、主题和公司，重新处理或删除资料。对话中可输入“把‘这段文字’存入知识库”或“把 https://example.com 存入知识库”。正常问答会检索可用资料并展示证据。离线演示模式不支持动态知识库。

页面显示“可检索”表示关键词索引已完成；语义索引的状态单独展示。配置 Embedding 服务时，资料文本可能发送给该服务。网页受登录、反爬和网络条件影响，扫描件不支持 OCR。`KNOWLEDGE_MAX_BYTES`（默认 20 MiB）和 `KNOWLEDGE_FETCH_TIMEOUT`（默认 15 秒）可配置。用户资料保存在 PostgreSQL，删除会清理数据库中的原始内容和检索块；数据库备份的清理由部署者管理。本地开发服务没有远程访问所需的身份认证，不应直接暴露到公网。

可选增量图谱默认关闭。启用 `KNOWLEDGE_GRAPH_ENABLED` 及独立的 `KNOWLEDGE_GRAPH_NEO4J_*`/`KNOWLEDGE_GRAPH_NAMESPACE`/调用额度配置（抽取默认复用 `LLM_*`，可用 `KNOWLEDGE_GRAPH_LLM_*` 单独指向更小/更省的模型）、执行 `db/migrations/003_dynamic_graph.sql` 并显式初始化 Neo4j 唯一约束后，上传时可勾选“文本索引完成后构建图谱”，也可在资料详情按同一 document/version 显式重试。原文、语义索引和图谱三套状态分开返回：图谱失败或未配置不影响原文检索。抽取结果默认自动接受通过版本原文、页码和区间哈希校验的关系（仍写 `policy:auto-accept-v1` 审计并可在界面撤销/拒绝）；如需收紧，设置 `KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES=HAS_PRODUCT,USES_TECHNOLOGY,SUPPLIES` 等白名单，或 `KNOWLEDGE_GRAPH_AUTO_ACCEPT=false` 恢复全人工审核。图谱浏览会把已接受的动态关系合并到 curated 只读视图（`KNOWLEDGE_GRAPH_VIEW_ENABLED`，默认跟随 `KNOWLEDGE_GRAPH_ENABLED`），不修改 `data/curated` 文件；研究问答需另配 `QA_DYNAMIC_GRAPH_*` 只读接入。回滚使用 `db/rollback/003_dynamic_graph_rollback.sql`（只删除 003 创建的图对象，先导出图审计与 outbox 并暂停新任务）；真实模型抽取质量、生产读写权限隔离和规模性能尚未验收，详见[实施记录](plan/dynamic-knowledge-graph/实施记录.md)。


## 同会话角色协作

在“智能问答”的同一输入框提交任务，系统按实际需要展示首席研究员、资料管理员、研报分析师、产业研究员与证据审查员。点击“角色协作”查看按发生顺序保存的状态、工作摘要、失败原因与关联原文；流式回答在核查结束前标为草稿。角色事件独立于思考模式显示。

可通过“牵头角色”下拉框或消息开头的 `@研报分析师` 等名称指定角色；下拉框的显式选择优先，其他角色仍可协助。“了解角色”展示职责及可用能力。职责不适用时会给出建议，不执行不适用的操作。资料收录和重新处理会跟踪实际索引状态；失败后可按原资料 ID 重试，不另建资料。

任务和事件随会话保存在 `data/conversations`，可通过 `CONVERSATION_DATA_DIR` 指定隔离目录。刷新、断线或切换会话不会终止后台任务；返回会话后自动读取事件及最终结果。默认 LangGraph 的新研究任务还保存计划、稳定引用和工作区；服务启动仅扫描本地检查点并标记 interrupted，不自动研究或连接外部服务。已提供 `POST /api/conversations/{cid}/tasks/{tid}/resume`，显式继续已保存阶段；`QA_RESEARCH_RESUME_ENABLED` 默认关闭，开启并重启服务后才允许新恢复执行，关闭时仍可查看和导出成果；恢复请求含 `request_id`、`expected_checkpoint_id`、`expected_revision`，重复请求不会启动第二个 worker。关闭时先保存中断，再等待在途线程退出。Web 按轮展示研究计划摘要，在详情侧栏按需查看计划、成果与原文；可恢复任务提供“继续研究”，旧任务提供创建新任务的“重新提交”。选中同会话成果会附到输入框，提交新问题时显式引用并重新核验（`source_task_id` + 非空 `artifact_ids`）。旧格式任务仍显示失败并需重新提交。同一会话同时执行一个任务，执行期间不能删除会话；当前为本地单用户、单后端进程，不支持多个进程同时写入同一会话目录。工作区配置、来源失效与兼容边界见[研究状态说明](docs/research-state.md)。

消息接口支持可选的 `role_id`、`request_id`；重复提交相同请求 ID 会返回原任务。`GET /api/agent/roles` 提供角色资料，`GET /api/conversations/{conversation_id}/tasks/{task_id}/events?after_seq=…` 支持已保存事件重放及后续 SSE 订阅，GET 不触发执行。`GET …/tasks/{task_id}/research` 提供原子公开快照，`GET …/tasks/{task_id}/artifacts/{artifact_id}` 按 manifest 延迟读取并校验来源；final 代表本次流结束，任务 status/outcome 决定完成与覆盖情况。新增字段兼容已有会话记录，Markdown/JSON 导出包含脱敏计划、引用、角色、失败原因及恢复记录。


恢复发布与回滚操作见 [P12 验收及回滚交接](plan/archive/p0/p12真实验收与回滚交接.md)。关闭恢复前先优雅停止服务，等待任务完成或中断落盘，再以关闭配置重启；回退代码前备份整个会话目录，新格式保留兼容读取，不交给旧执行器。真实浏览器三公司研究已覆盖查询与完整草稿中断恢复、专用服务故障、原文回查及完成幂等，最终报告为 **warn / partial**。补验在另授累计60/24额度后完成最终报告后的成果追问，累计54次模型、3次embedding。正常调度的真实语义结果在同一子任务经共享原文去重、审核至最终引用；流式过慢后人工中断，通过既有显式恢复路径完成，研究质量仍warn/partial。本次约定的P0核心行为闭环已验收；动态资料完整写入、Neo4j、生产部署未验收。详见 [补验结果](plan/archive/p0/p12最终报告后追问补验.md)。

## 项目跟进记录

- [进度与验收边界](docs/project-tracking/PROGRESS.md)：当前完成情况、验证记录和下一步。
- [设计决策](docs/project-tracking/DECISIONS.md)：关键选择、原因、代价和未决事项。
- [接手与恢复流程](docs/project-tracking/AGENTS.md)：如何继续工作、保存与查看检查点。
- `./docs/project-tracking/init.sh status` 查看状态；`./docs/project-tracking/init.sh check` 执行相关回归和前端构建。当前重构的验证入口、未完成项与真实集成边界见 [HANDOFF](docs/project-tracking/HANDOFF.md)；历史实现检查点 `f466506` 仅用于查看早期修改范围。
- 测试风险分类：`offline_pytest -m core|offline|fault|eval` 分别运行快速核心、离线集成、进程故障和评测工具用例；浏览器用 `AIKA_WEB_TEST_URL=... ./docs/project-tracking/init.sh e2e`；真实服务用 `pytest -m integration --allow-destructive-postgres`，需显式授权。分类映射集中在 `tests/conftest.py`，未标注模块默认归入 core。
- `init.sh smoke` 只跑离线 demo 主链路；`init.sh eval-smoke` 是 QA/Agent 小样本诊断（CI 每周/手动 workflow 调用，不作为质量验收）；`init.sh full-fault` 或 `init.sh category fault` 跑完整故障类别。`init.sh check` 在 research/conversation/task_lifecycle/api/qa/agent 等风险路径变更时自动追加完整 fault；CI 与本地共用同一入口。
