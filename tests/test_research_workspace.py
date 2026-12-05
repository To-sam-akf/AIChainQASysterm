"""P3 storage and fault injection: local temp directories, no external services."""
from concurrent.futures import ThreadPoolExecutor
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import threading
from uuid import uuid4

import pytest

from aika import research_workspace as ws
from aika.conversation_store import (
    ConversationConflictError, ConversationNotFoundError, ConversationStore,
    InvalidConversationError, ResearchRevisionConflict,
)
from aika.research_checkpoint import ResearchUpdates, decode_checkpoint, encode_checkpoint
from aika.research_state import ResearchState, revised, transition
from tests.test_research_state import initial, seeded, turn_for


def make_store(directory):
    store = ConversationStore(directory)
    cid = store.create()["id"]
    start = initial(cid)
    store.begin_task(cid, turn_for(start))
    active = transition(start, "running", reason_code="running", public_message="研究进行中",
                        safe_next_action="等待研究完成")
    store.commit_research(cid, start.task_id, active, attempt_id=start.attempt_id, expected_revision=0)
    return store, cid, active


def current(store, cid):
    return ResearchState.model_validate(store.task(cid, "task")["research"])


def plan_patch(state):
    return {"plan_revision": state.plan.plan_revision + 1,
            "items": [{"id": "a", "goal": "核对公司原文", "company": "A公司", "dimension": "business",
                       "completion_criteria": [{"id": "source", "description": "有充分证据"}]}],
            "change_log": [{"revision": 1, "reason": "初始规划", "item_ids": ["a"]}]}


def stage(store, cid, state, completed, next_node, **changes):
    return store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
        updates=ResearchUpdates(base_checkpoint_id=state.checkpoint_id,
            base_plan_revision=state.plan.plan_revision,
            research={"checkpoint_id": uuid4().hex, "last_completed_node": completed,
                      "next_node": next_node, **changes}))


def query_store(directory):
    store, cid, state = make_store(directory)
    stage(store, cid, state, "plan", "dispatch", plan=plan_patch(state))
    state = current(store, cid)
    stage(store, cid, state, "dispatch", "query_wave")
    return store, cid, current(store, cid)


def operation(state, key):
    return {"operation_id": key, "attempt_id": state.attempt_id, "kind": "llm_call",
            "status": "prepared", "calls_reserved": 1, "calls_used": 0, "input_hash": "a" * 64}


def artifact(key, digest):
    return {"artifact_id": key, "content_hash": digest, "type": "query_result",
            "plan_item_id": "a", "stage": "query_wave"}


def receipt(state, key, **changes):
    return {"receipt_id": key, "assignment_id": key, "attempt_id": state.attempt_id,
            "plan_item_id": "a", "round_index": state.round_index, "query_hash": "b" * 64,
            "status": "completed", "artifact_refs": [key], **changes}


