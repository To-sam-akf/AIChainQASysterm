"""Deterministic financial analysis and recomputable period change through the session entry."""
from __future__ import annotations

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)


BUSINESS_TEXT = "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
GROWTH_TEXT = BUSINESS_TEXT + "公司2024年度营业收入为1亿元，2025年度营业收入为12,000万元，同比增长20%。"
FINANCIALS_TEXT = (
    BUSINESS_TEXT + "公司2024年度营业收入为1亿元，2025年度营业收入为12,000万元。"
    "公司2024年度归属于上市公司股东的净利润为5,000万元，2025年度归属于上市公司股东的净利润为6,000万元。"
    "公司2024年度经营活动产生的现金流量净额为8,000万元，2025年度经营活动产生的现金流量净额为7,000万元。"
)


def _doc(report_id, text, *, title="2025年年度报告", source_type="company_annual_report",
         period="2025", published_at="2026-04-01", page="12", section="主要会计数据"):
    return {"report_id": report_id, "text": text, "title": title, "source_type": source_type,
            "period": period, "published_at": published_at, "page": page, "section": section}


@pytest.fixture
def build_session(tmp_path, monkeypatch):
    created = []

    def build(*, documents, question="主营业务与 AI 业务关联", stream=False,
              model_cls=SummaryLLM, as_of="2026-06-01T12:00:00+08:00", stock=True):
        model = model_cls(agents=("rag",))
        session = build_stock_session(tmp_path, monkeypatch, model=model, documents=documents,
                                      directory=f"conversations-{len(created)}")
        created.append(session)
        turn = submit_stock_turn(session, question=question, as_of=as_of, stream=stream,
                                 research=stock)
        return turn, session.store, session.cid, session.http, session.base

    yield build
    for session in reversed(created):
        close_stock_session(session)


