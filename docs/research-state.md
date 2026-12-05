# P2：会话研究共同状态

日期：2026-12-02。以下 P2 章节保留当时合同；当前版本与图恢复以文末 P7～P10 章节为准。P2 当时仅提供状态合同与会话存储接点。代码在 [research_state.py](../aika/research_state.py)，定向验证在 [test_research_state.py](../tests/test_research_state.py)。独立 ResearchAgent/AgentTask 的 JSONL 状态不参与本合同。

## 数据合同

`turn.research` 为可选 JSON 对象。Pydantic 严格校验类型、禁止未知字段、禁止 NaN/Infinity；JSON 往返不包含工具、客户端、回调、锁或线程。未知日期用 `null`，不填推测日期。

| 部分 | 当前字段与约束 |
| --- | --- |
| 身份 | `schema_version=1`、`runner_version=1`，均为整数；conversation/task/workspace/attempt ID 与非负 revision；初始 workspace_id=task_id。会话 turn 的 task_id/question/status 必须与 research 一致。 |
| 目标与配置 | original_question、research_goal、companies、dimensions、cutoff_date、selected_role、model_id、effective_config 和 SHA-256 config_fingerprint。工厂按公开配置白名单脱敏，直接加载拒绝未知配置键、嵌套对象、凭据特征或 endpoint URL。执行过程禁止改变身份、目标、范围、配置与上限。 |
| 执行位置 | checkpoint_id、last_completed_node、next_node、round_index、assignment_receipts；按真实图边校验，review 明确保存 dispatch 或 summarize。位置改变必须更换 checkpoint_id；轮次不能回退。checkpoint_id 此时是状态标识，尚未关联图执行器的可重建快照。 |
| 计划 | `plan.plan_revision/items/change_log`。稳定条目 ID、目标、公司/维度、依赖、优先级、完成标准、状态、原因、执行次数与 result/evidence/gap_refs。校验重复 ID、缺依赖和环；未满足依赖不能运行/完成，等待必须有原因。完成要求标准满足并有可用成果。变更需一个新增日志 revision，已完成条目不能被重写。 |
| 工作区索引 | `manifest[artifact_id]` 包含内容哈希、type、plan_item_id、stage、来源 ID/版本/哈希/资料日期与派生成果依赖。所有计划、receipt、操作账本的成果引用须存在，引用类型须对应；索引依赖不能成环。已有成果标识与查询 receipt 不可改写。P2 只验证索引，不验证尚未实现的成果文件字节。 |
| 预算与操作 | budget.limits、累计 calls_reserved/calls_used、retrieval_rounds_started/retries_started、operations。账本与计数必须一致，上限不超支；remaining_calls 是 `max_calls-calls_reserved` 的派生属性，不作为可重置字段存储。失败/结果不明仍占预留。旧批次的操作不能被新批次结算；恢复不修改已有账本。 |
| 恢复可见性 | can_resume、reason_code、public_message、safe_next_action、last_error、attempts、resume_requests。失败需要结构化批次错误，历史尝试及最近错误保持一致。恢复请求记录参数及产生的 attempt，重复请求不追加批次或事件。 |

**轮次口径**：本合同 `budget.limits.max_retrieval_rounds` 是含首轮的总开始次数，round_index 从 0 开始；现有 TaskPlanner 的同名参数是补检上限。因此接入当前默认“首轮 0 + 补检 1/2/3”时，总预算应为 4，不能直接把旧值 3 当总次数。P2 尚未更改 TaskPlanner 或执行图。

## 状态与提交接口

顶层状态为 pending/running/interrupted/blocked/completed/failed；子任务状态为 pending/running/completed/failed/blocked。`ResearchState.initial` 创建 pending；普通提交只允许 pending → running 及 running 的完成/中断/受阻/失败，不允许从终态或中断态直接重开。

`completed` 必须引用可用 final_result，所属报告条目已完成、next_node 为空，且 turn.answer 为非空文本；若 result.answer 存在，必须与最终 answer 一致。完整覆盖为 outcome=complete；有可用报告但尚有缺口时为 outcome=partial，未覆盖条目保留 blocked 和 gap_refs。活动草稿允许与尚未更新的空 result.answer 并存。预算耗尽且无报告不能构造空白 completed，可保存为 blocked。