def test_objects_are_canonical_immutable_and_codec_is_strict(tmp_path):
    workspace = ws.ResearchWorkspace(tmp_path)
    value = {"正文": "证据", "b": [1, True, None, 1.5]}
    digest = workspace.put("conversation", "task", value)
    path = workspace.object_path("conversation", "task", digest)
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    assert digest == hashlib.sha256(before[0]).hexdigest()
    assert workspace.put("conversation", "task", dict(reversed(list(value.items())))) == digest
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert workspace.read("conversation", "task", digest) == value
    for bad in ({1: "x"}, {"x": float("nan")}, {"x": float("inf")}, (1,), object()):
        with pytest.raises((ValueError, TypeError)):
            workspace.put("conversation", "task", bad)
    for bad in (b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}', b'{"a":'):
        with pytest.raises(ValueError):
            ws.decode_json(bad)
    state = initial()
    assert decode_checkpoint(encode_checkpoint(state), workspace) == state
    path.write_bytes(b"corrupt")
    with pytest.raises(ws.WorkspaceError, match="哈希"):
        workspace.put("conversation", "task", value)
    assert path.read_bytes() == b"corrupt"


@pytest.mark.parametrize("identifier", [".", "..", "../escape", "/tmp/escape", "x/y", "x\\y", "", "a" * 161])
def test_workspace_and_store_reject_unsafe_components(tmp_path, identifier):
    with pytest.raises(ws.WorkspaceError):
        ws.ResearchWorkspace(tmp_path).put("cid", identifier, {})
    with pytest.raises(InvalidConversationError):
        ConversationStore(tmp_path).get(identifier)


def test_workspace_rejects_symlinks_and_bad_hashes(tmp_path):
    workspace = ws.ResearchWorkspace(tmp_path / "conversations")
    outside = tmp_path / "outside"
    outside.mkdir()
    workspace.directory.mkdir()
    (workspace.directory / "workspaces").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ws.WorkspaceError, match="符号链接"):
        workspace.put("cid", "task", {})
    assert list(outside.iterdir()) == []
    for digest in ("../x", "A" * 64, "a" * 63):
        with pytest.raises(ws.WorkspaceError):
            workspace.read("cid", "task", digest)


def test_incremental_receipts_reservations_stage_merge_and_no_auto_completion(tmp_path, monkeypatch):
    store, cid, state = query_store(tmp_path)
    stage_delta = ResearchUpdates(base_checkpoint_id=state.checkpoint_id,
        base_plan_revision=state.plan.plan_revision,
        research={"checkpoint_id": "joined-wave", "last_completed_node": "query_wave",
                  "next_node": "graphrag_join"})
    # A realistic stale stage snapshot exists before callbacks commit their receipts.
    calls = []
    def callback(index):
        calls.append(index)  # External work completed once, outside any CAS retry.
        key = f"query-{index}"
        digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"query": index})
        store.reserve_research_operation(cid, "task", attempt_id=state.attempt_id, operation=operation(state, key))
        return store.save_research_receipt(cid, "task", attempt_id=state.attempt_id,
            receipt=receipt(state, key), artifacts={key: artifact(key, digest)})
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(callback, range(4)))
    after = current(store, cid)
    assert after.budget.calls_reserved == 4 and len(after.assignment_receipts) == 4
    assert after.plan.items[0].status == "pending"
    saved = store.merge_research_transition(cid, "task", attempt_id=state.attempt_id, updates=stage_delta)
    assert len(saved["research"]["assignment_receipts"]) == 4
    assert saved["research"]["budget"]["calls_reserved"] == 4 and sorted(calls) == list(range(4))
    with pytest.raises(ConversationConflictError):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id, updates=stage_delta)
    # Force a real competing commit between read and CAS; only the original delta is retried.
    original = store.commit_research_transition
    collided = False
    def race(*args, **kwargs):
        nonlocal collided
        if not collided:
            collided = True
            now = current(store, cid)
            original(cid, "task", attempt_id=state.attempt_id, expected_revision=now.revision,
                     updates=ResearchUpdates(operation_additions=[operation(state, "competing")]), events=[])
        return original(*args, **kwargs)
    monkeypatch.setattr(store, "commit_research_transition", race)
    store.reserve_research_operation(cid, "task", attempt_id=state.attempt_id, operation=operation(state, "retried"))
    assert current(store, cid).budget.calls_reserved == 6 and len(calls) == 4


