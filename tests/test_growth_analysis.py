"""Deterministic competitive and growth analysis through the single-stock session entry."""
from __future__ import annotations

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

QUESTION = "竞争与成长"

BUSINESS_TEXT = "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
ORDER_ONLY = "公司新签订单持续增加，在手订单充足，已批量交付客户。"
ORDER_TEXT = BUSINESS_TEXT + ORDER_ONLY
FINANCE_TEXT = (
    "2024年度营业收入1亿元，2025年度营业收入12,000万元。"
    "2024年度归属于上市公司股东的净利润5,000万元，2025年度归属于上市公司股东的净利润8,000万元。"
)
RISK_TEXT = "公司面临市场竞争加剧和价格战风险，毛利率存在下降压力。"
DECLINE_TEXT = (
    "2024年度营业收入1亿元，2025年度营业收入12,000万元。"
    "2024年度归属于上市公司股东的净利润8,000万元，2025年度归属于上市公司股东的净利润5,000万元。"
)
OFFICIAL_TWO_PERIODS = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
)
SINGLE_PERIOD = "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"


def _doc(report_id, text, *, title="2025年年度报告", source_type="company_annual_report",
         period="2025", published_at="2026-04-01", page="12", section="经营情况"):
    return {"report_id": report_id, "text": text, "title": title,
            "source_type": source_type, "period": period, "published_at": published_at,
            "page": page, "section": section}


def _company_doc(text=ORDER_TEXT + FINANCE_TEXT + RISK_TEXT, **kwargs):
    return _doc("annual_000977_2025", text, **kwargs)


def _industry_doc(text=OFFICIAL_TWO_PERIODS, **kwargs):
    return _doc("industry_ai_server_2025", text, title="AI服务器行业统计季报",
                source_type="industry_report", period="2025", section="行业数据", **kwargs)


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


