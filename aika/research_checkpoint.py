"""Checkpoint codec and incremental state updates, without a second state store."""
from __future__ import annotations

from typing import Any

from pydantic import Field, JsonValue

from aika.research_state import (
    ArtifactEntry, AssignmentReceipt, Identifier, Operation, ResearchState,
    StateConflict, StrictModel, revised, validate_successor,
)
from aika.research_workspace import decode_json, encode_json


class ResearchUpdates(StrictModel):
    # Identity/revision/ledger fields cannot be patched through this mapping.
    source_invalidation: bool = False
    research: dict[str, JsonValue] = Field(default_factory=dict)
    manifest_additions: dict[Identifier, ArtifactEntry] = Field(default_factory=dict)
    evidence_uids: list[str] = Field(default_factory=list)
    receipt_additions: dict[Identifier, AssignmentReceipt] = Field(default_factory=dict)
    operation_additions: list[Operation] = Field(default_factory=list)
    operation_settlements: list[Operation] = Field(default_factory=list)
    turn: dict[str, JsonValue] = Field(default_factory=dict)
    base_checkpoint_id: Identifier | None = None
    base_plan_revision: int | None = Field(default=None, ge=0)


PATCHABLE = {"graph_checkpoint_ref", "invalidated_artifacts", "plan", "companies", "dimensions", "cutoff_date", "import_provenance", "status", "outcome", "checkpoint_id", "last_completed_node", "next_node",
             "round_index", "report_artifact_id", "can_resume", "reason_code", "public_message",
             "safe_next_action", "last_error", "attempts"}
POSITION = {"checkpoint_id", "last_completed_node", "next_node", "round_index"}


def encode_checkpoint(state: ResearchState) -> bytes:
    return encode_json(ResearchState.model_validate(state).model_dump(mode="json"))


def decode_checkpoint(data: bytes, workspace=None) -> ResearchState:
    state = ResearchState.model_validate(decode_json(data))
    if workspace is not None:
        workspace.verify(state)
    return state


