import json

from aika.llm_client import OpenAICompatibleClient


def test_deepseek_payload_enables_thinking_by_default(monkeypatch) -> None:
    monkeypatch.setattr("aika.llm_client.load_dotenv", lambda path=None: None)
    monkeypatch.delenv("LLM_THINKING_ENABLED", raising=False)
    monkeypatch.delenv("LLM_ENABLE_THINKING", raising=False)
    monkeypatch.delenv("LLM_REASONING_EFFORT", raising=False)
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-v4-pro",
    )

    payload = client._build_payload(messages=[{"role": "user", "content": "hi"}], temperature=0.2)

    assert payload["thinking"] == {"type": "enabled"}
    assert payload["reasoning_effort"] == "high"
    assert "temperature" not in payload


def test_thinking_can_be_disabled(monkeypatch) -> None:
    monkeypatch.setenv("LLM_THINKING_ENABLED", "false")
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-v4-pro",
    )

    payload = client._build_payload(messages=[{"role": "user", "content": "hi"}], temperature=0.2)

    assert "thinking" not in payload
    assert "reasoning_effort" not in payload
    assert payload["temperature"] == 0.2


def test_deepseek_chat_disables_thinking_by_default(monkeypatch) -> None:
    monkeypatch.setattr("aika.llm_client.load_dotenv", lambda path=None: None)
    monkeypatch.delenv("LLM_THINKING_ENABLED", raising=False)
    monkeypatch.delenv("LLM_ENABLE_THINKING", raising=False)
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-chat",
    )

    payload = client._build_payload(messages=[{"role": "user", "content": "hi"}], temperature=0.2)

    assert "thinking" not in payload
    assert "reasoning_effort" not in payload


def test_siliconflow_disabled_thinking_sends_explicit_flag(monkeypatch) -> None:
    monkeypatch.setattr("aika.llm_client.load_dotenv", lambda path=None: None)
    monkeypatch.setenv("LLM_THINKING_ENABLED", "false")
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="https://api.siliconflow.cn/v1",
        model="Qwen/Qwen3.8-27B",
    )

    payload = client._build_payload(messages=[{"role": "user", "content": "hi"}], temperature=0.2)

    assert payload["enable_thinking"] is False
    assert "thinking" not in payload and "reasoning_effort" not in payload
    assert payload["temperature"] == 0.2


def test_thinking_can_be_overridden_per_request(monkeypatch) -> None:
    monkeypatch.setenv("LLM_THINKING_ENABLED", "false")
    client = OpenAICompatibleClient(
        api_key="test-key",
        base_url="https://api.deepseek.com/v1",
        model="deepseek-v4-pro",
    )

    payload = client._build_payload(
        messages=[{"role": "user", "content": "hi"}],
        temperature=0.2,
        thinking_enabled=True,
        reasoning_effort="medium",
    )

    assert payload["thinking"] == {"type": "enabled"}
    assert payload["reasoning_effort"] == "medium"
    assert "temperature" not in payload


def test_stream_chat_messages_parses_content_and_reasoning(monkeypatch) -> None:
    posted_payloads = []

    class FakeResponse:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def raise_for_status(self) -> None:
            return None

        def iter_lines(self, decode_unicode: bool = False):
            del decode_unicode
            first = {"choices": [{"delta": {"reasoning_content": "分析证据。"}}], "model": "test-model"}
            second = {"choices": [{"delta": {"content": "结论"}}], "model": "test-model"}
            yield f"data: {json.dumps(first)}"
            yield f"data: {json.dumps(second)}"
            yield "data: [DONE]"

    def fake_post(url, *, headers, json, timeout, stream):
        del url, headers, timeout
        posted_payloads.append(json)
        assert stream is True
        return FakeResponse()

    monkeypatch.setattr("aika.llm_client.requests.post", fake_post)
    client = OpenAICompatibleClient(api_key="test-key", base_url="https://example.com/v1", model="test-model")

    chunks = list(client.stream_chat_messages(messages=[{"role": "user", "content": "hi"}]))

    assert posted_payloads[0]["stream"] is True
    assert chunks[0].reasoning_content == "分析证据。"
    assert chunks[1].content == "结论"


def _stream_response(lines, *, status=200):
    class Response:
        status_code = status
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def raise_for_status(self):
            if self.status_code >= 400:
                import requests
                raise requests.HTTPError(str(self.status_code))
        def iter_lines(self, **kwargs):
            for line in lines:
                if isinstance(line, Exception):
                    raise line
                yield line
    return Response()


