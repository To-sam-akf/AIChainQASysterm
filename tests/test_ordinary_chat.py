"""Offline ordinary model, zero research side effects and durable HTTP/SSE."""
import concurrent.futures
import json
import threading
import time

import pytest
from fastapi.testclient import TestClient

from aika import api, api_deps, conversation_tasks, ordinary_chat
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.llm_client import ChatTextResult
from aika.research_protocol import public_increment
from tests.support.ordinary import OrdinaryLLM


@pytest.fixture
def setup(tmp_path, monkeypatch):
    runtime = ConversationTaskRuntime()
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    monkeypatch.setattr(conversation_tasks, "runtime", runtime)
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_WINDOW", "65536")
    monkeypatch.setenv("QA_RESEARCH_OUTPUT_RESERVE", "128")
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_MARGIN", "128")
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_OVERHEAD", "128")
    client = OrdinaryLLM()
    def factory(observer):
        client.observer = observer
        return client
    monkeypatch.setattr(ordinary_chat, "create_client", factory)
    def forbidden(*args, **kwargs):
        pytest.fail("ordinary path touched a research dependency")
    for name in ("_cached_qa_engine", "_cached_source_store", "source_reader", "knowledge_base", "_cached_knowledge_graph"):
        monkeypatch.setattr(api_deps, name, forbidden)
    monkeypatch.setattr(runtime, "_execute", forbidden)
    from aika.research_runtime import TaskResearchRuntime
    from aika.session_artifacts import SessionArtifactReader
    from aika.qa_engine import QAEngine
    monkeypatch.setattr(TaskResearchRuntime, "initial", forbidden)
    monkeypatch.setattr(SessionArtifactReader, "__init__", forbidden)
    monkeypatch.setattr(QAEngine, "from_env", forbidden)
    from aika import agents
    from aika import embedding_client, postgres_retrieval
    monkeypatch.setattr(embedding_client.OpenAICompatibleEmbeddingClient, "__init__", forbidden)
    monkeypatch.setattr(postgres_retrieval.PostgresRetrievalStore, "from_env", forbidden)
    monkeypatch.setattr(agents.verification, "verify_answer_support", forbidden)
    api.app.dependency_overrides[api.get_conversation_store] = lambda: store
    yield runtime, store, cid, client
    runtime.shutdown()
    api.app.dependency_overrides.clear()


def wait(store, cid, tid):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        turn = store.task(cid, tid)
        if turn["status"] not in {"pending", "running"}:
            return turn
        time.sleep(.01)
    pytest.fail("ordinary task did not terminate")


def submit(setup, question="你好", request_id="request"):
    runtime, store, cid, _ = setup
    from aika.api_routes.conversations import MessageCreateRequest
    request = MessageCreateRequest(question=question, request_id=request_id, thinking_enabled=False, reasoning_effort="low")
    return runtime.submit(store, cid, request.model_dump(), None, None, None)


@pytest.mark.parametrize("question", ["你好", "Who are you?", "解释液冷", "最新数据及可核验来源是什么？"])
def test_model_prompt_and_usage_zero_tools(setup, question):
    runtime, store, cid, client = setup
    turn = wait(store, cid, submit(setup, question)["task_id"])
    assert turn["status"] == "completed" and turn["research_enabled"] is False
    assert "research" not in turn and turn["result"]["answer_type"] == "conversation"
    assert turn["result"]["diagnostics"]["llm_calls"] == 1
    assert turn["result"]["diagnostics"]["usage"] == {"total_tokens": 20}
    request = client.calls[0]
    assert set(request) == {"messages", "thinking_enabled", "reasoning_effort"}
    assert request["messages"][-1] == {"role": "user", "content": question}
    assert "未检索/核验" in request["messages"][0]["content"]
    assert list((store.directory).iterdir()) == [store._new_path(cid)]


def test_followup_and_explicit_correction_do_not_include_research_body(setup):
    runtime, store, cid, client = setup
    old = {"task_id": "old", "request_id": "old", "question": "更正：只看2024年，单位万元", "answer": "私有研究正文",
           "status": "completed", "research_enabled": True, "events": [], "result": {}}
    store.append_turn(cid, old)
    wait(store, cid, submit(setup, "解释液冷", "first")["task_id"])
    wait(store, cid, submit(setup, "它的优势呢", "second")["task_id"])
    messages = client.calls[-1]["messages"]
    assert any(m["role"] == "assistant" and "液冷" in m["content"] for m in messages)
    assert "私有研究正文" not in str(messages)
    assert "更正：只看2024年" in str(messages)
    assert messages[-1]["content"] == "它的优势呢"


