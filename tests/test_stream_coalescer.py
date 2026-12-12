"""P13 buffering correctness before any performance interpretation."""
from contextvars import ContextVar
import threading
import time
from types import SimpleNamespace

import pytest

from aika.conversation_sink import TaskEventSink
from aika.langgraph_runner import LangGraphAgentRunner
from aika.research_context import ContextBudget
from aika.research_operations import ExecutionStopped
from aika.research_runtime import TaskResearchRuntime
from aika.stream_coalescer import StreamCoalescer, coalescing_enabled, task_delivery_sink
from aika.task_lifecycle import ExecutionLifecycle
from tests.support.tails import replace_generation
from tests.support.workspace import query_store, current


def delivery(path, clock=time.monotonic):
    store, cid, state = query_store(path)
    replace_generation(store, cid, state, 'g1')
    runtime = TaskResearchRuntime(store, cid, 'task', state.attempt_id,
        budget=ContextBudget(32768, 4096, 1024, 2048))
    runtime.active_generation = SimpleNamespace(operation_id='g1')
    runtime.generation_identity.set('g1')
    sink = TaskEventSink(store, cid, 'task', runtime, clock=clock)
    return store, cid, runtime, StreamCoalescer(sink, clock=clock)


def test_default_c_and_explicit_d(tmp_path, monkeypatch):
    monkeypatch.delenv('AIKA_STREAM_COALESCE_ENABLED', raising=False)
    store, cid, _ = query_store(tmp_path)
    assert type(task_delivery_sink(store, cid, 'task')) is TaskEventSink
    monkeypatch.setenv('AIKA_STREAM_COALESCE_ENABLED', 'true')
    sink = task_delivery_sink(store, cid, 'task')
    assert isinstance(sink, StreamCoalescer)
    sink.close()
    assert not coalescing_enabled({})
    with pytest.raises(ValueError):
        coalescing_enabled({'AIKA_STREAM_COALESCE_ENABLED': 'maybe'})


@pytest.mark.parametrize('fragments', [
    ['a'] * 63 + ['🧠'], ['中文', '\u0301', '\n', '🧠', 'tail'], ['长🧠'] * 120, ['x' * 10000, '尾'],
])
def test_unicode_long_fragments_and_immediate_tail(tmp_path, fragments):
    store, cid, runtime, sink = delivery(tmp_path, clock=lambda: 0)
    try:
        for content in fragments:
            sink({'type': 'answer_delta', 'content': content})
        sink.flush()
        turn = store.task(cid, 'task')
        assert turn['answer'] == ''.join(fragments)
        assert ''.join(e.get('content', '') for e in turn['events'] if e['type'] == 'answer_delta') == ''.join(fragments)
        assert not sink.pending
        counts = sink.report_tail()
        assert counts['adapter']['accepted_fragments'] == len(fragments)
        assert counts['adapter']['emitted_characters'] == len(''.join(fragments))
        assert counts['sink_committed_characters'] == len(''.join(fragments))
    finally:
        sink.close()
    assert not sink.thread.is_alive()


def test_independent_timer_preserves_context_and_original_sink(tmp_path, monkeypatch):
    store, cid, runtime, sink = delivery(tmp_path)
    arrived = threading.Event()
    marker = ContextVar('marker', default=None)
    marker.set('producer')
    original = sink.sink.__class__.__call__
    observations = []
    def emit(inner, event):
        observations.append(marker.get())
        original(inner, event)
        arrived.set()
    monkeypatch.setattr(TaskEventSink, '__call__', emit)
    try:
        sink({'type': 'answer_delta', 'content': 'single fragment then silence'})
        assert arrived.wait(3)
        assert observations == ['producer']
        assert not sink.fragments and sink.sink.pending
        # 100ms emission only transfers to the original sink, not durability.
        assert store.task(cid, 'task')['answer'] == ''
        sink.flush()
        assert store.task(cid, 'task')['answer'] == 'single fragment then silence'
    finally:
        sink.close()


def test_size_and_timer_race_emits_each_character_once(tmp_path):
    store, cid, _, sink = delivery(tmp_path)
    try:
        sink({'type': 'answer_delta', 'content': 'a' * 63})
        # Force the oldest deadline due while the size-triggering producer owns
        # the same mutex; both timer and producer see the one buffer.
        with sink.lock:
            sink.deadline = sink.clock() - 1
            sink.condition.notify_all()
            sink({'type': 'answer_delta', 'content': 'b'})
        sink.flush()
        assert store.task(cid, 'task')['answer'] == 'a' * 63 + 'b'
        assert sink.emitted_fragments == 2 and sink.emitted_events == 1
    finally:
        sink.close()


def test_late_old_identity_does_not_poison_valid_buffer(tmp_path):
    store, cid, runtime, sink = delivery(tmp_path, clock=lambda: 0)
    try:
        sink({'type': 'answer_delta', 'content': 'valid'})
        for extra in [{'generation_id': 'old'}, {'attempt_id': 'old'}]:
            with pytest.raises(ExecutionStopped):
                sink({'type': 'answer_delta', 'content': 'late', **extra})
        assert sink.fragments == ['valid'] and sink.failure is None
        sink.flush()
        assert store.task(cid, 'task')['answer'] == 'valid'
        assert sink.report_tail()['adapter']['rejected_characters'] == 8
        # An old implicit producer context is rejected as well.
        runtime.generation_identity.set('old')
        with pytest.raises(ExecutionStopped):
            sink({'type': 'answer_delta', 'content': 'old context'})
    finally:
        sink.close()


