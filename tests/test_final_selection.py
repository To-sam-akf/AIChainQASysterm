"""p4 adversarial selection/packing and p5 independent coverage, offline only."""
from dataclasses import replace
import json

import pytest

from aika.agents.planner import TaskPlanner
from aika.agents.verification import verify_answer_support
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.research_context import ContextBudget, evidence_uid, pack_final_request
from aika.research_plan import requested_cells, supports_cell
from aika.research_publication import answer_cell_coverage, claims_safe, decide_publication
from aika.research_selection import select_final_evidence
from aika.qa_generation import build_generation_request


def fixture(companies=("A公司", "B公司", "C公司")):
    plan = QuestionPlan(question="比较" + "、".join(companies) + "的业务、产业链位置与风险。",
                        answer_type="company_compare", companies=list(companies), needs_comparison=True, needs_risk=True)
    cells = requested_cells(plan, TaskPlanner().plan(plan.question, plan))
    return plan, cells


def card(company, text, name, score=0):
    return EvidenceCard("E" + name if name.isdigit() else "", "rag", "原文", company=company,
                        source="年度报告", evidence=text, score=score, candidate_ids=[name], chunk_id=name)


def supported(cards, cells, plan):
    return {c.key for c in cells if any(supports_cell(item, c, plan, None) for item in cards)}


def test_multi_cell_evidence_repairs_three_company_omission_without_model():
    plan, cells = fixture()
    pool = [card(c, f"{c}主营业务为服务器，位于产业链整机环节，面临需求波动风险。", str(i))
            for i, c in enumerate(plan.companies, 1)]
    result = select_final_evidence(pool, pool[:1], cells, plan, None, 3)
    assert supported(result.cards, cells, plan) == {c.key for c in cells}
    assert not result.gaps and len(result.cards) == 3
    assert result.trace


def test_more_than_six_necessary_cards_is_an_observed_card_gap():
    plan, cells = fixture()
    pool = []
    for company in plan.companies:
        for text in ("主营业务为服务器。", "位于产业链整机环节。", "面临需求波动风险。"):
            pool.append(card(company, company + text, str(len(pool) + 1)))
    result = select_final_evidence(pool, pool[:6], cells, plan, None, 6)
    assert len(result.cards) == 6
    assert len(result.gaps) == 3
    assert {g["code"] for g in result.gaps} == {"card_budget_exceeded"}
    assert all(g["constraint"] == {"resource": "cards", "attempted": 7, "limit": 6} for g in result.gaps)
    assert not result.diagnostics["search_exhausted"]


def test_adding_c_cannot_remove_a_sole_dimension():
    plan, cells = fixture(("A公司", "C公司"))
    a = card("A公司", "A公司主营业务为服务器，位于产业链整机环节，面临需求波动风险。", "1")
    c = card("C公司", "C公司主营业务为服务器。", "2", 100)
    result = select_final_evidence([a, c], [a], cells, plan, None, 1)
    assert result.cards == [a]
    assert supported(result.cards, cells, plan) >= supported([a], cells, plan)


def test_combination_search_preserves_cells_added_by_greedy():
    plan, cells = fixture()
    cells = [c for c in cells if c.dimension == "business"]
    a, b, c = [card(name, name + "主营业务为服务器。", str(i), 10 if i == 2 else 0)
               for i, name in enumerate(plan.companies, 1)]
    result = select_final_evidence([c, a, b], [a], cells, plan, None, 2)
    assert {item.company for item in result.cards} == {"A公司", "B公司"}


def test_multi_card_atomic_replacement_can_repair_a_greedy_trap():
    plan, cells = fixture(("A公司", "B公司"))
    a = card("A公司", "A公司主营业务为服务器。", "1", 10)
    b = card("A公司", "A公司位于产业链整机环节。", "2", 10)
    ab = card("A公司", "A公司主营业务为服务器，位于产业链整机环节，面临波动风险。", "3")
    bc = card("B公司", "B公司主营业务为服务器，位于产业链整机环节，面临波动风险。", "4")
    result = select_final_evidence([a, b, ab, bc], [a, b], cells, plan, None, 2)
    assert {item.chunk_id for item in result.cards} == {"3", "4"}
    assert not result.gaps


