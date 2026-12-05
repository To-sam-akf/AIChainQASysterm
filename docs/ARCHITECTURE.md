# AIKA 架构现状

主体入口说明起于 2026-11-28 静态检查，后续 P2～P12 更新至 2026-12-05；当前工作树包含未提交的用户改动。真实模型与 PostgreSQL 的限定验收范围见下文及 HANDOFF，不能据此视为完整浏览器多服务链路已经验收。

## 入口和职责

- `main.py` → `aika.cli`：本地 API、Web、独立研究 Agent、demo 和评测入口。React/Vite 在 `web/src`，通过 `/api` 访问 `aika.api` FastAPI 路由。
- API 中的 `ConversationStore` 和 `conversation_tasks` 管理会话、后台任务、角色事件和 SSE 重放；知识管理意图经 `knowledge_base`，其他问题经 `QAEngine`。任务状态和事件持久化到 `data/conversations`；当前设计为单用户、单后端进程。
- `QAEngine` 根据配置选择 Agent 或固定 workflow。Agent 默认使用 `agents/qa_agent.py` 和 `langgraph_runner.py`，后者的集中协调器 `agents/centralized.py` 调度检索工作；`agent_runner.py` 是可选 legacy 路径。关闭 Agent 的 workflow 仍有答案核验，不能当成关闭核验的消融。
- CLI 的 `agents/research_agent.py` 是另一条独立研究任务路径，组织研究结果和报告；不应与会话 QA 的角色展示视为同一执行器。
- `aika/aika_mcp/server.py` 注册 MCP 工具，`aika/aika_mcp/tools.py` 通过 `aika_core` 的 SQLite/CSV 等后端提供证据、公司和图谱研究能力；`aika/aika_cli.py` 提供安装、索引等公开 CLI。它不是 Web 请求的必经代理。Skill 在 `skills/aika-research`，打包配置包含示例知识包和 Skill。

## 问答、检索和核验

会话消息 → API 创建/恢复任务 → 角色上下文 → `QAEngine` → 规划及上下文处理 → 图谱、原文 RAG、结构化研究和语义检索工具 → 证据排序及必要时补检 → 生成答案 → `agents/verification.py` 核对答案与引用，必要时修订或收缩到证据摘录 → 保存事件并推送 SSE。LangGraph 中包含对应的检索和 `verify_answer` 节点，工具封装见 `agent_tools.py`；具体分支随配置及数据可用性变化。图谱可使用 CSV 或 Neo4j；PostgreSQL 检索实现位于 `postgres_retrieval.py`，语义检索依赖 embedding 配置。离线 CSV 演示不证明 PostgreSQL、模型或语义检索有效。

动态资料在 `knowledge_base.py` 管理接收、处理、索引、重试和删除；正文及检索块使用 PostgreSQL，关键词与语义状态分开。会话存储、资料删除和历史引用脱敏逻辑分别见 `conversation_store.py`、`knowledge_base.py`、`api.py`。数据导入/迁移由 README 中显式脚本操作，Harness 不自动执行。默认研究数据路径为 `data/curated/`（`aika/aika_core/data_paths.py`）；该目录所需私有资料的完整性应在集成环境另行确认。

## 当前恢复与发布行为

默认会话 LangGraph 已具备 schema v3 / runner v2 / codec v1 的工作区、应用层检查点、逐路 receipt、持久预算、显式恢复 worker/API 和 Web 计划/成果入口。会话 JSON 是唯一进度权威，成果对象先写后引用；重启扫描只标记 interrupted，GET/SSE 重放不执行。恢复仅接续已提交阶段和查询成果，旧 attempt 迟到回写仍被拒绝；旧格式只读/导出，不能猜测执行位置。

`QA_RESEARCH_RESUME_ENABLED` 默认 false，作为部署准入策略独立于任务配置指纹；环境配置经受控关闭/重启生效。新恢复在客户端初始化和领取 attempt 前均检查开关，拒绝返回 503/resume_disabled，不写成研究失败；错误响应不附带需在线来源检查的快照。已受理请求幂等返回，completed 不执行研究并返回已有最终成果；新请求ID可追加请求审计，不改变研究状态、预算或报告。公开 recovery 和快照 can_resume 表示当前准入，原失败诊断和历史事件保留。开关不影响新工作区创建和已有成果的来源核验、脱敏、读取与导出。

`CONVERSATION_DATA_DIR` 可隔离会话/工作区，默认仍为 data/conversations；单目录仅允许单后端进程写入。关闭流程先停止准入、保存 interrupted 并等待受管执行退出，最后释放服务；再以关闭配置启动。回退前完整备份会话目录，新格式隔离供兼容版本读取，旧执行器使用独立目录，不覆盖新增用户数据。

