"""Render P8 conclusions strictly from retained evidence."""
import collections,csv,json
from pathlib import Path
HERE=Path(__file__).resolve().parent;R=HERE/'results'
read=lambda name:json.loads((R/name).read_bytes())
audit=read('audit.json');cut=read('cut.json');reconnect=read('reconnect.json');pub=read('publish.json');execution=read('execution.json')
rows=list(csv.DictReader((R/'correctness.csv').open()))
s='''# P8：正确性、终止边界与发布缺陷（2026-12-08）

模式：Explore。完成历史数据只读核对、独立 D 副本的真实 HTTP SSE 断开/游标重连、真实子进程 SIGKILL 后磁盘回读，以及独立 partial 发布诊断。没有修改业务代码、关闭校验、减少同步或把运行状态伪造成 completed。

## 正确性检查表

审计 P4/P5/P6 权威正式目录及各自权威短探针，共 60 个轮次（含预热、观测开销和 idle）。[correctness.csv](results/correctness.csv) 逐轮保存输入/持久化/接收哈希、字符数、剩余尾部、历史不变量及验收结论；[audit.json](results/audit.json) 给出口径。

| 检查 | 结果与范围 |
|---|---|
| 输入 → 全部新增持久 answer_delta | 完成轮逐字相等且哈希相等；unfinished 只确认输入的已保存前缀，保留不相等的全量哈希 |
| 持久事件 → 客户端新正文 | 每个客户端 seq 对应保存事件，按事件字符长度切分真实 received-prefix，逐片核对内容/类型；拼接哈希核对；完成短输入轮三方相等 |
| A | 只使用原 acceptance 中内存拼接正文的哈希/长度，不要求持久化或客户端；历史原始内存文本未保留，本轮不能重新读取内存 |
| B | 无 SSE 客户端，客户端栏为不适用；不能声称完成三方接收验收 |
| 历史与账本 | 1383 条历史事件逐项一致；预算、计划、manifest 不变；全部 seed 引用对象字节/SHA-256 保持 |
| seq/revision | seq 连续无重复、event_id 唯一；新增事件身份/attempt 一致，revision 单调且连续，base_revision=revision−1，最新 revision 与状态相等；同提交状态事件与正文允许同 revision |
| final | 不使用 final、快照或最终 answer 覆盖全文修补中间差异；新增持久 answer_delta 自身须与新增 answer 后缀一致；客户端无异常/缺号/意外快照 |
| 外部调用 | 每个历史 worker 的 guard 计数重新读取为零；本轮隔离 worker 也为零，localhost HTTP 单独记录 |

历史分组验收如下（保留预热/正式/短探针的目录区别，不能将短输入通过升级为正式全量通过）：

| 目录 | 组 | 轮次 | 核对结果 |
|---|---|---:|---|
'''
groups=collections.defaultdict(list)
for row in rows:groups[(row['phase'],row['group'])].append(row)
labels={'A memory hash passes (recorded acceptance; raw memory not retained)':'原记录内存哈希通过','prefix only; full correctness NOT accepted':'仅前缀通过/全量不验收','full persisted input passes; no client':'全量持久化通过/无客户端','full selected short input passes':'所选短输入三方通过','idle no mutations':'idle不变'}
for (phase,group),rs in sorted(groups.items()):
    counts=collections.Counter(r['verdict'] for r in rs)
    s+=f'| {phase} | {group} | {len(rs)} | '+'；'.join(f'{labels[k]} {n}' for k,n in counts.items())+' |\n'
