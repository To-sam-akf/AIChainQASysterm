"""Deterministic market environment analysis through the single-stock session entry."""
from __future__ import annotations

import json

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

QUESTION = "大盘环境"

BUSINESS_TEXT = "公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"

MARKET_TEXT = (
    "2026年4月8日，上证指数收盘报3,150.20点。"
    "2026年4月9日，上证指数收盘报3,180.55点。"
    "2026年4月10日，上证指数收盘报3,215.43点。"
)


def _doc(report_id, text, *, title="A股市场行情日报", source_type="news",
         period="2026", published_at="2026-04-10T16:00:00+08:00", page="1", section="指数行情"):
    return {"report_id": report_id, "text": text, "title": title,
            "source_type": source_type, "period": period, "published_at": published_at,
            "page": page, "section": section}


def _company_doc(text=BUSINESS_TEXT):
    return _doc("annual_000977_2025", text, title="2025年年度报告",
                source_type="company_annual_report", period="2025",
                published_at="2026-04-01", page="12", section="主营业务")


class ExplodingGraph:
    """A selected graph backend whose read fails like a service outage."""

    def relation_candidates(self, *args, **kwargs):
        del args, kwargs
        raise RuntimeError("provider url and key must never reach the answer")


@pytest.fixture
def build_session(tmp_path, monkeypatch):
    created = []

    def build(*, documents, question=QUESTION, stream=False, model_cls=SummaryLLM,
              as_of="2026-04-12T18:00:00+08:00", stock=True, graph=None,
              agents=("rag",)):
        model = model_cls(agents=agents)
        session = build_stock_session(tmp_path, monkeypatch, model=model, documents=documents,
                                      graph=graph, directory=f"conversations-{len(created)}")
        created.append(session)
        turn = submit_stock_turn(session, question=question, as_of=as_of, stream=stream,
                                 research=stock)
        return turn, session

    yield build
    for session in reversed(created):
        close_stock_session(session)


def test_frozen_index_series_shows_window_source_and_point_change(build_session):
    turn, session = build_session(documents=[
        _company_doc(), _doc("market_daily_20260410", MARKET_TEXT)])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["market_analysis"]
    assert analysis["frozen"] is True
    assert analysis["method_note"]
    assert "不生成点位预测" in analysis["method_note"]
    assert len(analysis["indices"]) == 1
    index = analysis["indices"][0]
    assert index["name"] == "上证指数"
    assert index["window"] == {
        "start": "2026-04-08", "end": "2026-04-10",
        "start_label": "2026年4月8日", "end_label": "2026年4月10日"}
    assert [item["date"] for item in index["observations"]] == [
        "2026-04-08", "2026-04-09", "2026-04-10"]
    assert [item["value"] for item in index["observations"]] == [
        "3,150.20", "3,180.55", "3,215.43"]
    assert [item["raw"] for item in index["observations"]] == [
        "3,150.20点", "3,180.55点", "3,215.43点"]
    citation = index["observations"][0]["citation_id"]
    assert citation
    assert index["sources"] == ["A股市场行情日报"]
    change = index["change"]
    assert change["status"] == "range"
    assert change["direction"] == "up"
    assert change["direction_label"] == "上升"
    assert change["from"] == "3,150.20点" and change["to"] == "3,215.43点"
    assert change["absolute"] == "+65.23"
    assert change["absolute_label"] == "+65.23 点"
    assert change["percent"] == "2.07"
    assert change["percent_label"] == "+2.07%"
    assert change["citations"] == [citation]
    assert analysis["excluded_count"] == 0
    assert analysis["service_failures"] == []
    answer = turn["answer"]
    assert "## 大盘环境" in answer
    assert "本节只使用分析时点前已公开的指数行情" in answer
    assert "不提供独立大盘方向或点位预测" in answer
    assert "指数：上证指数" in answer
    assert "观察区间：2026年4月8日 至 2026年4月10日" in answer
    assert "指数序列：" in answer and "2026年4月8日 3,150.20点" in answer
    assert "2026年4月10日 3,215.43点" in answer
    assert "变化 +65.23 点（上升）" in answer
    assert "来源：A股市场行情日报" in answer
    assert f"[{citation}]" in answer
    assert "不生成点位预测" in answer
    diagnostics = turn["result"]["diagnostics"]["market_analysis"]
    assert diagnostics["index_count"] == 1
    assert diagnostics["indices"]["上证指数"]["observation_count"] == 3
    assert diagnostics["indices"]["上证指数"]["change_status"] == "range"
    assert diagnostics["excluded_observation_count"] == 0
    assert diagnostics["service_failure_count"] == 0
    assert turn["result"]["answer"] == answer
    assert answer in session.http.get(session.base + "/export?format=md").text
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"] if item["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == answer
    assert exported_turn["result"]["market_analysis"]["indices"][0]["change"]["status"] == "range"
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer


def test_declining_range_reports_a_negative_change_without_a_forecast(build_session):
    text = (
        "2026年4月8日，上证指数收盘报3,300.00点。"
        "2026年4月10日，上证指数收盘报3,150.00点。"
    )
    turn, _ = build_session(documents=[_company_doc(), _doc("market_daily_down", text)])
    assert turn["status"] == "completed", turn.get("error")
    change = turn["result"]["market_analysis"]["indices"][0]["change"]
    assert change["status"] == "range"
    assert change["direction"] == "down"
    assert change["direction_label"] == "下降"
    assert change["absolute"] == "-150.00"
    assert change["percent"] == "-4.55"
    assert "变化 -150.00 点（下降）" in turn["answer"]
    market_section = turn["answer"].split("## 大盘环境")[1].split("\n## ")[0]
    assert "预测" not in market_section.replace(
        "不提供独立大盘方向或点位预测", "").replace("不生成点位预测", "")


def test_single_observation_keeps_the_fact_without_a_range_change(build_session):
    turn, _ = build_session(documents=[
        _company_doc(), _doc("market_daily_single", "2026年4月10日，上证指数收盘报3,215.43点。")])
    assert turn["status"] == "completed", turn.get("error")
    index = turn["result"]["market_analysis"]["indices"][0]
    assert index["change"]["status"] == "single"
    assert "单期" in index["change"]["reason"]
    answer = turn["answer"]
    assert "2026年4月10日 3,215.43点" in answer
    assert "单期行情，不能计算区间变化" in answer
    assert "变化 +" not in answer and "变化 -" not in answer
    assert "预测" not in answer.split("## 大盘环境")[1].split("## ")[0].replace(
        "不提供独立大盘方向或点位预测", "").replace("不生成点位预测", "")


def test_conflicting_values_on_one_date_give_no_range_change(build_session):
    first = _doc("market_daily_conflict_a", "2026年4月8日，上证指数收盘报3,150.20点。")
    second = _doc("market_daily_conflict_b", "2026年4月8日，上证指数收盘报3,160.20点。",
                  title="盘后行情汇总")
    turn, _ = build_session(documents=[_company_doc(), first, second])
    assert turn["status"] == "completed", turn.get("error")
    change = turn["result"]["market_analysis"]["indices"][0]["change"]
    assert change["status"] == "conflict"
    assert "同一日期存在不同取值" in change["reason"]
    answer = turn["answer"]
    assert "3,150.20点" in answer and "3,160.20点" in answer
    assert "未计算区间变化" in answer
    assert "变化 +" not in answer and "变化 -" not in answer


def test_quotes_dated_after_the_cutoff_are_excluded_from_series_and_answer(build_session):
    # The card itself is eligible for the cutoff (published the day before), but it
    # embeds a later quote date; the series must not show post-cutoff trading data.
    text = (
        "2026年4月8日，上证指数收盘报3,150.20点。"
        "2026年4月11日，上证指数收盘报3,300.00点。"
    )
    turn, session = build_session(
        documents=[_company_doc(),
                   _doc("market_daily_embedded_future", text, published_at="2026-04-09T16:00:00+08:00")],
        as_of="2026-04-10T18:00:00+08:00")
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["market_analysis"]
    assert analysis["excluded_count"] == 1
    assert [item["date"] for item in analysis["indices"][0]["observations"]] == ["2026-04-08"]
    assert analysis["indices"][0]["change"]["status"] == "single"
    answer = turn["answer"]
    assert "已排除晚于分析时点的行情记录 1 条" in answer
    assert "3,300.00" not in answer
    assert "3,300.00" not in json.dumps(analysis, ensure_ascii=False)
    assert "2026年4月11日" not in json.dumps(analysis, ensure_ascii=False)


def test_evidence_published_after_the_cutoff_is_not_part_of_the_frozen_series(build_session):
    documents = [_company_doc(),
                 _doc("market_daily_20260410", MARKET_TEXT,
                      published_at="2026-04-11T16:00:00+08:00")]
    before, _ = build_session(documents=documents, as_of="2026-04-10T18:00:00+08:00")
    assert before["status"] == "completed", before.get("error")
    before_analysis = before["result"]["market_analysis"]
    assert before_analysis["indices"] == []
    assert any("缺少可核验的大盘指数行情" in gap for gap in before_analysis["gaps"])
    assert "3,215.43" not in before["answer"]
    after, _ = build_session(documents=documents, as_of="2026-04-12T18:00:00+08:00")
    assert after["status"] == "completed", after.get("error")
    assert after["result"]["market_analysis"]["indices"][0]["change"]["status"] == "range"
    assert "3,215.43点" in after["answer"]


def test_missing_quotes_report_a_scoped_gap_and_keep_other_content(build_session):
    turn, _ = build_session(documents=[_company_doc()])
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["market_analysis"]
    assert analysis["indices"] == []
    assert analysis["excluded_count"] == 0
    assert any("缺少可核验的大盘指数行情" in gap for gap in analysis["gaps"])
    answer = turn["answer"]
    assert "## 大盘环境" in answer
    assert "资料缺口：缺少可核验的大盘指数行情" in answer
    assert "影响：无法说明分析时点的大盘背景，其他分析内容仍予保留" in answer
    assert "## 业务与 AI 业务关联" in answer
    assert "不生成点位预测" in answer
    diagnostics = turn["result"]["diagnostics"]["market_analysis"]
    assert diagnostics["index_count"] == 0
    assert diagnostics["service_failure_count"] == 0


def test_service_failure_is_disclosed_and_valid_content_is_kept(build_session):
    turn, _ = build_session(documents=[
        _company_doc(), _doc("market_daily_20260410", MARKET_TEXT)],
        graph=ExplodingGraph(), agents=("graph", "rag"))
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["market_analysis"]
    assert analysis["service_failures"] == [
        {"backend": "csv", "reason_code": "service_unavailable", "tool": "query_graph",
         "reason": "检索服务不可用"}]
    answer = turn["answer"]
    assert "服务故障：csv 检索服务不可用（service_unavailable）" in answer
    assert "本次行情证据可能不完整" in answer
    assert "其他有效内容保留" in answer
    # Quotes that were still retrieved stay usable; the outage is not hidden.
    assert "2026年4月10日 3,215.43点" in answer
    assert "## 业务与 AI 业务关联" in answer
    outcomes = turn["result"]["diagnostics"]["retrieval_outcomes"]
    assert any(row.get("backend") == "csv" and row.get("retrieval_outcome") == "service_unavailable"
               for row in outcomes)
    gaps = turn["result"].get("research_outputs", {}).get("evidence_gaps") or []
    assert any(gap.get("reason_code") == "service_unavailable" for gap in gaps)
    assert "secret" not in answer.casefold() and "provider" not in answer.casefold()
    assert turn["result"]["diagnostics"]["market_analysis"]["service_failure_count"] == 1


def test_model_market_forecast_and_unsupported_levels_are_removed(build_session):
    class ForecastLLM(SummaryLLM):
        def _answer(self, text):
            del text
            return ("预计上证指数将涨至4,000点，建议买入。"
                    "上证指数收于4,500点。"
                    "上证指数收于3,215.43点。[E2]")

    turn, _ = build_session(
        documents=[_company_doc(), _doc("market_daily_20260410", MARKET_TEXT)],
        model_cls=ForecastLLM)
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "4,000点" not in answer and "4,500点" not in answer
    assert "建议买入" not in answer
    assert "上证指数收于3,215.43点" in answer
    diagnostics = turn["result"]["diagnostics"]["market_analysis"]
    assert diagnostics["model_claims_removed"] == 2
    assert "不生成点位预测" in answer


