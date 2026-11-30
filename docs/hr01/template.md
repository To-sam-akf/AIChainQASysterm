# HR-01 题目与证据模板说明

版本：`hr01_case_v1` / `hr01_evidence_v1`；仅 HR-01 草案数据，不是 HR-02 正式评分实现。机器数据为 [cases.jsonl](cases.jsonl) 与 [evidence.json](evidence.json)，可读卡片见 [draft.md](draft.md)。

每行一个题目对象。新增题目应复制现有完整对象结构，替换内容；不可沿用旧题审核记录。字段无法取得时填 `null` 或空数组，并在 `missing_materials` 说明原因。缺失不等于零、不相关或已否定。

| 字段 | 必填内容/语义 |
| --- | --- |
| schema_version / dataset_version | 标注结构和草案版本；关键内容变更需更新版本、重新复核 |
| case_id / split | 唯一 ID；本轮固定 dev，禁止冒充冻结 test |
| group_id / group_reason / related_groups | 共享关键事实、近似改写和跨组关联；重复引用不增加独立题数 |
| question / category | 实际业务问题；主类别互斥；机制三跳与公司交易三跳必须区分 |
| question_source | type 可选 user_provided / adapted_existing_candidate / agent_business_scenario_candidate；保留旧文件和 case_id；user_historical_question 仅有真实用户问题依据时为 true |
| cutoff / applicable_time | 资料发表截止、本地盘点日期和入库截止可核性分开；适用报告期、预测/机制情境明确 |
| expected_behavior | complete / partial / withhold_judgment；指原文确认后的建议范围，另列本轮缺原文限制 |
| answer_points | 每个必答要点，不把边界免责声明当作正文全部内容 |
| evidence_units | 每个最小事实：unit_id、subject、relation、object、direction、time、metric_scope、statement、status |
| evidence_alternatives | 同一最小事实可接受的等价证据 ID，OR；不是必须共同出现的两个不同事实 |
| required_evidence_sets | 若事实必须由若干摘录共同支持，每个内层数组为 AND，多组之间 OR；不能静默丢字段适配旧验证器 |
| sufficient_evidence_combinations | 每个组合为 unit_ids 的 AND，多个组合为 OR；本轮仅 provisional，覆盖限定回答/保留判断，不证明现实关系绝不存在 |
| positive_claim_sufficient_combinations | 边界题为 []：没有足够证据确认提问中的正向交易/实名/金额映射；完整回答题 null 表示不单列该边界字段 |
| allowed_paths | path_id、edge_unit_ids（有序）、hop_count、status、note；每条边须有原文依据，不能跨缺失边 |
| rejected_paths | 可选；只保存待证/错误路径，blocked_missing_edges，不得混入允许路径 |
| evidence_refs | 与最小单元引用的证据目录 ID 完全一致 |
| alternative_path_policy | 当前可接受等价块/定位和替代路径；未经原文与人工确认不纳入 |
| negative_examples / counterevidence / forbidden_inferences | 错误关系、口径混淆、反证局限和禁止推断；未见证据不是反证 |
| annotation_basis / disputes / missing_materials | 标注依据、争议、待补路径/历史页码/关系；未知页码必须 null |
| completion_status / review | 草案状态；Agent自查范围单列；human_status=pending，真实复核前人名/时间/结论=null |

证据目录中的 `local_excerpt_refs` 是当前可核定位：路径、JSONL物理行号、case_id、source_index/source_id、quote_index、引文在解码字符串中的0基半开字符区间 `[char_start,char_end)` 和实际文件哈希。`quote_sha256` 对引文原始 UTF-8 字节计算，不归一化空白或标点。重复旧题中保存的同一引文作为多个等价定位，不增加证据数；未读到的旧 chunk 不能因相同事实自动判定等价。

`reported_pdf_path/page/sha256`、`reported_chunks` 为旧题记录的历史声明；`manifest_pdf_sha256` 为来源清单声明。只有文件当前存在并实际读取才能填写 `actual_original_sha256`、`available_chunk_ids`。本轮实际 PDF/块均缺失：分别 null / []。历史页码只可指导补资料，不算本轮 PDF 核验记录。正式审核还需复核表头、断行、语义主体、指代和上下文，精确子串检查不能替代它们。

人类复核应记录真实审核者、实际时间、结论和所审内容哈希。已有20题的旧审核记录保留在旧文件中，只作溯源，不自动批准本轮改写/组合题。

## R04原来源核验版本（v2）

当前版本由[current.json](current.json)选择，题目/证据分别为hr01_case_v1字段兼容结构与hr01_evidence_v2目录；dataset_version=hr01_original_checked_20261130_r04。根v1与R02/R03保持用户所审字节不变，不能把旧pending/null当最新事实。

证据original_check新增实际PDF/页提取/页面图哈希、1基physical_page_1based、printed_page、原始pdftotext页字符串中的0基半开char_start/char_end、actual_quote及其哈希、历史引文对齐方法与语义说明。actual_quote不归一化；仅legacy_quote_comparison可明确区分空白、NFKC标点或视觉表格重排。E17可选缺失仍显式记录，旧reported_*及引文保存原样。

题目单元status=original_supported_with_stated_limits表示实施Agent原页支持；missing_edge保留。充分组合仍按同事实OR/共同必需AND；已核状态不把原人审扩大成新原文审核。review引用R03真实意见，09的new_delta_review_required=true；只在收到实际新意见后更改。当前页提取不是历史chunk，不填写伪造chunk_id。

## R05人审默认与原文事实分开

当前dataset_version=hr01_dev_adjudicated_20261130_r05。09的metric_scope.unit=人民币元，unit_status=human_adjudicated_default_not_source_explicit、source_unit_explicit=false，unit_basis引用[R05真实裁决](rounds/r05/user-adjudication.json)。这使呈现口径可用且追溯清楚，不能当作原表明确披露币种/单位；E22原文记录仍为单位未标。其余九题仅更新数据版本号，内容不变。R03原批准与R05新增裁决共同说明当前人审状态，实际审核时刻未知仍为null，工具观察时间单列。