def test_revenue_growth_from_100m_to_12000wan_is_recomputable(build_session):
    turn, _, _, http, base = build_session(
        documents=[_doc("annual_000977_2025", GROWTH_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["financial_analysis"]
    revenue = next(item for item in analysis["metrics"] if item["key"] == "revenue")
    comparison = revenue["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["change"] == "20%"
    assert comparison["direction"] == "增长"
    assert comparison["formula"] == "(2025年度 12,000万元 − 2024年度 1亿元) ÷ 2024年度 1亿元 = 20%"
    assert comparison["prior"]["raw"] == "1亿元"
    assert comparison["prior"]["period"] == "2024年度"
    assert comparison["current"]["raw"] == "12,000万元"
    assert comparison["current"]["period"] == "2025年度"
    assert comparison["current"]["unit"] == "万元"
    assert comparison["prior"]["citation_id"] == "E1"
    assert comparison["current"]["citation_id"] == "E1"
    assert analysis["citation_ids"] == ["E1"]
    answer = turn["answer"]
    assert "## 财务与确定性计算" in answer
    assert "增长 20%" in answer
    assert comparison["formula"] in answer
    assert "1亿元" in answer and "12,000万元" in answer
    assert "[E1]" in answer and "来源：2025年年度报告" in answer
    assert turn["result"]["diagnostics"]["financial_analysis"]["metrics"]["revenue"]["status"] == "computed"
    assert turn["result"]["answer"] == answer
    assert answer in http.get(base + "/export?format=md").text
    snapshot = http.get(base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer


CURRENCY_TEXT = "公司2024年度营业收入为1亿美元，2025年度营业收入为12,000万元。"
PERIOD_TEXT = "公司2025年第一季度营业收入为3,000万元，2025年度营业收入为12,000万元。"
SCOPE_TEXT = "公司2024年度母公司口径营业收入为1亿元，2025年度合并口径营业收入为12,000万元。"
ZERO_TEXT = ("公司2024年度归属于上市公司股东的净利润为0元，"
             "2025年度归属于上市公司股东的净利润为5,000万元。")
DECLINE_TEXT = "公司2024年度营业收入为12,000万元，2025年度营业收入为9,000万元。"
FLAT_TEXT = "公司2024年度营业收入为1亿元，2025年度营业收入为10,000万元。"


def _metric(turn, key):
    analysis = turn["result"]["financial_analysis"]
    return next(item for item in analysis["metrics"] if item["key"] == key)


def test_different_currency_is_not_comparable_and_reports_reason(build_session):
    turn, _, _, http, base = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + CURRENCY_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "币种不同" in comparison["reason"] and "美元" in comparison["reason"]
    assert comparison["prior"]["currency"] == "USD"
    assert comparison["current"]["currency"] == "CNY"
    assert "1亿美元" in turn["answer"] and "12,000万元" in turn["answer"]
    finance_section = turn["answer"].split("## 财务与确定性计算")[1]
    assert "增长 20%" not in finance_section
    assert "未计算增速" in finance_section


def test_different_period_length_is_not_comparable(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + PERIOD_TEXT)])
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "期间不同" in comparison["reason"]
    assert "第一季度" in comparison["reason"] and "2025年度" in comparison["reason"]
    assert "增长 20%" not in turn["answer"]
    assert "未计算增速" in turn["answer"]


def test_different_consolidation_scope_is_not_comparable(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + SCOPE_TEXT)])
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "合并范围不同" in comparison["reason"]
    assert "母公司口径" in comparison["reason"] and "合并口径" in comparison["reason"]
    assert "增长 20%" not in turn["answer"]
    assert "未计算增速" in turn["answer"]


def test_zero_denominator_outputs_no_growth_rate(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + ZERO_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    comparison = _metric(turn, "net_profit")["comparison"]
    assert comparison["status"] == "zero_denominator"
    assert "分母为零" in comparison["reason"]
    finance_section = turn["answer"].split("## 财务与确定性计算")[1]
    assert "分母为零" in finance_section
    assert "增长 " not in finance_section
    assert "0元" in finance_section and "5,000万元" in finance_section


def test_decline_and_flat_change_keep_formula_and_direction(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + DECLINE_TEXT)])
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["direction"] == "下降"
    assert comparison["change"] == "25%"
    assert "下降 25%" in turn["answer"]
    assert "= -25%" in turn["answer"]
    flat, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + FLAT_TEXT)])
    flat_comparison = _metric(flat, "revenue")["comparison"]
    assert flat_comparison["status"] == "computed"
    assert flat_comparison["direction"] == "持平"
    assert flat_comparison["change"] == "0%"


def test_all_three_metrics_are_analysed_from_formal_disclosure(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", FINANCIALS_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["financial_analysis"]
    assert [metric["key"] for metric in analysis["metrics"]] == [
        "revenue", "net_profit", "operating_cash_flow"]
    assert _metric(turn, "revenue")["comparison"]["change"] == "20%"
    assert _metric(turn, "net_profit")["comparison"]["change"] == "20%"
    assert _metric(turn, "operating_cash_flow")["comparison"]["direction"] == "下降"
    assert "归母净利润" in turn["answer"]
    assert "经营活动产生的现金流量净额" in turn["answer"]
    assert turn["result"]["diagnostics"]["financial_analysis"]["metrics"]["revenue"]["status"] == "computed"


def test_missing_financial_data_is_reported_as_a_gap(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["financial_analysis"]
    assert all(metric["comparison"]["status"] == "missing" for metric in analysis["metrics"])
    assert "## 财务与确定性计算" in turn["answer"]
    assert "缺少可核验的财务数据" in turn["answer"]
    finance_section = turn["answer"].split("## 财务与确定性计算")[1].split("## ")[0]
    assert "增长" not in finance_section


def test_third_party_financial_lead_is_not_used_for_deterministic_calculation(build_session):
    turn, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", BUSINESS_TEXT),
        _doc("research_AP20260101", "研报预计公司2025年度营业收入为12亿元，2024年度为10亿元。",
             title="AI 产业链专题研报", source_type="broker_research",
             published_at="2026-04-02", period="2025")])
    analysis = turn["result"]["financial_analysis"]
    revenue = _metric(turn, "revenue")["comparison"]
    assert revenue["status"] == "missing"
    assert analysis["third_party_leads"]
    assert "第三方线索" in turn["answer"]
    assert "未用于确定性计算" in turn["answer"]
    assert "增长 20%" not in turn["answer"]


