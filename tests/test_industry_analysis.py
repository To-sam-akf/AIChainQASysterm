"""Deterministic industry prosperity analysis through the single-stock session entry."""
from __future__ import annotations

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

QUESTION = "行业景气与变化"

BUSINESS_TEXT = "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"

OFFICIAL_TWO_PERIODS = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
)


def _doc(report_id, text, *, title="AI服务器行业统计季报", source_type="industry_report",
         period="2025", published_at="2026-04-01", page="3", section="行业数据"):
    return {"report_id": report_id, "text": text, "title": title,
            "source_type": source_type, "period": period, "published_at": published_at,
            "page": page, "section": section}


def _industry_section(answer):
    """Isolate the industry section; later deterministic sections may state a direction."""
    assert "## 行业景气" in answer
    return answer.split("## 行业景气", 1)[1].split("\n## ", 1)[0]


def _company_doc(text=BUSINESS_TEXT):
    return _doc("annual_000977_2025", text, title="2025年年度报告",
                source_type="company_annual_report", period="2025",
                published_at="2026-04-01", page="12", section="主营业务")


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


def test_indicator_shows_applicability_publisher_caliber_period_and_direction(build_session):
    turn, session = build_session(documents=[
        _company_doc(), _doc("industry_ai_server_2025", OFFICIAL_TWO_PERIODS)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["industry_analysis"]
    assert analysis["segment"] == "AI服务器"
    assert len(analysis["indicators"]) == 1
    indicator = analysis["indicators"][0]
    assert indicator["name"] == "AI服务器出货量"
    assert "细分行业" in indicator["applicability"] and "AI服务器" in indicator["applicability"]
    assert indicator["publisher"] == "国家统计局"
    assert indicator["publisher_class"] == "official"
    assert indicator["caliber"] == {"region": "中国大陆", "definition": "规模以上"}
    assert [(item["period"], item["value"]) for item in indicator["observations"]] == [
        ("2025年第三季度", "1,200万台"), ("2025年第四季度", "1,500万台")]
    assert indicator["comparison"]["status"] == "direction"
    assert indicator["comparison"]["direction"] == "up"
    assert indicator["comparison"]["direction_label"] == "上升"
    assert analysis["composite_score"] is None
    citation = indicator["citation_ids"][0]
    answer = turn["answer"]
    assert "## 行业景气" in answer
    assert "指标：AI服务器出货量" in answer
    assert "适用理由" in answer and "细分行业" in answer
    assert "发布机构：国家统计局" in answer
    assert "统计口径：中国大陆、规模以上" in answer
    assert "2025年第三季度 1,200万台" in answer
    assert "2025年第四季度 1,500万台" in answer
    assert "方向：上升" in answer
    assert f"[{citation}]" in answer
    assert "不生成跨指标景气总分" in answer
    assert turn["result"]["diagnostics"]["industry_analysis"]["indicator_count"] == 1
    assert turn["result"]["answer"] == answer
    assert answer in session.http.get(session.base + "/export?format=md").text
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer


SINGLE_PERIOD = "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
CALIBER_CHANGE = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度全球规模以上AI服务器出货量为1,500万台。"
)
UNATTRIBUTED = "2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
THIRD_PARTY = "据中信证券研究部数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"


def test_single_period_keeps_the_fact_and_reports_a_trend_gap(build_session):
    turn, _ = build_session(documents=[_company_doc(), _doc("industry_single", SINGLE_PERIOD)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["industry_analysis"]
    indicator = analysis["indicators"][0]
    assert indicator["comparison"]["status"] == "single"
    assert "单期数据不能推出趋势" in indicator["comparison"]["reason"]
    answer = turn["answer"]
    assert "2025年第三季度 1,200万台" in answer
    assert "趋势缺口" in answer and "单期数据不能推出趋势" in answer
    assert "方向：" not in _industry_section(answer)
    assert "景气总分" in answer
    assert "增长" not in _industry_section(answer)


def test_caliber_change_keeps_both_facts_and_gives_no_direction(build_session):
    turn, _ = build_session(documents=[_company_doc(), _doc("industry_caliber", CALIBER_CHANGE)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["industry_analysis"]
    comparison = analysis["indicators"][0]["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "统计口径不同" in comparison["reason"]
    assert "中国大陆" in comparison["reason"] and "全球" in comparison["reason"]
    answer = turn["answer"]
    assert "2025年第三季度 1,200万台" in answer
    assert "2025年第四季度 1,500万台" in answer
    assert "未给出方向" in answer
    assert "方向：" not in _industry_section(answer)
    assert "两期可用事实已保留" in answer


def test_indicator_without_publisher_is_kept_as_a_fact_but_not_verified(build_session):
    turn, _ = build_session(documents=[_company_doc(), _doc("industry_unattributed", UNATTRIBUTED)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["industry_analysis"]
    assert analysis["indicators"] == []
    assert analysis["unattributed"]
    assert "发布机构" in analysis["unattributed"][0]["missing"]
    answer = turn["answer"]
    assert "未列入可核验指标" in answer
    assert "缺少发布机构" in answer
    assert "1,200万台" in answer
    assert "方向：" not in _industry_section(answer)
    assert turn["result"]["diagnostics"]["industry_analysis"]["unattributed_count"] == 1


def test_third_party_publisher_is_a_lead_and_never_sets_the_direction(build_session):
    turn, _ = build_session(documents=[_company_doc(), _doc("industry_lead", THIRD_PARTY)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["industry_analysis"]
    assert analysis["indicators"] == []
    assert analysis["third_party_leads"]
    lead = analysis["third_party_leads"][0]
    assert lead["observations"][0]["publisher"] == "中信证券研究部"
    answer = turn["answer"]
    assert "第三方线索" in answer
    assert "未经机构统计确认" in answer
    assert "方向：" not in _industry_section(answer)
    assert turn["result"]["diagnostics"]["industry_analysis"]["third_party_lead_count"] == 1


DOWN_TWO_PERIODS = (
    "据国家统计局数据，2024年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,200万台。"
)


def test_industry_section_reports_a_gap_when_no_indicator_evidence_exists(build_session):
    turn, _ = build_session(documents=[_company_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["industry_analysis"]
    assert analysis["segment"] == "AI服务器"
    assert analysis["indicators"] == []
    assert analysis["composite_score"] is None
    assert any("缺少可核验的行业景气指标" in gap for gap in analysis["gaps"])
    answer = turn["answer"]
    assert "## 行业景气" in answer
    assert "缺少可核验的行业景气指标" in answer
    assert "不生成跨指标景气总分" in answer


def test_declining_indicator_reports_down_direction(build_session):
    turn, _ = build_session(documents=[_company_doc(), _doc("industry_down", DOWN_TWO_PERIODS)])
    assert turn["status"] == "completed", turn.get("error")
    comparison = turn["result"]["industry_analysis"]["indicators"][0]["comparison"]
    assert comparison["status"] == "direction"
    assert comparison["direction"] == "down"
    assert comparison["direction_label"] == "下降"
    assert "方向：下降" in turn["answer"]


class ScoreClaimLLM(SummaryLLM):
    def _answer(self, text):
        del text
        return "行业景气总分 85 分。综合景气指数 120 点。[E1]"


def test_model_authored_prosperity_score_is_removed(build_session):
    turn, _ = build_session(
        documents=[_company_doc(), _doc("industry_score", OFFICIAL_TWO_PERIODS)],
        model_cls=ScoreClaimLLM)
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "85 分" not in answer and "120 点" not in answer
    assert turn["result"]["diagnostics"]["industry_analysis"]["model_claims_removed"] == 2
    assert "## 行业景气" in answer and "方向：上升" in answer


def test_stream_entry_get_export_and_snapshot_share_the_industry_section(build_session):
    turn, session = build_session(
        documents=[_company_doc(), _doc("industry_stream", OFFICIAL_TWO_PERIODS)], stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 行业景气" in turn["answer"] and "方向：上升" in turn["answer"]
    assert session.http.get(session.base).json()["turns"][0]["answer"] == turn["answer"]
    assert "行业景气" in session.http.get(session.base + "/export?format=md").text
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"] if item["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == turn["answer"]
    assert exported_turn["result"]["industry_analysis"]["indicators"][0]["comparison"]["status"] \
        == "direction"
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]


def test_industry_section_respects_the_analysis_cutoff(build_session):
    documents = [_company_doc(),
                 _doc("industry_late", OFFICIAL_TWO_PERIODS, published_at="2026-04-11")]
    before, _ = build_session(documents=documents, as_of="2026-04-10T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    assert before["result"]["industry_analysis"]["indicators"] == []
    assert "1,500万台" not in before["answer"]
    after, _ = build_session(documents=documents, as_of="2026-04-12T12:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    assert after["result"]["industry_analysis"]["indicators"]
    assert "1,500万台" in after["answer"]
    assert "方向：上升" in after["answer"]


def test_ordinary_research_does_not_receive_the_industry_section(build_session):
    turn, _ = build_session(documents=[_company_doc()],
                            question="浪潮信息主营业务与 AI 业务关联是什么", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 行业景气" not in turn["answer"]
    assert "industry_analysis" not in turn["result"]


UNIT_MISMATCH = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万只。"
)
PUBLISHER_CHANGE = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据工业和信息化部数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
)
CONFLICT = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,300万台。"
)


def _industry_card(text):
    from aika.professional_qa import EvidenceCard
    return EvidenceCard(citation_id="E1", kind="rag", title="AI服务器行业统计季报",
                        source="AI服务器行业统计季报", company="浪潮信息",
                        evidence=text, source_tier="1", source_type="industry_report",
                        period="2025")


def test_incompatible_unit_or_publisher_is_not_compared():
    from aika.industry_analysis import analyze_industry

    unit = analyze_industry("浪潮信息", [_industry_card(UNIT_MISMATCH)])
    comparison = unit["indicators"][0]["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "统计单位不同" in comparison["reason"]
    publisher = analyze_industry("浪潮信息", [_industry_card(PUBLISHER_CHANGE)])
    comparison = publisher["indicators"][0]["comparison"]
    assert comparison["status"] == "not_comparable"
    assert "发布机构不同" in comparison["reason"]


def test_conflicting_values_in_one_period_give_no_direction():
    from aika.industry_analysis import analyze_industry

    analysis = analyze_industry("浪潮信息", [_industry_card(CONFLICT)])
    comparison = analysis["indicators"][0]["comparison"]
    assert comparison["status"] == "conflict"
    assert "同一期间" in comparison["reason"]
    assert "direction" not in comparison


def test_unknown_segment_reports_a_gap_without_fabricating_indicators():
    from aika.industry_analysis import analyze_industry

    analysis = analyze_industry("未收录公司", [_industry_card(OFFICIAL_TWO_PERIODS)])
    assert analysis["segment"] == ""
    assert analysis["indicators"] == []
    assert any("细分行业" in gap for gap in analysis["gaps"])
    assert analysis["composite_score"] is None


def test_rendered_industry_section_is_verifiable_and_publishable():
    from aika.agents.verification import verify_answer_support
    from aika.industry_analysis import analyze_industry, render_industry_section
    from aika.question_planner import QuestionPlan
    from aika.research_publication import claims_safe

    card = _industry_card(OFFICIAL_TWO_PERIODS)
    analysis = analyze_industry("浪潮信息", [card])
    section = render_industry_section(analysis)
    plan = QuestionPlan(question="行业景气与变化", answer_type="company_profile",
                        companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, [card], [card], question=plan.question)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)


def test_percent_unit_mismatch_gap_is_kept_verbatim_when_guarded_rows_would_reject_it():
    from aika.industry_analysis import analyze_industry, render_industry_section
    from aika.professional_qa import EvidenceCard

    def card(citation_id, text):
        return EvidenceCard(citation_id=citation_id, kind="rag", title="AI服务器行业统计季报",
                            source="AI服务器行业统计季报", company="浪潮信息",
                            evidence=text, source_tier="1", source_type="industry_report",
                            period="2025")

    cards = [
        card("E1", "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器渗透率为12%。"),
        card("E2", "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器渗透率为15％。"),
    ]
    analysis = analyze_industry("浪潮信息", cards)
    gap = "AI服务器渗透率统计单位不同（%、％），缺少换算依据，未给出方向。"
    assert analysis["gaps"] == [gap]
    assert analysis["indicators"][0]["comparison"]["status"] == "not_comparable"
    section = render_industry_section(analysis)
    assert ("  - 趋势缺口：统计单位不同（%、％），缺少换算依据，未给出方向；"
            "两期可用事实已保留。") in section
    assert f"- 资料缺口：{gap}" in section


def test_risk_word_caliber_gap_is_kept_verbatim_when_guarded_rows_would_reject_it():
    from aika.industry_analysis import analyze_industry, render_industry_section
    from aika.professional_qa import EvidenceCard

    def card(citation_id, text):
        return EvidenceCard(citation_id=citation_id, kind="rag", title="AI服务器行业统计季报",
                            source="AI服务器行业统计季报", company="浪潮信息",
                            evidence=text, source_tier="1", source_type="industry_report",
                            period="2025")

    cards = [
        card("E1", "据国家统计局数据，2025年第三季度中国大陆统计口径：风险调整后，"
                   "AI服务器出货量为1,200万台。"),
        card("E2", "据国家统计局数据，2025年第四季度中国大陆统计口径：规模以上，"
                   "AI服务器出货量为1,500万台。"),
    ]
    analysis = analyze_industry("浪潮信息", cards)
    reason = ("统计口径不同（中国大陆、风险调整后、中国大陆、规模以上），"
              "不可直接比较，未给出方向")
    gap = f"AI服务器出货量{reason}。"
    assert analysis["gaps"] == [gap]
    assert analysis["indicators"][0]["comparison"]["status"] == "not_comparable"
    section = render_industry_section(analysis)
    assert f"  - 趋势缺口：{reason}；两期可用事实已保留。" in section
    assert f"- 资料缺口：{gap}" in section
