# 期间与金额词表

[技术规格](spec.md) · 起始任务为 01。直接依赖以卡片为准。

| 任务 | 直接前置 |
| --- | --- |
| [01 期间与金额词表模块与单元测试](issues/01-period-amount-module.md) | 无 |
| [02 调用方迁移、私有引用收口与严格保真](issues/02-consumer-migration.md) | 01 |
| [03 同句多科目金额绑定修复（缺陷②）](issues/03-multi-subject-binding-fix.md) | 02 |

来源：架构扫描候选 04（`/tmp/architecture-review-20261215-055427.html`），扫描基线提交 `bf88bc6`；规划固定点 `5f73434`（D-071 批次收尾）。严格保真：不统一“不可比”文案、不改 D-064 判定、不做跨币种汇率换算；缺陷②经用户确认在卡 03 修复，缺陷①（同年不同季度）保留为后续独立工单；`_format_number`、`_caliber_text`、`_metric` 3 处跨模块私有引用保留并记录归属。决策记录见 `DECISIONS.md` 的 D-072，术语见 `GLOSSARY.md` 的“披露期间”“披露金额”“可比性”。
