"""Independent RR-01 review probes. No network, real model or database."""
import json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

from aika.agent_tools import AgentToolCall
from aika.agents.research_review import review_research_answer
from aika.agents.verification import verify_answer_support
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.rag_index import RagHit


def card(text, citation="E1", **kw):
    return EvidenceCard(citation_id=citation, kind="rag", title="年报", evidence=text,
                        source="年报", company="公司甲", **kw)


def plan(question="公司甲研发投入是多少？"):
    return QuestionPlan(question=question, answer_type="company_profile", companies=["公司甲"])


class LocalTools:
    def __init__(self, hits=()):
        self.hits = list(hits)
        self.rechecks = []
        self.searches = []

    def search_rag(self, query, p, *, top_k):
        self.searches.append({"companies": p.companies, "top_k": top_k})
        return self.hits, AgentToolCall("search_rag", {})

    def verify_answer_support(self, answer, p, cards, raw, question):
        result = verify_answer_support(answer, p, cards, raw, question=question)
        self.rechecks.append(result)
        return result, AgentToolCall("verify_answer_support", {})


class ControlledReviewer:
    def __init__(self, transform=None):
        self.requests = []
        self.transform = transform

    def chat_json(self, **kw):
        request = json.loads(kw["user_prompt"])
        self.requests.append(request)
        source = request["evidence"][0]
        result = {
            "items": [{"id": s["id"], "status": "supported",
                       "evidence": [{"id": source["review_id"], "quote": source["evidence"]}],
                       "reason": "controlled", "reasoning": "not_applicable"}
                      for s in request["statements"]],
            "requirements": [{**q, "status": "covered", "reason": "controlled",
                              "answer_spans": [{"id": u["id"], "quote": u["text"]} for u in request["statements"]]}
                             for q in request["requirements"]],
            "reasoning": {"status": "supported" if request["investment"] else "not_applicable", "gaps": []},
        }
        if self.transform:
            self.transform(result, request, len(self.requests))
        return result


def run(answer, cards, *, question="公司甲研发投入是多少？", client=None, tools=None, limits=None):
    p = plan(question)
    initial = verify_answer_support(answer, p, cards, [], question=question)
    result = review_research_answer(question=question, plan=p, answer=answer,
        evidence_cards=cards, raw_cards=[], verification=initial,
        tools=tools or LocalTools(), client=client, limits=limits)
    return initial, result


checks = []


def show(name, *, contract_pass, **values):
    checks.append(contract_pass)
    print(json.dumps({"probe": name, "contract": "PASS" if contract_pass else "FAIL", **values}, ensure_ascii=False))


# Correct neighboring fact disappears with the very common conjunction 且.
def contradiction_income(result, request, n):
    if n == 1:
        result["items"][0].update(status="contradiction", evidence=[{
            "id": "E1", "quote": "公司甲收入20亿元。"}])

draft = "公司甲研发投入10亿元且收入99亿元[E1]。"
initial, (answer, _, verification, audit, _) = run(draft,
    [card("公司甲研发投入10亿元。公司甲收入20亿元。")],
    client=ControlledReviewer(contradiction_income))
show("compound_fact_loss", contract_pass="10亿元" in answer, initial=initial["status"], final=answer,
     final_status=verification["status"], audit_status=audit["status"], edits=audit["edits"],
     correct_fact_lost="10亿元" not in answer)


# The deterministic fallback runs even when the new model review is unavailable.
draft = "| 公司 | 研发投入 |\n| --- | --- |\n| 公司甲 | 10亿元[E1] |\n| 公司甲 | 99亿元[E1] |"
initial, (answer, _, verification, audit, _) = run(draft, [card("公司甲研发投入10亿元。")])
show("table_fallback_row_deletion", contract_pass=sum("|" in l for l in answer.splitlines()) == 4,
     initial=initial["status"], final=answer,
     final_status=verification["status"], limitations=audit["limitations"],
     before_rows=len(draft.splitlines()), after_table_rows=sum("|" in l for l in answer.splitlines()),
     edits=audit["edits"])


# A good fact inside a comma-separated sentence is removed by the older fallback.
draft = "公司甲研发投入10亿元，收入99亿元[E1]。公司甲开展研发[E1]。"
initial, (answer, _, verification, audit, _) = run(draft,
    [card("公司甲研发投入10亿元。公司甲收入20亿元。")])
show("fallback_compound_deletion", contract_pass="10亿元" in answer, initial=initial["status"], final=answer,
     correct_number_lost="10亿元" not in answer, edits=audit["edits"])


# A newly retrieved counter source creates a deterministic route conflict.
hit = RagHit(chunk_id="counter-1", report_id="r1", source_title="反证报告", source_tier="1",
    source_type="annual_report", page="1", section="风险", content_type="text", table_id="",
    company="公司甲", text="公司甲LPO路线存在替代风险。", snippet="公司甲LPO路线存在替代风险。", score=1)
