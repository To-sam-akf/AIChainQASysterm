"""Business and AI association grading through the single-stock session entry."""
from __future__ import annotations

import json

import pytest

from aika.ai_business import analyze_ai_business, render_ai_business_section
from aika.question_planner import QuestionPlan
from aika.research_publication import claims_safe
from aika.agents.verification import verify_answer_support
from tests.support.investment import SummaryLLM, build_stock_session, close_stock_session


REVENUE_TEXT = (
    "公司2025年度AI服务器业务收入为10亿元，占营业收入的比例为20%，营业收入为50亿元。"
    "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
)
SUPPLY_TEXT = (
    "公司2025年度AI服务器产品已批量供货，主要客户为互联网及智算中心客户。"
    "公司主营业务为AI服务器及相关算力产品的研发、生产和销售，位于服务器整机环节。"
)
SEGMENT_TEXT = (
    "公司2025年度服务器业务分部收入为100亿元，占营业收入的比例为50%，公司主营业务为服务器整机，"
    "AI服务器所在分部收入为100亿元。"
)
CONCEPT_TEXT = "有报道称公司积极布局人工智能，属于AI概念股，目前尚无具体产品或收入披露。"
UNKNOWN_TEXT = "公司2025年度主营业务为电子元器件贸易，营业收入为10亿元。"


def _doc(report_id, text, *, title="2025年年度报告", source_type="company_annual_report",
         period="2025", published_at="2026-04-01", page="12", section="主营业务"):
    return {"report_id": report_id, "text": text, "title": title, "source_type": source_type,
            "period": period, "published_at": published_at, "page": page, "section": section}


def _stock_request(as_of="2026-06-01T12:00:00+08:00", question="主营业务与 AI 业务关联"):
    return {"stock_code": "000977", "question": question, "research_enabled": True,
            "thinking_enabled": False, "reasoning_effort": "",
            "investment_research": {"stock_code": "000977", "as_of": as_of,
                "fundamental_months": {"min": 12, "max": 36},
                "event_months": {"min": 1, "max": 3}}}


@pytest.fixture
def build_session(tmp_path, monkeypatch):
    created = []

    def build(*, documents, question="主营业务与 AI 业务关联", stream=False, model_cls=SummaryLLM,
              as_of="2026-06-01T12:00:00+08:00", stock=True):
        model = model_cls(agents=("rag",))
        session = build_stock_session(tmp_path, monkeypatch, model=model, documents=documents,
                                      directory=f"conversations-{len(created)}")
        created.append(session)
        http, base, store, cid = session.http, session.base, session.store, session.cid
        endpoint = base + ("/messages/stream" if stream else "/messages")
        body = (_stock_request(as_of=as_of, question=question) if stock else
                {"question": question, "research_enabled": True, "thinking_enabled": False,
                 "reasoning_effort": ""})
        response = http.post(endpoint, json=body)
        assert response.status_code == 200, response.text
        if stream:
            assert "event: final" in response.text
            final = None
            for block in response.text.split("\n\n"):
                if block.startswith("event: final"):
                    data = "\n".join(line[6:] for line in block.splitlines() if line.startswith("data: "))
                    final = json.loads(data)
            assert final is not None
            turn = final["turn"]
        else:
            turn = response.json()["turn"]
        return turn, store, cid, http, base

    yield build
    for session in reversed(created):
        close_stock_session(session)


def _artifacts(store, cid, task_id):
    raw = store.task(cid, task_id)["research"]
    return [(key, store.read_research_artifact(cid, task_id, key, source_status=lambda _: "valid"))
            for key, entry in raw["manifest"].items() if entry["type"] == "evidence"]