def test_equal_gain_equal_score_uses_stable_source_identity():
    plan, cells = fixture(("A公司",))
    x = card("A公司", "A公司主营业务为服务器。", "1")
    y = replace(x, chunk_id="other", candidate_ids=["alias-other"])
    cells = [c for c in cells if c.dimension == "business"]
    one = select_final_evidence([x, y], [], cells, plan, None, 1)
    two = select_final_evidence([y, x], [], cells, plan, None, 1)
    assert evidence_uid(one.cards[0].to_dict()) == evidence_uid(two.cards[0].to_dict())


def test_uid_aliases_do_not_consume_extra_slots():
    plan, cells = fixture(("A公司",))
    x = card("A公司", "A公司主营业务为服务器。", "1")
    alias = replace(x, candidate_ids=["alias"])
    result = select_final_evidence([alias, x], [x, alias], cells, plan, None, 6)
    assert len(result.cards) == 1


def test_token_shortage_is_distinct_from_card_capacity():
    plan, cells = fixture(("A公司", "B公司"))
    cells = [c for c in cells if c.dimension == "business"]
    pool = [card(c, c + "主营业务为服务器。", str(i)) for i, c in enumerate(plan.companies, 1)]
    def measure(items):
        return {"count": 10 + 50 * len(items), "available": 80, "count_kind": "exact"}
    result = select_final_evidence(pool, pool, cells, plan, None, 6, measure=measure)
    assert len(result.cards) == 1
    assert len(result.gaps) == 1 and result.gaps[0]["code"] == "context_budget_exceeded"
    assert result.gaps[0]["constraint"]["attempted"] == 110


def test_search_exhaustion_is_never_a_capacity_proof():
    plan, cells = fixture(("A公司", "B公司"))
    pool = [card(c, c + "主营业务为服务器。", str(i)) for i, c in enumerate(plan.companies, 1)]
    result = select_final_evidence(pool, pool[:1], cells, plan, None, 1, max_states=0)
    supported_gaps = [g for g in result.gaps if g["candidate_ids"]]
    assert result.diagnostics["search_exhausted"]
    assert {g["code"] for g in supported_gaps} == {"selection_omitted"}
    assert all(g["constraint"] is None for g in supported_gaps)


def packing_fixture():
    plan, cells = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器。" + " 原文重复说明。" * 100, "1")
    uid = evidence_uid(item.to_dict())
    records = {uid: {"original": item.to_dict(), "summaries": {}}}
    kwargs = build_generation_request(plan.question, plan.question, [], plan, [], [item], {})
    return plan, cells, item, uid, records, kwargs


def test_pack_measures_entire_actual_request_and_deduplicates_inline():
    plan, cells, item, uid, records, kwargs = packing_fixture()
    request, diagnostics = pack_final_request(kwargs, records=records, representations={}, artifacts=[],
        cells=cells, plan=plan, cutoff=None, budget=ContextBudget(100_000, 1, 1, 1), count=len, goal=plan.question)
    encoded = json.dumps({"args": [], "kwargs": request}, ensure_ascii=False, sort_keys=True)
    assert diagnostics["count"] == len(encoded)
    prompt = json.loads(request["user_prompt"][request["user_prompt"].index("{"):])
    assert prompt["evidence_cards"][0]["evidence"] == item.evidence
    assert prompt["research_context"]["artifacts"] == []
    assert "公司未披露" in prompt["coverage_limitations"][0]["reason"]


