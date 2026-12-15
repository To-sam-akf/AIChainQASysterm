"""Public behaviour of the research answer composition module.

Expected composed answers, per-section ``model_claims_removed`` counts and the
fallback re-append result live in ``tests/fixtures/section_composition.json``.
They were captured from the pre-refactor render/strip/append wiring, so the new
module is checked against the old implementation rather than against itself.
"""
from __future__ import annotations

import json
from pathlib import Path

from aika.section_composition import compose_research_answer, ensure_research_sections

FIXTURES = Path(__file__).parent / "fixtures"
FIDELITY = json.loads((FIXTURES / "investment_fidelity.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((FIXTURES / "section_composition.json").read_text(encoding="utf-8"))


def _analyses():
    return {key: value["result"] for key, value in FIDELITY.items()}


def _rendered():
    return {key: value["rendered"] for key, value in FIDELITY.items()}


def test_compose_research_answer_reproduces_interleaved_baseline_order_and_counts():
    answer, removed = compose_research_answer(EXPECTED["draft"], _analyses())
    assert answer == EXPECTED["expected_answer"]
    assert removed == EXPECTED["expected_removed"]
    assert set(removed) == set(_analyses())
    rendered = _rendered()
    # Later strips compress the first four appended sections; the last four
    # are appended only after every strip and stay verbatim.
    for key in ("ai_business", "market", "industry", "financial"):
        assert rendered[key] not in answer, key
    for key in ("growth", "valuation", "judgment", "framework"):
        assert rendered[key] in answer, key


def test_compose_research_answer_preserves_boundaries_that_later_strips_would_remove():
    answer, _ = compose_research_answer(EXPECTED["draft"], _analyses())
    for phrase in (
        "未经校准的概率、目标价或交易建议",
        "示例区间不构成目标价",
        "不构成目标价、估值结论、高估或低估判断或交易建议",
        "不表示经历史校准的概率；不生成跨维度总分、目标价、交易建议或独立大盘预测",
        "不构成目标价、收益概率或交易建议",
    ):
        assert phrase in answer


def test_compose_research_answer_skips_missing_or_none_sections_and_counts_only_processed():
    subset = EXPECTED["subset"]
    all_analyses = _analyses()
    # Deliberately reversed relative to the section table, with a None value
    # and several omitted keys.
    mapping = {
        key: (None if key in subset["none_keys"] else all_analyses[key])
        for key in subset["analyses_order"]
    }
    answer, removed = compose_research_answer(subset["draft"], mapping)
    assert answer == subset["expected_answer"]
    assert removed == subset["expected_removed"]
    assert set(removed) == {"ai_business", "growth", "valuation", "framework"}
    # Skipped sections neither strip the draft nor render a section.
    for claim in (
        "预计上证指数将升至 3,500 点。",
        "AI 服务器行业景气指数为 88 分。",
        "公司 2026 年营业收入同比增长 30%。",
        "研究结论评分 80 分。",
    ):
        assert claim in answer
    # Processed sections strip their claims and follow the section table
    # rather than the reversed mapping order.
    for claim in (
        "公司 AI 业务收入为 30 亿元，占比 60%。",
        "公司订单同比增长 40%。",
        "公司当前市盈率约 30 倍。",
        "投资框架得分 75 分。",
    ):
        assert claim not in answer
    rendered = _rendered()
    headings = {key: rendered[key].splitlines()[0] for key in rendered}
    positions = [answer.index(headings[key]) for key in
                 ("ai_business", "growth", "valuation", "framework")]
    assert positions == sorted(positions)


def test_compose_research_answer_handles_empty_whitespace_and_trailing_whitespace_drafts():
    analyses = _analyses()
    variants = EXPECTED["draft_variants"]
    outputs = {}
    for name in ("empty", "whitespace", "trailing_whitespace"):
        variant = variants[name]
        answer, removed = compose_research_answer(variant["draft"], analyses)
        assert answer == variant["expected_answer"], name
        assert removed == variant["expected_removed"], name
        outputs[name] = answer
    assert outputs["empty"] == outputs["whitespace"]
    assert outputs["trailing_whitespace"].startswith("草稿正文带尾随空白\n")


def test_compose_research_answer_appends_section_even_when_draft_has_same_heading():
    variant = EXPECTED["draft_variants"]["duplicate_heading"]
    answer, removed = compose_research_answer(variant["draft"], _analyses())
    assert answer == variant["expected_answer"]
    assert removed == variant["expected_removed"]
    heading = _rendered()["market"].splitlines()[0]
    assert variant["draft"].count(heading) == 1
    assert answer.count(heading) == 2


def test_ensure_research_sections_appends_missing_sections_once_in_order_without_stripping():
    fallback = EXPECTED["fallback"]
    analyses = _analyses()
    answer = ensure_research_sections(fallback["input"], analyses)
    assert answer == fallback["expected_answer"]
    headings = {key: value["rendered"].splitlines()[0] for key, value in FIDELITY.items()}
    existing = [key for key, heading in headings.items()
                if heading in fallback["input"]]
    assert set(existing) == {"market", "framework"}
    assert all(answer.count(heading) == 1 for heading in headings.values())
    order = ("ai_business", "industry", "financial", "growth", "valuation", "judgment")
    positions = [answer.index(headings[key]) for key in order]
    assert positions == sorted(positions)
    # Fallback only appends: model claims that normal composition would strip
    # remain in the rebuilt answer.
    for claim in (
        "浪潮信息 AI 业务收入为 30 亿元，占比 60%。",
        "公司订单同比增长 40%。",
        "目标价 60 元，建议买入。",
    ):
        assert claim in answer
    assert ensure_research_sections(answer, analyses) == answer


def test_ensure_research_sections_skips_sections_with_empty_render():
    answer = ensure_research_sections("保留的模型草稿正文。", {"market": []})
    assert answer == "保留的模型草稿正文。"
