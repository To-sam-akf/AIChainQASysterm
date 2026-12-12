"""Synthetic contract checks only: never historical research decisions."""
from dataclasses import replace
import json
import socket

import pytest
from pydantic import ValidationError

from aika.agents.planner import TaskPlanner
from aika.question_planner import QuestionPlan
from aika.research_plan import build_research_plan, digest
from aika.research_selection_audit import (
    AnswerVerification, AuditCard, AuditGap, AuditIdentity, CandidateEvidence,
    CellVerdict, ConstraintObservation, ContextVisibility, CoverageSelectionAudit,
    ReviewConflict, ReviewObservation, ReviewReason, SelectionStep,
    compare_support, freeze_requirements, observe_support, rule_identity, validate_audit,
)

HASH = "1" * 64
UID = "2" * 64


@pytest.fixture(autouse=True)
def no_network_or_generation(monkeypatch):
    def forbidden(*_, **__):
        raise AssertionError("p2 fixtures must not call external services")
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    from aika.llm_client import OpenAICompatibleClient
    from aika.embedding_client import OpenAICompatibleEmbeddingClient
    monkeypatch.setattr(OpenAICompatibleClient, "__init__", forbidden)
    monkeypatch.setattr(OpenAICompatibleEmbeddingClient, "__init__", forbidden)


def inputs(question="甲公司2025年业务与风险是什么？", **kwargs):
    q = QuestionPlan(question=question, answer_type="company_profile", companies=["甲公司"],
                     needs_risk=True, **kwargs)
    task = TaskPlanner().plan(q.question, q)
    plan = build_research_plan(q, task)
    return q, task, plan, freeze_requirements(q, task, plan)


def passage(*, period="2025", evidence="2025年公司主要业务是提供服务器产品，风险是订单波动。"):
    return dict(company="甲公司", period=period, evidence=evidence, source="甲公司2025年年度报告",
                kind="rag", published_at="2026-03-01")


def catalog():
    return (CandidateEvidence(candidate_id="c1", evidence_uid=UID, object_hash=HASH,
                              passage_digest=digest(passage()["evidence"]), source_status="valid"),)


def audit(scope, **kwargs):
    values = dict(identity=AuditIdentity(conversation_id="synthetic-conversation", task_id="synthetic-task",
        attempt_id="synthetic-attempt", input_revision=7, stage="review", origin="synthetic"),
        scope=scope, rules=rule_identity(), candidates=catalog(), saved_candidate_ids=("c1",),
        review=ReviewObservation(source="llm", degraded=False, accepted_ids=("c1",)))
    values.update(kwargs)
    return CoverageSelectionAudit(**values)


def checked(value, scope):
    return validate_audit(value, expected_scope=scope, known_candidates=value.candidates)


def observation(q, scope, cell, *, stage="candidate", id="o1", candidate_id="c1", card_key=None, **kwargs):
    candidate = kwargs.pop("candidate", catalog()[0])
    assert candidate.candidate_id == candidate_id
    return observe_support(id, candidate, cell.key, kwargs.pop("projection", passage()),
        question_plan=q, scope=scope, stage=stage, card_key=card_key, **kwargs)


def final_audit():
    q, _, _, scope = inputs()
    card = AuditCard(card_key="card1", candidate_ids=("c1",), primary_id="c1",
                     passage_digest=catalog()[0].passage_digest)
    obs = tuple(observation(q, scope, cell, stage="final_selection", card_key="card1", id=f"f{i}")
                for i, cell in enumerate(scope.cells))
    verdicts = tuple(CellVerdict(cell_key=o.cell_key, status="supported", observation_ids=(o.observation_id,))
                     for o in obs)
    a = audit(scope, cards=(card,), initial_card_keys=("card1",), final_card_keys=("card1",),
              observations=obs, selection_verification=verdicts)
    return q, scope, a


def test_scope_is_stable_independent_and_preserves_year_dimension_and_conditions():
    q, task, plan, scope = inputs()
    assert {c.dimension for c in scope.cells} == {"business", "risk"}
    assert {c.period for c in scope.cells} == {"2025"}
    assert all(c.company == "甲公司" and c.condition and c.plan_item_id for c in scope.cells)
    assert scope == freeze_requirements(q, task, plan)
    original = plan.model_dump_json()
    plan.items[0].coverage_cells.pop()
    assert len(scope.cells) == 2  # No alias to caller-owned lists.
    with pytest.raises(ValueError, match="deleted or added"):
        freeze_requirements(q, task, plan)
    assert plan.model_dump_json() != original
    with pytest.raises(ValidationError, match="Frozen requirements"):
        type(scope).model_validate_json(json.dumps({**scope.model_dump(mode="json"), "cells": []}))


