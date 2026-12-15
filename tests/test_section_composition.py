"""Public behaviour of the research answer composition module.

Expected composed answers, per-section ``model_claims_removed`` counts and the
fallback re-append result live in ``tests/fixtures/section_composition.json``.
They were captured from the pre-refactor render/strip/append wiring, so the new
module is checked against the old implementation rather than against itself.
"""
from __future__ import annotations

import json
from pathlib import Path

from aika import (ai_business, financial_analysis, growth_analysis, industry_analysis,
                  investment_framework, judgment_analysis, market_analysis,
                  valuation_analysis)
from aika.research_recovery import read_graph_checkpoint
from aika.research_state import ResearchState
from aika.section_composition import compose_research_answer, ensure_research_sections
from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

FIXTURES = Path(__file__).parent / "fixtures"
FIDELITY = json.loads((FIXTURES / "investment_fidelity.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((FIXTURES / "section_composition.json").read_text(encoding="utf-8"))

SECTION_ORDER = ("ai_business", "market", "industry", "financial", "growth",
                 "valuation", "judgment", "framework")
SECTION_MODULES = {
    "ai_business": (ai_business, "analyze_ai_business", "render_ai_business_section",
                    "strip_ai_revenue_claims", "append_ai_business_section"),
    "market": (market_analysis, "analyze_market", "render_market_section",
               "strip_market_claims", "append_market_section"),
    "industry": (industry_analysis, "analyze_industry", "render_industry_section",
                 "strip_industry_claims", "append_industry_section"),
    "financial": (financial_analysis, "analyze_financials", "render_financial_section",
                  "strip_financial_claims", "append_financial_section"),
    "growth": (growth_analysis, "analyze_growth", "render_growth_section",
               "strip_growth_claims", "append_growth_section"),
    "valuation": (valuation_analysis, "analyze_valuation", "render_valuation_section",
                  "strip_valuation_claims", "append_valuation_section"),
    "judgment": (judgment_analysis, "analyze_judgment", "render_judgment_section",
                 "strip_judgment_claims", "append_judgment_section"),
    "framework": (investment_framework, "analyze_framework", "render_framework_section",
                  "strip_framework_claims", "append_framework_section"),
}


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


def test_section_modules_no_longer_export_append_helpers_or_public_headings():
    headings = {FIDELITY[key]["rendered"].splitlines()[0] for key in SECTION_ORDER}
    assert len(headings) == len(SECTION_ORDER)
    for key, (module, analyze, render, strip, legacy_append) in SECTION_MODULES.items():
        for name in (analyze, render, strip):
            assert callable(getattr(module, name, None)), (key, name)
        assert not hasattr(module, legacy_append), (key, legacy_append)
        assert not hasattr(module, "SECTION_TITLE"), key
        public = {name: value for name, value in vars(module).items()
                  if not name.startswith("_")}
        assert not any(name.startswith("append_") for name in public), key
        assert not any(isinstance(value, str) and value in headings
                       for value in public.values()), key


class _UnverifiableDraftLLM(SummaryLLM):
    """Return a draft with a numeric claim no deterministic section supports."""

    def _answer(self, text):
        return ("1. 浪潮信息主营业务为AI服务器 [E1]。\n"
                "2. 浪潮信息 2026 年机柜出货量将达到 999 台 [E1]。")


def test_session_verification_failure_rebuild_reappends_missing_sections_once(
        tmp_path, monkeypatch):
    documents = [{
        "report_id": "annual_000977_2025",
        "text": ("公司2025年度AI服务器业务收入为10亿元，营业收入为50亿元。"
                 "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"),
        "title": "2025年年度报告", "source_type": "company_annual_report",
        "period": "2025", "published_at": "2026-04-01", "page": "12",
        "section": "主营业务",
    }]
    session = build_stock_session(tmp_path, monkeypatch,
                                  model=_UnverifiableDraftLLM(agents=("rag",)),
                                  documents=documents)
    try:
        turn = submit_stock_turn(session, question="主营业务与 AI 业务关联")
        # The draft keeps its unsupported number through every claim stripper,
        # so the first verification fails and the rebuild replaces the answer
        # with evidence excerpts. The publication contract rejects quoted-only
        # rebuilt answers (no answered coverage cells), so the task blocks at
        # publish; the rebuilt answer is asserted from the verify checkpoint.
        assert turn["status"] == "blocked"
        assert "报告未通过核验" in turn["error"]
        state = ResearchState.model_validate(
            session.store.task(session.cid, turn["task_id"])["research"])
        rebuilt = read_graph_checkpoint(session.store, state)["result"]["answer"]
        assert rebuilt.startswith("回答边界：")
        assert "2026" not in rebuilt and "999" not in rebuilt
        headings = [FIDELITY[key]["rendered"].splitlines()[0] for key in SECTION_ORDER]
        lines = rebuilt.splitlines()
        assert [lines.count(heading) for heading in headings] == [1] * len(headings)
        positions = [lines.index(heading) for heading in headings]
        assert positions == sorted(positions)
        assert read_graph_checkpoint(
            session.store, state)["result"]["verification"]["status"] == "pass"
    finally:
        close_stock_session(session)
