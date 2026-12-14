"""CoverageSelectionAudit v1: observation contracts, never execution authority.

Builders do not retrieve, generate, publish or write objects. Source identity
reads only local module bytes; all evidence/object/source claims come from the
caller. research_audit_store supplies the p3 runtime and live resolution adapter.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
import hashlib
from pathlib import Path
import re
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from aika.research_plan import digest, plain, requested_cells, supports_cell
from aika.as_of import parse_cutoff, validate_cutoff
from aika.research_state import Count, Digest, Identifier, PlanItemId, StrictModel, Text

ReasonCode = Literal[
    "no_candidate", "review_rejected", "review_conflict", "review_degraded",
    "selection_omitted", "source_invalidated", "card_budget_exceeded",
    "context_budget_exceeded", "summary_support_lost", "requirement_mismatch",
    "replaced_for_coverage", "unknown", "historical_reason_unknown",
]
Stage = Literal["candidate", "review", "initial_selection", "final_selection", "context"]
Explanation = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]
SUPPORT_FIELDS = ("company", "period", "published_at", "kind", "source_type",
                  "claim_type", "relation", "section", "evidence", "text", "source", "source_title")
SCALAR_FIELDS = frozenset(SUPPORT_FIELDS[:7])
RULE_MODULES = ("research_plan.py", "comparison_evidence.py", "rd_evidence.py",
                "metric_evidence.py", "numeric_evidence.py", "question_planner.py",
                "domain_lexicon.py", "data_config.py", "extraction_schema.py",
                "research_selection_audit.py", "as_of.py")


def _unique(items, label):
    if len(items) != len(set(items)):
        raise ValueError(f"Duplicate {label}")


def _iso(value):
    try:
        validate_cutoff(value)
    except ValueError as exc:
        raise ValueError("Expected canonical ISO date or timezone-aware cutoff") from exc


class RuleModule(StrictModel):
    name: Text
    sha256: Digest


class RuleIdentity(StrictModel):
    version: Literal[1] = 1
    projection_version: Literal[1] = 1
    modules: tuple[RuleModule, ...]
    lexicon_digest: Digest
    digest: Digest

    @field_validator("version", "projection_version", mode="before")
    @classmethod
    def versions(cls, value):
        if type(value) is not int:
            raise ValueError("Rule versions must be integers, not booleans")
        return value

    @model_validator(mode="after")
    def identity(self):
        if tuple(m.name for m in self.modules) != RULE_MODULES:
            raise ValueError("Unknown or incomplete supports_cell rule closure")
        if self.digest != digest([self.version, self.projection_version, self.lexicon_digest,
                                  [m.model_dump(mode="json") for m in self.modules]]):
            raise ValueError("Rule identity digest mismatch")
        return self


def rule_identity() -> RuleIdentity:
    """Conservative identity: any edit to a declared dependency changes the rule."""
    from aika.data_config import COMPANIES_EXTENDED_CSV
    from aika.domain_lexicon import company_lookup
    # Existing lookup bootstraps a missing metadata file. Audit must never do that.
    if not COMPANIES_EXTENDED_CSV.is_file():
        raise FileNotFoundError("Audit requires existing company metadata; no bootstrap allowed")
    lexicon_digest = digest(plain(company_lookup()))
    modules = tuple(RuleModule(name=n, sha256=hashlib.sha256(
        Path(__file__).with_name(n).read_bytes()).hexdigest()) for n in RULE_MODULES)
    return RuleIdentity(modules=modules, lexicon_digest=lexicon_digest, digest=digest([
        1, 1, lexicon_digest, [m.model_dump(mode="json") for m in modules]]))


class Requirement(StrictModel):
    key: Identifier
    plan_item_id: PlanItemId
    company: str | None
    period: str | None
    dimension: Text
    coverage: Text
    condition: Text

    @model_validator(mode="after")
    def stable_key(self):
        expected = "cell-" + digest([self.company, self.coverage, self.period,
                                     self.dimension, self.condition])
        if self.key != expected:
            raise ValueError("Cell identity drift")
        return self


class RequirementSnapshot(StrictModel):
    plan_revision: Annotated[int, Field(ge=1)]
    cutoff: str | None
    question_digest: Digest
    cells: tuple[Requirement, ...]
    digest: Digest

    @model_validator(mode="after")
    def frozen_scope(self):
        _iso(self.cutoff)
        _unique([c.key for c in self.cells], "requirement")
        if not self.cells or self.digest != digest([
                self.plan_revision, self.cutoff, self.question_digest,
                [c.model_dump(mode="json") for c in self.cells]]):
            raise ValueError("Frozen requirements changed or empty")
        return self


def freeze_requirements(question_plan, task_plan, research_plan, *, cutoff=None) -> RequirementSnapshot:
    """Freeze static requirements, not mutable satisfaction/evidence-ref fields."""
    from aika.research_plan import requested_cutoff
    inferred = requested_cutoff(question_plan.question)
    if inferred is not None and cutoff is not None and cutoff != inferred:
        try:
            precise = parse_cutoff(cutoff).precise
        except (ValueError, TypeError):
            precise = False
        if not (precise and cutoff.startswith(inferred) and cutoff[len(inferred):len(inferred) + 1] == "T"):
            raise ValueError("Cutoff contradicts the question")
    cutoff = inferred if cutoff is None else cutoff
    expected = {c.key: c for c in requested_cells(question_plan, task_plan)}
    actual = [(item.id, cell) for item in research_plan.items for cell in item.coverage_cells]
    _unique([c.key for _, c in actual], "plan cell")
    if set(expected) != {c.key for _, c in actual}:
        raise ValueError("Plan deleted or added requested requirements")
    cells = []
    for owner, cell in sorted(actual, key=lambda pair: pair[1].key):
        wanted = expected[cell.key]
        fields = {k: getattr(cell, k) for k in ("key", "company", "period", "dimension", "coverage", "condition")}
        if fields != {k: getattr(wanted, k) for k in fields}:
            raise ValueError("Plan changed requested requirement")
        cells.append(Requirement(plan_item_id=owner, **fields))
    qhash = digest(plain(question_plan))
    return RequirementSnapshot(plan_revision=research_plan.plan_revision, cutoff=cutoff,
        question_digest=qhash, cells=tuple(cells), digest=digest([
            research_plan.plan_revision, cutoff, qhash, [c.model_dump(mode="json") for c in cells]]))


class CandidateEvidence(StrictModel):
    candidate_id: Identifier
    # Supplied existing identities only: this module never manufactures an evidence UID.
    evidence_uid: Digest | None = None
    object_hash: Digest | None = None
    passage_digest: Digest | None = None
    source_status: Literal["valid", "invalidated", "unknown"] = "unknown"

    @property
    def identity_digest(self):
        # Liveness is not passage identity; it independently gates eligibility.
        if self.evidence_uid is not None:
            return digest(["uid", self.evidence_uid])
        if self.object_hash is not None:
            return digest(["object", self.object_hash, self.passage_digest])
        return digest(["local-candidate", self.candidate_id, self.passage_digest])


class AuditCard(StrictModel):
    card_key: Identifier  # Audit-local identity, distinct from evidence_uid.
    candidate_ids: tuple[Identifier, ...]
    primary_id: Identifier
    passage_digest: Digest

    @model_validator(mode="after")
    def primary(self):
        _unique(self.candidate_ids, "card lineage")
        if not self.candidate_ids or self.primary_id != self.candidate_ids[0]:
            raise ValueError("Card must identify its actual first/primary passage")
        return self


class ReviewConflict(StrictModel):
    candidate_ids: tuple[Identifier, ...]
    # None is unknown; never invent model rejection/conflict prose.
    explanation: Explanation | None = None

    @model_validator(mode="after")
    def members(self):
        _unique(self.candidate_ids, "conflict member")
        if not self.candidate_ids:
            raise ValueError("Conflict needs candidates")
        return self


class ReviewReason(StrictModel):
    candidate_id: Identifier
    code: Literal["review_rejected", "review_conflict", "review_degraded", "unknown"] = "unknown"
    explanation: Explanation | None = None

    @model_validator(mode="after")
    def supplied_reason(self):
        if self.code != "unknown" and self.explanation is None:
            raise ValueError("Missing reviewer explanation must remain unknown")
        return self


class ReviewObservation(StrictModel):
    source: Literal["llm", "deterministic", "imported", "unknown"]
    degraded: bool | None = None
    accepted_ids: tuple[Identifier, ...] = ()
    rejected_ids: tuple[Identifier, ...] = ()
    conflicts: tuple[ReviewConflict, ...] = ()
    reasons: tuple[ReviewReason, ...] = ()

    @model_validator(mode="after")
    def decisions(self):
        _unique(self.accepted_ids, "accepted candidate")
        _unique(self.rejected_ids, "rejected candidate")
        _unique([r.candidate_id for r in self.reasons], "review reason")
        if set(self.accepted_ids) & set(self.rejected_ids):
            raise ValueError("Candidate both accepted and rejected")
        conflict_ids = {i for c in self.conflicts for i in c.candidate_ids}
        for reason in self.reasons:
            if reason.code == "review_rejected" and reason.candidate_id not in self.rejected_ids:
                raise ValueError("Rejection reason without rejection")
            if reason.code == "review_conflict" and reason.candidate_id not in conflict_ids:
                raise ValueError("Conflict reason without conflict")
            if reason.code == "review_degraded" and self.degraded is not True:
                raise ValueError("Degraded reason without observed degraded review")
        return self

    def reason_for(self, candidate_id: str) -> ReviewReason:
        return next((r for r in self.reasons if r.candidate_id == candidate_id),
                    ReviewReason(candidate_id=candidate_id))


class ConstraintObservation(StrictModel):
    resource: Literal["cards", "tokens"]
    attempted: Count
    limit: Count
    count_mode: Literal["exact", "estimated"] = "exact"

    @model_validator(mode="after")
    def overflow(self):
        if self.attempted <= self.limit or (self.resource == "cards" and self.count_mode != "exact"):
            raise ValueError("Capacity reason requires observed overflow, not inferred lack of disclosure")
        return self


class SelectionStep(StrictModel):
    step_id: Identifier
    before: tuple[Identifier, ...]
    after: tuple[Identifier, ...]
    code: ReasonCode = "unknown"
    explanation: Explanation | None = None
    constraint: ConstraintObservation | None = None


class FieldFingerprint(StrictModel):
    name: Text
    present: bool
    digest: Digest
    characters: Count
    value: Annotated[str, Field(max_length=512)] | None = None

    @model_validator(mode="after")
    def field(self):
        if self.name not in SUPPORT_FIELDS:
            raise ValueError("Unknown predicate field")
        if not self.present and (self.digest != digest(None) or self.characters or self.value is not None):
            raise ValueError("Missing field has inconsistent fingerprint")
        if self.value is not None:
            if (self.name not in SCALAR_FIELDS or not self.present
                    or self.digest != digest(self.value) or self.characters != len(self.value)):
                raise ValueError("Scalar value/fingerprint mismatch or passage disclosure")
        return self


class SupportObservation(StrictModel):
    observation_id: Identifier
    candidate_id: Identifier
    candidate_digest: Digest
    cell_key: Identifier
    stage: Stage
    card_key: Identifier | None = None
    scope_digest: Digest
    rule_digest: Digest | None
    supported: bool | None  # None: unverified/unknown, not False.
    fields: tuple[FieldFingerprint, ...]
    input_digest: Digest
    input_object_hash: Digest | None = None
    input_pointer: str = ""  # JSON Pointer within an existing object; empty means its root.

    @model_validator(mode="after")
    def inputs(self):
        if tuple(f.name for f in self.fields) != SUPPORT_FIELDS:
            raise ValueError("Incomplete predicate projection")
        if self.supported is not None and self.rule_digest is None:
            raise ValueError("Unknown rule cannot claim a predicate verdict")
        if (self.input_pointer and (self.input_object_hash is None or not self.input_pointer.startswith("/"))
                or re.search(r"~(?![01])", self.input_pointer)):
            raise ValueError("Invalid or unbound input object pointer")
        if self.input_digest != digest([self.scope_digest, self.rule_digest,
                                        [f.model_dump(mode="json") for f in self.fields]]):
            raise ValueError("Predicate input digest mismatch")
        if (self.stage in {"initial_selection", "final_selection", "context"}) != (self.card_key is not None):
            raise ValueError("Card-stage observation must name the actual card")
        return self


def observe_support(observation_id, candidate: CandidateEvidence, cell_key, projection, *, question_plan,
                    scope: RequirementSnapshot, stage: Stage, card_key=None,
                    input_object_hash=None, input_pointer="") -> SupportObservation:
    if digest(plain(question_plan)) != scope.question_digest:
        raise ValueError("Question input changed after requirement freeze")
    cell = next((c for c in scope.cells if c.key == cell_key), None)
    if cell is None:
        raise ValueError("Unknown cell")
    raw = plain(projection)
    if not isinstance(raw, dict):
        raise ValueError("Predicate projection must be a mapping/card")
    values = {n: raw[n] for n in SUPPORT_FIELDS if n in raw}
    if any(v is not None and not isinstance(v, str) for v in values.values()):
        raise ValueError("Predicate fields must be strings or null")
    fields = tuple(FieldFingerprint(name=n, present=n in values, digest=digest(values.get(n)),
        characters=len(values.get(n) or ""), value=values.get(n) if n in SCALAR_FIELDS
        and len(values.get(n) or "") <= 512 else None)
        for n in SUPPORT_FIELDS)
    rule = rule_identity()
    return SupportObservation(observation_id=observation_id, candidate_id=candidate.candidate_id,
        candidate_digest=candidate.identity_digest,
        cell_key=cell_key, stage=stage, card_key=card_key, scope_digest=scope.digest,
        rule_digest=rule.digest, supported=supports_cell(values, cell, question_plan, scope.cutoff),
        fields=fields, input_object_hash=input_object_hash, input_pointer=input_pointer,
        input_digest=digest([scope.digest, rule.digest, [f.model_dump(mode="json") for f in fields]]))


class FieldDifference(StrictModel):
    name: Text
    before: FieldFingerprint
    after: FieldFingerprint


class JudgmentDifference(StrictModel):
    before_id: Identifier
    after_id: Identifier
    changed_fields: tuple[FieldDifference, ...]
    verdict_changed: bool


def compare_support(before: SupportObservation, after: SupportObservation) -> JudgmentDifference:
    before = SupportObservation.model_validate_json(before.model_dump_json())
    after = SupportObservation.model_validate_json(after.model_dump_json())
    if (before.candidate_digest, before.cell_key, before.scope_digest, before.rule_digest) != (
            after.candidate_digest, after.cell_key, after.scope_digest, after.rule_digest):
        raise ValueError("Different evidence, requirements/cutoff, or rule: not the same judgment basis")
    changed = tuple(FieldDifference(name=a.name, before=a, after=b)
                    for a, b in zip(before.fields, after.fields) if a != b)
    if not changed and before.supported != after.supported:
        raise ValueError("Contradictory verdict for identical predicate inputs")
    return JudgmentDifference(before_id=before.observation_id, after_id=after.observation_id,
        changed_fields=changed, verdict_changed=before.supported != after.supported)


class ContextVisibility(StrictModel):
    card_key: Identifier
    kind: Literal["original", "verified_summary", "identity_only", "missing"]
    request_digest: Digest
    observation_ids: tuple[Identifier, ...] = ()
    summary_object_hash: Digest | None = None
    verification_object_hash: Digest | None = None

    @model_validator(mode="after")
    def summary(self):
        if self.kind == "verified_summary" and (
                self.summary_object_hash is None or self.verification_object_hash is None):
            raise ValueError("Summary needs its object and explicit support-verification reference")
        if self.kind in {"identity_only", "missing"} and self.observation_ids:
            raise ValueError("Locator-only/missing context cannot claim factual support")
        return self


class CellVerdict(StrictModel):
    cell_key: Identifier
    status: Literal["supported", "missing", "unknown"]
    observation_ids: tuple[Identifier, ...] = ()


class AnswerVerification(StrictModel):
    status: Literal["pass", "warn", "fail", "unknown"]
    result_object_hash: Digest | None = None
    answered_cell_keys: tuple[Identifier, ...] = ()
    claims_supported: bool | None = None


class AuditGap(StrictModel):
    cell_key: Identifier
    code: ReasonCode
    candidate_ids: tuple[Identifier, ...] = ()
    constraint: ConstraintObservation | None = None
    explanation: Explanation | None = None


class AuditIdentity(StrictModel):
    conversation_id: Identifier
    task_id: Identifier
    attempt_id: Identifier
    input_revision: Count
    stage: Literal["review", "final_selection", "context", "verification"]
    origin: Literal["new_execution", "synthetic", "legacy"]


class CoverageSelectionAudit(StrictModel):
    type: Literal["coverage_selection_audit"] = "coverage_selection_audit"
    version: Literal[1] = 1
    identity: AuditIdentity
    scope: RequirementSnapshot
    rules: RuleIdentity | None
    candidates: tuple[CandidateEvidence, ...] = ()
    cards: tuple[AuditCard, ...] = ()
    # None means not observed; () means observed empty. Never normalize one to the other.
    saved_candidate_ids: tuple[Identifier, ...] | None = None
    review: ReviewObservation | None = None
    initial_card_keys: tuple[Identifier, ...] | None = None
    final_card_keys: tuple[Identifier, ...] | None = None
    selection_steps: tuple[SelectionStep, ...] = ()
    observations: tuple[SupportObservation, ...] = ()
    context: tuple[ContextVisibility, ...] | None = None
    selection_verification: tuple[CellVerdict, ...] | None = None
    answer_verification: AnswerVerification | None = None
    gaps: tuple[AuditGap, ...] = ()

    @field_validator("version", mode="before")
    @classmethod
    def version_type(cls, value):
        if type(value) is not int:
            raise ValueError("Audit version must be an integer, not a boolean")
        return value

    @model_validator(mode="after")
    def relationships(self):
        _validate_relationships(self)
        return self


def _validate_relationships(a):
    candidates = {c.candidate_id: c for c in a.candidates}
    cards = {c.card_key: c for c in a.cards}
    cells = {c.key for c in a.scope.cells}
    observations = {o.observation_id: o for o in a.observations}
    for entries, table, label in [(a.candidates, candidates, "candidate"), (a.cards, cards, "card"),
                                   (a.observations, observations, "observation")]:
        if len(entries) != len(table):
            raise ValueError(f"Duplicate {label}")

    def refs(values, known, label):
        _unique(values, label)
        if not set(values) <= set(known):
            raise ValueError(f"Dangling {label}")

    if a.saved_candidate_ids is not None:
        refs(a.saved_candidate_ids, candidates, "saved candidate")
        if any(candidates[i].object_hash is None for i in a.saved_candidate_ids):
            raise ValueError("Saved candidate needs an existing object hash")
    accepted, rejected, conflicted = set(), set(), set()
    if a.review is not None:
        if a.saved_candidate_ids is None:
            raise ValueError("Review without observed saved candidates")
        accepted, rejected = set(a.review.accepted_ids), set(a.review.rejected_ids)
        conflicted = {i for c in a.review.conflicts for i in c.candidate_ids}
        refs(tuple(sorted(accepted | rejected | conflicted)), a.saved_candidate_ids, "review candidate")
        refs(tuple(r.candidate_id for r in a.review.reasons), a.saved_candidate_ids, "review reason candidate")
    eligible = {i for i in accepted - rejected - conflicted
                if candidates[i].source_status == "valid" and a.review.source != "unknown"}

    def original_material(o):
        bodies = [f for f in o.fields if f.name in {"evidence", "text"} and f.characters]
        return bool(bodies) and all(f.digest == candidates[o.candidate_id].passage_digest for f in bodies)

    def qualified(o):
        return o.supported is True and o.candidate_id in eligible and original_material(o)
    for card in a.cards:
        refs(card.candidate_ids, candidates, "card lineage")
        if candidates[card.primary_id].passage_digest != card.passage_digest:
            raise ValueError("Card passage does not match its actual primary candidate")
    for value in [a.initial_card_keys, a.final_card_keys]:
        if value is not None:
            refs(value, cards, "selection card")
            if a.review is None or a.saved_candidate_ids is None:
                raise ValueError("Selection without observed review")
            if any(cards[i].primary_id not in a.saved_candidate_ids for i in value):
                raise ValueError("Selected primary not saved")
    _unique([s.step_id for s in a.selection_steps], "selection step")
    position = a.initial_card_keys
    for step in a.selection_steps:
        refs(step.before, cards, "before card")
        refs(step.after, cards, "after card")
        if position is None or step.before != position:
            raise ValueError("Selection transition is not continuous")
        _capacity_reason(step.code, step.constraint)
        position = step.after
    if a.final_card_keys is not None and position != a.final_card_keys:
        raise ValueError("Final selection not explained by transition chain")
    for o in a.observations:
        if o.candidate_id not in candidates or o.cell_key not in cells or o.scope_digest != a.scope.digest:
            raise ValueError("Observation identity/scope mismatch")
        if o.candidate_digest != candidates[o.candidate_id].identity_digest:
            raise ValueError("Observation candidate identity mismatch")
        if o.rule_digest != (a.rules.digest if a.rules else None):
            raise ValueError("Observation uses a different rule")
        if o.card_key is not None and (o.card_key not in cards or cards[o.card_key].primary_id != o.candidate_id):
            raise ValueError("Lineage ID is not the observed card's actual passage")
        if o.stage == "initial_selection" and o.card_key not in (a.initial_card_keys or ()):
            raise ValueError("Observation card not initially selected")
        if o.stage in {"final_selection", "context"} and o.card_key not in (a.final_card_keys or ()):
            raise ValueError("Observation card not finally selected")
    grouped = {}
    for o in a.observations:
        basis = (o.candidate_digest, o.cell_key)
        for previous in grouped.get(basis, []):
            compare_support(previous, o)
        grouped.setdefault(basis, []).append(o)
    context_support = set()
    if a.context is not None:
        if a.final_card_keys is None:
            raise ValueError("Context without final selection")
        refs(tuple(c.card_key for c in a.context), a.final_card_keys, "context card")
        if {c.card_key for c in a.context} != set(a.final_card_keys):
            raise ValueError("Every final card needs an explicit visibility, including missing")
        if len({c.request_digest for c in a.context}) > 1:
            raise ValueError("Mixed generation requests")
        for c in a.context:
            refs(c.observation_ids, observations, "context observation")
            for oid in c.observation_ids:
                o = observations[oid]
                if o.stage != "context" or o.card_key != c.card_key:
                    raise ValueError("Visibility must reference actual context judgment")
                if c.kind == "verified_summary" and o.input_object_hash != c.summary_object_hash:
                    raise ValueError("Context judgment is not about the actual summary object")
                if c.kind == "original" and o.supported is True and not original_material(o):
                    raise ValueError("Original context support must expose its actual primary passage")
                if o.supported is True and o.candidate_id in eligible:
                    context_support.add(o.cell_key)
    if a.selection_verification is not None:
        refs(tuple(v.cell_key for v in a.selection_verification), cells, "selection verdict cell")
        if {v.cell_key for v in a.selection_verification} != cells or a.final_card_keys is None:
            raise ValueError("Selection verification must account for every frozen cell")
        for verdict in a.selection_verification:
            refs(verdict.observation_ids, observations, "selection verdict observation")
            witnesses = [observations[i] for i in verdict.observation_ids]
            if any(o.stage != "final_selection" or o.cell_key != verdict.cell_key for o in witnesses):
                raise ValueError("Selection verdict cites unrelated observations")
            if verdict.status == "supported" and not any(
                    qualified(o) for o in witnesses):
                raise ValueError("Saved/rejected/conflicted/unknown evidence is not qualified support")
            if verdict.status == "missing" and any(o.stage == "final_selection" and o.cell_key == verdict.cell_key
                    and qualified(o) for o in a.observations):
                raise ValueError("Missing verdict contradicts known qualified support")
    if a.answer_verification is not None:
        v = a.answer_verification
        refs(v.answered_cell_keys, cells, "answered cell")
        if v.status == "pass" and (v.result_object_hash is None or v.claims_supported is not True
                or set(v.answered_cell_keys) != cells or context_support != cells or a.gaps
                or a.selection_verification is None
                or any(item.status != "supported" for item in a.selection_verification)):
            raise ValueError("Answer pass needs independent verification and usable context for every cell")
    for gap in a.gaps:
        if gap.cell_key not in cells:
            raise ValueError("Gap outside frozen requirements")
        refs(gap.candidate_ids, candidates, "gap candidate")
        _capacity_reason(gap.code, gap.constraint)
        ids = set(gap.candidate_ids)
        if gap.code == "replaced_for_coverage":
            raise ValueError("Normal replacement is not itself a final gap")
        if gap.code == "historical_reason_unknown" and a.identity.origin != "legacy":
            raise ValueError("Historical unknown must be explicitly legacy")
        if gap.code == "no_candidate":
            relevant = [o for o in a.observations if o.stage == "candidate" and o.cell_key == gap.cell_key]
            checked = {o.candidate_id for o in relevant if o.supported is False}
            if (a.saved_candidate_ids is None or checked != set(candidates)
                    or any(o.supported is not False for o in relevant)):
                raise ValueError("No-candidate claim requires an observed pool with no supporting candidate")
        if gap.code in {"review_rejected", "review_conflict", "source_invalidated", "selection_omitted"}:
            pool = {"review_rejected": rejected, "review_conflict": conflicted,
                    "source_invalidated": {i for i, c in candidates.items() if c.source_status == "invalidated"},
                    "selection_omitted": eligible}[gap.code]
            if not ids or not ids <= pool:
                raise ValueError("Gap cause lacks its observed review/source/selection basis")
        if gap.code == "review_degraded" and (a.review is None or a.review.degraded is not True):
            raise ValueError("Review degradation was not observed")
        if gap.code == "selection_omitted":
            if a.final_card_keys is None or not any(o.cell_key == gap.cell_key and o.candidate_id in ids
                    and o.stage in {"candidate", "review"} and qualified(o) for o in a.observations):
                raise ValueError("Selection omission requires previously qualified supporting evidence")
            if any(o.cell_key == gap.cell_key and o.stage == "final_selection" and qualified(o)
                   for o in a.observations):
                raise ValueError("Equivalent supporting replacement is not selection omission")
        if gap.code == "summary_support_lost":
            failures = [observations[i] for c in a.context or () if c.kind == "verified_summary"
                        for i in c.observation_ids if observations[i].cell_key == gap.cell_key
                        and observations[i].supported is False]
            if not any(previous.cell_key == gap.cell_key and previous.card_key == failed.card_key
                       and previous.stage == "final_selection" and qualified(previous)
                       for failed in failures for previous in a.observations):
                raise ValueError("Summary support loss needs an observed failed summary judgment")
        if gap.code == "requirement_mismatch" and (not ids or not any(
                o.cell_key == gap.cell_key and o.candidate_id in ids and o.supported is False
                for o in a.observations)):
            raise ValueError("Requirement mismatch needs an observed failed cell judgment")


def _capacity_reason(code, constraint):
    resource = {"card_budget_exceeded": "cards", "context_budget_exceeded": "tokens"}.get(code)
    if resource and (constraint is None or constraint.resource != resource):
        raise ValueError("Capacity reason requires the matching observed constraint")
    if not resource and constraint is not None:
        raise ValueError("Constraint attached to an unrelated cause")


def validate_audit(audit: CoverageSelectionAudit | Mapping | str, *,
                   expected_scope: RequirementSnapshot,
                   known_candidates: tuple[CandidateEvidence, ...]) -> CoverageSelectionAudit:
    """Validate wire data against caller-owned frozen scope and existing registry.

    This does not verify object bytes, source liveness or model/answer semantics.
    Those require the p3 resolver; a syntactically valid hash proves none of them.
    """
    import json
    wire = audit.model_dump_json() if isinstance(audit, CoverageSelectionAudit) else (
        audit if isinstance(audit, str) else json.dumps(audit, ensure_ascii=False))
    checked = CoverageSelectionAudit.model_validate_json(wire)
    if checked.scope != expected_scope:
        raise ValueError("Audit differs from caller's frozen requirements")
    if checked.candidates != known_candidates:
        raise ValueError("Audit invented or changed existing candidate/UID/object/source identity")
    if checked.rules is not None and checked.rules != rule_identity():
        raise ValueError("Unknown supports_cell implementation identity")
    return checked