def test_disclosed_ai_revenue_grade_share_and_citations(build_session):
    turn, store, cid, http, base = build_session(documents=[
        _doc("annual_000977_2025", REVENUE_TEXT, title="2025年年度报告")])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["level"] == "disclosed_ai_revenue"
    assert analysis["level_label"] == "披露的 AI 收入"
    assert analysis["disclosed_ai_share"] == {
        "ratio": "20%",
        "denominator": {"label": "营业收入", "value": "50亿元", "period": "2025"},
        "numerator": {"label": "AI服务器业务", "value": "10亿元"},
        "period": "2025",
        "citation_id": "E1",
        "source": "2025年年度报告",
    }
    assert analysis["company_facts"][0]["level"] == "disclosed_ai_revenue"
    assert analysis["third_party_leads"] == []
    assert analysis["main_business"] and analysis["chain_position"]
    assert "披露的 AI 收入" in turn["answer"]
    assert "AI 收入占比 20%" in turn["answer"]
    assert "分母：营业收入" in turn["answer"]
    assert "50亿元" in turn["answer"]
    assert "[E1]" in turn["answer"]
    artifacts = _artifacts(store, cid, turn["task_id"])
    assert any(data.get("evidence") == REVENUE_TEXT and data.get("published_at") == "2026-04-01"
               for _, data in artifacts)
    assert analysis["citation_ids"] == ["E1"]
    assert turn["result"]["diagnostics"]["ai_business_association"]["level"] == "disclosed_ai_revenue"
    assert turn["result"]["answer"] == turn["answer"]
    assert turn["answer"] in http.get(base + "/export?format=md").text
    exported = http.get(base + "/export?format=json").json()
    exported_turn = next(t for t in exported["turns"] if t["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == turn["answer"]
    assert exported_turn["result"]["ai_business_association"]["level"] == "disclosed_ai_revenue"
    snapshot = http.get(base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]


def test_product_supply_grade_does_not_invent_ai_revenue(build_session):
    turn, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", SUPPLY_TEXT, title="2025年年度报告")])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["level"] == "verified_product_supply"
    assert analysis["disclosed_ai_revenue"] is None
    assert analysis["disclosed_ai_share"] is None
    assert analysis["ai_revenue_disclosures"] == []
    assert "可核实的产品或供货" in turn["answer"]
    assert "缺少可核验的 AI 业务金额及占比披露" in turn["answer"]
    assert "AI 收入占比" not in turn["answer"]


def test_concept_mention_is_separated_from_company_facts(build_session):
    turn, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", UNKNOWN_TEXT, title="2025年年度报告"),
        _doc("research_AP20260101", CONCEPT_TEXT, title="AI 产业链专题研报",
             source_type="broker_research", published_at="2026-04-02")])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["level"] == "concept_mention"
    assert analysis["basis"] == "third_party"
    assert analysis["company_facts"] == []
    assert [lead["kind"] for lead in analysis["third_party_leads"]] == ["concept_mention"]
    assert analysis["third_party_leads"][0]["source"] == "AI 产业链专题研报"
    assert analysis["third_party_leads"][0]["citation_id"] in {"E1", "E2"}
    assert "概念性提及" in turn["answer"]
    assert "第三方线索" in turn["answer"]
    assert "不作为公司事实" in turn["answer"]
    assert "披露的 AI 收入" not in turn["answer"]


def test_unknown_when_no_ai_evidence(build_session):
    turn, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", UNKNOWN_TEXT, title="2025年年度报告")])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["level"] == "unknown"
    assert analysis["level_label"] == "未知"
    assert analysis["disclosed_ai_revenue"] is None
    assert analysis["disclosed_ai_share"] is None
    assert analysis["company_facts"] == []
    assert "关联分级：**未知**" in turn["answer"]
    assert "缺少可核验的与 AI 产业链相关的业务" in turn["answer"]


def test_segment_total_is_not_converted_to_ai_revenue(build_session):
    turn, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", SEGMENT_TEXT, title="2025年年度报告")])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["level"] == "verified_product_supply"
    assert analysis["disclosed_ai_revenue"] is None
    assert analysis["disclosed_ai_share"] is None
    assert analysis["segment_total_notes"], analysis
    assert any("分部" in note["reason"] for note in analysis["segment_total_notes"])
    assert "口径边界" in turn["answer"]
    assert "未作为 AI 业务金额或占比" in turn["answer"]
    assert "AI 收入占比" not in turn["answer"]
    assert "50%" not in turn["answer"]


