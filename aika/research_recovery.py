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
    reason_code: Literal["config_incompatible", "budget_exhausted", "source_unavailable", "source_deleted",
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
    import os
    from aika.research_context import ContextBudget
    from aika.qa_engine import normalize_agent_runner, normalize_agent_max_steps, normalize_rerank_mode, normalize_contextualizer_mode
    values = {"agent_runner": normalize_agent_runner(os.getenv("QA_AGENT_RUNNER", "langgraph")),
              "enable_agent": os.getenv("QA_ENABLE_AGENT", "true").casefold() != "false",
              "agent_max_steps": normalize_agent_max_steps(os.getenv("QA_AGENT_MAX_STEPS", "4"))}
    values.update(rerank_mode=normalize_rerank_mode(os.getenv("QA_RERANK_MODE", "auto")),
                  contextualizer_mode=normalize_contextualizer_mode(os.getenv("QA_CONTEXTUALIZER_MODE", "auto")))
    integers = {"RAG_TOP_K": ("rag_top_k", 6), "SEMANTIC_TOP_K": ("semantic_top_k", 8),
        "QA_GRAPH_LIMIT": ("graph_limit", 50), "QA_RERANK_TOP_N": ("rerank_top_n", 12),
        "QA_EVIDENCE_TOP_N": ("evidence_top_n", 6), "QA_MULTI_AGENT_MAX_WORKERS": ("multi_agent_max_workers", 5),
        "QA_MULTI_AGENT_MAX_LLM_CALLS": ("multi_agent_max_llm_calls", 12),
        "QA_HISTORY_MAX_TURNS": ("history_max_turns", 3), "QA_HISTORY_MAX_CHARS": ("history_max_chars", 4000),
        "QA_HISTORY_SUMMARY_MAX_CHARS": ("history_summary_max_chars", 1600)}
    for env, (key, default) in integers.items():
        values[key] = int(os.getenv(env, str(default)))
    for env, key, default in (("QA_ENABLE_HYDE", "enable_hyde", True),
            ("QA_ENABLE_LLM_PLANNER", "enable_llm_planner", False),
            ("QA_ENABLE_LLM_CYPHER", "enable_llm_cypher", False),
            ("QA_HISTORY_COMPRESSION_ENABLED", "history_compression_enabled", True)):
        values[key] = os.getenv(env, str(default)).casefold() != "false"
    values["multi_agent_task_timeout_seconds"] = max(1.0, float(os.getenv("QA_MULTI_AGENT_TASK_TIMEOUT_SECONDS", "90")))
    budget = ContextBudget.from_env() or ContextBudget(32768, max(4096, int(os.getenv("LLM_MAX_TOKENS", "4096"))), 1024, 2048)
    values.update(context_window=budget.window, context_output_reserve=budget.output_reserve,
                  context_overhead=budget.overhead, context_margin=budget.safety_margin)
    model = os.getenv("LLM_MODEL", "")
    key = os.getenv("LLM_API_KEY", "").strip()
    configured = key and key.casefold() not in {"replace-me", "changeme", "your-api-key"} and os.getenv("LLM_BASE_URL", "").rstrip("/") and model
    values["model_id"] = model if configured else "offline"
    return values


ACTIONS = {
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
        if not state.graph_checkpoint_ref:
            return "legacy_no_checkpoint"
        try:
            read_graph_checkpoint(store, state)
        except (ValueError, KeyError, TypeError, OSError, RecursionError):
            return "checkpoint_invalid"
        # Publishing an already verified answer does not require a model call.
        if state.next_node != "publish" and state.budget.remaining_calls == 0:
            return "budget_exhausted"
    if state.reason_code == "operation_outcome_unknown":
        return "operation_outcome_unknown"
    return None
