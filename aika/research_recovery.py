"""Local recovery inspection and public failure vocabulary; never opens services."""
from __future__ import annotations

from aika.research_graph_state import decode_graph_state
from aika.research_state import StrictModel, Identifier, Count, Node
from typing import Literal


def resume_enabled():
    """Deployment admission policy, deliberately outside frozen task config."""
    import os
    return os.getenv("QA_RESEARCH_RESUME_ENABLED", "false").strip().casefold() in {"1", "true", "yes", "on"}


def require_resume_enabled(task_id):
    if not resume_enabled():
        from aika.conversation_tasks import RecoveryServiceError
        raise RecoveryServiceError({"task_id": task_id, "failure": {
            "reason_code": "resume_disabled", "public_message": "研究继续功能暂未启用，已保存成果仍可查看和导出",
            "safe_next_action": "保留当前会话，待管理员启用恢复并重启服务后继续"}})


class RecoveryFailure(StrictModel):
    reason_code: Literal["generation_failed", "config_incompatible", "budget_exhausted", "source_unavailable", "source_deleted",
        "operation_outcome_unknown", "checkpoint_invalid", "legacy_no_checkpoint", "transient_error",
        "worker_start_failed", "recovery_write_failed"]
    public_message: str
    failure_stage: Node | None = None
    safe_next_action: str


class ResumeOperation(StrictModel):
    request_id: Identifier
    expected_checkpoint_id: Identifier
    expected_revision: Count
    attempt_id: Identifier | None
    outcome: Literal["started", "reused", "failed"]
    failure: RecoveryFailure | None = None


def resume_operations(turn):
    raw = turn.get("resume_operations", [])
    if type(raw) is not list:
        raise ValueError("Invalid recovery request history")
    operations = [ResumeOperation.model_validate(row).model_dump(mode="json", exclude_none=True) for row in raw]
    attempts = turn.get("research", {}).get("attempts", []) if isinstance(turn.get("research"), dict) else []
    attempt_ids = {row.get("attempt_id") for row in attempts if isinstance(row, dict) and isinstance(row.get("attempt_id"), str)} if isinstance(attempts, list) else set()
    seen = {}
    for operation in operations:
        identity = operation.get("attempt_id")
        if identity is not None and identity not in attempt_ids:
            raise ValueError("Unknown recovery attempt")
        binding = (operation["expected_checkpoint_id"], operation["expected_revision"], identity)
        previous = seen.setdefault(operation["request_id"], binding)
        if binding != previous:
            raise ValueError("Conflicting recovery request history")
    # Public failure wording comes from an allowlist, never arbitrary file text.
    for operation in operations:
        if failure := operation.get("failure"):
            failure.update(public_message=MESSAGES[failure["reason_code"]], safe_next_action=ACTIONS[failure["reason_code"]])
    return operations


def local_config_from_env():
    """Public, offline projection. No clients, credentials or service probing."""
    from aika.qa_config import QAConfig
    return QAConfig.from_env().public_values()


ACTIONS = {
    "generation_failed": "检查模型服务后，在剩余预算与重试上限内显式继续研究",
    "config_incompatible": "恢复原模型和执行配置，或保留成果后另建任务",
    "budget_exhausted": "已保留成果与缺口，请导出已有成果后另建任务",
    "source_unavailable": "检查资料服务和原资料版本后，使用新的请求 ID 再次继续",
    "source_deleted": "查看已保存缺口，选择有效资料另建任务",
    "operation_outcome_unknown": "核对知识库已有资料、原资料 ID 与版本，不要重复写入",
    "checkpoint_invalid": "保留文件供排查，可导出可读成果后另建任务",
    "legacy_no_checkpoint": "旧任务没有执行检查点，需要时重新提交新任务",
    "transient_error": "检查服务状态后，使用新的请求 ID 从已保存阶段继续",
    "worker_start_failed": "检查服务资源后，使用新的请求 ID 从原检查点继续",
    "recovery_write_failed": "检查本地存储，重启服务扫描原记录后再继续",
}
MESSAGES = {
    "generation_failed": "回答生成失败，已保留证据及已保存半稿，尚未完成核验",
    "config_incompatible": "执行配置或检查点版本不兼容",
    "budget_exhausted": "调用或上下文预算不足，已保留成果与缺口",
    "source_unavailable": "资料服务或来源版本暂时无法核验，已保留成果",
    "source_deleted": "来源已删除或失效，已保留成果与缺口",
    "operation_outcome_unknown": "操作结果尚未确认，请先核对已有资料",
    "checkpoint_invalid": "检查点损坏或无法安全解码，原文件已保留",
    "legacy_no_checkpoint": "旧任务没有执行检查点",
    "transient_error": "执行服务暂时不可用，已保留已提交成果",
    "worker_start_failed": "研究线程启动失败，原检查点已保留",
    "recovery_write_failed": "恢复状态保存失败，请检查存储后重启扫描",
}


