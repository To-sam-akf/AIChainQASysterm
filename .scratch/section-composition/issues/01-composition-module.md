# 01: 组合 module 与固定语料组合保真

**What to build:** 新增 `aika/section_composition.py`，由固定有序小节表拥有“研究回答 = 模型草稿 + 一组有序确定性小节，每节先清掉模型越界主张”：`compose_research_answer(answer, analyses)` 精确复刻现有交错顺序（前四节 strip 后立即追加；后四节先全部 strip、再统一追加；正常路径无条件追加），`ensure_research_sections(answer, analyses)` 仅在核验失败重建后按 render 首行 heading 的子串判断补缺失小节（不 strip、不重复）。用改动前基线捕获固定语料下的组合后回答、各节 `model_claims_removed` 与兜底补追加期望并钉住。本卡不接入 runner、不删除旧导出，既有用户可见行为与既有 fixture 不变。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [x] 按规格新增 `aika/section_composition.py`（纯函数 + 内部有序表；`analyses` 键为 `ai_business`、`market`、`industry`、`financial`、`growth`、`valuation`、`judgment`、`framework`；缺键或 None 整节跳过；返回各节 `model_claims_removed`；不读证据卡、不调用 `analyze_*`、不含 heading 字面量；正常路径不按草稿中已有 heading 去重）。
- [x] 实现前用现有 `render_*`/`strip_*_claims`/`append_*_section` 按 runner 现有顺序捕获 `tests/fixtures/section_composition.json`（草稿、组合后回答、各节计数、兜底输入/期望），不得由新组合实现生成期望，不改 `tests/fixtures/investment_fidelity.json`；新增 `tests/test_section_composition.py`，只经公开接口覆盖规格 Testing Decisions 的六组行为并先红后绿，断言逐字一致。
- [x] 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的定向测试列表；定向测试与既有单股研究测试断言不变通过、`git diff --check` 通过；勾选本卡验收项，在 Comments 记录基线捕获方式、测试命令与计数、未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)

## Comments

2026-12-15 已完成。新增 `aika/section_composition.py`，以纯函数加内部有序表 `_SECTIONS` 拥有研究回答组合协议，小节顺序固定为 `ai_business` → `market` → `industry` → `financial` → `growth` → `valuation` → `judgment` → `framework`：`compose_research_answer(answer, analyses)` 对前四节逐节 `strip_*_claims` 后立即追加该节渲染结果，对后四节先全部 strip、完成后再按序统一追加，精确复刻 `_verify_answer_node` 原有交错顺序；`analyses` 缺键或值为 `None` 的整节跳过（不 strip、不追加、不计数），返回的 `model_claims_removed` 计数只含本次处理的小节；追加沿用 `rstrip` + `\n\n` 连接、空草稿直接返回小节文本，正常路径对每节无条件追加一次、不按草稿已有 heading 去重。`ensure_research_sections(answer, analyses)` 取每节 render 首行作为 heading，按“heading 是否为当前回答的子串”跳过已存在小节、按固定顺序补追加缺失小节，不 strip、不返回计数，render 为空则跳过，重复调用不再追加。模块不读取证据卡、不调用 `analyze_*`、不持有任何 heading 字面量；不接 runner、不删除八个 `append_*_section` 与公开 heading、不改任何 section module 行为、不改 `schema`/runner/诊断投影，`strip_*_claims` 循环、前四节空行被后续 strip 压掉与兜底按 heading 子串判断等现状均保持原样。本次未改 `tests/fixtures/investment_fidelity.json` 与既有测试断言。

第一项验收（组合 module）：`tests/test_section_composition.py` 只 import 公开的 `compose_research_answer`、`ensure_research_sections`，固定语料的八节分析结果取自既有 `tests/fixtures/investment_fidelity.json` 的 `result` 字段，覆盖六组行为：精确交错顺序与逐字组合回答、各节 `model_claims_removed`；后四节极易被后续 strip 误删的边界措辞（“未经校准的概率、目标价或交易建议”“示例区间不构成目标价”“不表示经历史校准的概率；不生成跨维度总分、目标价、交易建议或独立大盘预测”“不构成目标价、收益概率或交易建议”）在组合后完整保留，前四节渲染正文则因后续 strip 压掉空行而不再是原文逐字子串；`analyses` 以倒序插入（`framework`、`growth`、`valuation`、`market`、`ai_business`）且 `market` 为 `None`、`industry`/`financial`/`judgment` 缺键时，仅处理 `ai_business`、`growth`、`valuation`、`framework`，返回计数仅含这四节，被跳过小节既不追加也不 strip 草稿中对应主张；空草稿、仅空白草稿、带尾随空白草稿沿用原追加/裁剪语义；草稿自带 `## 大盘环境` 时正常路径仍追加第二节同名小节（heading 出现两次）；兜底场景中已有 heading 的 `market`、`framework` 被跳过，缺失六节按固定顺序各补入一次、不 strip 保留模型主张、再次调用结果不变；另覆盖 render 为空（非 Mapping 分析值）时兜底跳过。

