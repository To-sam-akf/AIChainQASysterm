# p1 Git发布范围

本次提交只包含改进执行p1工具、冻结config、性能摘要/诊断、trace哈希索引、验证摘要，以及准备程序直接读取的`plan/archive/perf-p9/config.json`阈值依赖。HANDOFF和PROGRESS仅提交对应新增段落。已有业务、前端、P7～P9其余产物、设计文档及data目录改动保持本地。

实验原始会话、代码快照、完整备份和运行目录仍位于本机执行根；GitHub上的工具及哈希索引不构成包含原始fixture的独立复现包。复现须先取得原fixture及其完整历史依赖，缺失则停止，不能用synthetic替代原样本。

两份check原始日志会逐行展开工作树中既有CSV差异，因此不随本次Git提交上传：

- `results/validation/aika-remediation-p1-check.log.gz`
- `results/validation/final-check.log.gz`

完整文件留在本机，未删除、改写或重新压缩；原始SHA-256仍保留在`results/artifacts.sha256.json`。该清单覆盖本机全部发布前产物，Git检出时以上两项是有意缺省项；`results/validation/results.json`记录exit=2及既有data空白阻断原因，其他不含CSV原文的验证日志正常提交。CSV及相关JSONL后续应作为独立数据版本另行核验和决定发布。
