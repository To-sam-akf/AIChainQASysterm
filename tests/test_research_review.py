"""Controlled review tests: no external models, network or database."""

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest

from aika.agent_tools import AgentToolCall
from aika.agents.centralized import CentralLLMBudget
from aika.agents.research_review import (
    BOUNDARY, ReviewLimits, requires_research_review, review_research_answer, split_statements,
)
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.rag_index import RagHit


def card(text="公司甲研发投入为10亿元。", **kwargs):
    return EvidenceCard(citation_id="E1", kind="rag", title="年报", evidence=text,
                        source="年报", company="公司甲", **kwargs)


def plan(question="公司甲研发投入是多少？", companies=None):
    return QuestionPlan(question=question, answer_type="company_profile", companies=companies or ["公司甲"])


class Client:
    def __init__(self, transform=None):
        self.requests = []
        self.transform = transform

    def chat_json(self, **kwargs):
        request = json.loads(kwargs["user_prompt"])
        self.requests.append(request)
        source = request["evidence"][0] if request["evidence"] else None
        result = {"items": [{"id": unit["id"], "status": "supported" if source else "insufficient",
                             "evidence": [{"id": source["review_id"], "quote": source["evidence"]}] if source else [],
                             "reason": "原文核对", "reasoning": "not_applicable"}
                            for unit in request["statements"]],
                  "requirements": [{**task, "status": "covered",
                                    "answer_spans": [{"id": u["id"], "quote": u["text"]} for u in request["statements"]], "reason": "已作答"} for task in request["requirements"]],
                  "reasoning": {"status": "supported" if request["investment"] else "not_applicable", "gaps": []}}
        if self.transform:
            self.transform(result, request, len(self.requests))
        return result


class Tools:
    def __init__(self, hits=(), error="", verification=None):
        self.hits = hits
        self.error = error
        self.queries = []
        self.rechecks = []
        self.verification = verification or {"status": "pass", "checks": {}}

    def search_rag(self, query, search_plan, *, top_k=None):
        assert top_k == 5
        self.queries.append((query, search_plan))
        return list(self.hits), AgentToolCall("search_rag", {}, error=self.error)

    def verify_answer_support(self, answer, *args):
        self.rechecks.append(answer)
        return self.verification, AgentToolCall("verify_answer_support", {})


def run(client=None, *, answer="公司甲研发投入为10亿元[E1]。", cards=None, question=None,
        tools=None, **kwargs):
    p = plan(question or "公司甲研发投入是多少？")
    return review_research_answer(question=p.question, plan=p, answer=answer,
        evidence_cards=cards if cards is not None else [card()], raw_cards=[],
        verification={"status": "pass", "checks": {}}, tools=tools or Tools(), client=client, **kwargs)


@pytest.mark.parametrize("question,expected", [("你好", False), ("谢谢", False),
    ("浪潮信息有哪些产品？", True), ("公司的未来投资逻辑是什么？", True), ("HBM有哪些技术路线？", True)])
def test_trigger_does_not_use_generic_planner_fallback(question, expected):
    p = QuestionPlan(question=question, answer_type="thematic_research")
    assert requires_research_review(question, p) is expected


def test_statements_have_exact_offsets_and_intact_tables():
    answer = "## 判断\n公司甲研发投入10亿元。[E1] 公司甲开展研发[E1]。\n| 年份 | 数值 |\n| --- | --- |\n| 2025 | 10亿元[E1] |\n"
    units = split_statements(answer)
    assert len(units) == 3
    assert all(answer[u["start"]:u["end"]] == u["text"] for u in units)
    assert units[-1]["kind"] == "table_row"
    assert units[-1]["table_header"] == "| 年份 | 数值 |"
    assert units[0]["citations"] == ["E1"]


def test_factual_headings_and_bold_claims_are_not_omitted_from_review():
    answer = "## 公司甲研发投入99亿元[E1]\n**公司甲研发投入10亿元[E1]**"
    units = split_statements(answer)
    assert len(units) == 2
    assert all(answer[u["start"]:u["end"]] == u["text"] for u in units)


def test_supported_answer_is_unchanged_and_has_audit():
    client = Client()
    answer, cards, verification, audit, calls = run(client)
    assert answer == audit["draft"] == audit["final"]
    assert audit["status"] == verification["status"] == "pass"
    assert audit["rounds"][0]["items"][0]["evidence"][0]["quote"] == card().evidence
    assert len(client.requests) == 1
    assert calls[0].tool == "review_research_statements"


