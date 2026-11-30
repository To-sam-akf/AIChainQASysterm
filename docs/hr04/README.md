# HR-04：十题六策略开发实验已完成

用户要求只要最终结论并快速完成。本轮按固定参数补齐 **60/60** 检索任务、AI辅助相关性评分和结果汇总，HR-04 已按这一开发收口范围标 done。新增人工审核为0；正式独立测试、最优参数搜索及完整Agent答案质量未执行，HR-05～07保持planned。

**最终结论：默认BM25；有时间预算、追求召回时用BVH；当前不建议默认启用G/FULL。**

- [最终报告与完整表格](final/report.md)
- [机器汇总](final/summary.json) / [指标CSV](final/metrics.csv)
- [扩展质量与效率指标](final/extended-metrics.md) / [完整指标CSV](final/extended-metrics.csv)
- [逐题配对差值](final/paired-comparisons.json)
- [逐题分数](final/scores.jsonl) / [上下文与延迟](final/resources.jsonl)
- [AI原始评审目录](final/judgments) / [原文引句核验与纠正](final/judgment-audit.jsonl)
- [累计费用台账](final/stage-calls.jsonl) / [实际结果核验](final/validation.json)

六组均使用同十道dev、K6/context32000 bytes、每通道20候选；H为DeepSeek-v4-pro/512 tokens/thinking disabled，G2000次扩展/两跳。旧42任务保留，补跑18个，合计160后端调用；20次H均stop。结果由两批补齐，静态模型加载、批次顺序和独立H生成影响延迟/单次差值，不宣称纯组件因果或统计显著。

按既有来源锚点和匿名最终证据池，由DeepSeek辅助判0/1/2并逐条核验正向引句；保留既有25个判定。已覆盖最终结果的标签不冒充人工真值，质量行保留model_assisted_unconfirmed/provisional。校准仅有既有正例（24/25等级吻合），不是独立负例校准。原文核对纠正了2处缺失关键数字的复合锚点误判。

检索估算US$0.02122824，评审估算US$0.18867156，总计US$0.20989980，实际账单unknown。首次费用预留将跨US$0.10前已向用户汇报并在原US$1上限内继续，旧批次费用未清零；总计30次请求无重试。

[首批报告](run-v1/report.md)、config/schedule及旧r01/r02/r03均保留。快速完成脚本为finish.py，独立评分脚本为finalize.py；它们拒绝覆盖既有结果，不应自动再次调用模型。原始运行环境仍位于被忽略的runtime/venv；本次未改.env、写共享数据库、生成答案、提交推送或访问其他工作区。