def test_range_phrasing_without_periods_outputs_no_growth(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + "公司营业收入从1亿元增长到12,000万元。")])
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "missing_period"
    assert "所属期" in turn["answer"]
    assert "增长 20%" not in turn["answer"]


def test_model_authored_growth_claim_is_removed_when_not_recomputable(build_session):
    class WrongClaimLLM(SummaryLLM):
        def _answer(self, text):
            del text
            return "公司营业收入同比增长 35%。[E1]"

    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", GROWTH_TEXT)], model_cls=WrongClaimLLM)
    assert turn["status"] == "completed", turn.get("error")
    assert "35%" not in turn["answer"]
    assert "增长 20%" in turn["answer"]
    assert turn["result"]["diagnostics"]["financial_analysis"]["model_claims_removed"] == 1


def test_stream_entry_get_export_and_snapshot_share_the_section(build_session):
    turn, store, cid, http, base = build_session(
        documents=[_doc("annual_000977_2025", GROWTH_TEXT)], stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 财务与确定性计算" in turn["answer"]
    assert "增长 20%" in turn["answer"]
    assert http.get(base).json()["turns"][0]["answer"] == turn["answer"]
    assert "增长 20%" in http.get(base + "/export?format=md").text
    exported = http.get(base + "/export?format=json").json()
    exported_turn = next(t for t in exported["turns"] if t["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == turn["answer"]
    assert exported_turn["result"]["financial_analysis"]["metrics"][0]["comparison"]["status"] == "computed"
    snapshot = http.get(base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]


def test_financial_section_respects_analysis_cutoff(build_session):
    before, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", BUSINESS_TEXT + GROWTH_TEXT.split(BUSINESS_TEXT)[1],
             published_at="2026-04-01", period="2025"),
        _doc("annual_000977_2026", "公司2025年度营业收入为12,000万元，2026年度营业收入为15,000万元。",
             title="2026年年度报告", published_at="2026-04-11", period="2026"),
    ], as_of="2026-04-10T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    assert "15,000万元" not in before["answer"]
    assert "2026年度" not in before["answer"].split("## 财务与确定性计算")[1]
    assert _metric(before, "revenue")["comparison"]["change"] == "20%"
    after, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", BUSINESS_TEXT + GROWTH_TEXT.split(BUSINESS_TEXT)[1],
             published_at="2026-04-01", period="2025"),
        _doc("annual_000977_2026", "公司2025年度营业收入为12,000万元，2026年度营业收入为15,000万元。",
             title="2026年年度报告", published_at="2026-04-11", period="2026"),
    ], as_of="2026-04-12T12:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    assert "15,000万元" in after["answer"]
    assert _metric(after, "revenue")["comparison"]["change"] == "25%"


def test_ordinary_research_does_not_receive_the_financial_section(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", GROWTH_TEXT)],
        question="浪潮信息主营业务与 AI 业务关联是什么", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 财务与确定性计算" not in turn["answer"]
    assert "financial_analysis" not in turn["result"]


def test_render_section_and_verification_are_compatible_with_publication_rules():
    from aika.professional_qa import EvidenceCard
    from aika.question_planner import QuestionPlan
    from aika.agents.verification import verify_answer_support
    from aika.financial_analysis import analyze_financials, render_financial_section
    from aika.research_publication import claims_safe

    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                        source="2025年年度报告", company="浪潮信息",
                        evidence=BUSINESS_TEXT + GROWTH_TEXT.split(BUSINESS_TEXT)[1],
                        source_tier="1", source_type="company_annual_report", period="2025")
    analysis = analyze_financials("浪潮信息", [card])
    section = render_financial_section(analysis)
    plan = QuestionPlan(question="主营业务与 AI 业务关联", answer_type="company_profile",
                        companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, [card], [card], question=plan.question)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)


