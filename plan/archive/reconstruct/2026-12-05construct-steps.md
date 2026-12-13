# AIKA 重构操作步骤

日期：2026-12-05。依据：[重构计划](2026-12-05construct.md)。

状态（2026-12-06）：p1～p21 已完成（p20 真实集成待授权）。本文中的“验收成果”描述各步要求，不自动表示已验收；实际执行记录以各步状态和当前交接为准。

顺序执行 p1～p21。对应关系：R0=p1；R1=p2～p3；R2=p4～p5；R3=p6～p8；R4=p9～p11；R5=p12～p14；R6=p15～p16；R7=p17～p21。p20 真实集成需要另获相应授权，未执行时保留未验证状态，不妨碍其他已授权的离线和文档工作。

每一步完成后在当前交接中简记修改范围、实际验证和未完成项，不新增固定套装记录。Standard 步骤执行定向测试和差异自检；Strict 步骤按项目规则增加独立审查及隔离回滚验证。下列测试路径按当前仓库列出，若后续迁移文件，应同步更新入口并保留场景对应关系。

## p1：确认工作树、调用边界与验证基线

状态：2026-12-06 已完成，模式：Standard。调用边界、清理分类和完整基线见[原计划 R0 核查记录](2026-12-05construct.md#r0-核查记录2026-12-06)。代码基线 `ea0a8d4303c5973e75c6211ae661e741cd9d0a2a`；本次默认 check 为 493 passed、0 failed、0 skipped、未报告告警，pytest 311.78s、整条 check 312.701s，退出码 0。Task gate 与差异检查通过；Web 无改动，前端 lint/build 按脚本跳过。日志 `/tmp/aika-reconstruct-tWq90L/check.log`，未进行真实服务验收。本步只归档，不实施后续代码清理。

操作细节：

1. 使用 Standard 模式，阅读根 `AGENTS.md`、最新交接、架构与质量说明，执行 `./docs/project-tracking/init.sh status`，记录代码版本及既有差异。保留用户未跟踪资料和已有文档改动。
2. 梳理 Web 会话、独立研究、MCP/CLI 和评测四类入口，记录各自的调用者、运行器、存储与配置。重点检查 `QA_ENABLE_AGENT`、`QA_AGENT_RUNNER`、`QA_GRAPH_BACKEND` 及恢复配置。
3. 用 `rg` 核对旧函数、占位后端和 legacy 组件的业务引用、包导出、测试及文档使用情况；将清理判断简记在原计划中。
4. 在项目根目录的专用终端定义以下离线测试函数。后续 `offline_pytest` 均指该函数；它不会改写用户 `.env`，不显式打开恢复或破坏性数据库测试。

   ```bash
   reconstruct_case_root="$(mktemp -d "${TMPDIR:-/tmp}/aika-reconstruct-XXXXXX")"
   offline_pytest() {
     env TEST_DATABASE_URL='' DATABASE_URL='' \
       LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' \
       QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv \
       CONVERSATION_DATA_DIR="$reconstruct_case_root/conversations" \
       .venv/bin/python -m pytest -q "$@"
   }
   ```

5. 执行一次现有默认检查：`CONVERSATION_DATA_DIR="$reconstruct_case_root/conversations" ./docs/project-tracking/init.sh check`。记录实际耗时、通过、失败、跳过及告警；已有失败先定位，不能直接归因于重构。
6. 后续修改前只补跑相关测试。冻结夹具原样使用，输出放临时目录，不覆盖历史报告、会话和调用账本。

验收成果：

- 得到可对照的代码与验证基线，并明确四类入口的保留边界。
- 候选代码区分为“可清理”“需要迁移调用者”“对外兼容待处理”；未确认的代码不直接删除。
- 后续离线测试有统一隔离方式，未连接真实数据库或调用付费模型。

## p2：清理 QAEngine 中确定失效的辅助函数

状态：2026-12-06 已完成，模式：Standard。删除 7 个经核实无有效调用的函数及孤立导入，保留仍供 `chat_text` 接口使用的历史格式化兼容函数。修改前 43 passed（2.36s），本批修改后 43 passed（2.07s），退出码 0；0 failed、0 skipped、未报告告警。删除清单及实际保留原因见[原计划 R1 实施记录](2026-12-05construct.md#r1-实施记录2026-12-06)，日志 `/tmp/aika-reconstruct-76zoLb/p2-after.log`。

操作细节：

1. 使用 Standard 模式，从 `aika/qa_engine.py` 的 `build_answer_prompt`、`build_evidence`、`fallback_answer` 开始，逐个核对调用、字符串反射调用、导出及兼容说明。
2. 对确认无有效调用的函数删除实现及因此失效的导入；共享常量、当前答案生成和证据转换能力继续保留。
3. 同批核对其他仅出现定义的辅助函数，但每个都先确认用途，不以一次搜索结果自动批量删除。
4. 执行 `offline_pytest tests/test_rag_qa.py tests/test_professional_qa.py tests/test_agent_runner.py tests/test_agent_verification.py`，并执行 `git diff --check`。

验收成果：

- 旧辅助函数及孤立导入完成清理，有效调用路径无残留引用。
- 默认问答、证据卡、引用与核验行为通过相关测试；运行器和持久化格式未在此步调整。
- 实际保留的兼容函数及原因有简短记录。

## p3：清理旧报告拼装函数与占位后端

状态：2026-12-06 已完成，模式：Standard。删除七个旧 Markdown 拼装函数及十个孤立辅助函数，保留当前报告模型/渲染入口与覆盖率、公司表、风险、缺口逻辑。按用户选择保留占位 PostgreSQL 后端的弃用兼容导出，仅实例化告警、方法仍报未实现，正式 Web 检索保持。修改前 31 passed（1.33s），修改后 35 passed（1.17s），含新增 4 项兼容用例，退出码 0；0 failed、0 skipped，未报告未捕获告警。详见[原计划 R1 实施记录](2026-12-05construct.md#r1-实施记录2026-12-06)，日志 `/tmp/aika-reconstruct-76zoLb/p3-after.log`。

操作细节：

1. 使用 Standard 模式，确认 `aika/research_agent.py` 的当前报告入口已经通过 `build_report_spec` 与 `report/` 渲染器生成成果。
2. 逐个核对原计划列出的 `markdown_*` 候选，删除确定未使用的旧拼装函数和孤立辅助代码；保留仍被报告构建使用的覆盖率、缺口与公司表逻辑。
3. 检查 `PostgresResearchBackend` 的对外导出和文档承诺。无有效使用与兼容需求时移除占位实现及导出；需要兼容时保留最小弃用入口并明确其未实现状态。
4. 区分占位后端和正式 Web 使用的 `PostgresRetrievalStore`，后者保留。
5. 执行 `offline_pytest tests/test_research_agent.py tests/test_report_spec.py tests/test_report_builder.py tests/test_report_renderers.py tests/test_aika_core.py tests/test_aika_mcp_tools.py`。

验收成果：

- 有效报告生成统一经过当前报告模型与渲染入口，旧拼装代码不再重复维护。
- 占位后端处理方式及公开导出兼容策略明确，正式 PostgreSQL 检索能力保持。
- 报告主要字段、公司表、风险和缺口结果通过定向检查。

## p4：提取跨测试文件复用的公共支持代码

状态：2026-12-06 已完成，模式：Standard。43 项公共定义/常量提取至 14 个 `tests/support/` 模块，跨测试工具导入含子进程代码字符串均已迁移；原断言、fixture、等待和故障语义保持。迁移前后均收集 406 项，27 个来源及消费者文件 399 passed、7 skipped（323.60s），跳过的是未启用浏览器环境的用例。首轮三处导入插入位置错误已修正，失败收集日志保留。详情见[原计划 R2 实施记录](2026-12-05construct.md#r2-实施记录2026-12-06)。

操作细节：

1. 使用 Standard 模式，搜索 `from tests.test_`，按假模型、检索器、会话构造、等待工具和故障观察分类。
2. 优先从 `test_api.py`、`test_centralized_multi_agent.py`、`test_research_workspace.py`、`test_research_resume_integration.py` 等被引用文件提取公共支持代码，放入 `tests/support/` 或现有合适辅助模块。
3. 测试函数继续留在各自用例文件中；fixture 放在合适范围的 `conftest.py`。迁移时保留调用签名、临时目录和故障注入语义。
4. 更新所有消费者导入，消除辅助代码对测试模块的反向依赖；先不缩减测试场景。
5. 对每组迁移运行其原用例和全部导入方的定向测试，再搜索剩余交叉导入并核对原因。

验收成果：

- 公共支持代码有明确归属，测试之间不再通过导入其他 `test_*.py` 借用工具；特殊残留有具体说明。
- 迁移前后断言和场景保持，相关消费者全部可收集和执行。
- 不引入业务服务对 `tests/` 的依赖。

## p5：解除阶段验收脚本对测试实现的依赖

状态：2026-12-06 已完成，模式：Standard。纯观察与完整目录文件/备份能力移至 `scripts/support/`，真实准备/观察/备份无测试依赖，普通 API 不加载开发支持；新准备包冻结新模块，额度/账本和旧产物保持。指定两文件 46 passed（81.46s），含三项新离线保障；未运行真实验收入口。详情见[原计划 R2 实施记录](2026-12-05construct.md#r2-实施记录2026-12-06)。

操作细节：

1. 使用 Standard 模式，检查 `scripts/verify_p12_integration.py` 等工具对 `tests/` 的导入，区分通用观察/备份能力与专用假模型夹具。
2. 通用能力提取到明确的开发工具模块，测试和脚本从该模块导入；专用离线夹具仍留在测试支持目录。
3. 让真实准备、观察和备份入口不因导入工具而加载 pytest 或假模型，也不自动执行网络、数据库或研究操作。
4. 保持额度预占、账本追加、失败/unknown 计额、完整目录备份及原始验收结果不变。
5. 执行 `offline_pytest tests/test_p12_tools.py tests/test_research_fault_matrix.py`，只运行明确的离线测试路径，不运行真实验收入口。

验收成果：

- 通用验收工具与测试夹具依赖分清，普通业务启动不加载它们。
- 离线观察与备份相关行为通过验证，历史账本及实验产物未改写。

## p6：提取运行器共享状态、规划与结果组装

状态：2026-12-06 已完成，模式：Strict。共享 DTO/函数提取、消费者迁移及 LangGraph 解除 legacy 继承完成；旧导入兼容和 legacy 分支保留。指定六文件 153 passed（43.11s），默认 check 498 passed（296.22s），独立审查及新旧代码双向隔离恢复/回滚通过；格式、节点、操作身份和预算保持。首轮探针被默认关闭恢复拒绝，原目录保留，第二轮只在探针进程开启恢复。详情见[原计划 p6 实施记录](2026-12-05construct.md#p6-实施记录2026-12-06)，p7/p8 尚未实施。

操作细节：

1. 使用 Strict 模式，列出 `LangGraphAgentRunner` 实际继承的方法，以及协调器、评测和测试对 `agent_runner.py` 的引用。
2. 分批提取 `AgentRetrievalState`、`AgentTraceStep`、合并函数、规划逻辑和结果组装逻辑；优先使用已有合适模块，避免用通用基类掩盖原有耦合。
3. 更新 `langgraph_runner.py`、`agents/centralized.py`、`research_results.py` 及评测代码的依赖。此步保留 legacy 分支，先验证提取等价性。
4. 让 LangGraph 显式调用共享能力，解除对 legacy `AgentRunner` 的继承；保留阶段节点、查询收据、操作身份与持久预算行为。
5. 执行 `offline_pytest tests/test_agent_runner.py tests/test_centralized_multi_agent.py tests/test_research_graph_state.py tests/test_research_runtime.py tests/test_research_plan.py tests/test_experiments.py`，再执行受影响的恢复和故障测试。
6. 进行本步独立审查和隔离会话副本验证；发现序列化或恢复差异时先修正，不进入下一步删除分支。

验收成果：

- LangGraph 不再继承 legacy 执行器，共享能力具有明确归属。
- 正常研究、阶段路由、编码解码、预算和成果组装通过相关验证。
- 提取过程未更改检查点位置、操作标识和会话格式；独立审查问题已处理。

## p7：退役普通研究中的 legacy 与重复 workflow 选择

状态：2026-12-06 已完成，模式：Strict。普通运行器收敛、调用者与逐例测试迁移完成；退役选择明确报错，历史执行使用冻结旧版。 最终默认check 521 passed、1 skipped（真实 PostgreSQL；309.35s），独立审查和隔离目录演练通过；详情见[阶段实施记录](2026-12-05construct.md#p7p10-实施记录2026-12-06)。

操作细节：

1. 使用 Strict 模式，在 p6 通过后检查 `QAAgent.run/run_stream`、`QAEngine.answer_question/answer_question_stream` 的分支与所有配置消费者。
2. 将普通会话研究收敛到 LangGraph。迁移仍在使用 legacy 的内部调用者后，删除专属执行逻辑和失效选择器。
3. 对 `enable_agent=false` 固定 workflow 核对实际调用。历史对照实验需要时保留明确的复现入口或兼容包装，避免直接改成 LangGraph 后仍沿用原实验名称和评分结论。
4. 对外部明确传入的退役配置返回可理解的错误；同步更新 `.env.example`、CLI 帮助及状态说明，不静默纠正配置。
5. 测试文件逐例迁移：保留其中覆盖 LangGraph、数值和核验的用例，只处理已退役行为专属断言。
6. 执行 `offline_pytest tests/test_agent_runner.py tests/test_agent_tasks.py tests/test_eval_platform.py tests/test_eval_quality_gate.py tests/test_experiments.py tests/test_api.py`，并复核恢复场景。

验收成果：

- 普通会话的研究运行器选择集中，已退役分支无有效业务调用。
- 历史评测复现入口与普通研究入口明确区分，旧实验产物保持原样。
- 退役配置、同步/流式请求和独立研究任务的行为均有实际验证。

## p8：确认运行器调整后的恢复兼容与回滚

状态：2026-12-06 已完成，模式：Strict。等价p6→p7检查点和最终新版副本恢复、旧状态拒绝、读取/导出与完整目录回滚通过；兼容范围和原因分阶段记录。 最终默认check 521 passed、1 skipped（真实 PostgreSQL；309.35s），独立审查和隔离目录演练通过；详情见[阶段实施记录](2026-12-05construct.md#p7p10-实施记录2026-12-06)。

操作细节：

1. 使用 Strict 模式，核对 `research_graph_state.py`、`research_results.py`、`research_recovery.py` 及冻结配置指纹是否受 p6～p7 影响。
2. 使用临时夹具覆盖新任务、旧格式会话、兼容检查点、不兼容检查点和损坏对象；不改写历史冻结配置以强行恢复。
3. 验证启动仅标记中断，GET/SSE 不执行研究，显式继续复用已提交查询与完整草稿，旧 attempt 迟到写入仍被拒绝。
4. 执行 `offline_pytest tests/test_research_resume.py tests/test_research_resume_integration.py tests/test_research_resume_process.py tests/test_research_graph_state.py tests/test_research_invalidation.py tests/test_research_budget.py tests/test_research_query_reuse.py tests/test_research_release.py`。
5. 在隔离目录复制完整会话/工作区，核对对象和账本哈希，再向另一个新目录恢复，测试兼容版本的读取与导出；原目录与备份不作为执行目标。
6. 运行默认 `check` 并完成本阶段独立审查，记录实际兼容范围与拒绝恢复的原因。

验收成果：

- 可恢复与不可恢复状态都有明确结果，不猜测旧任务的执行位置。
- 已提交成果不重复生成，累计预算和引用身份保持，旧状态读取与导出可用。
- 完整目录回滚演练通过，原目录、备份和历史材料不受覆盖。

## p9：集中配置解析与正式研究/演示模式

状态：2026-12-06 已完成，模式：Strict。集中配置/按需装配和research/demo边界完成；独立RAG诊断也拒绝offline/demo，启动与历史读取零研究调用。 最终默认check 521 passed、1 skipped（真实 PostgreSQL；309.35s），独立审查和隔离目录演练通过；详情见[阶段实施记录](2026-12-05construct.md#p7p10-实施记录2026-12-06)。

操作细节：

1. 使用 Strict 模式，从 `QAEngine.from_env()` 提取配置解析、客户端构建和能力状态，定义显式研究与演示模式。配置名以实现时确定为准，文档和调用入口同步更新。
2. 为选中的检索与生成能力列明必需依赖；未启用的 Neo4j、embedding 等可选能力不作为全局启动条件。
3. 将任务提交/显式恢复的就绪检查与本地启动扫描分离；模型初始化或探测不进入普通历史读取路径。
4. 演示模式明确关闭真实 PostgreSQL、LLM 和 embedding，复用 CSV 与确定性回答，保留现有离线 CLI 的等价能力。
5. 保持 `QA_RESEARCH_RESUME_ENABLED` 默认关闭及双重准入规则，不借本次模式整理放开恢复。
6. 执行 `offline_pytest tests/test_offline_demo.py tests/test_api.py tests/test_service_recovery.py tests/test_research_release.py tests/test_database_test_safety.py`，用计数假客户端核对启动零外部研究调用。

验收成果：

- 运行配置和依赖要求集中，演示模式与正式研究的能力边界可见。
- 缺少必需服务的任务被明确阻断；启动、读取和关闭恢复的安全边界保持。
- 离线模式不读取用户密钥调用服务，不需要修改用户 `.env`。

## p10：取消图谱隐式切换并统一检索故障语义

状态：2026-12-06 已完成，模式：Strict。显式CSV/Neo4j及目录、不隐式切换和统一检索故障语义完成；真实后端另行验收。 最终默认check 521 passed、1 skipped（真实 PostgreSQL；309.35s），独立审查和隔离目录演练通过；详情见[阶段实施记录](2026-12-05construct.md#p7p10-实施记录2026-12-06)。

操作细节：

1. 使用 Strict 模式，检查 `_query_graph()`、图谱客户端初始化和数据目录选择，区分显式 CSV、显式 Neo4j 与历史 auto 配置。
2. 研究模式按配置使用指定后端；Neo4j 无结果时返回该后端的空结果，连接/查询失败报告服务错误，不自动查询另一份 CSV 数据。
3. 明确历史 auto 配置的迁移方式；CSV 数据目录无效时显示原因，避免隐式换到其他资料目录。
4. 整理原文、研究与语义检索的错误出口，区分空结果、能力未启用、超时和服务不可用，供计划与缺口处理使用。
5. 用假后端记录调用，验证失败或空结果未调用备用后端；保留允许部分检索结果形成 partial 报告的业务规则和来源标识。
6. 执行 `offline_pytest tests/test_professional_qa.py tests/test_postgres_retrieval.py tests/test_embedding_semantic.py tests/test_centralized_multi_agent.py tests/test_research_invalidation.py`。真实 PostgreSQL 集成默认保持跳过，另行验收。

验收成果：

- 数据来源由显式配置决定，空结果与服务故障可区分。
- 检索错误进入真实诊断与缺口，未将备用数据伪装成所选后端的研究结果。
- 离线计数验证及相关测试通过，真实后端行为单独标明验证状态。

## p11：集中模型失败、流式中断与模板回答策略

状态：2026-12-06 已完成，模式：Strict。最终默认check 551 passed、1 skipped（真实PG），312.19s；浏览器10 passed、2条依赖弃用告警；独立审查及完整目录副本恢复闭环。详见原计划p11实施记录与当前交接。

操作细节：

1. 使用 Strict 模式，检查 `_generate_answer()`、`_generate_answer_stream()` 及运行器中的生成失败处理，统一到一个策略入口。
2. 正式研究在缺少模型、空正文或请求失败时保存已检索证据和真实错误；模板回答仅由显式演示模式调用。
3. 流式中断保留已经落盘的半稿及 unknown 消费，不将半稿标为最终核验完成。是否可继续由已有状态与预算决定。
4. 清理分散的“流式失败后隐式再调用非流式”分支；确需重试时经过同一预算预占、操作身份与恢复机制。
5. 保留核验失败后输出证据摘录、明确缺口与收缩结论的业务行为，不把它们当作服务降级一起删除。
6. 执行 `offline_pytest tests/test_llm_client.py tests/test_agent_verification.py tests/test_research_budget.py tests/test_research_resume_process.py tests/test_research_fault_matrix.py tests/test_research_protocol.py`。核对实际请求次数、账本与 UI 可见状态，并进行独立审查。

验收成果：

- 生成失败与证据不足具有明确不同的状态和提示。
- 模型重试无隐藏消费，半稿、错误和历史预算保持，完成状态不被虚构。
- 演示回答与正式研究各自通过对应测试，流式失败处理只有明确的一处策略。

## p12：按职责拆分 QAEngine 内部实现

状态：2026-12-06 已完成，模式：Standard。四个职责模块提取、内部消费者与旧入口兼容迁移完成；最终定向172 passed35.83s，默认check597 passed、1 skipped（真实PG），313.41s。主体/常量与公共入口保持性已核对；详见原计划p12实施记录及当前交接。

操作细节：

1. 使用 Standard 模式；涉及执行生命周期、预算或状态提交时上调 Strict。
2. 在 p9～p11 已集中策略的基础上，分批迁移历史压缩/追问补全、HYDE 和检索适配、答案生成及提示构建等职责。
3. `QAEngine` 保留稳定对外方法，内部委托已提取实现。运行器负责编排，检索适配器不反向调用研究主流程。
4. 更新 `agent_tools.py`、LangGraph 及独立研究调用；已有私有方法被复用时显式迁移调用者，不形成新的绕行入口。
5. 每搬迁一组运行受影响测试，最终执行 `offline_pytest tests/test_rag_qa.py tests/test_professional_qa.py tests/test_graphrag_phase5.py tests/test_agent_runner.py tests/test_agent_phase3.py tests/test_research_context.py tests/test_research_runtime.py`。

验收成果：

- QAEngine 主要承担装配后能力的调用入口，不再集中实现所有职责。
- 提取后的代码具有明确依赖，相关同步/流式行为、上下文和检索诊断保持一致。
- 数据格式、业务算法及恢复策略没有随文件搬迁被附带修改。

## p13：按领域拆分 FastAPI 路由和依赖

状态：2026-12-06 已完成，模式：Strict（按说明上调：搬迁含 lifespan 依赖、后台任务提交/SSE 与会话写入路由）。35 条路由按领域迁入 `aika/api_routes/`，依赖/工厂/错误映射归 `api_deps`，脱敏与导出投影归 `api_projection`，SSE 归 `api_streaming`；六文件定向 93 passed、进程级恢复 47 passed、默认 check 598 passed/1 skipped（真实 PG）306.93s。详见原计划 p13 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式；涉及启动关闭、线程管理、会话写入时上调 Strict。
2. 从 `api.py` 逐组提取会话/研究、知识库、图谱、独立任务及开发评测路由，使用 `APIRouter` 汇总，保留原 URL、方法、请求模型及响应语义。
3. 将公共依赖、客户端工厂、错误映射及公开投影放在明确位置，避免路由模块互相导入和重复构造缓存客户端。
4. 保持客户端懒初始化、服务生命周期释放顺序、来源脱敏与 SSE 先落盘后发送行为。
5. 执行 `offline_pytest tests/test_api.py tests/test_dynamic_knowledge.py tests/test_conversation_roles.py tests/test_research_protocol.py tests/test_service_recovery.py tests/test_research_release.py`，生命周期受影响时追加进程级恢复检查。

验收成果：

- 路由按业务领域可定位，原 API 调用方无需因文件移动改协议。
- 客户端缓存与关闭顺序正确，无循环导入或 GET 意外触发研究。
- 来源失效、脱敏、请求幂等和 SSE 行为通过定向验证。

## p14：明确研究任务、成果构建与 MCP 的共享边界

状态：2026-12-06 已完成，模式：Standard。成果构建迁入 `aika/research_outputs.py`，旧 `aika/research_agent.py` 仅保留薄兼容重导出；独立任务执行与 JSONL 存储仍在 `aika/agents/research_agent.py`。七文件定向 71 passed、默认 check 599 passed/1 skipped（真实 PG）329.79s；Core/MCP 轻量导入边界由子进程测试锁定。详见原计划 p14 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，为 `aika/research_agent.py` 的成果构建职责选择明确模块名，与 `aika/agents/research_agent.py` 的任务执行职责区分。
2. 更新 QAEngine、运行器、CSV 后端、报告构建器及测试导入；公开 Python 接口需要兼容时仅保留薄包装。
3. 独立研究继续保留自己的任务 API 和存储，复用共同的检索/成果能力，不宣称获得会话级恢复资格。
4. MCP 保留 SQLite/CSV 实现和轻量安装边界，仅共享证据与报告中确实相同的逻辑，不强行依赖 Web 的完整运行环境。
5. 执行 `offline_pytest tests/test_research_agent.py tests/test_agent_tasks.py tests/test_report_builder.py tests/test_aika_core.py tests/test_aika_sqlite_backend.py tests/test_aika_mcp_tools.py tests/test_aika_skill_packaging.py`。

验收成果：

- 模块命名能区分任务执行与成果生成，报告逻辑有清晰共享入口。
- Web、独立研究与 MCP 的交付能力保持，MCP 不因重构被迫连接 PostgreSQL 或模型。
- 公开入口与样例包相关验证通过，临时兼容包装用途明确。

## p15：提取前端会话、订阅和研究操作逻辑

状态：2026-12-06 已完成，模式：Standard。新增 `web/src/hooks/useResearchWorkspace.ts` 集中会话加载/切换、订阅、显式继续、成果选择与追问；`researchEvents.ts` 合并逻辑不变。`web-check` 通过，隔离 Vite + Chrome 的 e2e 11 passed（含新增会话切换只读用例），默认 check 599 passed/1 skipped（真实 PG）320.64s。详见原计划 p15 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，从 `web/src/App.tsx` 提取会话加载/切换、任务事件订阅、显式恢复、成果选择和追问相关 hook。
2. 保留 `request_id`、任务 ID、事件序号及快照版本的处理，将事件合并继续集中到 `researchEvents.ts`。
3. 梳理 effect 清理与竞态：切换会话取消旧订阅，迟到响应不能覆盖新会话；刷新只读已有任务，不自动提交研究。
4. 保留 terminal 任务状态与 `final` 流结束事件的区别，不因终态事件提前丢掉最终结果。
5. 执行 `./docs/project-tracking/init.sh web-check`，按既有 `e2e` 要求启动隔离本地服务后验证刷新、切换、断线重放、继续和同请求重试。

验收成果：

- 会话与订阅逻辑从页面主体拆出，状态更新路径集中。
- 浏览器记录能证明刷新、切换与重放没有产生额外研究 POST；重复操作沿用原请求身份。
- lint/build 与相关交互验证通过，使用假模型/拦截 API 的范围明确。

## p16：拆分前端展示组件、样式与类型

状态：2026-12-06 已完成，模式：Standard。`App.tsx` 2267→277 行，展示组件迁入 `web/src/components/`，`styles.css` 按组件拆为 13 个有序样式文件且拼接字节一致；`web-check` 通过，隔离 Vite + Chrome e2e 11 passed（2 条既有 websockets 警告）。GraphExplorer >500kB chunk 警告保留。详见原计划 p16 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，沿用已有 `ResearchWorkspace`、`RoleWorkspace`、`Inspector` 等组件，提取聊天列表、消息、证据、核验和诊断展示。
2. 将只用于某一展示区的格式化和类型放回该区域，跨区域公共类型保持统一。
3. 按组件整理 `styles.css`，避免复制样式、出现同名覆盖或拆出只转发参数的空组件。
4. 保留图谱懒加载与现有库，不在这一步替换 UI 或状态管理技术栈。
5. 执行 `web-check` 和定向浏览器检查，覆盖桌面/移动端、面板开关、原文查看、引用定位和成果选择。

验收成果：

- App 主要组合页面与共享状态，具体展示和样式有明确归属。
- 主要页面交互与布局可用；图谱包体积告警按实际结果记录。
- 前端构建、静态检查和受影响浏览器场景通过。

## p17：按风险整理测试并合并真正重复的用例

状态：2026-12-06 已完成，模式：Standard。新增 `core/offline/fault/browser/eval` 标记与 `tests/conftest.py` 单一映射；1044 项全部有分类，未分类 0。实跑 core 347+1 skipped、offline 373、fault 90、eval 272、safety 14 均通过。740 个顶层测试无重名、无安全合并/删除项，legacy 拒绝/兼容用例保留。详见原计划 p17 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，将现有测试按快速核心、离线集成、进程故障、浏览器、真实服务和评测工具分类，优先增加清晰标记及命令说明。
2. 对每个清理候选写明所保护的行为和替代用例；替代覆盖不足时保留或改写原断言，不为减少数量降低保障。
3. 将只固定内部类形状、节点排列或旧阶段现状的探针改为稳定行为验证；有关冻结夹具、哈希及历史复现的材料继续保留。
4. 清除已退役 legacy 行为专属测试，保留同文件中的 LangGraph、数值、引用和预算保障；公共支持代码仍从 p4 的位置复用。
5. 保留 `conftest.py` 的数据库隔离、安全开关和显式恢复 fixture，不能全局启用恢复来绕过默认关闭测试。
6. 运行受影响类别及 `tests/test_database_test_safety.py`；用收集结果核对没有因 marker、路径或导入调整漏掉核心场景。

验收成果：

- 每个合并/删除的用例有明确理由与替代保障，核心风险仍可定位到可运行测试。
- 快速检查、故障检查和真实服务检查边界清楚，跳过原因真实可见。
- 测试安全策略保持，历史材料未删除或改写。

## p18：统一 Smoke 与默认检查、CI 入口

状态：2026-12-06 已完成，模式：Standard。`init.sh` 统一 smoke/eval-smoke/full-fault/category/check；check 在风险路径变更时自动追加完整 fault（CI 用 `AIKA_DIFF_BASE` 复用）。CI 改为 check+smoke，新增每周/手动 quality-diagnostics 运行 eval-smoke 与 eval 质量门槛。smoke、eval-smoke、category core、eval gate 通过；check 599 passed+1 skipped（304.15s）后风险检测触发 fault 90 passed（182.52s），web lint/build 通过。详见原计划 p18 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，统一 `.github/workflows/ci.yml` 与 `docs/project-tracking/init.sh` 对 demo、QA、Agent smoke 的实现和离线环境隔离。
2. 日常保留一条轻量主链路 smoke；将小样本 QA/Agent 质量诊断从普通提交流程移到按需或定期入口，保留原诊断命令的可用性。
3. `check` 继续包含核心业务与必要故障保障；较广进程故障、浏览器按相关改动或显式入口运行。改动状态、预算、生命周期时强制选择相应完整故障类别。
4. 为每个移出默认流程的检查保留可执行入口与触发条件；统一 CI 和本地选择逻辑，避免两套列表继续漂移。
5. 区分诊断退出、回归门槛与质量验收，保留 `qa_quality_exit` 对缺失、空结果及不一致报告的拒绝行为。
6. 实际运行调整后的 `check`、保留的轻量 smoke 和相关评测门槛测试，对比 p1 同环境记录；需要验收完整诊断入口时单独运行一次，避免重复执行。

验收成果：

- smoke 参数只维护一处，默认流水线不重复执行同一类诊断。
- 默认检查与扩展检查各有明确入口和适用条件，核心保障没有消失。
- 有真实耗时和结果记录，退出成功不会被描述为研究质量全通过。

## p19：整理开发脚本、依赖与包安装边界

状态：2026-12-06 已完成，模式：Standard。新增 `scripts/README.md` 分组索引；仅给 `migrate_postgres.py` 补安全 `--help`。README 明确轻量 MCP/完整 Web/开发/PDF 安装边界；optional dev 与 dependency-group dev 保留双入口并由测试锁定同步，依赖版本与 `uv.lock` 未变。指定五文件 57 passed；脚本/CLI help 通过；临时目录实际构建 0.1.4 wheel/sdist 并校验入口、extras、示例包与 bundled skill。详见原计划 p19 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，为 `scripts/` 的数据准备、索引、评测、阶段验收工具整理入口说明；只移动有必要归类的文件，并更新调用者。
2. 核对 `pyproject.toml` 的 `full`、可选 `dev` 与 dependency group 中的重复声明，先明确各安装方式的兼容承诺，再集中可复用声明。
3. 使用锁定版本约束，核对锁文件变化；不顺便升级整个依赖栈。需要下载依赖时遵循当前环境与网络限制。
4. 在临时环境/目录验证轻量 MCP、完整 Web 与开发安装需要的入口；构建产物写到新目录，不覆盖已有发布包。
5. 执行 `offline_pytest tests/test_aika_mcp_install.py tests/test_aika_skill.py tests/test_aika_skill_packaging.py tests/test_knowledge_pack.py tests/test_prepare_stage1_data.py`，并检查迁移脚本的导入与帮助入口。

验收成果：

- 开发脚本用途和执行入口可查，评测工具不进入普通服务启动依赖。
- 轻量包、完整服务与开发环境的依赖边界明确，既有支持的安装方式仍可用。
- 构建与打包相关检查有实际结果，未覆盖旧包和历史实验材料。

## p20：完成跨模块验证、回滚及授权后的真实集成

状态：2026-12-06 离线部分完成，模式：Strict（真实模型/数据库未授权，未执行）。最终 check 599 passed+1 skipped（358.39s）后风险触发 fault 90 passed（201.86s），web lint/build 通过；全量离线 1033 passed、12 skipped（335.79s）；e2e 11 passed；备份恢复 2 passed；恢复定向 61 passed。独立审查无阻断，S1/S2 should-fix 与真实集成列为未完成项。详见原计划 p20 实施记录及当前交接。

操作细节：

1. 核对 p1～p19 的未完成项。运行最终 `init.sh check`；本次累计涉及多个入口和核心执行，安排一次完整离线 pytest，前端执行 `web-check` 和相关显式 `e2e`。
2. 对运行器、预算、服务策略和生命周期相关改动进行最终独立审查，范围聚焦已修改的核心风险，避免重复审查纯搬迁细节。
3. 在临时会话目录执行中断/继续、查询复用、完整草稿恢复、来源失效和重复请求，核对调用计数、账本、对象哈希和最终状态。
4. 再次核对隔离全目录备份/恢复可用性，确认回退代码与会话格式兼容；原目录和备份不接受回放写入。
5. 对真实模型、embedding、数据库及浏览器完整链路列出本次受影响的最小场景，冻结资料、配置、上限和评分口径。另获模型额度及专用数据库操作授权后才执行，不继承历史预算授权。
6. 真实集成覆盖正常研究、选定后端故障、模型中断和显式恢复、原文引用回查、同会话成果追问；记录失败、unknown、warn/partial 和未覆盖范围，不把离线结果代替真实服务结果。
7. 若真实集成尚未授权或未完成，先形成明确的离线交付结论，并继续 p21 文档收尾；整体真实链路状态保持“待验证”。

验收成果：

- 有跨模块离线与浏览器检查的实际结果，关键故障和数据保持性通过相应验证。
- Strict 改动的审查和回滚问题已处理，不能处理的内容明确留作未完成项。
- 已运行的真实场景与未运行的场景分开记录；没有依据缺失的“全通过”结论。

## p21：更新文档、交接与最终重构结果

状态：2026-12-06 已完成，模式：Standard。README/ARCHITECTURE/QUALITY/DECISIONS/HANDOFF/PROGRESS 与操作步骤同步；真实集成保持待授权，S1/S2 保留为后续核心修复项。详见原计划 p21 实施记录及当前交接。

操作细节：

1. 使用 Standard 模式，更新 README 的启动方式、运行配置、后端选择、演示限制与默认检查说明。
2. 更新 ARCHITECTURE 的模块边界和调用路径，QUALITY 的测试分层与真实验收边界；已实施的长期选择写入 DECISIONS。
3. 在本操作文档或原计划中逐项记录已完成、未完成及延期项，区分结构重构、行为调整、真实集成与质量问题。
4. 更新 HANDOFF 的下一步；PROGRESS 记录实际里程碑，features.json 仅在功能状态确实变化时调整，不把目录整理标成新业务能力。
5. 核对相对链接、配置示例、测试命令和遗留符号引用，执行 `git diff --check`，自检删除和迁移范围。
6. 报告主要变化、验证结果、实际耗时变化和保留的风险；用户已有改动、历史产物和数据继续保留。提交、推送和发布只在有相应授权时执行。

验收成果：

- 代码现状、启动说明、验证命令与交接一致，后续接手者可直接定位入口和未完成事项。
- 明确实际退役的路径、保留的能力和真实集成覆盖范围。
- 重构结果可审查、可回退，未以删除行数或测试数量替代业务与数据验证。