- `ConversationStore.begin_task` 接受带初始 research 的新 turn；不会从旧任务的事件或草稿补造状态。
- `commit_research(..., attempt_id, expected_revision)` 或带同样参数的 `update_task`，在会话锁内校验当前批次、revision 和合法后继状态；每次成功写入 revision 加一。所有新格式结果、delta、角色事件及失败提交都走这个边界。
- 新格式角色事件必须声明 stage，查询事件提供 assignment_id；持久化 step_id 由 attempt、stage、assignment（阶段事件使用 stage 占位）及原 step_id 组成。不同批次同名角色步骤互不去重；重复终态事件只抑制事件，不吞掉同次合法状态提交。
- `interrupt_task` 为关闭/启动扫描的受控管理入口：新格式 pending/running 转 interrupted，保存原执行分支、成果、预算与事件序号；旧格式仍为 failed 并提示重新提交。扫描幂等且不启动执行。
- `resume_research_state(..., request_id, expected_checkpoint_id, expected_revision)` 只实现显式状态转换及去重：新 attempt、running、递增 revision；目标、计划、成果、账本及执行位置保持一致。它**不创建 worker、不调用模型**，目前没有 HTTP resume 路由，也没有接入现有运行器。

新旧运行器没有混用：当前正常消息提交仍未自动创建 research，因此默认线程执行路径继续沿用旧规则。后续阶段接入执行器时，必须把新批次和 revision 带到真实提交边界，并为状态转换后的 worker 启动失败补齐处理。

## 读取、兼容与回滚

`inspect_research` / `ConversationStore.research_view` 只检查，不修复、不执行。旧 turn 无 research 时返回 can_resume=false、legacy_no_checkpoint；不添加假研究状态。更高或未支持的 schema/runner、缺引用/损坏状态、传入的当前配置指纹不匹配分别返回 schema_incompatible、runner_incompatible、checkpoint_corrupt、config_incompatible。原始未知状态不被默认为 pending。

`ConversationStore(..., research_config_fingerprint=...)` 由后续执行接入方传入可信的当前有效配置指纹；省略时仅做格式与冻结配置自身哈希校验，不宣称验证了某个外部引擎配置。当前默认运行器尚未绑定此指纹。恢复可见性此时表示状态合同的许可，不表示实际服务已支持恢复 worker。

GET 会话及 JSON 导出在 turn 上增加派生 `recovery` 信息，Markdown 展示同一配置口径。research 原字段保留；派生 view 不写回文件。legacy 的 read_only 表示没有可继续的研究状态，原有标题/置顶等会话管理仍可用。含不兼容或损坏 research 的整份会话禁止写入、重命名、置顶和删除，启动扫描跳过，避免改写原文件；其他会话继续可用。

P2 无数据库迁移、不改已有文件格式。定向测试在临时目录备份整个会话目录；原目录扫描后仅新目录恢复备份，核对备份字节与预算，原目录的新结果未被覆盖。后续代码回退前同样先备份；将新格式目录隔离为只读，不交给缺乏这些校验的旧 writer。不得直接用旧备份覆盖新增成果。此演练不是 kill/restart 服务或图检查点接续验收。

## 验证范围

本轮新增 39 项状态/集成用例，涵盖 JSON 往返、非法类型/状态、分支、引用、环、完成标准、预算/账本、历史错误、并发 revision、双击恢复去重、旧批次迟到、角色事件去重、活动草稿、空白/错误报告、版本/配置只读、GET/导出无执行副作用和隔离目录恢复。已纳入 `init.sh check`。

Strict 独立只读审查已完成，审查者复核修复后未发现剩余阻断问题，独立运行状态/存储/API 用例为 50 passed。主执行定向回归及默认门槛结果见 [当前交接](project-tracking/HANDOFF.md)。没有运行真实数据库、embedding、LLM 或浏览器，没有做图执行恢复验收。

## P3：成果字节与原子检查点（2026-12-02）

P3 在上述 P2 合同上增加存储保证，覆盖 P2 中“仅验证索引”的限制；不新增状态版本、恢复数据库或可独立编辑的计划文件。默认消息入口仍创建旧格式任务。检查点编码只包含严格 ResearchState；LangGraph 节点 DTO、执行适配器与恢复 worker 由 P7 后续接入。

