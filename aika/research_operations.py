"""Durable operation identity and pre-request reservation for a single task."""
from __future__ import annotations
from dataclasses import asdict, is_dataclass
from aika.research_checkpoint import ResearchUpdates
from aika.research_plan import digest
from aika.research_state import ArtifactEntry, AssignmentReceipt, Operation
from aika.task_lifecycle import require_execution_active


class OperationBlocked(RuntimeError):
    def __init__(self, reason_code, message, safe_next_action="查看已保存成果及操作状态后决定是否重试"):
        super().__init__(message)
        self.reason_code, self.safe_next_action = reason_code, safe_next_action


class ExecutionStopped(OperationBlocked):
    """Cancellation/stale attempt, distinct from damaged checkpoints."""

    def __init__(self, kind, message):
        super().__init__('transient_error' if kind == 'cancelled' else 'checkpoint_invalid', message)
        self.kind = kind


def operation_key(task_id, owner_id, node, round_index, input_hash, kind):
    return digest([task_id, owner_id, node, round_index, input_hash, kind])


def pack_output(value):
    if is_dataclass(value):
        return {"value_type": type(value).__name__, "value": asdict(value)}
    return {"value_type": "json", "value": value}


def unpack_output(payload):
    if payload["value_type"] in {"ChatTextResult", "ChatStreamChunk"}:
        from aika.llm_client import ChatTextResult, ChatStreamChunk
        return {"ChatTextResult": ChatTextResult, "ChatStreamChunk": ChatStreamChunk}[payload["value_type"]](**payload["value"])
    return payload["value"]


