"""P12: committed prefixes, controlled shutdown and generation replacement."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from aika.conversation_sink import TaskEventSink
from aika.conversation_store import ConversationStore, InactiveAttemptError, ConversationConflictError
from aika.conversation_tasks import ConversationTaskRuntime
from aika.research_context import ContextBudget
from aika.research_operations import ExecutionStopped
from aika.research_runtime import TaskResearchRuntime
from aika.task_lifecycle import ExecutionLifecycle, current_lifecycle, shutdown_flush_seconds
from tests.support.workspace import query_store, current
from tests.support.tails import replace_generation


def runtime_for(store, cid):
    state = current(store, cid)
    return TaskResearchRuntime(store, cid, state.task_id, state.attempt_id,
        budget=ContextBudget(32768, 4096, 1024, 2048))


def test_generation_replacement_clears_current_text_preserves_history_and_rejects_old(tmp_path):
    store, cid, state = query_store(tmp_path)
    replace_generation(store, cid, state, 'g1')
    runtime = runtime_for(store, cid)
    runtime.active_generation = SimpleNamespace(operation_id='g1')
    runtime.event({'type': 'answer_delta', 'content': 'old draft'})
    prefix = store.task(cid, 'task')['events']
    replace_generation(store, cid, current(store, cid), 'g2')
    turn = ConversationStore(tmp_path).task(cid, 'task')
    assert turn['answer'] == '' and turn['events'][:len(prefix)] == prefix
    before = store._new_path(cid).read_bytes()
    with pytest.raises(InactiveAttemptError):
        store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={},
            events=[{'type': 'answer_delta', 'generation_id': 'g1', 'content': 'late'}])
    assert store._new_path(cid).read_bytes() == before
    runtime.active_generation = SimpleNamespace(operation_id='g2')
    with pytest.raises(ExecutionStopped):
        runtime.event({'type': 'answer_delta', 'generation_id': 'g1', 'content': 'late'})
    runtime.event({'type': 'answer_delta', 'content': 'new draft'})
    assert store.task(cid, 'task')['answer'] == 'new draft'
    with pytest.raises(InactiveAttemptError):
        store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={},
            events=[{'type': 'draft_replaced', 'generation_id': 'g1'}])
    runtime.generation_identity.set('g1')
    with pytest.raises(ExecutionStopped):
        runtime.event({'type': 'answer_delta', 'content': 'old context without explicit identity'})
    assert store.task(cid, 'task')['answer'] == 'new draft'


def test_pending_identity_cannot_be_relabelled_after_replacement(tmp_path):
    store, cid, state = query_store(tmp_path)
    replace_generation(store, cid, state, 'g1')
    runtime = runtime_for(store, cid)
    runtime.active_generation = SimpleNamespace(operation_id='g1')
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    sink({'type': 'answer_delta', 'content': 'old buffered'})
    replace_generation(store, cid, current(store, cid), 'g2')
    runtime.active_generation = SimpleNamespace(operation_id='g2')
    with pytest.raises(ExecutionStopped):
        sink.flush()
    assert store.task(cid, 'task')['answer'] == ''


def test_old_fragment_cannot_poison_current_generation_buffer(tmp_path):
    store, cid, state = query_store(tmp_path)
    replace_generation(store, cid, state, 'current-generation')
    runtime = runtime_for(store, cid)
    runtime.active_generation = SimpleNamespace(operation_id='current-generation')
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    sink({'type': 'answer_delta', 'content': 'valid'})
    with pytest.raises(ExecutionStopped):
        sink({'type': 'answer_delta', 'generation_id': 'old-generation', 'content': 'late'})
    assert sink.pending == ['valid'] and sink.failure is None
    sink.flush()
    assert store.task(cid, 'task')['answer'] == 'valid'
    assert sink.report_tail()['rejected_characters'] == 4


def test_normal_flush_and_tail_layer_counts(tmp_path):
    store, cid, _ = query_store(tmp_path)
    runtime = runtime_for(store, cid)
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    runtime.observe_model_fragment(SimpleNamespace(content='accepted'))
    runtime.observe_model_fragment(SimpleNamespace(content='not accepted'))
    sink({'type': 'answer_delta', 'content': 'accepted'})
    before = sink.report_tail()
    assert before['pending_characters'] == 8 and before['upstream_tail'] == 'unknown'
    sink.flush()
    after = sink.report_tail()
    assert after['pending_characters'] == 0 and after['sink_committed_characters'] == 8
    assert after['model_stream_received']['unknown']['characters'] == 20
    assert after['not_accepted_characters']['unknown'] == 12
    assert after['confirmed_last_seq'] == store.task(cid, 'task')['events'][-1]['seq']
    assert after['confirmed_answer_characters'] == 8
    assert store.task(cid, 'task')['answer'] == 'accepted'
    saved = store.stream_tail_observation(cid, 'task', runtime.attempt_id)
    runtime.observe_model_fragment(SimpleNamespace(content='later'))
    assert saved == store.stream_tail_observation(cid, 'task', runtime.attempt_id)
    assert after['model_stream_received']['unknown']['characters'] == 20


def test_quiesce_flushes_only_already_accepted_tail(tmp_path):
    store, cid, _ = query_store(tmp_path)
    runtime = runtime_for(store, cid)
    scope = ExecutionLifecycle()
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    scope.register_sink(sink)
    with scope.using():
        sink({'type': 'answer_delta', 'content': 'accepted tail'})
    scope.stop()
    with pytest.raises(ExecutionStopped):
        sink({'type': 'answer_delta', 'content': 'late'})
    assert sink.pending == ['accepted tail']
    thread = scope.start_tail_flush(time.monotonic() + 5)
    thread.join(2)
    assert not thread.is_alive() and not scope.flush_incomplete
    assert store.task(cid, 'task')['answer'] == 'accepted tail'


def test_frozen_sink_keeps_storage_failure_above_later_cancellation(tmp_path):
    from aika.research_errors import ResearchPersistenceError
    store, cid, _ = query_store(tmp_path)
    scope = ExecutionLifecycle()
    sink = TaskEventSink(store, cid, 'task', runtime_for(store, cid), clock=lambda: 0)
    scope.register_sink(sink)
    sink({'type': 'answer_delta', 'content': 'tail'})
    error = ResearchPersistenceError(kind='commit_unknown')
    sink.failure = error
    scope.stop()
    with pytest.raises(ResearchPersistenceError) as observed:
        sink.abort(ExecutionStopped('cancelled', 'stopped'))
    assert observed.value is error
    assert store.execution_observation(cid, 'task', sink.research.attempt_id)['kind'] == 'commit_unknown'


def test_expired_flush_does_not_start_commit(tmp_path):
    store, cid, _ = query_store(tmp_path)
    scope = ExecutionLifecycle()
    sink = TaskEventSink(store, cid, 'task', runtime_for(store, cid), clock=lambda: 0)
    scope.register_sink(sink)
    sink({'type': 'answer_delta', 'content': 'tail'})
    scope.stop()
    thread = scope.start_tail_flush(time.monotonic() - 1)
    thread.join(2)
    assert not thread.is_alive() and scope.flush_incomplete
    assert not store.task(cid, 'task').get('answer')
    assert sink.report_tail()['pending_characters'] == 4


def test_flush_thread_start_failure_keeps_drain_usable(tmp_path, monkeypatch):
    store, cid, _ = query_store(tmp_path)
    scope = ExecutionLifecycle()
    sink = TaskEventSink(store, cid, 'task', runtime_for(store, cid), clock=lambda: 0)
    scope.register_sink(sink)
    sink({'type': 'answer_delta', 'content': 'tail'})
    scope.stop()
    monkeypatch.setattr(threading.Thread, 'start', lambda *a: (_ for _ in ()).throw(RuntimeError('exhausted')))
    assert scope.start_tail_flush(time.monotonic() + 5) is None
    assert scope.flush_incomplete and scope.flush_thread is None and not scope.threads
    scope.drain()
    assert sink.report_tail()['pending_characters'] == 4


def test_shutdown_deadline_retains_disk_thread_and_prevents_reopen(tmp_path, monkeypatch):
    from aika import conversation_store as cs
    store, cid, _ = query_store(tmp_path)
    task_runtime = ConversationTaskRuntime()
    accepted, entered, release, timed_out = (threading.Event() for _ in range(4))
    original = cs.atomic_write
    def blocked(path, data):
        if b'accepted-tail' in data and threading.current_thread().name == 'aika-tail-flush':
            entered.set()
            assert release.wait(5)
        return original(path, data)
    monkeypatch.setattr(cs, 'atomic_write', blocked)
    monkeypatch.setenv('AIKA_SHUTDOWN_FLUSH_SECONDS', '.03')
    import logging
    original_warning = logging.Logger.warning
    def warning(logger, message, *args, **kwargs):
        if message == 'shutdown_tail_flush_incomplete':
            timed_out.set()
        return original_warning(logger, message, *args, **kwargs)
    monkeypatch.setattr(logging.Logger, 'warning', warning)
    def worker():
        scope = current_lifecycle.get()
        sink = TaskEventSink(store, cid, 'task', runtime_for(store, cid), clock=lambda: 0)
        scope.register_sink(sink)
        sink({'type': 'answer_delta', 'content': 'accepted-tail'})
        accepted.set()
        assert release.wait(5)
    key = (str(store.directory.resolve()), cid, 'task')
    task_runtime._start_worker(key, store, worker, ())
    assert accepted.wait(2)
    scope = task_runtime._scopes[key]
    closer = threading.Thread(target=task_runtime.shutdown)
    closer.start()
    try:
        assert entered.wait(2) and timed_out.wait(2)
        assert closer.is_alive() and scope.flush_thread.is_alive()
        with pytest.raises(ConversationConflictError):
            task_runtime.reopen()
    finally:
        release.set()
        closer.join(5)
    assert not closer.is_alive() and not task_runtime._all_workers
    assert not scope.flush_thread.is_alive()
    assert store.task(cid, 'task')['answer'] == 'accepted-tail'
    assert store.task(cid, 'task')['status'] == 'interrupted'


def test_shutdown_owns_flusher_registered_after_parent_drain_snapshot(tmp_path, monkeypatch):
    store, cid, _ = query_store(tmp_path)
    runtime = ConversationTaskRuntime()
    registered, old_snapshot, parent_can_exit, flush_started, release = (threading.Event() for _ in range(5))
    def worker():
        scope = current_lifecycle.get()
        sink = TaskEventSink(store, cid, 'task', runtime_for(store, cid), clock=lambda: 0)
        scope.register_sink(sink)
        sink({'type': 'answer_delta', 'content': 'pending'})
        def early_drain():
            old_snapshot.set()
            assert parent_can_exit.wait(5)
        monkeypatch.setattr(scope, 'drain', early_drain)
        def blocked_flush():
            flush_started.set()
            assert release.wait(5)
            sink.flush()
        monkeypatch.setattr(sink, 'flush_on_shutdown', blocked_flush)
        original_start = scope.start_tail_flush
        def start(deadline):
            assert old_snapshot.wait(2)
            thread = original_start(deadline)
            parent_can_exit.set()
            return thread
        monkeypatch.setattr(scope, 'start_tail_flush', start)
        registered.set()
        assert scope.stopping.wait(5)
    key = (str(store.directory.resolve()), cid, 'task')
    runtime._start_worker(key, store, worker, ())
    assert registered.wait(2)
    parent = runtime._workers[key][0]
    monkeypatch.setenv('AIKA_SHUTDOWN_FLUSH_SECONDS', '.02')
    closer = threading.Thread(target=runtime.shutdown)
    closer.start()
    try:
        assert flush_started.wait(2)
        parent.join(2)
        assert not parent.is_alive() and not runtime._all_workers
        assert closer.is_alive()
        with pytest.raises(ConversationConflictError):
            runtime.reopen()
    finally:
        release.set()
        parent_can_exit.set()
        closer.join(5)
    assert not closer.is_alive()


def test_replacement_survives_immediate_process_exit_in_fresh_copy(tmp_path):
    original = tmp_path / 'original'
    store, cid, state = query_store(original)
    runtime = runtime_for(store, cid)
    runtime.event({'type': 'answer_delta', 'content': 'committed historical prefix'})
    replica = tmp_path / 'replica'
    shutil.copytree(original, replica)
    source_bytes = {str(p.relative_to(original)): p.read_bytes() for p in original.rglob('*') if p.is_file()}
    program = """