def test_third_party_ai_revenue_claim_is_not_formal_share(build_session):
    turn, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", SUPPLY_TEXT, title="2025年年度报告"),
        _doc("research_AP20260101", "研报预计公司2025年AI收入占比30%，对应收入30亿元。",
             title="AI 算力专题研报", source_type="broker_research", published_at="2026-04-02")])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["level"] == "verified_product_supply"
    assert analysis["disclosed_ai_revenue"] is None
    assert analysis["disclosed_ai_share"] is None
    assert [lead["kind"] for lead in analysis["third_party_leads"]] == ["ai_revenue_claim"]
    lead = analysis["third_party_leads"][0]
    assert lead["source"] == "AI 算力专题研报" and lead["ratio"] == "30%"
    assert lead["citation_id"] in {"E1", "E2"}
    assert "不列入正式 AI 占比" in turn["answer"]
    assert "AI 收入占比 30%" not in turn["answer"]


def test_segment_total_model_claim_is_removed_from_session_answer(build_session):
    class WrongClaimLLM(SummaryLLM):
        def _answer(self, text):
            del text
            return "AI 收入占比 50%（分母：营业收入）。公司主营业务为服务器整机。[E1]"

    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", SEGMENT_TEXT, title="2025年年度报告")],
        model_cls=WrongClaimLLM)
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["ai_business_association"]
    assert analysis["disclosed_ai_share"] is None
    assert "AI 收入占比 50%" not in turn["answer"]
    assert "口径边界" in turn["answer"]
    assert turn["result"]["diagnostics"]["ai_business_association"]["model_claims_removed"] == 1


def test_stream_entry_get_and_export_keep_user_visible_section(build_session):
    turn, store, cid, http, base = build_session(
        documents=[_doc("annual_000977_2025", REVENUE_TEXT, title="2025年年度报告")], stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 业务与 AI 业务关联" in turn["answer"]
    assert "AI 收入占比 20%" in turn["answer"]
    assert http.get(base).json()["turns"][0]["answer"] == turn["answer"]
    assert "AI 收入占比 20%" in http.get(base + "/export?format=md").text
    assert turn["result"]["ai_business_association"]["level"] == "disclosed_ai_revenue"


def test_model_authored_ai_revenue_claims_are_removed_or_supported(build_session):
    # Unit-level guard: the deterministic section stays authoritative.
    from aika.ai_business import analyze_ai_business, strip_ai_revenue_claims
    cards = [{"citation_id": "E1", "kind": "rag", "title": "2025年年度报告",
              "evidence": SUPPLY_TEXT, "company": "浪潮信息", "source": "2025年年度报告",
              "source_type": "company_annual_report",
              "period": "2025", "published_at": "2026-04-01"}]
    analysis = analyze_ai_business("浪潮信息", cards)
    kept, removed = strip_ai_revenue_claims("AI 收入占比 50%（分母：营业收入）。公司主营业务为AI服务器。[E1]", analysis)
    assert removed == 1
    assert "AI 收入占比 50%" not in kept
    assert "公司主营业务为AI服务器" in kept
    # A segment-total sentence is also removed, but a formally disclosed amount is kept.
    revenue_analysis = analyze_ai_business("浪潮信息", [{
        "citation_id": "E1", "kind": "rag", "evidence": REVENUE_TEXT, "company": "浪潮信息",
        "source": "2025年年度报告", "source_type": "company_annual_report", "period": "2025"}])
    kept_formal, removed_formal = strip_ai_revenue_claims(
        "2025年度AI服务器业务收入10亿元，占营业收入的比例为20%。", revenue_analysis)
    assert removed_formal == 0 and "10亿元" in kept_formal


def test_render_section_and_verification_are_compatible_with_publication_rules():
    text = REVENUE_TEXT
    from aika.professional_qa import EvidenceCard
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                        source="2025年年度报告", company="浪潮信息", evidence=text,
                        source_tier="1", source_type="company_annual_report", period="2025")
    analysis = analyze_ai_business("浪潮信息", [card])
    section = render_ai_business_section(analysis)
    plan = QuestionPlan(question="截至2026-06-01，浪潮信息（000977）主营业务与 AI 业务关联",
                        answer_type="company_profile", companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, [card], [card], question=plan.question)
    assert verification["status"] in {"pass", "warn"}, verification
    assert claims_safe(verification, section)


