# 01: 期间与金额词表模块与单元测试

**What to build:** 新增 `aika/period_amount.py`，以两个冻结值（披露期间、披露金额）与纯函数拥有单股确定性小节共用的期间/金额词表：期间解析（金融文本期间、行业月期间优先、卡片期间标签、注册纯财年、年份可见性）、期间粒度/长度/标签/排序；单位/币种/量级/单位族拆分与显示标签；合并范围窗口读取；统一有限 Decimal 转换与前导数字；行情日期解析/标签/截止日与“不晚于截止日”判定；金融跨期资格判定与行业方向共享维度判定（返回状态与原因码，不返回用户句子）。行为逐字保留现状语义（裸年份不解析、最后匹配优先、卡片标题年份不计入可见性、金融按期间标签、行业按期间长度）。本卡不迁移任何调用方、不删除旧私有实现、不改既有测试与 fixture；新增 `tests/test_period_amount.py` 只经公开接口覆盖规格 Testing Decisions 的词表行为并先红后绿，登记到测试分类与默认定向清单。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] 按规格第 1 节新增 `aika/period_amount.py`：两个冻结值（披露期间、披露金额）与 `ComparisonVerdict`；纯函数接口覆盖期间解析/标签/可见性/排序、单位/币种/量级/单位族/标签、合并范围、Decimal/前导数字、日期/截止日/不晚于截止日、金融跨期资格与行业共享维度判定；不读证据卡正文/引用/归属、不持有 heading、不渲染小节、不感知 `result.*` 或诊断结构；卡片期间辅助只经证据卡读取器的 `card_field` 读取声明字段。
- [ ] 金融判定按规格顺序与原因码短路（`period`→`currency`→`scope`→`foreign_currency`→`zero_denominator`→`negative_prior`→`comparable`），期间比较故意按标签相等（保留缺陷①现状语义：2025 年第一季度 vs 2025 年第三季度仍判 `period`）；行业共享判定按 `unit`→`currency`→`period`（期间长度）短路，同长度不同季度可比；module 不返回完整用户句子。
- [ ] 新增 `tests/test_period_amount.py`，只 import 公开接口、不 import 私有名、不互相 import 测试工具；覆盖规格 Testing Decisions 所列全部公开行为与特殊语义（含单位/币种/量级矩阵、非法日期与空截止日、排序稳定并列、两类判定的优先级与并列场景），实现前先运行见红、实现后转绿。
- [ ] 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。
- [ ] 未迁移调用方、未删除任何旧私有实现或常量、未改既有测试与 fidelity fixture；定向测试通过、`git diff --check` 通过；勾选验收项并在 Comments 记录行为、命令、测试计数与未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments
