# 覆盖与证据选用审计合同 v1（改进执行 p2 / p3）

`aika.research_selection_audit` 定义独立、严格、可执行的 `CoverageSelectionAudit`。
p2 交付纯合同、构造/校验函数及 synthetic 测试。p3 由 `aika.research_audit_store`
接入真实运行边界、版本化 note、正式依赖闭包及按需查询，详见文末。
审计不是答案事实通过凭证；p4 最终选证与 p5 发布合同的当前边界见文末。

## 构造与边界

1. `freeze_requirements(question_plan, task_plan, research_plan, cutoff=...)` 复用
   `requested_cells()`，核对研究计划没有删改要求，再冻结独立、不可变的要求快照。
   快照包含稳定 cell.key、所属计划项、公司、时期、维度、完成条件、输入 plan revision、
   cutoff、完整 QuestionPlan 摘要及总摘要。忽略动态 satisfied/evidence_refs，不修改原计划。
2. `rule_identity()` 记录显式规则/投影版本、判定和依赖模块的源码哈希、实际加载的公司
   词表摘要。包括数字判定依赖的别名规则，不仅记录 `supports_cell` 函数名。
   这是本地只读身份辅助函数；已有词表缓存不代表资料来源仍有效。缺少公司元数据时
   明确失败，不走原有自动创建元数据的路径。源码或词表变化都会改变规则身份。
3. `observe_support(id, candidate, cell_key, projection, question_plan=..., scope=..., stage=...)`
   调用原 `supports_cell()`，记录实际投影的输入摘要和判断。可以传已有输入对象哈希及
   JSON Pointer。`candidate` 必须来自调用方已有注册表；不调用 `evidence_uid()` 补造 UID。
4. `compare_support(before, after)` 比较相同证据身份、cell、冻结要求/cutoff及规则下的观察。
   相同输入结果矛盾会报错；投影变化则返回逐字段的前后摘要、必要短标量和结果差异。
5. `validate_audit(payload, expected_scope=..., known_candidates=...)` 对 JSON 字符串、字典
   或模型重新严格验证，同时比对调用方冻结要求、已有候选注册表及当前已知规则身份。
   通过返回新模型；非法数据抛出 Pydantic ValidationError 或 ValueError。

模型使用现有 StrictModel 的严格/禁止额外字段约定，嵌套集合使用 tuple 及冻结模型，
避免保留对调用方可变列表的引用。JSON 使用数组，通过 `model_validate_json()` 往返；
Python 直接构造使用 tuple，字典形式推荐统一交给 `validate_audit()`。可通过
`CoverageSelectionAudit.model_json_schema()` 获取 JSON Schema。

**信任边界**：结构/摘要校验不能证明某个哈希对象真的存在、UID真实归属、来源当前有效，
也不能证明模型答案为真。已有注册表、输入投影和核验对象由调用方提供；p3须以真实对象、
来源和正式依赖解析器核验，不能把一个格式正确的哈希当证明。合同不查询数据库、模型、
网络或工作区，不进行历史任务迁移。判定本身沿用既有实现；未知版本不猜测兼容。

## 六个集合及阶段身份

| 集合/部分 | 字段与含义 |
| --- | --- |
| 已保存候选 | `candidates` 是已观察的身份注册表；`saved_candidate_ids` 是已保存子集，成员必须有已有对象哈希 |
| 审核接受 | `review.accepted_ids`，不等于最终合格；还须排除拒绝/冲突并检查来源及实际支持 |
| 审核拒绝/冲突 | `review.rejected_ids` / `conflicts`；接受与拒绝互斥，冲突可引用已接受项但不得贡献合格支持 |
| 初选 | `initial_card_keys`，引用审计卡片注册表 |
| 补选后的最终卡片 | `final_card_keys`；`selection_steps` 连续记录前后卡片、已知原因及容量约束 |
| 实际请求材料 | `context` 为每张最终卡片记录 `original`、`verified_summary`、`identity_only` 或 `missing`，绑定同一实际请求摘要 |