def test_budget_cap_pre_reservation_settlement_and_stale_attempt(tmp_path):
    store, cid, state = query_store(tmp_path)
    op = operation(state, "op")
    store.reserve_research_operation(cid, "task", attempt_id=state.attempt_id, operation=op)
    settled = {**op, "status": "unknown"}
    store.settle_research_operation(cid, "task", attempt_id=state.attempt_id, operation=settled)
    for late in (op, {**op, "status": "succeeded", "calls_used": 1}):
        with pytest.raises(ConversationConflictError):
            store.settle_research_operation(cid, "task", attempt_id=state.attempt_id, operation=late)
    for index in range(7):
        store.reserve_research_operation(cid, "task", attempt_id=state.attempt_id,
                                         operation=operation(state, f"op-{index}"))
    with pytest.raises(ConversationConflictError):
        store.reserve_research_operation(cid, "task", attempt_id=state.attempt_id,
                                         operation=operation(state, "over-budget"))
    assert current(store, cid).budget.calls_reserved == 8
    # A new and settled operation in one transaction is not pre-reservation.
    with pytest.raises(ConversationConflictError):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(operation_additions=[operation(state, "combined")],
                operation_settlements=[{**operation(state, "combined"), "status": "succeeded", "calls_used": 1}]))
    store.interrupt_task(cid, "task", "停止")
    stopped = current(store, cid)
    resumed = store.resume_research_state(cid, "task", request_id="resume", expected_revision=stopped.revision,
                                         expected_checkpoint_id=stopped.checkpoint_id)
    with pytest.raises(ConversationConflictError):
        store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"late": True})
    with pytest.raises(ConversationConflictError):
        store.commit_research_transition(cid, "task", attempt_id=state.attempt_id,
            expected_revision=resumed["research"]["revision"], updates={}, events=[{"type": "answer_delta", "content": "late"}])
    assert current(store, cid).budget.calls_reserved == 8


@pytest.mark.parametrize("status", ["completed", "failed", "unknown"])
def test_receipt_duplicate_identity_and_timeout_late_result_rejected(tmp_path, status):
    store, cid, state = query_store(tmp_path)
    digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"saved": True})
    kwargs = {} if status == "completed" else {"status": status, "reason": "超时", "artifact_refs": []}
    saved = store.save_research_receipt(cid, "task", attempt_id=state.attempt_id,
        receipt=receipt(state, "query", **kwargs), artifacts={"query": artifact("query", digest)})
    before = store._new_path(cid).read_bytes()
    for key in ("renamed",):
        with pytest.raises(ConversationConflictError):
            store.save_research_receipt(cid, "task", attempt_id=state.attempt_id,
                receipt=receipt(state, key, assignment_id="query", artifact_refs=["query"]))
    assert store._new_path(cid).read_bytes() == before
    assert saved["research"]["plan"]["items"][0]["status"] == "pending"


@pytest.mark.parametrize("damage,reason", [("missing", "object_missing"), ("hash", "object_hash_mismatch"),
                                          ("json", "object_invalid_json")])
def test_corrupt_objects_block_resume_writes_and_export_reports_reason(tmp_path, damage, reason):
    store, cid, state = seeded(tmp_path)
    store.interrupt_task(cid, "task", "停止")
    state = current(store, cid)
    digest = state.manifest["ev-a"].content_hash
    path = store.workspace.object_path(cid, "task", digest)
    if damage == "missing":
        path.unlink()
    elif damage == "hash":
        path.write_bytes(b"broken")
    else:
        bad = b'{"truncated":'
        bad_hash = hashlib.sha256(bad).hexdigest()
        path.with_name(f"{bad_hash}.json").write_bytes(bad)
        conversation = json.loads(store._new_path(cid).read_text())
        for entry in conversation["turns"][0]["research"]["manifest"].values():
            entry["content_hash"] = bad_hash
        store._new_path(cid).write_text(json.dumps(conversation), encoding="utf-8")
    before = store._new_path(cid).read_bytes()
    assert store.research_view(cid, "task")["reason_code"] == reason
    assert store.recover_tasks() == 0
    with pytest.raises(ConversationConflictError):
        store.resume_research_state(cid, "task", request_id="resume", expected_revision=state.revision,
                                    expected_checkpoint_id=state.checkpoint_id)
    with pytest.raises(ConversationConflictError):
        store.update_title(cid, "不改写")
    assert reason in store.export(cid, "md")[0]
    assert reason in store.export(cid, "json")[0]
    assert store._new_path(cid).read_bytes() == before