def test_replacement_cannot_relabel_adapter_tail(tmp_path):
    store, cid, runtime, sink = delivery(tmp_path, clock=lambda: 0)
    try:
        sink({'type': 'answer_delta', 'content': 'old buffered'})
        replace_generation(store, cid, current(store, cid), 'g2')
        runtime.active_generation = SimpleNamespace(operation_id='g2')
        runtime.generation_identity.set('g2')
        with pytest.raises(ExecutionStopped):
            sink.flush()
        assert store.task(cid, 'task')['answer'] == ''
        assert sink.failure is not None
    finally:
        sink.close()


def test_timer_emit_failure_latched_no_retry(tmp_path, monkeypatch):
    store, cid, _, sink = delivery(tmp_path)
    failed = threading.Event()
    def broken(*args):
        failed.set()
        raise OSError('injected emit failure')
    monkeypatch.setattr(TaskEventSink, '__call__', broken)
    try:
        sink({'type': 'answer_delta', 'content': 'uncommitted'})
        assert failed.wait(3)
        sink.thread.join(3)
        assert sink.failure is not None and not sink.thread.is_alive()
        with pytest.raises(Exception) as first:
            sink.flush()
        with pytest.raises(type(first.value)):
            sink({'type': 'answer_delta', 'content': 'late'})
        assert store.task(cid, 'task')['answer'] == ''
        assert sink.report_tail()['adapter']['pending_characters'] == 11
    finally:
        sink.close()


def test_shutdown_owns_adapter_and_sink_tail(tmp_path):
    store, cid, _, sink = delivery(tmp_path)
    scope = ExecutionLifecycle()
    scope.register_sink(sink)
    try:
        with scope.using():
            sink({'type': 'answer_delta', 'content': 'accepted tail'})
        scope.stop()
        with pytest.raises(ExecutionStopped):
            sink({'type': 'answer_delta', 'content': 'late'})
        # Actual worker exception/finally path may precede the shutdown flusher.
        with pytest.raises(ExecutionStopped):
            sink.abort(ExecutionStopped('cancelled', 'stopped producer'))
        sink.close()
        assert sink.failure is None
        thread = scope.start_tail_flush(time.monotonic() + 5)
        thread.join(5)
        assert not thread.is_alive() and not scope.flush_incomplete
        assert store.task(cid, 'task')['answer'] == 'accepted tail'
        assert not sink.pending
    finally:
        sink.close()
        scope.drain()


def test_expired_shutdown_keeps_uncommitted_adapter_counts(tmp_path):
    store, cid, _, sink = delivery(tmp_path, clock=lambda: 0)
    scope = ExecutionLifecycle()
    scope.register_sink(sink)
    try:
        with scope.using():
            sink({'type': 'answer_delta', 'content': 'tail'})
        scope.stop()
        scope.start_tail_flush(time.monotonic() - 1).join(5)
        assert scope.flush_incomplete
        assert store.task(cid, 'task')['answer'] == ''
        assert sink.report_tail()['adapter']['pending_characters'] == 4
    finally:
        sink.close()
        scope.drain()


def test_stop_after_inner_acceptance_does_not_duplicate_shutdown_tail(tmp_path):
    store, cid, _, sink = delivery(tmp_path, clock=lambda: 0)
    scope = ExecutionLifecycle()
    scope.register_sink(sink)
    def stop_during_sink_clock():
        scope.stop()
        return 1
    sink.sink.clock = stop_during_sink_clock
    try:
        with scope.using():
            sink({'type': 'answer_delta', 'content': 'accepted once'})
            with pytest.raises(ExecutionStopped):
                sink.flush()
        assert sink.failure is None
        assert not sink.fragments and sink.sink.pending == ['accepted once']
        sink.close()
        scope.start_tail_flush(time.monotonic() + 5).join(5)
        assert not scope.flush_incomplete
        assert store.task(cid, 'task')['answer'] == 'accepted once'
        assert sink.report_tail()['adapter']['emitted_events'] == 1
    finally:
        sink.close()
        scope.drain()


def test_thread_start_failure_accepts_no_fragment(tmp_path, monkeypatch):
    _, _, _, sink = delivery(tmp_path)
    def broken(thread):
        raise RuntimeError('start failed')
    monkeypatch.setattr(threading.Thread, 'start', broken)
    with pytest.raises(RuntimeError):
        sink({'type': 'answer_delta', 'content': 'unaccepted'})
    assert sink.thread is None and not sink.pending
    sink.close()


def test_real_callback_uses_d_and_phase_flush(tmp_path):
    store, cid, runtime, sink = delivery(tmp_path, clock=lambda: 0)
    runtime.delivery_sink = sink
    prefix = store.task(cid, 'task')['events']
    try:
        for content in ['first', 'second']:
            LangGraphAgentRunner._callback({'research_runtime': runtime},
                {'type': 'answer_delta', 'content': content})
        assert store.task(cid, 'task')['answer'] == ''
        runtime.flush_delivery()
        turn = store.task(cid, 'task')
        assert turn['answer'] == 'firstsecond'
        assert turn['events'][:len(prefix)] == prefix
        assert not sink.pending
    finally:
        sink.close()


@pytest.mark.parametrize('coalesce', [False, True])
def test_each_emission_keeps_callback_and_sink_activity_checks(tmp_path, monkeypatch, coalesce):
    _, _, runtime, adapter = delivery(tmp_path, clock=lambda: 0)
    runtime.delivery_sink = adapter if coalesce else adapter.sink
    calls = []
    original = runtime.require_active
    def checked(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(runtime, 'require_active', checked)
    try:
        LangGraphAgentRunner._callback({'research_runtime': runtime},
            {'type': 'answer_delta', 'content': 'x' * 64})
        assert len(calls) == 2
        runtime.flush_delivery()
    finally:
        adapter.close()
