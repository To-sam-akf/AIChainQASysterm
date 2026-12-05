"""Real service-process stop/restart with ASGI POST resume and counted fake I/O."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import threading
import time

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")
from fastapi.testclient import TestClient

from aika import api, conversation_tasks
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.qa_engine import QAEngine
from aika.research_runtime import TaskResearchRuntime
from tests.p0_harness import offline_scope
from tests.test_research_resume_integration import setup
from tests.test_research_resume_process import FileModel, FileIndex, record, rows


def wait_until(predicate, timeout=12):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.01)
    raise AssertionError("service-process boundary not reached")


def child(root, boundary, phase):
    with offline_scope(root):
        release, stopping = threading.Event(), threading.Event()
        runtime = ConversationTaskRuntime()
        conversation_tasks.runtime = runtime
        if phase == "first":
            store, cid, _, _ = setup(root / "conversations")
            store.interrupt_task(cid, "research", "seed explicit resume")
            (root / "task.json").write_text(json.dumps({"cid": cid}))
        else:
            store = ConversationStore(root / "conversations")
            cid = json.loads((root / "task.json").read_text())["cid"]

        class Memory:
            def search(self, *args, **kwargs):
                record(root, phase, "read", assignment="B")
                if phase == "first":
                    wait_until(lambda: any(r["assignment_id"] == "r0-rag" and r["status"] == "completed"
                        for r in store.task(cid, "research")["research"]["assignment_receipts"].values()))
                    (root / "ready").write_text("partial-query")
                    assert release.wait(20)
                return []

        engine = QAEngine(rag_index=FileIndex(root, phase), llm_client=FileModel(root, phase, boundary == "partial-query"),
                          research_memory=Memory() if boundary == "partial-query" else None)
        engine.research_source_status = lambda _: "valid"
        def close():
            record(root, phase, "close", live_workers=bool(runtime._all_workers))
        engine.close = close
        api._initialized_engines.append(engine)
        api._cached_conversation_store = lambda: store
        app = api.create_app()
        app.dependency_overrides[api.get_conversation_store] = lambda: store
        app.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: engine
        original_checkpoint = TaskResearchRuntime.checkpoint_stage
        def checkpoint(self, stage, graph, next_node):
            original_checkpoint(self, stage, graph, next_node)
            record(root, phase, "checkpoint", node=stage, next_node=next_node)
            if phase == "first" and stage == boundary:
                (root / "ready").write_text(stage)
                assert release.wait(20)
        TaskResearchRuntime.checkpoint_stage = checkpoint
        signal.signal(signal.SIGTERM, lambda *_: stopping.set())
        helper = None
        before_startup = (root / "calls.jsonl").read_bytes() if (root / "calls.jsonl").exists() else b""
        with TestClient(app) as client:
            # Lifespan and ordinary listing cannot touch any fake service either.
            assert ((root / "calls.jsonl").read_bytes() if (root / "calls.jsonl").exists() else b"") == before_startup
            assert client.get("/api/conversations").status_code == 200
            assert ((root / "calls.jsonl").read_bytes() if (root / "calls.jsonl").exists() else b"") == before_startup
            saved = store.task(cid, "research")["research"]
            request = {"request_id": phase, "expected_checkpoint_id": saved["checkpoint_id"], "expected_revision": saved["revision"]}
            url = f"/api/conversations/{cid}/tasks/research/resume"
            response = client.post(url, json=request)
            assert response.status_code == 202, response.text
            if phase == "first":
                assert stopping.wait(20)
                def release_after_commit():
                    wait_until(lambda: store.task(cid, "research")["status"] == "interrupted")
                    release.set()
                helper = threading.Thread(target=release_after_commit)
                helper.start()
            else:
                wait_until(lambda: store.task(cid, "research")["status"] == "completed")
                original_calls = (root / "calls.jsonl").read_bytes()
                replay = client.post(url, json=request)
                assert replay.status_code == 200 and replay.json()["attempt_id"] == response.json()["attempt_id"]
                assert (root / "calls.jsonl").read_bytes() == original_calls
                final = store.task(cid, "research")["research"]
                (root / "result.json").write_text(json.dumps({"status": final["status"], "budget": final["budget"],
                    "citation_registry": final["citation_registry"], "next_node_before_resume": saved["next_node"]}))
        if helper:
            helper.join(5)
            assert not helper.is_alive()
        assert not runtime._all_workers


def start_child(root, boundary, phase):
    env = {**os.environ, "TEST_DATABASE_URL": "", "DATABASE_URL": "", "LLM_API_KEY": "",
           "EMBEDDING_API_KEY": "", "EMBEDDING_MODEL": "", "QA_DISABLE_POSTGRES": "true", "QA_GRAPH_BACKEND": "csv"}
    return subprocess.Popen([sys.executable, "-m", "tests.test_service_recovery_process", str(root), boundary, phase],
        cwd=Path(__file__).parents[1], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def stop_first(root, boundary, sig):
    process = start_child(root, boundary, "first")
    try:
        wait_until(lambda: (root / "ready").exists() or process.poll() is not None)
        assert (root / "ready").exists(), process.communicate(timeout=2)
        process.send_signal(sig)
        output = process.communicate(timeout=15)
        assert process.returncode == (0 if sig == signal.SIGTERM else -signal.SIGKILL), output
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)


def complete_second(root, boundary):
    process = start_child(root, boundary, "second")
    try:
        output = process.communicate(timeout=20)
        assert process.returncode == 0, output
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)


def hashes(root):
    return {str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in root.rglob("*") if path.is_file()}


@pytest.mark.parametrize("boundary,next_node", [("partial-query", "query_wave"),
    ("generate_answer", "verify_answer"), ("verify_answer", "publish")])
@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGKILL])
def test_service_restart_post_resumes_saved_work(tmp_path, boundary, next_node, sig):
    stop_first(tmp_path, boundary, sig)
    cid = json.loads((tmp_path / "task.json").read_text())["cid"]
    store = ConversationStore(tmp_path / "conversations")
    first = store.task(cid, "research")["research"]
    assert first["status"] == ("interrupted" if sig == signal.SIGTERM else "running")
    old_objects = hashes(store.workspace.conversation_path(cid))
    complete_second(tmp_path, boundary)
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["status"] == "completed" and result["next_node_before_resume"] == next_node
    assert result["budget"]["calls_reserved"] >= first["budget"]["calls_reserved"]
    new_objects = hashes(store.workspace.conversation_path(cid))
    assert all(new_objects[key] == value for key, value in old_objects.items())
    calls = rows(tmp_path)
    if boundary == "partial-query":
        assert len([r for r in calls if r["kind"] == "read" and r["assignment"] == "A"]) == 1
        assert len([r for r in calls if r["kind"] == "read" and r["assignment"] == "B"]) == 2
    else:
        assert not [r for r in calls if r["phase"] == "second" and (r["kind"] == "read" or r.get("category") == "answer")]
    if boundary == "verify_answer":
        assert not [r for r in calls if r["phase"] == "second" and r["kind"] == "model"]
    assert all(not row["live_workers"] for row in calls if row["kind"] == "close")


def test_service_backup_restore_preserves_original_directory(tmp_path):
    source, backup, restored = [tmp_path / name for name in ("source", "backup", "restored")]
    source.mkdir()
    stop_first(source, "generate_answer", signal.SIGKILL)
    shutil.copytree(source, backup)
    shutil.copytree(backup, restored)
    before = hashes(source)
    assert before == hashes(backup) == hashes(restored)
    complete_second(restored, "generate_answer")
    assert hashes(source) == hashes(backup) == before
    result = json.loads((restored / "result.json").read_text())
    assert result["status"] == "completed" and result["next_node_before_resume"] == "verify_answer"


if __name__ == "__main__":
    child(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