def test_atomic_write_errors_and_uncertain_commit_never_send_success(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    before = store._new_path(cid).read_bytes()
    original_fsync = ws.os.fsync
    def disk_full(fd):
        if stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.ENOSPC, "full")
        return original_fsync(fd)
    monkeypatch.setattr(ws.os, "fsync", disk_full)
    with pytest.raises(OSError):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(turn={"answer": "new"}), events=[{"type": "task", "status": "running"}])
    assert store._new_path(cid).read_bytes() == before
    assert list(tmp_path.glob("*.tmp"))
    monkeypatch.setattr(ws.os, "fsync", original_fsync)
    original_sync = ws.sync_directory
    original_replace = ws.os.replace
    replaced = False
    def replace(source, target):
        nonlocal replaced
        original_replace(source, target)
        replaced = True
    def fail_directory(path):
        if replaced:
            raise OSError(errno.EIO, "sync failure")
        original_sync(path)
    monkeypatch.setattr(ws.os, "replace", replace)
    monkeypatch.setattr(ws, "sync_directory", fail_directory)
    with pytest.raises(ws.CommitUncertainError):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(turn={"answer": "durable bytes, uncertain directory"}))
    monkeypatch.setattr(ws, "sync_directory", original_sync)
    assert store.task(cid, "task")["answer"] == "durable bytes, uncertain directory"
    assert current(store, cid).revision == state.revision + 1


def test_missing_object_prevents_stage_commit_and_next_stage(tmp_path):
    store, cid, state = make_store(tmp_path)
    before = store._new_path(cid).read_bytes()
    called = []
    with pytest.raises(ConversationConflictError, match="object_missing"):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(base_checkpoint_id=state.checkpoint_id, base_plan_revision=0,
                research={"plan": plan_patch(state), "checkpoint_id": "planned",
                          "last_completed_node": "plan", "next_node": "dispatch"},
                manifest_additions={"x": {**artifact("x", "c" * 64), "stage": "plan"}}),
            events=[{"type": "role_event", "role_id": "chief", "step_id": "plan", "stage": "plan",
                     "status": "completed", "summary": "已保存"}])
        called.append("next stage or success")
    assert not called and store._new_path(cid).read_bytes() == before


def test_delete_partial_failure_is_visible_retryable_and_never_automatic(tmp_path, monkeypatch):
    store, cid, state = seeded(tmp_path)
    with pytest.raises(ConversationConflictError):
        store.delete(cid)
    store.interrupt_task(cid, "task", "停止")
    orphan = store.workspace.put(cid, "task", {"orphan": True})
    original = store.workspace.delete_conversation
    def partial_failure(conversation_id):
        store.workspace.object_path(cid, "task", state.manifest["ev-a"].content_hash).unlink()
        raise PermissionError("do not expose private path")
    monkeypatch.setattr(store.workspace, "delete_conversation", partial_failure)
    with pytest.raises(ConversationConflictError, match="清理失败"):
        store.delete(cid)
    assert store.list()[0]["deletion"]["state"] == "failed"
    assert "private path" not in json.dumps(store.list())
    assert store.research_view(cid, "task")["reason_code"] == "deletion_pending"
    assert store.recover_tasks() == 0
    with pytest.raises(ConversationConflictError):
        store.update_title(cid, "不允许")
    monkeypatch.setattr(store.workspace, "delete_conversation", original)
    # A fresh store does not clean up on startup; explicit retry can handle missing referenced bytes.
    fresh = ConversationStore(tmp_path / "conversations")
    assert fresh.recover_tasks() == 0 and fresh.workspace.object_path(cid, "task", orphan).exists()
    fresh.delete(cid)
    assert fresh.list() == [] and not fresh.workspace.conversation_path(cid).exists()


