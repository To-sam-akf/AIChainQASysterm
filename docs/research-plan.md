# P4：持续研究计划

日期：2026-12-02。默认 LangGraph 已在真实规划、分派、查询汇合、review 和报告核验中使用持续计划。它描述交付成果，assignment 描述一次执行查询；两者不是同一份进度。实现为 `aika/research_plan.py`，状态类型沿用 [共同状态与存储合同](research-state.md)，离线验收在 `tests/test_research_plan.py`。

## 当前能力与边界

正常会话仍使用原来的旧格式后台任务，不自动创建 `turn.research`。当前计划在一次运行内维护，最终写入结果的 `diagnostics.research_plan` 和 `diagnostics.research_progress`；它们是运行结果快照，不能被当成恢复检查点。后者仅含 completed、total、unresolved_gaps、stop_reason，没有百分比。

P3 存储适配用于显式 research 任务：先发布成果对象，再用同一 attempt/revision 提交计划、manifest、receipt 和事件。权威状态仍只在 `turn.research`；不从诊断快照补造状态。P4 不提供完整 LangGraph DTO、阶段恢复 worker、HTTP resume、稳定 E 引用注册表或新的 Web 面板。这些分别留给 P5～P10。legacy、固定 workflow 与独立 ResearchAgent 不启用本持续计划；它们继续共用既有数值核验，表格年份错列修复也适用于它们。

## 计划与覆盖

`build_research_plan(question_plan, task_plan)` 保留 AgentTaskPlan 的 required_coverage、各 subtask success_criteria 及执行预算；只按问题要求建立维度，不给所有公司强加固定四维。未知自定义完成条件保留为待核缺口，不能丢弃条件后算完成。

三公司问题的初始条目是 `company:A/company:B/company:C/compare`；其他规范公司名使用稳定哈希逻辑 ID。逻辑计划 ID 允许冒号，但文件路径的 conversation/task/hash 标识校验没有放宽。公司矩阵保存公司、时期、维度、覆盖类型、具体条件、状态和证据引用。compare 依赖所有公司成果，初始优先级低于基础来源与缺口补检。

年报比较与研发勾稽复用已有专门检查；财务数值使用 quantities 的公司、指标 label、所属年和单位。金额类要求元/万元/亿元，比率类要求百分比；合并营业收入绑定实际数值句、行或当前合并利润表，不能从其他段落或之前的表借“合并”。稀疏 PDF 表仍按原布局处理，显式缺值占据年份列，不将上年值移到当年。无法可靠解析的数值格式保持缺口，不因有一个数字就判定完成。

显式比例条件保留分子：资本化研发投入占营收、总研发投入占营收及研发费用占营收是不同要求，不能互相替代或由金额推出。已识别的独立资本化率只要求该比率，不额外添加未知指标或金额占位。

风险、业务与位置事实按局部年份归属，不能用同段 2025 年业务说明把 2024 年风险填入当年。原始表格行结构保留，合法的公司业务分类表仍可使用。日期与时期缺失保持未知；有明确截止日却无发布日期时不能认定该覆盖单元已满足。已知截止日之后的证据不进入后续 review/摘要候选。`RagHit/EvidenceCard` 新增可选 published_at、period 元数据；现有后端没有的信息不推测，后续来源元数据完善属 P5 接点。

## 真实执行、缺口与上限

