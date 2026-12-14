"""Versioned conversation research state; contains JSON data, never live clients.

This is the P2 state contract. Artifact bytes, graph checkpoint commits and resume
workers are supplied by later layers, not reconstructed from role events here.
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
import re
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError, model_validator


SCHEMA_VERSION = 3
RUNNER_VERSION = 2
Identifier = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_.-]+$")]
PlanItemId = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[A-Za-z0-9_.:-]+$")]
Text = Annotated[str, Field(min_length=1, pattern=r"\S")]
Count = Annotated[int, Field(ge=0)]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
TaskStatus = Literal["pending", "running", "interrupted", "blocked", "completed", "failed"]
ItemStatus = Literal["pending", "running", "completed", "failed", "blocked"]
Node = Literal["plan", "dispatch", "query_wave", "graphrag_join", "review", "summarize",
               "generate_answer", "verify_answer", "publish"]
ACTIVE = {"pending", "running"}
NODE_EDGES = {None: {"plan"}, "plan": {"dispatch"}, "dispatch": {"query_wave"},
              "query_wave": {"graphrag_join"}, "graphrag_join": {"review"},
              "review": {"dispatch", "summarize"}, "summarize": {"generate_answer"},
              "generate_answer": {"verify_answer"}, "verify_answer": {"publish", None},
              "publish": {None}}
SAFE_CONFIG_KEYS = {
    "session_context_version", "answer_style_version", "research_enabled",
    "artifact_read_max_tokens", "artifact_read_total_tokens", "artifact_read_max_rounds",
    "memory_high_water_tokens", "memory_low_water_tokens",
    "mode",
    "agent_runner", "enable_agent", "agent_max_steps", "enable_hyde", "enable_llm_planner",
    "enable_llm_cypher", "contextualizer_mode", "rerank_mode", "rag_top_k", "semantic_top_k",
    "evidence_top_n", "rerank_top_n", "graph_limit", "multi_agent_max_workers",
    "multi_agent_max_llm_calls", "multi_agent_task_timeout_seconds", "history_max_turns",
    "history_max_chars", "history_summary_max_chars", "history_compression_enabled",
    "max_retrieval_rounds", "max_retries", "model_id", "embedding_model_id", "graph_backend",
    "dynamic_graph_enabled", "dynamic_graph_identity",
    "data_version", "temperature", "thinking_enabled", "reasoning_effort",
    "context_window", "context_output_reserve", "context_overhead", "context_margin", "context_count_mode",
    "p5_workspace_enabled", "reserved_final_calls", "p7_execution_enabled", "verify_final_answer", "selection_audit_version", "final_selection_version", "publication_contract_version",
}


class StateConflict(ValueError):
    """A stale attempt/revision or forbidden state transition."""


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False,
                              revalidate_instances="always")


def config_fingerprint(config: dict[str, JsonValue]) -> str:
    return hashlib.sha256(json.dumps(config, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def freeze_effective_config(raw: dict) -> dict[str, JsonValue]:
    """Select only public execution settings; never persist credentials or URLs."""
    safe = {key: value for key, value in raw.items() if key in SAFE_CONFIG_KEYS}
    _validate_config(safe)
    return safe


def _validate_config(config):
    if set(config) - SAFE_CONFIG_KEYS:
        raise ValueError("Effective config contains non-public settings")
    for key in ("answer_style_version", "session_context_version"):
        if key in config and (type(config[key]) is not int or config[key] != 1):
            raise ValueError("Unsupported " + key)
    for key in ("artifact_read_max_tokens", "artifact_read_total_tokens", "artifact_read_max_rounds", "memory_high_water_tokens", "memory_low_water_tokens"):
        if key in config and (type(config[key]) is not int or config[key] <= 0):
            raise ValueError("Invalid " + key)
    if "research_enabled" in config and config["research_enabled"] is not True:
        raise ValueError("Research execution must freeze research_enabled=true")
    if "selection_audit_version" in config and (type(config["selection_audit_version"]) is not int or config["selection_audit_version"] != 1):
        raise ValueError("Unsupported selection audit version")
    for key in ("final_selection_version", "publication_contract_version"):
        if key in config and (type(config[key]) is not int or config[key] != 1):
            raise ValueError("Unsupported " + key)
    if config.get("final_selection_version") == 1 and config.get("selection_audit_version") != 1:
        raise ValueError("Final selection requires its audit contract")
    if config.get("publication_contract_version") == 1 and (
            config.get("selection_audit_version") != 1 or config.get("final_selection_version") != 1):
        raise ValueError("Publication contract requires final selection and audit versions")
    for value in config.values():
        if type(value) not in (str, int, float, bool, type(None)):
            raise ValueError("Effective config must contain flat JSON scalar settings")
        if isinstance(value, str) and ("://" in value or re.search(
                r"(?i)(?:sk-[a-z0-9]{8,}|bearer\s|api[_-]?key\s*[=:]|password\s*[=:]|token\s*[=:])", value)):
            raise ValueError("Effective config must not contain credentials or endpoints")
    config_fingerprint(config)  # Reject NaN/Infinity too.


def _unique(values, label):
    if len(values) != len(set(values)):
        raise ValueError(f"Duplicate {label}")


def _acyclic(edges):
    degree = {key: len(set(dependencies)) for key, dependencies in edges.items()}
    dependents = {key: [] for key in edges}
    for key, dependencies in edges.items():
        for dependency in set(dependencies):
            if dependency not in edges:
                raise ValueError("Missing dependency")
            dependents[dependency].append(key)
    ready = [key for key, count in degree.items() if count == 0]
    visited = 0
    while ready:
        visited += 1
        for dependent in dependents[ready.pop()]:
            degree[dependent] -= 1
            if degree[dependent] == 0:
                ready.append(dependent)
    if visited != len(edges):
        raise ValueError("Dependency cycle")


class Criterion(StrictModel):
    id: Identifier
    description: Text
    satisfied: bool = False


class CoverageCell(StrictModel):
    key: Identifier
    company: str | None
    period: str | None
    dimension: Text
    coverage: Text
    condition: Text
    status: Literal["pending", "satisfied", "missing", "conflict"] = "pending"
    evidence_refs: list[Identifier] = Field(default_factory=list)
    reason: str | None = None

    @model_validator(mode="after")
    def validate_cell(self):
        if self.status == "satisfied" and not self.evidence_refs:
            raise ValueError("Satisfied coverage requires evidence")
        if self.status in {"missing", "conflict"} and not self.reason:
            raise ValueError("Missing/conflicting coverage requires a reason")
        return self


class PlanItem(StrictModel):
    id: PlanItemId
    goal: Text
    company: str | None
    dimension: str | None
    dependencies: list[PlanItemId] = Field(default_factory=list)
    kind: Literal["research", "company", "comparison", "supplement"] = "research"
    parent_item_id: PlanItemId | None = None
    created_revision: Count = 0
    gap_key: Identifier | None = None
    coverage_cells: list[CoverageCell] = Field(default_factory=list)
    dependency_policy: Literal["completed", "results_with_gaps"] = "completed"
    outcome: Literal["complete", "partial"] | None = None
    execution_keys: list[Identifier] = Field(default_factory=list)
    attempted_inputs: list[Identifier] = Field(default_factory=list)
    priority: Literal["high", "normal", "low"] = "normal"
    completion_criteria: list[Criterion] = Field(min_length=1)
    status: ItemStatus = "pending"
    reason: str | None = None
    execution_count: Count = 0
    result_refs: list[Identifier] = Field(default_factory=list)
    evidence_refs: list[Identifier] = Field(default_factory=list)
    gap_refs: list[Identifier] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_item(self):
        _unique(self.dependencies, "dependencies")
        _unique([c.id for c in self.completion_criteria], "criteria")
        _unique([c.key for c in self.coverage_cells], "coverage cells")
        _unique(self.execution_keys, "assignment starts")
        _unique(self.attempted_inputs, "supplement inputs")
        if self.dependency_policy == "results_with_gaps" and self.kind != "comparison":
            raise ValueError("Only comparison can consume partial dependency results")
        if self.kind == "supplement" and (not self.parent_item_id or not self.gap_key):
            raise ValueError("Supplement requires a parent and stable gap key")
        if self.status == "completed" and (self.kind in {"company", "supplement"} or self.coverage_cells) and (
                not self.coverage_cells or any(c.status != "satisfied" for c in self.coverage_cells)):
            raise ValueError("Completed research requires all requested cells")
        if self.status == "completed" and self.kind == "comparison" and self.outcome is None:
            raise ValueError("Completed comparison requires an explicit outcome")
        if self.status in {"failed", "blocked"} and not (self.reason or "").strip():
            raise ValueError("Blocked/failed item requires a reason")
        if self.status == "completed" and (not all(c.satisfied for c in self.completion_criteria)
                or not (self.result_refs or self.evidence_refs) or self.execution_count == 0):
            raise ValueError("Completed item requires satisfied criteria and artifacts")
        return self


class PlanChange(StrictModel):
    revision: Annotated[int, Field(ge=1)]
    reason: Text
    item_ids: list[PlanItemId]
    trigger_gap_keys: list[Identifier] = Field(default_factory=list)
    before_refs: dict[PlanItemId, list[Identifier]] = Field(default_factory=dict)
    after_refs: dict[PlanItemId, list[Identifier]] = Field(default_factory=dict)
    changed_at: str | None = None


class ResearchPlan(StrictModel):
    plan_revision: Count = 0
    items: list[PlanItem] = Field(default_factory=list)
    change_log: list[PlanChange] = Field(default_factory=list)
    max_items: Annotated[int, Field(ge=1, le=16)] = 16
    required_coverage: list[Text] = Field(default_factory=list)
    success_criteria: list[Text] = Field(default_factory=list)
    stop_reason: str | None = None
    execution_limits: dict[str, Count] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_plan(self):
        if len(self.items) > self.max_items:
            raise ValueError("Research plan item limit exceeded")
        _unique([item.id for item in self.items], "plan items")
        _acyclic({i.id: i.dependencies for i in self.items})
        ids = {i.id for i in self.items}
        by_id = {i.id: i for i in self.items}
        for item in self.items:
            if item.parent_item_id is not None and item.parent_item_id not in ids:
                raise ValueError("Missing supplement parent")
            if item.kind == "supplement":
                parent = by_id[item.parent_item_id]
                if (parent.kind not in {"company", "research"} or item.company != parent.company
                        or len(item.coverage_cells) != 1 or item.gap_key != item.coverage_cells[0].key
                        or item.gap_key not in {c.key for c in parent.coverage_cells}):
                    raise ValueError("Supplement must target an existing parent requirement")
                cell = item.coverage_cells[0]
                original = next(c for c in parent.coverage_cells if c.key == item.gap_key)
                if any(getattr(cell, k) != getattr(original, k) for k in
                       ("company", "period", "dimension", "coverage", "condition")):
                    raise ValueError("Supplement coverage definition must match its parent")
            if item.created_revision > self.plan_revision:
                raise ValueError("Item created ahead of plan revision")
        revisions = [c.revision for c in self.change_log]
        if revisions != sorted(set(revisions)) or (revisions[-1] if revisions else 0) != self.plan_revision:
            raise ValueError("Plan revision/change log mismatch")
        return self


class SourceDependency(StrictModel):
    source_id: Identifier
    version: Text
    content_hash: Digest
    as_of_date: str | None = None  # None explicitly means unknown.

    @model_validator(mode="after")
    def validate_date(self):
        if self.as_of_date is not None:
            _date(self.as_of_date)
        return self


class ArtifactEntry(StrictModel):
    artifact_id: Identifier
    content_hash: Digest
    type: Literal["evidence", "note", "question", "gap", "query_result", "draft", "final_result", "operation_output", "graph_checkpoint"]
    plan_item_id: PlanItemId | None
    stage: Node
    source_dependencies: list[SourceDependency] = Field(default_factory=list)
    artifact_dependencies: list[Identifier] = Field(default_factory=list)
    available: bool = True
    evidence_uid: Digest | None = None
    purpose: Literal["summary", "coverage", "original", "import"] | None = None
    origin_task_id: Identifier | None = None
    origin_artifact_id: Identifier | None = None
    original_object_hash: Digest | None = None

    @model_validator(mode="after")
    def validate_evidence_uid(self):
        if self.evidence_uid is not None and self.type != "evidence":
            raise ValueError("Only evidence artifacts can carry evidence UIDs")
        return self


class AssignmentReceipt(StrictModel):
    receipt_id: Identifier
    assignment_id: Identifier
    attempt_id: Identifier
    plan_item_id: PlanItemId
    plan_item_ids: list[PlanItemId] = Field(default_factory=list)
    round_index: Count
    query_hash: Digest
    status: Literal["completed", "failed", "unknown"]
    artifact_refs: list[Identifier]
    reason: str | None = None
    operation_key: Identifier | None = None
    retry_index: Count = 0
    reason_code: str | None = None
    safe_next_action: str | None = None
    result_kind: Literal["data", "no_results", "error"] = "data"

    @model_validator(mode="after")
    def validate_receipt(self):
        if self.status == "completed" and not self.artifact_refs:
            raise ValueError("Successful receipt requires saved artifacts")
        if self.status != "completed" and not (self.reason or "").strip():
            raise ValueError("Unsuccessful receipt requires a reason")
        return self


class BudgetLimits(StrictModel):
    max_calls: Count
    max_retrieval_rounds: Count  # Total starts, including initial round; NOT legacy supplement limit.
    max_retries: Count
    reserved_final_calls: Count = 2


class Operation(StrictModel):
    operation_id: Identifier
    attempt_id: Identifier
    kind: Literal["llm_call", "retrieval_round", "retry", "knowledge_write", "read", "artifact"]
    status: Literal["prepared", "succeeded", "failed", "unknown"]
    operation_key: Identifier | None = None
    owner_id: str = "task"
    node: Node = "plan"
    round_index: Count = 0
    role: str = ""
    method: str = ""
    retry_index: Count = 0
    reason_code: Literal["budget_exhausted", "source_unavailable", "source_deleted", "transient_error", "operation_outcome_unknown", "checkpoint_invalid", "config_incompatible"] | None = None
    safe_next_action: str | None = None
    usage: dict[str, Count] | None = None
    cost: float | None = Field(default=None, ge=0)
    calls_reserved: Count = 0
    calls_used: Count = 0
    input_hash: Digest
    artifact_refs: list[Identifier] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_reservation(self):
        if self.calls_used > self.calls_reserved:
            raise ValueError("Used calls exceed reservation")
        if self.kind == "llm_call" and self.calls_reserved < 1:
            raise ValueError("LLM operation requires pre-reservation")
        if self.kind != "llm_call" and (self.calls_reserved or self.calls_used):
            raise ValueError("Only LLM operations consume model calls")
        return self


class BudgetState(StrictModel):
    limits: BudgetLimits
    calls_reserved: Count = 0  # cumulative, including unknown/failed calls; never refunded
    calls_used: Count = 0
    retrieval_rounds_started: Count = 0
    retries_started: Count = 0
    operations: list[Operation] = Field(default_factory=list)

    @property
    def remaining_calls(self) -> int:
        return self.limits.max_calls - self.calls_reserved

    @model_validator(mode="after")
    def validate_ledger(self):
        _unique([o.operation_id for o in self.operations], "operations")
        groups = {}
        for op in self.operations:
            if op.operation_key:
                groups.setdefault(op.operation_key, []).append(op)
        for values in groups.values():
            ordered = sorted(values, key=lambda op: op.retry_index)
            if [op.retry_index for op in ordered] != list(range(len(ordered))):
                raise ValueError("Operation retry indexes must be consecutive and unique")
            if any(op.status not in {"failed", "unknown"} for op in ordered[:-1]):
                raise ValueError("Only failed or unknown operations can be retried")
        if (self.calls_reserved != sum(o.calls_reserved for o in self.operations)
                or self.calls_used != sum(o.calls_used for o in self.operations)
                or self.retrieval_rounds_started != sum(o.kind == "retrieval_round" for o in self.operations)
                or self.retries_started != sum(o.kind == "retry" or (o.retry_index > 0 and o.kind in {"read", "llm_call"}) for o in self.operations)):
            raise ValueError("Budget counters disagree with cumulative ledger")
        if (self.calls_reserved > self.limits.max_calls
                or self.retrieval_rounds_started > self.limits.max_retrieval_rounds
                or self.retries_started > self.limits.max_retries):
            raise ValueError("Budget limit exceeded")
        return self


class FailureInfo(StrictModel):
    attempt_id: Identifier
    reason_code: Identifier
    public_message: Text
    stage: Node | None


class Attempt(StrictModel):
    attempt_id: Identifier
    status: TaskStatus
    started_revision: Count
    ended_revision: Count | None = None
    error: FailureInfo | None = None


class ResumeRequest(StrictModel):
    request_id: Identifier
    expected_revision: Count
    expected_checkpoint_id: Identifier
    attempt_id: Identifier


def _date(value):
    from aika.as_of import validate_cutoff
    try:
        validate_cutoff(value)
    except ValueError as exc:
        raise ValueError("Date must be YYYY-MM-DD or a timezone-aware cutoff") from exc


class ResearchState(StrictModel):
    schema_version: int
    runner_version: int
    conversation_id: Identifier
    task_id: Identifier
    workspace_id: Identifier
    revision: Count
    attempt_id: Identifier
    original_question: Text
    research_goal: Text
    companies: list[Text]
    dimensions: list[Text]
    cutoff_date: str | None
    selected_role: Literal["chief", "librarian", "analyst", "industry", "reviewer"]
    model_id: Text
    effective_config: dict[str, JsonValue]
    config_fingerprint: Digest
    status: TaskStatus
    outcome: Literal["complete", "partial"] | None = None
    checkpoint_id: Identifier
    last_completed_node: Node | None
    next_node: Node | None
    round_index: Count
    graph_checkpoint_ref: Identifier | None = None
    invalidated_artifacts: dict[Identifier, str] = Field(default_factory=dict)
    assignment_receipts: dict[Identifier, AssignmentReceipt] = Field(default_factory=dict)
    plan: ResearchPlan
    manifest: dict[Identifier, ArtifactEntry] = Field(default_factory=dict)
    citation_registry: dict[Identifier, Digest] = Field(default_factory=dict)
    import_provenance: list[dict[str, JsonValue]] = Field(default_factory=list)
    report_artifact_id: Identifier | None = None
    budget: BudgetState
    can_resume: bool
    reason_code: Identifier
    public_message: Text
    safe_next_action: Text
    last_error: FailureInfo | None = None
    attempts: list[Attempt]
    resume_requests: list[ResumeRequest] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_state(self):
        numbers = []
        for citation in self.citation_registry:
            if not re.fullmatch(r"E[1-9][0-9]*", citation):
                raise ValueError("Invalid research citation")
            numbers.append(int(citation[1:]))
        if sorted(numbers) != list(range(1, len(numbers) + 1)) or len(set(self.citation_registry.values())) != len(numbers):
            raise ValueError("Research citations must be contiguous and unique")
        if self.schema_version != SCHEMA_VERSION or self.runner_version != RUNNER_VERSION:
            raise ValueError("Unsupported research version")
        if self.revision == 0 and self.workspace_id != self.task_id:
            raise ValueError("Initial workspace identity must be task identity")
        if self.next_node not in NODE_EDGES[self.last_completed_node]:
            raise ValueError("Next node is not an actual graph branch")
        if self.status != "completed" and self.next_node is None:
            raise ValueError("Unfinished task requires a recorded next node")
        if self.round_index >= max(1, self.budget.limits.max_retrieval_rounds):
            raise ValueError("Execution round exceeds frozen limit")
        if self.cutoff_date is not None:
            _date(self.cutoff_date)
        _validate_config(self.effective_config)
        if self.config_fingerprint != config_fingerprint(self.effective_config):
            raise ValueError("Effective config fingerprint mismatch")
        if self.effective_config.get("model_id", self.model_id) != self.model_id:
            raise ValueError("Model identity disagrees with effective config")
        for key, limit in (("multi_agent_max_llm_calls", self.budget.limits.max_calls),
                           ("max_retrieval_rounds", self.budget.limits.max_retrieval_rounds),
                           ("max_retries", self.budget.limits.max_retries),
                           ("reserved_final_calls", self.budget.limits.reserved_final_calls)):
            if key in self.effective_config and (type(self.effective_config[key]) is not int or self.effective_config[key] != limit):
                raise ValueError("Effective config and budget limits disagree")
        _unique(self.companies, "companies")
        _unique(self.dimensions, "dimensions")
        ids = [item.id for item in self.plan.items]
        _unique(ids, "plan item IDs")
        items = {item.id: item for item in self.plan.items}
        _acyclic({item.id: item.dependencies for item in self.plan.items})
        revisions = [change.revision for change in self.plan.change_log]
        if revisions != sorted(set(revisions)) or (revisions[-1] if revisions else 0) != self.plan.plan_revision:
            raise ValueError("Plan revision/change log mismatch")
        if self.plan.items and self.plan.plan_revision == 0:
            raise ValueError("Nonempty plan requires a logged revision")
        for change in self.plan.change_log:
            if set(change.item_ids) - items.keys():
                raise ValueError("Plan change references missing items")
        for key, artifact in self.manifest.items():
            if key != artifact.artifact_id or (artifact.plan_item_id not in items and not (artifact.type in {"operation_output", "graph_checkpoint"} and artifact.plan_item_id is None)):
                raise ValueError("Manifest key/owner mismatch")
        if self.graph_checkpoint_ref is not None and (self.graph_checkpoint_ref not in self.manifest or self.manifest[self.graph_checkpoint_ref].type != "graph_checkpoint"):
            raise ValueError("Missing graph checkpoint artifact")
        if set(self.invalidated_artifacts) - self.manifest.keys():
            raise ValueError("Unknown invalidated artifact")
        indexed_uids = {entry.evidence_uid for entry in self.manifest.values() if entry.evidence_uid is not None}
        if set(self.citation_registry.values()) - indexed_uids:
            raise ValueError("Citation registry references evidence absent from manifest")
        _acyclic({key: artifact.artifact_dependencies for key, artifact in self.manifest.items()})
        for item in items.values():
            if item.company is not None and item.company not in self.companies:
                raise ValueError("Plan company outside scope")
            if item.dimension is not None and item.dimension not in self.dimensions:
                raise ValueError("Plan dimension outside scope")
            for refs, types in ((item.evidence_refs, {"evidence"}), (item.gap_refs, {"gap", "question"}),
                                (item.result_refs, {"note", "query_result", "draft", "final_result"})):
                for ref in refs:
                    if ref not in self.manifest or self.manifest[ref].type not in types:
                        raise ValueError("Missing or wrongly typed artifact reference")
            for cell in item.coverage_cells:
                if (cell.company != item.company or any(ref not in self.manifest
                        or self.manifest[ref].type != "evidence" for ref in cell.evidence_refs)):
                    raise ValueError("Coverage cell owner/reference mismatch")
                if cell.status == "satisfied" and not any(self.manifest[r].available for r in cell.evidence_refs):
                    raise ValueError("Satisfied coverage has no available evidence")
            unmet = any(items[dep].status != "completed" for dep in item.dependencies)
            if item.dependency_policy == "results_with_gaps":
                unmet = any(not any(self.manifest.get(r) and self.manifest[r].available for r in items[dep].result_refs) or (items[dep].status != "completed"
                            and not items[dep].gap_refs) for dep in item.dependencies)
                if item.status == "completed" and any(items[dep].status != "completed" for dep in item.dependencies):
                    if item.outcome != "partial" or not item.gap_refs:
                        raise ValueError("Partial dependencies require a limited comparison result")
            if unmet and (item.status in {"running", "completed"} or not (item.reason or "").strip()):
                raise ValueError("Unmet plan dependencies require a waiting reason")
            if item.status == "completed" and not any(self.manifest[ref].available for ref in [*item.result_refs, *item.evidence_refs]):
                raise ValueError("Completed item has no available artifact")
        _unique([a.attempt_id for a in self.attempts], "attempt IDs")
        if not self.attempts or self.attempts[-1].attempt_id != self.attempt_id or self.attempts[-1].status != self.status:
            raise ValueError("Current attempt/status mismatch")
        if (self.status in ACTIVE) != (self.attempts[-1].ended_revision is None):
            raise ValueError("Stopped attempts must have a closing revision")
        attempt_ids = {a.attempt_id for a in self.attempts}
        for attempt in self.attempts:
            if attempt.started_revision > self.revision or (attempt.ended_revision is not None
                    and not attempt.started_revision <= attempt.ended_revision <= self.revision):
                raise ValueError("Invalid attempt revision range")
            if attempt.error and attempt.error.attempt_id != attempt.attempt_id:
                raise ValueError("Attempt error identity mismatch")
        if any(a.status in ACTIVE or a.ended_revision is None for a in self.attempts[:-1]):
            raise ValueError("Historical attempts must be closed")
        if self.last_error and self.last_error.attempt_id not in attempt_ids:
            raise ValueError("Unknown last error attempt")
        errors = [a.error for a in self.attempts if a.error is not None]
        if (errors[-1] if errors else None) != self.last_error:
            raise ValueError("Last failure must agree with retained attempt history")
        if self.status == "failed" and self.attempts[-1].error is None:
            raise ValueError("Failed execution requires an attempt error")
        _unique([request.request_id for request in self.resume_requests], "resume request IDs")
        if any(request.attempt_id not in attempt_ids for request in self.resume_requests):
            raise ValueError("Unknown resume attempt")
        refs = []
        _unique([(r.operation_key or r.assignment_id, r.round_index, r.retry_index) for r in self.assignment_receipts.values()],
                "assignment settlements")
        for key, receipt in self.assignment_receipts.items():
            if key != receipt.receipt_id or receipt.attempt_id not in attempt_ids or receipt.plan_item_id not in items:
                raise ValueError("Receipt identity/owner mismatch")
            if (len(receipt.plan_item_ids) != len(set(receipt.plan_item_ids))
                    or set(receipt.plan_item_ids) - items.keys()
                    or receipt.plan_item_ids and receipt.plan_item_id not in receipt.plan_item_ids):
                raise ValueError("Receipt plan associations mismatch")
            if receipt.round_index > self.round_index:
                raise ValueError("Receipt is ahead of execution round")
            refs.extend(receipt.artifact_refs)
        for operation in self.budget.operations:
            if operation.attempt_id not in attempt_ids:
                raise ValueError("Unknown operation attempt")
            refs.extend(operation.artifact_refs)
        if set(refs) - self.manifest.keys():
            raise ValueError("Ledger/receipt references missing artifacts")
        if self.can_resume and (self.status not in {"interrupted", "blocked", "failed"} or self.next_node is None):
            raise ValueError("Only stopped tasks with an explicit next node can resume")
        if self.status in ACTIVE and self.next_node is None:
            raise ValueError("Active task requires an explicit next node")
        if self.status == "completed":
            report = self.manifest.get(self.report_artifact_id)
            if not report or report.type != "final_result" or not report.available or self.next_node is not None:
                raise ValueError("Completed task requires an available final report and no next node")
            owner = items[report.plan_item_id]
            if owner.status != "completed" or report.artifact_id not in owner.result_refs:
                raise ValueError("Final report must belong to a completed report item")
            unfinished = [i for i in items.values() if i.status != "completed"]
            if self.outcome == "complete" and (not items or unfinished):
                raise ValueError("Full outcome requires all plan criteria complete")
            if self.effective_config.get("publication_contract_version") == 1:
                from aika.research_publication import validate_publication_state
                validate_publication_state(self.model_dump(mode="json"))
            elif self.outcome == "partial" and (not unfinished or any(i.status != "blocked" or not i.gap_refs for i in unfinished)):
                raise ValueError("Partial outcome requires blocked items with explicit gaps")
            if self.outcome is None:
                raise ValueError("Completed task requires an outcome")
        elif self.outcome is not None:
            raise ValueError("Only completed tasks have an outcome")
        if self.status in {"interrupted", "blocked", "failed"} and not self.reason_code:
            raise ValueError("Stopped task requires a reason")
        if self.reason_code == "budget_exhausted" and self.budget.remaining_calls == 0 and self.can_resume:
            raise ValueError("Exhausted budget cannot be cleared by resume")
        return self

    @classmethod
    def initial(cls, *, conversation_id: str, task_id: str, question: str, model_id: str,
                effective_config: dict, budget_limits: BudgetLimits, research_goal: str | None = None,
                companies: list[str] | None = None, dimensions: list[str] | None = None,
                cutoff_date: str | None = None, selected_role: str = "chief"):
        config = freeze_effective_config({**effective_config, "model_id": model_id})
        attempt_id = uuid4().hex
        return cls(schema_version=SCHEMA_VERSION, runner_version=RUNNER_VERSION,
                   conversation_id=conversation_id, task_id=task_id, workspace_id=task_id,
                   revision=0, attempt_id=attempt_id, original_question=question,
                   research_goal=research_goal or question, companies=companies or [], dimensions=dimensions or [],
                   cutoff_date=cutoff_date, selected_role=selected_role, model_id=model_id,
                   effective_config=config, config_fingerprint=config_fingerprint(config), status="pending",
                   checkpoint_id=uuid4().hex, last_completed_node=None, next_node="plan", round_index=0,
                   plan=ResearchPlan(), budget=BudgetState(limits=budget_limits), can_resume=False,
                   reason_code="not_started", public_message="任务等待执行", safe_next_action="等待任务执行",
                   attempts=[Attempt(attempt_id=attempt_id, status="pending", started_revision=0)])


def revised(state: ResearchState, **changes) -> ResearchState:
    """Validated replacement; model_copy(update=...) alone bypasses validation."""
    return ResearchState.model_validate({**state.model_dump(mode="json"), **changes})


def transition(state: ResearchState, status: TaskStatus, *, reason_code: str,
               public_message: str, safe_next_action: str, can_resume: bool = False,
               error: FailureInfo | None = None) -> ResearchState:
    allowed = {"pending": {"running", "interrupted", "failed", "blocked"},
               "running": {"interrupted", "blocked", "failed"}}
    if status not in allowed.get(state.status, set()):
        raise StateConflict("Transition requires explicit resume or a completed report commit")
    revision = state.revision + 1
    attempts = [a.model_dump(mode="json") for a in state.attempts]
    attempts[-1].update(status=status, ended_revision=None if status in ACTIVE else revision,
                        error=error.model_dump(mode="json") if error else None)
    budget = state.budget.model_dump(mode="json")
    if status not in ACTIVE:
        for op in budget["operations"]:
            if op["attempt_id"] == state.attempt_id and op["status"] == "prepared":
                op.update(status="unknown", reason_code="operation_outcome_unknown",
                          safe_next_action="核对已保存成果；只读或模型操作可在剩余额度内显式重试")
    return revised(state, revision=revision, status=status, attempts=attempts, budget=budget, can_resume=can_resume,
                   reason_code=reason_code, public_message=public_message, safe_next_action=safe_next_action,
                   last_error=error.model_dump(mode="json") if error else state.model_dump(mode="json")["last_error"])


def resumed(state: ResearchState, *, request_id: str) -> ResearchState:
    if not state.can_resume or state.status not in {"interrupted", "blocked", "failed"}:
        raise StateConflict("Task is not resumable")
    attempt_id, revision = uuid4().hex, state.revision + 1
    return revised(state, revision=revision, attempt_id=attempt_id, status="running", can_resume=False,
                   reason_code="running", public_message="研究执行批次已继续", safe_next_action="等待执行结果",
                   attempts=[*[a.model_dump(mode="json") for a in state.attempts],
                             Attempt(attempt_id=attempt_id, status="running", started_revision=revision).model_dump(mode="json")],
                   resume_requests=[*[r.model_dump(mode="json") for r in state.resume_requests],
                                    ResumeRequest(request_id=request_id, expected_revision=state.revision,
                                                  expected_checkpoint_id=state.checkpoint_id,
                                                  attempt_id=attempt_id).model_dump(mode="json")])


def validate_successor(old: ResearchState, new: ResearchState, *, allow_resume: bool = False, source_invalidation: bool = False):
    frozen = ("schema_version", "runner_version", "conversation_id", "task_id", "workspace_id",
              "original_question", "research_goal", "selected_role",
              "model_id", "effective_config", "config_fingerprint")
    if any(getattr(old, name) != getattr(new, name) for name in frozen) or old.budget.limits != new.budget.limits:
        raise StateConflict("Frozen research identity/config/limits cannot change")
    if any(getattr(old, name) != getattr(new, name) for name in ("companies", "dimensions", "cutoff_date")):
        if old.plan.items or old.last_completed_node is not None or old.next_node != "plan" or not new.plan.items:
            raise StateConflict("Research scope can only bind with the first plan")
    if new.revision != old.revision + 1:
        raise StateConflict("Revision must advance exactly once")
    if allow_resume:
        if not old.can_resume or new.status != "running" or old.attempt_id == new.attempt_id:
            raise StateConflict("Resume requires a new attempt")
        if new.attempts[:-1] != old.attempts or new.resume_requests[:-1] != old.resume_requests:
            raise StateConflict("Resume must preserve attempt/request history")
    else:
        allowed = {"pending": {"pending", "running", "interrupted", "blocked", "failed"},
                   "running": {"running", "interrupted", "blocked", "completed", "failed"}}
        if new.status not in allowed.get(old.status, set()) or new.attempt_id != old.attempt_id:
            raise StateConflict("Inactive attempt or forbidden transition")
        if new.attempts[:-1] != old.attempts[:-1] or new.resume_requests != old.resume_requests:
            raise StateConflict("Historical attempts/requests are immutable")
        if new.attempts[-1].started_revision != old.attempts[-1].started_revision:
            raise StateConflict("Current attempt start revision is immutable")
    if new.round_index < old.round_index:
        raise StateConflict("Execution round cannot decrease")
    if any(getattr(new, k) != getattr(old, k) for k in ("last_completed_node", "next_node", "round_index")) and new.checkpoint_id == old.checkpoint_id:
        raise StateConflict("Execution position changes require a new checkpoint identity")
    for name in ("calls_reserved", "calls_used", "retrieval_rounds_started", "retries_started"):
        if getattr(new.budget, name) < getattr(old.budget, name):
            raise StateConflict("Cumulative budget cannot decrease")
    operations = {operation.operation_id: operation for operation in new.budget.operations}
    old_operation_ids = {operation.operation_id for operation in old.budget.operations}
    if any(o.attempt_id != new.attempt_id for o in new.budget.operations if o.operation_id not in old_operation_ids):
        raise StateConflict("New operations must belong to the active attempt")
    for operation in old.budget.operations:
        later = operations.get(operation.operation_id)
        if later is None or any(getattr(operation, k) != getattr(later, k)
                                for k in ("attempt_id", "kind", "calls_reserved", "input_hash", "operation_key", "owner_id", "node", "round_index", "role", "method", "retry_index")):
            raise StateConflict("Operation reservations cannot be removed or rewritten")
        if later.calls_used < operation.calls_used or (operation.status != "prepared" and later != operation):
            raise StateConflict("Settled/unknown operations cannot be rewritten")
        if later != operation and operation.attempt_id != new.attempt_id:
            raise StateConflict("Closed attempt operations cannot be settled by a new attempt")
    for key, artifact in old.manifest.items():
        if key not in new.manifest or artifact != new.manifest[key]:
            raise StateConflict("Existing artifact identities are immutable")
    if any(new.citation_registry.get(key) != value for key, value in old.citation_registry.items()):
        raise StateConflict("Existing research citations cannot be reassigned")
    if new.import_provenance[:len(old.import_provenance)] != old.import_provenance:
        raise StateConflict("Import provenance cannot be rewritten")
    for key, receipt in old.assignment_receipts.items():
        if new.assignment_receipts.get(key) != receipt:
            raise StateConflict("Saved query receipts are immutable")
    if any(receipt.attempt_id != new.attempt_id for key, receipt in new.assignment_receipts.items()
           if key not in old.assignment_receipts):
        raise StateConflict("New receipts must belong to the active attempt")
    if any(new.invalidated_artifacts.get(key) != value for key, value in old.invalidated_artifacts.items()):
        raise StateConflict("Source invalidation history cannot change")
    added_invalid = set(new.invalidated_artifacts) - set(old.invalidated_artifacts)
    if added_invalid and not source_invalidation:
        raise StateConflict("Source invalidation requires its dedicated transition")
    if source_invalidation:
        if old.budget != new.budget or old.assignment_receipts != new.assignment_receipts or old.citation_registry != new.citation_registry or new.round_index != old.round_index or new.status != "running":
            raise StateConflict("Source invalidation must preserve budget, receipts, citations and round")
        for key in added_invalid:
            entry = old.manifest.get(key)
            if entry is None or new.invalidated_artifacts[key] not in {"source_deleted", "source_unavailable"} or (not entry.source_dependencies and not set(entry.artifact_dependencies) & set(new.invalidated_artifacts)):
                raise StateConflict("Invalidation requires a source or dependency")
    affected = {entry.plan_item_id for key, entry in old.manifest.items() if key in added_invalid}
    for receipt in old.assignment_receipts.values():
        if set(receipt.artifact_refs) & added_invalid:
            affected.update(receipt.plan_item_ids or [receipt.plan_item_id])
    while True:
        expanded = affected | {item.id for item in old.plan.items if set(item.dependencies) & affected}
        if expanded == affected:
            break
        affected = expanded
    if source_invalidation and (old.status != "running" or not added_invalid or new.next_node != "summarize" or new.last_completed_node != "review"):
        raise StateConflict("Invalid source recovery transition")
    old_items = {item.id: item for item in old.plan.items}
    new_items = {item.id: item for item in new.plan.items}
    if old_items.keys() - new_items.keys() or any(new_items[k] != v for k, v in old_items.items() if v.status == "completed" and not (source_invalidation and k in affected and new_items[k].status == "blocked")):
        raise StateConflict("Saved/completed plan items cannot be removed or rewritten")
    if source_invalidation:
        for key, item in new_items.items():
            earlier = old_items.get(key)
            if earlier and any(getattr(item, name) != getattr(earlier, name) for name in
                               ("execution_count", "execution_keys", "attempted_inputs", "priority")):
                raise StateConflict("Source invalidation cannot rewrite execution history")
            if earlier and earlier.status == "completed" and item != earlier:
                if key not in affected or item.status != "blocked" or item.outcome is not None or not item.gap_refs or any(c.satisfied for c in item.completion_criteria):
                    raise StateConflict("Source loss must explicitly revoke affected completion with gaps")
            if any(set(cell.evidence_refs) & set(new.invalidated_artifacts) for cell in item.coverage_cells if cell.status == "satisfied"):
                raise StateConflict("Invalidated evidence cannot satisfy coverage")
    if new.plan.max_items != old.plan.max_items:
        raise StateConflict("Plan item limit is frozen")
    if old.plan.items and (new.plan.required_coverage != old.plan.required_coverage
                          or new.plan.success_criteria != old.plan.success_criteria
                          or new.plan.execution_limits != old.plan.execution_limits):
        raise StateConflict("Plan coverage requirements are frozen")
    if old.plan.items:
        for key, item in new_items.items():
            if key not in old_items:
                if item.kind != "supplement" or item.created_revision != new.plan.plan_revision:
                    raise StateConflict("Only evidence-driven supplements may extend an existing plan")
                continue
            earlier = old_items[key]
            frozen_item = ("goal", "company", "dimension", "kind", "parent_item_id", "created_revision",
                           "gap_key", "dependency_policy", "dependencies")
            definitions = lambda i: [(c.key, c.company, c.period, c.dimension, c.coverage, c.condition) for c in i.coverage_cells]
            if (any(getattr(item, k) != getattr(earlier, k) for k in frozen_item)
                    or definitions(item) != definitions(earlier)
                    or [(c.id, c.description) for c in item.completion_criteria]
                       != [(c.id, c.description) for c in earlier.completion_criteria]):
                raise StateConflict("Existing plan goals and coverage definitions are frozen")
    if new.plan != old.plan and (new.plan.plan_revision != old.plan.plan_revision + 1
            or new.plan.change_log[:-1] != old.plan.change_log):
        raise StateConflict("Plan updates require one logged revision")
    if allow_resume and any(getattr(new, key) != getattr(old, key) for key in
                            ("plan", "manifest", "assignment_receipts", "budget", "checkpoint_id",
                             "last_completed_node", "next_node", "round_index", "report_artifact_id", "graph_checkpoint_ref", "invalidated_artifacts")):
        raise StateConflict("Resume must preserve committed work and budget")


class ResearchView(StrictModel):
    can_resume: bool
    read_only: bool
    reason_code: str
    public_message: str
    safe_next_action: str


def readable_research(raw):
    """Validate a v1 read projection without converting its file or execution rights."""
    import copy
    if isinstance(raw, dict) and raw.get("schema_version") in {1, 2} and raw.get("runner_version") == 1:
        raw = copy.deepcopy(raw)
        raw["schema_version"] = SCHEMA_VERSION
        raw["runner_version"] = RUNNER_VERSION
        for operation in raw.get("budget", {}).get("operations", []):
            operation["status"] = {"reserved": "prepared", "completed": "succeeded"}.get(operation.get("status"), operation.get("status"))
    return ResearchState.model_validate(raw)


def inspect_research(turn: dict, *, conversation_id: str | None = None,
                     expected_config_fingerprint: str | None = None) -> tuple[ResearchState | None, ResearchView]:
    def view(code, message, action="保留原记录，导出可读成果后另建任务"):
        return None, ResearchView(can_resume=False, read_only=True, reason_code=code,
                                  public_message=message, safe_next_action=action)
    if "research" not in turn:
        return view("legacy_no_checkpoint", "旧任务没有执行检查点", "需要时重新提交新任务")
    raw = turn["research"]
    if not isinstance(raw, dict):
        return view("checkpoint_invalid", "研究状态必须是 JSON 对象，只能读取")
    if isinstance(raw, dict):
        for key, version, code in (("schema_version", SCHEMA_VERSION, "schema_incompatible"),
                                   ("runner_version", RUNNER_VERSION, "runner_incompatible")):
            if type(raw.get(key)) is int and raw[key] != version:
                return view("config_incompatible", "旧任务或研究状态版本不兼容，只能读取；可导出或选择成果另建任务")
    try:
        state = ResearchState.model_validate(raw)
        if (state.task_id != turn.get("task_id") or state.status != turn.get("status")
                or state.original_question != (turn.get("research_question") or turn.get("question"))
                or conversation_id is not None and state.conversation_id != conversation_id):
            raise ValueError("Turn identity mismatch")
    except (ValidationError, ValueError, TypeError):
        return view("checkpoint_invalid", "研究状态损坏或身份不一致，只能读取")
    if expected_config_fingerprint is not None and state.config_fingerprint != expected_config_fingerprint:
        return view("config_incompatible", "当前执行配置与冻结配置不兼容，只能读取", "恢复原配置或另建任务")
    return state, ResearchView(can_resume=state.can_resume, read_only=False,
                               reason_code="completed" if state.status == "completed" else state.reason_code,
                               public_message=state.public_message, safe_next_action=state.safe_next_action)


def role_step_id(attempt_id: str, stage: str, query_id: str, step_id: str) -> str:
    # Length prefixes keep arbitrary existing step strings unambiguous.
    values = (attempt_id, stage, query_id, step_id)
    if not all(isinstance(value, str) and value.strip() for value in values):
        raise ValueError("Role event requires attempt, stage, query and step identity")
    return "|".join(f"{len(value)}:{value}" for value in values)


def with_research_views(conversation: dict, *, expected_config_fingerprint: str | None = None) -> dict:
    """Derived read/export metadata, never written back or used as a checkpoint."""
    turns = []
    for turn in conversation.get("turns", []):
        _, view = inspect_research(turn, conversation_id=conversation.get("id"),
                                  expected_config_fingerprint=expected_config_fingerprint)
        turns.append({**turn, "recovery": view.model_dump(mode="json")})
    return {**conversation, "turns": turns}