def test_object_orphans_tmp_and_backup_are_preserved(tmp_path):
    store, cid, state = seeded(tmp_path)
    orphan = store.workspace.put(cid, "task", {"diagnostic": "unreferenced"})
    temporary = store.workspace.object_path(cid, "task", orphan).with_suffix(".tmp")
    temporary.write_text("truncated")
    backup = tmp_path / "backup"
    shutil.copytree(store.directory, backup)
    original = {str(p.relative_to(backup)): p.read_bytes() for p in backup.rglob("*") if p.is_file()}
    assert store.recover_tasks() == 1
    assert temporary.exists() and store.workspace.object_path(cid, "task", orphan).exists()
    restored_dir = tmp_path / "restored"
    shutil.copytree(backup, restored_dir)
    restored = ConversationStore(restored_dir)
    assert restored.recover_tasks() == 1
    state_after = current(restored, cid)
    assert state_after.budget == state.budget and state_after.manifest == state.manifest
    assert {str(p.relative_to(backup)): p.read_bytes() for p in backup.rglob("*") if p.is_file()} == original
    restored.delete(cid)
    assert not restored.workspace.conversation_path(cid).exists()
    assert store.workspace.conversation_path(cid).exists()  # Backup restore did not overwrite original results.


# These hooks terminate a separate process at storage boundaries, not just call recover_tasks().
CRASH_SCRIPT = r'''
import os, signal, sys
from pathlib import Path
from aika import research_workspace as ws
from aika.conversation_store import ConversationStore
from aika.research_checkpoint import ResearchUpdates
from tests.test_research_workspace import current, plan_patch, artifact
root, cid, boundary = sys.argv[1:]
store = ConversationStore(root)
state = current(store, cid)
def kill():
    os.kill(os.getpid(), signal.SIGKILL)
original_replace = ws.os.replace
def replace(source, target):
    obj = Path(target).parent.name == 'objects'
    if boundary == 'object_tmp' and obj: kill()
    if boundary == 'conversation_before' and not obj: kill()
    original_replace(source, target)
    if boundary == 'conversation_after' and not obj: kill()
ws.os.replace = replace
digest = store.save_research_object(cid, 'task', attempt_id=state.attempt_id, value={'actual': 'persisted evidence'})
if boundary == 'object_after': kill()
store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
    updates=ResearchUpdates(base_checkpoint_id=state.checkpoint_id, base_plan_revision=0,
        research={'plan': plan_patch(state), 'checkpoint_id': 'planned', 'last_completed_node': 'plan', 'next_node': 'dispatch'},
        manifest_additions={'evidence': {**artifact('evidence', digest), 'stage': 'plan'}}),
    events=[{'type': 'role_event', 'role_id': 'chief', 'step_id': 'plan', 'stage': 'plan', 'status': 'completed', 'summary': '已保存'}])
if boundary == 'before_send': kill()
Path(root, 'sent').write_text('completion observed after commit')
kill()
'''


@pytest.mark.skipif(os.name == "nt", reason="requires SIGKILL")
@pytest.mark.parametrize("boundary,new_state", [("object_tmp", False), ("object_after", False),
    ("conversation_before", False), ("conversation_after", True), ("before_send", True), ("after_send", True)])
def test_real_process_death_at_storage_and_event_boundaries(tmp_path, boundary, new_state):
    store, cid, state = make_store(tmp_path)
    result = subprocess.run([sys.executable, "-c", CRASH_SCRIPT, str(tmp_path), cid, boundary],
                            capture_output=True, text=True, timeout=20)
    assert result.returncode == -signal.SIGKILL, result.stderr
    loaded = current(ConversationStore(tmp_path), cid)
    assert loaded.revision == state.revision + int(new_state)
    assert bool(loaded.manifest) == new_state
    events = store.task(cid, "task")["events"]
    assert len([event for event in events if event["type"] == "role_event"]) == int(new_state)
    assert events[-1]["revision"] == loaded.revision
    if new_state:
        assert store.read_research_artifact(cid, "task", "evidence") == {"actual": "persisted evidence"}
    assert (tmp_path / "sent").exists() == (boundary == "after_send")
    assert store.recover_tasks() == 1
    assert current(store, cid).next_node == ("dispatch" if new_state else "plan")


