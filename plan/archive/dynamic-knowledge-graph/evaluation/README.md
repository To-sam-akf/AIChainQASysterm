# 动态图谱开发评分样本

`corpus.json` 仅含抽取输入；`gold.json` 为合成开发标注，尚未经过独立人工复核。两份文件由 manifest 记录字节哈希。抽取端只可调用 `load_corpus` 读取 corpus，不能把 gold 传入模型或训练流程。样本覆盖多来源别名、否认、未来披露及版本替换；尚不足以代表真实业务质量。

评分命令：`.venv/bin/python scripts/score_dynamic_graph.py --corpus plan/dynamic-knowledge-graph/evaluation/corpus.json --gold plan/dynamic-knowledge-graph/evaluation/gold.json --predictions <实际预测文件> --output <新结果文件>`。

预测顶层需包含 corpus_hash、scoring_version 和 samples，每个 sample_id 均须有显式结果。entities 使用 mention/entity_type/canonical_id；relations 使用 subject_id/predicate/object_id/polarity/时间字段和原文定位 evidence。状态、physical_calls、total_tokens、elapsed_seconds 应来自真实执行记录；未运行或未知不得填写成0或成功。脚本不会调用模型或连接数据库，输出路径已存在时拒绝覆盖。

已有一次真实模型开发基线：[`runs/20261213-probe01/`](runs/20261213-probe01/README.md)。2026-12-14 用本文件记录的命令重算该轮预测，输出与归档 `scored/report.json` **字节一致**；评分结果现同时包含 `alignment_policy` 与 `annotation_status`，不再需要探针包装脚本单独补字段。该轮在用户单独授权的 5 次物理请求内运行 deepseek-chat（18,886 输入字符、5,921 total tokens、零 embedding），预测仅在结束后读取 gold 评分：实体 P=5/6、R=5/10，关系 P=2/3、R=2/5，精确证据区间 P/R=0，待审比例 100%，5 份均 partial。样本是合成开发标注、未经独立人工复核，评分口径严格要求完整区间；这些数字只能作为首次开发基线，不能当作真实业务准确率、质量达标或自动接受依据。原始预测、预算预占、outcomes、评分报告与哈希清单均保留，不覆盖重跑。

评分工具自身的测试用预期/预测只检查计算逻辑，不构成模型准确率。后续真实模型调用仍需单独授权；冻结语料、gold、评分版本或模型配置变化时必须生成新的评测版本，不与本轮结果混比。
