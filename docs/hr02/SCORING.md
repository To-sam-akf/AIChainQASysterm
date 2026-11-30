# HR-02 v1 评分契约

版本`hr02_v1`。本文件与`aika/hybrid_eval/`共同定义确定性评分行为；对照[实验计划第8节](../hybrid-retrieval-experiment-plan.md)。旧rag_dataset/rag_metrics/rag_runner完全保留，旧precision仍是背景及直接相关的宽口径，不能用新Direct Precision冒名替代历史数值。

## 数据与信任边界

当前[10题私有标注](prepared-v2/cases.private.jsonl)由HR-01 R05只读适配而来，仍dev，4个保守事实组；5题full、5题partial。保留source_annotation完整原对象及输入SHA-256，实际核对9份PDF、23个来源锚点、36个单元（3个missing交易边）。E01等是报告页锚点，不是chunk_id。mapping_status=unbound，judgments为空，不得评分。同一实际送入证据可以覆盖多个来源锚点，期间/单位释义不要求独立chunk ID，但不能仅因同报告ID就注入未送入的释义或表头。真实运行前需用真实检索chunk ID、完整文本/原始来源版本/页偏移和人工映射建立judgments，不能复制历史块号或用模型相似度认定等价。

`units[].evidence_sets`外层OR、内层AND；`sufficient_sets`外层OR、内层为必需单元AND，允许各组长度不同。`common_unit_ids`必须出现在每一充分组中，防止只命中短路径就漏掉公司比较或其他必答事实。路径包含有序edge_unit_ids、端点、方向、time_key和kind。允许路径必须连续、已支持且时间上下文一致；机制、类型、角色、交易分开。`metric_path_ids`显式选定本题应评分的路径，辅助单边角色不自动成为多跳命中；经认可的不同长度替代路径可分别列入。

judgments是评分端可信映射：真实chunk ID→grade(0/1/2)、anchor_ids、contradiction。0为已判不支持/不相关，1为背景，2为直接支撑单元或其必需组成材料。只有grade2锚点能覆盖单元，组成材料即使是grade2也必须满足单元的整个AND。明确冲突单列，不能把未标注当0；已判背景/负例不能携带直接覆盖锚点。完整标注池需要覆盖所有定义的直接锚点；这只是已审核池，不宣称穷尽全库。

schema.py校验JSON结构、ID、引用、路径和标注一致性，不能自动证明自然语言主语/关系/方向/时间的语义真值；这些仍依赖HR-01原页及人审。导入外部gold前需人工确认结构外的语义。

## 检索指标

先按真实chunk ID去重，再取前K个唯一结果，保留消耗的原始槽位和重复ID数量。候选不足K时分母仍K，空位不作为未标注；候选中不同chunk重复同一事实仍占排名槽位。原始检索预算和回填消耗需要HR-03另外实测，不能用去重结果掩盖成本。

令A为前K个已判grade2结果的来源锚点并集。只有某个证据AND集合全部包含于A的单元才进入C。若Sq是充分单元组合，则：

| 字段 | 定义 |
| --- | --- |
| evidence_recall | max(S∈Sq) count(C∩S)/count(S)；仅full题适用 |
| complete_evidence | 存在S⊆C为1；仅full题适用 |
| answerable_part_evidence_recall / complete_evidence | 同公式，仅partial的可答部分；不能作为整题充分可答 |
| direct_precision | 已判grade2唯一结果槽位/K |
| broad_precision | 已判grade≥1唯一结果槽位/K；与旧precision的宽口径对照 |
| valid_path_hit | metric_path_ids中至少一条路径的全部边单元均被覆盖；与整体充分组合分开 |
| hit / mrr | 是否有直接证据、首个直接证据唯一排名的倒数；无正向目标时N/A |
| ndcg | gain=2^grade−1，discount=log2(rank+1)，IDCG来自统一已审核qrels池；无正增益N/A |
| fact_duplicate_rate | grade2结果无新锚点，或其所有相关单元已覆盖时计重复/K；共同AND的不同必要组成不算重复 |
| unjudged_rate | 前K唯一结果中无qrel项的槽位/K |

无充分正向证据的boundary_only题，Recall/Complete为N/A，另评边界/拒答。只有拒绝路径、没有应命中的允许路径时path为N/A，不能给0或让角色边冒充商业链成立。结果同时记录充分组长度、已覆盖单元、选中chunk、匹配路径、空位及冲突块数。

