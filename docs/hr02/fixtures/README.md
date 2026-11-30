# 固定评分契约探针

本目录10个fixture_case均为人工构造的确定性边界样例，不是HR-01十题的检索结果、模型回答或独立题集。fixture_前缀不代表历史chunk；只用于验证OR/AND、共同事实、路径、部分/N/A、重复、未标注和运行失败行为。review-records亦为显式合成导出样例，不冒充真实运行或人审。

cases.jsonl与runs.jsonl在K=4时由评分CLI逐题输出；不能据这些分数主张任何方案收益。unbound-run.jsonl是故意无效输入，验证真实10题未绑定运行块时必须拒绝评分。
