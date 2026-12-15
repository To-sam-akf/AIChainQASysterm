"""Fixed-corpus fidelity for the non-comparable branches of four analyses.

The expected structured results and rendered sections in
``tests/fixtures/comparability_fidelity.json`` were captured from the baseline
before the period/amount vocabulary migration (HEAD ``783b684``), through the
public ``analyze_*`` and ``render_*`` entry points only. Any change in the
comparison status, reason wording, gaps, structured row shape or rendered text
of these branches fails this test.

Covered branches:

- financial: different period label, same-year different quarter (defect ①),
  different currency, different consolidation scope, foreign first period,
  zero prior, negative prior, same-period conflict in multiple sentences;
- industry: different unit, different publisher, different period caliber,
  caliber change, unannotated caliber, same-period conflict, single period,
  same-length quarters (defect ① industry side);
- market: same-day conflict, missing date, post-cutoff exclusion, single period;
- valuation: same-day conflict, missing date, post-cutoff exclusion, single
  financial period with a single market quote.
"""
from __future__ import annotations

import json
from pathlib import Path

from aika.financial_analysis import analyze_financials, render_financial_section
from aika.industry_analysis import analyze_industry, render_industry_section
from aika.market_analysis import analyze_market, render_market_section
from aika.valuation_analysis import analyze_valuation, render_valuation_section

COMPANY = "浪潮信息"
AS_OF = "2026-04-12T18:00:00+08:00"
FIXTURE = Path(__file__).parent / "fixtures" / "comparability_fidelity.json"


def _financial_card(text: str, *, citation_id: str = "E1", period: str = "2025"):
    return {
        "citation_id": citation_id, "kind": "rag", "company": COMPANY,
        "title": "2025年年度报告", "source": "2025年年度报告",
        "source_type": "company_annual_report", "period": period, "evidence": text,
    }


def _industry_card(text: str, *, citation_id: str = "E1"):
    return {
        "citation_id": citation_id, "kind": "rag", "company": COMPANY,
        "title": "AI服务器行业统计季报", "source": "AI服务器行业统计季报",
        "source_type": "industry_report", "period": "2025", "evidence": text,
    }


def _market_card(text: str, *, citation_id: str = "E1",
                 title: str = "A股市场行情日报"):
    return {
        "citation_id": citation_id, "kind": "rag", "company": COMPANY,
        "title": title, "source": title, "source_type": "news",
        "period": "2026", "evidence": text,
    }


FINANCIAL_CASES = {
    "period_different": "公司2025年第一季度营业收入为3,000万元，2025年度营业收入为12,000万元。",
    "same_year_different_quarter": (
        "公司2025年第一季度营业收入为3,000万元，2025年第三季度营业收入为4,000万元。"),
    "currency_different": "公司2024年度营业收入为1亿美元，2025年度营业收入为12,000万元。",
    "scope_different": (
        "公司2024年度母公司口径营业收入为1亿元，2025年度合并口径营业收入为12,000万元。"),
    "foreign_first_period": "公司2024年度营业收入为1亿美元，2025年度营业收入为1.2亿美元。",
    "zero_prior": (
        "公司2024年度归属于上市公司股东的净利润为0元，"
        "2025年度归属于上市公司股东的净利润为5,000万元。"),
    "negative_prior": (
        "公司2024年度归属于上市公司股东的净利润为-2亿元，"
        "2025年度归属于上市公司股东的净利润为1亿元。"),
    "same_period_conflict": (
        "公司2025年度营业收入为12,000万元。公司2025年度营业收入为13,000万元。"),
}

INDUSTRY_CASES = {
    "unit_different": (
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
        "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万只。"),
    "publisher_different": (
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
        "据工业和信息化部数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"),
    "period_caliber_different": (
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
        "据国家统计局数据，2025年度中国大陆规模以上AI服务器出货量为5,000万台。"),
    "same_length_quarters": (
        "据国家统计局数据，2025年第一季度中国大陆规模以上AI服务器出货量为1,200万台。"
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,500万台。"),
    "caliber_change": (
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
        "据国家统计局数据，2025年第四季度全球规模以上AI服务器出货量为1,500万台。"),
    "caliber_unannotated": (
        "据国家统计局数据，2025年第三季度AI服务器出货量为1,200万台。"
        "据国家统计局数据，2025年第四季度AI服务器出货量为1,500万台。"),
    "same_period_conflict": (
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,300万台。"),
    "single_period": (
        "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"),
}

MARKET_CASES = {
    "same_day_conflict": ([
        _market_card("2026年4月8日，上证指数收盘报3,150.20点。"),
        _market_card("2026年4月8日，上证指数收盘报3,160.20点。",
                     citation_id="E2", title="盘后行情汇总"),
    ], AS_OF),
    "missing_date": ([
        _market_card("上证指数收盘报3,215.43点。"),
    ], AS_OF),
    "post_cutoff_excluded": ([
        _market_card("2026年4月8日，上证指数收盘报3,150.20点。"
                     "2026年4月11日，上证指数收盘报3,300.00点。"),
    ], "2026-04-10T18:00:00+08:00"),
    "single_period": ([
        _market_card("2026年4月10日，上证指数收盘报3,215.43点。"),
    ], AS_OF),
}

FINANCE_TEXT = (
    "公司2024年度归属于上市公司股东的净利润为5,000万元，"
    "2025年度归属于上市公司股东的净利润为10亿元。"
)
MARKET_CAP_TEXT = "截至2026年4月10日收盘，浪潮信息总市值为500亿元。"


def _valuation_cards(market_text: str, *, finance_text: str = FINANCE_TEXT,
                     second_market_text: str = ""):
    cards = [_financial_card(finance_text)]
    cards.append(_market_card(market_text, citation_id="E2"))
    if second_market_text:
        cards.append(_market_card(second_market_text, citation_id="E3",
                                  title="盘后行情汇总"))
    return cards


VALUATION_CASES = {
    "same_day_conflict": (_valuation_cards(
        MARKET_CAP_TEXT,
        second_market_text="截至2026年4月10日收盘，浪潮信息总市值为520亿元。"), AS_OF),
    "missing_date": (_valuation_cards("浪潮信息总市值为500亿元。"), AS_OF),
    "post_cutoff_excluded": (_valuation_cards(MARKET_CAP_TEXT),
                             "2026-04-09T12:00:00+08:00"),
    "single_financial_period": (_valuation_cards(
        MARKET_CAP_TEXT,
        finance_text="公司2025年度归属于上市公司股东的净利润为10亿元。"), AS_OF),
}


def _observe() -> dict[str, dict[str, dict[str, object]]]:
    financial = {}
    for name, text in FINANCIAL_CASES.items():
        analysis = analyze_financials(COMPANY, [_financial_card(text)])
        financial[name] = {"analysis": analysis,
                           "rendered": render_financial_section(analysis)}
    industry = {}
    for name, text in INDUSTRY_CASES.items():
        analysis = analyze_industry(COMPANY, [_industry_card(text)],
                                    segment="AI服务器")
        industry[name] = {"analysis": analysis,
                          "rendered": render_industry_section(analysis)}
    market = {}
    for name, (cards, as_of) in MARKET_CASES.items():
        analysis = analyze_market(COMPANY, cards, as_of=as_of)
        market[name] = {"analysis": analysis,
                        "rendered": render_market_section(analysis)}
    valuation = {}
    for name, (cards, as_of) in VALUATION_CASES.items():
        analysis = analyze_valuation(
            COMPANY, cards, as_of=as_of,
            financial_analysis=analyze_financials(COMPANY, cards))
        valuation[name] = {"analysis": analysis,
                           "rendered": render_valuation_section(analysis)}
    return {"financial": financial, "industry": industry,
            "market": market, "valuation": valuation}


def _assert_section(section: str) -> None:
    expected = json.loads(FIXTURE.read_text(encoding="utf-8"))[section]
    actual = _observe()[section]
    assert set(actual) == set(expected)
    for case in sorted(expected):
        assert actual[case] == expected[case], (section, case)


def test_financial_branches_match_the_pre_migration_baseline():
    _assert_section("financial")


def test_industry_branches_match_the_pre_migration_baseline():
    _assert_section("industry")


def test_market_branches_match_the_pre_migration_baseline():
    _assert_section("market")


def test_valuation_branches_match_the_pre_migration_baseline():
    _assert_section("valuation")


def test_defect_1_semantics_are_preserved_for_financial_and_industry():
    """Financial compares grain labels while industry compares grain lengths."""
    financial = analyze_financials(
        COMPANY, [_financial_card(FINANCIAL_CASES["same_year_different_quarter"])])
    comparison = next(item for item in financial["metrics"]
                      if item["key"] == "revenue")["comparison"]
    assert comparison["status"] == "not_comparable"
    assert comparison["reason"] == (
        "期间不同（2025年第一季度、2025年第三季度），不可比，未计算增速")

    industry = analyze_industry(
        COMPANY, [_industry_card(INDUSTRY_CASES["same_length_quarters"])],
        segment="AI服务器")
    comparison = industry["indicators"][0]["comparison"]
    assert comparison["status"] == "direction"
    assert comparison["direction"] == "up"
    assert comparison["direction_label"] == "上升"