def test_stream_done_only_marks_transport_completion(monkeypatch):
    observed = []
    monkeypatch.setattr('aika.llm_client.requests.post', lambda *a, **k: _stream_response(['data: [DONE]']))
    client = OpenAICompatibleClient(api_key='test-key', base_url='https://example.com', model='test', request_observer=observed.append)
    from aika.request_observation import request_role
    with request_role('answer'):
        chunks = list(client.stream_chat_messages(messages=[]))
    assert chunks[-1].finish_reason == '[DONE]'
    assert len(observed) == 1 and observed[0]['complete'] and observed[0]['role'] == 'answer'


def test_stream_partial_network_error_never_retries(monkeypatch):
    import pytest
    import requests
    calls, observed = [], []
    def post(*args, **kwargs):
        calls.append(kwargs)
        return _stream_response(['data: ' + json.dumps({'choices': [{'delta': {'content': 'half'}}]}), requests.ConnectionError('connection lost')])
    monkeypatch.setattr('aika.llm_client.requests.post', post)
    client = OpenAICompatibleClient(api_key='test-key', base_url='https://example.com', model='test', max_retries=3, request_observer=observed.append)
    stream = client.stream_chat_messages(messages=[])
    assert next(stream).content == 'half'
    with pytest.raises(requests.ConnectionError): list(stream)
    assert len(calls) == len(observed) == 1 and not observed[0]['complete']
    assert observed[0]['error'] == 'ConnectionError'


def test_stream_request_attempt_limit_prevents_parameter_downgrade_retry(monkeypatch):
    import pytest
    calls, observed = [], []
    def post(*args, **kwargs):
        calls.append(kwargs)
        return _stream_response([], status=400)
    monkeypatch.setattr('aika.llm_client.requests.post', post)
    client = OpenAICompatibleClient(api_key='test-key', base_url='https://example.com', model='test', max_retries=3, request_attempt_limit=1, request_observer=observed.append)
    with pytest.raises(RuntimeError, match='HTTP 400'):
        list(client.stream_chat_messages(messages=[], thinking_enabled=True))
    assert len(calls) == len(observed) == 1
    assert observed[0]['parameter_downgrade']


def test_stream_terminal_contract(monkeypatch):
    import pytest
    for finish, valid in [('stop', True), ('length', False), ('content_filter', False), ('', False)]:
        calls = []
        data = {'choices': [{'delta': {'content': 'body'}, 'finish_reason': finish}]}
        def post(*args, **kwargs):
            calls.append(kwargs)
            return _stream_response(['data: ' + json.dumps(data)])
        monkeypatch.setattr('aika.llm_client.requests.post', post)
        client = OpenAICompatibleClient(api_key='test-key', base_url='https://example.com', model='test')
        stream = client.stream_chat_messages(messages=[])
        assert next(stream).content == 'body'
        if valid:
            assert list(stream) == []
        else:
            with pytest.raises(RuntimeError, match='LLM stream ended'): list(stream)
        assert len(calls) == 1


def test_stream_abnormal_finish_cannot_be_overridden_by_done(monkeypatch):
    import pytest
    data = {'choices': [{'delta': {'content': 'truncated'}, 'finish_reason': 'length'}]}
    monkeypatch.setattr('aika.llm_client.requests.post', lambda *a, **k: _stream_response(['data: ' + json.dumps(data), 'data: [DONE]']))
    client = OpenAICompatibleClient(api_key='test-key', base_url='https://example.com', model='test')
    stream = client.stream_chat_messages(messages=[])
    assert next(stream).content == 'truncated'
    with pytest.raises(RuntimeError, match='length'): list(stream)


def test_stream_retry_before_output_observes_each_physical_request(monkeypatch):
    import requests
    observed, calls = [], []
    def post(*args, **kwargs):
        calls.append(kwargs)
        if len(calls) == 1:
            raise requests.ConnectionError('connection lost')
        return _stream_response(['data: [DONE]'])
    monkeypatch.setattr('aika.llm_client.requests.post', post)
    monkeypatch.setattr('aika.llm_client.time.sleep', lambda _: None)
    client = OpenAICompatibleClient(api_key='test-key', base_url='https://example.com', model='test', max_retries=2, request_observer=observed.append)
    assert list(client.stream_chat_messages(messages=[]))[-1].finish_reason == '[DONE]'
    assert len(calls) == len(observed) == 2
    assert observed[0]['error'] == 'ConnectionError' and observed[1]['complete']
    assert observed[0]['request_id'] == observed[1]['request_id']
    assert [r['attempt'] for r in observed] == [1, 2]