s+=f'''
正式 P6 C/D 的 12 轮全部 unfinished；P5 正式 C 的 6 轮也全部 unfinished。保存前缀与收到前缀各自正确，不等于完整输入已交付。D 的同窗口进度收益仍只能按 P6 的前缀指标解释，**尚不能评为完整交付可用方案**。没有发现已观察前缀丢字、重复、改历史或降低安全保证；尚未覆盖的完整尾部不能以此推定通过。

## 两份不同的验收文本

| 文本 | Unicode 字符数 | SHA-256 |
|---|---:|---|
| 原始 answer 流输出，1811 个内容片段 | {audit['full_original_text']['chars']} | {audit['full_original_text']['sha256']} |
| 核查后的 final_result 报告 | {audit['verified_report']['chars']} | {audit['verified_report']['sha256']} |

性能重放只比较前一份 2903 字符，不把 4636 字符的核查摘录报告当作输入，也不把两者长度差算成丢失分片。历史已有 answer/事件不是新增正文；所有持久与接收比较只取 seed 之后的 answer_delta，不把原已有 2903 字符重复计入新增。final_result 对象哈希见 audit.json。

## D：实际断开 SSE 后按游标重连

来源为 P6 `02-20-D-1` 的独立完整副本。沿用真实 `conversation_task_events`、ConversationStore、工作区验证和公开投影，通过 uvicorn 与独立进程 HTTP 客户端传输。初始 after_seq=1383；收到 3 条新增事件后关闭 HTTP 连接，再以最后已收 cursor={reconnect['first_cursor']} 建立新 GET，第一条为 {reconnect['second_start']}，最终 cursor={reconnect['last_cursor']}。两段连接合计 {reconnect['client']['rows']} 条新增事件，seq 连续不重不漏。

已保存新增正文 {reconnect['saved_new_chars']} 字符，两段客户端 answer_delta 拼接哈希与磁盘一致：`{reconnect['hash']}`。原始两段 SSE 事件 payload 见 [leg-1.json](results/leg-1.json)、[leg-2.json](results/leg-2.json)，包含 revision，独立核对通过。

GET 前后会话及整个工作区文件清单/字节哈希不变；run_stream、runtime.event、publish 装有拒绝执行哨兵，触发次数 0；模型/embedding/数据库/外网防护计数 0。说明已提交 D 片段在关闭连接后可按游标重放，GET 不启动研究。

这次是**静态已保存前缀**重连：未并行启动生产，也不是完整 2903 字符交付、浏览器重连或真实代理验收。SSE 路由为实验最小 FastAPI 装配，直接调用生产生成器，未经过完整应用 lifespan、鉴权或生产部署。证据：[reconnect.json](results/reconnect.json)。

## D：中止进程后的持久化边界

另一份全新 P3 副本，以真实原始前 64 个片段（99 字符，20/s）通过原 run_stream、D 的 64 字符/100ms 独立定时适配器、原 AST sink/flush、runtime/store、校验与 fsync。消费者处理到第十个 D 输出后，若原 sink 尚有非空 pending_delta 则停在该调用返回后的观察屏障；独立生产线程继续完成全部 64 片段。随后父进程发送 SIGKILL，不调用尾 flush；在进程退出后重新读取副本。

| 观察量 | 字符数 |
|---|---:|
| 已生产输入 | {cut['input_chars']} |
| 最后已提交的连续前缀 | {cut['saved_prefix_chars']} |
| 未提交而丢失的尾部 | {cut['uncommitted_tail_chars']} |
| 其中已进入原 sink 缓冲但未提交 | {cut['sink_pending_lost_chars']} |
| 其中尚未由 sink 接受 | {cut['not_yet_sink_accepted_chars']} |

保存前缀哈希 `{cut['saved_prefix_sha256']}` 与中止前已提交快照一致，历史、预算、manifest 和引用对象不变，seq/revision 符合协议。副本仍为 running，未执行恢复/新模型生成，**不能称完整恢复**。这是受控停在提交之间的边界验证，不是随机中断、mid-fsync 故障或崩溃恢复覆盖；pending/队列只是本轮临时内存状态。精确证据见 [cut.json](results/cut.json)。屏障只用于量化尾部，不作为性能耗时结果。

## 独立诊断：partial 发布冲突

在第三份 P3 副本上，读取原已核查 final_result（4636 字符），直接调用当前真实 `TaskResearchRuntime.publish`。不把 partial 改成 complete，不改计划、不屏蔽校验，不执行检索或模型。

比较项 outcome 是 partial，但所有计划项均 completed、未完成项列表为空。publish 候选将状态置 completed/outcome=partial；[ResearchState 校验](../../aika/research_state.py) 要求 partial 对应至少一个带显式 gap 的 blocked 项，因此提交被拒绝，异常链为：`ConversationConflictError: 研究增量提交无效 ... Partial outcome requires blocked items with explicit gaps` → `ResearchPersistenceError: 研究成果保存失败，已停止后续执行`。

这是**离线复现当前代码缺陷**；没有取得历史现场原始后端异常堆栈，不能将本轮 [current-code-stack.txt](results/current-code-stack.txt) 冒称为历史现场堆栈。会话 JSON 保持逐字节不变，已有成果对象哈希不变；写后引用机制在失败前新增了 {len(pub['new_unreferenced_objects'])} 个未引用 graph 对象，路径保留在 [publish.json](results/publish.json)，没有删除。该发布缺陷与性能流排空分开：正文持久化/接收完成也不会自动证明发布成功；发布失败不能改写正文性能计时结论。本轮未修复缺陷。

## 验证、隔离及复现

- 历史只读审计 60 轮通过各自规定范围；独立 `verify.py` 通过新副本的逐事件内容/revision、磁盘前缀/尾部、原对象、GET 不变和发布异常核对。
- 定向协议/状态/运行器测试：67 passed（40.38 秒）。默认 check 退出 2，既有 data 文件 trailing whitespace 使其未进入 pytest；摘要与完整压缩日志另存。未跑全量 pytest、浏览器、真实服务。
- P1 原始文件哈希/冻结业务代码 pins 在审计及每轮运行初末核对通过；[p1-before.json](results/p1-before.json)、[p1-after.json](results/p1-after.json) 与各 worker guard 计数保留。新增模型/embedding/数据库/真实外网调用 0，仅允许实验独占 localhost HTTP。requests 导入期本机 IPv6 能力探测在 guard 前；防护不是 OS 沙箱。
- 首次探针实际触发包装后的发布异常，但断言错误地只检查外层消息而失败；修正为核对完整异常链。失败轮及一次中间成功轮完整保留在原临时目录，未计入最终中止数字；目录和日志见 [attempts.json](results/attempts.json)。最终权威副本为 `{execution['temporary_root']}`，可能被系统清理，仓库保留审计表、接收事件、堆栈及观察量。未改变任何 P1–P7 结果或用户原数据。

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/perf-p8/audit.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/perf-p8/run.py
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/perf-p8/verify.py
.venv/bin/python plan/archive/perf-p8/report.py
```

需要冻结的 P1–P6 临时证据仍存在。run 每次创建新临时根目录；results 是本轮派生输出位置，复验时应先将整个 plan/archive/perf-p8 复制至另一位置并调整 REPO/HERE 配置，或为输出增加新目标，避免改写本轮已保存结果。未提交/推送，features/DECISIONS 不变，后续 P9 未执行。
'''
(HERE/'README.md').write_text(s)
