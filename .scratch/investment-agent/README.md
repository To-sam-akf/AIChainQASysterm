# 单股研究任务

[首期技术规格](spec.md) · 初始可开工任务为 01。各任务的直接依赖以卡片为准。

| 阶段 | 任务 | 直接前置 |
| --- | --- | --- |
| 研究基础 | [01 单股研究入口](issues/01-entry.md) | 无 |
| 研究基础 | [02 分析时点与证据过滤](issues/02-as-of.md) | 01 |
| 投资分析 | [03 公司业务与 AI 关联分析](issues/03-business.md) | 02 |
| 投资分析 | [04 财务分析与确定性计算](issues/04-finance.md) | 02 |
| 投资分析 | [05 行业景气分析](issues/05-industry.md) | 02 |
| 投资分析 | [06 大盘环境分析](issues/06-market.md) | 02 |
| 投资分析 | [07 竞争与成长分析](issues/07-growth.md) | 03 04 05 |
| 投资分析 | [08 估值依据分析](issues/08-valuation.md) | 04 |
| 研究判断 | [09 投资研究结论与多空情景](issues/09-judgment.md) | 06 07 08 |
| 研究判断 | [10 用户投资框架接入](issues/10-framework.md) | 09 |
| 研究判断 | [11 完整报告发布与恢复](issues/11-publication.md) | 09 |
| 综合验收 | [12 单股研究端到端验收](issues/12-acceptance.md) | 10 11 |
