"""Deterministic research conclusion and bull/bear scenarios through the single-stock session."""
from __future__ import annotations

import re

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

QUESTION = "投资研究结论与多空情景"

BUSINESS_TEXT = "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
AI_SUPPLY = "公司AI服务器产品已批量供货客户。"
ORDER_TEXT = "公司新签订单持续增加，在手订单充足，已批量交付客户。"
FINANCE_GROWTH = (
    "2024年度营业收入1亿元，2025年度营业收入12,000万元。"
    "2024年度归属于上市公司股东的净利润5,000万元，2025年度归属于上市公司股东的净利润8,000万元。"
)
FINANCE_DECLINE_PROFIT = (
    "2024年度营业收入1亿元，2025年度营业收入12,000万元。"
    "2024年度归属于上市公司股东的净利润8,000万元，2025年度归属于上市公司股东的净利润5,000万元。"
)
FINANCE_FLAT = (
    "2024年度营业收入1亿元，2025年度营业收入1亿元。"
    "2024年度归属于上市公司股东的净利润5,000万元，2025年度归属于上市公司股东的净利润5,000万元。"
)
FINANCE_CONFLICT = (
    "2024年度营业收入1亿元，2025年度营业收入12,000万元。"
    "2025年度营业收入13,000万元。"
    "2024年度归属于上市公司股东的净利润5,000万元，2025年度归属于上市公司股东的净利润8,000万元。"
)
# Card 03: same-sentence other-subject amounts (营业成本) are excluded from
# revenue, so the two explicit revenue periods are recomputed instead of
# producing a false conflict that used to force an insufficient judgment.
FINANCE_OTHER_SUBJECT_COSTS = (
    "公司2024年度营业收入为1亿元，营业成本为6,000万元；"
    "2025年度营业收入为12,000万元，营业成本为7,000万元。"
)
RISK_TEXT = "公司面临市场竞争加剧和价格战风险，毛利率存在下降压力。"
OFFICIAL_TWO_PERIODS = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
)
OFFICIAL_FLAT = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,200万台。"
)
NEGATIVE_EVENT = "公司公告因客户需求变化，部分在手订单被取消。"
POSITIVE_EVENT = "公司公告新签订单持续增加。"
MARKET_CAP = "截至2026年4月10日收盘，浪潮信息总市值为500亿元。"
MARKET_INDEX = ("2026年4月8日上证指数收于3,150.20点。"
                "2026年4月10日上证指数收于3,215.43点。")


def _doc(report_id, text, *, title="2025年年度报告", source_type="company_annual_report",
         period="2025", published_at="2026-04-01", page="12", section="经营情况"):
    return {"report_id": report_id, "text": text, "title": title,
            "source_type": source_type, "period": period, "published_at": published_at,
            "page": page, "section": section}


def _company_doc(text=BUSINESS_TEXT + AI_SUPPLY + ORDER_TEXT + FINANCE_GROWTH, **kwargs):
    return _doc("annual_000977_2025", text, **kwargs)


def _announcement_doc(text=NEGATIVE_EVENT, **kwargs):
    kwargs.setdefault("published_at", "2026-04-01")
    kwargs.setdefault("section", "重大事项")
    return _doc("announcement_000977_2026", text, title="2026年临时公告",
                source_type="company_announcement", **kwargs)


def _industry_doc(text=OFFICIAL_TWO_PERIODS, **kwargs):
    return _doc("industry_ai_server_2025", text, title="AI服务器行业统计季报",
                source_type="industry_report", period="2025", section="行业数据", **kwargs)


def _market_docs():
    return [
        _doc("market_quote_000977", MARKET_CAP, title="A股市场行情日报",
             source_type="news", period="", published_at="2026-04-09", section="个股行情"),
        _doc("market_index_000977", MARKET_INDEX, title="A股市场行情日报",
             source_type="news", period="", published_at="2026-04-11", section="大盘行情"),
    ]