def test_chain_shows_demand_order_revenue_profit_and_distinguishes_nature(build_session):
    turn, session = build_session(documents=[_company_doc(), _industry_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    stages = {stage["stage"]: stage for stage in analysis["chain"]}
    assert list(stages) == ["demand", "order", "revenue", "profit"]
    assert stages["demand"]["kind"] == "fact"
    assert stages["demand"]["status"] == "up"
    assert stages["order"]["kind"] == "fact"
    assert stages["order"]["status"] == "evidence"
    assert stages["revenue"]["kind"] == "calculation"
    assert stages["revenue"]["status"] == "computed"
    assert stages["revenue"]["direction"] == "增长"
    assert stages["profit"]["kind"] == "calculation"
    assert stages["profit"]["direction"] == "增长"
    assert [link["kind"] for link in analysis["links"]] == ["inference"] * 3
    assert [(link["from"], link["to"], link["status"]) for link in analysis["links"]] == [
        ("demand", "order", "linked"), ("order", "revenue", "linked"),
        ("revenue", "profit", "linked")]
    assert analysis["breakpoints"] == []
    answer = turn["answer"]
    assert "## 经营、竞争与成长" in answer
    assert "需求（事实）" in answer and "AI服务器出货量" in answer and "发布机构：国家统计局" in answer
    assert "订单（事实）" in answer and "新签订单持续增加" in answer
    assert "收入（计算）" in answer and "2025年度 12,000万元" in answer
    assert "利润（计算）" in answer and "2025年度 8,000万元" in answer
    assert "联系（推断）" in answer
    assert "不构成需求转化为订单的因果证明" in answer
    assert "公开证据无法确认收入增量全部来自这些订单" in answer
    assert "不能仅据此确认利润变化来自收入变化" in answer
    assert "竞争风险（公司正式披露）：公司面临市场竞争加剧" in answer
    assert "反向证据（公司正式披露）：毛利率存在下降压力" in answer
    assert "[E1]" in answer and "[E2]" in answer
    assert "来源：2025年年度报告" in answer and "来源：AI服务器行业统计季报" in answer
    diagnostics = turn["result"]["diagnostics"]["growth_analysis"]
    assert diagnostics["chain"]["demand"]["status"] == "up"
    assert diagnostics["chain"]["revenue"]["direction"] == "增长"
    assert diagnostics["breakpoint_count"] == 0
    assert diagnostics["competitive_risk_count"] >= 1
    assert diagnostics["counter_evidence_count"] >= 1
    assert turn["result"]["answer"] == answer
    assert answer in session.http.get(session.base + "/export?format=md").text
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer


def test_industry_growth_without_order_evidence_marks_the_breakpoint_and_risks(build_session):
    documents = [_company_doc(BUSINESS_TEXT + FINANCE_TEXT + RISK_TEXT), _industry_doc()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    stages = {stage["stage"]: stage for stage in analysis["chain"]}
    assert stages["demand"]["status"] == "up"
    assert stages["order"]["status"] == "missing"
    link = next(item for item in analysis["links"] if item["to"] == "order")
    assert link["status"] == "breakpoint"
    assert "缺少公司订单证据" in link["reason"]
    assert "无法确认需求传导至订单" in link["reason"]
    assert len(analysis["breakpoints"]) >= 1
    answer = turn["answer"]
    assert "断点与增长限制：" in answer
    assert "行业需求上升但缺少公司订单证据，无法确认需求传导至订单" in answer
    assert "订单（事实）：缺少公司正式披露的订单证据" in answer
    assert "竞争风险（公司正式披露）" in answer
    assert "反向证据（公司正式披露）" in answer
    assert "资料缺口：缺少公司正式披露的订单证据" in answer
    assert turn["result"]["diagnostics"]["growth_analysis"]["breakpoint_count"] >= 1


def test_no_demand_direction_keeps_the_link_unconfirmed(build_session):
    documents = [_company_doc(), _industry_doc(SINGLE_PERIOD)]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    stages = {stage["stage"]: stage for stage in analysis["chain"]}
    assert stages["demand"]["status"] == "no_direction"
    link = next(item for item in analysis["links"] if item["to"] == "order")
    assert link["status"] == "unconfirmed"
    answer = turn["answer"]
    assert "需求方向未确认" in answer
    assert "1,200万台" in answer
    assert "断点与增长限制：" not in answer


def test_revenue_growth_with_profit_decline_is_a_counter_breakpoint(build_session):
    documents = [_company_doc(BUSINESS_TEXT + ORDER_ONLY + DECLINE_TEXT + RISK_TEXT),
                 _industry_doc()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    link = next(item for item in analysis["links"] if item["to"] == "profit")
    assert link["status"] == "breakpoint"
    assert "收入未同步转化为利润" in link["reason"]
    assert "利润端存在反向证据" in link["reason"]
    assert "收入未同步转化为利润" in turn["answer"]


def test_missing_financials_keep_the_section_and_report_gaps(build_session):
    documents = [_company_doc(BUSINESS_TEXT + ORDER_ONLY + RISK_TEXT),
                 _industry_doc()]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    stages = {stage["stage"]: stage for stage in analysis["chain"]}
    assert stages["revenue"]["status"] == "missing"
    assert stages["profit"]["status"] == "missing"
    answer = turn["answer"]
    assert "收入（计算）：缺少可核验的收入数据，未计算同期变化。" in answer
    assert "缺少可复算的收入同期变化" in answer
    assert "断点与增长限制：" in answer


def test_third_party_order_claim_is_a_lead_not_a_company_fact(build_session):
    broker = _doc("broker_ai_chain", "浪潮信息在手订单充足，已批量供货客户。",
                  title="AI 产业链专题研报", source_type="broker_research")
    documents = [_company_doc(BUSINESS_TEXT + FINANCE_TEXT + RISK_TEXT), _industry_doc(), broker]
    turn, _ = build_session(documents=documents)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    stages = {stage["stage"]: stage for stage in analysis["chain"]}
    assert stages["order"]["status"] == "missing"
    assert analysis["third_party_order_leads"]
    assert analysis["third_party_order_leads"][0]["text"]
    answer = turn["answer"]
    assert "订单（第三方线索，不作为公司事实）" in answer
    assert "订单证据仅有第三方线索，未经公司正式披露确认" in answer
    assert turn["result"]["diagnostics"]["growth_analysis"]["third_party_order_lead_count"] >= 1


class ClaimingLLM(SummaryLLM):
    def _answer(self, text):
        del text
        return "建议买入，目标价 50 元。上涨概率 70%。成长评分 85 分。订单增长 30%。"


def test_model_authored_advice_probability_score_and_order_growth_are_removed(build_session):
    documents = [_company_doc(), _industry_doc()]
    turn, _ = build_session(documents=documents, model_cls=ClaimingLLM)
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "建议买入" not in answer and "目标价 50 元" not in answer
    assert "上涨概率" not in answer
    assert "成长评分" not in answer
    assert "订单增长 30%" not in answer
    assert turn["result"]["diagnostics"]["growth_analysis"]["model_claims_removed"] == 4
    assert "## 经营、竞争与成长" in answer
    assert "需求（事实）" in answer and "收入（计算）" in answer


def test_stream_entry_get_export_and_snapshot_share_the_growth_section(build_session):
    turn, session = build_session(documents=[_company_doc(), _industry_doc()], stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 经营、竞争与成长" in turn["answer"]
    assert "需求（事实）" in turn["answer"] and "联系（推断）" in turn["answer"]
    assert session.http.get(session.base).json()["turns"][0]["answer"] == turn["answer"]
    assert "经营、竞争与成长" in session.http.get(session.base + "/export?format=md").text
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"] if item["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == turn["answer"]
    assert exported_turn["result"]["growth_analysis"]["chain"][0]["status"] == "up"
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]


def test_growth_section_respects_the_analysis_cutoff(build_session):
    # The company disclosure is available before the cutoff, the industry
    # statistics are published after it: demand must stay unknown before.
    documents = [_company_doc(), _industry_doc(published_at="2026-04-11")]
    before, _ = build_session(documents=documents, as_of="2026-04-10T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    before_stages = {stage["stage"]: stage
                     for stage in before["result"]["growth_analysis"]["chain"]}
    assert before_stages["demand"]["status"] == "missing"
    assert before_stages["order"]["status"] == "evidence"
    assert "1,200万台" not in before["answer"]
    assert "缺少可核验的行业需求指标" in before["answer"]
    assert "## 经营、竞争与成长" in before["answer"]
    after, _ = build_session(documents=documents, as_of="2026-04-12T12:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    after_stages = {stage["stage"]: stage
                    for stage in after["result"]["growth_analysis"]["chain"]}
    assert after_stages["demand"]["status"] == "up"
    assert after_stages["order"]["status"] == "evidence"
    assert "1,200万台" in after["answer"]
    assert "## 经营、竞争与成长" in after["answer"]


def test_no_risk_evidence_reports_a_gap_without_claiming_absence(build_session):
    simple = BUSINESS_TEXT + ORDER_ONLY + FINANCE_TEXT
    turn, _ = build_session(documents=[_company_doc(simple), _industry_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["growth_analysis"]
    assert analysis["competitive_risks"] == []
    assert analysis["counter_evidence"] == []
    assert any("未检索到竞争或反向证据" in gap for gap in analysis["gaps"])
    answer = turn["answer"]
    assert "竞争与反向证据：本次可用证据中未检索到相关披露，不能据此认为不存在。" in answer
    assert "竞争风险（" not in answer


def test_ordinary_research_does_not_receive_the_growth_section(build_session):
    turn, _ = build_session(documents=[_company_doc()], question="公司业务与订单情况", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 经营、竞争与成长" not in turn["answer"]
    assert "growth_analysis" not in turn["result"]


def _growth_card(text, *, citation_id="E1", source_type="company_annual_report",
                 company="浪潮信息", title="2025年年度报告"):
    from aika.professional_qa import EvidenceCard
    return EvidenceCard(citation_id=citation_id, kind="rag", title=title, source=title,
                        company=company, evidence=text, source_tier="1",
                        source_type=source_type, period="2025")


def test_order_amounts_are_not_fabricated_in_the_rendered_fact():
    from aika.financial_analysis import analyze_financials
    from aika.growth_analysis import analyze_growth, render_growth_section
    from aika.industry_analysis import analyze_industry

    text = (BUSINESS_TEXT + "公司新签订单金额为5亿元，在手订单充足。" + FINANCE_TEXT + RISK_TEXT)
    cards = [_growth_card(text), _growth_card(OFFICIAL_TWO_PERIODS, citation_id="E2",
                                              source_type="industry_report",
                                              title="AI服务器行业统计季报")]
    analysis = analyze_growth(
        "浪潮信息", cards, industry_analysis=analyze_industry("浪潮信息", cards),
        financial_analysis=analyze_financials("浪潮信息", cards))
    section = render_growth_section(analysis)
    assert "新签订单金额为5亿元" not in section
    assert "5亿元" not in section
    assert "新签订单金额" in section


def test_positive_margin_and_inventory_clauses_are_not_counter_evidence():
    from aika.financial_analysis import analyze_financials
    from aika.growth_analysis import analyze_growth, render_growth_section
    from aika.industry_analysis import analyze_industry

    text = (BUSINESS_TEXT + ORDER_ONLY
            + "公司毛利率提升至 35%，库存周转加快，应收账款回收改善。" + FINANCE_TEXT)
    cards = [_growth_card(text),
             _growth_card(OFFICIAL_TWO_PERIODS, citation_id="E2",
                          source_type="industry_report", title="AI服务器行业统计季报")]
    analysis = analyze_growth(
        "浪潮信息", cards, industry_analysis=analyze_industry("浪潮信息", cards),
        financial_analysis=analyze_financials("浪潮信息", cards))
    assert analysis["counter_evidence"] == []
    assert analysis["competitive_risks"] == []
    section = render_growth_section(analysis)
    assert "反向证据（公司正式披露）" not in section
    assert ("竞争与反向证据：本次可用证据中未检索到相关披露，"
            "不能据此认为不存在。") in section


def test_rendered_growth_section_is_verifiable_and_publishable():
    from aika.agents.verification import verify_answer_support
    from aika.financial_analysis import analyze_financials
    from aika.growth_analysis import analyze_growth, render_growth_section
    from aika.industry_analysis import analyze_industry
    from aika.question_planner import QuestionPlan
    from aika.research_publication import claims_safe

    cards = [_growth_card(ORDER_TEXT + FINANCE_TEXT + RISK_TEXT),
             _growth_card(OFFICIAL_TWO_PERIODS, citation_id="E2",
                          source_type="industry_report", title="AI服务器行业统计季报")]
    analysis = analyze_growth(
        "浪潮信息", cards, industry_analysis=analyze_industry("浪潮信息", cards),
        financial_analysis=analyze_financials("浪潮信息", cards))
    section = render_growth_section(analysis)
    plan = QuestionPlan(question=QUESTION, answer_type="company_profile", companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, cards, cards, question=plan.question)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)
