# 渲染器核验 interface（研究行词表）

[技术规格](spec.md) · 起始任务为 01。直接依赖以卡片为准。

| 任务 | 直接前置 |
| --- | --- |
| [01 研究行词表与格式函数模块](issues/01-research-rows-module.md) | 无 |
| [02 八节 renderer 迁移到研究行](issues/02-renderer-migration.md) | 01 |
| [03 契约测试收敛与文档收尾](issues/03-test-contract-and-docs.md) | 02 |

来源：架构扫描候选 05（`/tmp/architecture-review-20261215-055427.html`），扫描基线提交 `bf88bc6`；规划固定点 `773a8a4`（候选 03 批次收尾）。本批只做候选 05 与 D-072/D-073 记在其名下的 2 处格式引用收口：严格保真（八节正文、结果、诊断、引用顺序与缺口措辞逐字不变），新增研究行词表 `aika/research_rows.py` 并迁移八节 renderer，收口 `format_number`/`caliber_text`，8 个手抄 `verifiable_and_publishable` 测试收成 1 个固定语料契约测试并保留 judgment 无风险证据边界用例；核验层不改，不修时间容忍度与缺陷①，不混入候选 06。决策记录见 `DECISIONS.md` 的 D-074，术语见 `GLOSSARY.md` 的“研究行（research row）”。