def merge_updates(current: ResearchState, updates: ResearchUpdates) -> ResearchState:
    if set(updates.research) - PATCHABLE or set(updates.turn) - {"answer", "result", "error"}:
        raise StateConflict("更新包含非执行字段或完整账本")
    if updates.base_checkpoint_id is not None and updates.base_checkpoint_id != current.checkpoint_id:
        raise StateConflict("执行阶段已变化")
    if updates.base_plan_revision is not None and updates.base_plan_revision != current.plan.plan_revision:
        raise StateConflict("研究计划已变化")
    if POSITION & updates.research.keys():
        if updates.base_checkpoint_id is None or updates.base_plan_revision is None:
            raise StateConflict("阶段提交必须声明来源检查点与计划 revision")
        if updates.research.get("checkpoint_id", current.checkpoint_id) == current.checkpoint_id:
            raise StateConflict("阶段提交必须创建新检查点")
        if not updates.source_invalidation and updates.research.get("last_completed_node") != current.next_node:
            raise StateConflict("阶段提交与当前执行位置不一致")
    if "plan" in updates.research and updates.base_plan_revision is None:
        raise StateConflict("计划更新必须声明来源计划 revision")
    manifest = dict(current.manifest)
    registry = dict(current.citation_registry)
    for uid in updates.evidence_uids:
        if len(uid) != 64 or any(ch not in "0123456789abcdef" for ch in uid):
            raise StateConflict("非法证据标识")
        if uid not in registry.values():
            registry[f"E{len(registry) + 1}"] = uid
    receipts = dict(current.assignment_receipts)
    for key, artifact in updates.manifest_additions.items():
        if key in manifest and manifest[key] != artifact:
            raise StateConflict("成果标识已存在")
        manifest[key] = artifact
    queries = {(r.operation_key or r.assignment_id, r.round_index, r.retry_index) for r in receipts.values()}
    for key, receipt in updates.receipt_additions.items():
        identity = (receipt.operation_key or receipt.assignment_id, receipt.round_index, receipt.retry_index)
        if key in receipts and receipts[key] == receipt:
            continue
        if key in receipts or identity in queries:
            raise StateConflict("查询已结算，拒绝重复或迟到成果")
        if current.next_node != "query_wave" or receipt.round_index != current.round_index:
            raise StateConflict("查询成果不属于当前执行阶段")
        receipts[key] = receipt
        queries.add(identity)
    operations = {op.operation_id: op for op in current.budget.operations}
    for operation in updates.operation_additions:
        if operation.operation_id in operations:
            raise StateConflict("操作已预占，不能再次执行")
        if operation.kind == "llm_call" and operation.status != "prepared":
            raise StateConflict("模型调用必须先预占")
        if operation.kind == "llm_call" and operation.role:
            limit = current.budget.limits
            reserved = 0 if operation.role == "answer" else (min(1, limit.reserved_final_calls) if operation.role == "summarizer" else limit.reserved_final_calls)
            if sum(op.calls_reserved for op in operations.values()) + operation.calls_reserved > limit.max_calls - min(limit.max_calls, reserved):
                raise StateConflict("budget_exhausted: 冻结答案预留不足")
        operations[operation.operation_id] = operation
    added_ids = {o.operation_id for o in updates.operation_additions}
    for operation in updates.operation_settlements:
        if operation.operation_id in added_ids:
            raise StateConflict("预占必须先于调用单独提交")
        old = operations.get(operation.operation_id)
        if old is None or old.status != "prepared" or operation.status == "prepared":
            raise StateConflict("操作不存在或已结算")
        operations[operation.operation_id] = operation
    ledger = list(operations.values())
    budget = {**current.budget.model_dump(mode="json"),
              "operations": [o.model_dump(mode="json") for o in ledger],
              "calls_reserved": sum(o.calls_reserved for o in ledger),
              "calls_used": sum(o.calls_used for o in ledger),
              "retrieval_rounds_started": sum(o.kind == "retrieval_round" for o in ledger),
              "retries_started": sum(o.kind == "retry" or (o.retry_index > 0 and o.kind in {"read", "llm_call"}) for o in ledger)}
    candidate = revised(current, **updates.research, revision=current.revision + 1,
                        manifest={k: v.model_dump(mode="json") for k, v in manifest.items()}, citation_registry=registry,
                        assignment_receipts={k: v.model_dump(mode="json") for k, v in receipts.items()},
                        budget=budget)
    validate_successor(current, candidate, source_invalidation=updates.source_invalidation)
    return candidate


def snapshot_updates(current: ResearchState, candidate: ResearchState, turn: dict[str, Any]) -> ResearchUpdates:
    """Compatibility bridge: a full P2 snapshot is still strict CAS, never rebased."""
    validate_successor(current, candidate)
    original = current.model_dump(mode="json")
    changes = {k: v for k, v in candidate.model_dump(mode="json").items()
               if k in PATCHABLE and v != original[k]}
    old_ops = {o.operation_id: o for o in current.budget.operations}
    return ResearchUpdates(
        research=changes, turn=turn,
        base_checkpoint_id=current.checkpoint_id, base_plan_revision=current.plan.plan_revision,
        manifest_additions={k: v for k, v in candidate.manifest.items() if k not in current.manifest},
        evidence_uids=[candidate.citation_registry[k] for k in sorted(candidate.citation_registry, key=lambda x: int(x[1:]))
                       if k not in current.citation_registry],
        receipt_additions={k: v for k, v in candidate.assignment_receipts.items() if k not in current.assignment_receipts},
        operation_additions=[o for o in candidate.budget.operations if o.operation_id not in old_ops],
        operation_settlements=[o for o in candidate.budget.operations if o.operation_id in old_ops and o != old_ops[o.operation_id]])