@pytest.fixture
def build_session(tmp_path, monkeypatch):
    created = []

    def build(*, documents, question=QUESTION, stream=False, model_cls=SummaryLLM,
              as_of="2026-06-01T12:00:00+08:00", stock=True):
        model = model_cls(agents=("rag",))
        session = build_stock_session(tmp_path, monkeypatch, model=model, documents=documents,
                                      directory=f"conversations-{len(created)}")
        created.append(session)
        turn = submit_stock_turn(session, question=question, as_of=as_of, stream=stream,
                                 research=stock)
        return turn, session

    yield build
    for session in reversed(created):
        close_stock_session(session)


def _section(answer):
    start = answer.find("## 投资研究结论与多空情景")
    assert start >= 0, answer
    rest = answer[start + 2:]
    candidates = [index for index in (rest.find("\n## "), rest.find("\n\n研究资料缺口"))
                  if index >= 0]
    end = min(candidates) if candidates else -1
    return "## " + (rest if end < 0 else rest[:end])


def test_long_term_judgment_shows_direction_confidence_basis_and_conditions(build_session):
    documents = [_company_doc(), _industry_doc(), *_market_docs()]
    turn, session = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["judgment_analysis"]
    long_term = analysis["horizons"]["long_term"]
    assert long_term["status"] == "judged"
    assert long_term["direction"] == "bullish"
    assert long_term["direction_label"] == "偏多"
    assert long_term["confidence"] == "high"
    assert long_term["confidence_label"] == "高"
    assert long_term["signals"]["demand"] == "up"
    assert long_term["signals"]["revenue"] == "增长"
    assert long_term["signals"]["profit"] == "增长"
    assert any("营业收入" in item["text"] for item in long_term["basis"])
    assert any("归母净利润" in item["text"] for item in long_term["basis"])
    assert any("行业景气" in item["text"] for item in long_term["basis"])
    assert long_term["counter_evidence"] == []
    assert long_term["triggers"] and long_term["invalidations"]
    answer = turn["answer"]
    assert "## 投资研究结论与多空情景" in answer
    assert "### 中长期基本面" in answer
    assert "方向：偏多；研究信心：高" in answer
    assert "依据（事实/计算）：" in answer
    assert "触发条件：" in answer
    assert "失效条件：" in answer
    assert analysis["horizons"]["short_term"]["direction"] == "bullish"
    assert "### 短期事件" in answer
    diagnostics = turn["result"]["diagnostics"]["judgment_analysis"]
    assert diagnostics["long_term"]["direction"] == "bullish"
    assert diagnostics["long_term"]["confidence"] == "high"
    assert diagnostics["short_term"]["direction"] == "bullish"
    assert turn["result"]["answer"] == answer
    assert answer in session.http.get(session.base + "/export?format=md").text
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer


def test_short_term_negative_coexists_with_long_term_improvement(build_session):
    company = _company_doc(BUSINESS_TEXT + FINANCE_DECLINE_PROFIT)
    documents = [company, _announcement_doc(), _industry_doc(), *_market_docs()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["judgment_analysis"]
    long_term = analysis["horizons"]["long_term"]
    short_term = analysis["horizons"]["short_term"]
    assert long_term["direction"] == "bullish"
    assert long_term["confidence"] == "medium"
    assert long_term["counter_evidence"]
    assert short_term["direction"] == "bearish"
    assert short_term["direction_label"] == "偏空"
    assert analysis["cycle_relation"]["status"] == "coexist"
    answer = turn["answer"]
    assert "短期利空与长期改善并存" in answer
    assert "偏多情景（条件性）" in answer
    assert "偏空情景（条件性）" in answer
    assert "部分在手订单被取消" in answer
    assert "中长期基本面" in answer and "偏多" in answer
    assert "短期事件" in answer and "偏空" in answer


def test_long_term_core_conflict_keeps_facts_and_omits_direction_and_confidence(build_session):
    documents = [_company_doc(BUSINESS_TEXT + AI_SUPPLY + ORDER_TEXT + FINANCE_CONFLICT),
                 _industry_doc(), *_market_docs()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["judgment_analysis"]
    long_term = analysis["horizons"]["long_term"]
    assert long_term["status"] == "insufficient_evidence"
    assert long_term["direction"] == ""
    assert long_term["direction_label"] == "证据不足"
    assert long_term["confidence"] == ""
    assert long_term["conflict"]["code"] == "financial_conflict"
    assert long_term["facts"]
    answer = turn["answer"]
    assert "方向：证据不足；省略方向与研究信心" in answer
    assert "核心财务证据在同一期间存在不同数值" in answer
    # The verified facts are still readable in the financial section.
    assert "存在口径冲突或不可排序的数值" in answer
    # Only the affected horizon loses its judgment; the short-term one is kept.
    assert analysis["horizons"]["short_term"]["status"] == "judged"


def test_short_term_conflicting_order_events_omit_only_the_affected_judgment(build_session):
    company = _company_doc(BUSINESS_TEXT + AI_SUPPLY + POSITIVE_EVENT + NEGATIVE_EVENT
                           + FINANCE_GROWTH)
    documents = [company, _industry_doc(), *_market_docs()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["judgment_analysis"]
    short_term = analysis["horizons"]["short_term"]
    assert short_term["status"] == "insufficient_evidence"
    assert short_term["direction_label"] == "证据不足"
    assert short_term["conflict"]["code"] == "event_subject_conflict"
    assert analysis["horizons"]["long_term"]["status"] == "judged"
    answer = turn["answer"]
    assert "新签订单持续增加" in answer
    assert "部分在手订单被取消" in answer
    assert "同一事件主题同时存在正面与负面正式披露" in answer


def test_missing_core_evidence_is_insufficient_not_neutral(build_session):
    turn, _ = build_session(documents=[_company_doc(BUSINESS_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["judgment_analysis"]
    for horizon in ("long_term", "short_term"):
        assert analysis["horizons"][horizon]["status"] == "insufficient_evidence"
        assert analysis["horizons"][horizon]["direction_label"] == "证据不足"
    answer = turn["answer"]
    assert "方向：中性" not in answer
    assert "研究信心：高" not in answer
    assert "研究信心：中" not in answer
    assert "研究信心：低" not in answer


def test_flat_evidence_supports_an_explicit_neutral_direction(build_session):
    company = _company_doc(BUSINESS_TEXT + AI_SUPPLY + FINANCE_FLAT)
    documents = [company, _industry_doc(OFFICIAL_FLAT), *_market_docs()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    long_term = turn["result"]["judgment_analysis"]["horizons"]["long_term"]
    assert long_term["status"] == "judged"
    assert long_term["direction"] == "neutral"
    assert long_term["direction_label"] == "中性"
    assert long_term["confidence"] == "medium"
    assert "方向：中性；研究信心：中" in turn["answer"]


def test_events_published_after_the_cutoff_are_excluded(build_session):
    documents = [_company_doc(BUSINESS_TEXT + FINANCE_GROWTH),
                 _announcement_doc(published_at="2026-04-11"), _industry_doc(), *_market_docs()]
    before, _ = build_session(documents=documents, as_of="2026-04-10T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    before_short = before["result"]["judgment_analysis"]["horizons"]["short_term"]
    assert before_short["status"] == "insufficient_evidence"
    assert "部分在手订单被取消" not in before["answer"]
    after, _ = build_session(documents=documents, as_of="2026-04-12T12:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    after_short = after["result"]["judgment_analysis"]["horizons"]["short_term"]
    assert after_short["status"] == "judged"
    assert after_short["direction"] == "bearish"
    assert "部分在手订单被取消" in after["answer"]


class ClaimingLLM(SummaryLLM):
    def _answer(self, text):
        del text
        return ("研究结论评分 85 分。上涨概率 70%。目标价 60 元。"
                "建议买入。预计大盘将上涨。")


def test_model_authored_score_probability_target_and_forecast_are_removed(build_session):
    documents = [_company_doc(), _industry_doc(), *_market_docs()]
    turn, _ = build_session(documents=documents, model_cls=ClaimingLLM)
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "研究结论评分 85 分" not in answer
    assert "上涨概率 70%" not in answer
    assert "目标价 60 元" not in answer
    assert "建议买入" not in answer
    assert "预计大盘将上涨" not in answer
    assert turn["result"]["diagnostics"]["judgment_analysis"]["model_claims_removed"] >= 1
    assert "## 投资研究结论与多空情景" in answer


def test_deterministic_judgment_has_no_probability_or_new_numbers(build_session):
    documents = [_company_doc(), _industry_doc(), *_market_docs()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    section = _section(turn["answer"])
    assert not re.search(r"\d+(?:\.\d+)?\s*[%％]", section)
    assert "上涨概率" not in section and "胜率" not in section
    assert "目标价 60 元" not in section
    assert "建议买入" not in section
    assert "不生成跨维度总分、目标价、交易建议或独立大盘预测" in section


def test_stream_entry_get_export_and_snapshot_share_the_judgment_section(build_session):
    documents = [_company_doc(), _industry_doc(), *_market_docs()]
    turn, session = build_session(documents=documents, stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 投资研究结论与多空情景" in turn["answer"]
    assert session.http.get(session.base).json()["turns"][0]["answer"] == turn["answer"]
    assert "投资研究结论与多空情景" in session.http.get(session.base + "/export?format=md").text
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"] if item["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == turn["answer"]
    assert exported_turn["result"]["judgment_analysis"]["horizons"]["long_term"]["direction"] == "bullish"
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]


def test_ordinary_research_does_not_receive_the_judgment_section(build_session):
    turn, _ = build_session(documents=[_company_doc()], question="公司业务与订单情况", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 投资研究结论与多空情景" not in turn["answer"]
    assert "judgment_analysis" not in turn["result"]


def _card(text, *, citation_id="E1", source_type="company_annual_report",
          company="浪潮信息", title="2025年年度报告", period="2025"):
    from aika.professional_qa import EvidenceCard
    return EvidenceCard(citation_id=citation_id, kind="rag", title=title, source=title,
                        company=company, evidence=text, source_tier="1",
                        source_type=source_type, period=period)


def test_confidence_basis_reports_coverage_when_no_counter_evidence_exists():
    from aika.ai_business import analyze_ai_business
    from aika.financial_analysis import analyze_financials
    from aika.growth_analysis import analyze_growth
    from aika.industry_analysis import analyze_industry
    from aika.judgment_analysis import analyze_judgment

    # The company discloses business, orders and growth but no confirmed AI
    # product/supply association: the medium confidence comes from coverage, not
    # from any counter-evidence or breakpoint.
    business = "公司主营业务为电子元器件分销。" + ORDER_TEXT
    cards = [_card(business + FINANCE_GROWTH),
             _card(OFFICIAL_TWO_PERIODS, citation_id="E2", source_type="industry_report",
                   title="AI服务器行业统计季报")]
    ai = analyze_ai_business("浪潮信息", cards)
    financial = analyze_financials("浪潮信息", cards)
    industry = analyze_industry("浪潮信息", cards)
    growth = analyze_growth("浪潮信息", cards, industry_analysis=industry,
                            financial_analysis=financial)
    judgment = analyze_judgment("浪潮信息", cards, ai_business=ai,
                                industry_analysis=industry,
                                financial_analysis=financial, growth_analysis=growth)
    long_term = judgment["horizons"]["long_term"]
    assert long_term["direction"] == "bullish"
    assert long_term["confidence"] == "medium"
    assert long_term["counter_evidence"] == []
    basis = long_term["confidence_basis"]
    assert "存在反向信号或断点" not in basis
    assert "覆盖不足" in basis


def test_other_subject_cost_amounts_no_longer_leave_the_long_term_judgment_insufficient():
    """Card 03 fixed the false revenue conflict; the downstream judgment now
    follows the recomputed revenue signal and the two horizons can be compared."""
    from aika.ai_business import analyze_ai_business
    from aika.financial_analysis import analyze_financials
    from aika.growth_analysis import analyze_growth
    from aika.industry_analysis import analyze_industry
    from aika.judgment_analysis import analyze_judgment, render_judgment_section

    cards = [
        _card(BUSINESS_TEXT + AI_SUPPLY + ORDER_TEXT + FINANCE_OTHER_SUBJECT_COSTS),
        _card(OFFICIAL_TWO_PERIODS, citation_id="E2", source_type="industry_report",
              title="AI服务器行业统计季报"),
    ]
    financial = analyze_financials("浪潮信息", cards)
    revenue = next(item for item in financial["metrics"]
                   if item["key"] == "revenue")["comparison"]
    assert revenue["status"] == "computed"
    assert revenue["change"] == "20%"
    assert revenue["prior"]["period"] == "2024年度"
    assert revenue["prior"]["raw"] == "1亿元"
    assert revenue["current"]["period"] == "2025年度"
    assert revenue["current"]["raw"] == "12,000万元"
    assert "存在不同数值" not in financial["gaps"]
    ai = analyze_ai_business("浪潮信息", cards)
    industry = analyze_industry("浪潮信息", cards)
    growth = analyze_growth("浪潮信息", cards, industry_analysis=industry,
                            financial_analysis=financial)
    judgment = analyze_judgment("浪潮信息", cards, ai_business=ai,
                                industry_analysis=industry,
                                financial_analysis=financial, growth_analysis=growth)
    long_term = judgment["horizons"]["long_term"]
    assert long_term["status"] == "judged"
    assert long_term["direction"] == "bullish"
    assert long_term["direction_label"] == "偏多"
    assert long_term["confidence"] == "medium"
    assert long_term["signals"]["revenue"] == "增长"
    assert long_term["conflict"] == {}
    assert judgment["cycle_relation"]["status"] == "aligned"
    section = render_judgment_section(judgment)
    assert "方向：偏多；研究信心：中" in section
    assert "营业收入同期方向增长" in section
    assert "两个周期的方向一致，均为偏多" in section
    assert "核心财务证据在同一期间存在不同数值" not in section
    assert "财务证据在同一期间存在不同数值" not in section


def test_rendered_judgment_section_is_verifiable_and_publishable():
    from aika.agents.verification import verify_answer_support
    from aika.ai_business import analyze_ai_business
    from aika.financial_analysis import analyze_financials
    from aika.growth_analysis import analyze_growth
    from aika.industry_analysis import analyze_industry
    from aika.judgment_analysis import analyze_judgment, render_judgment_section
    from aika.market_analysis import analyze_market
    from aika.question_planner import QuestionPlan
    from aika.research_publication import claims_safe
    from aika.valuation_analysis import analyze_valuation

    cards = [
        _card(BUSINESS_TEXT + AI_SUPPLY + ORDER_TEXT + FINANCE_GROWTH),
        _card(OFFICIAL_TWO_PERIODS, citation_id="E2", source_type="industry_report",
              title="AI服务器行业统计季报"),
        _card(MARKET_CAP, citation_id="E3", source_type="news", title="A股市场行情日报",
              period=""),
        _card(MARKET_INDEX, citation_id="E4", source_type="news", title="A股市场行情日报",
              period=""),
    ]
    as_of = "2026-06-01T12:00:00+08:00"
    ai = analyze_ai_business("浪潮信息", cards)
    market = analyze_market("浪潮信息", cards, as_of=as_of)
    industry = analyze_industry("浪潮信息", cards)
    financial = analyze_financials("浪潮信息", cards)
    growth = analyze_growth("浪潮信息", cards, industry_analysis=industry,
                            financial_analysis=financial)
    valuation = analyze_valuation("浪潮信息", cards, as_of=as_of, financial_analysis=financial)
    judgment = analyze_judgment("浪潮信息", cards, as_of=as_of, ai_business=ai,
                                market_analysis=market, industry_analysis=industry,
                                financial_analysis=financial, growth_analysis=growth,
                                valuation_analysis=valuation)
    section = render_judgment_section(judgment)
    assert "## 投资研究结论与多空情景" in section
    plan = QuestionPlan(question=QUESTION, answer_type="company_profile", companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, cards, cards, question=plan.question)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)
