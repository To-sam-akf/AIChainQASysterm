# 01: 组合 module 与固定语料组合保真

**What to build:** 新增 `aika/section_composition.py`，由固定有序小节表拥有“研究回答 = 模型草稿 + 一组有序确定性小节，每节先清掉模型越界主张”：`compose_research_answer(answer, analyses)` 精确复刻现有交错顺序（前四节 strip 后立即追加；后四节先全部 strip、再统一追加；正常路径无条件追加），`ensure_research_sections(answer, analyses)` 仅在核验失败重建后按 render 首行 heading 的子串判断补缺失小节（不 strip、不重复）。用改动前基线捕获固定语料下的组合后回答、各节 `model_claims_removed` 与兜底补追加期望并钉住。本卡不接入 runner、不删除旧导出，既有用户可见行为与既有 fixture 不变。

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] 按规格新增 `aika/section_composition.py`（纯函数 + 内部有序表；`analyses` 键为 `ai_business`、`market`、`industry`、`financial`、`growth`、`valuation`、`judgment`、`framework`；缺键或 None 整节跳过；返回各节 `model_claims_removed`；不读证据卡、不调用 `analyze_*`、不含 heading 字面量；正常路径不按草稿中已有 heading 去重）。
- [ ] 实现前用现有 `render_*`/`strip_*_claims`/`append_*_section` 按 runner 现有顺序捕获 `tests/fixtures/section_composition.json`（草稿、组合后回答、各节计数、兜底输入/期望），不得由新组合实现生成期望，不改 `tests/fixtures/investment_fidelity.json`；新增 `tests/test_section_composition.py`，只经公开接口覆盖规格 Testing Decisions 的六组行为并先红后绿，断言逐字一致。
- [ ] 新测试模块登记到 `tests/conftest.py` 的 `TEST_CATEGORIES`（offline）与 `docs/project-tracking/init.sh` 的定向测试列表；定向测试与既有单股研究测试断言不变通过、`git diff --check` 通过；勾选本卡验收项，在 Comments 记录基线捕获方式、测试命令与计数、未验证范围；提交 commit（不推送）。

[技术规格](../spec.md) · [任务索引](../README.md)