def test_formal_share_phrasings_and_denominator_are_parsed():
    from aika.professional_qa import EvidenceCard

    def cards(text):
        card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                            source="2025年年度报告", company="浪潮信息", evidence=text,
                            source_tier="1", source_type="company_annual_report", period="2025")
        return analyze_ai_business("浪潮信息", [card])

    for text, ratio, value in [
        ("公司2025年度AI服务器业务收入12亿元，占营业收入100亿元的12%。", "12%", "100亿元"),
        ("公司2025年度AI服务器业务收入12亿元，占营业收入的比例为12%，营业收入为100亿元。", "12%", "100亿元"),
        ("2025年度AI服务器收入12亿元，占营业收入比例为12%。", "12%", ""),
    ]:
        analysis = cards(text)
        assert analysis["level"] == "disclosed_ai_revenue", text
        share = analysis["disclosed_ai_share"]
        assert share and share["ratio"] == ratio, (text, share)
        assert share["denominator"]["label"] == "营业收入"
        assert share["denominator"]["value"] == value
    amount_only = cards("公司2025年度AI服务器业务收入12亿元。")
    assert amount_only["level"] == "disclosed_ai_revenue"
    assert amount_only["disclosed_ai_share"] is None
    assert amount_only["disclosed_ai_revenue"]["amount"] == "12亿元"
    ratio_only = cards("2025年度AI服务器收入12亿元，占营业收入的比例为12%。")
    assert ratio_only["disclosed_ai_share"]["ratio"] == "12%"


def test_title_year_only_does_not_break_numeric_verification():
    from aika.professional_qa import EvidenceCard
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                        source="年度报告", company="浪潮信息", evidence="AI服务器业务收入为12亿元。",
                        source_tier="1", source_type="company_annual_report", period="2025")
    analysis = analyze_ai_business("浪潮信息", [card])
    section = render_ai_business_section(analysis)
    assert "2025年度" not in section
    plan = QuestionPlan(question="截至2026-06-01，浪潮信息（000977）主营业务与 AI 业务关联",
                        answer_type="company_profile", companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, [card], [card], question=plan.question)
    assert verification["checks"]["numeric_support"]["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)
    assert analysis["disclosed_ai_revenue"]["period"] == "2025"
    assert "缺少可核验的披露期间" in section


def test_source_type_classification_and_fallbacks():
    from aika.ai_business import SOURCE_COMPANY, SOURCE_THIRD_PARTY, classify_source

    assert classify_source({"source_type": "company_annual_report", "source": "公司资料"}) == SOURCE_COMPANY
    assert classify_source({"source_type": "broker_research", "source": "公司资料"}) == SOURCE_THIRD_PARTY
    assert classify_source({"source_type": "", "report_id": "annual_000977_2025",
                            "source": "2025年年度报告"}) == SOURCE_COMPANY
    assert classify_source({"source_type": "", "source_tier": "2",
                            "source": "2025年年度报告点评"}) == SOURCE_THIRD_PARTY
    assert classify_source({"source_type": "", "source_tier": "1",
                            "source": "2025年年度报告"}) == SOURCE_COMPANY
    assert classify_source({"source_type": "", "kind": "dossier",
                            "source": "2025年年度报告"}) == SOURCE_THIRD_PARTY
    # A third-party-specific supply fact is separated from company facts.
    cards = [
        {"citation_id": "E1", "kind": "rag", "company": "浪潮信息", "evidence": "公司主营业务为电子元器件贸易。",
         "source": "2025年年度报告", "source_type": "company_annual_report", "period": "2025"},
        {"citation_id": "E2", "kind": "rag", "company": "浪潮信息",
         "evidence": "研报称公司已向AI客户批量供货液冷产品。", "source": "行业观察",
         "source_type": "broker_research", "period": "2025"},
    ]
    analysis = analyze_ai_business("浪潮信息", cards)
    assert analysis["level"] == "concept_mention"
    assert analysis["basis"] == "third_party"
    assert analysis["company_facts"] == []
    assert analysis["third_party_leads"][0]["kind"] == "product_supply"


@pytest.mark.parametrize("question", ["AI 收入及占比是什么", "主营业务和风险是什么"])
def test_added_section_does_not_flip_claims_safe_for_missing_metric_or_risk(question):
    from aika.professional_qa import EvidenceCard
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                        source="2025年年度报告", company="浪潮信息", evidence=SUPPLY_TEXT,
                        source_tier="1", source_type="company_annual_report", period="2025")
    analysis = analyze_ai_business("浪潮信息", [card])
    section = render_ai_business_section(analysis)
    assert "收入" not in section and "比例" not in section and "风险" not in section
    plan = QuestionPlan(question=question, answer_type="company_profile", companies=["浪潮信息"],
                        needs_metrics="收入" in question, needs_risk="风险" in question)
    answer = "公司主营业务为AI服务器。[E1]\n\n" + section
    verification = verify_answer_support(answer, plan, [card], [card], question=question)
    if "收入" in question:
        assert verification["checks"]["metric_support"]["status"] == "fail"
    if "风险" in question:
        assert verification["checks"]["risk_support"]["status"] == "fail"
    assert claims_safe(verification, answer)
    # Without the component, the same weak answer is also considered safe.
    assert claims_safe(verify_answer_support("公司主营业务为AI服务器。[E1]", plan, [card], [card],
                                             question=question), "公司主营业务为AI服务器。[E1]")