`None` 表示阶段尚未观察，空 tuple/JSON数组表示已观察但为空，两者不互换。
审核 `source` 与 `degraded` 独立记录；规则回退可以接受材料，degraded本身不等于拒绝。
没有结构化理由时 `reason_for()` 返回 `unknown` 和空解释，不由模型补写理由。

`identity` 包含 conversation/task/attempt、**决策输入** revision、阶段和
`new_execution/synthetic/legacy` 来源。要求快照的 plan revision 与会话输入 revision分开；
未来保存审计导致的新 revision不能覆盖这两个输入身份。阶段名称不代表该阶段已完成。
legacy可以保留未知规则和未观察的审核/核验，不能据此冒称历史通过。

## 证据身份、覆盖与上下文

- `CandidateEvidence` 仅携带 candidate ID、已有 UID、对象哈希、原文摘要和来源状态。
  `passage_digest` 是原文字串的 canonical JSON SHA-256（`research_plan.digest(text)`），
  不等于对象字节的 content hash，也不等于现有 evidence_uid。
- `AuditCard.card_key` 是调用方提供的稳定审计局部卡片标识，不替代 UID。
  `primary_id` 必须绑定列表首项及实际主卡原文；其他 candidate_ids只是血缘。
  次候选不能借主卡身份贡献另一份原文的覆盖，多份联合支持必须分别记录真实材料和判断。
- 观察优先以已有UID识别同一证据，否则使用对象/原文摘要，最后才是调用方作用域内的候选ID兜底；
  同UID不同candidate ID仍须进行一致性检查，不同UID的同名c1不混淆。
  逐 cell 判断，而不以“公司有卡”替代风险、年度、数值或其他维度。
- 仅保存白名单字段的存在性、摘要和长度，保留少量公司/时期等短标量。
  原文、来源标题及 section正文不复制进审计；完整 prompt 不在合同中。
  输入对象哈希、可选 JSON Pointer及前后字段摘要用于追溯投影差异；引用未知就明确缺失，
  不虚构已可还原的输入。解释文本上限500字符，不用于夹带完整上下文。
- `selection_verification` 必须逐项交代全部冻结 cell。supported须引用实际最终主卡的原文
  判断、审核接受且无冲突/拒绝、来源有效；仅定位字段、保存成功或其他 ID 不能代替支持。
- `context` 的原文支持必须与实际主卡原文摘要匹配。经核验摘要另有摘要对象与支持核验对象
  引用，并逐 cell 判断实际摘要；摘要可保留某些支持、丢失另一些，不能因有引用就认为全覆盖。
- `answer_verification` 与选证覆盖分开。pass须有独立核验结果引用、claims_supported为真、
  全部要求已回答、选证及实际可用上下文覆盖全部 cell，且没有仍开放的 gap。
  这是合同交叉检查，不执行或替代实际答案核验；未发生的核验为 None，已发生但未知可标unknown。

## 原因码

| 原因码 | 语义/必需依据 |
| --- | --- |
| `no_candidate` | 已观察候选范围内没有支持项；须有逐候选失败判断或已观察的空池，不等于来源未披露 |
| `review_rejected` | 关联真实拒绝集合；无模型细节时解释仍未知 |
| `review_conflict` | 关联真实冲突集合 |
| `review_degraded` | 关联明确的 degraded 审核事实，不自动视为拒绝 |
| `selection_omitted` | 曾有合格原文支持，但最终没有合格支持；不能把等价替换当遗漏 |
| `source_invalidated` | 关联已观察的失效来源候选；unknown不冒充失效 |
| `card_budget_exceeded` | 有明确 cards attempted > limit 的实际约束记录 |
| `context_budget_exceeded` | 有明确 tokens attempted > limit 及 exact/estimated口径 |
| `summary_support_lost` | 原最终卡片已有合格支持，实际摘要对应 cell 的判断失败 |
| `requirement_mismatch` | 有关联证据/要求的实际失败判断 |
| `replaced_for_coverage` | 正常选择步骤原因，不能直接当作最终 gap |
| `unknown` | 当前原因缺少可追溯解释，不猜测 |
| `historical_reason_unknown` | 只用于显式 legacy，不补造历史决策 |