@pytest.mark.parametrize("kind,code", [("empty", "empty_response"), ("length", "output_truncated"),
    ("missing_stop", "incomplete_response"), ("provider", "provider_error"),
    ("timeout", "model_timeout"), ("rate", "rate_limited"), ("config", "model_unavailable")])
def test_failures_are_terminal_safe_and_idempotent(setup, monkeypatch, kind, code):
    runtime, store, cid, client = setup
    calls = []
    def answer(**kwargs):
        calls.append(kwargs)
        if kind in {"provider", "timeout", "rate"}:
            client.observer({"http_status": 429 if kind == "rate" else 503,
                             "error": "Read timed out" if kind == "timeout" else "secret-provider-message"})
            raise RuntimeError("api_key=secret-provider-message")
        return ChatTextResult(content="" if kind == "empty" else "未完成正文", model=client.model,
                              finish_reason={"length": "length", "missing_stop": ""}.get(kind, "stop"))
    monkeypatch.setattr(client, "chat_messages", answer)
    if kind == "config":
        monkeypatch.delenv("QA_RESEARCH_CONTEXT_WINDOW")
    turn = wait(store, cid, submit(setup)["task_id"])
    assert turn["status"] == "failed" and turn["error"]
    assert turn["result"]["diagnostics"]["reason_code"] == code
    summary = TestClient(api.app).get("/api/conversations").json()["conversations"][0]["unfinished_tasks"][0]
    assert summary["research_enabled"] is False and summary["public_message"] == turn["error"]
    assert summary["reason_code"] == code
    assert "secret-provider-message" not in json.dumps(store.get(cid))
    before = store._new_path(cid).read_bytes()
    assert submit(setup)["task_id"] == turn["task_id"]
    assert store._new_path(cid).read_bytes() == before and len(calls) == (0 if kind == "config" else 1)
    if kind == "length":
        assert turn["answer"] == "未完成正文" and not turn["result"]["diagnostics"].get("ordinary_answered")


def test_context_budget_preserves_current_and_rejects_oversize(setup, monkeypatch):
    client = setup[-1]
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_WINDOW", "1800")
    turns = [{"question": "旧问题" * 30, "answer": "旧回答" * 80, "research_enabled": False,
              "status": "completed"} for _ in range(30)]
    messages, diag = ordinary_chat.build_messages({"turns": turns}, "当前问题", client)
    assert messages[-1]["content"] == "当前问题" and diag["omitted_history_turns"] > 0
    assert diag["context_tokens"] + diag["output_reserve"] + 256 <= 1800
    with pytest.raises(ordinary_chat.OrdinaryChatError, match="缩短"):
        ordinary_chat.build_messages({}, "问题" * 10000, client)
    turns[0]["question"] = "更正：" + "约束" * 10000
    with pytest.raises(ordinary_chat.OrdinaryChatError, match="明确纠正"):
        ordinary_chat.build_messages({"turns": turns}, "当前", client)


def test_concurrent_idempotency_http_sse_get_export(setup):
    runtime, store, cid, client = setup
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        turns = list(pool.map(lambda _: submit(setup), range(4)))
    assert len({t["task_id"] for t in turns}) == 1
    turn = wait(store, cid, turns[0]["task_id"])
    assert len(client.calls) == 1
    before = store._new_path(cid).read_bytes()
    http = TestClient(api.app)
    assert http.get(f"/api/conversations/{cid}").json()["turns"][0]["answer"] == turn["answer"]
    for fmt in ("md", "json"):
        assert http.get(f"/api/conversations/{cid}/export?format={fmt}").status_code == 200
    for cursor in (0, turn["events"][0]["seq"]):
        response = http.get(f"/api/conversations/{cid}/tasks/{turn['task_id']}/events?after_seq={cursor}")
        assert response.status_code == 200 and "event: final" in response.text
    assert http.post(f"/api/conversations/{cid}/messages/stream", json={"question": "你好", "request_id": "request",
        "thinking_enabled": False, "reasoning_effort": "low"}).status_code == 200
    assert before == store._new_path(cid).read_bytes() and len(client.calls) == 1