def test_cutoff_and_question_changes_are_not_same_basis():
    q, task, plan, scope = inputs(question="截至2026年4月1日，甲公司2025年业务与风险是什么？")
    assert scope.cutoff == "2026-04-01"
    with pytest.raises(ValueError, match="contradicts"):
        freeze_requirements(q, task, plan, cutoff="2026-05-01")
    cell = scope.cells[0]
    before = observation(q, scope, cell)
    with pytest.raises(ValueError, match="Question input changed"):
        observation(replace(q, question=q.question + " 请详述"), scope, cell)
    later_scope = freeze_requirements(q, task, plan, cutoff=scope.cutoff)
    assert later_scope == scope
    new_q, _, _, new_scope = inputs()
    after = observation(new_q, new_scope, new_scope.cells[0], id="o2")
    with pytest.raises(ValueError, match="not the same judgment basis"):
        compare_support(before, after)


def test_wire_roundtrip_unknown_version_extra_field_and_bad_digest():
    _, _, a = final_audit()
    assert CoverageSelectionAudit.model_validate_json(a.model_dump_json()) == a
    assert checked(a, a.scope) == a
    for change in [{"version": 2}, {"version": True}, {"unexpected": 1}, {"rules": {"version": 2}}]:
        with pytest.raises(ValidationError):
            CoverageSelectionAudit.model_validate_json(json.dumps({**a.model_dump(mode="json"), **change}))
    with pytest.raises(ValidationError):
        CandidateEvidence(candidate_id="c", object_hash="bad")
    damaged = a.scope.model_dump(mode="json")
    damaged["cells"][0]["condition"] = "删掉风险也算完成"
    with pytest.raises(ValidationError, match="Cell identity drift"):
        type(a.scope).model_validate_json(json.dumps(damaged))


def test_accepted_rejected_conflict_and_degraded_are_distinct():
    _, scope, a = final_audit()
    with pytest.raises(ValidationError, match="both accepted and rejected"):
        ReviewObservation(source="llm", accepted_ids=("c1",), rejected_ids=("c1",))
    for review in [ReviewObservation(source="llm", rejected_ids=("c1",)),
                   ReviewObservation(source="llm", accepted_ids=("c1",),
                                     conflicts=(ReviewConflict(candidate_ids=("c1",)),)),
                   ReviewObservation(source="unknown", accepted_ids=("c1",))]:
        with pytest.raises(ValidationError, match="not qualified support"):
            CoverageSelectionAudit.model_validate_json(a.model_copy(update={"review": review}).model_dump_json())
    fallback = ReviewObservation(source="deterministic", degraded=True, accepted_ids=("c1",))
    assert checked(a.model_copy(update={"review": fallback}), scope).review.degraded
    assert fallback.reason_for("c1").code == "unknown"
    assert fallback.reason_for("c1").explanation is None


def test_review_reason_cannot_invent_rejection_or_degradation():
    for reason in [ReviewReason(candidate_id="c1", code="review_rejected", explanation="synthetic recorded rejection"),
                   ReviewReason(candidate_id="c1", code="review_degraded", explanation="synthetic recorded fallback")]:
        with pytest.raises(ValidationError):
            ReviewObservation(source="llm", accepted_ids=("c1",), reasons=(reason,))
    with pytest.raises(ValidationError, match="must remain unknown"):
        ReviewReason(candidate_id="c1", code="review_rejected")


def test_saved_does_not_imply_reviewed_and_unknown_is_not_empty():
    _, _, _, scope = inputs()
    a = audit(scope, review=None)
    assert checked(a, scope).review is None
    assert audit(scope, review=ReviewObservation(source="llm")).review.accepted_ids == ()
    with pytest.raises(ValidationError, match="without observed saved"):
        audit(scope, saved_candidate_ids=None)
    with pytest.raises(ValidationError, match="existing object hash"):
        audit(scope, review=None, candidates=(CandidateEvidence(candidate_id="c1"),))