class DurableOperationAdapter:
    def __init__(self, runtime):
        self.runtime = runtime

    def prepare(self, kind, owner_id, node, round_index, payload, role="", method="", calls_reserved=0):
        require_execution_active()
        r = self.runtime
        with r.lock:
            if r.fatal_error is not None:
                raise r.fatal_error
            state = r.state()
            if state.attempt_id != r.attempt_id or state.status not in {"pending", "running"}:
                raise OperationBlocked("checkpoint_invalid", "执行批次已失效")
            fingerprint = digest(payload)
            key = operation_key(r.tid, owner_id, node, round_index, fingerprint, kind)
            previous = [o for o in state.budget.operations if o.operation_key == key]
            if previous:
                latest = max(previous, key=lambda o: o.retry_index)
                if kind == "retrieval_round":
                    return latest
                if latest.status == "succeeded":
                    if kind not in {"retrieval_round"}:
                        self.output(latest)  # Validate receipt bytes and live sources before reuse.
                    return latest
                if latest.status == "prepared":
                    raise OperationBlocked("operation_outcome_unknown", "操作仍在执行或结果未确认，不能重复发出请求")
                if kind not in {"read", "llm_call", "artifact"} or latest.retry_index >= 1:
                    raise OperationBlocked("operation_outcome_unknown", "操作不能自动重做或已达到重试上限")
            retry = len(previous)
            if retry and state.budget.retries_started >= state.budget.limits.max_retries:
                raise OperationBlocked("budget_exhausted", "重试预算已用尽，已保留已有成果")
            reserve = 0 if role == "answer" else min(state.budget.limits.max_calls,
                min(1, state.budget.limits.reserved_final_calls) if role == "summarizer" else state.budget.limits.reserved_final_calls)
            if calls_reserved and state.budget.remaining_calls - calls_reserved < reserve:
                raise OperationBlocked("budget_exhausted", "模型调用预算不足，已保留已有成果")
            op = Operation(operation_id=key + '.r' + str(retry), operation_key=key,
                attempt_id=r.attempt_id, kind=kind, status="prepared", owner_id=owner_id,
                node=node, round_index=round_index, role=role, method=method,
                input_hash=fingerprint, retry_index=retry, calls_reserved=calls_reserved)
            r.commit(ResearchUpdates(operation_additions=[op]))
            return op

    def output(self, operation):
        r = self.runtime
        if operation.status != "succeeded" or not operation.artifact_refs:
            raise OperationBlocked("checkpoint_invalid", "操作缺少完整已提交成果")
        try:
            return r.store.read_research_artifact(r.cid, r.tid, operation.artifact_refs[0], source_status=r.source_status)
        except Exception as exc:
            from aika.research_errors import propagate_persistence_control
            propagate_persistence_control(exc, r)
            from aika.research_workspace import WorkspaceError
            code = "checkpoint_invalid" if isinstance(exc, WorkspaceError) else ("source_deleted" if "source_deleted" in str(exc) else "source_unavailable")
            raise OperationBlocked(code, "已保存成果损坏或来源无法核验") from None

    def succeed(self, operation, payload, receipt=None):
        require_execution_active()
        r = self.runtime
        with r.lock:
            if r.fatal_error is not None:
                raise r.fatal_error
            current = r.state()
            if current.attempt_id != r.attempt_id or current.status not in {"pending", "running"}:
                raise OperationBlocked("checkpoint_invalid", "执行批次已失效，拒绝迟到成果")
            if operation.kind == "llm_call" and operation.owner_id in r.expired_queries:
                raise OperationBlocked("operation_outcome_unknown", "查询已超时，拒绝迟到模型结算")
            saved = next(o for o in current.budget.operations if o.operation_id == operation.operation_id)
            if saved.status == "succeeded":
                return saved
            if saved.status != "prepared":
                raise OperationBlocked("operation_outcome_unknown", "操作已关闭，拒绝迟到成果")
            content_hash = r.store.save_research_object(r.cid, r.tid, attempt_id=r.attempt_id, value=payload)
            key = 'operation-' + operation.operation_id
            owners = {i.id for i in current.plan.items}
            owner = operation.owner_id if operation.owner_id in owners else (next(iter(owners), None))
            from aika.research_runtime import source_dependencies
            sources = source_dependencies(payload)
            if r.session:
                for entry in r.session.artifacts.manifest.values():
                    sources.extend(entry.source_dependencies)
            entry = ArtifactEntry(artifact_id=key, content_hash=content_hash, type="operation_output",
                plan_item_id=owner, stage=operation.node, source_dependencies=list({s.model_dump_json(): s for s in sources}.values()))
            settled = Operation.model_validate({**operation.model_dump(), "status": "succeeded",
                "calls_used": operation.calls_reserved, "artifact_refs": [key]})
            receipts = {}
            if receipt is not None:
                data = receipt.model_dump() if hasattr(receipt, 'model_dump') else dict(receipt)
                data['artifact_refs'] = [key]
                receipt = AssignmentReceipt.model_validate(data)
                receipts[receipt.receipt_id] = receipt
            r.commit(ResearchUpdates(manifest_additions={key: entry}, operation_settlements=[settled], receipt_additions=receipts))
            return settled

    def fail(self, operation, reason_code="transient_error", unknown=False, receipt=None):
        require_execution_active()
        r = self.runtime
        with r.lock:
            if r.fatal_error is not None:
                raise r.fatal_error
            current = r.state()
            if current.attempt_id != r.attempt_id or current.status not in {"pending", "running"}:
                raise OperationBlocked("checkpoint_invalid", "执行批次已失效，拒绝迟到结算")
            saved = next(o for o in current.budget.operations if o.operation_id == operation.operation_id)
            if saved.status != "prepared":
                return saved
            settled = Operation.model_validate({**operation.model_dump(), "status": "unknown" if unknown else "failed",
                "reason_code": reason_code, "safe_next_action": "保留已有成果；检查服务后在剩余预算内最多重试一次"})
            receipts = {} if receipt is None else {receipt.receipt_id: receipt}
            r.commit(ResearchUpdates(operation_settlements=[settled], receipt_additions=receipts))
            return settled

    def begin_round(self, round_index):
        op = self.prepare('retrieval_round', 'task', 'query_wave', round_index, {'round': round_index})
        if op.status == 'prepared':
            # Round start itself is the committed local operation, before any reads.
            done = Operation.model_validate({**op.model_dump(), 'status': 'succeeded'})
            self.runtime.commit(ResearchUpdates(operation_settlements=[done]))
            return done
        return op