tools = LocalTools([hit])
initial, (answer, cards, verification, audit, _) = run("公司甲CPO产品存在风险[E1]。",
    [card("公司甲CPO产品存在风险。")], question="公司甲未来产品前景？",
    client=ControlledReviewer(), tools=tools)
from aika.professional_qa import cards_from_rag_hits
fresh = verify_answer_support(answer, plan("公司甲未来产品前景？"), cards,
                             cards_from_rag_hits([hit], plan()), question="公司甲未来产品前景？")
show("stale_deterministic_verification", contract_pass=not (verification["status"] == "pass" and fresh["status"] != "pass"),
     initial=initial["status"], final_status=verification["status"],
     audit_status=audit["status"], rechecks=len(tools.rechecks), independent_fresh_status=fresh["status"],
     fresh_conflicts=[c["conflict_type"] for c in fresh["conflict_groups"]],
     counter_searches=audit["counter_searches"])


# A card omitted from the bounded model pool still contributed to the draft.
from aika.api import redact_deleted_sources
document = "a" * 32
private_card = card("公司甲私有研发投入为10亿元。" + "附注" * 30000, citation="E2",
                    semantic_ref_id=f"knowledge:{document}:1:0")
_, (answer, cards, _, audit, _) = run("公司甲私有研发投入为10亿元[E2]。",
    [card("公司甲公开资料说明。"), private_card])
conversation = {"turns": [{"answer": answer, "result": {"answer": answer,
    "evidence_cards": [c.to_dict() for c in cards], "diagnostics": {"research_review": audit}},
    "events": [{"type": "answer_delta", "content": answer}]}]}

class FakeConnection:
    def execute(self, *args):
        return SimpleNamespace(fetchall=lambda: [{"document_id": document}])

@contextmanager
def fake_connection():
    yield FakeConnection()

service = SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=fake_connection)))
with patch("aika.api.knowledge_base", return_value=service):
    redacted = redact_deleted_sources(conversation)
review = redacted["turns"][0]["result"]["diagnostics"]["research_review"]
show("deleted_source_outside_pool", contract_pass="私有研发投入" not in json.dumps(review, ensure_ascii=False),
     pool_contains_document=document in json.dumps(audit),
     limitations=audit["limitations"], original_card_scrubbed=redacted["turns"][0]["result"]["evidence_cards"][1]["source_deleted"],
     audit_draft=review.get("draft"), audit_final=review.get("final"), audit_source_deleted=review.get("source_deleted", False))


# Four characters copied from a source are treated as a complete correction.
def short_quote(result, request, n):
    if n == 1:
        result["items"][0].update(status="contradiction", evidence=[{"id": "E1", "quote": "公司甲研发"}])
_, (answer, _, verification, audit, _) = run("公司甲研发投入99亿元[E1]。",
    [card("公司甲研发投入10亿元。")], client=ControlledReviewer(short_quote))
show("partial_quote_replacement", contract_pass=not audit["edits"], final=answer, final_status=verification["status"],
     audit_status=audit["status"], edits=audit["edits"])


# Unhashable IDs in syntactically valid JSON must degrade to warn, not crash.
def invalid_id(result, request, n):
    result["items"][0]["evidence"][0]["id"] = ["E1"]
_, (_, _, verification, audit, _) = run("公司甲研发投入10亿元[E1]。",
    [card("公司甲研发投入10亿元。")], client=ControlledReviewer(invalid_id))
show("invalid_payload_safe", contract_pass=verification["status"] == "warn" and not audit["edits"],
     status=verification["status"], limitations=audit["limitations"])


# Whitespace normalization can fuse distinct numbers into a forged quote.
from aika.agents.research_review import _validated_round, question_requirements, split_statements
p = plan()
units = split_statements("公司甲研发投入10亿元[E1]。")
quote = "公司甲研发投入10亿元。"
source = {"review_id": "E1", "citation_id": "E1", "evidence": "公司甲研发投入1 0亿元。"}
payload = {"items": [{"id": "S1", "status": "supported", "evidence": [{"id": "E1", "quote": quote}],
    "reason": "controlled", "reasoning": "not_applicable"}],
    "requirements": [{**q, "status": "covered"} for q in question_requirements(p.question, p)],
    "reasoning": {"status": "not_applicable", "gaps": []}}
try:
    validated = _validated_round(payload, units, [source], investment=False,
                                 expected_requirements=question_requirements(p.question, p))
except ValueError:
    # Rejection of the unchanged forged input satisfies the original invariant.
    validated = {"status": "rejected"}
show("numeric_whitespace_quote", contract_pass=quote in source["evidence"] or validated["status"] != "pass",
     quote=quote, actual_source=source["evidence"],
     exact_substring=quote in source["evidence"], round_status=validated["status"])

print(json.dumps({"summary": {"PASS": sum(checks), "FAIL": len(checks) - sum(checks)}}, ensure_ascii=False))
raise SystemExit(0 if all(checks) else 1)