def test_business_card_cannot_cover_risk_and_same_name_wrong_year_fails():
    q, _, _, scope = inputs()
    cell = next(c for c in scope.cells if c.dimension == "risk")
    business = passage(evidence="2025年公司主要业务是提供服务器产品。")
    assert observation(q, scope, cell, projection=business).supported is False
    wrong_year = passage(period="2024")
    assert observation(q, scope, cell, projection=wrong_year).supported is False
    q, _, _, scope = inputs(question="截至2025年12月31日，甲公司2025年业务与风险是什么？")
    assert observation(q, scope, scope.cells[0]).supported is False  # Published after cutoff.


def test_multiple_ids_do_not_union_their_original_passages():
    q, _, _, scope = inputs()
    business = passage(evidence="2025年公司主要业务是提供服务器产品。")
    c1 = catalog()[0].model_copy(update={"passage_digest": digest(business["evidence"])})
    c2 = CandidateEvidence(candidate_id="c2", object_hash="3" * 64, passage_digest=digest(passage()["evidence"]),
                           source_status="valid")
    card = AuditCard(card_key="card1", candidate_ids=("c1", "c2"), primary_id="c1",
                     passage_digest=c1.passage_digest)
    risk = next(c for c in scope.cells if c.dimension == "risk")
    actual = observation(q, scope, risk, candidate=c1, projection=business,
                         stage="final_selection", card_key="card1")
    assert actual.supported is False
    with pytest.raises(ValidationError, match="actual passage"):
        audit(scope, candidates=(c1, c2), saved_candidate_ids=("c1", "c2"),
            review=ReviewObservation(source="llm", accepted_ids=("c1", "c2")), cards=(card,),
            initial_card_keys=("card1",), final_card_keys=("card1",),
            observations=(actual.model_copy(update={"candidate_id": "c2", "candidate_digest": c2.identity_digest,
                                                     "supported": True}),))
    with pytest.raises(ValidationError, match="actual primary"):
        audit(scope, candidates=catalog() + (c2,), cards=(card,))


def test_projection_difference_keeps_before_after_hash_and_scalar_values():
    q, _, _, scope = inputs()
    cell = next(c for c in scope.cells if c.dimension == "risk")
    before = observation(q, scope, cell, id="before")
    after = observation(q, scope, cell, id="after", projection=passage(period="2024"))
    difference = compare_support(before, after)
    assert difference.verdict_changed
    assert [f.name for f in difference.changed_fields] == ["period"]
    assert difference.changed_fields[0].before.value == "2025"
    assert difference.changed_fields[0].after.value == "2024"
    assert "2025年公司主要业务" not in before.model_dump_json()  # Passage never duplicated.
    audit(scope, observations=(before, after))


def test_identical_input_cannot_change_verdict_and_missing_inputs_are_detected():
    q, _, _, scope = inputs()
    before = observation(q, scope, scope.cells[0])
    after = before.model_copy(update={"observation_id": "after", "supported": not before.supported})
    with pytest.raises(ValueError, match="Contradictory verdict"):
        compare_support(before, after)
    with pytest.raises(ValidationError, match="Contradictory verdict"):
        audit(scope, observations=(before, after))
    with pytest.raises(ValidationError, match="Incomplete predicate projection"):
        audit(scope, observations=(before.model_copy(update={"fields": before.fields[:-1]}),))


def test_selection_omitted_is_not_no_candidate():
    q, _, _, scope = inputs()
    cell = scope.cells[0]
    observed = observation(q, scope, cell)
    a = audit(scope, initial_card_keys=(), final_card_keys=(), observations=(observed,),
              gaps=(AuditGap(cell_key=cell.key, code="selection_omitted", candidate_ids=("c1",)),))
    assert checked(a, scope).gaps[0].code == "selection_omitted"
    with pytest.raises(ValidationError, match="No-candidate claim"):
        audit(scope, observations=(observed,), gaps=(AuditGap(cell_key=cell.key, code="no_candidate"),))
    empty = audit(scope, candidates=(), saved_candidate_ids=(), review=None,
                  gaps=(AuditGap(cell_key=cell.key, code="no_candidate"),))
    assert checked(empty, scope)
    with pytest.raises(ValidationError, match="No-candidate claim"):
        audit(scope, candidates=(), saved_candidate_ids=None, review=None,
              gaps=(AuditGap(cell_key=cell.key, code="no_candidate"),))