def test_old_evidence_card_dto_without_source_type_is_still_decodable():
    import json
    from aika.professional_qa import EvidenceCard
    from aika.research_results import decode_result, encode_result

    card = EvidenceCard(citation_id="E1", kind="rag", title="年报", source="2025年年度报告",
                        company="浪潮信息", evidence="原文", source_type="company_annual_report")
    payload = json.loads(json.dumps(encode_result(card)))
    payload["fields"].pop("source_type")
    restored = decode_result(payload)
    assert type(restored) is EvidenceCard
    assert restored.source_type == ""
    # Old stored evidence dictionary lacking source_type keeps empty projection.
    assert card.to_dict()["source_type"] == "company_annual_report"
    empty = EvidenceCard(citation_id="E2", kind="rag", title="公告", source="公告", evidence="原文")
    assert "source_type" not in empty.to_dict()


def test_ai_business_section_respects_analysis_cutoff(build_session):
    future_text = "公司2026年度AI服务器业务收入为12亿元，占营业收入的比例为24%，营业收入为50亿元。"
    before, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", SUPPLY_TEXT, title="2025年年度报告", published_at="2026-04-01"),
        _doc("annual_000977_2026", future_text, title="2026年年度报告",
             published_at="2026-04-11", period="2026"),
    ], as_of="2026-04-10T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    before_analysis = before["result"]["ai_business_association"]
    assert before_analysis["level"] == "verified_product_supply"
    assert before_analysis["disclosed_ai_revenue"] is None
    assert "12亿元" not in before["answer"] and "24%" not in before["answer"]
    assert "2026年度" not in before["answer"]
    after, _, _, _, _ = build_session(documents=[
        _doc("annual_000977_2025", SUPPLY_TEXT, title="2025年年度报告", published_at="2026-04-01"),
        _doc("annual_000977_2026", future_text, title="2026年年度报告",
             published_at="2026-04-11", period="2026"),
    ], as_of="2026-04-12T12:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    after_analysis = after["result"]["ai_business_association"]
    assert after_analysis["level"] == "disclosed_ai_revenue"
    assert after_analysis["disclosed_ai_share"]["ratio"] == "24%"
    assert "12亿元" in after["answer"] and "24%" in after["answer"]
    assert "2026年度" in after["answer"]


def test_empty_evidence_grades_unknown_without_inventing_a_share():
    analysis = analyze_ai_business("浪潮信息", [])
    assert analysis["level"] == "unknown"
    assert analysis["disclosed_ai_revenue"] is None
    assert analysis["disclosed_ai_share"] is None
    assert analysis["company_facts"] == []
    assert analysis["third_party_leads"] == []
    assert analysis["gaps"]


def test_ordinary_research_does_not_receive_the_stock_section(build_session):
    turn, _, _, _, _ = build_session(
        documents=[_doc("annual_000977_2025", REVENUE_TEXT, title="2025年年度报告")],
        question="浪潮信息主营业务与 AI 业务关联是什么", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 业务与 AI 业务关联" not in turn["answer"]
    assert "ai_business_association" not in turn["result"]


def test_ratio_without_denominator_is_not_presented_as_formal_share():
    text = "2025年度AI服务器业务收入12亿元，占比为12%。"
    from aika.professional_qa import EvidenceCard
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                        source="2025年年度报告", company="浪潮信息", evidence=text,
                        source_tier="1", source_type="company_annual_report", period="2025")
    analysis = analyze_ai_business("浪潮信息", [card])
    assert analysis["disclosed_ai_share"] is None
    section = render_ai_business_section(analysis)
    assert "AI 收入占比" not in section
    assert "12亿元" in section
    assert "缺少可核验的 AI 业务分母口径" in section


def test_unrelated_ratios_are_not_attributed_to_ai_revenue():
    from aika.professional_qa import EvidenceCard
    for text, forbidden in [
        ("公司2025年度AI服务器业务收入为10亿元，研发投入占营业收入比例为5%。", "5%"),
        ("公司2025年度AI服务器业务收入为10亿元，占公司总资产的比例为5%。", "5%"),
    ]:
        card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                            source="2025年年度报告", company="浪潮信息", evidence=text,
                            source_tier="1", source_type="company_annual_report", period="2025")
        analysis = analyze_ai_business("浪潮信息", [card])
        assert analysis["disclosed_ai_share"] is None, text
        section = render_ai_business_section(analysis)
        assert forbidden not in section and "AI 收入占比" not in section, section
        assert "10亿元" in section