### 对象与提交

对象存于 `<conversation_dir>/workspaces/<conversation_id>/<task_id>/objects/<sha256>.json`。UTF-8 JSON 使用稳定键序和固定分隔符，哈希基于实际字节；拒绝重复键、非有限数、非 JSON 类型、非法 ID/哈希和符号链接路径。受信任配置指定根目录，调用者不能传文件路径。

先写唯一 `.tmp`、flush/fsync、回读比对，再原子替换对象并同步目录；随后在会话锁内校验全部引用，完整写入并原子替换会话 JSON、同步目录。新建目录逐级同步父目录，重试已存在目录也重新确认其目录项。Windows 无 Python 目录同步支持；其他平台只忽略明确不支持目录 fsync 的错误，实际 I/O 错误继续上抛。替换后同步失败返回 `CommitUncertainError`：文件可能已提交，必须重新读取核对；调用方不得继续执行下一节点或自行重跑外部调用。

权威计划、执行位置、manifest、receipt 和操作账本仍仅在 `turn.research`；事件沿用同一 turn 的 `events`，与状态一起替换。成果已保存而会话未提交时只留下未引用对象。`.tmp` 不参与读取/恢复，未引用对象不自动清理。所有已引用对象（包括 available=false 的索引）都保留字节并校验；坏 JSON、哈希错误、缺对象分别返回 `object_invalid_json/object_hash_mismatch/object_missing`，不跳过成果或猜测旧阶段。

### 存储接口

- `commit_research_transition(cid, tid, *, expected_revision, attempt_id, updates, events)`：严格 CAS；成功返回持久化 turn，revision 增加一次，同批事件使用该 revision，seq 连续递增。旧 attempt、非活动状态或 revision 不匹配均拒绝。
- `ResearchUpdates`：`research` 仅允许执行字段增量；`manifest_additions/receipt_additions` 只能新增；`operation_additions/operation_settlements` 管理账本；`turn` 仅允许 answer/result/error。身份、配置、预算上限及累计值不能直接 patch，累计值由合并后的完整账本推导。
- 阶段提交必须带 `base_checkpoint_id` 和 `base_plan_revision`，只完成当前 next_node，并创建新 checkpoint_id；计划变动需原 plan_revision。`merge_research_transition` 最多重试 8 次本地 revision 冲突，保留原增量和阶段/计划条件，不接受外部服务回调；阶段、计划或 attempt 已失效直接拒绝。
- `reserve_research_operation/settle_research_operation`：模型调用必须先单独提交 reserved 操作，成功后调用方才可在锁外调用模型；unknown/failed 不退还预占。重复 operation_id 不再预占；已结算或旧 attempt 的预占不能重新结算。
- `save_research_object`：在同一会话锁内校验活动 attempt 后发布对象，返回哈希。`save_research_receipt` 合并已保存对象的 manifest 与 receipt；同 attempt/round/assignment 唯一，已超时/失败/unknown 的查询不能用新 receipt_id 改成成功。receipt 只确认查询成果，不改计划完成状态。
- `read_research_artifact` 只按当前任务 manifest 读取可用条目，无 HTTP 成果路由；P9 再接来源在线校验与对外接口。底层 workspace writer 仅供受控内部使用，运行任务必须经 Store 入口协调生命周期。

旧 `commit_research/update_task` 转接统一增量提交入口；完整 P2 snapshot 仍严格检查原 revision，不能自动重放旧快照覆盖新账本。恢复状态转换和逐会话启动扫描也使用相同会话锁。会话文件名别名共享真实文件锁；工作区删除使用文件内的 canonical conversation ID。

新完成角色事件须有对应阶段检查点，查询完成须有同 attempt/round/assignment 的成功 receipt；task 事件状态须与候选状态一致。重复终态角色事件只抑制事件，不能吞掉同次合法状态更新。提交返回前不执行后续节点；SSE 仍只读取保存的事件，没有额外直接发送通道。

### 读取与删除

Store 的 recovery view、API GET 和导出增加文件字节完整性检查，保留原始状态，不把损坏解释成可恢复。半写会话 JSON 返回读取错误；深层损坏也被隔离。启动扫描不执行外部服务，损坏/不兼容会话保持只读；扫描读写失败在脱敏日志及实例的 `recovery_diagnostics` 中可见，其他会话继续扫描。该诊断仅为本地观察信息，不是第二份进度存储。

运行中仍禁止删除。显式删除先在原会话 JSON 写入 `deletion={state, reason_code, public_message}`，关闭普通写入与继续；再清理整个 canonical 会话工作区及该会话生成的根目录 `.tmp`，最后删除正式 JSON。清理/删除失败保留 pending/failed 标记并返回错误；列表、读取和导出可看到未完成删除，再次 DELETE 继续清理。重试允许处理已部分缺失的对象，启动不自动删除。工作区已清理但 JSON 删除失败，也保留标记供重试。未知/损坏状态仍按原只读保护处理，不借普通删除绕过校验。

代码回退前备份整个会话目录（含 workspaces）；恢复到另一个目录核对引用、哈希与预算，不用旧备份覆盖新增成果。关闭后续恢复执行功能时仍保留本读取器与工作区。P3 测试仅在临时夹具演练删除。

### 验证边界

新增存储回归包含真实子进程 SIGKILL：对象临时文件、对象发布后、会话替换前后、提交后发送前及发送后；核对旧/新完整状态、成果哈希和保存事件。另有磁盘满、临时文件校验失败、替换/目录同步失败、并发 receipt/预占与阶段合并、旧 attempt/重复/超时回调、删除残留和隔离备份恢复。已接入默认 check。它证明本地存储机制，不等于完整图执行恢复、真实服务重启接续、浏览器或外部模型/数据库验收。

## P4：持续计划的兼容扩展（2026-12-02）

详见 [持续研究计划](research-plan.md)。v1 读取器新增有默认值的 PlanItem/PlanChange/ResearchPlan 字段，旧状态可读，不自动重写历史文件；老版本的严格读取器遇到新字段仍拒绝写入，代码回退应保留兼容读取器。plan ID 与路径 ID 分开；receipt 新增 plan_item_ids 多关联，原单 owner 字段保留。阶段与 ledger/attempt 提交语义不变。

新的公司/补检项需完整覆盖全部请求单元；只有 comparison 可声明 results_with_gaps，在每个依赖有 available 结果及明确缺口时产生 partial。冻结原覆盖定义、上限、依赖和完成标准，新增只能是父单元静态定义一致的 supplement；completed 项仍不可改写。P4 默认运行期诊断不等于本权威状态，也没有新增自动恢复。

## P5：默认会话接入及证据上下文（2026-12-03）

`TaskResearchRuntime` 接通默认 LangGraph 普通会话，复用既有状态、成果原子提交和操作预占/结算。旧任务不自动升级；legacy、固定 workflow 和独立研究入口继续使用原路径。新增状态字段均带兼容默认值：`citation_registry`、`import_provenance`，以及 manifest 的 `evidence_uid/purpose/origin_task_id/origin_artifact_id/original_object_hash`。首次 plan 提交可绑定公司/时期，后续 scope、目标与配置仍冻结；P5 不生成图恢复 DTO，重启或关闭后的任务不可继续执行，可选择已保存成果另建任务。

证据登记需与 manifest 同次提交，重新计算 UID，并检查原文对象存在。工作区保存不可变原文与来源索引，未知来源日期为 unknown。定向读取只验证目标及依赖，写入和恢复检查仍验证整个工作区；按 UID 读原文同样先检查来源。摘要为抽取式结构化笔记，保存 statement/evidence_refs/source_dependencies/as_of_date/status、未解决项和核验结果；派生摘要与推理输出不会登记为原始证据。

默认模型调用经统一上下文和最终信封检查。P0 未配置时采用显式应用上限 32768、输出预留至少 4096、开销 1024、余量 2048；可配置 `QA_RESEARCH_CONTEXT_WINDOW/QA_RESEARCH_OUTPUT_RESERVE/QA_RESEARCH_CONTEXT_OVERHEAD/QA_RESEARCH_CONTEXT_MARGIN`，这不是对未知模型窗口或精确 token 数的承诺。模型匹配的 `ModelTokenCounter` 可注入，不匹配或不可用时 estimated。日志记录读取对象、缩减和计数口径，不记录原文；超限保留 gap 与 context_budget_exhausted，数据服务不可用保留 source_unavailable，不重试模型绕过限制。

