# 单股研究台账

[技术规格](spec.md) · 起始任务为 01。直接依赖以卡片为准。

| 任务 | 直接前置 |
| --- | --- |
| [01 研究台账模块与固定语料保真](issues/01-research-ledger-module.md) | 无 |
| [02 runner 接入、测试链迁移与诊断投影收口](issues/02-runner-wiring.md) | 01 |
| [03 `_metric` 私有引用收口与边界断言](issues/03-metric-entry.md) | 02 |

来源：架构扫描候选 03（`/tmp/architecture-review-20261215-055427.html`），扫描基线提交 `bf88bc6`；规划固定点 `39e5cb5`（候选 04 批次收尾）。本批只做候选 03 与已确认的 `_metric` 收口：严格保真，不修缺陷①，不混入候选 05/06；决策记录见 `DECISIONS.md` 的 D-073，术语见 `GLOSSARY.md` 的“单股研究台账（research ledger）”。