第二项验收（基线捕获与先红后绿）：开始实现前确认在规划提交 `d33bbf4` 上工作树干净且 `aika/section_composition.py` 不存在。用未提交的临时离线脚本直接读取 `investment_fidelity.json` 的八个 `result`（不重新搭 `analyze_*` 调用链），以改动前既有 `render_*`、`strip_*_claims`、`append_*_section` 按 `_verify_answer_node` 原交错顺序计算并写入 `tests/fixtures/section_composition.json`：主草稿与组合期望回答、各节计数 `{ai_business: 1, market: 1, industry: 1, financial: 1, growth: 1, valuation: 1, judgment: 1, framework: 1}`、倒序/缺键/None 跳过场景期望、空草稿/仅空白/带尾随空白/同名 heading 四个草稿变体期望，以及按 runner 现有 heading 检查（已有 `## 大盘环境` 与 `## 投资框架与规则适用`）捕获的兜底输入与期望；期望全部由改动前代码生成，未由新 module 自证。随后先写 `tests/test_section_composition.py` 并运行，因模块不存在在 collection 阶段得到 `ModuleNotFoundError: No module named 'aika.section_composition'`；再实现 `aika/section_composition.py` 转绿，新测试 7 passed。

第三项验收（登记、既有测试与提交）：新测试模块已登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（`"test_section_composition.py": "offline"`）与 `docs/project-tracking/init.sh` 的 `directed_tests`。离线定向命令：

```
env TEST_DATABASE_URL='' DATABASE_URL='' LLM_API_KEY='' EMBEDDING_API_KEY='' EMBEDDING_MODEL='' KNOWLEDGE_GRAPH_ENABLED='' KNOWLEDGE_GRAPH_VIEW_ENABLED='' QA_DYNAMIC_GRAPH_ENABLED='' QA_MODE=demo QA_DISABLE_POSTGRES=true QA_GRAPH_BACKEND=csv .venv/bin/python -m pytest -q tests/test_section_composition.py tests/test_investment_fidelity.py tests/test_evidence_card.py tests/test_ai_business.py tests/test_financial_analysis.py tests/test_industry_analysis.py tests/test_market_analysis.py tests/test_growth_analysis.py tests/test_valuation_analysis.py tests/test_judgment_analysis.py tests/test_framework_analysis.py tests/test_stock_entry.py tests/test_as_of_investment.py tests/test_agent_verification.py tests/test_publication_contract.py tests/test_numeric_evidence.py tests/test_professional_qa.py tests/test_research_plan.py tests/test_research_selection_audit.py
```

结果 358 passed in 611.36s（含新测试 7 passed）；`-m offline tests/test_section_composition.py` 为 7 passed；`git diff --check` 通过，`bash -n docs/project-tracking/init.sh` 通过；既有单股研究、证据卡、核验/发布与专业问答测试断言未改且全部通过。未验证范围：本卡不接 runner，组合 module 尚未经 `_verify_answer_node`/会话入口调用（由卡 02 接入），未删除旧 `append_*_section`/公开 heading，也未做导出缺席断言与核验失败重建的会话级回归；按批次约定未运行全量 `init.sh test`、`init.sh check` 与浏览器投资子集；未验证真实模型、真实数据库与外部数据源；`tests/fixtures/section_composition.json` 依赖的合成语料与离线假模型只覆盖既有保真 fixture 的八节结果，未覆盖真实回答文本的多样草稿。

2026-12-15 批次收尾（固定点 `d33bbf4`、审查 HEAD `d2963b6`、收尾基线 `f5c5c65`）：本工单验收通过 Standards 与 Spec 双轴复核，未发现硬违规、缺失或需修复的代码缺陷；审查只读，未产生修复提交。相关提交：本工单实现 `2c63c9c`、工单 02 实现 `7c0abb4`、规划固定点 `d33bbf4`、规划状态提交 `6370fb5`/`d2963b6`/`f5c5c65`。批次全量验证：`init.sh check` 退出 0（1155 passed、29 skipped，1153.50s，约 19:13）；`init.sh test` 退出 0（1585 passed、58 skipped，1161.53s，约 19:21）；两次运行均有 2 条既有 websockets 弃用告警；隔离 Vite 5179 + Chrome 的 `tests/test_research_browser.py -k "investment_"` 9 passed、18 deselected（18.90s，跑完已停 5179）；`git diff --check` 通过；未推送；`web/` 无改动，未跑前端 lint/build。仍未修的观察（未阻塞验收）：`aika/section_composition.py` 的 `compose_research_answer` 与 `ensure_research_sections` 重复“缺键/`None` 跳过”逻辑，且 `ensure_research_sections` 的缺键/`None` 分支缺少直接单测，保留为后续小改进；其余审查记录项（runner 注释删除、`result.diagnostics` 无永久黄金用例、兜底会话回归最终 `status=blocked` 从 verify 检查点断言）与未验证范围见 docs/QUALITY.md「研究回答小节组合批次收尾」。