消息请求可同时传 `source_task_id` 和非空 `artifact_ids`，只读加载当前会话内非运行父任务的所选成果及必要依赖，复制到新工作区并记录原引用与本地引用映射。导入笔记先视为未核，继承原资料适用范围再核验；不把父任务 E1 当成子任务 E1，不自动读取全部历史报告。来源被删除时整条派生输出隐藏，版本更新则保留旧版本与时间并标注过期。

`QA_RESEARCH_WORKSPACE_ENABLED=false` 可停止新工作区创建；已有新格式状态、导出和对象仍保留。回滚应先完整备份会话目录，恢复到另一个隔离目录并校验哈希、注册表与账本，不能覆盖新的用户成果。真实验收、失败记录和当前限制见 [HANDOFF](project-tracking/HANDOFF.md)。


## P6：持久化预算与操作去重（2026-12-03）

新任务使用 schema_version=2（runner_version 仍为 1）。v1 仅提供内存读取投影用于原成果读取/选择，不改写旧文件，不授予执行恢复权限；未知版本仍拒绝。完整图继续、恢复 worker 和 HTTP resume 留给 P7/P8/P9，P5 默认任务的中断仍不开放执行按钮。

`CentralLLMBudget` 通过 `DurableOperationAdapter` 在实际模型方法调用前单独提交预占。冻结 max_calls、reserved_final_calls、总检索轮次和重试上限；恢复从累计账本重建，不采用构造器传入的新默认值。普通角色保留两次，summarizer 保留一次，answer 可使用余额；存储原子合并同时校验总额及角色预留，多个适配器不能突破限制。摘要、规划、改写、生成及核验均使用此入口；默认研究客户端关闭内部自动重发。

操作键为规范 JSON `[task_id, owner_id, node, round_index, input_hash, operation_kind]` 的 SHA-256；owner 使用 assignment 或计划项。实际调用 ID 为 `<key>.r<retry_index>`，attempt 仅用于提交隔离。操作状态为 prepared/succeeded/failed/unknown；请求结果先落不可变 operation_output，再原子提交状态和引用。calls_reserved 累计且永不退还；calls_used 表示输出已提交的调用次数，不是 token。未结束的 prepared 在关闭 attempt 时转 unknown，usage/cost 缺失保留 null/未知。

每个未完成只读/模型操作最多重试一次，重试重新登记调用/次数；新任务累计重试上限为 max_calls + max_retrieval_rounds × max_workers。检索轮开始先记账，同轮恢复复用该记录；每路查询在返回时单独提交 typed DTO、receipt 和来源依赖。合法成功 receipt 才能复用，空结果为 no_results，网络错误为 transient_error；超时后拒绝迟到模型请求及成果。模型流须有明确完成标志才提交完整输出。草稿生成以独立操作提交完整 DTO；半草稿重新生成先替换 generation_id 并清空可见文本，新请求重新预占。最终本地 publish 以任务终态和唯一 report_artifact_id 去重，已完成重复调用只读现有成果。

管理命令使用 turn.management_ledger，研究图不会调用收录/重处理。正常授权入口写前登记；核对仅执行 get/内容哈希查询。ready 必须与期望版本相符；processing 只跟踪；failed 给出原 ID 的显式重处理步骤。只有内容哈希的候选不能证明用户意图、元数据或版本一致，结果不明保持 blocked/operation_outcome_unknown；删除等副作用不重放。

P6 失败分类统一为 budget_exhausted/source_unavailable/source_deleted/transient_error/operation_outcome_unknown/checkpoint_invalid/config_incompatible。上下文与核验的具体诊断保留在成果/诊断中；生命周期状态不作为错误类别。错误保存次数与安全下一步，公开消息不含内部异常正文、凭据或完整响应。


## P7：应用层图检查点与内部同步恢复（2026-12-03）

新任务 schema_version=3、runner_version=2，graph DTO codec_version=1。schema v1/v2 的已知旧结构只做内存读取投影，文件与旧预算保持不变，不补造图快照或授予执行恢复权限。新默认研究任务在 begin_task 前保存 graph_checkpoint_ref 和初始输入；任务层一直传递同一 research_runtime，QAEngine/QAAgent 有上下文时拒绝 workflow/legacy 回退。