## 未判定、失败与汇总

每个指标对象含value/lower/upper/status/reason。未知项使值可能变化时value=null，不将它填0。Precision的上下界分别为已知正项/K与(已知正项+未知项)/K。Coverage/path/hit的下界来自已核部分，上界允许未知项支持全部剩余事实；MRR上界考虑最早未知排名。nDCG的未知标签会改变理想排序，保守给[0,1]而不假装用0标签得到最终分数。这些是敏感性界限，不是置信区间或效果估计。

已知证据足够时Complete可确定为1，但只要前K有未决/标注池pending，结果仍provisional，不能当正式已判定对照。未标注和负例分开保留，不能以“已判定小分母”替代完整K或题数。

普通failed/timeout在适用指标上按没有可用结果计0并保留失败题；invalid_config各指标N/A、单列无效轮次，不把配置未生效当普通低分。aggregate只接受同K、每题一行、同方案同重复的一组输入；重复case或混K会失败，防止多方案/重复运行算成新增独立题。输出适用/N/A/已确定/provisional、失败/无效题数、宏平均下上界和事实组数；CLI另按类别给分母。主K、核心题名单及统计门槛由后续开发阶段冻结，本阶段不预定实验参数。

## 答案判断输入与指标

score_answer只消费明确外部判定表，不分析模型原文猜语义。每个必答点必须有位置：supported/incorrect/missing/unresolved；陈述和引用对分别保存标签。判断来源为human、fixture或model_assisted_unconfirmed；human需要真实审核者、被审内容SHA-256和时间依据，未知完成时刻可null。结构不能证明传入者真有人审，仍须保留真实消息/审批记录。模型辅助标签在人工确认前所有语义指标保持provisional [0,1]，不论模型建议通过还是失败；实际超时/无输出仍确定是任务失败。

- key_point_coverage：正确支持要点/全部预定要点，漏答不缩分母，未决给上下界。
- fact_correctness/citation_support：main value使用完整标签数的上下界；另外列determined_ratio、已判与未决数。无陈述/引用为N/A，缺引用题单列。requires_citations=true而没有引用不能算任务完成。
- supported_task_completion：所有必答点支持、边界满足、无严重错误/错误关系、拒答符合预期才为1；明确不满足为0，语义待核为区间；超时/无输出为0，无效配置N/A。
- wrong_relation_rate/severe_error_rate：每题显式判断，unknown不默认为false。不能靠少答提高事实正确率后称任务完成改善。
- correct_refusal：分母仅answerability=withhold题；未作预期保留/拒答为0。refusal_precision：分母为实际作出拒答的题。incorrect_refusal：每个有效题的错误拒答指示，汇总分母为全部有效题；三者不混用。

## 09默认单位

HR01-09人民币元保留为人审默认assumptions，basis引用真实R05裁决；source_explicit=false且excluded_from_source_unit_evidence_credit=true。原源单元a1只要求数值和5.10%，metric_scope.unit=null；不能据默认口径给“原文明示人民币元”得分。原HR-01题目与批准不改。HR-02对09必答点只规范为数字、比重和订单/收入边界，允许人民币元默认但不要求模型复述私有人审元数据，避免隐藏评分要求；原完整回答仍保存在source_annotation。

## 公开输入与匿名审查

[公开任务](prepared-v2/tasks.public.jsonl)只包含不透明request_id、原问题、统一公开说明；[private map](prepared-v2/tasks.private-map.json)和全部真值留评分端。公司名称/时间如在问题原文中可用，人工filters、标准路径、source IDs、类别、拒答标签、答案不进入输入。旧运行器仍会读取case.filters，本阶段保留历史代码；HR-03接入新公开输入前不得声称已消除实际链路泄漏。

blind-review构造白名单字段：review_id、问题、真实答案、实际引用文本与来源定位；不包含variant、原case ID、gold或内部元数据；方案映射和打乱种子只留private文件。导出测试覆盖对抗性标签字段。答案/来源文本本身可能透露文风或方法，结构白名单不能保证统计意义的完全盲法，也不是运行环境的访问权限隔离；未来需分发public文件并限制private目录访问。