def test_otherwise_unverifiable_cross_period_math_stays_pending():
    """The generic verifier must not accept cross-period arithmetic without the declared formula."""
    from aika.numeric_evidence import arithmetic, quantities

    evidence = ("单位：万元\n| 项目 | 2025 年 | 2024 年 |\n|---|---|---|\n"
                "| 研发费用 | 100.00 | 10.00 |\n")
    outcomes = arithmetic("100万元 - 10万元 = 90万元", quantities(evidence))
    assert outcomes[0]["status"] == "pending"


def test_no_financial_section_when_no_company_scope():
    from aika.financial_analysis import analyze_financials
    assert analyze_financials("", [], stock_code="") is None


def test_foreign_currency_same_currency_is_not_computed_by_the_first_phase():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [{
        "citation_id": "E1", "kind": "rag", "title": "2025年年度报告",
        "source": "2025年年度报告", "source_type": "company_annual_report",
        "company": "浪潮信息", "period": "2025",
        "evidence": "公司2024年度营业收入为1亿美元，2025年度营业收入为1.2亿美元。"}])
    comparison = next(item for item in analysis["metrics"]
                      if item["key"] == "revenue")["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "人民币" in comparison["reason"]
    assert "增长 20%" not in render_financial_section(analysis)


def test_same_quarter_change_is_recomputed_and_publishable(build_session):
    text = ("公司2025年第一季度营业收入为3,000万元，"
            "2024年第一季度营业收入为2,500万元。")
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + text, period="2025")])
    assert turn["status"] == "completed", turn.get("error")
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["change"] == "20%"
    assert "2025年第一季度" in comparison["formula"]
    assert "增长 20%" in turn["answer"]


PERIOD_LABEL_FORMULAS = (
    ("annual", "公司2024年度营业收入为1亿元，2025年度营业收入为12,000万元。",
     "2024年度", "2025年度"),
    ("quarter", "公司2024年第一季度营业收入为2,500万元，2025年第一季度营业收入为3,000万元。",
     "2024年第一季度", "2025年第一季度"),
    ("half", "公司2024年上半年营业收入为5,000万元，2025年上半年营业收入为6,000万元。",
     "2024年上半年", "2025年上半年"),
    ("nine_months", "公司2024年前三季度营业收入为1亿元，2025年前三季度营业收入为12,000万元。",
     "2024年前三季度", "2025年前三季度"),
)


def test_formula_period_labels_stay_recognized_by_numeric_evidence():
    """Defect ① is left open, but rendered labels stay verifiable by existing syntax.

    The financial section keeps comparing grain labels; the compatibility pin
    only asserts that annual, quarterly, half-year and nine-month formula
    labels match ``numeric_evidence.PERIOD_CHANGE`` and that a same-quarter
    formula across two years is still accepted by ``period_change``.
    """
    from aika.financial_analysis import analyze_financials, render_financial_section
    from aika.numeric_evidence import PERIOD_CHANGE, period_change, quantities

    for name, text, prior_label, current_label in PERIOD_LABEL_FORMULAS:
        card = {"citation_id": "E1", "kind": "rag", "title": "2025年年度报告",
                "source": "2025年年度报告", "source_type": "company_annual_report",
                "company": "浪潮信息", "period": "2025", "evidence": text}
        analysis = analyze_financials("浪潮信息", [card])
        comparison = next(item for item in analysis["metrics"]
                          if item["key"] == "revenue")["comparison"]
        assert comparison["status"] == "computed", name
        assert comparison["formula"].startswith(f"({current_label} "), name
        assert f"− {prior_label} " in comparison["formula"], name

        lines = [line for line in render_financial_section(analysis).splitlines()
                 if line.lstrip().startswith("公式：")]
        assert len(lines) == 1, name
        match = PERIOD_CHANGE.search(lines[0])
        assert match is not None, name
        assert match["current"].startswith(current_label), name
        assert match["prior"].startswith(prior_label), name
        assert match["divisor"].startswith(prior_label), name

        outcomes = period_change(lines[0], quantities(text))
        assert outcomes and outcomes[0]["status"] == "supported", (name, outcomes)
        if name == "quarter":
            # Same quarter across two years is still accepted by the shared
            # verifier; this pins compatibility without changing numeric_evidence.
            assert prior_label.endswith("第一季度") and current_label.endswith("第一季度")
            assert prior_label[:4] != current_label[:4]


