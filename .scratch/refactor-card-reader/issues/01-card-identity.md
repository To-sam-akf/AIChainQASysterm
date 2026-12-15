# 01: 证据卡身份、出处与归属读取器

**What to build:** 证据卡的正文、字段读取、引用编号与排序、来源类别、公司归属与范围过滤由一个命名 module 提供；九个单股分析模块改用该 module，旧私有入口、四份引用排序副本与无人使用的 `aliases` 参数消失，行为逐字不变。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] 新增证据卡读取 module 与 `ResearchScope`，迁移身份/出处/来源分类/公司归属/有序引用；`ai_business` 的读卡私有名不再被其它模块引用，`classify_source` 更名 `source_class`，四份引用排序收为一份；八个 `analyze_*` 不再接收 `aliases`。
- [ ] 写入固定语料的保真测试，钉住八个确定性小节正文与结构化结果；迁移前后逐字一致，所有既有测试（仅 import 与改名/删参调整）通过。
- [ ] 通过会话入口演示行为不变并记录验收证据：勾选本卡、追加 Comments、更新 `ARCHITECTURE.md` / `QUALITY.md`，登记新测试模块。

[技术规格](../spec.md) · [任务索引](../README.md)