容量记录仅证明实际尝试超出约束，不声称算出了最优选证的最低卡数或理论最小token量。
本阶段不执行覆盖优先补选或修改partial发布合同；这些分别属于后续p4/p5。

## 定向验证

`tests/test_research_selection_audit.py` 使用显式synthetic任务与内存字串，覆盖接受/拒绝/
冲突/degraded、缺风险维度、同名不同年度、主卡与多ID、字段投影前后差异、选证遗漏与正常
替换、容量、来源失效、摘要支持丢失、未知历史、规则词表身份及结构/版本/引用反例。
测试阻断模型/embedding客户端构造及socket连接；不调用真实研究服务。

既有研究计划与比较证据测试一并运行，检查原判定行为保持。默认check若被既有data空白阻断，
如实记录，不改写用户CSV；不重跑p1长时性能实验，不将纯合同验收写成生产审计已接入。

## p3 运行边界与持久化

新任务冻结服务端 `selection_audit_version=1`，纳入配置指纹；整数类型、版本及配置冻结
均有校验。schema v3 / runner v2 / graph codec v1 保持，未新增顶层状态字段或成果类型。
旧任务缺标记为 `legacy/unknown`，不补造审计、不修改历史对象；未知版本拒绝执行。

审计使用合法 `note`、`purpose="coverage"`，归属现有 comparison/report owner。
标准 note 的 statement 是短说明、status 为 unverified，不成为事实摘要。
payload 为 `type="coverage_selection_audit_note"`、version=1、audit、bindings、request。
artifact_id 使用 `selection-audit-{stage}-{digest}`；只识别本任务原生审计，导入的父任务
审计保留 origin 身份，不能冒充当前执行的 review/context。

| 边界 | 输入与提交 |
| --- | --- |
| review | 原候选保存后、审核调用前冻结决策 revision 与主 owner 要求；supplement 的重复 cell 不增加用户要求；实际报告与原文支持观察随阶段检查点原子引用 |
| final_selection | 记录真实初选、卡片截断及既有风险/比较/研发/公司补选的连续前后集合；只保存 ID 和原因，不复制候选正文；随 summarize 检查点提交 |
| context | 对最终裁剪、去重及完整计数后的请求观察，写对象、核验依赖、原子引用后才允许调用底层模型；试装配不重复写成功审计 |
| final verification | 单独 note 保存实际核验结果及最终答案摘要，绑定当前三阶段审计和 generation；final_result 正式依赖该记录、审计及最终 gap |

bindings 将 candidate、字段观察、摘要核验和 gap 绑定到同任务 artifact 与对象位置。
解析器核对真实哈希、UID、原文字串摘要、逐字段投影、任务要求/owner/cutoff、阶段前序及
继承观察，拒绝跨候选字段拼接、审计链混接、缺 gap 对象和不可用/已失效依赖。
对象先落盘，阶段推进与引用通过既有 CAS/检查点原子提交；写入失败和提交不确定停止
后续阶段，不将审计错误作为可选模型失败降级。旧对象及未引用对象均保留。

上下文同时观察内联 evidence_cards 和实际 research_context。仅 UID 或定位元数据为
identity_only；缺材料为 missing，两者不贡献事实支持。原文必须匹配实际主卡；摘要须有
已验证成果与独立保存的真实核验结果，并逐 cell 检查。当前单源摘要可明确归属；无法将
多源摘要拆回每个主卡时保持保守，不借其他原文的支持。摘要投影不继承请求中未出现的
company/period 等字段。超限记录实际计数及 exact/estimated，摘要丢支持产生定位到 cell
和成果的 gap，不归因为来源未披露。

