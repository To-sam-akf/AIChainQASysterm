"""User investment framework (or generic template) through the single-stock session."""
from __future__ import annotations

import copy
import re

import pytest

from tests.support.investment import (SummaryLLM, build_stock_session, close_stock_session,
                                      submit_stock_turn)

QUESTION = "投资框架与规则适用"

BUSINESS_TEXT = ("公司主营业务为AI服务器及算力基础设施的研发、生产和销售，位于服务器整机环节。"
                 "公司为民营企业。")
FINANCE_GROWTH = (
    "2024年度营业收入1亿元，2025年度营业收入12,000万元。"
    "2024年度归属于上市公司股东的净利润5,000万元，2025年度归属于上市公司股东的净利润8,000万元。"
)
FINANCE_FLAT = (
    "2024年度营业收入1亿元，2025年度营业收入1亿元。"
    "2024年度归属于上市公司股东的净利润5,000万元，2025年度归属于上市公司股东的净利润5,000万元。"
)
OFFICIAL_TWO_PERIODS = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,500万台。"
)
OFFICIAL_FLAT = (
    "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器出货量为1,200万台。"
    "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器出货量为1,200万台。"
)


def _doc(report_id, text, *, title="2025年年度报告", source_type="company_annual_report",
         period="2025", published_at="2026-04-01", page="12", section="经营情况"):
    return {"report_id": report_id, "text": text, "title": title,
            "source_type": source_type, "period": period, "published_at": published_at,
            "page": page, "section": section}


def _company_doc(text=BUSINESS_TEXT + FINANCE_GROWTH, **kwargs):
    return _doc("annual_000977_2025", text, **kwargs)


def _industry_doc(text=OFFICIAL_TWO_PERIODS, **kwargs):
    return _doc("industry_ai_server_2025", text, title="AI服务器行业统计季报",
                source_type="industry_report", period="2025", section="行业数据", **kwargs)


@pytest.fixture
def build_session(tmp_path, monkeypatch):
    created = []

    def build(*, documents, question=QUESTION, stream=False, model_cls=SummaryLLM,
              as_of="2026-06-01T12:00:00+08:00", stock=True,
              framework_id=None, framework_version=None):
        model = model_cls(agents=("rag",))
        session = build_stock_session(tmp_path, monkeypatch, model=model, documents=documents,
                                      directory=f"conversations-{len(created)}")
        created.append(session)
        turn = submit_stock_turn(session, question=question, as_of=as_of, stream=stream,
                                 research=stock, framework_id=framework_id,
                                 framework_version=framework_version)
        return turn, session

    yield build
    for session in reversed(created):
        close_stock_session(session)


def _section(answer):
    start = answer.find("## 投资框架与规则适用")
    assert start >= 0, answer
    rest = answer[start + 2:]
    candidates = [index for index in (rest.find("\n## "), rest.find("\n\n研究资料缺口"))
                  if index >= 0]
    end = min(candidates) if candidates else -1
    return "## " + (rest if end < 0 else rest[:end])


def test_unselected_framework_uses_the_generic_research_template(build_session):
    turn, session = build_session(documents=[_company_doc(), _industry_doc()])
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "## 投资框架与规则适用" in answer
    assert "通用研究模板" in answer
    assert "框架：未选择，使用通用研究模板" in answer
    for heading in ("### 行业主题", "### 投资风格/因子", "### 公司属性", "### 行业景气度"):
        assert heading in answer
    assert "记录（" in answer
    analysis = turn["result"]["framework_analysis"]
    assert analysis["template_mode"] == "generic"
    assert analysis["framework"] == {}
    assert [item["key"] for item in analysis["dimensions"]] == [
        "industry_theme", "style_factor", "company_attribute", "industry_prosperity"]
    assert analysis["composite_score"] is None
    diagnostics = turn["result"]["diagnostics"]["framework_analysis"]
    assert diagnostics["template_mode"] == "generic"
    assert diagnostics["dimension_count"] == 4
    assert turn["result"]["answer"] == answer
    assert answer in session.http.get(session.base + "/export?format=md").text


def test_selected_framework_shows_each_rule_basis_and_unmet_conditions(build_session):
    turn, session = build_session(
        documents=[_company_doc(), _industry_doc()],
        framework_id="ai-chain-growth", framework_version="v1")
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "## 投资框架与规则适用" in answer
    assert "AI 算力产业链成长框架" in answer
    assert "版本：v1，规则快照已冻结" in answer
    assert "通用研究模板：否" in answer
    for heading in ("### 行业主题", "### 投资风格/因子", "### 公司属性", "### 行业景气度"):
        assert heading in answer
    for marker in ("- 规则：", "- 状态：", "- 依据：", "- 未满足条件：", "- 对结论的影响："):
        assert answer.count(marker) >= 4, marker
    assert "- 状态：满足" in answer
    assert "- 未满足条件：无（已满足）" in answer
    analysis = turn["result"]["framework_analysis"]
    assert analysis["template_mode"] == "framework"
    assert analysis["framework"]["id"] == "ai-chain-growth"
    assert analysis["framework"]["version"] == "v1"
    assert analysis["framework"]["frozen"] is True
    assert analysis["rule_count"] == 4
    assert analysis["met_rule_count"] == 4
    assert analysis["unmet_rule_count"] == 0
    assert analysis["composite_score"] is None
    statuses = {dim["key"]: dim["status"] for dim in analysis["dimensions"]}
    assert statuses == {"industry_theme": "met", "style_factor": "met",
                        "company_attribute": "met", "industry_prosperity": "met"}
    diagnostics = turn["result"]["diagnostics"]["framework_analysis"]
    assert diagnostics["template_mode"] == "framework"
    assert diagnostics["framework_id"] == "ai-chain-growth"
    assert diagnostics["framework_version"] == "v1"
    assert diagnostics["frozen"] is True
    assert diagnostics["unmet_rule_count"] == 0
    assert diagnostics["composite_score"] is None
    # The deterministic framework section stays after the research conclusion.
    assert answer.index("## 投资研究结论与多空情景") < answer.index("## 投资框架与规则适用")


def test_unmet_rules_keep_the_verified_basis_and_state_the_condition(build_session):
    company = _company_doc(BUSINESS_TEXT.replace("公司为民营企业。", "公司为国有企业。")
                           + FINANCE_FLAT)
    turn, _ = build_session(documents=[company, _industry_doc(OFFICIAL_FLAT)],
                            framework_id="ai-chain-growth", framework_version="v1")
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    analysis = turn["result"]["framework_analysis"]
    statuses = {dim["key"]: dim["status"] for dim in analysis["dimensions"]}
    assert statuses == {"industry_theme": "met", "style_factor": "unmet",
                        "company_attribute": "unmet", "industry_prosperity": "unmet"}
    assert analysis["unmet_rule_count"] == 3
    assert "- 状态：未满足" in answer
    assert "同期方向均为增长；当前为" in answer
    assert "公司属性需为民营企业；公司正式披露为：国有企业" in answer
    assert "方向为上升；当前为" in answer
    # The verified facts behind an unmet rule are still shown.
    assert "公司正式披露：公司属性为国有企业" in answer
    assert "归母净利润同期方向持平" in answer
    # Unmet rules describe the effect on the conclusion without a score.
    assert "不据此生成策略结论或评分" in answer
    assert "框架评分" not in answer


def test_missing_rule_evidence_is_insufficient_not_satisfied(build_session):
    turn, _ = build_session(
        documents=[_company_doc(BUSINESS_TEXT.replace("公司为民营企业。", ""))],
        framework_id="ai-chain-growth", framework_version="v1")
    assert turn["status"] == "completed", turn.get("error")
    analysis = turn["result"]["framework_analysis"]
    statuses = {dim["key"]: dim["status"] for dim in analysis["dimensions"]}
    assert statuses == {"industry_theme": "met", "style_factor": "unknown",
                        "company_attribute": "unknown", "industry_prosperity": "unknown"}
    assert analysis["unknown_rule_count"] == 3
    assert "- 状态：证据不足" in turn["answer"]
    assert "待补充可核验证据" in turn["answer"]
    assert analysis["gaps"]


@pytest.fixture
def stock_session(tmp_path, monkeypatch):
    model = SummaryLLM(agents=("rag",))
    session = build_stock_session(tmp_path, monkeypatch, model=model,
                                  documents=[], directory="conversations-entry")
    yield session
    close_stock_session(session)


def _submit(session, investment, *, suffix="", question=QUESTION):
    return session.http.post(session.base + "/messages" + suffix,
                             json={"question": question, "research_enabled": True,
                                   "thinking_enabled": False, "reasoning_effort": "",
                                   "investment_research": {"stock_code": "000977", **investment}})


@pytest.mark.parametrize("suffix", ["", "/stream"])
def test_invalid_framework_selection_returns_422_without_creating_a_task(stock_session, suffix):
    pair = _submit(stock_session, {"framework_id": "ai-chain-growth"}, suffix=suffix)
    assert pair.status_code == 422
    assert "必须同时提供或同时省略" in pair.text
    pair = _submit(stock_session, {"framework_version": "v1"}, suffix=suffix)
    assert pair.status_code == 422
    assert "必须同时提供或同时省略" in pair.text
    unknown = _submit(stock_session,
                      {"framework_id": "missing-framework", "framework_version": "v1"},
                      suffix=suffix)
    assert unknown.status_code == 422
    assert "未知投资框架" in unknown.text
    version = _submit(stock_session,
                      {"framework_id": "ai-chain-growth", "framework_version": "v9"},
                      suffix=suffix)
    assert version.status_code == 422
    assert "未知框架版本" in version.text
    retired = _submit(stock_session,
                      {"framework_id": "ai-chain-growth", "framework_version": "v0"},
                      suffix=suffix)
    assert retired.status_code == 422
    assert "不适用" in retired.text
    assert stock_session.http.get(stock_session.base).json()["turns"] == []


def test_selected_framework_snapshot_is_frozen_in_the_task(build_session):
    turn, _ = build_session(documents=[_company_doc(), _industry_doc()],
                            framework_id="ai-chain-growth", framework_version="v1")
    frozen = turn["investment_research"]["framework"]
    assert frozen["id"] == "ai-chain-growth"
    assert frozen["version"] == "v1"
    assert frozen["frozen"] is True
    assert frozen["dimensions"]["style_factor"]["rules"][0]["metrics"] == [
        "revenue", "net_profit"]


def test_frozen_rule_snapshot_survives_a_later_framework_upgrade(build_session, monkeypatch):
    turn, session = build_session(documents=[_company_doc(), _industry_doc()],
                                  framework_id="ai-chain-growth", framework_version="v1")
    original = turn["answer"]
    from aika import investment_framework
    upgraded = copy.deepcopy(
        investment_framework.FRAMEWORK_DEFINITIONS[("ai-chain-growth", "v1")])
    upgraded["name"] = "AI 算力产业链成长框架（修订版）"
    upgraded["dimensions"]["style_factor"]["rules"][0]["text"] = "营业收入同期方向为增长"
    monkeypatch.setitem(investment_framework.FRAMEWORK_DEFINITIONS,
                        ("ai-chain-growth", "v1"), upgraded)
    stored = session.http.get(session.base).json()["turns"][0]
    assert stored["answer"] == original
    assert stored["result"]["framework_analysis"]["framework"]["name"] == "AI 算力产业链成长框架"
    assert "营业收入与归母净利润同期方向均为增长" in stored["answer"]
    assert "营业收入同期方向为增长（指标" not in stored["answer"]
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"]
                         if item["task_id"] == turn["task_id"])
    assert exported_turn["result"]["framework_analysis"]["framework"]["version"] == "v1"


def test_restored_task_keeps_the_original_version_after_retirement(build_session, monkeypatch):
    turn, session = build_session(documents=[_company_doc(), _industry_doc()],
                                  framework_id="ai-chain-growth", framework_version="v1")
    from aika import investment_framework
    retired = copy.deepcopy(
        investment_framework.FRAMEWORK_DEFINITIONS[("ai-chain-growth", "v1")])
    retired["status"] = "retired"
    retired["status_reason"] = "该版本已退役"
    monkeypatch.setitem(investment_framework.FRAMEWORK_DEFINITIONS,
                        ("ai-chain-growth", "v1"), retired)
    stored = session.http.get(session.base).json()["turns"][0]
    assert "版本：v1，规则快照已冻结" in stored["answer"]
    assert stored["result"]["framework_analysis"]["met_rule_count"] == 4
    snapshot = session.http.get(
        session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == stored["answer"]
    rejected = _submit(session, {"framework_id": "ai-chain-growth",
                                 "framework_version": "v1"})
    assert rejected.status_code == 422
    assert "不适用" in rejected.text


def test_stream_entry_get_export_and_snapshot_share_the_framework_section(build_session):
    turn, session = build_session(documents=[_company_doc(), _industry_doc()],
                                  framework_id="ai-chain-growth",
                                  framework_version="v1", stream=True)
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "## 投资框架与规则适用" in answer
    assert session.http.get(session.base).json()["turns"][0]["answer"] == answer
    assert "投资框架与规则适用" in session.http.get(session.base + "/export?format=md").text
    exported = session.http.get(session.base + "/export?format=json").json()
    exported_turn = next(item for item in exported["turns"] if item["task_id"] == turn["task_id"])
    assert exported_turn["answer"] == answer
    assert exported_turn["result"]["framework_analysis"]["framework"]["version"] == "v1"
    snapshot = session.http.get(session.base + f"/tasks/{turn['task_id']}/research").json()
    assert snapshot["answer"] == answer


def test_ordinary_research_does_not_receive_the_framework_section(build_session):
    turn, _ = build_session(documents=[_company_doc()], question="公司业务与订单情况", stock=False)
    assert turn["status"] == "completed", turn.get("error")
    assert "## 投资框架与规则适用" not in turn["answer"]
    assert "framework_analysis" not in turn["result"]


class ClaimingFrameworkLLM(SummaryLLM):
    def _answer(self, text):
        del text
        return ("框架评分 90 分。上涨概率 70%。目标价 60 元。建议买入。"
                "该框架策略得分 88 分。")


def test_model_authored_framework_score_and_advice_are_removed(build_session):
    turn, _ = build_session(documents=[_company_doc(), _industry_doc()],
                            model_cls=ClaimingFrameworkLLM,
                            framework_id="ai-chain-growth", framework_version="v1")
    assert turn["status"] == "completed", turn.get("error")
    answer = turn["answer"]
    assert "框架评分 90 分" not in answer
    assert "策略得分 88 分" not in answer
    assert "上涨概率 70%" not in answer
    assert "目标价 60 元" not in answer
    assert "建议买入" not in answer
    assert "## 投资框架与规则适用" in answer
    assert turn["result"]["diagnostics"]["framework_analysis"]["model_claims_removed"] >= 1


def test_deterministic_framework_section_has_no_score_probability_or_target(build_session):
    turn, _ = build_session(documents=[_company_doc(), _industry_doc()],
                            framework_id="ai-chain-growth", framework_version="v1")
    section = _section(turn["answer"])
    assert not re.search(r"\d+(?:\.\d+)?\s*[%％]", section)
    assert "框架评分" not in section and "策略得分" not in section
    assert "目标价 60 元" not in section and "建议买入" not in section
    assert "四个研究维度分别记录、互不折算" in section
    assert "不生成跨维度总分或策略评分" in section
    assert "决策建议" not in section


def test_rendered_framework_section_is_verifiable_and_publishable():
    from aika.agents.verification import verify_answer_support
    from aika.financial_analysis import analyze_financials
    from aika.industry_analysis import analyze_industry
    from aika.investment_framework import (analyze_framework,
                                           render_framework_section,
                                           resolve_framework)
    from aika.professional_qa import EvidenceCard
    from aika.question_planner import QuestionPlan
    from aika.research_publication import claims_safe

    def card(text, *, citation_id="E1", source_type="company_annual_report",
             title="2025年年度报告", period="2025"):
        return EvidenceCard(citation_id=citation_id, kind="rag", title=title,
                            source=title, company="浪潮信息", evidence=text,
                            source_tier="1", source_type=source_type, period=period)
    cards = [card(BUSINESS_TEXT + FINANCE_GROWTH),
             card(OFFICIAL_TWO_PERIODS, citation_id="E2", source_type="industry_report",
                  title="AI服务器行业统计季报")]
    financial = analyze_financials("浪潮信息", cards)
    industry = analyze_industry("浪潮信息", cards)
    analysis = analyze_framework("浪潮信息", cards,
                                 framework=resolve_framework("ai-chain-growth", "v1"),
                                 financial_analysis=financial, industry_analysis=industry)
    section = render_framework_section(analysis)
    assert section.startswith("## 投资框架与规则适用")
    plan = QuestionPlan(question=QUESTION, answer_type="research_report",
                        companies=["浪潮信息"])
    verification = verify_answer_support(section + "\n", plan, cards, cards,
                                         question=QUESTION)
    assert verification["status"] == "pass", verification["checks"]
    assert claims_safe(verification, section)


def test_analysis_reads_the_frozen_snapshot_after_registry_changes(monkeypatch):
    from aika import investment_framework
    frozen = investment_framework.resolve_framework("ai-chain-growth", "v1")
    upgraded = copy.deepcopy(
        investment_framework.FRAMEWORK_DEFINITIONS[("ai-chain-growth", "v1")])
    upgraded["dimensions"]["industry_theme"]["rules"][0]["themes"] = ["光模块"]
    monkeypatch.setitem(investment_framework.FRAMEWORK_DEFINITIONS,
                        ("ai-chain-growth", "v1"), upgraded)
    analysis = investment_framework.analyze_framework(
        "浪潮信息", [], framework=frozen)
    assert analysis["framework"]["name"] == "AI 算力产业链成长框架"
    assert analysis["dimensions"][0]["status"] == "met"


def test_framework_fields_participate_in_request_id_idempotency(stock_session):
    body = {"question": QUESTION, "research_enabled": True, "request_id": "framework-one",
            "investment_research": {"stock_code": "000977",
                                    "framework_id": "ai-chain-growth",
                                    "framework_version": "v1"}}
    first = stock_session.http.post(stock_session.base + "/messages", json=body)
    assert first.status_code == 200, first.text
    task_id = first.json()["turn"]["task_id"]
    retry = stock_session.http.post(stock_session.base + "/messages", json=body)
    assert retry.status_code == 200, retry.text
    assert retry.json()["turn"]["task_id"] == task_id
    body["investment_research"] = {**body["investment_research"],
                                   "framework_version": "v0"}
    conflict = stock_session.http.post(stock_session.base + "/messages", json=body)
    assert conflict.status_code == 409
    assert len(stock_session.http.get(stock_session.base).json()["turns"]) == 1


def test_selected_framework_keeps_percent_unit_gap_in_condition_and_gaps():
    from aika.financial_analysis import analyze_financials
    from aika.industry_analysis import analyze_industry
    from aika.investment_framework import (analyze_framework, render_framework_section,
                                           resolve_framework)
    from aika.professional_qa import EvidenceCard

    def card(citation_id, text, *, source_type="company_annual_report",
             title="2025年年度报告", period="2025"):
        return EvidenceCard(citation_id=citation_id, kind="rag", title=title,
                            source=title, company="浪潮信息", evidence=text,
                            source_tier="1", source_type=source_type, period=period)

    cards = [
        card("E1", BUSINESS_TEXT + FINANCE_GROWTH),
        card("E2", "据国家统计局数据，2025年第三季度中国大陆规模以上AI服务器渗透率为12%。",
             source_type="industry_report", title="AI服务器行业统计季报"),
        card("E3", "据国家统计局数据，2025年第四季度中国大陆规模以上AI服务器渗透率为15％。",
             source_type="industry_report", title="AI服务器行业统计季报"),
    ]
    financial = analyze_financials("浪潮信息", cards)
    industry = analyze_industry("浪潮信息", cards)
    analysis = analyze_framework(
        "浪潮信息", cards, framework=resolve_framework("ai-chain-growth", "v1"),
        financial_analysis=financial, industry_analysis=industry)
    gap = "AI服务器渗透率统计单位不同（%、％），缺少换算依据，未给出方向。"
    assert analysis["gaps"] == [gap]
    section = render_framework_section(analysis)
    assert f"- 未满足条件：待补充可核验证据：{gap}" in section
    assert f"- 资料缺口：{gap}" in section
