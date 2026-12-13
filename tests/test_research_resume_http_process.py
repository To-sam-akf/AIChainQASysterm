"""P11: actual TCP FastAPI processes, fake providers, SIGKILL/SIGTERM and HTTP resume.

Only the parent connects to loopback. The child runs inside offline_scope, which
forbids all outbound sockets/DNS; its inherited listening socket only accepts.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from unittest.mock import patch

import httpx
import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.conversation_store import ConversationStore
from tests.p0_harness import offline_scope
from scripts.support.research_observation import observe, assert_preserved, save_observations
from tests.support.process import FileIndex, FileModel, record, rows


def wait_for(predicate, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.02)
    raise AssertionError("HTTP child did not reach the requested boundary")


def child(root, boundary, phase, fd):
    import uvicorn
    from aika import api, api_deps, conversation_tasks
    from aika.conversation_tasks import ConversationTaskRuntime
    from aika.qa_engine import QAEngine
    from aika.research_runtime import TaskResearchRuntime
    with offline_scope(root):
        runtime = ConversationTaskRuntime()
        store = ConversationStore(root / "conversations")
        release = threading.Event()
        execution_started = threading.Event()
        def task():
            ids = json.loads((root / "task.json").read_text())
            return store.task(ids["cid"], ids["tid"])
        def pause(name):
            (root / ("ready-" + phase)).write_text(name)
            assert release.wait(45), "parent did not stop the service"
        class Memory:
            def search(self, *args, **kwargs):
                record(root, phase, "read", assignment="B")
                if boundary == "partial-query":
                    wait_for(lambda: any(r["assignment_id"] == "r0-rag" and r["status"] == "completed"
                        for r in task()["research"]["assignment_receipts"].values()))
                    pause(boundary)
                return []
        engine = QAEngine(data_version="offline-fixture-v1", rag_index=FileIndex(root, phase), llm_client=FileModel(root, phase, True), research_memory=Memory())
        engine.research_source_status = lambda _: "valid"
        def close():
            record(root, phase, "close", live_workers=bool(runtime._all_workers))
        engine.close = close
        original_begin = TaskResearchRuntime.begin_stage
        original_checkpoint = TaskResearchRuntime.checkpoint_stage
        original_publish = TaskResearchRuntime.publish
        def begin(self, stage, graph_state=None):
            original_begin(self, stage, graph_state)
            execution_started.set()
            if not (root / "task.json").exists():
                from aika.research_workspace import atomic_write
                atomic_write(root / "task.json", json.dumps({"cid": self.cid, "tid": self.tid}).encode())
            record(root, phase, "node", node=stage, attempt_id=self.attempt_id)
        def checkpoint(self, stage, graph, next_node):
            original_checkpoint(self, stage, graph, next_node)
            record(root, phase, "checkpoint", node=stage, next_node=next_node,
                round_index=self.state().round_index, plan_revision=self.state().plan.plan_revision)
            if stage == boundary:
                pause(stage)
        def publish(self, result):
            value = original_publish(self, result)
            record(root, phase, "publish", attempt_id=self.attempt_id)
            if boundary == "publish":
                pause(boundary)
            return value
        # Graceful shutdown commits interrupted before draining a paused worker.
        def unblock_shutdown():
            while not release.wait(.02):
                if execution_started.is_set() and runtime._closed and (root / "task.json").exists():
                    if task()["status"] not in {"pending", "running"}:
                        release.set()
        watcher = threading.Thread(target=unblock_shutdown, daemon=True)
        watcher.start()
        signal.signal(signal.SIGTERM, lambda *_: None)  # Uvicorn restores it after graceful shutdown.
        with patch.object(conversation_tasks, "runtime", runtime), \
             patch.object(api_deps, "_cached_conversation_store", lambda: store), \
             patch.object(TaskResearchRuntime, "begin_stage", begin), \
             patch.object(TaskResearchRuntime, "checkpoint_stage", checkpoint), \
             patch.object(TaskResearchRuntime, "publish", publish):
            app = api.create_app()
            api_deps._initialized_engines.append(engine)
            app.dependency_overrides[api.get_conversation_store] = lambda: store
            app.dependency_overrides[api.get_qa_engine] = lambda: engine
            app.dependency_overrides[api.get_qa_engine_factory] = lambda: lambda: engine
            listener = socket.socket(fileno=fd)
            try:
                uvicorn.Server(uvicorn.Config(app, log_level="warning", timeout_graceful_shutdown=3)).run(sockets=[listener])
            finally:
                release.set()
                watcher.join(2)
                listener.close()


@contextmanager
def service(root, boundary, phase):
    root.mkdir(parents=True, exist_ok=True)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    url = f"http://127.0.0.1:{listener.getsockname()[1]}"
    env = {**os.environ, "TEST_DATABASE_URL": "", "DATABASE_URL": "", "LLM_API_KEY": "",
        "EMBEDDING_API_KEY": "", "EMBEDDING_MODEL": "", "QA_DISABLE_POSTGRES": "true", "QA_GRAPH_BACKEND": "csv"}
    with (root / (phase + ".log")).open("w") as log:
        process = subprocess.Popen([sys.executable, "-m", "tests.test_research_resume_http_process",
            str(root), boundary, phase, str(listener.fileno())], pass_fds=(listener.fileno(),),
            cwd=Path(__file__).parents[1], env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            with httpx.Client(base_url=url, timeout=5, trust_env=False) as client:
                def ready():
                    assert process.poll() is None, (root / (phase + ".log")).read_text()
                    try:
                        return client.get("/api/conversations").status_code == 200
                    except httpx.HTTPError:
                        return False
                wait_for(ready)
                listener.close()
                # Startup and GETs never touch providers, including after restart.
                if (root / "calls.jsonl").exists():
                    assert not [r for r in rows(root) if r["phase"] == phase]
                yield client, process
        finally:
            listener.close()
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(12)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(5)
                    pytest.fail("HTTP service failed to drain on shutdown: " + (root / (phase + ".log")).read_text())
                assert process.returncode == 0, (root / (phase + ".log")).read_text()
            elif not getattr(process, "p11_expected_exit", False):
                pytest.fail("HTTP service exited unexpectedly: " + (root / (phase + ".log")).read_text())
            if process.returncode == 0:
                closed = [row for row in rows(root) if row["phase"] == phase and row["kind"] == "close"]
                assert len(closed) == 1 and not closed[0]["live_workers"]


def start_task(client):
    response = client.post("/api/conversations", json={"title": "P11 isolated HTTP"})
    assert response.status_code == 201, response.text
    cid = response.json()["id"]
    with client.stream("POST", f"/api/conversations/{cid}/messages/stream", json={
        "research_enabled": True, "question": "浪潮信息有哪些AI服务器业务？", "request_id": "initial", "thinking_enabled": False}) as response:
        assert response.status_code == 200
        # Deliberately disconnect: the server-owned execution must continue.
        next(response.iter_lines())
    return cid


def ids(root):
    return json.loads((root / "task.json").read_text())


def saved(root):
    identity = ids(root)
    return ConversationStore(root / "conversations"), identity["cid"], identity["tid"]


def resume(client, root, request_id):
    store, cid, tid = saved(root)
    state = store.task(cid, tid)["research"]
    parameters = {"request_id": request_id, "expected_checkpoint_id": state["checkpoint_id"], "expected_revision": state["revision"]}
    response = client.post(f"/api/conversations/{cid}/tasks/{tid}/resume", json=parameters)
    return response, parameters


def terminal(root):
    store, cid, tid = saved(root)
    turn = store.task(cid, tid)
    return turn if turn["status"] not in {"pending", "running"} else None


def stop(process, sig):
    process.send_signal(sig)
    process.wait(15)
    assert process.returncode == (0 if sig == signal.SIGTERM else -signal.SIGKILL)
    process.p11_expected_exit = True


@pytest.mark.parametrize("boundary,next_node", [("partial-query", "query_wave"),
    ("generate_answer", "verify_answer"), ("verify_answer", "publish"), ("publish", None)])
@pytest.mark.parametrize("sig", [signal.SIGKILL, signal.SIGTERM])
def test_tcp_service_death_and_post_resume(tmp_path, boundary, next_node, sig):
    with service(tmp_path, boundary, "first") as (client, process):
        start_task(client)
        wait_for(lambda: (tmp_path / "ready-first").exists())
        before = observe(*saved(tmp_path))
        assert before["next_node"] == next_node
        stop(process, sig)
    with service(tmp_path, "none", "second") as (client, _):
        response, parameters = resume(client, tmp_path, "resume")
        assert response.status_code == (200 if boundary == "publish" else 202), response.text
        turn = wait_for(lambda: terminal(tmp_path))
        assert turn["status"] == "completed", turn.get("error")
        after = observe(*saved(tmp_path))
        assert_preserved(before, after)
        store, cid, tid = saved(tmp_path)
        assert sum(a["status"] in {"pending", "running"} for a in after["attempts"]) == 0
        assert len([e for e in turn["events"] if e["type"] == "task" and e.get("status") == "completed"]) == 1
        report_hash = after["objects"][after["report_artifact_id"]]
        calls = (tmp_path / "calls.jsonl").read_bytes()
        again = client.post(f"/api/conversations/{cid}/tasks/{tid}/resume", json=parameters)
        assert again.status_code == 200 and again.json()["attempt_id"] == response.json()["attempt_id"]
        events = client.get(f"/api/conversations/{cid}/tasks/{tid}/events?after_seq=0")
        assert events.status_code == 200 and "event: final" in events.text
        assert (tmp_path / "calls.jsonl").read_bytes() == calls
        assert observe(store, cid, tid)["objects"][after["report_artifact_id"]] == report_hash
        log = rows(tmp_path)
        assert len([r for r in log if r["kind"] == "read" and r["assignment"] == "A"]) == 1
        assert len([r for r in log if r["kind"] == "read" and r["assignment"] == "B"]) == (2 if boundary == "partial-query" else 1)
        resumed = [r for r in log if r["phase"] == "second"]
        assert not [r for r in resumed if r["kind"] == "node" and r["node"] in {"plan", "dispatch"}]
        if boundary != "partial-query":
            assert not [r for r in resumed if r["kind"] == "read" or r.get("category") == "answer"]
        if boundary in {"verify_answer", "publish"}:
            assert not [r for r in resumed if r["kind"] == "model"]
        save_observations(tmp_path, before=before, after=after)


def test_two_tcp_restarts_preserve_receipts_completed_plan_and_single_result(tmp_path):
    with service(tmp_path, "partial-query", "first") as (client, process):
        start_task(client)
        wait_for(lambda: (tmp_path / "ready-first").exists())
        first = observe(*saved(tmp_path))
        stop(process, signal.SIGKILL)
    with service(tmp_path, "generate_answer", "second") as (client, process):
        response, _ = resume(client, tmp_path, "resume-1")
        assert response.status_code == 202, response.text
        wait_for(lambda: (tmp_path / "ready-second").exists())
        second = observe(*saved(tmp_path))
        assert_preserved(first, second)
        stop(process, signal.SIGKILL)
    with service(tmp_path, "none", "third") as (client, _):
        response, _ = resume(client, tmp_path, "resume-2")
        assert response.status_code == 202, response.text
        assert wait_for(lambda: terminal(tmp_path))["status"] == "completed"
        third = observe(*saved(tmp_path))
        assert_preserved(second, third)
        assert len({a["attempt_id"] for a in third["attempts"]}) == 3
        assert len([r for r in rows(tmp_path) if r["kind"] == "read" and r["assignment"] == "A"]) == 1
        assert len([r for r in rows(tmp_path) if r["kind"] == "read" and r["assignment"] == "B"]) == 2
        assert not [r for r in rows(tmp_path) if r["phase"] == "third" and r.get("category") == "answer"]
        save_observations(tmp_path, first=first, second=second, third=third)


def test_two_tcp_deaths_exhaust_read_retry_without_third_physical_call(tmp_path):
    for phase in ("first", "second"):
        with service(tmp_path, "partial-query", phase) as (client, process):
            if phase == "first":
                start_task(client)
            else:
                response, _ = resume(client, tmp_path, "retry")
                assert response.status_code == 202, response.text
            wait_for(lambda: (tmp_path / ("ready-" + phase)).exists())
            stop(process, signal.SIGKILL)
    with service(tmp_path, "none", "third") as (client, _):
        before = observe(*saved(tmp_path))
        response, _ = resume(client, tmp_path, "exhausted")
        assert response.status_code == 202, response.text
        turn = wait_for(lambda: terminal(tmp_path))
        # A's valid evidence can satisfy the question despite B's exhausted read.
        # Finishing is legitimate only with the failure still visible to the user.
        assert turn["status"] == "completed" and turn["result"]["errors"]
        assert any("research agent failed" in error for error in turn["result"]["errors"])
        assert_preserved(before, observe(*saved(tmp_path)))
        assert len([r for r in rows(tmp_path) if r["kind"] == "read" and r["assignment"] == "B"]) == 2
        operations = [o for o in turn["research"]["budget"]["operations"] if o["kind"] == "read" and o["owner_id"] == "r0-research"]
        assert [o["retry_index"] for o in operations] == [0, 1]
        assert all(o["status"] == "unknown" for o in operations)


def test_tcp_backup_restore_keeps_original_and_backup_bytes(tmp_path):
    from tests.support.service_process import hashes
    source, backup, restored = (tmp_path / name for name in ("source", "backup", "restored"))
    with service(source, "generate_answer", "first") as (client, process):
        start_task(client)
        wait_for(lambda: (source / "ready-first").exists())
        stop(process, signal.SIGKILL)
    shutil.copytree(source, backup)
    shutil.copytree(backup, restored)
    original = hashes(source)
    assert hashes(backup) == hashes(restored) == original
    with service(restored, "none", "restored") as (client, _):
        response, _ = resume(client, restored, "restore")
        assert response.status_code == 202, response.text
        assert wait_for(lambda: terminal(restored))["status"] == "completed"
    assert hashes(source) == hashes(backup) == original


if __name__ == "__main__":
    child(Path(sys.argv[1]), sys.argv[2], sys.argv[3], int(sys.argv[4]))
