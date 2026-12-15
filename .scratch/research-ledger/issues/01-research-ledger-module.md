# 01: 研究台账模块与固定语料保真

**What to build:** 新增 `aika/research_ledger.py`，作为独立应用层 module 拥有“冻结的单股研究范围 + 时点合格证据卡 → 八节分析、结构化结果与紧凑诊断”：`build_research_ledger(scope, cards, *, service_failures=())` 只读取任务冻结的 `investment_research` 范围字段（`company`/`full_name`/`stock_code`/`as_of`/`framework`）、把证据卡冻结为同一顺序列表一次、把 `service_failures` 只传给 `analyze_market`，按现有参数与依赖顺序（`ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework`）调用八个公开 `analyze_*`，返回冻结值 `ResearchLedger`：八键 `analyses`（依赖序，含 `None` 值）、`result_entries`（按现状 `result` 写入顺序 `ai_business_association`、`financial_analysis`、`market_analysis`、`industry_analysis`、`growth_analysis`、`valuation_analysis`、`judgment_analysis`、`framework_analysis`，`financial` 在 `market` 前，跳过 `None`）与 `diagnostics(claims_removed)`（同序紧凑投影，逐键逐值逐默认值复刻现状 runner，`model_claims_removed` 取组合计数、缺省 0）。台账不渲染、不组合、不读证据卡正文/归属、不负责资料缺口/覆盖/核验/发布、不感知 runner 状态、不调用 `section_composition`、不导入分析模块私有名。本卡不接 runner、不改分析模块与既有测试/fixture；先捕获 fixture 再写测试（红）再实现（绿），并登记新测试模块。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] 按规格第 1 节新增 `aika/research_ledger.py`：`ResearchLedger` 冻结值暴露 `analyses`（八键依赖序，值为各 `analyze_*` 结果或 `None`）、`result_entries`（现状 result 键顺序，financial 在 market 前，跳过 `None`，值为分析结果原对象）、`diagnostics(claims_removed)`（与 `result_entries` 同序、跳过 `None`，八节紧凑诊断逐键逐值逐默认值复刻现状 runner，`model_claims_removed` 按 `claims_removed.get(section, 0)`，每次返回新字典且不改分析结果）；只读 scope 五字段并沿用现状字符串归一化与 `framework` 原样传递；`cards` 冻结为同一顺序列表一次；`service_failures` 只传 `analyze_market`；`company` 与 `stock_code` 均为空时八节为 `None` 且结果/诊断为空；不渲染/不组合/不读卡正文与归属/不负责缺口/覆盖/核验/发布/不感知 runner/不调用 `section_composition`/不导入分析模块私有名；不新增或改变 `analyze_*` 签名与参数（`industry` 不传 `segment`）。
- [ ] 实现前在未改动 runner 与分析模块的当前代码（`39e5cb5`）上用临时捕获脚本（不提交）生成 `tests/fixtures/research_ledger.json`：固定合成语料 + 两个冻结 scope 场景（通用模板与选定 `ai-chain-growth@v1`；含 `as_of` 截止排除、行情服务失败、非零且逐节不同的 `model_claims_removed`），按现状 runner 的参数与依赖顺序调用八个公开 `analyze_*`，并把现状 `_verify_answer_node` 的 diagnostics 投影代码原样应用；语料覆盖八节诊断的全部键与嵌套形状（AI 披露收入/第三方线索、金融 computed 与第三方线索、行情区间/排除/服务失败/未归属、行业方向/第三方/未归属、成长链/断点/竞争与反证/第三方订单、估值 computed 区间、判断两周期/周期关系、框架四维度），至少一个场景的 scope 含额外冻结字段（`fundamental_months`/`event_months`/`market`/`template_version`）；期望不得由新台账实现自证。
- [ ] 新增 `tests/test_research_ledger.py`，只经公开接口与 fixture 断言（不 import 私有名、不互相 import 测试工具、不重搭分析链）：两场景 `result_entries`/`diagnostics(claims_removed)` 逐键逐值逐序一致（含嵌套与 `model_claims_removed`）；`analyses` 键/顺序与结果对应；`diagnostics({})` 默认 0、重复调用一致；卡迭代器输入与 scope/卡片不被修改；最小 scope 默认与空身份行为；场景接线意图（通用/框架 `template_mode`、`framework_id`/`framework_version`/`frozen`/四维度、服务失败计数、截止排除计数）。先见红（模块不存在）后转绿。
- [ ] `tests/test_research_ledger.py` 登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的 `directed_tests`。
- [ ] 未接 runner、未改分析模块与既有测试/fixture（`investment_fidelity.json`、`section_composition.json`、`comparability_fidelity.json` 不动）；新测试与 `test_investment_fidelity`/`test_section_composition` 冒烟通过、`git diff --check` 通过；勾选验收项并在 Comments 记录 fixture 捕获方法、红绿证据、命令与计数、未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments
