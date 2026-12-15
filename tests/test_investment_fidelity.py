"""Fixed-corpus fidelity for the eight deterministic single-stock sections.

The expected rendered text and sorted JSON result of each section live in
``tests/fixtures/investment_fidelity.json`` and were captured from the baseline
before the evidence-card reader refactor. Any change in section wording, gaps,
citation order or structured values fails this test.
"""
from __future__ import annotations

import json
from pathlib import Path

from aika.ai_business import analyze_ai_business, render_ai_business_section
from aika.financial_analysis import analyze_financials, render_financial_section
from aika.growth_analysis import analyze_growth, render_growth_section
from aika.industry_analysis import analyze_industry, render_industry_section
from aika.investment_framework import (analyze_framework, render_framework_section,
                                       resolve_framework)
from aika.judgment_analysis import analyze_judgment, render_judgment_section
from aika.market_analysis import analyze_market, render_market_section
from aika.professional_qa import EvidenceCard
from aika.valuation_analysis import analyze_valuation, render_valuation_section

COMPANY = "浪潮信息"
FULL_NAME = "浪潮电子信息产业股份有限公司"
STOCK_CODE = "000977"
AS_OF = "2026-04-12T18:00:00+08:00"

CARD_SPECS = [
    {
        "citation_id": "E1", "kind": "rag", "company": COMPANY,
        "title": "2025年年度报告", "source": "2025年年度报告",
        "source_type": "company_annual_report", "report_id": "annual_000977_2025",
        "period": "2025", "published_at": "2026-04-01", "page": "12",
        "section": "经营情况",
        "evidence": (
            "公司2025年度AI服务器业务收入为10亿元，占营业收入的比例为20%，营业收入为50亿元。"
            "公司2024年度营业收入为40亿元。"
            "公司2024年度归属于上市公司股东的净利润为8亿元，2025年度归属于上市公司股东的净利润为10亿元。"
            "公司2024年度经营活动产生的现金流量净额为8亿元，2025年度经营活动产生的现金流量净额为7亿元。"
            "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
            "公司AI服务器产品已批量供货，主要客户为互联网及智算中心客户。"
        ),
    },
    {
        "citation_id": "E2", "kind": "rag", "company": "浪潮电子信息产业股份有限公司",
        "title": "2026年临时公告", "source": "2026年临时公告",
        "source_type": "company_announcement", "report_id": "announcement_000977_2026",
        "period": "2026", "published_at": "2026-04-02", "page": "1",
        "section": "重大事项",
        "evidence": (
            "公司新签订单持续增加，在手订单充足，已批量交付客户。"
            "公司面临市场竞争加剧和价格战风险，毛利率存在下降压力。"
        ),
    },
    {
        "citation_id": "E3", "kind": "rag", "company": COMPANY,
        "title": "AI 算力专题研报", "source": "AI算力专题研报",
        "source_type": "broker_research", "report_id": "research_AP20260101",
        "period": "2026", "published_at": "2026-04-02", "page": "5",
        "section": "公司点评",
        "evidence": (
            "研报称公司已向AI客户批量供货液冷产品，公司积极布局人工智能。"
            "研报预计公司2025年度营业收入为53亿元。"
        ),
    },
    {
        "citation_id": "E4", "kind": "rag", "company": COMPANY,
        "title": "行业观察", "source": "行业观察",
        "source_type": "news", "report_id": "news_000977_2026",
        "period": "2026", "published_at": "2026-04-03", "page": "2",
        "section": "公司动态",
        "evidence": (
            "有报道称公司积极布局人工智能，属于AI概念股，目前尚无具体产品或收入披露。"
        ),
    },
    {
        "citation_id": "E5", "kind": "rag", "company": "",
        "title": "A股市场行情日报", "source": "A股市场行情日报",
        "source_type": "news", "report_id": "market_daily_20260412",
        "period": "2026", "published_at": "2026-04-12", "page": "1",
        "section": "行情数据",
        "evidence": (
            "截至2026年4月10日收盘，浪潮信息总市值为500亿元。"
            "2026年4月8日，上证指数收盘报3,150.20点。"
            "2026年4月9日，上证指数收盘报3,180.55点。"
            "2026年4月10日，上证指数收盘报3,215.43点。"
            "2026年4月13日，上证指数收盘报3,250.00点。"
            "2026年4月8日，深证成指收盘报10,500.00点。"
        ),
    },
    {
        "citation_id": "E6", "kind": "rag", "company": "",
        "title": "AI服务器行业统计季报", "source": "AI服务器行业统计季报",
        "source_type": "industry_report", "report_id": "industry_ai_server_2025",
        "period": "2025", "published_at": "2026-04-01", "page": "3",
        "section": "行业数据",
        "evidence": (
            "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
            "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
        ),
    },
    {
        "citation_id": "E7", "kind": "rag", "company": "",
        "title": "AI服务器行业观察", "source": "AI服务器行业观察",
        "source_type": "broker_research", "report_id": "industry_ai_server_view",
        "period": "2025", "published_at": "2026-04-02", "page": "4",
        "section": "行业数据",
        "evidence": (
            "据中信证券研究部数据，2025年第三季度中国大陆规模以上AI服务器产量为50万台。"
            "2025年第三季度中国大陆规模以上AI服务器销量为800万台。"
        ),
    },
    {
        "citation_id": "E8", "kind": "rag", "company": "中科曙光",
        "title": "2025年年度报告", "source": "2025年年度报告",
        "source_type": "company_annual_report", "report_id": "annual_603019_2025",
        "period": "2025", "published_at": "2026-04-01", "page": "8",
        "section": "经营情况",
        "evidence": (
            "公司2024年度营业收入为9亿元，2025年度营业收入为10亿元。"
            "公司2025年度AI服务器业务收入为9亿元，占营业收入的比例为90%，营业收入为10亿元。"
            "公司新签订单持续增加。公司为国有企业。"
        ),
    },
    {
        "citation_id": "E10", "kind": "rag", "company": "",
        "title": "公司治理说明", "source": "2026年公司治理说明",
        "source_type": "company_announcement", "report_id": "announcement_000977_governance",
        "period": "2026", "published_at": "2026-04-04", "page": "1",
        "section": "公司治理",
        "evidence": "浪潮信息为民营企业。",
    },
]

