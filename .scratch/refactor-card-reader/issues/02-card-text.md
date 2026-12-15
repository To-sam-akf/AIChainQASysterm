# 02: 读卡文本原语归位

**What to build:** 读卡用的句子切分、分句、否定判断与文本清理（连同清理依赖的年份/数字正则）迁入证据卡读取 module；`ai_business` 与借用这些原语的分析模块改用新入口，原私有实现删除，行为逐字不变。

**Blocked by:** [01 证据卡身份、出处与归属读取器](01-card-identity.md)

**Status:** ready-for-agent

- [ ] 文本原语与常量迁入证据卡读取 module，`ai_business` 与相关分析模块从新 module 导入，旧私有实现删除；`ai_business` 私有读卡名在仓库内不再有跨模块引用，剩余跨模块私有引用仅为未纳入本次的期间/单位/行情/指标类。
- [ ] 文本原语补行为用例，保真测试保持逐字一致，所有既有测试通过（仅 import 调整）。
- [ ] 通过会话入口演示行为不变并记录验收证据：勾选本卡、追加 Comments、追加 `ARCHITECTURE.md` / `QUALITY.md` 批次记录，登记新测试模块。

[技术规格](../spec.md) · [任务索引](../README.md)