def test_alias_delete_cleans_canonical_workspace(tmp_path):
    store, cid, state = seeded(tmp_path)
    store.interrupt_task(cid, "task", "停止")
    canonical = store.workspace.conversation_path(cid)
    assert canonical.exists()
    store.delete(f"conversation_{cid}")
    assert store.list() == [] and not canonical.exists()


def test_fabricated_completion_events_rejected_without_modifying_checkpoint(tmp_path):
    store, cid, state = query_store(tmp_path)
    before = store._new_path(cid).read_bytes()
    for event in ({"type": "task", "status": "completed"},
                  {"type": "role_event", "role_id": "analyst", "step_id": "q", "stage": "query_wave",
                   "assignment_id": "unsaved", "status": "completed"},
                  {"type": "role_event", "role_id": "chief", "step_id": "summarize", "stage": "summarize",
                   "status": "completed"}):
        with pytest.raises(ConversationConflictError):
            store.commit_research_transition(cid, "task", attempt_id=state.attempt_id,
                expected_revision=state.revision, updates={}, events=[event])
    assert store._new_path(cid).read_bytes() == before


def test_delete_cleans_own_conversation_tmp_files_and_preserves_other_tasks(tmp_path):
    store, cid, state = seeded(tmp_path)
    store.interrupt_task(cid, "task", "停止")
    other_cid = store.create()["id"]
    own_tmp = store.directory / f".{store._new_path(cid).name}.{'a' * 32}.tmp"
    own_tmp.write_bytes(store._new_path(cid).read_bytes())
    other_tmp = store.directory / f".{store._new_path(other_cid).name}.{'b' * 32}.tmp"
    other_tmp.write_text("another conversation")
    store.delete(cid)
    assert not own_tmp.exists() and other_tmp.read_text() == "another conversation"
    assert store.get(other_cid)["id"] == other_cid


def test_one_deeply_corrupt_json_does_not_break_other_recovery(tmp_path):
    store, cid, state = make_store(tmp_path)
    bad = tmp_path / "conversation_broken.json"
    original = b'{"turns":' + b'[' * 2000 + b']' * 2000 + b'}'
    bad.write_bytes(original)
    with pytest.raises(InvalidConversationError):
        store.get("broken")
    assert store.recover_tasks() == 1
    assert current(store, cid).status == "interrupted" and bad.read_bytes() == original


def test_stage_commit_requires_original_plan_revision_and_rejects_plan_changes(tmp_path):
    store, cid, state = query_store(tmp_path)
    stage_fields = {"checkpoint_id": "joined", "last_completed_node": "query_wave", "next_node": "graphrag_join"}
    with pytest.raises(ConversationConflictError, match="计划 revision"):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(base_checkpoint_id=state.checkpoint_id, research=stage_fields))
    plan = state.plan.model_dump(mode="json")
    plan["plan_revision"] += 1
    plan["change_log"].append({"revision": plan["plan_revision"], "reason": "发现证据缺口", "item_ids": ["a"]})
    store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
        updates=ResearchUpdates(base_plan_revision=state.plan.plan_revision, research={"plan": plan}))
    with pytest.raises(ConversationConflictError, match="计划已变化"):
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(base_checkpoint_id=state.checkpoint_id,
                base_plan_revision=state.plan.plan_revision, research=stage_fields))