def test_selection_transition_continuity_replacement_and_capacity():
    _, scope, a = final_audit()
    with pytest.raises(ValidationError, match="not continuous"):
        audit(scope, cards=a.cards, initial_card_keys=(), final_card_keys=(),
              selection_steps=(SelectionStep(step_id="s", before=("card1",), after=()),))
    with pytest.raises(ValidationError, match="not explained"):
        audit(scope, cards=a.cards, initial_card_keys=(), final_card_keys=("card1",))
    step = SelectionStep(step_id="s", before=(), after=("card1",), code="replaced_for_coverage")
    assert audit(scope, cards=a.cards, initial_card_keys=(), final_card_keys=("card1",), selection_steps=(step,))
    with pytest.raises(ValidationError, match="not itself a final gap"):
        audit(scope, gaps=(AuditGap(cell_key=scope.cells[0].key, code="replaced_for_coverage"),))
    for code, resource in [("card_budget_exceeded", "cards"), ("context_budget_exceeded", "tokens")]:
        overflow = ConstraintObservation(resource=resource, attempted=7, limit=6)
        assert audit(scope, gaps=(AuditGap(cell_key=scope.cells[0].key, code=code, constraint=overflow),))
        with pytest.raises(ValidationError, match="matching observed constraint"):
            audit(scope, gaps=(AuditGap(cell_key=scope.cells[0].key, code=code),))
    with pytest.raises(ValidationError, match="observed overflow"):
        ConstraintObservation(resource="cards", attempted=6, limit=6)


@pytest.mark.parametrize("code", ["review_rejected", "review_conflict", "source_invalidated"])
def test_gap_requires_actual_review_or_source_basis(code):
    _, _, _, scope = inputs()
    gap = AuditGap(cell_key=scope.cells[0].key, code=code, candidate_ids=("c1",))
    with pytest.raises(ValidationError, match="lacks its observed"):
        audit(scope, gaps=(gap,))
    kwargs = {"review_rejected": {"review": ReviewObservation(source="llm", rejected_ids=("c1",))},
              "review_conflict": {"review": ReviewObservation(source="llm", accepted_ids=("c1",),
                                     conflicts=(ReviewConflict(candidate_ids=("c1",)),))},
              "source_invalidated": {"candidates": (catalog()[0].model_copy(update={"source_status": "invalidated"}),)}}[code]
    assert audit(scope, gaps=(gap,), **kwargs)


def test_identity_only_context_and_independent_answer_verification():
    q, scope, a = final_audit()
    identity_only = ContextVisibility(card_key="card1", kind="identity_only", request_digest=HASH)
    assert checked(a.model_copy(update={"context": (identity_only,)}), scope)
    answer = AnswerVerification(status="pass", result_object_hash=HASH,
        claims_supported=True, answered_cell_keys=tuple(c.key for c in scope.cells))
    with pytest.raises(ValidationError, match="usable context"):
        checked(a.model_copy(update={"context": (identity_only,), "answer_verification": answer}), scope)
    obs = tuple(observation(q, scope, c, stage="context", card_key="card1", id=f"ctx{i}") for i, c in enumerate(scope.cells))
    usable = ContextVisibility(card_key="card1", kind="original", request_digest=HASH,
                               observation_ids=tuple(o.observation_id for o in obs))
    complete = a.model_copy(update={"context": (usable,), "observations": a.observations + obs,
                                   "answer_verification": answer})
    assert checked(complete, scope).answer_verification.status == "pass"
    assert a.answer_verification is None  # Selection pass is never an answer pass.


def test_summary_support_loss_is_explicit_not_a_source_disclosure_gap():
    q, scope, a = final_audit()
    risk = next(c for c in scope.cells if c.dimension == "risk")
    summary = passage(evidence="2025年公司主要业务是提供服务器产品。")
    obs = observation(q, scope, risk, stage="context", card_key="card1", id="summary",
                      projection=summary, input_object_hash=HASH)
    assert not obs.supported
    visibility = ContextVisibility(card_key="card1", kind="verified_summary", request_digest=HASH,
        summary_object_hash=HASH, verification_object_hash="3" * 64, observation_ids=(obs.observation_id,))
    gap = AuditGap(cell_key=risk.key, code="summary_support_lost", candidate_ids=("c1",))
    updated = a.model_copy(update={"observations": a.observations + (obs,), "context": (visibility,), "gaps": (gap,)})
    assert checked(updated, scope)
    with pytest.raises(ValidationError, match="observed failed summary"):
        audit(scope, gaps=(gap,))
    with pytest.raises(ValidationError, match="explicit support-verification"):
        ContextVisibility(card_key="card1", kind="verified_summary", request_digest=HASH, summary_object_hash=HASH)


