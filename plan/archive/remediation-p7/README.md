# p7 Store 锁内局部复用

业务实现及安全审查结果见实施完成后的 [报告](report.md)。本轮与历史 `perf-p7` 无关；历史实验不改写。

`bench.py` 从不可变 p1 harness 派生，冻结 p6 后基线与仅修改 Store 的候选；`probe.py` 提供对等单点计数；`results.py` 按 short/full 和完整/截尾分别汇总。实际实验目录、配置、trace 索引及失败边界将在报告列出。