### 权威与 DTO

会话 JSON 仍是计划、累计预算、manifest、E 注册表及执行位置的唯一权威。graph_checkpoint_ref 指向私有 graph_checkpoint 对象。根 DTO 记录检查点身份、配置指纹、last_completed_node/next_node/round_index 及明确的数据字段；检索状态、查询结果、候选、证据、最终 result 和导入 bundle 分成不可变对象，以所属 manifest、依赖范围与内容哈希校验后解引用，再按封闭 codec 解码。私有图对象不能公开读取或选作用户成果。

逐类 codec 包含 QuestionPlan、AgentTaskPlan/AgentBudget/AgentSubtask、AgentRetrievalState、assignments/results、候选/证据、review/coverage/gaps、trace、HyDE/Cypher 及检索 DTO，校验缺失/多余字段、类型、负计数及非有限值；无 pickle、动态导入或 str(object) 降级。锁、客户端、coordinator、工具、回调、线程、ResearchPlanSession 和 perf_counter 绝对值不落盘。恢复按当前权威状态重建 session/artifacts/客户端/工具，并接回保存的运行期来源映射、上下文诊断与协调器历史；计时只从已提交累计毫秒接续，停机不计入执行耗时。

| next_node | 必须保留的数据（均累计继承前序必要字段） |
| --- | --- |
| plan | 原问题、冻结配置、必要历史、显式导入成果快照 |
| dispatch | 改写问题、QuestionPlan/AgentTaskPlan、规划来源、历史摘要、HyDE/Cypher、trace |
| query_wave | 当轮 assignments/轮次/稳定输入及计划关联，未完成集合从当前 receipts 推导 |
| graphrag_join | 当轮结果与 receipt、前序检索状态、候选及工具记录 |
| review | 合并检索状态、候选、实际当轮查询/超时诊断 |
| summarize | review/coverage、冲突、planned_assignments、实际分支和候选 |
| generate_answer | 最终原文/证据卡、摘要元数据、覆盖缺口、稳定引用 |
| verify_answer | 完整草稿、generation_id、生成诊断、answer_call 与核验依赖 |
| publish | 核验后的完整 result、最终回答与报告引用、outcome |

### 提交与接续

START 使用经过校验的 next_node 路由；初始为 plan，verify_answer→publish→END。节点输出先写不可变对象，再原子提交 DTO 引用、执行位置、阶段计划 revision、导入 provenance 和完成事件。阶段内多次计划变更归并为一个有日志的 revision，不能覆盖期间新增预算预占或查询 receipt；写入失败不前进。查询逐路 receipt 已提交则在调度前复用，不启动成功查询线程或补造角色事件。查询合并按稳定 assignment ID 排序。

publish 是唯一研究终态提交点：最终报告引用、turn.result/answer、outcome、attempt 终态和完成事件一起提交，图外不再修改已发布结果。已提交草稿从 verify_answer 开始，已提交核验从 publish 开始；已 completed 再次调用仅返回脱敏的保存结果。节点、回调、流式队列和 delta 缓冲都检查 attempt，旧异常不得更新新批次。

ConversationTaskRuntime.execute_research_checkpoint 是内部同步入口；它校验 expected_checkpoint_id/revision、配置/模型/tokenizer/版本/哈希/来源后通过 Store 新建 attempt，再执行图。新 attempt 建立后若来源恢复对象提交失败，内部关闭该批次并保留原检查点，不能遗留无执行器的 running。此接口不创建 worker、不提供 HTTP；服务生命周期、请求协议和 Web 继续入口仍属 P8～P10。

### 来源失效

invalidated_artifacts 为只追加的失效索引。专用 source_invalidation 转换只允许有来源或依赖依据的成果失效，并保持预算、receipts、轮次、引用编号和执行历史；仅受影响计划项及依赖比较项可撤销完成，必须写缺口和变更日志。原成果字节/manifest 身份不改写，普通提交不能借此重写完成项。

