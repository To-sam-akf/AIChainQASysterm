# P7：主要成本与工作区规模效应（2026-12-08）

模式：Explore。完成只读历史 trace 归因、固定真实样本微观探针，以及 synthetic 单变量规模实验；未修改业务代码或交付性能优化。

## 业务与技术框架

AIKA 面向 AI 算力产业链投研，用证据检索、结构化 Claim 与知识图谱支撑公司对比、风险识别和引用报告。Web 为 React/Vite → FastAPI → ConversationStore/后台任务 → QAEngine → LangGraph；检索可接 PostgreSQL/ParadeDB、embedding、CSV 或 Neo4j。轻量 MCP/CLI 使用 SQLite/CSV，是独立工具入口。会话 JSON 是研究进度权威，包含计划、receipt、预算及事件；不可变成果按哈希存入工作区。提交前验证状态和引用对象，原子写盘后通过 SSE 发送。当前单用户、单后端进程和会话锁约束解释了整文件处理与活动 SSE 竞争为何相关。依据：[架构](../../../docs/ARCHITECTURE.md)、[存储实现](../../../aika/conversation_store.py)、[工作区实现](../../../aika/research_workspace.py)。本轮无在线资料、模型或数据库验收。

## 历史端到端成本证据

读取 P4 的全部 6 个正式 full-instrumentation B、P5 的全部 12 个正式 B/C、P6 的全部 12 个正式 C/D。原始文件保持不变；SHA-256 清单为 [historical-trace-pins.json](results/historical-trace-pins.json)。[cost-ranking.csv](results/cost-ranking.csv) 逐轮给出 inclusive/exclusive、调用数、原始 trace 路径，以及 B 的行号或 C/D 的 costs 数组下标和 span_id；排序只用 exclusive。

B 对全部已结束 span 按同一 thread/task 的直接子调用扣除，验证父子区间与非负残余；范围是整份 trace，包含记录到的收尾。C/D 保持原 P6 的生产开始至测量截止窗口，剔除未完成调用；只扣 require_active、runtime.state、workspace.verify、store.commit、fsync 五类边界，**exclusive 仍包含未包装子调用及锁等待**。两者粒度和测量开销不同，不能横向相减。P5 无成本 span，只提供锁竞争和进度背景。

下表为每组 3 轮的描述性中位数（秒）；C/D 同名调用先在逐轮合并 persistence/SSE，随后取中位数，不代表单线程墙钟：

| 原实验 / 速率 | exclusive 成本排名（前五） |
|---|---|
| P4 B / 20/s | storage.decode_json 109.834；store._index_research_events 21.599；path.read_bytes 12.386；workspace.read 8.727；model_validate.ResearchState 7.302 |
| P4 B / 5/s | storage.decode_json 188.218；store._index_research_events 40.603；path.read_bytes 23.497；workspace.read 16.138；model_validate.ResearchState 11.686 |
| P6 C / 20/s | runtime.state 79.731；workspace.verify 65.703；store.commit 26.847；fsync 2.580；require_active 0.014 |
| P6 C / 5/s | runtime.state 185.214；workspace.verify 156.162；store.commit 60.855；fsync 6.175；require_active 0.030 |
| P6 D / 20/s | runtime.state 81.489；workspace.verify 63.315；store.commit 26.606；fsync 2.489；require_active 0.014 |
| P6 D / 5/s | runtime.state 185.085；workspace.verify 156.077；store.commit 61.006；fsync 5.675；require_active 0.031 |

B 的细分证据把 JSON decode、事件索引和对象读取相关处理排在 fsync 前。P6 则将时间定位到状态读取、全工作区 verify 与提交；runtime.state 的残余不能叫纯 model_validate，更不能叫 CPU。fsync 本身并非唯一或最大的观测成本。P4 已证明完整追踪明显降低进度，本轮未把它当作零开销绝对成本；P6 所有正式 C/D 都 unfinished，也不能据此前缀成本推算完整排空时间。

[counters.csv](results/counters.csv) 保存全部逐轮计数。下面列组内中位数：B 为实际 file.read 返回字节（含会话、对象、临时文件回读），不是物理磁盘读取；B 有 object/session/temporary 分列。C/D 原 trace 没有字节或 object.read 包装，总读取量标为未知，仅给出“已完成 verify × 固定引用闭包”的推导下界；不能将下界冒充直接观测或总量。P5 的 verify/fsync 等未记录，同样保持空值。