def test_bare_segment_total_is_not_graded_as_concept_mention():
    from aika.professional_qa import EvidenceCard
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                        source="2025年年度报告", company="浪潮信息",
                        evidence="公司2025年度服务器业务分部收入为100亿元。",
                        source_tier="1", source_type="company_annual_report", period="2025")
    analysis = analyze_ai_business("浪潮信息", [card])
    assert analysis["level"] == "unknown"
    assert analysis["company_facts"] == []
    assert analysis["disclosed_ai_share"] is None
    assert analysis["segment_total_notes"]
    section = render_ai_business_section(analysis)
    assert "**未知**" in section
    assert "概念性提及" not in section
    assert "100亿元" not in section


def test_supported_growth_fact_is_kept_when_only_amount_is_formal():
    from aika.ai_business import strip_ai_revenue_claims
    analysis = analyze_ai_business("浪潮信息", [{
        "citation_id": "E1", "kind": "rag", "source": "2025年年度报告",
        "source_type": "company_annual_report", "evidence": "公司2025年度AI服务器业务收入为12亿元，同比增长20%。",
        "company": "浪潮信息", "period": "2025"}])
    assert analysis["disclosed_ai_revenue"]["amount"] == "12亿元"
    kept, removed = strip_ai_revenue_claims("公司AI服务器业务收入12亿元，同比增长20%。[E1]", analysis)
    assert removed == 0 and "12亿元" in kept and "20%" in kept
    kept_bad, removed_bad = strip_ai_revenue_claims("公司AI收入占比50%。[E1]", analysis)
    assert removed_bad == 1 and "50%" not in kept_bad


def test_main_business_text_is_not_attributed_to_a_later_card():
    from aika.professional_qa import EvidenceCard
    first = EvidenceCard(citation_id="E1", kind="rag", title="2025年年度报告",
                         source="2025年年度报告", company="浪潮信息",
                         evidence="公司主营业务为AI服务器研发生产。",
                         source_tier="1", source_type="company_annual_report", period="2025")
    second = EvidenceCard(citation_id="E2", kind="rag", title="2024年年度报告",
                          source="2024年年度报告", company="浪潮信息",
                          evidence="公司积极布局人工智能。",
                          source_tier="1", source_type="company_annual_report", period="2024")
    analysis = analyze_ai_business("浪潮信息", [first, second])
    assert analysis["level"] == "verified_product_supply"
    assert [item["citation_id"] for item in analysis["main_business"]] == ["E1"]
    second_facts = [item for item in analysis["company_facts"] if item["citation_id"] == "E2"]
    assert second_facts and second_facts[0]["level"] == "concept_mention"
    assert second_facts[0]["period"] == "2024"
    assert "主营业务" not in second_facts[0]["text"]
    assert "AI服务器" not in second_facts[0]["text"]