默认策略是过滤已删除/过期内容、重算覆盖后生成受限报告，不自动增加替代查询或收录。缺乏可核验证据时保存失效状态与缺口并 blocked，不发布报告；服务 unavailable 保留完成历史并阻止本次恢复，不误判删除。完整草稿后若证据失效则不再复用失效草稿。全部结果继续受 P6 原预算与一次重试限制；检查点损坏/配置不兼容分别给 checkpoint_invalid/config_incompatible 和安全下一步。

P7 验证采用离线假服务、实际 StateGraph 和独立子进程 SIGKILL/重启；不等于真实模型/数据库集成或 HTTP/Web 恢复验收。


## P8：服务恢复生命周期（2026-12-04）

- 启动仅本地扫描：校验结构、对象哈希和闭合图 DTO，关闭遗留有效 attempt，保留检查点/成果/账本及旧失败。初始 DTO 可从 plan 继续；无执行检查点的旧记录不授予服务恢复权限。内部 P2 状态转换方法不等于执行能力。来源在线状态留到显式继续时核验。
- 损坏文件/未知版本不改写；单个损坏任务不阻断其他可读任务的扫描。无法保存时记录脱敏诊断。损坏 ACTIVE 的公开投影是 interrupted，并保留 stored_status/effective_status，SSE/等待可结束；不伪造其磁盘已成功中断。
- POST `/api/conversations/{cid}/tasks/{tid}/resume` 必填 request_id、expected_checkpoint_id、expected_revision。新 worker 启动成功 202；同请求重放、并发同基线复用和 completed 返回 200；参数冲突/旧版本/同会话另一活动任务 409，带可刷新的 current；不存在 404；请求类型/ID 错误 422；服务/启动或预检失败 503。只返回执行标识和恢复提示，不返回成果正文。
- turn.resume_operations 为只追加、严格类型校验的请求决策审计，保存完整参数、attempt 关联、started/reused/failed 及可选 failure。允许 started→failed 的同参同 attempt 追加记录，禁止变更绑定；旧成功请求兼容读取 ResearchState.resume_requests。重复请求始终返回原 attempt 的当前状态和任务的当前状态，即使任务之后又创建过 attempt。已失败请求须用新 ID 重试。
- 预检失败不创建 attempt；保存 failure_stage/reason_code/public_message/safe_next_action，不擦除 ResearchState.last_error 或历史 attempts。线程启动失败立即关闭新 attempt，保留领取前检查点和预算。存储无法完成补偿时返回 persisted=false，关闭该会话执行准入并提供重启扫描步骤。损坏只读文件的诊断明确未持久化。
- 本地预算检查允许 publish 在剩余模型次数为零时继续。配置不兼容需恢复原配置或另建；预算不足保留成果/缺口；来源不可用检查服务；管理操作不明核对原 ID/版本，不能建议重放写入；检查点损坏保留文件、导出可读成果后另建。
- 关闭先停止准入与后续调用，原子保存最近已提交检查点对应的 interrupted；未结算调用保留 unknown。会话/图流/查询池/资料处理和恢复预检受管，等待退出后释放客户端，不依赖 daemon。无法终止阻塞的外部调用时，等待其既有超时；强制终止由下次扫描处理。不得声称保存了半个节点或未返回响应。

HTTP/进程测试使用假模型、假检索与本地 ASGI；SIGTERM/SIGKILL 是真实子进程信号。完整事件协议、Web 继续按钮和真实模型/数据库/浏览器恢复仍未验收。


## P9/P10：公开协议与 Web 工作区（2026-12-04）

`research_protocol.py` 只负责公开投影和提交事件索引，不是第二份研究状态。会话 JSON、P7 DTO 与不可变成果继续作为唯一权威；新协议不迁移旧 schema。

| 接口 | 合同 |
| --- | --- |
| `GET /api/conversations/{cid}/tasks/{tid}/research` | 同一次会话锁内捕获进度、恢复元数据与 last_seq；返回公开计划、manifest、引用、有效预算、当前可见回答/generation_id、恢复和导入记录，不读取全部成果正文到响应 |
| `GET /api/conversations/{cid}/tasks/{tid}/artifacts/{artifact_id}` | 仅通过当前任务 manifest 读取公开业务成果；检查来源/依赖闭包与对象哈希；图 DTO 与 operation_output 不可公开访问 |
| `GET /api/conversations/{cid}/tasks/{tid}/events?after_seq=N` | 只重放已保存事件及订阅后续提交；不启动 worker、不提交问题、不推进检查点 |
| `POST /api/conversations/{cid}/tasks/{tid}/resume` | 沿用 P8 的 request_id/expected_checkpoint_id/expected_revision；新 attempt 返回 202，去重或已完成返回 200；响应增加公开 snapshot，保留原请求关联的 attempt_id |