def test_pack_reuses_only_existing_supported_summary():
    plan, cells, item, uid, records, kwargs = packing_fixture()
    summary = {"artifact_id": "summary-1", "type": "note", "content": {
        "status": "verified", "evidence_refs": [uid], "statement": "A公司主营业务为服务器。",
        "validation": {"errors": [], "semantic": {"status": "pass"}}}}
    records[uid]["summaries"]["summary-1"] = summary
    request, diagnostics = pack_final_request(kwargs, records=records, representations={uid: "summary-1"},
        artifacts=[], cells=cells, plan=plan, cutoff=None, budget=ContextBudget(100_000, 1, 1, 1), count=len, goal=plan.question)
    payload = json.loads(request["user_prompt"][request["user_prompt"].index("{"):])
    assert "evidence" not in payload["evidence_cards"][0]
    assert payload["research_context"]["artifacts"] == [summary]
    assert "use_existing_verified_summary" in diagnostics["reductions"]
    summary["content"]["statement"] = "A公司是一家企业。"
    with pytest.raises(ValueError, match="loses"):
        pack_final_request(kwargs, records=records, representations={uid: "summary-1"}, artifacts=[],
            cells=cells, plan=plan, cutoff=None, budget=ContextBudget(100_000, 1, 1, 1), count=len, goal=plan.question)


@pytest.mark.parametrize("answer", ["A公司主营业务 [E1]。", "A公司风险 [E1]。", "A公司 [E1]。",
    "### A公司业务与风险\n尚未完成。", "回答边界：以下提供原始证据摘录，不能替代完整作答。\nA公司主营业务为服务器 [E1]。"])
def test_dimension_labels_headers_and_appendix_are_not_answer_coverage(answer):
    plan, cells = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器，面临波动风险，位于产业链整机环节。", "1")
    assert not answer_cell_coverage(answer, cells, plan, [item], None)["answered_cell_keys"]


def test_answer_coverage_is_independent_and_handles_comparison_tables():
    plan, cells = fixture(("A公司", "B公司"))
    pool = [card(c, c + "主营业务为服务器，位于产业链整机环节，面临需求波动风险。", str(i))
            for i, c in enumerate(plan.companies, 1)]
    answer = "| 公司 | 主营业务 | 风险 |\n|---|---|---|\n| A公司 | 服务器 [E1] | 需求波动 [E1] |\n| B公司 | 服务器 [E2] | 当前证据不足 |"
    result = answer_cell_coverage(answer, cells, plan, pool, None)
    expected = {c.key for c in cells if c.dimension == "business" or c.company == "A公司" and c.dimension == "risk"}
    assert set(result["answered_cell_keys"]) == expected


def test_coverage_only_fail_does_not_allow_an_unsupported_risk_assertion():
    plan, cells = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器。", "1")
    unsafe = "A公司主营业务为服务器 [E1]。\nA公司面临信用违约风险 [E1]。"
    assert not claims_safe(verify_answer_support(unsafe, plan, [item], [item], question=plan.question), unsafe)
    safe = "A公司主营业务为服务器 [E1]。\nA公司风险缺少可核验证据。"
    verification = verify_answer_support(safe, plan, [item], [item], question=plan.question)
    assert claims_safe(verification, safe)
    coverage = answer_cell_coverage(safe, cells, plan, [item], None)
    decision = decide_publication(answer=safe, verification=verification, required_cells=[c.key for c in cells],
        selected_cells=supported([item], cells, plan), context_cells=supported([item], cells, plan),
        answered_cells=coverage["answered_cell_keys"], gap_refs=["actual-gap"],
        items=[{"status": "completed", "gap_refs": []}])
    assert decision["publishable"] and decision["outcome"] == "partial"


@pytest.mark.parametrize("assertion", [
    "A公司面临信用违约风险 [E1]，其他风险资料不足。",
    "A公司存在信用违约风险 [E1]但资料不足。",
    "A公司存在信用违约风险 [E1]资料不足。",
    "A公司未披露任何风险 [E1]。",
    "A公司风险包括信用违约（其他资料不足） [E1]。",
    "A公司信用违约风险较大（其他资料不足） [E1]。",
])
def test_gap_clause_cannot_erase_an_unsupported_positive_assertion(assertion):
    plan, _ = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器。", "1")
    answer = "A公司主营业务为服务器 [E1]。\n" + assertion
    verification = verify_answer_support(answer, plan, [item], [item], question=plan.question)
    assert not claims_safe(verification, answer)