@pytest.mark.parametrize("stop", ["cancel", "shutdown"])
def test_managed_wait_stop_fences_late_response_and_replay(setup, monkeypatch, stop):
    runtime, store, cid, client = setup
    entered, release = threading.Event(), threading.Event()
    def blocked(**kwargs):
        entered.set()
        assert release.wait(5)
        return ChatTextResult(content="迟到正文", finish_reason="stop")
    monkeypatch.setattr(client, "chat_messages", blocked)
    turn = submit(setup)
    assert entered.wait(3)
    active = store.task(cid, turn["task_id"])
    assert active["status"] == "running" and any(e["type"] == "progress" for e in active["events"])
    events, _, _ = public_increment(store, store.capture(cid), turn["task_id"], 0)
    assert any(e["type"] == "progress" for e in events)
    if stop == "cancel":
        http = TestClient(api.app)
        assert http.post(f"/api/conversations/{cid}/tasks/{turn['task_id']}/cancel").status_code == 200
    else:
        closer = threading.Thread(target=runtime.shutdown)
        closer.start()
    deadline = time.monotonic() + 3
    while store.task(cid, turn["task_id"])["status"] != "interrupted" and time.monotonic() < deadline:
        time.sleep(.01)
    assert store.task(cid, turn["task_id"])["status"] == "interrupted"
    release.set()
    if stop == "shutdown":
        closer.join(5)
        assert not closer.is_alive()
    runtime.shutdown()
    saved = store.task(cid, turn["task_id"])
    assert saved["status"] == "interrupted" and "迟到正文" not in saved["answer"]
    assert not saved.get("research")


def test_restart_marks_ordinary_interrupted_without_reexecution(setup):
    _, store, cid, _ = setup
    store.begin_task(cid, {"task_id": "orphan", "question": "未完成", "research_enabled": False,
        "request_id": "orphan", "request_signature": "orphan", "status": "running", "events": [], "result": {}})
    restored = ConversationStore(store.directory)
    restored.recover_tasks()
    assert restored.task(cid, "orphan")["status"] == "interrupted"
    assert "research" not in restored.task(cid, "orphan")


def test_real_client_config_payload_and_observation_are_reused(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "offline-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://offline.invalid/v1")
    monkeypatch.setenv("LLM_MODEL", "configured-model")
    monkeypatch.setenv("LLM_MAX_TOKENS", "128")
    received = []
    class Response:
        status_code = 200
        def raise_for_status(self):
            pass
        def json(self):
            return {"model": "configured-model", "choices": [{"message": {"content": "Hello"}, "finish_reason": "stop"}],
                    "usage": {"total_tokens": 12}}
    def post(url, **kwargs):
        received.append(kwargs["json"])
        return Response()
    monkeypatch.setattr("aika.llm_client.requests.post", post)
    observations = []
    client = ordinary_chat.create_client(observations.append)
    response = client.chat_messages(messages=[{"role": "user", "content": "Who are you?"}],
                                    thinking_enabled=True, reasoning_effort="low")
    assert response.content == "Hello" and len(observations) == 1
    assert received[0]["max_tokens"] == 128 and received[0]["model"] == "configured-model"
    assert received[0]["thinking"] == {"type": "enabled"} and "tools" not in received[0]
    monkeypatch.setenv("LLM_API_KEY", "")
    with pytest.raises(ordinary_chat.OrdinaryChatError, match="普通模型不可用"):
        ordinary_chat.create_client(lambda _: None)


def test_literal_source_locator_in_ordinary_text_does_not_check_sources(setup):
    _, store, cid, _ = setup
    turn = wait(store, cid, submit(setup, "knowledge:" + "a" * 32 + " 是什么字符串？")["task_id"])
    http = TestClient(api.app)
    for path in (f"/api/conversations/{cid}", f"/api/conversations/{cid}/export?format=json"):
        response = http.get(path)
        assert response.status_code == 200 and "来源无法使用" not in response.text
    from aika.research_protocol import public_conversation
    visible = public_conversation(store, store.capture(cid), source_checks=False)["turns"][0]
    assert visible["answer"] == turn["answer"] and not visible.get("source_redacted")