| 原实验 / 速率 | 实读字节 / 推导对象字节下界 | 对象读取 / 推导下界 | verify | 完成提交 | fsync | 外层锁等待秒 |
|---|---:|---:|---:|---:|---:|---:|
| P4 B / 20/s | 9,731,782,648 | 209,440 | 1,190 | 238 | 952 | 0.032 |
| P4 B / 5/s | 16,336,896,343 | 388,960 | 2,210 | 442 | 1,768 | 0.047 |
| P6 C / 20/s | ≥ 2,239,483,334 | ≥ 175,472 | 997 | 166 | 664 | 43.677 |
| P6 C / 5/s | ≥ 4,894,517,738 | ≥ 383,504 | 2,179 | 363 | 1,452 | 99.887 |
| P6 D / 20/s | ≥ 2,228,252,224 | ≥ 174,592 | 992 | 165 | 660 | 43.864 |
| P6 D / 5/s | ≥ 4,883,286,628 | ≥ 382,624 | 2,174 | 362 | 1,448 | 99.543 |

C/D 下界依据固定 176 个不同引用对象、每次 verify 读取 2,246,222 字节，及原运行 manifest/对象不变验收；不含未结束 verify 或其他读取。P6 计数跨两个 actor，完整细分见原 selected-costs.csv 与本轮 CSV。B 锁等待涵盖原包装锁，C/D 涵盖 map/conversation，均只计 depth=0 的已完成获取；尚未拿到锁的等待另列 pending_locks。锁等待与父 span 已有重叠，多个线程也有并行；**不把锁等待、CPU、fsync 或 exclusive 残余相加当墙钟，不用 wall−CPU 估磁盘时间**。Python file.read/fsync 耗时都不等于物理设备服务时间。

## 固定样本微观探针

相同 P3 seed：1383 历史事件、130 manifest 项、176 引用对象，会话原始文件 2,052,611 字节。decode 使用预读 bytes；model_validate 使用预解码 research dict；verify 使用预校验 ResearchState；额外 session_read 单独观察返回字节。每项先预热一次，再串行测 10 次 perf_counter_ns，并记录 process_time_ns；计数包装放在额外的不计时调用，避免污染 10 个时长。原子探针直接调用真实 atomic_write，只写新临时目录：ensure_directory 两次目录同步 → 写入/flush/文件 fsync → 临时文件回读比较 → replace → 目录 fsync，共 4 次 fsync；目标父目录已存在。无模型、embedding、数据库或外部网络调用。复用进程内 OfflineGuard，不能称 OS 沙箱；requests 的本机 IPv6 导入探测在 guard 安装前，与 P4–P6 一致。

| 操作 | 中位 ms | 最小～最大 ms | 独立计数调用 |
|---|---:|---:|---|
| session_read | 0.105 | 0.095～0.192 | 2052611 读取字节 / 0 对象读取 / 0 verify / 0 fsync |
| session_decode | 16.796 | 16.094～17.415 | 0 读取字节 / 0 对象读取 / 0 verify / 0 fsync |
| state_model_validate | 0.694 | 0.626～0.859 | 0 读取字节 / 0 对象读取 / 0 verify / 0 fsync |
| workspace_verify | 24.342 | 23.035～33.778 | 2246222 读取字节 / 176 对象读取 / 1 verify / 0 fsync |
| atomic_write | 12.771 | 11.668～16.707 | 2052611 读取字节 / 0 对象读取 / 0 verify / 4 fsync |

原始 290 个计时样本和 CPU 时间见 [samples.csv](results/samples.csv)，分布见 [micro-summary.csv](results/micro-summary.csv)，计数/同步顺序见 [micro-census.csv](results/micro-census.csv)。10 次样本的 nearest-rank p95 即最大值，只作描述。独立操作不能相加还原 B/C：真实链路重复读取、校验、提交，还受锁、GIL、SSE 投影、排队和追踪影响。本轮没有重跑完整 B/C 端到端实验。

## 两个独立规模变量（synthetic）

冻结输入缺少可用的早期完整阶段会话快照，不能把成果中的 graph_checkpoint 对象当作完整会话/账本快照。选择明确标记 synthetic 的增量夹具，**没有删任何原 manifest 项或原引用对象**：复制完整工作区，在原状态外追加 0/130/390 个合法 operation_output，每个含约 4KiB 固定 ASCII payload 与 ordinal，原状态全部保留；state.model_validate 验证 manifest/plan/ledger/receipt/DAG 引用闭包，workspace.verify 校验所有引用对象哈希与 JSON。精确新增项、哈希和事件构造规则见 [fixture-differences.json](results/fixture-differences.json)，会话和状态哈希、字节数见 [fixtures.json](results/fixtures.json)。这是合法结构的人工附加负载，不是原任务阶段演化结论。

