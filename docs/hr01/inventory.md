# HR-01 当前工作区资料盘点

检查日期：2026-11-30（Asia/Shanghai）；目录 `/home/sanmu/AIQASYS-hybrid-retrieval-plan`，分支 `docs/hybrid-retrieval-plan-20261130`，HEAD `f0758d3a042dde9eb7f32229df44a16b229d9565`。机器清单及本轮实际 SHA-256 见 [inventory.json](inventory.json)。这是本地可用性盘点，不是正式语料快照冻结。

| 资料 | 实际可用范围 | 使用边界 |
| --- | --- | --- |
| reports_manifest.csv | 64条：61 downloaded、3 manual_reference；所有已声明 local_path 当前均无文件 | downloaded 是历史元数据，不代表本工作区已下载；保留URL/发布时间/历史哈希，未联网下载 |
| data/raw_pdfs、parsed_text、extracted、chunks、rag | 除占位文件外均无资料，实际报告原文/完整块为0 | 不能验证旧PDF哈希、页码或完整chunk文本；不把用户描述的61份/4858块当运行库实测 |
| curated_merged/evidence_spans.csv、claims.csv | 各568条保存摘录/自动抽取；部分重复引文及指标字段与引文口径不一致 | CSV文本可定位，不证明抽取关系；如首条扣非净利“同比增长率”却存16.35亿元，不能沿用自动标签为真值 |
| curated/verified 实体关系、source_graph、9个dossier | 有本地整理/图派生数据；条数及哈希见机器清单（source_graph未用于标注） | 不从被测图谱反推标准路径；没有原文不能认证交易边 |
| rag_retrieval_v1/v2 | 各50行，相同50个case_id；draft / llm_augmented | 同一题族而非100独立题，块号存在于标签不等于块可用 |
| benchmark_v2_dev / snapshot_dev | 各20行，相同20个case_id；保存历史引文、页码、块号/哈希和审核记录 | 当前最可用的摘录来源；旧记录不追认为本轮PDF核验或改写题人工审核 |
| benchmark_v2_reviews | 25条历史记录、20个case_id | 审核历史并非25道新题；不改旧记录、不继承为HR-01批准 |
| qa_benchmark_v1 | 50个问答候选 | 仅候选参考，不作独立人工测试真值；未用文件数量累计独立题数 |

本轮整理22条去重后的证据摘录条目，支撑10道开发候选。22不是全库相关事实数，也不意味着每条摘录都是不同事实。所有摘录锚定当前20题文件的真实位置；重复位置作为替代定位。短引文的 SHA-256 与本地文件 SHA-256 均实际计算；旧 PDF/块哈希独立保存为未核声明。

用户实际提供的是“跨公司产业链关联分析”使用场景，没有提供10道历史问题。本轮9题由旧开发候选改写/组合，1题由Agent新拟，0题冒称真实用户历史问题。全部 dev，不新增独立 test。

另发现时间边界：信通院绿色算力报告发表于2025-07，来源清单下载记录为2026-05-17，晚于旧题“截至2026-05-15已入库”措辞。本轮区分“发表截止2026-05-15”和“2026-11-30本地盘点”，不确认历史入库截止；该摘录 E17 仅作候选背景，不进入本轮必要证据组合。其他元数据亦未连接实际数据库核验。

没有进入原/P2工作区、跟随外部资料链接、读取正式数据库、构建图谱/embedding或调用检索服务。未发现本工作区有新会话锁等同时写入的具体迹象；通过本轮前后文件哈希对比检查范围，不能由此证明所有外部进程状态。

## 续作R02重新实查

2026-11-30本轮重新检查仍无9份必需原报告，新增可用0；64条清单声明文件存在0，完整chunk0。全工作区PDF扫描只发现README.pdf（排除依赖/.git目录，不跟符号链接），不是报告。原盘点历史保留；本轮时间、目录实查和单元状态见[本轮台账](rounds/r02/audit.json)，去重补资料见[最小清单](rounds/r02/source-requests.md)，人审从[本轮入口](review-packet.md)进入。

## R04原报告实际补齐

用户授权公开下载后，九份必需PDF现已存在于本工作区清单指定data/raw_pdfs路径，实际SHA-256和总页数均与历史清单匹配。来源清单仍64条，但仅当前九份路径存在；历史downloaded状态不改。系统pdftotext全文、14张证据/上下文页面图、实际哈希及位置保存在R04目录，不写入data/parsed_text或chunks，不代表入库/索引恢复。E17可选未下载；历史chunk仍无完整文本。见[本轮盘点](rounds/r04/inventory.json)、[下载/核查报告](rounds/r04/README.md)，当前版本由[current.json](current.json)选择。原inventory.json/R02均为此前盘点快照，完整保留。