- `AgentAssignment.plan_item_ids` 由适配层确定性关联，模型不能自行添加计划项。初轮公司过滤不得超出原范围；定向补检绑定公司、时期和条件，跳过模型查询改写及宽 HyDE，避免模型清空过滤条件。初轮已有查询流程与 HYDE 继续使用。
- coordinator 在实际开始执行查询时通知线程安全队列；LangGraph 汇合后串行应用 starts/results，超时后迟到线程不直接改计划。开始记录 execution_keys 防重；返回结果先挂 query_result，只有覆盖 review 才能完成公司项。正常运行期结果不称为“已保存 receipt”。
- review 使用被接受且未冲突的证据逐格核验。A 的收入/风险不能填补 B/C；整体 coverage pass 不能抹去新的公司缺口。有用证据与缺口形成不可变 note，completed 条目保持不变。
- 缺口键来自公司、coverage、时期、维度和条件，不依赖模型措辞。补检条目保存 parent、gap_key、created_revision 和尝试输入指纹；静态覆盖定义必须与父单元一致。重复 review 无变化时不增加 plan_revision；相同输入已经尝试且没有新增相关证据时停止重复分派。
- 默认最多 16 项，包含公司、比较与补检项。到上限后不再增项，仍可执行已有合法补检；剩余缺口不丢失。初始范围放不下时明确报错，不能截去公司继续执行。
- LangGraph 总检索轮数上限是 `min(max_steps, max_retrieval_rounds + 1)`；旧 max_retrieval_rounds 是补检次数，P3 的同名值包含首轮。继续保留 CentralLLMBudget 的共享调用上限、摘要/答案预留和 query timeout。预算不足、无查询源、无新证据或超时均停止后续分派，并保留原因与缺口。

PlanChange 保存递增 revision、触发缺口、变更前后引用、UTC 时间和原因。新增项只能是原矩阵缺口的补检；原目标、静态覆盖定义、依赖、完成标准和预算上限不可借增补改变。没有用户执行中编辑入口。

## 部分比较与最终报告

compare 使用显式 `results_with_gaps` 依赖策略：每个公司至少有一个 available 的研究结果；未完成公司还要有明确 gap。允许生成限定范围的 partial 报告，不能将依赖公司或缺口项改成 completed。没有可用证据、没有通过核验或只有草稿时比较项保持 blocked。

公司项依据已保存的研究证据完成后，摘要丢弃某维度不回退已完成公司项，而是形成报告层选证缺口：CoverageReport、最终回答限制、compare.outcome 和 progress 都保留它。gap 对象状态为 missing，不能沿用旧 satisfied。最终报告仍经过现有答案核验；缺口说明可引用已核对资料的范围，不把资料未披露解释为现实中不存在风险。

纯指标问题仍在无证据时拒答；多公司比较可呈现已获支持的部分结果并明确缺项，不因一家指标不足丢弃所有有用成果。

## 存储适配与验证

`ResearchPlanSession` 提供 bind、started、results、review、supplement_assignments、stop、finalize、progress；`ArtifactBuffer` 按内容哈希管理本次运行的不可变结果。`ArtifactBuffer.from_state` 在完整性检查后从 P3 重建可用对象，无法读取时不静默忽略。

`session.commit(store, cid, tid, attempt_id=..., expected_plan_revision=..., receipts=..., research_changes=..., events=...)` 仅提交下一次计划 revision。调用者应在每次 reducer 变化后提交，不能把多次未提交的计划跳跃覆盖到原状态。先写对象，随后增量提交，revision 竞争只重试本地合并；plan_revision、checkpoint 或 attempt 失效即拒绝。期间新预占和 receipt 保留；异常直接上抛，调用者不得前进下一阶段。

离线三公司验收使用原冻结资料、配置与独立评分文件：首次 review 检出 B 收入/C 风险；真实补检后为 11/12，A/B completed、C blocked、compare completed/partial，计划进度 4/6，未解决 C 风险一格。证据、单位/时期与来源仍由原独立评分核对；B 的 80 亿元仅在实际召回后进入模型上下文，不提供预期答案或缺口 oracle。

定向验证还覆盖重复缺口、错误公司/年份/单位/合并范围、旧风险句、未知日期、预算/条目上限、来源不足、选证损失、P3 并发账本/receipt、失败不提交及旧 attempt 拒绝。在临时目录备份整个会话/工作区并恢复到另一个目录，核对计划、日志、引用与累计预算，原备份和原目录成果不覆盖。没有真实模型、数据库、浏览器或图恢复 worker 验收。