@pytest.mark.parametrize("status", ["insufficient", "conflict"])
def test_unknown_and_conflict_are_labeled_without_deleting_prose(status):
    def transform(result, request, number):
        result["items"][0]["status"] = status
    answer, _, verification, audit, _ = run(Client(transform))
    assert answer.startswith(audit["draft"])
    assert BOUNDARY in answer and "S1" in answer
    assert audit["edits"] == []
    assert verification["status"] == "warn"


def test_contradiction_gets_local_verbatim_repair_and_second_review():
    def transform(result, request, number):
        for item, unit in zip(result["items"], request["statements"]):
            if "99亿元" in unit["text"]:
                item["status"] = "contradiction"
    original = "公司甲研发投入99亿元[E1]。公司甲研发投入10亿元[E1]。"
    tools = Tools()
    answer, _, verification, audit, _ = run(Client(transform), answer=original, tools=tools)
    assert "99亿元" not in answer
    assert original.split("。")[1] in answer  # Correct adjacent claim survived.
    assert len(audit["edits"]) == 1 and len(audit["rounds"]) == 2
    assert tools.rechecks and audit["status"] == verification["status"] == "pass"


def test_table_contradiction_is_not_automatically_rewritten():
    def transform(result, request, number):
        result["items"][-1]["status"] = "contradiction"
    table = "| 年份 | 投入 |\n| --- | --- |\n| 2025 | 99亿元[E1] |"
    answer, _, _, audit, _ = run(Client(transform), answer=table)
    assert answer.startswith(table) and not audit["edits"]
    assert audit["status"] == "warn"


def test_compound_statement_is_not_replaced_along_with_a_supported_fact():
    def transform(result, request, number):
        result["items"][0]["status"] = "contradiction"
    original = "公司甲研发10亿元，同时收入99亿元[E1]。"
    answer, _, _, audit, _ = run(Client(transform), answer=original)
    assert answer.startswith(original) and not audit["edits"]


@pytest.mark.parametrize("invalid", ["missing", "duplicate", "quote", "id", "reasoning", "requirements"])
def test_invalid_model_review_cannot_pass_or_edit(invalid):
    def transform(result, request, number):
        if invalid == "missing":
            result["items"] = []
        elif invalid == "duplicate":
            result["items"] *= 2
        elif invalid == "quote":
            result["items"][0]["evidence"][0]["quote"] = "不存在的收入数据"
        elif invalid == "id":
            result["items"][0]["evidence"][0]["id"] = "E99"
        elif invalid == "reasoning":
            del result["reasoning"]
        else:
            result["requirements"] = []
    answer, _, verification, audit, calls = run(Client(transform))
    assert audit["status"] == verification["status"] == "warn"
    assert not audit["edits"] and answer.startswith(audit["draft"])
    assert "review_error:ValueError" in audit["limitations"]
    assert calls[0].error == "ValueError"


def test_valid_id_without_matching_inline_reference_is_insufficient():
    answer, _, _, audit, _ = run(Client(), answer="公司甲研发投入10亿元[E99]。")
    assert audit["status"] == "warn"
    assert audit["rounds"][0]["items"][0]["status"] == "insufficient"


@pytest.mark.parametrize("change", ["requirements", "reasoning"])
def test_task_gaps_and_investment_reasoning_cannot_pass(change):
    def transform(result, request, number):
        if change == "requirements":
            result["requirements"][0]["status"] = "missing"
        else:
            result["reasoning"] = {"status": "insufficient", "gaps": ["业务增长不能证明低估"]}
    _, _, verification, audit, _ = run(Client(transform), question="公司甲未来投资前景？")
    assert verification["status"] == "warn" and audit["status"] == "warn"
    assert audit["counter_searches"][0]["status"] == "completed"


def test_model_unavailable_and_budget_exhaustion_stay_unknown():
    _, _, verification, audit, _ = run()
    assert verification["status"] == "warn"
    assert "review_model_unavailable" in audit["limitations"]
    budget = CentralLLMBudget(Client(), max_calls=0)
    _, _, verification, audit, calls = run(budget.client("answer_reviewer"))
    assert "review_error:LLMBudgetExhausted" in audit["limitations"]
    assert calls[0].budget_exhausted and verification["status"] == "warn"


def test_final_review_role_can_use_remaining_budget():
    budget = CentralLLMBudget(Client(), max_calls=1)
    _, _, verification, audit, _ = run(budget.client("answer_reviewer"))
    assert audit["status"] == verification["status"] == "pass"
    assert budget.diagnostics()["calls_by_role"] == {"answer_reviewer": 1}