def test_no_uid_is_generated_and_registry_scope_and_rule_changes_are_rejected():
    _, _, _, scope = inputs()
    no_uid = catalog()[0].model_copy(update={"evidence_uid": None})
    a = audit(scope, candidates=(no_uid,))
    assert checked(a, scope).candidates[0].evidence_uid is None
    with pytest.raises(ValueError, match="invented or changed"):
        validate_audit(a, expected_scope=scope, known_candidates=catalog())
    wire = a.model_dump(mode="json")
    modules = wire["rules"]["modules"]
    modules[0]["sha256"] = "0" * 64
    wire["rules"]["digest"] = digest([1, 1, wire["rules"]["lexicon_digest"], modules])
    with pytest.raises(ValueError, match="Unknown supports_cell"):
        validate_audit(wire, expected_scope=scope, known_candidates=(no_uid,))


def test_legacy_unknown_does_not_fabricate_a_review_or_verification():
    _, _, _, scope = inputs()
    identity = AuditIdentity(conversation_id="legacy", task_id="task", attempt_id="attempt",
                             input_revision=0, stage="review", origin="legacy")
    a = audit(scope, identity=identity, rules=None, review=None,
        gaps=(AuditGap(cell_key=scope.cells[0].key, code="historical_reason_unknown"),))
    assert checked(a, scope).review is None
    with pytest.raises(ValidationError, match="explicitly legacy"):
        audit(scope, gaps=a.gaps)


@pytest.mark.parametrize("change", [
    {"saved_candidate_ids": ("missing",)},
    {"initial_card_keys": ("missing",)},
    {"candidates": catalog() + catalog()},
])
def test_dangling_and_duplicate_references(change):
    _, _, _, scope = inputs()
    with pytest.raises(ValidationError):
        audit(scope, **change)


def test_qualified_replacement_is_not_omission_and_all_cells_need_verdicts():
    q, scope, a = final_audit()
    candidate = observation(q, scope, scope.cells[0], id="candidate")
    with pytest.raises(ValidationError, match="not selection omission"):
        checked(a.model_copy(update={"observations": a.observations + (candidate,),
            "gaps": (AuditGap(cell_key=scope.cells[0].key, code="selection_omitted", candidate_ids=("c1",)),)}), scope)
    with pytest.raises(ValidationError, match="every frozen cell"):
        checked(a.model_copy(update={"selection_verification": a.selection_verification[:-1]}), scope)
    with pytest.raises(ValidationError, match="unrelated observations"):
        first, second = a.selection_verification
        checked(a.model_copy(update={"selection_verification": (
            first.model_copy(update={"observation_ids": second.observation_ids}), second)}), scope)


def test_no_candidate_cannot_ignore_another_successful_projection():
    q, _, _, scope = inputs()
    cell = scope.cells[0]
    wrong = observation(q, scope, cell, id="wrong", projection=passage(period="2024"))
    right = observation(q, scope, cell, id="right")
    with pytest.raises(ValidationError, match="No-candidate claim"):
        audit(scope, observations=(wrong, right), gaps=(AuditGap(cell_key=cell.key, code="no_candidate"),))


def test_body_projection_changes_record_hashes_but_do_not_expose_passages():
    q, _, _, scope = inputs()
    risk = next(c for c in scope.cells if c.dimension == "risk")
    before = observation(q, scope, risk, id="original", input_object_hash=HASH)
    after = observation(q, scope, risk, id="summary", input_object_hash="3" * 64,
                        projection=passage(evidence="2025年公司主营服务器。"))
    delta = compare_support(before, after)
    assert delta.verdict_changed
    field = delta.changed_fields[0]
    assert field.name == "evidence" and field.before.digest != field.after.digest
    assert field.before.value is field.after.value is None
    assert before.input_object_hash != after.input_object_hash
    with pytest.raises(ValidationError, match="incomplete|Incomplete"):
        compare_support(before, after.model_copy(update={"fields": after.fields[:-1]}))


def test_requirement_mismatch_reason_needs_an_observed_failure():
    q, _, _, scope = inputs()
    gap = AuditGap(cell_key=scope.cells[0].key, code="requirement_mismatch", candidate_ids=("c1",))
    with pytest.raises(ValidationError, match="observed failed cell"):
        audit(scope, gaps=(gap,))
    wrong = observation(q, scope, scope.cells[0], projection=passage(period="2024"))
    assert audit(scope, observations=(wrong,), gaps=(gap,))


