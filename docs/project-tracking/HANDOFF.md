# 当前交接

更新时间：2026-11-30（Lightweight Harness V2）。本文件只保存最新状态；Harness V1 的旧规则与旧交接全文见 [archive/](archive/INDEX.md)。

## 当前目标

1. 把 Harness 从“阶段合同 + 独立审查 + 重复封存”改为轻量模式。
2. 把先前遗留的 RR-01 实验内容从本分支移除（该实验已迁到 `rr01/fix-qualitative-income-p2-20261130`）。

- 模式：Strict（改动约束任务执行、门禁，并删除大量历史文件）
- 状态：两项都已完成并验证，等用户复核

## 已完成

### Harness V2

- 根 [AGENTS.md](../../AGENTS.md)：目标级授权；Explore / Standard / Strict 三档；保留安全约束；普通任务不再要求独立合同、独立复审、多份证据封存。
- [docs/project-tracking/AGENTS.md](AGENTS.md)：保留全部架构约束，去掉 WIP=1、先写合同、强制独立审查。
- [QUALITY.md](../QUALITY.md)：按模式定义验证强度；区分阻断缺陷与技术债务；数据库与评测安全边界不变。
- [task_gate.py](task_gate.py)：只校验 ID 唯一、依赖存在且无环、状态合法、blocked 有原因、done 有证据、risk_mode 合法；删除 WIP、转换历史、`acceptance_contract`。
- [init.sh](init.sh)：移除 `verify-task`；`check` = task-gate + `git diff --check` + 定向回归，`web/` 有改动才 lint/build；新增 `web-check`。
- [features.json](features.json)：删除重复证据字段，改为结论 + 指针；任务新增 `risk_mode`。
- [DECISIONS.md](DECISIONS.md)：新增 D-018，逐条列出被替代的 V1 规则。

### 移除 RR-01

- 撤销 checkpoint `f0758d3`（原 HEAD）：删除 527 个新增文件（RR-01 审查/证据/合同、`aika/agents/research_review.py`、9 个 `test_rr01_*`、bad-case 分析、CE 计划、checkpoint 清单、`goldfish_review_report.md`），还原 30 个修改文件（`aika/api.py`、`aika/langgraph_runner.py` 等业务代码，README、.gitignore、compose、scripts），还原 5 个 `data/curated` 重命名。
- 工作树内容现在等于 `main` + 上面的 Harness V2，共 11 个文件不同。
- RR-01 实验完整保留在分支 `rr01/fix-qualitative-income-p2-20261130`（提交 `7007de6`，worktree `/home/sanmu/AIQASYS-rr01-p2`）。
- 索引已同步：`data/curated/*` 重新纳入跟踪（`main` 的 `.gitignore` 用 `data/*` 忽略它们，普通 `git add` 会漏掉，已用 `git read-tree main` 恢复）。

## 验证（本次实际运行）

工作目录 `/home/sanmu/AIQASYS`，分支 `checkpoint/rr01-offline-20261130`，未提交、未推送。

| 命令 / 检查 | 结果 |
| --- | --- |
| `git diff --stat main` | 只有 11 个 Harness V2 相关文件（+285 / −334） |
| `git diff --cached --stat main` | 同上；暂存区与工作树一致 |
| `git status` | 0 项未暂存；569 项已暂存（= 撤销 RR-01 + Harness V2）；未跟踪仅 `docs/project-tracking/archive/` |
| `init.sh check` | 退出 0：task-gate、`git diff --check`、定向回归 38 passed；`web/` 无改动，跳过 lint/build |
| `pytest -q`（全量） | **554 passed, 3 skipped**（20.29s） |
| `pytest -q tests/test_task_gate.py` | 4 passed |
| `bash -n docs/project-tracking/init.sh` | 退出 0 |
| `grep -r research_review` | 无残留引用 |
| 门禁负例：清单里 H02 改成 H01 | 退出 1，报 ID 不唯一、依赖环、未知依赖 |
| 门禁负例：两个 in_progress、无合同、无 history | 退出 0，确认 V1 约束已取消 |
| 文档相对链接检查 | 32 条，0 断链 |

未运行：前端 lint/build（`web/` 未改动）、`e2e`、`eval-smoke`。

## 下一步

1. 用户复核 Harness V2 口径，以及“已暂存”的范围（若同意即提交，不同意可 `git restore --staged .`）。
2. 需要时再开新的实验或功能任务；正式对照与付费运行前单独确认预算。

## 阻断

无。真实 LLM / embedding / PostgreSQL / 浏览器链路与正式量化对照属“未验证”，不是阻断项，需要时再安排。

## 本次未做

未改投研业务逻辑（RR-01 相关代码删除属于撤销，不是改写）、未调用付费模型、未提交、未推送。