def test_live_http_disconnect_reconnect_does_not_reissue_model(setup, monkeypatch):
    import socket
    import requests
    import uvicorn
    http = requests.Session()
    http.trust_env = False
    runtime, store, cid, client = setup
    entered, release = threading.Event(), threading.Event()
    original = client.chat_messages
    def blocking(**kwargs):
        entered.set()
        assert release.wait(10)
        return original(**kwargs)
    monkeypatch.setattr(client, "chat_messages", blocking)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(api.app, lifespan="off", log_level="error"))
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    deadline = time.monotonic() + 5
    while not server.started and time.monotonic() < deadline:
        time.sleep(.01)
    assert server.started
    base = f"http://127.0.0.1:{port}/api/conversations/{cid}"
    request = {"question": "你好", "request_id": "tcp", "thinking_enabled": False, "reasoning_effort": "low"}
    try:
        cursor = 0
        with http.post(base + "/messages/stream", json=request, stream=True, timeout=5) as response:
            assert response.status_code == 200 and entered.wait(3)
            for raw in response.iter_lines(chunk_size=1, decode_unicode=True):
                if raw.startswith("id:"):
                    cursor = int(raw[3:])
                if raw == "event: progress":
                    break
        tid = store.get(cid)["turns"][-1]["task_id"]
        assert cursor > 0 and store.task(cid, tid)["status"] == "running"
        with http.post(base + "/messages/stream", json=request, stream=True, timeout=5) as repeated:
            assert repeated.status_code == 200
        release.set()
        turn = wait(store, cid, tid)
        response = http.get(base + f"/tasks/{tid}/events?after_seq={cursor}", timeout=5)
        assert response.status_code == 200 and "event: answer_delta" in response.text and "event: final" in response.text
        assert turn["status"] == "completed" and len(client.calls) == 1
        before = store._new_path(cid).read_bytes()
        assert http.get(base, timeout=5).status_code == 200
        assert http.post(base + "/messages", json=request, timeout=5).json()["turn"]["task_id"] == tid
        assert before == store._new_path(cid).read_bytes() and len(client.calls) == 1
    finally:
        release.set()
        runtime.shutdown()
        server.should_exit = True
        thread.join(5)
        sock.close()
        http.close()
        assert not thread.is_alive()


@pytest.mark.fault
@pytest.mark.parametrize("termination", ["terminate", "kill"])
def test_real_process_signal_and_restart_never_reexecute(tmp_path, termination):
    import os
    import subprocess
    import sys
    root = tmp_path / "signal"
    env = {**os.environ, "LLM_API_KEY": "", "EMBEDDING_API_KEY": "", "DATABASE_URL": "", "TEST_DATABASE_URL": "",
           "QA_MODE": "demo", "QA_DISABLE_POSTGRES": "true", "QA_RESEARCH_CONTEXT_WINDOW": "65536",
           "QA_RESEARCH_OUTPUT_RESERVE": "128"}
    process = subprocess.Popen([sys.executable, "-m", "tests.support.ordinary", str(root)], env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 8
        while not (root / "entered").exists() or not (root / "identity").exists():
            if process.poll() is not None or time.monotonic() > deadline:
                pytest.fail("process did not enter ordinary model call")
            time.sleep(.01)
        cid, tid = (root / "identity").read_text().splitlines()
        getattr(process, termination)()
        if termination == "terminate":
            deadline = time.monotonic() + 5
            store = ConversationStore(root / "conversations")
            while store.task(cid, tid)["status"] != "interrupted" and time.monotonic() < deadline:
                time.sleep(.01)
            assert store.task(cid, tid)["status"] == "interrupted"
            (root / "release").touch()
        process.communicate(timeout=6)
        if termination == "terminate":
            assert process.returncode == 0
        else:
            assert process.returncode < 0
        store = ConversationStore(root / "conversations")
        store.recover_tasks()
        saved = store.task(cid, tid)
        assert saved["status"] == "interrupted" and not saved.get("research") and not saved.get("answer")
        assert (root / "calls").read_text().splitlines() == ["model-request"]
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)


def test_observer_and_result_drop_private_provider_extras(setup, monkeypatch, caplog):
    _, store, cid, client = setup
    usage = {"total_tokens": 12, "completion_tokens_details": {"reasoning_tokens": 3, "prompt": "private-text"},
             "prompt": "private-text", "api_key": "private-key"}
    def answer(**kwargs):
        client.observer({"http_status": 200, "usage": usage, "request": {"messages": "private-text", "api_key": "private-key"}})
        return ChatTextResult(content="安全正文", usage=usage, finish_reason="stop")
    monkeypatch.setattr(client, "chat_messages", answer)
    with caplog.at_level("INFO", logger="aika.conversation_tasks"):
        turn = wait(store, cid, submit(setup)["task_id"])
    assert turn["result"]["diagnostics"]["usage"] == {"total_tokens": 12, "completion_tokens_details": {"reasoning_tokens": 3}}
    assert "private-" not in json.dumps(store.get(cid))
    records = [row for row in caplog.records if row.message == "ordinary_model_request"]
    assert len(records) == 1 and "private-" not in json.dumps(records[0].usage)
