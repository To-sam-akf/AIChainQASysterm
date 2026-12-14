"""Deterministic valuation basis analysis through the single-stock session entry."""
from __future__ import annotations

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

QUESTION = "估值依据"

BUSINESS_TEXT = "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
FINANCE_TEXT = (
    "公司2024年度归属于上市公司股东的净利润为5,000万元，"
    "2025年度归属于上市公司股东的净利润为10亿元。"
)
LOSS_TEXT = "公司2025年度归属于上市公司股东的净利润为-2亿元。"
MARKET_TEXT = "截至2026年4月8日收盘，浪潮信息总市值为400亿元。"
LATEST_MARKET_TEXT = "截至2026年4月10日收盘，浪潮信息总市值为500亿元。"


def _doc(report_id, text, *, title="2025年年度报告", source_type="company_annual_report",
         period="2025", published_at="2026-04-01", page="12", section="主要会计数据"):
    return {"report_id": report_id, "text": text, "title": title,
            "source_type": source_type, "period": period, "published_at": published_at,
            "page": page, "section": section}


def _company_doc(text=BUSINESS_TEXT + FINANCE_TEXT, **kwargs):
    return _doc("annual_000977_2025", text, **kwargs)


def _market_doc(text=LATEST_MARKET_TEXT, **kwargs):
    kwargs.setdefault("published_at", "2026-04-11")
    return _doc("market_quote_000977", text, title="A股市场行情日报",
                source_type="news", period="", section="个股行情", **kwargs)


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


def test_example_method_recomputes_range_bounds_from_frozen_inputs(build_session):
    turn, session = build_session(documents=[_company_doc(), _market_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["method"]["name"] == "市盈率区间示例法"
    assert analysis["method"]["status"] == "example_defined"
    assert analysis["method"]["formal_use"] is False
    assert analysis["method"]["multiples"] == {"lower": "15", "upper": "25", "unit": "倍"}
    assert analysis["inputs"]["market"]["status"] == "frozen"
    assert analysis["inputs"]["market"]["date_label"] == "2026年4月10日"
    assert analysis["inputs"]["market"]["raw"] == "500亿元"
    assert analysis["inputs"]["financial"]["status"] == "frozen"
    assert analysis["inputs"]["financial"]["period"] == "2025年度"
    assert analysis["inputs"]["financial"]["raw"] == "10亿元"
    assert analysis["current_pe"]["status"] == "computed"
    assert analysis["current_pe"]["value"] == "50"
    assert analysis["range"]["status"] == "computed"
    assert analysis["range"]["lower"]["display"] == "150亿元"
    assert analysis["range"]["upper"]["display"] == "250亿元"
    assert analysis["range"]["lower"]["multiple"] == "15"
    assert analysis["range"]["upper"]["multiple"] == "25"
    answer = turn["answer"]
    assert "## 估值依据" in answer
    assert "市盈率区间示例法" in answer
    assert "示例方法，非正式研究结论" in answer
    assert "不自动用于正式研究" in answer
    assert "输入时点：行情 2026年4月10日；财务 2025年度" in answer
    assert "冻结输入（行情，事实）：2026年4月10日 总市值 500亿元 [E2]" in answer
    assert "冻结输入（财务，事实）：2025年度 归属于上市公司股东的净利润 10亿元 [E1]" in answer
    assert ("当前市盈率（计算）：行情 2026年4月10日 总市值 500亿元 ÷ "
            "财务 2025年度 归母净利润 10亿元 对应 50 倍") in answer
    assert "区间复算（示例方法，计算）：下界 2025年度 10亿元 × 15 倍 → 150亿元" in answer
    assert "上界 2025年度 10亿元 × 25 倍 → 250亿元" in answer
    assert "15 倍至 25 倍" in answer and "非市场校准" in answer
    assert "局限：示例倍数区间为非市场校准参数" in answer
    assert "不构成目标价" in answer
    # The valuation claim filter must not delete the deterministic growth section.
    assert "不生成跨维度评分、未经校准的概率、目标价或交易建议" in answer
    assert "来源：A股市场行情日报" in answer and "来源：2025年年度报告" in answer
    assert turn["result"]["answer"] == answer
    assert answer in session.http.get(session.base + "/export?format=md").text
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer
    diagnostics = turn["result"]["diagnostics"]["valuation_analysis"]
    assert diagnostics["range_status"] == "computed"
    assert diagnostics["method"]["formal_use"] is False
    assert diagnostics["current_pe"] == "50"


def test_missing_market_quote_omits_the_range_and_lists_the_gap(build_session):
    turn, _ = build_session(documents=[_company_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["inputs"]["market"]["status"] == "missing"
    assert analysis["range"]["status"] == "omitted"
    assert analysis["range"]["reason_code"] == "market_input_missing"
    assert any("缺少可核验的行情" in gap for gap in analysis["gaps"])
    answer = turn["answer"]
    assert "估值区间（省略）：缺少可核验的行情（总市值）输入，未给出区间" in answer
    assert "区间复算（示例方法，计算）" not in answer
    assert "150亿元" not in answer and "250亿元" not in answer
    assert "示例方法" in answer and "不自动用于正式研究" in answer


def test_quote_without_a_date_cannot_anchor_the_input_time(build_session):
    undated = _market_doc("浪潮信息总市值为500亿元。")
    turn, _ = build_session(documents=[_company_doc(), undated])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["inputs"]["market"]["status"] == "missing"
    assert analysis["range"]["reason_code"] == "input_time_unconfirmed"
    answer = turn["answer"]
    assert "行情输入缺少明确日期" in answer
    assert "区间复算（示例方法，计算）" not in answer


def test_missing_financial_input_omits_the_range_and_lists_the_gap(build_session):
    turn, _ = build_session(documents=[_company_doc(BUSINESS_TEXT), _market_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["inputs"]["financial"]["status"] == "missing"
    assert analysis["range"]["status"] == "omitted"
    assert analysis["range"]["reason_code"] == "financial_input_missing"
    assert any("归母净利润" in gap for gap in analysis["gaps"])
    answer = turn["answer"]
    assert "估值区间（省略）：缺少可核验的归母净利润输入，未给出区间" in answer
    assert "区间复算（示例方法，计算）" not in answer


def test_negative_profit_has_no_applicable_example_method(build_session):
    turn, _ = build_session(documents=[_company_doc(BUSINESS_TEXT + LOSS_TEXT), _market_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["method"]["status"] == "not_applicable"
    assert analysis["range"]["status"] == "omitted"
    assert analysis["range"]["reason_code"] == "method_not_applicable"
    assert any("缺少可适用的估值方法" in gap for gap in analysis["gaps"])
    answer = turn["answer"]
    assert "缺少可适用的估值方法" in answer
    assert "归母净利润为负" in answer
    assert "区间复算（示例方法，计算）" not in answer
    assert "150亿元" not in answer


def test_quote_after_the_analysis_cutoff_is_excluded(build_session):
    earlier = _market_doc(MARKET_TEXT, published_at="2026-04-07")
    later = _market_doc(LATEST_MARKET_TEXT, published_at="2026-04-08")
    before, _ = build_session(documents=[_company_doc(), earlier, later],
                              as_of="2026-04-09T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    early = before["result"]["valuation_analysis"]
    assert early["inputs"]["market"]["date_label"] == "2026年4月8日"
    assert early["excluded_count"] == 1
    assert early["current_pe"]["value"] == "40"
    assert "已排除晚于分析时点的行情记录 1 条" in before["answer"]
    after, _ = build_session(documents=[_company_doc(), earlier, later])
    assert after["status"] == "completed", after.get("error")
    latest = after["result"]["valuation_analysis"]
    assert latest["inputs"]["market"]["date_label"] == "2026年4月10日"
    assert latest["current_pe"]["value"] == "50"
    assert "500亿元" in after["answer"]
    assert "2026年4月8日" not in after["answer"]


def test_only_a_post_cutoff_quote_omits_the_range(build_session):
    later = _market_doc(LATEST_MARKET_TEXT, published_at="2026-04-08")
    turn, _ = build_session(documents=[_company_doc(), later],
                            as_of="2026-04-09T12:00:00+08:00")
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["inputs"]["market"]["status"] == "missing"
    assert analysis["excluded_count"] == 1
    assert analysis["range"]["status"] == "omitted"
    answer = turn["answer"]
    assert "已排除晚于分析时点的行情记录 1 条" in answer
    assert "500亿元" not in answer
    assert "区间复算（示例方法，计算）" not in answer


def test_conflicting_market_values_on_the_same_date_omit_the_range(build_session):
    conflicting = _market_doc("截至2026年4月10日收盘，浪潮信息总市值为500亿元。"
                              "截至2026年4月10日收盘，浪潮信息总市值为520亿元。")
    turn, _ = build_session(documents=[_company_doc(), conflicting])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["inputs"]["market"]["status"] == "frozen"
    assert analysis["range"]["status"] == "omitted"
    assert analysis["range"]["reason_code"] == "input_conflict"
    answer = turn["answer"]
    assert "行情输入存在冲突" in answer
    assert "区间复算（示例方法，计算）" not in answer


def test_third_party_market_quote_is_kept_as_market_input(build_session):
    broker = _doc("broker_quote", LATEST_MARKET_TEXT,
                  title="A股市场行情日报", source_type="news", period="",
                  published_at="2026-04-11", section="个股行情")
    turn, _ = build_session(documents=[_company_doc(), broker])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["valuation_analysis"]
    assert analysis["inputs"]["market"]["status"] == "frozen"
    assert analysis["inputs"]["market"]["source_class"] == "third_party"
    assert analysis["range"]["status"] == "computed"
    assert "来源：A股市场行情日报" in turn["answer"]


class ClaimingLLM(SummaryLLM):
    def _answer(self, text):
        del text
        return ("目标价 60 元。合理估值区间为 40 至 50 元。当前市盈率 30 倍。"
                "上涨概率 70%。建议买入。")


def test_model_authored_valuation_claims_are_removed(build_session):
    turn, _ = build_session(documents=[_company_doc(), _market_doc()], model_cls=ClaimingLLM)
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "目标价 60 元" not in answer
    assert "合理估值区间" not in answer
    assert "当前市盈率 30 倍" not in answer
    assert "上涨概率" not in answer
    assert "建议买入" not in answer
    assert turn["result"]["diagnostics"]["valuation_analysis"]["model_claims_removed"] >= 2
    assert "## 估值依据" in answer and "区间复算（示例方法，计算）" in answer


def test_stream_entry_get_export_and_snapshot_share_the_valuation_section(build_session):
    turn, session = build_session(documents=[_company_doc(), _market_doc()], stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 估值依据" in turn["answer"]
    assert "区间复算（示例方法，计算）" in turn["answer"]
    assert session.http.get(session.base).json()["turns"][0]["answer"] == turn["answer"]
    assert "估值依据" in session.http.get(session.base + "/export?format=md").text
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"] if item["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == turn["answer"]
    assert exported_turn["result"]["valuation_analysis"]["range"]["status"] == "computed"
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]


def test_valuation_section_respects_the_analysis_cutoff(build_session):
    after_publish = _market_doc(LATEST_MARKET_TEXT, published_at="2026-04-11")
    before, _ = build_session(documents=[_company_doc(), after_publish],
                              as_of="2026-04-10T12:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    assert before["result"]["valuation_analysis"]["range"]["status"] == "omitted"
    assert "500亿元" not in before["answer"]
    assert "## 估值依据" in before["answer"] and "示例方法" in before["answer"]
    after, _ = build_session(documents=[_company_doc(), after_publish],
                             as_of="2026-04-12T12:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    assert after["result"]["valuation_analysis"]["range"]["status"] == "computed"
    assert "500亿元" in after["answer"]


def test_ordinary_research_does_not_receive_the_valuation_section(build_session):
    turn, _ = build_session(documents=[_company_doc(), _market_doc()],
                            question="公司业务情况", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 估值依据" not in turn["answer"]
    assert "valuation_analysis" not in turn["result"]


def _valuation_card(text, *, citation_id="E1", source_type="company_annual_report",
                    company="浪潮信息", title="2025年年度报告"):
    from aika.professional_qa import EvidenceCard
    return EvidenceCard(citation_id=citation_id, kind="rag", title=title, source=title,
                        company=company, evidence=text, source_tier="1",
                        source_type=source_type, period="2025")


def test_rendered_valuation_section_is_verifiable_and_publishable():
    from aika.agents.verification import verify_answer_support
    from aika.financial_analysis import analyze_financials
    from aika.question_planner import QuestionPlan
    from aika.research_publication import claims_safe
    from aika.valuation_analysis import analyze_valuation, render_valuation_section

    cards = [_valuation_card(FINANCE_TEXT),
             _valuation_card(LATEST_MARKET_TEXT, citation_id="E2", source_type="news",
                             title="A股市场行情日报")]
    analysis = analyze_valuation(
        "浪潮信息", cards, as_of="2026-06-01T12:00:00+08:00",
        financial_analysis=analyze_financials("浪潮信息", cards))
    section = render_valuation_section(analysis)
    plan = QuestionPlan(question=QUESTION, answer_type="company_profile",
                        companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, cards, cards, question=plan.question)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)


def test_valuation_range_checker_accepts_only_the_deterministic_formula():
    from aika.numeric_evidence import quantities, valuation_range

    observations = quantities("2025年度归属于上市公司股东的净利润为10亿元。")
    good = ("区间复算（示例方法）：下界 2025年度 10亿元 × 15 倍 → 150亿元；"
            "上界 2025年度 10亿元 × 25 倍 → 250亿元。")
    outcomes = valuation_range(good, observations)
    assert [item["status"] for item in outcomes] == ["supported", "supported"]
    assert sorted(item["result_base"] for item in outcomes) == ["15000000000", "25000000000"]
    wrong = "区间复算（示例方法）：下界 2025年度 10亿元 × 15 倍 → 160亿元。"
    assert valuation_range(wrong, observations)[0]["status"] == "unsupported"
    undeclared = "下界 2025年度 10亿元 × 15 倍 → 150亿元。"
    assert valuation_range(undeclared, observations) == []