def test_forecast_statement_inside_evidence_is_not_treated_as_a_quote():
    from aika.market_analysis import analyze_market

    card = {"citation_id": "E1", "kind": "rag", "title": "盘前策略",
            "source": "某券商盘前策略", "source_type": "broker_research",
            "evidence": "2026年4月10日，分析师预计上证指数将涨至4,000点。"}
    analysis = analyze_market("浪潮信息", [card], as_of="2026-04-12T18:00:00+08:00")
    assert analysis["indices"] == []
    assert analysis["unattributed"] == []
    assert any("预测" in gap and "未作为已发生行情" in gap for gap in analysis["gaps"])
    from aika.market_analysis import render_market_section
    section = render_market_section(analysis)
    assert "4,000点" not in section
    assert "预计" not in section


def test_an_index_without_its_own_quote_never_borrows_a_later_index_value():
    from aika.market_analysis import analyze_market

    def analyse(text):
        card = {"citation_id": "E1", "kind": "rag", "title": "A股市场行情日报",
                "source": "A股市场行情日报", "source_type": "news", "evidence": text}
        return analyze_market("浪潮信息", [card], as_of="2026-04-12T18:00:00+08:00")

    # 上证指数 is only mentioned in the background clause; 10,000.00点 belongs
    # to 深证成指 and must not become an 上证指数 observation.
    mentioned = analyse("2026年4月10日，受上证指数走弱影响，深证成指收于10,000.00点。")
    assert [index["name"] for index in mentioned["indices"]] == ["深证成指"]
    assert mentioned["indices"][0]["observations"][0]["raw"] == "10,000.00点"
    # A shared-predicate list still pairs each index with its own quote in order.
    listed = analyse("2026年4月9日，上证指数、深证成指分别收于3,215.43点、10,000.00点。")
    assert {index["name"]: index["observations"][0]["raw"]
            for index in listed["indices"]} == {
                "上证指数": "3,215.43点", "深证成指": "10,000.00点"}
    # A partially quoted list is ambiguous and stays unpaired instead of guessing.
    partial = analyse("2026年4月9日，上证指数、深证成指分别收于3,215.43点。")
    assert partial["indices"] == []


def test_quote_without_source_is_kept_as_a_gap_not_as_a_verified_series():
    from aika.market_analysis import analyze_market, render_market_section

    card = {"citation_id": "E1", "kind": "rag", "evidence": "2026年4月10日，上证指数收盘报3,215.43点。"}
    analysis = analyze_market("浪潮信息", [card], as_of="2026-04-12T18:00:00+08:00")
    assert analysis["indices"] == []
    assert analysis["unattributed"]
    assert any("缺少来源" in gap for gap in analysis["gaps"])
    section = render_market_section(analysis)
    assert "3,215.43点" in section
    assert "变化 +" not in section


def test_rendered_market_section_is_verifiable_and_publishable():
    from aika.agents.verification import verify_answer_support
    from aika.market_analysis import analyze_market, render_market_section
    from aika.professional_qa import EvidenceCard
    from aika.question_planner import QuestionPlan
    from aika.research_publication import claims_safe

    card = EvidenceCard(citation_id="E1", kind="rag", title="A股市场行情日报",
                        source="A股市场行情日报", company="浪潮信息", evidence=MARKET_TEXT,
                        source_tier="1", source_type="news", period="2026",
                        published_at="2026-04-10T16:00:00+08:00")
    analysis = analyze_market("浪潮信息", [card], as_of="2026-04-12T18:00:00+08:00")
    section = render_market_section(analysis)
    plan = QuestionPlan(question="大盘环境", answer_type="company_profile", companies=["浪潮信息"])
    verification = verify_answer_support(section, plan, [card], [card], question=plan.question)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)


def test_ordinary_research_does_not_receive_the_market_section(build_session):
    turn, _ = build_session(
        documents=[_company_doc(), _doc("market_daily_20260410", MARKET_TEXT)],
        question="浪潮信息主营业务与 AI 业务关联是什么", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 大盘环境" not in turn["answer"]
    assert "market_analysis" not in turn["result"]


def test_stream_entry_get_and_snapshot_share_the_market_section(build_session):
    turn, session = build_session(
        documents=[_company_doc(), _doc("market_daily_20260410", MARKET_TEXT)], stream=True)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 大盘环境" in turn["answer"]
    assert "变化 +65.23 点（上升）" in turn["answer"]
    assert session.http.get(session.base).json()["turns"][0]["answer"] == turn["answer"]
    assert "大盘环境" in session.http.get(session.base + "/export?format=md").text
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == turn["answer"]