def test_statement_and_evidence_budget_cannot_claim_complete_review():
    client = Client()
    _, _, _, audit, _ = run(client, limits=ReviewLimits(statements=0))
    assert not client.requests and "statement_review_budget_exhausted" in audit["limitations"]
    _, _, _, audit, _ = run(Client(), limits=ReviewLimits(evidence_chars=1))
    assert audit["status"] == "warn" and "evidence_review_budget_exhausted" in audit["limitations"]


def test_two_counter_searches_are_subject_scoped_and_omissions_visible():
    p = plan("公司甲、公司乙和公司丙未来受益吗？", ["公司甲", "公司乙", "公司丙"])
    tools = Tools()
    _, _, _, audit, _ = review_research_answer(question=p.question, plan=p, answer="公司甲未来受益[E1]。",
        evidence_cards=[card()], raw_cards=[], verification={"status": "pass"}, tools=tools, client=None)
    assert len(tools.queries) == 2
    assert [q[1].companies for q in tools.queries] == [["公司甲"], ["公司乙"]]
    assert "counter_search_company_budget_exhausted" in audit["limitations"]


def test_counter_evidence_is_included_with_provenance():
    hit = RagHit(chunk_id="c1", report_id="r1", source_title="风险报告", source_tier="1",
        source_type="annual_report", page="9", section="风险", content_type="text", table_id="",
        company="公司甲", text="公司甲存在需求不及预期风险。", snippet="公司甲存在需求不及预期风险。", score=1.0)
    _, _, _, audit, _ = run(Client(), question="公司甲未来投资前景？", tools=Tools([hit]))
    assert audit["counter_searches"][0]["hits"] == 1
    assert any(row["source"] == "风险报告" for row in audit["evidence"])


def test_counter_search_failure_is_visible_and_does_not_imply_no_risk():
    answer, _, verification, audit, _ = run(Client(), question="公司甲未来投资前景？", tools=Tools(error="failed"))
    assert audit["counter_searches"][0]["status"] == "failed"
    assert "counter_search_incomplete" in audit["limitations"]
    assert verification["status"] == "warn" and BOUNDARY in answer


def test_deadline_prevents_dispatch_and_late_result_cannot_pass():
    tools = Tools()
    _, _, _, audit, _ = run(Client(), tools=tools, question="公司甲未来投资前景？", limits=ReviewLimits(seconds=0))
    assert not tools.queries and audit["counter_searches"][0]["status"] == "deadline_exceeded"
    ticks = iter([0, 0, 0, 31, 31, 31, 31])
    _, _, _, audit, _ = run(Client(), question="公司甲未来投资前景？", clock=lambda: next(ticks, 31))
    assert audit["counter_searches"][0]["status"] == "deadline_exceeded"
    assert audit["status"] == "warn"


def test_second_review_can_reject_repair():
    def transform(result, request, number):
        result["items"][0]["status"] = "contradiction" if number == 1 else "insufficient"
    answer, _, verification, audit, _ = run(Client(transform), answer="公司甲研发投入99亿元[E1]。")
    assert len(audit["rounds"]) == 2
    assert audit["status"] == verification["status"] == "warn"
    assert BOUNDARY in answer


def test_review_errors_store_type_not_secret_message():
    class Broken:
        def chat_json(self, **kwargs):
            raise RuntimeError("credential=DO_NOT_STORE")
    _, _, _, audit, calls = run(Broken())
    assert "DO_NOT_STORE" not in json.dumps(audit)
    assert calls[0].error == "RuntimeError"


def test_model_cannot_substitute_or_omit_public_task_requirements():
    def transform(result, request, number):
        result["requirements"][0]["requirement"] = "任意一个容易满足的要求"
    _, _, verification, audit, _ = run(Client(transform))
    assert verification["status"] == "warn" and not audit["rounds"]


def test_raw_source_repair_promotes_a_new_citation_and_is_rechecked():
    original = card("公司甲研发投入为99亿元。")
    correct = card("公司甲研发投入为10亿元。")
    correct = replace(correct, citation_id="", source="更正公告")
    def transform(result, request, number):
        if number == 1:
            result["items"][0].update(status="contradiction", evidence=[{
                "id": request["evidence"][1]["review_id"], "quote": correct.evidence}])
        else:
            result["items"][0]["evidence"] = [{"id": "E2", "quote": correct.evidence}]
    p = plan()
    answer, cards, verification, audit, _ = review_research_answer(
        question=p.question, plan=p, answer="公司甲研发投入为99亿元[E1]。",
        evidence_cards=[original], raw_cards=[correct], verification={"status": "pass"},
        tools=Tools(), client=Client(transform))
    assert "10亿元" in answer and "[E2]" in answer
    assert cards[-1].source == "更正公告" and cards[-1].citation_id == "E2"
    assert original.citation_id == "E1" and correct.citation_id == ""
    assert audit["status"] == verification["status"] == "pass"