def _finance_card(text):
    return {"citation_id": "E1", "kind": "rag", "title": "2025年年度报告",
            "source": "2025年年度报告", "source_type": "company_annual_report",
            "company": "浪潮信息", "period": "2025", "evidence": text}


def _analysis_metric(analysis, key):
    return next(item for item in analysis["metrics"] if item["key"] == key)


OTHER_SUBJECT_PHRASES = (
    "营业成本", "销售费用", "利润总额", "毛利额", "研发投入", "资产总额",
    "负债总额", "所有者权益", "投资活动现金流", "应收款项", "应付款项",
    "存货", "股本", "现金分红", "总市值", "订单金额", "合同金额", "税金",
)


@pytest.mark.parametrize("subject", OTHER_SUBJECT_PHRASES)
def test_amount_after_other_financial_subject_is_not_bound_to_revenue(subject):
    """The conservative subject list keeps other-subject amounts out of revenue."""
    from aika.financial_analysis import analyze_financials

    analysis = analyze_financials("浪潮信息", [_finance_card(
        f"公司2025年度营业收入为1亿元，{subject}为6,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "single", subject
    assert comparison["value"]["raw"] == "1亿元", subject
    assert comparison["value"]["period"] == "2025年度", subject
    assert "营业收入缺少可比上期数据。" in analysis["gaps"], subject


def test_other_subject_amount_single_period_reports_gap_not_conflict():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [
        _finance_card("公司2025年度营业收入为1亿元，营业成本为6,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "single"
    assert comparison["value"]["raw"] == "1亿元"
    assert comparison["value"]["period"] == "2025年度"
    assert analysis["gaps"][0] == "营业收入缺少可比上期数据。"
    assert not any("冲突" in gap or "不同数值" in gap for gap in analysis["gaps"])
    section = render_financial_section(analysis)
    assert "营业收入：2025年度 1亿元；缺少可比上期数据，未计算同期变化。" in section
    assert "6,000万元" not in section
    assert "存在不同数值" not in section
    assert "增长" not in section


def test_other_subject_amounts_are_excluded_and_two_revenue_periods_recompute_growth():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2024年度营业收入为1亿元，营业成本为6,000万元，"
        "2025年度营业收入为12,000万元，营业成本为7,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["direction"] == "增长"
    assert comparison["change"] == "20%"
    assert comparison["formula"] == (
        "(2025年度 12,000万元 − 2024年度 1亿元) ÷ 2024年度 1亿元 = 20%")
    assert comparison["prior"]["raw"] == "1亿元"
    assert comparison["prior"]["period"] == "2024年度"
    assert comparison["current"]["raw"] == "12,000万元"
    assert comparison["current"]["period"] == "2025年度"
    section = render_financial_section(analysis)
    assert "增长 20%" in section
    assert comparison["formula"] in section
    assert "6,000万元" not in section and "7,000万元" not in section
    assert "存在不同数值" not in section


def test_other_subject_amount_in_another_period_does_not_create_growth():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2025年度营业收入为1亿元，2024年度营业成本为6,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "single"
    assert comparison["value"]["raw"] == "1亿元"
    assert comparison["value"]["period"] == "2025年度"
    section = render_financial_section(analysis)
    assert "增长" not in section
    assert "6,000万元" not in section


def test_unrecognized_subject_amount_keeps_the_conservative_binding():
    from aika.financial_analysis import analyze_financials, render_financial_section

    # “其他收益” is deliberately outside the conservative subject list.
    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2025年度营业收入为1亿元，其他收益为6,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "conflict"
    assert comparison["period"] == "2025年度"
    assert [value["raw"] for value in comparison["values"]] == ["1亿元", "6,000万元"]
    assert "同一期间（2025年度）存在不同数值" in comparison["reason"]
    section = render_financial_section(analysis)
    assert "存在不同数值" in section
    assert "增长" not in section


def test_same_metric_multi_period_and_range_phrasing_keep_their_binding():
    from aika.financial_analysis import analyze_financials, render_financial_section

    multi = analyze_financials("浪潮信息", [_finance_card(
        "公司2024年度营业收入为1亿元，2025年度营业收入为12,000万元。")])
    comparison = _analysis_metric(multi, "revenue")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["change"] == "20%"
    assert comparison["prior"]["raw"] == "1亿元"
    assert comparison["current"]["raw"] == "12,000万元"

    ranged = analyze_financials("浪潮信息", [_finance_card(
        "公司营业收入从1亿元增长到12,000万元。")])
    range_comparison = _analysis_metric(ranged, "revenue")["comparison"]
    assert range_comparison["status"] == "missing_period"
    assert [value["raw"] for value in range_comparison["values"]] == ["1亿元", "12,000万元"]
    section = render_financial_section(ranged)
    assert "所属期" in section
    assert "增长 20%" not in section


def test_multi_sentence_same_period_revenue_conflict_is_still_reported():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2025年度营业收入为12,000万元。公司2025年度营业收入为13,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "conflict"
    assert comparison["period"] == "2025年度"
    assert [value["raw"] for value in comparison["values"]] == ["12,000万元", "13,000万元"]
    assert "同一期间（2025年度）存在不同数值" in comparison["reason"]
    section = render_financial_section(analysis)
    assert "存在不同数值" in section
    assert "增长" not in section


def test_current_metric_labels_do_not_exclude_their_own_amounts():
    from aika.financial_analysis import analyze_financials

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2024年度归属于上市公司股东的净利润为5,000万元，"
        "2025年度归属于上市公司股东的净利润为6,000万元；"
        "公司2024年度经营活动产生的现金流量净额为8,000万元，"
        "2025年度经营活动产生的现金流量净额为7,000万元。")])
    net_profit = _analysis_metric(analysis, "net_profit")["comparison"]
    assert net_profit["status"] == "computed"
    assert net_profit["change"] == "20%"
    cash_flow = _analysis_metric(analysis, "operating_cash_flow")["comparison"]
    assert cash_flow["status"] == "computed"
    assert cash_flow["direction"] == "下降"
    assert cash_flow["change"] == "12.5%"


COST_REVENUE_SINGLE_TEXT = "公司2025年度营业收入为1亿元，营业成本为6,000万元。"
COST_REVENUE_TWO_PERIOD_TEXT = (
    "公司2024年度营业收入为1亿元，营业成本为6,000万元，"
    "2025年度营业收入为12,000万元，营业成本为7,000万元。"
)


def test_other_subject_amount_no_conflict_is_visible_through_the_session_entry(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + COST_REVENUE_SINGLE_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["financial_analysis"]
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "single"
    assert comparison["value"]["raw"] == "1亿元"
    assert comparison["value"]["period"] == "2025年度"
    assert "营业收入缺少可比上期数据。" in analysis["gaps"]
    answer = turn["answer"]
    finance_section = answer.split("## 财务与确定性计算")[1].split("## ")[0]
    assert "营业收入：2025年度 1亿元；缺少可比上期数据，未计算同期变化。" in finance_section
    assert "6,000万元" not in finance_section
    assert "存在不同数值" not in finance_section
    assert "同一期间" not in finance_section
    assert "增长" not in finance_section
    assert turn["result"]["answer"] == answer
    assert turn["result"]["diagnostics"]["financial_analysis"]["metrics"]["revenue"]["status"] == "single"


def test_two_period_revenue_with_other_subject_costs_recomputes_growth_in_the_answer(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", BUSINESS_TEXT + COST_REVENUE_TWO_PERIOD_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    comparison = _metric(turn, "revenue")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["change"] == "20%"
    assert comparison["formula"] == (
        "(2025年度 12,000万元 − 2024年度 1亿元) ÷ 2024年度 1亿元 = 20%")
    answer = turn["answer"]
    finance_section = answer.split("## 财务与确定性计算")[1].split("## ")[0]
    assert "增长 20%" in finance_section
    assert comparison["formula"] in finance_section
    assert "6,000万元" not in finance_section and "7,000万元" not in finance_section
    assert "存在不同数值" not in finance_section
    assert turn["result"]["answer"] == answer
    assert turn["result"]["diagnostics"]["financial_analysis"]["metrics"]["revenue"]["status"] == "computed"


# Card 03 review fix: a non-numeric qualifier/alias parenthetical describes the
# current metric itself (e.g. “（以下简称净利润）”“（不含营业成本）”), so it must
# not trigger the conservative other-subject exclusion. Numeric parentheticals
# and parentheticals without a qualifier marker keep the conservative check.
ALIAS_PARENTHETICALS = (
    "（以下简称净利润）", "（简称净利润）", "（下称净利润）", "（即净利润）",
    "(以下简称净利润)",
)
QUALIFIER_PARENTHETICALS = (
    "（扣除股份支付费用后）", "（剔除股份支付费用后）", "（去除股份支付费用后）",
    "（不含营业成本）", "（不包含营业成本）", "（含营业成本）", "（包括营业成本）",
    "（其中营业成本）", "(不含营业成本)",
)


@pytest.mark.parametrize("parenthetical", ALIAS_PARENTHETICALS)
def test_non_numeric_alias_parenthetical_keeps_two_period_net_profit_binding(parenthetical):
    from aika.financial_analysis import analyze_financials

    analysis = analyze_financials("浪潮信息", [_finance_card(
        f"公司2025年度归属于上市公司股东的净利润{parenthetical}为1亿元，"
        "2024年度归属于上市公司股东的净利润为8,000万元。")])
    comparison = _analysis_metric(analysis, "net_profit")["comparison"]
    assert comparison["status"] == "computed", parenthetical
    assert comparison["change"] == "25%", parenthetical
    assert comparison["prior"]["period"] == "2024年度", parenthetical
    assert comparison["prior"]["raw"] == "8,000万元", parenthetical
    assert comparison["current"]["period"] == "2025年度", parenthetical
    assert comparison["current"]["raw"] == "1亿元", parenthetical


@pytest.mark.parametrize("parenthetical", QUALIFIER_PARENTHETICALS)
def test_non_numeric_qualifier_parenthetical_keeps_two_period_revenue_binding(parenthetical):
    from aika.financial_analysis import analyze_financials

    analysis = analyze_financials("浪潮信息", [_finance_card(
        f"2025年度营业收入{parenthetical}为1亿元，2024年度营业收入为8,000万元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "computed", parenthetical
    assert comparison["change"] == "25%", parenthetical
    assert comparison["prior"]["period"] == "2024年度", parenthetical
    assert comparison["prior"]["raw"] == "8,000万元", parenthetical
    assert comparison["current"]["period"] == "2025年度", parenthetical
    assert comparison["current"]["raw"] == "1亿元", parenthetical


def test_net_profit_alias_parenthetical_keeps_single_period_amount():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2025年度归属于上市公司股东的净利润（以下简称净利润）为5,000万元。")])
    comparison = _analysis_metric(analysis, "net_profit")["comparison"]
    assert comparison["status"] == "single"
    assert comparison["value"]["period"] == "2025年度"
    assert comparison["value"]["raw"] == "5,000万元"
    assert "归母净利润缺少可比上期数据。" in analysis["gaps"]
    section = render_financial_section(analysis)
    assert "归母净利润：2025年度 5,000万元；缺少可比上期数据，未计算同期变化。" in section
    assert "存在不同数值" not in section


def test_net_profit_alias_parenthetical_uses_latest_two_periods_when_three_are_disclosed():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2023年度归属于上市公司股东的净利润为8,000万元，"
        "2024年度归属于上市公司股东的净利润为1亿元，"
        "2025年度归属于上市公司股东的净利润（以下简称净利润）为1.2亿元。")])
    comparison = _analysis_metric(analysis, "net_profit")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["change"] == "20%"
    assert comparison["prior"]["period"] == "2024年度"
    assert comparison["prior"]["raw"] == "1亿元"
    assert comparison["current"]["period"] == "2025年度"
    assert comparison["current"]["raw"] == "1.2亿元"
    assert comparison["formula"] == (
        "(2025年度 1.2亿元 − 2024年度 1亿元) ÷ 2024年度 1亿元 = 20%")
    section = render_financial_section(analysis)
    assert comparison["formula"] in section
    assert "增长 20%" in section


def test_cash_flow_alias_parenthetical_keeps_decline_across_two_periods():
    from aika.financial_analysis import analyze_financials

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2024年度经营活动产生的现金流量净额为8,000万元，"
        "2025年度经营活动产生的现金流量净额（以下简称现金流）为7,000万元。")])
    comparison = _analysis_metric(analysis, "operating_cash_flow")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["direction"] == "下降"
    assert comparison["change"] == "12.5%"
    assert comparison["prior"]["period"] == "2024年度"
    assert comparison["prior"]["raw"] == "8,000万元"
    assert comparison["current"]["period"] == "2025年度"
    assert comparison["current"]["raw"] == "7,000万元"


def test_excluding_cost_qualifier_uses_latest_two_periods_when_three_are_disclosed():
    from aika.financial_analysis import analyze_financials, render_financial_section

    analysis = analyze_financials("浪潮信息", [_finance_card(
        "2023年度营业收入为8,000万元，2024年度营业收入为1亿元，"
        "2025年度营业收入（不含营业成本）为1.2亿元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "computed"
    assert comparison["change"] == "20%"
    assert comparison["prior"]["period"] == "2024年度"
    assert comparison["prior"]["raw"] == "1亿元"
    assert comparison["current"]["period"] == "2025年度"
    assert comparison["current"]["raw"] == "1.2亿元"
    section = render_financial_section(analysis)
    assert "增长 20%" in section


def test_numeric_parenthetical_is_not_exempt_from_the_other_subject_check():
    from aika.financial_analysis import analyze_financials

    # A parenthetical that contains digits is not a qualifier/alias exemption:
    # its subject words still keep the conservative exclusion, so an amount
    # stated after it is not bound to the current metric.
    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2025年度营业收入（其中营业成本为6,000万元）为1亿元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "missing"


def test_unmarked_non_numeric_parenthetical_keeps_the_conservative_exclusion():
    from aika.financial_analysis import analyze_financials

    # Without a qualifier/alias marker the parenthetical is not exempt, even
    # when it has no digits; “营业成本” still excludes the following amount.
    analysis = analyze_financials("浪潮信息", [_finance_card(
        "公司2025年度营业收入（营业成本）为1亿元。")])
    comparison = _analysis_metric(analysis, "revenue")["comparison"]
    assert comparison["status"] == "missing"


def test_metric_entry_returns_the_matching_metric_mapping():
    from aika.financial_analysis import metric_entry

    revenue = {"key": "revenue", "comparison": {"status": "computed"}}
    net_profit = {"key": "net_profit", "comparison": {"status": "single"}}
    analysis = {"metrics": [revenue, net_profit]}
    assert metric_entry(analysis, "revenue") is revenue
    assert metric_entry(analysis, "net_profit") is net_profit


def test_metric_entry_returns_none_when_the_key_is_missing():
    from aika.financial_analysis import metric_entry

    analysis = {"metrics": [{"key": "revenue", "comparison": {"status": "computed"}}]}
    assert metric_entry(analysis, "net_profit") is None
    assert metric_entry(analysis, "") is None


def test_metric_entry_returns_none_without_metrics():
    from aika.financial_analysis import metric_entry

    assert metric_entry({}, "revenue") is None
    assert metric_entry({"metrics": []}, "revenue") is None
    assert metric_entry({"metrics": None}, "revenue") is None


@pytest.mark.parametrize("analysis", [None, "analysis", [{"key": "revenue"}], 42])
def test_metric_entry_returns_none_for_non_mapping_analysis(analysis):
    from aika.financial_analysis import metric_entry

    assert metric_entry(analysis, "revenue") is None


def test_metric_entry_returns_the_first_matching_metric_for_duplicate_keys():
    from aika.financial_analysis import metric_entry

    first = {"key": "revenue", "comparison": {"status": "computed"}}
    second = {"key": "revenue", "comparison": {"status": "single"}}
    assert metric_entry({"metrics": [first, second]}, "revenue") is first
