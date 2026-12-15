# 02: runner 接入与 append/heading 导出收口

**What to build:** `_verify_answer_node` 的正常 strip/append 与核验失败重建后的兜底补追加改为调用组合 module（正常一次 `compose_research_answer`，兜底一次 `ensure_research_sections`）；八个 `analyze_*` 仍按原顺序调用，diagnostics 手工投影与各节 `model_claims_removed` 数值不变。八个 section module 删除 `append_*_section`、heading 改为私有（render 首行仍是 heading，七个 `section_title` 值逐字不变，`ai_business` 结果不新增 `section_title`），不保留兼容再导出；runner 与组合 module 不再出现 heading 字面量。严格保真由既有会话入口测试与新增导出缺席/兜底断言钉住，并更新架构与质量批次文档。

**Blocked by:** [01 组合 module 与固定语料组合保真](01-composition-module.md)

**Status:** ready-for-agent

- [ ] `_verify_answer_node` 正常路径调用一次 `compose_research_answer`、核验失败重建后的兜底调用一次 `ensure_research_sections`；八节分析计算仍按原顺序，diagnostics 的键、顺序、投影与 `model_claims_removed` 数值不变；资料缺口、覆盖限制、核验、发布与 trace 未改；无研究范围分支不调用组合函数。
- [ ] 八个 section module 删除 `append_*_section` 且无兼容再导出；heading 改为私有，render 首行与七个 `section_title` 值逐字不变，`ai_business` 分析结果不新增 `section_title`；`analyze_*`、`render_*`、`strip_*_claims` 保留且行为不变；仓库内无 `append_*_section` 残留、无公开 `SECTION_TITLE`、runner 与组合 module 无 heading 字面量。
- [ ] `tests/test_section_composition.py` 追加“不再导出 append/heading”断言与会话级核验失败兜底回归（按规格口径；若该路径无法稳定触发，记录原因并确认兜底由 `ensure_research_sections` 单测覆盖）；既有测试断言不变全部通过，定向测试与 `git diff --check` 通过；更新 `docs/ARCHITECTURE.md` 与 `docs/QUALITY.md` 本批记录；勾选验收项，在 Comments 记录行为、命令、测试计数与未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)