def test_object_temp_corruption_or_replace_failure_never_creates_reference(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    before = store._new_path(cid).read_bytes()
    real_read = Path.read_bytes
    def corrupt_temporary(path):
        return b"damaged" if path.suffix == ".tmp" else real_read(path)
    monkeypatch.setattr(Path, "read_bytes", corrupt_temporary)
    with pytest.raises(ws.WorkspaceError, match="写入校验失败"):
        store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"new": 1})
    monkeypatch.setattr(Path, "read_bytes", real_read)
    def fail_replace(source, target):
        raise OSError(errno.ENOSPC, "full")
    monkeypatch.setattr(ws.os, "replace", fail_replace)
    with pytest.raises(OSError):
        store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"new": 2})
    assert store._new_path(cid).read_bytes() == before
    assert not list(store.workspace.conversation_path(cid).rglob("*.json"))


def test_first_creation_syncs_each_new_directory_in_its_parent(tmp_path, monkeypatch):
    calls = []
    real_sync = ws.sync_directory
    def record(path):
        calls.append(path)
        real_sync(path)
    monkeypatch.setattr(ws, "sync_directory", record)
    root = tmp_path / "new" / "conversations"
    ConversationStore(root).create()
    assert tmp_path in calls and root.parent in calls and root in calls


def test_unlink_failure_after_workspace_removal_keeps_retryable_marker(tmp_path, monkeypatch):
    store, cid, state = seeded(tmp_path)
    store.interrupt_task(cid, "task", "停止")
    real_unlink = Path.unlink
    def fail_unlink(path, *args, **kwargs):
        if path == store._new_path(cid):
            raise PermissionError("cannot unlink")
        return real_unlink(path, *args, **kwargs)
    monkeypatch.setattr(Path, "unlink", fail_unlink)
    with pytest.raises(ConversationConflictError):
        store.delete(cid)
    assert not store.workspace.conversation_path(cid).exists()
    assert store.list()[0]["deletion"]["state"] == "failed"
    monkeypatch.setattr(Path, "unlink", real_unlink)
    store.delete(cid)
    assert store.list() == []


def test_concurrent_startup_scan_only_interrupts_once(tmp_path):
    store, cid, _ = make_store(tmp_path)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: store.recover_tasks(), range(2)))
    assert sorted(results) == [0, 1]
    assert len([event for event in store.task(cid, "task")["events"] if event["type"] == "task" and event["status"] == "interrupted"]) == 1


def test_startup_write_failure_is_visible_and_does_not_hide_other_tasks(tmp_path, monkeypatch, caplog):
    from aika import conversation_store as storage
    store, cid, state = make_store(tmp_path)
    other, other_cid, _ = make_store(tmp_path)
    before = store._new_path(cid).read_bytes()
    real_write = storage.atomic_write
    def fail_one(path, data):
        if path == store._new_path(cid):
            raise OSError(errno.ENOSPC, "private-path-do-not-log")
        return real_write(path, data)
    monkeypatch.setattr(storage, "atomic_write", fail_one)
    assert store.recover_tasks() == 1
    assert current(store, cid).status == "running"
    assert current(other, other_cid).status == "interrupted"
    assert store._new_path(cid).read_bytes() == before
    assert store.recovery_diagnostics == [{"conversation_id": cid, "reason_code": "recovery_write_failed",
                                           "public_message": "启动扫描写入失败，请检查存储后重试", "task_id": "task"}]
    assert "recovery_write_failed" in caplog.text and "private-path" not in caplog.text


def test_directory_creation_sync_failure_is_rechecked_on_retry(tmp_path, monkeypatch):
    calls = []
    original = ws.sync_directory
    failed = False
    root = tmp_path / "new-store"
    def fail_once(path):
        nonlocal failed
        calls.append(path)
        if not failed and root.exists() and path == tmp_path:
            failed = True
            raise OSError(errno.EIO, "mkdir sync failed")
        original(path)
    monkeypatch.setattr(ws, "sync_directory", fail_once)
    store = ConversationStore(root)
    with pytest.raises(OSError):
        store.create()
    assert root.exists() and not list(root.glob("*.json"))
    calls.clear()
    store.create()
    assert tmp_path in calls and root in calls and len(store.list()) == 1