def test_counter_search_really_sets_source_top_k_and_single_company_filter():
    from aika.agent_tools import AgentTools
    from aika.qa_engine import QAEngine
    seen = []
    class Index:
        def search(self, question, *, top_k, filters):
            seen.append((top_k, filters))
            return []
    engine = QAEngine(rag_index=Index(), llm_client=None)
    p = replace(plan("公司甲和公司乙未来投资前景？", ["公司甲", "公司乙"]), answer_type="company_compare")
    tools = AgentTools(engine, errors=[], llm_options={}, llm_client=None)
    review_research_answer(question=p.question, plan=p, answer="公司甲研发10亿元[E1]。",
        evidence_cards=[card()], raw_cards=[], verification={"status": "pass"}, tools=tools, client=None)
    assert seen == [(5, {"company": "公司甲"}), (5, {"company": "公司乙"})]


def test_standard_investment_disclaimer_does_not_trigger_counter_search():
    tools = Tools()
    _, _, _, audit, _ = run(Client(), tools=tools,
        answer="公司甲研发投入10亿元[E1]。\n以上事实不构成投资建议。")
    assert not audit["investment"] and not tools.queries


@pytest.mark.parametrize("source", [replace(card(), company="公司乙"),
                                    card("公司甲2024年研发投入10亿元。")])
def test_wrong_company_or_year_source_cannot_repair_a_statement(source):
    def transform(result, request, number):
        result["items"][0]["status"] = "contradiction"
    answer, _, verification, audit, _ = run(Client(transform), cards=[source],
                                            answer="公司甲2025年研发投入99亿元[E1]。")
    assert not audit["edits"] and "99亿元" in answer
    assert verification["status"] == "warn"


def test_new_review_is_in_stream_result_and_matches_visible_final(monkeypatch):
    from aika.qa_engine import QAEngine
    from tests.test_centralized_multi_agent import SingleRagIndex
    engine = QAEngine(rag_index=SingleRagIndex(), llm_client=None)
    events = list(engine.answer_question_stream("浪潮信息有哪些AI服务器产品？", thinking_enabled=False))
    final = next(e["result"] for e in events if e["type"] == "final")
    audit = final["diagnostics"]["research_review"]
    assert audit["status"] == "warn" and "review_model_unavailable" in audit["limitations"]
    assert audit["draft"] and audit["final"] == final["answer"]
    assert "".join(e.get("content", "") for e in events if e["type"] == "answer_delta") == final["answer"]


def test_disabled_final_check_preserves_experiment_path():
    from aika.langgraph_runner import LangGraphAgentRunner
    from aika.qa_engine import QAEngine
    from tests.test_centralized_multi_agent import SingleRagIndex
    result = LangGraphAgentRunner(QAEngine(rag_index=SingleRagIndex(), llm_client=None),
                                  verify_final_answer=False).run("浪潮信息有哪些AI服务器产品？")
    assert "research_review" not in result["diagnostics"]
    assert result["verification"]["status"] == "skipped"


def test_deleted_source_removes_review_draft_edits_quotes_and_rule_snapshots(monkeypatch):
    from aika.api import redact_deleted_sources
    from contextlib import contextmanager
    document = "a" * 32
    class Connection:
        def execute(self, *args):
            return SimpleNamespace(fetchall=lambda: [{"document_id": document}])
    @contextmanager
    def connection():
        yield Connection()
    service = SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection)))
    monkeypatch.setattr("aika.api.knowledge_base", lambda: service)
    review = {"schema_version": "research_review_v1", "draft": "private draft", "final": "private final",
              "rounds": [{"quote": "private quote"}], "edits": [{"before": "private old"}],
              "evidence": [{"semantic_ref_id": f"knowledge:{document}:c1", "evidence": "private source"}],
              "initial_verification": {"raw_text": "private check"}}
    conversation = {"turns": [{"answer": "answer", "result": {"answer": "answer", "diagnostics": {"research_review": review}}, "events": []}]}
    result = redact_deleted_sources(conversation)
    assert "private" not in json.dumps(result)
    assert result["turns"][0]["result"]["diagnostics"]["research_review"]["source_deleted"]
    assert conversation["turns"][0]["result"]["diagnostics"]["research_review"] == review