request 只保存最终 args/kwargs 的 canonical digest、generation、角色/方法和装配状态，
不保存完整 prompt。assembled 表示请求装配完成，不能单凭它声称物理请求成功或模型已
接收；正常发布还须通过原有操作/答案核验流程。确定性无模型分支显式 no_model_request，
context=None；失败装配为 assembly_failed，不能作为成功生成的依据。

恢复复用已提交完整 generation 时，须找到该 generation 原本的 context 与当前 selection
绑定。新审计合同遇到依赖来源删除/过期，预检拒绝继续并保留原状态，不能跳过 review
伪造新链；用户可选择有效资料另建任务。无审计标记的旧任务保留既有来源失效投影路径。

## p4 最终选证与 p5 发布合同（2026-12-09）

`research_selection.select_final_evidence` 是无检索、无模型、无持久化的确定性选证器。
输入保留原排序和模型初选，仅合格的审核接受、非拒绝/冲突、来源有效原文进入支持映射。
所有公司、年度、风险、比较及研发要求统一调用原 `supports_cell`；候选别名按已有 UID
去重，多 candidate ID 不联合贡献原文支持。先去重再截断，保留真实初选及连续变化。

补选优先增加更多 cell 覆盖，再比较完整请求成本、分数及稳定 UID；组合修复最多展开
10,000 个状态，替换集合不得丢掉初选及贪心补选已经保留的唯一支持。原集合本身超预算时
可选择可容纳的受限子集，丢失的要求逐项记录，不修改冻结要求。搜索耗尽记
`selection_omitted`，不声称已证明预算不足；容量 gap 只陈述具体装配尝试及其上限，
不声称求得理论最小卡数/token。

最终请求使用 `qa_generation.build_generation_request` 和
`research_context.pack_final_request` 共用构造/计数，覆盖系统提示、问题、历史、卡片、
工作区材料、缺口和 JSON 封装。保留配置中的输出预留与安全余量；匹配 tokenizer 为 exact，
否则明确为 estimated。先去重，超限才尝试已有单源 verified 结构化摘要；摘要须绑定原文
UID、有既有验证结果，且重新通过逐 cell、数值与语义检查。多源摘要不借用各源联合支持。
不生成新摘要、不裁切原文、不加模型调用或额度，再移除可省略历史及选择其他合格组合。

summarize 检查点保存材料引用、摘要表示、日期与生成请求摘要，不保存完整 prompt。
容量只按当时可达的同步/流式请求形式计算，同时冻结两种传输形式的摘要以支持显式继续。
每次实际调用重新读原文、摘要及来源，重新硬计数并核对对应摘要；新传输超限或内容变化
停止调用，不能在已提交的 selection 后悄悄换卡。固定问题本身超预算也保留实际资源 gap，
没有安全答案则阻断发布，不能将无模型分支当作模型成功。

`research_publication` 将选证、实际可见上下文、答案覆盖和执行状态分开判断。答案覆盖
检查正文、局部公司/年份及两种比较表格，按引用核对实际维度内容；只列公司/维度标题、
声明资料不足或单纯摘录附录不表示完成作答。数值研发答案可以用精确叙述，不必复制原表
排版；原始证据仍必须通过严格表格判定。未确认完成的维度记录独立答案覆盖 gap，答案中
给出限制，准确时期及 cell 身份保存在 gap 中。该确定性检查保守，不能替代真实质量验收。

complete 要求全部必需 cell 在选证、合格可见材料及答案中满足、事实检查安全且无开放 gap。
partial 要求有实质安全回答和真实 gap；允许所有研究项 completed 而最终报告受限，不能伪造
blocked 项。仍未完成的研究项须 blocked 且带 gap。覆盖缺失导致的旧总状态 fail 不自动触发
摘录回退；仅在独立事实检查安全时保留受限回答。风险/指标缺证不能豁免答案中的正面断言，
数字、时间、引用、语义等不确定或失败不按一般 warn 放行。

