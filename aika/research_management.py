"""Durable management receipts; reconciliation never executes external writes."""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy

from aika.conversation_store import ConversationConflictError, conversation_locked, now_iso

UNKNOWN_ACTION = "打开知识库，核对资料 ID、版本、标题和处理状态；确认现有结果后，再从正常资料管理入口显式重试"


def operation_kind(question):
    if any(word in question for word in ("重试", "重新处理")):
        return "knowledge_retry"
    if any(word in question for word in ("保存", "收录", "存入", "存到", "加入", "添加", "入库")):
        return "knowledge_create"
    if any(word in question for word in ("删除", "移除")):
        return "knowledge_delete"
    return "knowledge_read"


def initial_ledger():
    return {"version": 1, "operations": [], "can_resume": False}


@conversation_locked
def _change(store, conversation_id, task_id, change, *, require_active=False):
    conversation, path = store._load_with_path(conversation_id)
    turn = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
    if require_active and turn.get("status") not in {"pending", "running"}:
        raise ConversationConflictError("资料管理执行已停止")
    ledger = deepcopy(turn.get("management_ledger"))
    if not isinstance(ledger, dict) or ledger.get("version") != 1:
        raise ConversationConflictError("旧资料任务缺少恢复凭据，请查看资料后重新提交")
    result = change(ledger, turn)
    turn["management_ledger"] = ledger
    conversation["updated_at"] = now_iso()
    store._write(path, conversation)
    return deepcopy(result)