[P12 工具与回滚交接](../plan/p0/p12真实验收与回滚交接.md)提供本地冻结、离线演练和单独授权后的真实验收进程。真实进程只读专用数据库，验证冻结三公司检索块及数据库快照，物理调用预占日志跨重启保留。[真实结果](../plan/p0/p12真实集成验收结果.md)已覆盖实际浏览器→API→LangGraph→专用PostgreSQL/模型的两处中断恢复及服务故障；首轮报告warn/partial。[后续补验](../plan/p0/p12最终报告后追问补验.md)已完成父报告后的成果追问、同任务真实语义共享原文去重后发布及显式恢复；本次约定P0核心行为闭环已验收，研究质量仍warn/partial。验收工具prepare冻结另授累计额度并接续原账本（默认48/24，本次60/24、实际54/3），真实启动不能覆盖；不改变生产调度、HTTP或状态格式。动态资料完整写入生命周期、Neo4j、生产部署未验收。

真实验收修正将静态原文的时期、发布/下载时间及PDF版本从登记清单按report/chunk身份绑定，未知或冲突保持未知。补检在持久预占前按原预算选择波次，优先完全缺证公司；综合摘要保留已接受的公司代表原文。模型上下文使用无损JSON序列化及当前请求重复字段的位置投影，来源检查与最终请求硬计数保留，原对象不改写。

## 实现演进与阶段边界

以下按 P2～P10 记录各阶段完成当时的边界；其中“尚未提供”“后置”等描述仅指该阶段，以前述当前行为为准。

2026-12-02 新增 [P2 共同研究状态](research-state.md)：会话 turn 可选 research，通过严格版本化模型表达计划、成果索引、执行分支及累计预算。新格式提交校验 attempt/revision，重启扫描只置 interrupted，显式恢复方法目前只转换状态；不兼容状态只读。正常消息路径尚未自动创建 research，旧任务仍按原失败/重新提交规则；尚无可重建的图执行检查点、恢复 worker 或 HTTP resume 接口。独立研究 JSONL 不是该状态的权威存储。

真实角色事件对应实际执行，先保存再发送；重启遗留任务不自动重放。旧执行器及固定 workflow 仍由配置显式可达，不能仅凭名称认定废弃。`graphrag.py`、历史数据准备脚本及旧评测路径是否应退役尚未完成逐一调用审计，不应删除。实验评估、离线 smoke 和线上真实服务是不同验证层；证据质量与人工复核限制见 `QUALITY.md` 和量化评估指南。