对象实验保持 1383 事件、计划/账本/原对象不变，改变引用对象数；小/中/大使用同一个预建目录、保留 566 个物理对象，未引用对象不清理，verify 不枚举目录。因此结论针对“被引用并校验的成果规模”，没有测目录中孤立文件数量。事件实验保持 research dict、130 manifest、176 引用对象及对象字节完全相同，仅复制末条事件、递增连续 seq；这些 synthetic 事件只作为整文件解码负载，不宣称真实业务执行历史。两组都用相同 compact encode_json 序列化（小样本为 1,362,045 字节），与真实固定 seed 的 pretty JSON 有别；只在各组内比较，不将格式差异归因规模。

所有组每个操作也是预热 1 次 + 测量 10 次。下表均为中位毫秒：

| 轴 / 夹具 | 事件 | manifest / 引用对象 | 会话字节 | verify 读取字节 | decode ms | model_validate ms | verify ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| objects-small | 1383 | 130 / 176 | 1,362,045 | 2,246,222 | 14.780 | 0.648 | 23.876 |
| objects-medium | 1383 | 260 / 306 | 1,396,105 | 2,784,442 | 15.056 | 0.923 | 29.518 |
| objects-large | 1383 | 520 / 566 | 1,464,225 | 3,861,102 | 16.126 | 1.476 | 39.230 |
| events-small | 1383 | 130 / 176 | 1,362,045 | 2,246,222 | 14.534 | 0.691 | 24.602 |
| events-medium | 2766 | 130 / 176 | 1,832,265 | 2,246,222 | 19.231 | 0.677 | 24.441 |
| events-large | 5532 | 130 / 176 | 2,772,705 | 2,246,222 | 31.164 | 0.684 | 24.072 |

在这些 warm-cache 人工夹具中，引用对象增加带来 verify 调用内对象读取次数/字节与中位耗时增加；不是严格线性证明，也没有隔离“manifest 遍历”和“对象总字节”的独立贡献。事件增加使整文件 decode 成本增加，verify 仍读取相同闭包、时间基本持平；model_validate 的输入未变，时间也基本稳定。说明“事件历史”和“成果规模”是不同成本变量。尚不足证明真实任务所有阶段的增长曲线，也不证明已实现性能优化。

## 验证、失败与未验证边界

- `verify.py` 通过：290 个样本 / 29 个操作、10 次重复、七组状态及对象闭包、30 个历史轮次引用闭包、单变量不变量、I/O 计数、来源与文件哈希。执行期核对原子同步顺序和完整写后字节，初末复核 P1 原件/业务代码 pins、P2/P3/P5/P6 脚本及只读 seed 文件清单。
- 定向 `pytest -q tests/test_research_workspace.py tests/test_research_state.py`：78 passed（5.43 秒）。默认 `init.sh check` 退出 2，既有 data/curated、data/verified 的 trailing whitespace 使其在 pytest 前退出；[check.log](results/check.log) 与完整压缩日志 [check.log.gz](results/check.log.gz) 保留，不修改用户数据来通过门禁。没有跑全量 pytest、前端或真实集成。
- 首次探针复制了只读 seed 目录权限，创建 synthetic 对象时 PermissionError；[失败日志](results/first-probe-failure.log) 保留。仅修正后续新副本目录权限，在新目录完整重跑后通过；失败轮不计入最终统计。最终临时夹具在 `/tmp/aika-p7-20261208-b`，可能被系统清理；仓库保留输入差异、哈希、原始样本、汇总及脚本。
- 未验证：冷缓存、慢磁盘、其他设备/文件系统及挂载选项、跨文件系统 replace、新建多层父目录同步、多进程服务、真实代理/公网/浏览器、长时间生产负载和付费服务。当前 warm-cache 数字不是生产上限，fsync 的实际设备持久性未做断电验证。
- P5/P6 原始读取字节和对象读取总数没有追踪，本轮只提供可核查下界；无法补成历史实际观测。微观计数与 synthetic 结果不替代 B/C 端到端验收。没有将 P6 unfinished 改为 completed，也没有修复 partial 发布冲突。

## 复现

在仓库根目录执行（输出目录必须新建，原始 P1–P6 临时目录需仍存在并通过 pins）：

```bash
.venv/bin/python plan/archive/perf-p7/analyze.py --out /tmp/aika-p7-derived-new
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/perf-p7/probe.py --out /tmp/aika-p7-probe-new
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/perf-p7/verify.py
.venv/bin/python plan/archive/perf-p7/report.py
```

analyze 可在新目录重建历史成本表；probe 在新临时目录生成新一轮结果，不覆盖本次样本。verify/report 默认读取仓库已保存 results；verify 还需本次 `/tmp/aika-p7-20261208-b` 的夹具。新运行结果应另存并调整验证入口，不改写本轮历史证据。未提交或推送；features/DECISIONS 不变。
