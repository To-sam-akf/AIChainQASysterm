# 改进执行 p6：同次调用的局部状态复用

AIKA 是证据驱动的 AI 算力产业链投研系统：LangGraph 编排研究，FastAPI/SSE 为 React 提供进度；会话 JSON 是权威状态，不可变成果保存在哈希工作区。这里仅减少紧邻判断的重复读取，不改变研究质量、选证/发布合同或提交策略。

本轮采用 Standard。业务变更仅为 `TaskResearchRuntime.event()` 的阶段判断和 LangGraph `_invoke()` 的冻结配置读取。`require_active()` 仍每次执行；Store 提交重新加载并校验权威状态。没有 runtime 全局状态缓存、Store 锁域复用、SSE 线程化或新增合并开关；`begin_stage()` 保留。

结果与局限见 [report.md](report.md)。原始会话、完整差异、备份及 trace 只保留在本机执行根；仓库 `results/` 只记录配置、计数、哈希及验证摘要，不包含正文或原始 CSV 检查日志。

仓库 CSV 摘要以 LF 行尾导出，原始驱动 CSV 不改写；转换前后哈希单列于 `results/csv-export-format.json`。

## 复现

准备基线必须在实施两个业务改动**之前**执行。`prepare` 捕获当时的当前源码；在已完成 p6 的工作树上直接准备不能重建本次未优化基线。复核本次结果使用 report 中的原执行根及其已冻结快照。

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p6/bench.py prepare
# 使用命令返回的全新绝对路径设置 p6_root；先对未修改实现采集单点基线。
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p6/probe.py "$p6_root" baseline
# 在当前工作树实现两个业务改动及对应测试后，冻结候选。
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p6/bench.py candidate "$p6_root"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p6/probe.py "$p6_root" candidate
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$p6_root/driver.py" drive --probe
# 使用 drive 打印的本次运行绝对路径设置 p6_run。
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$p6_root/analyze.py" "$p6_run"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p6/bench.py summarize "$p6_root" "$p6_run"
```

禁止并发运行同一执行根的驱动；会话每轮从 seed 新建普通副本，已有目录拒绝覆盖。源码、会话备份、独立恢复副本与输入只读。派生驱动核验两个版本的源码、输入、原数据和历史结果 pins，未关闭或修改 p1 的任何门禁。

`bench.py` 从原 p1 脚本按唯一匹配点生成执行根内的驱动、分析器和计数器，保留真实 fsync、原 sink、独立生产线程、原本机 HTTP、时钟校准与完整性检查。改动为版本选择、固定短调度、会话/对象 decode 计数及分版本结果；不沿用 p1 的跨版本聚合逻辑。

调度固定前 8 个片段，20/s、5/s 各 B（无客户端）/C（SSE 客户端）；先 8 轮预热，再每种场景基线/候选、候选/基线、基线/候选三对，共 24 轮短重放。使用 250ms 原 sink、50ms 心跳、warm-cache 和 180/422 秒原保护上限。准备阶段与运行计数分开；运行计数截止于 dump，包含测量截止到退出之间的少量工作。

`probe.py` 可加 `--label final` 保存同一最终探针源码的对称复核；它执行 synthetic 小状态的 8 次 event，以及真实 `_invoke` 装配后替换图执行。短重放本身也替换了 `_invoke`，只能观察 event 优化，不能拿重放结果证明运行器入口提速。SnapshotSources 仅表达冻结夹具假设，不证明实时来源有效。

外部服务与付费调用预算均为 0。防护为进程级 Python guard，不是 OS 沙箱；沿用 p1 的 requests 导入期本机能力探针，正式网络只允许本轮预绑定的独占 127.0.0.1 端口。不运行真实模型、embedding、数据库、浏览器或生产服务。