2026-12-02 P3 已增加 `research_workspace` 的不可变哈希对象与 `research_checkpoint` 的编码/增量校验。会话 JSON 仍是唯一进度权威，对象先落盘、同锁 CAS 合并状态/账本/事件，再原子替换会话；文件字节完整性纳入恢复只读判断。工作区随会话长期保留，显式删除先标记再清理，失败可见且需显式重试。阶段 DTO、运行器接入及恢复 worker/API 仍未实现；详见 [状态与存储合同](research-state.md#p3成果字节与原子检查点2026-12-02)。

2026-12-02 P4 已在默认 LangGraph 接入 ResearchPlanSession：交付计划关联真实 assignment，逐公司/时期/维度 review 产生有界定向补检，最终结果诊断含计划与完成项/总项/缺口。比较支持有可用依赖成果的 partial，最终选证缺口继续可见；原始表格数值核验补齐缺值年份错列保护。普通会话仍为旧格式，运行期计划快照不是恢复权威；P3 存储适配已提供，完整阶段与 worker 接入仍待 P7。详见 [持续研究计划](research-plan.md)。

2026-12-03 P5 已接入默认 LangGraph 普通研究会话：任务级 `TaskResearchRuntime` 通过显式参数贯通 QAEngine/QAAgent/runner，复用原子提交保存计划、证据、笔记、缺口、草稿和报告。阶段与查询成果先提交再发布完成事件，模型调用先预占后结算；共享 engine 不保存任务可变状态。scope 在首次计划提交时绑定，之后冻结；事件不充当恢复 DTO。

证据原文对象、来源索引和只追加引用注册表共同保存；模型摘要和图推理结果只作未核笔记，不能伪装原文。生成与核验使用同一任务映射，核验按 UID 重读原文。模型入口按计划项和依赖装配上下文，检查包括系统提示的最终消息，保留输出/协议/安全余量；没有匹配 tokenizer 时明确 estimated，超限只做确定性缩减或保留受阻原因。动态来源在读取、输入、事件及导出校验，来源删除阻止派生缓存继续使用；来源更新保留旧版本并标注过期。

同会话消息可显式选择父任务成果，复制必要依赖到新的任务工作区，记录原引用与本地映射并重新核验。P5 不提供图恢复 worker、跨会话记忆或成果选择界面；中断任务只能查看和选择已有成果另建任务。`QA_RESEARCH_WORKSPACE_ENABLED=false` 停止新工作区创建，保留兼容读取和导出。真实 API/模型/PostgreSQL 两轮验收采用单公司、RAG 检索配置，核验保留数值告警；三公司机制由离线冻结夹具覆盖，完整浏览器多检索器贯通仍待后续。


2026-12-03 P6 增加任务级持久化操作适配器：模型请求前原子预占，跨 attempt 操作键去重；累计预算和答案预留来自冻结账本。每路查询独立保存 typed DTO/receipt 与来源依赖，完整草稿可复用，半草稿使用新 generation_id；任务终态保证单一当前报告。管理分支独立记录已授权操作，恢复核对只读、不再次新增或重处理。schema v1 只读保留，v2 执行适配器可重建；完整图 DTO、worker/API 继续仍未实现。详见 [状态合同](research-state.md#p6持久化预算与操作去重2026-12-03)。


2026-12-03 P7 已在应用层提供内部同步图接续。新任务 schema v3/runner v2，创建前冻结初始 DTO；沿用 StateGraph，从受校验 next_node 进入原节点，verify_answer 后经本地 publish 结束。不引入 LangGraph saver 或第二权威存储。严格 codec 只支持显式数据类型；带来源/大体积图字段写私有不可变对象，以 manifest 与哈希引用，不进入公开成果读取/选择。运行依赖、锁、客户端、回调、线程与绝对计时不落盘，恢复重新构造。

节点内计划与导入 provenance 暂存，成果/DTO 落盘后同锁提交计划增量、检查点及完成事件；预算和逐路 receipt 保持独立原子账本。恢复预过滤成功查询，不创建其查询 worker 或虚构执行事件；调用计数与固定引用不重置。内部 execute_research_checkpoint 是同步执行，不增加 HTTP、后台恢复 worker 或 Web 按钮。来源删除/版本失效经专用转换保留原对象/预算/receipt/E 注册表、撤销受影响完成状态；默认以有效证据生成缺口报告，不自动补检；证据不足保存缺口并 blocked。服务不可用不认定删除。旧 schema v1/v2 只读，不自动转换；未知配置/版本/坏引用拒绝恢复。


2026-12-04 P8 增加服务恢复生命周期：lifespan 先关闭执行准入、只扫描本地会话和图 DTO，再开放准入；QAEngine 延迟到请求时构造。扫描逐任务隔离损坏，正常遗留 attempt 关闭为 interrupted，未结算操作置 unknown；损坏原记录保持只读，恢复投影提供 effective_status/stored_status，会话列表返回 recovery_diagnostics。正常研究结果、预算和最后已提交节点不会因启动重新执行。

最小 POST /api/conversations/{cid}/tasks/{tid}/resume 在去重后进行只读在线预检，以 runtime 准入锁→会话锁校验原基线、同会话活动任务和恢复资格，先原子领取 attempt/事件再启动唯一受管 worker。turn.resume_operations 只追加保存请求参数、原 attempt 关联和预检/启动失败；ResearchState.resume_requests 仍记录实际新建的执行批次，二者均在同一会话 JSON 内，不新增进度权威。请求重放不重新构造引擎；completed 只可新增请求审计，不改研究状态、检查点或报告。

ExecutionLifecycle 纳管会话线程、图流式线程、查询池、恢复预检和资料处理线程。关闭先拒绝新执行、停止后续调用并同步保存 interrupted，再等待在途执行和资料处理退出，最后释放资料服务/引擎。恢复来源查询只读检索存储，不触发 KnowledgeBase.recover 的管理写入。强制杀进程仍由下次启动扫描，不承诺恢复未收到的外部响应。完整 P9 事件/成果读取协议、P10 Web 继续与真实外部服务验收仍待后续。


2026-12-04 P9/P10 增加统一公开研究协议与 Web 工作区。`research_protocol` 投影安全快照、manifest 与增量事件；存储原子提交同步追加 research_state/plan_updated/workspace_updated，跨 attempt 的 seq 不重置。GET 只读订阅/快照/成果，POST resume 沿用 P8 领取机制并返回公开 snapshot。来源检查与知识库恢复解耦，按成果依赖闭包过滤，不因历史失效来源禁用独立成果。同步消息、SSE 和导出共用投影；公开 DTO 不暴露图分片、操作输出或客户端配置。

Web 由 `researchEvents` reducer 处理 task+seq 去重、revision 缺口、generation_id 与旧快照防护；先快照后订阅，订阅持续到 final。消息显示摘要/继续入口，现有 Inspector 的“投研”页展示计划与按需成果，选择成果附到输入框并另建任务。角色协作继续只呈现真实执行，不能替代计划进度。协议与验证边界见 [状态合同](research-state.md#p9p10公开协议与-web-工作区2026-12-04)。
