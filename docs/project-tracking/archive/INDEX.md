# Harness V1 归档索引

本目录保存 2026-11-30 Lightweight Harness V2 重构前的规则与状态全文（取自 `main`），用于对照与追溯。**归档只读**：不要修改，也不要把它当作当前规则。

| 文件 | 原路径 | 内容 |
| --- | --- | --- |
| [AGENTS-root-20261130-v1.md](AGENTS-root-20261130-v1.md) | `AGENTS.md` | V1 根入口：WIP=1、先写验收合同、开发与独立审查分离 |
| [AGENTS-tracking-20261130-v1.md](AGENTS-tracking-20261130-v1.md) | `docs/project-tracking/AGENTS.md` | V1 接手规则与验证要求 |
| [QUALITY-20261130-v1.md](QUALITY-20261130-v1.md) | `docs/QUALITY.md` | V1 质量与验证边界 |
| [HANDOFF-20261130-v1.md](HANDOFF-20261130-v1.md) | `docs/project-tracking/HANDOFF.md` | V1 交接全文（截至 2026-11-28） |
| [PROGRESS-20261130-v1.md](PROGRESS-20261130-v1.md) | `docs/project-tracking/PROGRESS.md` | V1 进度全文（逐次交付记录） |
| [DECISIONS-20261130-v1.md](DECISIONS-20261130-v1.md) | `docs/project-tracking/DECISIONS.md` | V1 决策全文（D-001～D-014） |
| [features-20261130-v1.json](features-20261130-v1.json) | `docs/project-tracking/features.json` | V1 清单全文（含 `history`/`acceptance_contract` 与任务转换历史） |
| [task_gate-20261130-v1.py](task_gate-20261130-v1.py) | `docs/project-tracking/task_gate.py` | V1 门禁（检查 WIP、转换历史、验收合同） |
| [init-20261130-v1.sh](init-20261130-v1.sh) | `docs/project-tracking/init.sh` | V1 入口（含 `verify-task` 串行封存） |

## 说明

- 本目录**未跟踪**（untracked），不影响仓库内容；不需要时直接删除即可，相应版本仍可从 `main` 取回。
- Harness V1 的审查报告仍在仓库里：`docs/project-tracking/AUDIT.md`、`REVIEW.md`、`REVIEW-02.md`，未归档、未改动。
- 需要复现旧状态时用 `git show <commit>:<path>` 或独立 `git worktree`，不要回写当前工作树。
