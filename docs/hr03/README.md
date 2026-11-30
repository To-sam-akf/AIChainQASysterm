# HR-03：混合检索开关与可追溯预检

> **2026-11-30 r02 修复（离线）**：新增 [r02 轮次说明](rounds/r02/README.md)、[持久化保护记录](rounds/r02/preservation-r02.json)、[证据封存](rounds/r02/evidence-manifest-r02.json)、[鉴权诊断](rounds/r02/deepseek-auth-diagnosis.md) 和 [H/FULL 预检方案](rounds/r02/preflight-plan-r02.md)。真实 H/FULL 仍未执行，HR-03 保持 in_progress；r01 审查/旧 manifest/旧失败保留。

当前为 **in_progress**。六组运行器和隔离来源索引已实现，真实B及B/V/G预检通过；真实HyDE尚未通过，独立审查pending。没有开始HR-04、10题×六组效果比较、完整Agent或正式基线冻结。

入口：[当前选择器](current.json)、[阶段合同](../project-tracking/HR-03-contract.md)、[路由和预算](ROUTES.md)、[独立审查包](review-packet.md)、[验证](verification.json)、[保护记录](preservation.json)、[资源记录](resource-usage.json)。原HR-01/HR-02内容不改，新块不是恢复的历史chunk。

本轮来源与实现：

- 九份实际PDF逐份重新核SHA-256，1,711个完整物理页/3,370,373原字符。内容寻址`hr03_page_*`包含PDF版本、物理页、原页文本哈希；未检查的印刷页保持unknown。全文超过上下文预算时整页跳过，不截断后称完整证据。
- B为本地SQLite postings上的Okapi BM25；V为FastEmbed0.9.1 / BAAI/bge-small-zh-v1.5 / CPU /512维。14,897个实际分段涵盖全部页文本，按字符权重均值池化后L2归一；实际tokenizer未截断计数≤500。模型文件和向量哈希见[向量清单](vector-current-manifest.json)。这不是旧Qwen/2048维索引。
- G从当前`curated_merged/relations.csv`的10,539条候选中纳入918条九报告同页可定位引文的有向边；8,801条范围/页码不符，820条引文未定位，均排除。自动关系语义未审核，图只找原文，路径不是已证实交易；[来源清单](corpus-v3-manifest.json)与`runtime/graph-source-audit.jsonl`记录每条已纳入引文的实际页内范围/切片哈希。
- 23个已核来源锚点绑定到14个真实页块，见[评分侧绑定](bound-v2/manifest.json)。十题仍dev、4事实组；未标页不自动判0，08的AND、09默认单位不计原文信用、10三条缺失交易边均保留。检索运行器不读取这些私有文件。

用户已手动启动数据库。实际只读连接PostgreSQL17.10，发现6,189块/61报告、Qwen/Qwen3-Embedding-8B/2048维；Neo4j5.26.28有1,219条边，但全部为紫光股份年报，不在本次九报告范围。因此[服务检查](service-discovery.json)成功不等于九报告线上图已就绪。共享DB未写入，隔离图不冒充Neo4j实时查询或性能；初次0边[清单](corpus-manifest.json)保留。

真实预检仅用同一道公开问题检查工程链路，不计算效果：

| 轨迹 | 结果 | 实际调用 |
| --- | --- | --- |
| [B](preflight/b-v1.json) | ok，3页/10,931字节 | B一次 |
| [BVG](preflight/bvg-v1.json) | ok，3页/11,980字节 | B、V、G各一次 |
| [FULL v1](preflight/full-v1.json) | 配置校验失败，未发送HTTP | B、V完成；H发现官方地址含/anthropic |
| [FULL v2](preflight/full-v2.json) | URLError，usage未知 | 适配官方协议后第1个远程请求失败 |
| [FULL v3](preflight/full-v3.json) | HTTP401，usage未知 | 第2个远程请求失败；本轮上限已用完 |

下一步先在运行环境配置可用的DeepSeek鉴权，再另立追加预检记录/额度（用户原资源授权仍有效，不重复请求同范围许可；本轮两次上限不自动突破），保留现有失败，验证H→第二次V→融合。还需对[具体冻结包](artifact-manifest.json)做独立上下文审查；当前会话未自行启用子Agent。两项完成前不得写HR-03 done或推进HR-04。

离线核验：`python3 -B -m unittest discover -s tests -p test_hybrid_runtime.py -v`；`python3 -B docs/hr03/verify.py`。后者仅检查本轮来源/绑定/轨迹一致性，明确输出HyDE失败和审查pending，不是完整验收。系统未安装pytest，门禁15函数直接调用；完整命令与输出见验证记录。

旧`docs/hr02/verify.py`本轮退出1：其历史清单封存了共享`tests/test_task_gate.py`，该函数现按HR-03实际授权更新。原HR-02资料/清单未重写，新验证逐项证明其余封存文件均未变；46项HR02核心契约测试继续通过。不能把旧验证失败写成PASS，也不能据此撤回已完成HR-02的历史时点声明。

开发实现冻结仅用于本阶段审查，非正式代码、数据库、模型、索引或独立测试真值冻结。`runtime/`按本目录.gitignore忽略，包含模型/SQLite/向量/无凭据快照与用量台账；接手时先核实际存在与哈希，Git不能恢复这些资源。未提交、推送或移动引用，RR-01对象与其他任务状态保持原样。