公开错误：404 表示任务/成果不存在、越界、私有成果或来源已删除；409 表示版本冲突、来源版本过期或对象完整性冲突；422 表示非法请求及超出保存范围的事件游标；503 表示来源/执行服务暂不可用。409/恢复 503 含安全原因及当前 snapshot；存储补偿失败保留 persisted=false。未知/损坏版本仅暴露可读恢复元数据，不公开原始内部状态供“排查”。

每次研究 revision 的原子提交追加 research_state；计划和公开 manifest/引用变化追加 plan_updated/workspace_updated，业务载荷使用索引/增量。事件含 task_id、attempt_id、revision、base_revision、seq；seq 按任务最大已保存序号递增，跨 attempt 不重置。初始 revision=0 由快照表达。draft_replaced 声明新的 generation_id，之后的 delta 只能进入对应草稿。role_event 仍来自真实执行，独立于 thinking。

客户端先应用原子 snapshot，再从 last_seq 之后订阅。按 task_id+seq 去重，同 revision 的多个事件均可应用；缺少 revision 或不连续时重新获取快照，持久事件作为重放缓冲。旧版 revision=null 路径继续兼容。interrupted/blocked/failed/completed 都发送 research_snapshot 和兼容 final 后结束订阅；final 仅代表本次流结束。订阅保持到 final，不能在 terminal task 通知到达时提前取消；旧快照/旧 final 不覆盖更新状态。

公开会话、SSE、快照与导出共用脱敏投影。来源检查只读检索存储，不初始化 KnowledgeBase.recover。来源不可核验时隐藏未核验正文，保留恢复元数据；每个成果按依赖闭包分别判定可用性，历史已撤销来源不禁用独立有效成果，也不永久隐藏仅用有效证据重新生成的报告。读取不把来源失效投影写回执行进度；真正撤销完成状态仍走 P7 的显式转换。在线有效性反映读取时检查，不构成跨资料数据库与文件存储的事务。

Web 每轮展示计划摘要、状态与继续入口；详情侧栏“投研”显示完整计划、成果及恢复记录，点击成果/引用才读取正文。时间未知明确显示未知。继续请求等待时禁用按钮，网络结果不明时保留原 request_id（内存及可用的 sessionStorage）；刷新/切换只读取与订阅。旧任务重新提交创建新任务。选中成果附到输入框，提交 source_task_id + 非空 artifact_ids；只允许同会话非运行父任务、公开可读成果，创建前保存导入选择，执行中再核验来源。

验证入口：`tests/test_research_protocol.py`；浏览器 `tests/test_research_browser.py` 与 `tests/test_workspace_browser.py`。浏览器包含拦截 API 的交互测试及真实本地 HTTP + 假模型/检索器 + 实际 LangGraph 的继续测试，不代表真实外部模型/数据库验收。回滚应保留原目录与不可变对象，使用隔离副本；不删历史事件、不把新格式目录交给旧版本执行。


## P12 部署准入与回滚（2026-12-05）

`QA_RESEARCH_RESUME_ENABLED` 默认 false，独立于任务状态和配置指纹；只控制新恢复执行，环境配置经受控重启生效。公开 recovery 和 snapshot.can_resume 反映当前准入，关闭时提供 resume_disabled，原失败/不兼容原因保留；已受理请求和 completed 按原幂等规则返回。拒绝恢复不新增 attempt 或研究失败，错误响应不执行在线来源检查。普通读取、导出和 GET 事件重放保留原来源安全约束。

`CONVERSATION_DATA_DIR` 默认 data/conversations；回退前完整备份会话目录到新路径并核对哈希。新格式只由兼容版本读取/执行，旧执行器使用独立目录，禁止旧备份覆盖新增用户数据。当前离线机制已验证，真实集成待验收；配置、工具和操作见 [P12 交接](../plan/p0/p12真实验收与回滚交接.md)。