显式 demo 的公司研究/比较模板将选中的原文事实按公司写入带引用的正文，再列来源；
不再用通用结论和证据附录冒充已作答，也不引用未选入的图谱目标。缺公司的独立资料不足
说明不会被当成对该公司的事实断言，仍形成 partial。真实研究生成失败后的摘录回退
继续明确不是完整作答；无实质安全回答依然阻断，未放宽原质量夹具的评分口径。

合同是版本化 `note`，不增加顶层状态或成果类型。final_result 正式依赖三阶段审计、独立
答案核验、发布合同及全部开放 gap。Store 发布门槛从实际原文和答案重算覆盖、事实核验
及 outcome；上下文只使用合格 primary 被 factual visibility 引用的观察，孤立观察与定位
字段不贡献事实。拒绝虚构/跨报告 gap、漏挂开放 gap、混接 generation、缺依赖及坏来源。
状态层只做无外部调用的结构检查，运行入口保留来源核验；发布仍先写对象再原子提交引用、
outcome、答案与完成事件，失败或不确定不返回成功，不重新生成或重复计费。

新任务冻结 `final_selection_version=1`、`publication_contract_version=1` 并加入配置指纹；
依赖 `selection_audit_version=1`，禁止删除/降级/原地迁移。schema v3/runner v2/codec v1
保持。旧 p3 审计任务缺新标记时在领取 attempt 前报告 config_incompatible，保留读取/导出；
更早无审计标记任务保持既有 legacy 路径，不补造新合同或自动重发历史报告。

新反例及真实本地运行边界见 `tests/test_final_selection.py` 和
`tests/test_publication_contract.py`；配合既有 p0、比较、研发、审计与恢复夹具验证。
本轮使用假客户端和隔离文件系统，未授权或执行真实模型、embedding、数据库、浏览器及部署。

## p3 按需查询、SSE 与成本

内部入口：

```python
from aika.research_audit_store import query_selection_audits

result = query_selection_audits(
    store, conversation_id, task_id,
    stage="context",       # 可省略；review / final_selection / context
    cell_key=None,         # 可按已冻结的 cell.key 筛选
    source_status=checker, # 调用方提供现行来源核验，不得固定假定有效
)
```

返回版本、observed/unknown/legacy/unknown 状态及安全审计成果内容。查询不恢复任务，
不构造研究引擎，不改预算/receipt/事件。动态来源未提供 checker 时按不可核验拒绝。
公开读取复用现有 `GET /api/conversations/{cid}/tasks/{tid}/artifacts/{artifact_id}`，
执行依赖来源/哈希/审计绑定校验和 safe_json 脱敏；越界或删除为404，损坏为409，
不可核验为503，来源过期沿用现有409映射。本轮无新 HTTP 路由或前端改动。

普通 SSE 及 snapshot 不装载、解析或投影审计正文，只发送现有 manifest 元数据；仍读取
审计对象字节做 SHA-256 检查，没有减少完整性保护，也没有声称消除这部分磁盘读取。
写入、恢复和显式成果 GET 保留完整 JSON/引用解析。审计不成为模型上下文根；依赖闭包
可核验其来源，但不会把审计全文作为生成材料发送。answer_delta 不新增审计记录。

诊断 `selection_audit_metrics` 单列 input_freeze_ms、boundary_ms、build_ms、write_ms、
resolve_ms、context commit_ms 或阶段 checkpoint_commit_ms，以及本次适配器写入对象数、
canonical 字节数、failed。boundary_ms 含观察构造；checkpoint_commit_ms 是整次阶段
提交耗时，不能解释为纯审计独占成本。字节数含本次新增 gap/摘要核验对象，可能含阶段
暂存材料的先写成本；非全链路提速结论。指标保存在既有 runtime metadata/最终诊断，
不另建进度账本，日志只含安全异常类型和帧，不含密钥、完整 prompt 或无关正文。
