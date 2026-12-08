# 改进执行 p1：固定范围与未优化实现基线

日期：2026-12-08。模式：Explore。完成隔离、备份、新驱动及12轮B/C基线采集；9轮保护超时截尾。没有实施业务优化或新发布合同。

## 项目与冻结身份

AIKA以证据驱动AI算力投研，LangGraph编排、FastAPI/SSE输出、React展示；会话JSON是进度权威，工作区为不可变引用对象。先提交再发送、完整对象检查、真实fsync与attempt/revision隔离保持。

- HEAD：`e79bd08484c3e03675fb3532e1701ee096ee741f`；含用户既有未提交改动，以工作区源码快照和哈希为基线。
- 执行根：`/home/sanmu/.codex/experiments/aika-persistence-p1-20261208T041904539568Z`；正式轮：`/home/sanmu/.codex/experiments/aika-persistence-p1-20261208T041904539568Z/runs/p1-1796703648828909289`。备份位于执行根 `backup/`，完整恢复核对在 `restore-check/`，没有硬链接或覆盖原件。
- config SHA-256：`014259d560073b743ac68473463e8bde6f3819bd7630b91e1f911eb26898c5ed`。源码、驱动、输入和备份清单分别固定；历史代码pins未关闭。原脚本及历史P1～P9含失败轮全部保持。
- 原输入1811片/2903字符，seed1383事件/130 manifest/176引用对象。4636字符核查报告单独哈希，不作为性能输入、不补齐SSE。
- `fixtures/synthetic/`为显式新任务；`fixtures/historical-defect/`为历史原任务独立副本，未新增审计、未发布、未改合同。新合同正确性待后续步骤。

## 调度与计量

20/s、5/s各按BC/CB/BC，12正式轮；四轮8片预热、三轮60秒idle，另六轮含0.15秒截尾的保护探针独立保存，不混入正式统计。每轮全新P3副本，warm-cache不清缓存，绝对生产计划与原队列；180/422秒上限不延长。

P5轻量计时包装对等复用，新增同步调用计数，因此本次与未来同驱动同期比较，不能把与历史P5的时间差单独归因为业务优化。perf_counter_ns、前后各11次IPC校准、50ms事件循环心跳；setup/历史追平不计生产时长。调用计数区分setup及生产后至dump，截尾到进程终止可能有额外操作；原始trace保留，时间统计按截止边界筛选。锁等待、嵌套调用与并发时间不相加为墙钟。

| 片/s | 组 | 次 | 状态 | 实际生产秒 | 排空秒/下界 | 磁盘新增字符 | SSE字符 | 心跳p95毫秒 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 20 | B | 1 | unfinished | 90.500 | >=89.504 | 2808 | N/A | 13.494 |
| 20 | B | 2 | unfinished | 90.500 | >=89.504 | 2821 | N/A | 15.493 |
| 20 | B | 3 | unfinished | 90.503 | >=89.498 | 2720 | N/A | 16.761 |
| 20 | C | 1 | unfinished | 90.501 | >=89.502 | 557 | 553 | 980.067 |
| 20 | C | 2 | unfinished | 90.505 | >=89.497 | 563 | 557 | 992.888 |
| 20 | C | 3 | unfinished | 90.500 | >=89.505 | 551 | 549 | 987.975 |
| 5 | B | 1 | completed | 362.034 | 0.835 | 2903 | N/A | 10.341 |
| 5 | B | 2 | completed | 362.004 | 0.866 | 2903 | N/A | 10.562 |
| 5 | B | 3 | completed | 362.007 | 1.398 | 2903 | N/A | 11.432 |
| 5 | C | 1 | unfinished | 362.003 | >=60.005 | 1160 | 1159 | 1126.051 |
| 5 | C | 2 | unfinished | 362.005 | >=60.000 | 1103 | 1101 | 1138.588 |
| 5 | C | 3 | unfinished | 362.002 | >=60.000 | 1134 | 1134 | 1124.296 |

冻结[config](results/config.json)、[summary](results/summary.csv)、[trace](results/trace.json)与[验证记录](results/validation/results.json)可直接复核。完整排空与消费比较的逐组样本数、诊断见[diagnosis.json](results/diagnosis.json)；不足双方各三次的完整样本为 not_evaluable，截尾下界不代入完整中位。summary.csv含队列、锁等待/持锁、capture/投影、提交与心跳；每轮call-counts.json的状态读取/对象读取/校验/提交/fsync/来源检查调用数另完整收录在trace.json，setup仅计数器安装后部分；event-latencies.csv在执行根正式轮目录保留逐事件SSE分段。trace.json关联原始文件哈希、原始计数及截尾状态。

## 安全与验证边界

完整备份、恢复目录、历史副本及P3引用闭包通过；5/s三轮B的2903字符全量持久化通过，全部正式C仅前缀通过；短输入C另有三方全文核对，不替代正式1811片全量验收。历史事件/预算/计划/manifest/对象、seq/event_id/revision链核对通过。12项负向防护测试的故意拒绝独立于正式计数；正式轮模型、embedding、数据库、外网调用与尝试均0，仅允许本轮独占localhost HTTP。

沿用旧驱动requests导入期的本机IPv6能力探针，安装guard前可能临时bind但不发送请求；正式阶段仅使用独占测试端口。这是进程级guard，不是OS沙箱；SnapshotSources仅声明冻结fixture来源假设，不证明真实资料仍有效。未测浏览器、代理、生产部署、断电恢复或真实外部服务，不用离线结果替代真实集成。

首次prepare因不存在的tests/__init__.py失败；已修正并在新根重新准备，失败根 `aika-persistence-p1-20261208T040901635809Z` 保留，不作为样本。第一版驱动的根 `aika-persistence-p1-20261208T040932954299Z` 在计数器信号重入问题自检后受控中止，所有成功及中止轮保留，不混入最终基线。第二版使用RLock并新增SIGTERM重入反例。默认check退出2，既有data空白阻断于pytest之前；完整日志另存validation/，不记作通过。状态/工作区定向测试78 passed（4.88秒），新驱动12项安全/信号/完整性反例通过，4轮预热及6轮探针核对通过；完整日志压缩保存在results/validation/。未提交或推送，未启动/重启现有服务。