class ManagementLedger:
    def __init__(self, store, conversation_id, task_id):
        self.store, self.cid, self.tid = store, conversation_id, task_id

    def _change(self, change, **kwargs):
        return _change(self.store, self.cid, self.tid, change, **kwargs)

    def prepare(self, question):
        kind = operation_kind(question)
        input_hash = hashlib.sha256(question.encode()).hexdigest()
        key = hashlib.sha256(json.dumps([self.tid, "management", "management/0", input_hash, kind],
                                       separators=(",", ":")).encode()).hexdigest()
        def update(ledger, turn):
            existing = next((o for o in ledger["operations"] if o["operation_key"] == key), None)
            if existing:
                if existing["status"] == "succeeded":
                    return existing
                raise ConversationConflictError("资料操作结果不明，请先查看知识库核对，禁止自动重复写入")
            if turn.get("status") not in {"pending", "running"}:
                raise ConversationConflictError("资料管理执行已停止")
            doc_id = re.search(r"\b[0-9a-f]{32}\b", question)
            quoted = re.search(r'[“"](.+?)[”"]', question, re.S)
            url = re.search(r"https?://[^\s，。；）)]+", question)
            content = (url.group() if url else quoted.group(1) if quoted else None) if kind == "knowledge_create" else None
            operation = {"operation_key": key, "operation_id": key + ".r0", "retry_index": 0,
                         "kind": kind, "status": "prepared", "input_hash": input_hash,
                         "document_id": doc_id.group() if doc_id else None, "expected_version": None,
                         "content_hash": hashlib.sha256(content.encode()).hexdigest() if content else None, "retry_count": 0, "reason_code": None,
                         "safe_next_action": UNKNOWN_ACTION, "output": None}
            ledger["operations"].append(operation)
            return operation
        return self._change(update)

    def receipt(self, key, result, document):
        """Save only public output and service-provided receipt metadata."""
        def update(ledger, turn):
            operation = next(o for o in ledger["operations"] if o["operation_key"] == key)
            if operation["status"] == "succeeded":
                return operation
            if turn.get("status") not in {"pending", "running"}:
                raise ConversationConflictError("资料管理执行已停止")
            if operation["status"] != "prepared":
                raise ConversationConflictError("资料操作执行已关闭")
            operation.update(status="succeeded", output={"answer": result.get("answer", ""),
                "knowledge_document": document}, processing_state=(document or {}).get("status"))
            if document:
                operation.update(document_id=document.get("document_id"),
                    expected_version=document.get("pending_version") or document.get("active_version") or document.get("version"),
                    content_hash=document.get("content_hash") or operation.get("content_hash"))
            return operation
        return self._change(update)

    def capture_target(self, key, service):
        """Capture an explicit reprocess target before issuing its write."""
        operation = next(o for o in self.store.task(self.cid, self.tid)["management_ledger"]["operations"]
                         if o["operation_key"] == key)
        if operation["kind"] != "knowledge_retry" or not operation.get("document_id"):
            return
        document = service.get(operation["document_id"])
        version = document.get("pending_version") or document.get("active_version") or document.get("version")
        if not version:
            raise ConversationConflictError("无法确认资料版本，请查看知识库后显式重试")
        def update(ledger, turn):
            current = next(o for o in ledger["operations"] if o["operation_key"] == key)
            if current["status"] != "prepared":
                raise ConversationConflictError("资料操作执行已关闭")
            current.update(expected_version=version, content_hash=document.get("content_hash"))
            return current
        self._change(update, require_active=True)

    def fail_before_write(self, key, reason_code):
        """A failed preflight is known to precede the mutating handler."""
        def update(ledger, turn):
            operation = next(o for o in ledger["operations"] if o["operation_key"] == key)
            if operation["status"] != "prepared":
                raise ConversationConflictError("资料操作执行已关闭")
            operation.update(status="failed", reason_code=reason_code,
                             safe_next_action="查看原资料 ID 与版本，检查资料服务后再显式重试")
            return operation
        return self._change(update, require_active=True)

    def interrupt(self):
        def update(ledger, turn):
            for operation in ledger["operations"]:
                if operation["status"] == "prepared":
                    operation.update(status="unknown", reason_code="operation_outcome_unknown",
                                     safe_next_action=UNKNOWN_ACTION)
            reason = "operation_outcome_unknown" if any(o["status"] == "unknown" for o in ledger["operations"]) else "source_unavailable"
            ledger.update(can_resume=False, reason_code=reason, safe_next_action=UNKNOWN_ACTION)
            return ledger
        return self._change(update)

    def reconcile(self, service):
        """Read current service state; never call create/retry/delete/start."""
        task = self.store.task(self.cid, self.tid)
        ledger = task.get("management_ledger")
        if not isinstance(ledger, dict) or ledger.get("version") != 1 or not ledger.get("operations"):
            return {"can_resume": False, "reason_code": "checkpoint_invalid",
                    "safe_next_action": "旧任务缺少恢复凭据，请查看知识库核对资料后重新提交"}
        if ledger.get("reconciliation_failures", 0) >= 2:
            return ledger["reconciliation"]
        operation = ledger["operations"][-1]
        outcome = {"can_resume": False, "reason_code": "operation_outcome_unknown", "state": "blocked",
                   "safe_next_action": UNKNOWN_ACTION}
        doc_id, version = operation.get("document_id"), operation.get("expected_version")
        try:
            if operation["status"] == "succeeded" and operation["kind"] in {"knowledge_read", "knowledge_delete"}:
                outcome.update(state="saved", reason_code=None, output=operation["output"], safe_next_action="查看已保存结果")
            elif doc_id and version:
                document = service.get(doc_id, include_deleted=True, version=version)
                if document.get("deleted_at"):
                    outcome.update(reason_code="source_deleted", safe_next_action="资料已删除，请查看知识库并选择其他资料")
                elif document.get("status") == "ready" and document.get("active_version") == version:
                    outcome.update(state="ready", reason_code=None, document_id=doc_id, expected_version=version,
                                   safe_next_action="复用该 ID 和版本的现有资料")
                elif document.get("status") in {"received", "processing"} and document.get("pending_version") == version:
                    outcome.update(state="processing", reason_code=None, document_id=doc_id, expected_version=version,
                                   safe_next_action="仅查看并跟踪该版本处理状态")
                elif document.get("status") == "failed" and document.get("pending_version") == version:
                    outcome.update(reason_code="source_unavailable", document_id=doc_id, expected_version=version,
                                   safe_next_action=f"在知识库查看资料 {doc_id}，确认后点击原 ID 的重新处理入口")
                else:
                    outcome.update(reason_code="source_unavailable", safe_next_action="资料版本已变化，请核对原 ID 与期望版本后选择资料")
            elif doc_id:
                # Without a saved version, current status cannot prove the old write.
                document = service.get(doc_id, include_deleted=True)
                outcome["candidate_documents"] = [{"document_id": doc_id,
                    "version": document.get("pending_version") or document.get("active_version")}]
                if document.get("deleted_at"):
                    outcome.update(reason_code="source_deleted", safe_next_action="资料已删除，请查看知识库核对")
            elif operation.get("content_hash"):
                # A single candidate still cannot prove intent/metadata/version equality.
                candidates = service.find_by_content_hash(operation["content_hash"])
                outcome["candidate_documents"] = [{"document_id": d["document_id"], "version": d["version"]} for d in candidates]
        except KeyError:
            # get(version=...) can also mean an absent version of a live ID.
            try:
                current = service.get(doc_id, include_deleted=True)
                deleted = bool(current.get("deleted_at"))
                outcome.update(reason_code="source_deleted" if deleted else "source_unavailable",
                    safe_next_action="资料不存在、已删除或期望版本不可用，请查看知识库核对原 ID 与版本")
            except KeyError:
                outcome.update(reason_code="source_deleted", safe_next_action="资料不存在或已删除，请查看知识库核对")
            except Exception:
                outcome.update(reason_code="transient_error", safe_next_action="检查资料服务连接后再次核对，不要重复新增或重处理")
        except Exception:
            outcome.update(reason_code="transient_error", safe_next_action="检查资料服务连接后再次核对，不要重复新增或重处理")
        def update(current, turn):
            if current["operations"][-1] != operation:
                raise ConversationConflictError("资料操作状态已变化，请重新核对")
            if outcome["reason_code"] == "transient_error":
                failures = current.get("reconciliation_failures", 0) + 1
                current["reconciliation_failures"] = failures
                outcome["retry_count"] = failures - 1
                if failures >= 2:
                    outcome["safe_next_action"] = "状态查询已用完一次重试；请检查资料服务并在知识库手动核对原 ID 和版本，禁止重复写入"
            current["reconciliation"] = outcome
            current.update(can_resume=False, reason_code=outcome["reason_code"], safe_next_action=outcome["safe_next_action"])
            if outcome["state"] == "blocked" and turn.get("status") != "completed":
                turn.update(status="blocked", error=outcome["safe_next_action"])
            return outcome
        return self._change(update)