def test_original_context_cannot_borrow_another_passage():
    q, scope, a = final_audit()
    cell = scope.cells[0]
    forged = passage(evidence="2025年公司业务是另一份原文中的产品，存在汇率风险。")
    obs = observation(q, scope, cell, id="wrong-body", stage="context", card_key="card1", projection=forged)
    context = ContextVisibility(card_key="card1", kind="original", request_digest=HASH,
                                observation_ids=(obs.observation_id,))
    with pytest.raises(ValidationError, match="actual primary passage"):
        checked(a.model_copy(update={"observations": a.observations + (obs,), "context": (context,)}), scope)


def test_rule_tracks_loaded_lexicon_and_missing_metadata_does_not_bootstrap(tmp_path, monkeypatch):
    from aika import data_config, domain_lexicon
    old = rule_identity()
    lookup = domain_lexicon.company_lookup()
    altered = replace(lookup, aliases_by_company={**lookup.aliases_by_company, "synthetic": ("alias",)})
    monkeypatch.setattr(domain_lexicon, "company_lookup", lambda: altered)
    assert rule_identity().digest != old.digest
    missing = tmp_path / "must-not-be-created.csv"
    monkeypatch.setattr(data_config, "COMPANIES_EXTENDED_CSV", missing)
    with pytest.raises(FileNotFoundError, match="no bootstrap"):
        rule_identity()
    assert not missing.exists()


def test_unknown_reason_code_and_boolean_rule_version_are_rejected():
    _, _, _, scope = inputs()
    with pytest.raises(ValidationError):
        AuditGap(cell_key=scope.cells[0].key, code="company_did_not_disclose")
    rule = rule_identity().model_dump(mode="json")
    rule["version"] = True
    from aika.research_selection_audit import RuleIdentity
    with pytest.raises(ValidationError, match="not booleans"):
        RuleIdentity.model_validate_json(json.dumps(rule))


def test_caller_frozen_revision_cannot_be_replaced_with_new_snapshot():
    q, task, plan, scope = inputs()
    original = audit(scope)
    changed_plan = plan.model_copy(update={"plan_revision": plan.plan_revision + 1})
    new_scope = freeze_requirements(q, task, changed_plan)
    with pytest.raises(ValueError, match="caller's frozen requirements"):
        validate_audit(original, expected_scope=new_scope, known_candidates=original.candidates)


def test_nested_input_pointer_requires_a_real_object_identity():
    q, _, _, scope = inputs()
    observed = observation(q, scope, scope.cells[0], input_object_hash=HASH, input_pointer="/cards/0/evidence")
    assert observed.input_pointer == "/cards/0/evidence"
    for kwargs in [{"input_pointer": "/cards/0"},
                   {"input_object_hash": HASH, "input_pointer": "not-a-pointer"},
                   {"input_object_hash": HASH, "input_pointer": "/invalid~2"}]:
        with pytest.raises(ValidationError, match="object pointer"):
            observation(q, scope, scope.cells[0], **kwargs)


def test_same_local_candidate_id_with_different_uid_is_not_same_evidence():
    q, _, _, scope = inputs()
    before = observation(q, scope, scope.cells[0])
    other = catalog()[0].model_copy(update={"evidence_uid": "4" * 64})
    after = observation(q, scope, scope.cells[0], candidate=other, id="other")
    with pytest.raises(ValueError, match="not the same judgment basis"):
        compare_support(before, after)
    with pytest.raises(ValidationError, match="candidate identity mismatch"):
        audit(scope, observations=(after,))


def test_large_scalar_projection_is_hashed_instead_of_copied():
    q, _, _, scope = inputs()
    text = "不可把上下文夹带进公司字段" * 100
    projection = {**passage(), "company": text}
    observed = observation(q, scope, scope.cells[0], projection=projection)
    field = next(f for f in observed.fields if f.name == "company")
    assert field.value is None and field.characters == len(text) and field.digest == digest(text)
    assert text not in observed.model_dump_json()


def test_existing_uid_aliases_share_judgment_basis_without_unioning_passages():
    q, _, _, scope = inputs()
    before = observation(q, scope, scope.cells[0])
    alias = catalog()[0].model_copy(update={"candidate_id": "alias", "object_hash": "5" * 64})
    after = observation(q, scope, scope.cells[0], candidate=alias, candidate_id="alias", id="alias-observation")
    assert not compare_support(before, after).changed_fields
    conflicting = after.model_copy(update={"supported": not before.supported})
    with pytest.raises(ValidationError, match="Contradictory verdict"):
        audit(scope, candidates=catalog() + (alias,), saved_candidate_ids=("c1", "alias"),
              observations=(before, conflicting))
