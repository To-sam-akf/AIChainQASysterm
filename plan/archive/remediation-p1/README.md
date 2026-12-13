# 改进执行 p1：隔离与未优化实现基线

这是2026-12-08改进步骤p1的新实验入口，与历史性能P1～P9分开。结果见 [report.md](report.md)，当前执行根见 [execution-root.txt](execution-root.txt)。不实施p2之后的业务优化，不升级历史任务合同，不调用真实服务。

AIKA研究由LangGraph编排，经FastAPI/SSE提供给React。会话JSON是进度权威，工作区保存不可变哈希对象；预算、receipt、attempt/revision、来源投影和先保存后发送是本实验保留的边界。

Git提交中原始fixture和两份含CSV原文的check日志保留在本机，具体见[Git发布范围](GIT-PUBLICATION.md)。

## 驱动与数据身份

- `prepare.py`先记录HEAD、暂存/未暂存二进制diff、未跟踪文件状态和历史全量清单，再完整复制会话/工作区、历史source及P3 seed。普通复制、逐文件回读及不同inode检查；独立restore-check验证可读取与引用闭包。没有复制密钥环境文件。
- `driver.py`、`replay_fixture.py`、`isolation.py`、`p5_guard.py`、`analyze.py`由旧P3/P5逻辑派生，作为新版本独立保存。旧脚本未改。`pins.py`核验新config、源码快照、驱动、fixture和180项原件，不能用关闭旧verify_pins的方式测试新实现。
- `counts.py`新增对等调用计数；`verify.py`核对备份、引用闭包及初末历史清单；`selftest.py`在独立进程/新副本做12项失败反例，故意拒绝不混入正式调用数。
- 性能使用同一1811片/2903字晚期P3 seed；seed原有正文不计入新增正文。4636字核查报告另存哈希。Synthetic任务没有真实研究或新合同审计，历史缺陷副本保留原历史身份，不补造决策。
- 各fixture独立目录，`freeze_fixtures.py`在正式轮前生成独立哈希清单并设为只读。源码、备份和P3输入只读，可写运行副本每轮重建。

## 复现

从仓库根执行；准备程序始终创建新目录，已有结果不会覆盖。依赖使用已有`.venv`，不自动安装、不迁移数据库。

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p1/prepare.py
task_root=$(cat plan/archive/remediation-p1/execution-root.txt)
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/verify.py"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/selftest.py"
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/driver.py" drive --warmup
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/driver.py" drive --probe
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p1/freeze_fixtures.py "$task_root"
flock -n "$task_root/execution.lock" env PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/driver.py" drive
```

分别使用各命令打印出的全新运行目录执行分析；不要把warmup/probe路径当正式轮路径。复现时先核验预热及探针通过，再启动正式轮；缺原始输入、哈希漂移或防护失败立即停止该样本。

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/analyze.py" /绝对路径/本次运行目录
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python "$task_root/verify.py" --final
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/remediation-p1/freeze_fixtures.py "$task_root"
```

正式调度为先三次60秒idle，再20/s和5/s各BC/CB/BC；12正式轮最坏约60分钟，另计idle和setup。每轮180/422秒保护上限，独占端口由父进程预绑定并传给子进程；C先追平历史，再开始生产。仅终止本轮子进程，不操作现有服务。

`analyze.py`输出逐轮summary、配对差、逐事件SSE分段及正确性验证。`summarize.py <执行根> <正式运行目录>`在final-integrity通过后生成仓库结果摘要；`results/`存在则拒绝覆盖，重现实验可直接保留在新执行根，不必再次发布仓库摘要。

## 计量与限制

保持原绝对调度、独立生产线程、队列、250ms sink、真实fsync与全部对象校验。两组均使用相同P5轻量包装及调用计数；调用计数区分setup，生产后计数截止到dump，可能包含保护边界到进程退出间的少量工作。原始trace不删，时间统计按截止边界过滤；未完成只提供下界/前缀，不进入完整排空中位。新的驱动有计数开销，与历史轮跨阶段差异不能直接归因于业务优化。

所有业务优化开关关闭。D不运行，64字/100ms仅为后续实验起点；未来通知/线程/关闭期限参数当前为未启用，启用前必须另冻配置。当前baseline要求`allowed_business_code_changes=[]`；后续已授权改动应派生新阶段config及显式文件差异核验，冻结新代码哈希，保留本次config，不修改原脚本或删除哈希门禁。

沿用P9诊断线与范围重叠规则，不是SLA。沿用旧驱动的requests导入期IPv6本机能力探针，在安装guard前可能绑定临时本机地址，不发送请求；正式执行仅用预占端口。防护为进程级guard，非OS沙箱；读取来源使用SnapshotSources的冻结夹具假设，不证明当前真实来源有效。无真实模型、embedding、数据库、外网、浏览器或生产部署验收。

首次准备失败根`aika-persistence-p1-20261208T040901635809Z`与failure.json保留，原因是误读不存在的tests/__init__.py；修正后在新根准备，不算正式样本。默认check的既有data空白阻断如实保留，不为过门禁改用户资料。

第一版驱动的执行根`aika-persistence-p1-20261208T040932954299Z`因自检发现计数器普通锁可能与SIGTERM落盘重入冲突而受控中止，原始已完成及中止轮保留。修正为RLock并增加受控信号测试后，在新根完整重采，不混用版本。