SERVICE_FAILURES = [{
    "tool": "market_quote_search", "backend": "csv", "retrieval_outcome": "service_unavailable",
}]

EXPECTED = json.loads(
    (Path(__file__).parent / "fixtures" / "investment_fidelity.json").read_text(encoding="utf-8"))


def _sections():
    corpus = [EvidenceCard(**spec) for spec in CARD_SPECS]
    ai = analyze_ai_business(COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE)
    market = analyze_market(COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE,
                            as_of=AS_OF, service_failures=SERVICE_FAILURES)
    industry = analyze_industry(COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE)
    financial = analyze_financials(COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE)
    growth = analyze_growth(COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE,
                            industry_analysis=industry, financial_analysis=financial)
    valuation = analyze_valuation(COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE,
                                  as_of=AS_OF, financial_analysis=financial)
    judgment = analyze_judgment(
        COMPANY, corpus, full_name=FULL_NAME, stock_code=STOCK_CODE, as_of=AS_OF,
        ai_business=ai, market_analysis=market, industry_analysis=industry,
        financial_analysis=financial, growth_analysis=growth,
        valuation_analysis=valuation)
    framework = analyze_framework(
        COMPANY, corpus, framework=resolve_framework("ai-chain-growth", "v1"),
        full_name=FULL_NAME, stock_code=STOCK_CODE, as_of=AS_OF,
        industry_analysis=industry, financial_analysis=financial)
    return {
        "ai_business": (ai, render_ai_business_section),
        "financial": (financial, render_financial_section),
        "industry": (industry, render_industry_section),
        "market": (market, render_market_section),
        "growth": (growth, render_growth_section),
        "valuation": (valuation, render_valuation_section),
        "judgment": (judgment, render_judgment_section),
        "framework": (framework, render_framework_section),
    }


def test_eight_deterministic_sections_match_the_fixed_corpus_baseline():
    actual = _sections()
    assert set(actual) == set(EXPECTED)
    for name, (analysis, render) in actual.items():
        expected = EXPECTED[name]
        assert render(analysis) == expected["rendered"], name
        assert (json.dumps(analysis, ensure_ascii=False, sort_keys=True)
                == json.dumps(expected["result"], ensure_ascii=False, sort_keys=True)), name