import os, sys
from aika.conversation_store import ConversationStore
from tests.support.workspace import current
from tests.support.tails import replace_generation
store=ConversationStore(sys.argv[1]); cid=sys.argv[2]
replace_generation(store,cid,current(store,cid),'replacement-before-exit')
os._exit(37)
"""
    child = subprocess.run([sys.executable, '-c', program, str(replica), cid], capture_output=True, timeout=10)
    assert child.returncode == 37, child.stderr.decode()
    restored = ConversationStore(replica).task(cid, 'task')
    assert restored['answer'] == ''
    assert restored['events'][-1]['type'] == 'draft_replaced'
    assert any(e.get('content') == 'committed historical prefix' for e in restored['events'])
    assert source_bytes == {str(p.relative_to(original)): p.read_bytes() for p in original.rglob('*') if p.is_file()}


def test_sigkill_preserves_committed_prefix_and_only_reports_observed_tail(tmp_path):
    store, cid, _ = query_store(tmp_path)
    runtime_for(store, cid).event({'type': 'answer_delta', 'content': 'saved-prefix'})
    program = """
import sys, json
from aika.conversation_store import ConversationStore
from aika.research_runtime import TaskResearchRuntime
from aika.research_context import ContextBudget
from aika.conversation_sink import TaskEventSink
store=ConversationStore(sys.argv[1]); cid=sys.argv[2]; state=store.task(cid,'task')['research']
r=TaskResearchRuntime(store,cid,'task',state['attempt_id'],budget=ContextBudget(32768,4096,1024,2048))
sink=TaskEventSink(store,cid,'task',r,clock=lambda:0)
sink({'type':'answer_delta','content':'not-committed'})
print(json.dumps(sink.report_tail()),flush=True)
sys.stdin.readline()
"""
    child = subprocess.Popen([sys.executable, '-c', program, str(tmp_path), cid],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        import select
        assert select.select([child.stdout], [], [], 10)[0]
        counts = json.loads(child.stdout.readline())
        assert counts['pending_characters'] == 13 and counts['upstream_tail'] == 'unknown'
        child.kill()
        child.wait(5)
    finally:
        if child.poll() is None:
            child.kill()
        child.communicate(timeout=5)
    restored = ConversationStore(tmp_path)
    assert restored.task(cid, 'task')['answer'] == 'saved-prefix'
    assert not restored.stream_tail_observation(cid, 'task', runtime_for(store, cid).attempt_id)


def test_shutdown_config_is_finite_positive_and_defaults_to_five():
    assert shutdown_flush_seconds({}) == 5
    for invalid in ['0', '-1', 'nan', 'inf', 'bad']:
        with pytest.raises(ValueError):
            shutdown_flush_seconds({'AIKA_SHUTDOWN_FLUSH_SECONDS': invalid})


@pytest.mark.usefixtures('enabled_research_resume')
@pytest.mark.parametrize('streaming', [False, True])
def test_complete_model_output_before_draft_checkpoint_reused_without_new_call(tmp_path, streaming):
    from tests.support.resume import setup, run_until, StopAfterCommit
    from aika.agents.roles import role_context
    store, cid, engine, runtime = setup(tmp_path / 'conversations')
    try:
        run_until(store, cid, engine, runtime, 'summarize')
        store.recover_tasks()
        stopped = runtime.state()
        runtime = TaskResearchRuntime.prepare_resume(store, cid, 'research', engine,
            expected_checkpoint_id=stopped.checkpoint_id, expected_revision=stopped.revision,
            source_status=lambda _: 'valid')
        if streaming:
            from aika.llm_client import ChatStreamChunk
            from tests.support.resume import CountedModel
            class FullStream(CountedModel):
                def stream_chat_messages(self, **kwargs):
                    self.counts['stream'] += 1
                    answer = super().chat_messages(**kwargs)
                    # Structured fake returns text directly for this method.
                    content = getattr(answer, 'content', answer)
                    yield ChatStreamChunk(content=str(content), finish_reason='stop')
            engine.llm_client = FullStream()
        original = runtime.finish_stage
        def stop(stage, graph):
            if stage == 'generate_answer':
                raise StopAfterCommit()  # successful physical model op, no draft checkpoint
            return original(stage, graph)
        runtime.finish_stage = stop
        with role_context(runtime.event), pytest.raises(StopAfterCommit):
            if streaming:
                from aika.langgraph_runner import LangGraphAgentRunner
                LangGraphAgentRunner(engine, research_runtime=runtime)._invoke(runtime.state().original_question,
                    None, thinking_enabled=False, reasoning_effort=None, streaming=True, progress_callback=runtime.event)
            else:
                engine.answer_question(runtime.state().original_question, research_runtime=runtime)
        calls = engine.llm_client.counts.copy()
        before = runtime.state()
        successes = [o.operation_id for o in before.budget.operations
                     if o.node == 'generate_answer' and o.kind == 'llm_call' and o.status == 'succeeded']
        assert successes and before.next_node == 'generate_answer'
        store.recover_tasks()
        interrupted = runtime.state()
        result = ConversationTaskRuntime().execute_research_checkpoint(store, cid, 'research', engine,
            expected_checkpoint_id=interrupted.checkpoint_id, expected_revision=interrupted.revision,
            source_status=lambda _: 'valid')
        after = store.task(cid, 'research')['research']
        assert result['answer']
        assert engine.llm_client.counts["answer"] == calls["answer"]
        assert engine.llm_client.counts["stream"] == calls["stream"]
        assert [o["operation_id"] for o in after["budget"]["operations"]
            if o["kind"] == "llm_call" and o["node"] == "generate_answer"] == successes
        assert {o['operation_id'] for o in after['budget']['operations'] if o['status'] == 'succeeded'} >= set(successes)
    finally:
        engine.close()