def test_adjacent_gap_and_appendix_do_not_erase_a_substantive_answer():
    plan, cells = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器。", "1")
    answer = "A公司主营业务为服务器 [E1]，风险资料不足。\n### 原文摘录\n以下提供原始证据摘录，不能替代完整作答。"
    coverage = answer_cell_coverage(answer, cells, plan, [item], None)
    assert set(coverage["answered_cell_keys"]) == {c.key for c in cells if c.dimension == "business"}


def test_precise_rd_prose_answer_does_not_have_to_copy_source_table_layout():
    plan = QuestionPlan(question="A公司2025年报研发费用和研发投入总额是多少？", answer_type="company_profile",
                        companies=["A公司"], needs_metrics=True)
    cells = requested_cells(plan, TaskPlanner().plan(plan.question, plan))
    item = card("A公司", "单位：万元\n|项目|2025年|\n|研发费用|100.00|", "1")
    item = replace(item, source="A公司2025年度报告", period="2025")
    cell = next(c for c in cells if c.dimension == "rd-expense")
    assert supports_cell(item, cell, plan, None)
    result = answer_cell_coverage("A公司2025年研发费用为100.00万元 [E1]。", cells, plan, [item], None)
    assert cell.key in result["answered_cell_keys"]
    result = answer_cell_coverage("A公司2025年研发费用约0.01亿元 [E1]。", cells, plan, [item], None)
    assert cell.key not in result["answered_cell_keys"]


def test_post_punctuation_citation_and_factual_shortage_preserve_answer_coverage():
    plan, cells = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器，因缺少关键芯片面临供应中断风险。", "1")
    answer = "A公司主营业务为服务器。[E1] 风险资料不足。"
    result = answer_cell_coverage(answer, cells, plan, [item], None)
    assert {c.key for c in cells if c.dimension == "business"} <= set(result["answered_cell_keys"])
    answer = "A公司因缺少关键芯片面临供应中断风险 [E1]。"
    result = answer_cell_coverage(answer, cells, plan, [item], None)
    assert {c.key for c in cells if c.dimension == "risk"} <= set(result["answered_cell_keys"])


def test_pure_risk_heading_is_a_coverage_gap_not_a_factual_assertion():
    plan, _ = fixture(("A公司",))
    item = card("A公司", "A公司主营业务为服务器。", "1")
    answer = "A公司主营业务为服务器 [E1]。\n## 风险\n资料不足。"
    verification = verify_answer_support(answer, plan, [item], [item], question=plan.question)
    assert claims_safe(verification, answer)


def test_forged_summary_validation_cannot_introduce_a_new_number():
    from aika.research_context import supported_summary
    plan = QuestionPlan(question="A公司2025年营业收入是多少？", answer_type="company_profile",
                        companies=["A公司"], needs_metrics=True)
    cells = requested_cells(plan, TaskPlanner().plan(plan.question, plan))
    item = card("A公司", "A公司2025年度营业收入100亿元。", "1")
    uid = evidence_uid(item.to_dict())
    summary = {"status": "verified", "evidence_refs": [uid], "statement": "A公司2025年度营业收入999亿元 [E1]。",
               "validation": {"errors": [], "semantic": {"status": "pass"}}}
    assert not supported_summary(summary, item.to_dict(), uid, cells, plan, None)


def test_missing_company_name_in_explicit_gap_is_not_an_unsupported_assertion():
    plan, _ = fixture(("浪潮信息", "中科曙光"))
    item = card("浪潮信息", "浪潮信息主营业务为服务器。", "1")
    safe = "浪潮信息主营业务为服务器 [E1]。\n中科曙光：当前证据不足。"
    verification = verify_answer_support(safe, plan, [item], [item], question=plan.question)
    assert "中科曙光" in verification["checks"]["unsupported_terms"]
    assert claims_safe(verification, safe)
    unsafe = "浪潮信息主营业务为服务器 [E1]。\n中科曙光主营业务为服务器 [E1]。"
    verification = verify_answer_support(unsafe, plan, [item], [item], question=plan.question)
    assert not claims_safe(verification, unsafe)