def failure_info(error, stage=None):
    reason = getattr(error, "reason_code", "transient_error")
    if reason not in ACTIONS:
        reason = "transient_error"
    return {"reason_code": reason, "public_message": MESSAGES[reason],
            "failure_stage": stage, "safe_next_action": ACTIONS[reason]}


def read_graph_checkpoint(store, state):
    """Resolve only manifest-authorized objects, with the P7 closed DTO codec."""
    from aika.research_workspace import validate_component
    root = state.manifest[state.graph_checkpoint_ref]
    payload = store.workspace.read(state.conversation_id, state.task_id, root.content_hash)
    if type(payload) is not dict or type(payload.get("state")) is not dict:
        raise ValueError("Invalid graph root")
    if payload.get("last_completed_node") != state.last_completed_node:
        raise ValueError("Graph checkpoint stage mismatch")
    for field, value in list(payload["state"].items()):
        if isinstance(value, dict) and "graph_object_ref" in value:
            if set(value) != {"graph_object_ref", "content_hash"}:
                raise ValueError("Invalid graph object reference")
            key = value["graph_object_ref"]
            validate_component(key)
            entry = state.manifest.get(key)
            if (key not in root.artifact_dependencies or entry is None
                    or entry.type != "graph_checkpoint" or entry.content_hash != value["content_hash"]):
                raise ValueError("Graph reference outside checkpoint manifest")
            payload["state"][field] = store.workspace.read(state.conversation_id, state.task_id, entry.content_hash)
    return decode_graph_state(payload, task_id=state.task_id, config_fingerprint=state.config_fingerprint,
        checkpoint_id=state.checkpoint_id, next_node=state.next_node, round_index=state.round_index)


def local_resume_reason(store, state):
    """Return a local obstacle; online source validity is deliberately deferred."""
    if state.effective_config.get("p7_execution_enabled") or state.graph_checkpoint_ref:
        config = state.effective_config
        if config.get("answer_style_version") != 1 or config.get("session_context_version") != 1:
            return "config_incompatible"
        if config.get("selection_audit_version") == 1 and (
                config.get("final_selection_version") != 1 or config.get("publication_contract_version") != 1):
            return "config_incompatible"
        if not state.graph_checkpoint_ref:
            return "legacy_no_checkpoint"
        try:
            read_graph_checkpoint(store, state)
        except (ValueError, KeyError, TypeError, OSError, RecursionError):
            return "checkpoint_invalid"
        # p9/p10 changed execution/source semantics. Never infer a missing mode
        # or dataset identity, and never rewrite a historical fingerprint.
        config = state.effective_config
        if (config.get("mode") not in {"research", "demo"}
                or config.get("graph_backend") not in {"csv", "neo4j", "none"}
                or not config.get("data_version")):
            return "config_incompatible"
        # Publishing an already verified answer does not require a model call.
        if state.next_node != "publish" and state.budget.remaining_calls == 0:
            return "budget_exhausted"
    if state.next_node == "generate_answer":
        generations = [o for o in state.budget.operations if o.kind == "artifact" and o.node == "generate_answer"]
        if generations:
            key = generations[-1].operation_key
            latest = max((o for o in generations if o.operation_key == key), key=lambda o: o.retry_index)
            if latest.status in {"failed", "unknown"}:
                if state.budget.retries_started >= state.budget.limits.max_retries:
                    return "budget_exhausted"
                if latest.retry_index >= 1:
                    return "operation_outcome_unknown"
    if state.reason_code == "operation_outcome_unknown":
        return "operation_outcome_unknown"
    return None
