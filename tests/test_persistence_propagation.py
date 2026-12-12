"""p8 fault injection in disposable directories: terminal failures never disappear."""
import asyncio
import errno
import os
import stat
import threading

import pytest

from aika import conversation_store as cs, research_workspace as ws
from aika.conversation_sink import TaskEventSink
from aika.conversation_tasks import ConversationTaskRuntime
from aika.research_context import ContextBudget
from aika.research_errors import ResearchPersistenceError
from aika.research_operations import ExecutionStopped
from aika.research_runtime import TaskResearchRuntime
from aika.task_lifecycle import ExecutionLifecycle
from tests.support.workspace import make_store, query_store


def runtime_for(store, cid, state):
    return TaskResearchRuntime(store, cid, state.task_id, state.attempt_id,
                               budget=ContextBudget(32768, 4096, 1024, 2048))


def test_cancelled_tail_counted_and_late_fragments_rejected(tmp_path):
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    sink({'type': 'answer_delta', 'content': '未保存'})
    scope = ExecutionLifecycle(); scope.stop()
    with scope.using(), pytest.raises(ExecutionStopped, match='关闭'):
        sink.flush()
    with pytest.raises(ExecutionStopped):
        sink({'type': 'answer_delta', 'content': '迟到'})
    observation = store.execution_observation(cid, 'task', state.attempt_id)
    assert observation['kind'] == 'cancelled'
    assert (observation['pending_fragments'], observation['pending_characters']) == (1, 3)
    assert (observation['rejected_fragments'], observation['rejected_characters']) == (1, 2)
    assert sink.pending == [] and cid not in store.execution_disabled
    assert store.task(cid, 'task').get('answer', '') == ''


def test_stale_attempt_does_not_write_failure_to_new_attempt(tmp_path):
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    sink({'type': 'answer_delta', 'content': 'old'})
    runtime.attempt_id = 'obsolete'
    before = store._new_path(cid).read_bytes()
    with pytest.raises(ExecutionStopped):
        sink.flush()
    assert store._new_path(cid).read_bytes() == before and runtime.fatal_error is None
    assert store.execution_observation(cid, 'task', 'obsolete')['kind'] == 'stale_attempt'


@pytest.mark.parametrize('fault,kind', [('read', 'read'), ('temp_write', 'write'), ('fsync', 'write'),
                                        ('replace', 'write'), ('dirsync', 'commit_unknown')])
def test_sink_failure_is_sticky_and_never_retries_events_or_budget(tmp_path, monkeypatch, fault, kind):
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    sink({'type': 'answer_delta', 'content': 'pending'})
    path = store._new_path(cid)
    before = path.read_bytes()
    old_turn = store.task(cid, 'task')
    replaced = []
    with monkeypatch.context() as patch:
        if fault == 'read':
            original = ws.Path.read_bytes
            def read(p):
                if p == path:
                    raise OSError(errno.EIO, 'private read detail')
                return original(p)
            patch.setattr(ws.Path, 'read_bytes', read)
        elif fault == 'temp_write':
            original = ws.Path.open
            def opened(p, *a, **kw):
                if p.suffix == '.tmp' and a and a[0] == 'xb':
                    raise OSError(errno.ENOSPC, 'private write detail')
                return original(p, *a, **kw)
            patch.setattr(ws.Path, 'open', opened)
        elif fault == 'fsync':
            original = os.fsync
            def sync(fd):
                if stat.S_ISREG(os.fstat(fd).st_mode):
                    raise OSError(errno.EIO, 'private sync detail')
                return original(fd)
            patch.setattr(os, 'fsync', sync)
        elif fault == 'replace':
            def replace(*args):
                raise OSError(errno.EIO, 'private replace detail')
            patch.setattr(os, 'replace', replace)
        else:
            original_replace, original_sync = os.replace, ws.sync_directory
            def replace(*args):
                original_replace(*args); replaced.append(True)
            def sync(p):
                if replaced:
                    raise OSError(errno.EIO, 'private directory detail')
                return original_sync(p)
            patch.setattr(os, 'replace', replace)
            patch.setattr(ws, 'sync_directory', sync)
        with pytest.raises(ResearchPersistenceError) as error:
            sink.flush()
        assert error.value.kind == kind
    assert sink.pending == ['pending'] and runtime.fatal_error is not None
    after = path.read_bytes()
    if fault != 'dirsync':
        assert after == before
    else:
        assert store.task(cid, 'task')['answer'] == 'pending'
        assert store._uncertain_commits[cid]['readback'] == 'candidate_visible'
    for action in [sink.flush, lambda: sink({'type': 'answer_delta', 'content': 'late'}),
                   lambda: runtime.commit(events=[{'type': 'answer_delta', 'content': 'retry'}]),
                   lambda: runtime.publish({'answer': 'fake completed'})]:
        with pytest.raises(ResearchPersistenceError):
            action()
    assert path.read_bytes() == after
    assert store.task(cid, 'task')['research']['budget'] == old_turn['research']['budget']
    assert store.execution_observation(cid, 'task', state.attempt_id)['kind'] == kind
    # Ordinary exception unwind releases Store/RLock; never manually unlock it.
    finished = threading.Event()
    worker = threading.Thread(target=lambda: (store.get(cid), finished.set()))
    worker.start(); worker.join(3)
    assert finished.is_set()


def test_failed_event_flush_retains_buffer(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    runtime.pending_events = [{'type': 'role_event', 'stage': 'plan', 'role_id': 'chief',
                               'step_id': 'plan', 'status': 'running', 'summary': 'pending'}]
    def fail(*args, **kwargs):
        raise OSError('injected')
    monkeypatch.setattr(cs, 'atomic_write', fail)
    with pytest.raises(ResearchPersistenceError):
        runtime.flush_events('plan')
    assert len(runtime.pending_events) == 1
    assert store.execution_observation(cid, 'task', state.attempt_id)['pending_events'] == 1


def test_uncertain_commit_is_not_compensated_or_repeated(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    original = cs.atomic_write
    def uncertain(path, data):
        original(path, data)
        raise ws.CommitUncertainError('injected after replace')
    monkeypatch.setattr(cs, 'atomic_write', uncertain)
    with pytest.raises(ResearchPersistenceError) as error:
        runtime.commit(events=[{'type': 'answer_delta', 'content': 'once'}])
    after = store._new_path(cid).read_bytes()
    def forbidden(*args, **kwargs):
        pytest.fail('uncertain commit must not trigger a compensation write')
    monkeypatch.setattr(store, 'record_resume_failure', forbidden)
    reply = ConversationTaskRuntime()._compensate(store, cid, 'task', {}, error.value, state.attempt_id)
    assert reply['commit_outcome'] == 'unknown' and not reply['persisted']
    assert store._new_path(cid).read_bytes() == after
    captured = store.capture(cid)['turns'][0]
    assert captured['status'] == 'interrupted' and captured.get('answer', '') == ''
    assert captured['recovery']['commit_outcome'] == 'unknown'
    assert captured['events'] == cs.decode_json(store._uncertain_commits[cid]['before_bytes'])['turns'][0]['events']
    response = store.resume_response(cid, store.task(cid, 'task'))
    assert response['status'] == response['attempt_status'] == 'interrupted'
    with pytest.raises(cs.RecoveryConflict):
        store.check_resume(cid, 'task', request_id='again', expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision)


def test_disk_wait_keeps_lock_owned_until_writer_returns(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    entered, release, observed = threading.Event(), threading.Event(), threading.Event()
    original = cs.atomic_write
    def slow(path, data):
        entered.set()
        assert release.wait(5)
        original(path, data)
    monkeypatch.setattr(cs, 'atomic_write', slow)
    writer = threading.Thread(target=lambda: store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={}))
    writer.start(); assert entered.wait(3)
    reader = threading.Thread(target=lambda: (store.get(cid), observed.set()))
    reader.start()
    try:
        assert not observed.wait(.05)
        assert writer.is_alive() and reader.is_alive()
    finally:
        release.set(); writer.join(5); reader.join(5)
    assert observed.is_set() and not writer.is_alive()


def test_completed_bytes_with_uncertain_directory_never_publish_success(tmp_path, monkeypatch):
    from aika.api_streaming import conversation_task_events
    from aika.research_protocol import public_conversation
    store = cs.ConversationStore(tmp_path)
    cid = store.create()['id']
    store.begin_task(cid, {'task_id': 'legacy', 'request_id': 'q', 'question': 'q',
        'status': 'running', 'events': [], 'answer': '', 'result': {}})
    before = store.task(cid, 'legacy')
    original = cs.atomic_write
    def uncertain(path, data):
        original(path, data)
        raise ws.CommitUncertainError('directory sync failed')
    monkeypatch.setattr(cs, 'atomic_write', uncertain)
    with pytest.raises(ws.CommitUncertainError):
        store.update_task(cid, 'legacy', status='completed', answer='unconfirmed report',
                          result={'answer': 'unconfirmed report'}, event={'type': 'task', 'status': 'completed'})
    assert store.task(cid, 'legacy')['status'] == 'completed'  # Disk visibility is not acknowledgement.
    projected = public_conversation(store, store.capture(cid))['turns'][0]
    assert projected['status'] == 'interrupted' and projected['outcome'] is None
    assert projected['recovery']['stored_status'] == 'completed'
    assert projected['recovery']['commit_outcome'] == 'unknown'
    assert projected['events'] == before['events'] and projected['answer'] == before['answer']
    async def collect():
        return [block async for block in conversation_task_events(store, cid, 'legacy')]
    blocks = asyncio.run(collect())
    assert 'unconfirmed report' not in ''.join(blocks)
    assert '"status": "completed"' not in ''.join(blocks)
    assert '"commit_outcome": "unknown"' in ''.join(blocks)


def test_integrity_failure_preserves_buffer_and_original_record(tmp_path):
    from aika.research_checkpoint import ResearchUpdates
    from aika.research_state import ArtifactEntry
    store, cid, state = query_store(tmp_path)
    digest = store.save_research_object(cid, 'task', attempt_id=state.attempt_id, value={'original': True})
    entry = ArtifactEntry(artifact_id='note', content_hash=digest, type='note', plan_item_id='a', stage='query_wave')
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
                                    updates=ResearchUpdates(manifest_additions={'note': entry}))
    runtime = runtime_for(store, cid, state)
    sink = TaskEventSink(store, cid, 'task', runtime, clock=lambda: 0)
    sink({'type': 'answer_delta', 'content': 'uncommitted'})
    before = store._new_path(cid).read_bytes()
    store.workspace.object_path(cid, 'task', digest).write_bytes(b'damaged')
    with pytest.raises(ResearchPersistenceError) as error:
        sink.flush()
    assert error.value.kind == 'validation'
    assert sink.pending == ['uncommitted'] and store._new_path(cid).read_bytes() == before
    assert store.workspace.object_path(cid, 'task', digest).read_bytes() == b'damaged'


@pytest.mark.parametrize('readback', ['candidate_visible', 'original_visible', 'different', 'unreadable'])
def test_readback_is_observation_not_a_success_or_retry(tmp_path, monkeypatch, readback):
    import copy
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    before = store.get(cid)
    original_write, original_load = cs.atomic_write, store._load_path
    replaced = []
    def load(path):
        if replaced:
            if readback == 'unreadable':
                raise OSError('injected readback failure')
            if readback == 'original_visible':
                return copy.deepcopy(before)
            if readback == 'different':
                return {**copy.deepcopy(before), 'title': 'different'}
        return original_load(path)
    def write(path, data):
        original_write(path, data); replaced.append(True)
        raise ws.CommitUncertainError('directory sync failed')
    with monkeypatch.context() as patch:
        patch.setattr(cs, 'atomic_write', write)
        patch.setattr(store, '_load_path', load)
        with pytest.raises(ResearchPersistenceError) as caught:
            runtime.commit(events=[{'type': 'answer_delta', 'content': 'one'}])
    assert caught.value.kind == 'commit_unknown'
    assert store._uncertain_commits[cid]['readback'] == readback
    assert store.capture(cid)['turns'][0]['recovery']['commit_outcome'] == 'unknown'
    assert len([e for e in store.task(cid, 'task')['events'] if e.get('type') == 'answer_delta']) == 1


@pytest.mark.parametrize('boundary', ['reservation', 'settlement'])
def test_unknown_budget_commit_never_reserves_or_settles_twice(tmp_path, monkeypatch, boundary):
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    operation = None
    if boundary == 'settlement':
        operation = runtime.operations.prepare('llm_call', 'task', 'plan', 0, {'request': 'one'}, role='answer', calls_reserved=1)
    original = cs.atomic_write
    def uncertain(path, data):
        original(path, data)
        raise ws.CommitUncertainError('uncertain budget commit')
    monkeypatch.setattr(cs, 'atomic_write', uncertain)
    with pytest.raises(ResearchPersistenceError):
        if operation:
            runtime.operations.succeed(operation, {'response': 'one'})
        else:
            runtime.operations.prepare('llm_call', 'task', 'plan', 0, {'request': 'one'}, role='answer', calls_reserved=1)
    after = store._new_path(cid).read_bytes()
    for _ in range(2):
        with pytest.raises(ResearchPersistenceError):
            runtime.operations.prepare('llm_call', 'task', 'plan', 0, {'request': 'one'}, role='answer', calls_reserved=1)
    budget = store.task(cid, 'task')['research']['budget']
    assert len(budget['operations']) == 1 and budget['calls_reserved'] == 1
    assert budget['calls_used'] == int(boundary == 'settlement')
    assert store._new_path(cid).read_bytes() == after


@pytest.mark.parametrize('error', [ws.CommitUncertainError('uncertain'), OSError('write')])
def test_local_storage_error_outweighs_cancel_observation(tmp_path, error):
    from aika.generation_policy import fail_generation
    from aika.research_errors import PersistenceWriteError
    store, cid, state = make_store(tmp_path)
    store.observe_execution_failure(cid, 'task', state.attempt_id, 'write')
    store.observe_execution_failure(cid, 'task', state.attempt_id, 'cancelled')
    assert store.execution_observation(cid, 'task', state.attempt_id)['kind'] == 'write'
    scope = ExecutionLifecycle(); scope.stop()
    local_error = error if isinstance(error, ws.CommitUncertainError) else PersistenceWriteError('write')
    with scope.using(), pytest.raises(type(local_error)):
        fail_generation('request_failed', error=local_error)


@pytest.mark.parametrize('cached', [False, True])
def test_local_failure_never_becomes_json_fallback(tmp_path, monkeypatch, cached):
    from types import SimpleNamespace
    from aika.agents.centralized import CentralizedCoordinator
    from aika.research_errors import PersistenceWriteError
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    def fail(*args, **kwargs):
        raise ws.WorkspaceError('object_unreadable', 'one-shot EIO') if cached else PersistenceWriteError('disk')
    if cached:
        monkeypatch.setattr(store, 'read_research_artifact', fail)
        operation = SimpleNamespace(status='succeeded', artifact_refs=['saved'])
        call = lambda **kwargs: runtime.operations.output(operation)
    else:
        call = fail
    fallback = []
    coordinator = object.__new__(CentralizedCoordinator)
    coordinator.llm_budget = SimpleNamespace(research_runtime=runtime,
        client=lambda _: SimpleNamespace(chat_json=call), note_fallback=lambda *args: fallback.append(args))
    coordinator.llm_options = {}
    with pytest.raises(ResearchPersistenceError):
        coordinator._safe_json(role='planner', system_prompt='plan', user_prompt='q')
    assert not fallback and runtime.fatal_error is not None and cid in store.execution_disabled


def test_same_process_new_store_wrapper_cannot_bypass_unknown_fence(tmp_path, monkeypatch):
    store = cs.ConversationStore(tmp_path)
    cid = store.create()['id']
    store.begin_task(cid, {'task_id': 'task', 'request_id': 'q', 'question': 'q',
        'status': 'running', 'events': [], 'answer': '', 'result': {}})
    original = cs.atomic_write
    def uncertain(path, data):
        original(path, data)
        raise ws.CommitUncertainError('directory failed')
    monkeypatch.setattr(cs, 'atomic_write', uncertain)
    with pytest.raises(ws.CommitUncertainError):
        store.update_task(cid, 'task', status='completed', answer='report', result={'answer': 'report'})
    second = cs.ConversationStore(tmp_path)
    projected = second.capture(cid)['turns'][0]
    assert projected['status'] == 'interrupted'
    assert projected['recovery']['commit_outcome'] == 'unknown' and projected['answer'] == ''
    assert second.execution_disabled is store.execution_disabled


@pytest.mark.parametrize('kind', ['cancelled', 'write'])
@pytest.mark.parametrize('coalesce', [False, True])
def test_executor_originated_stop_counts_already_buffered_tail(tmp_path, monkeypatch, kind, coalesce):
    from types import SimpleNamespace
    from aika import conversation_sink
    from aika.research_errors import PersistenceWriteError
    monkeypatch.setenv('AIKA_STREAM_COALESCE_ENABLED', str(coalesce).lower())
    store, cid, state = make_store(tmp_path)
    runtime = runtime_for(store, cid, state)
    runtime.start = lambda: None
    scope = ExecutionLifecycle()
    real_sink = conversation_sink.TaskEventSink
    class FixedClockSink(real_sink):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs, clock=lambda: 0)
    monkeypatch.setattr(conversation_sink, 'TaskEventSink', FixedClockSink)
    def stream(*args, **kwargs):
        yield {'type': 'answer_delta', 'content': 'tail'}
        if kind == 'cancelled':
            scope.stop(); scope.require_active()
        raise PersistenceWriteError('injected writer error')
    turn = {**store.task(cid, 'task'), 'lead_role_id': 'chief', 'thinking_enabled': False, 'reasoning_effort': ''}
    with scope.using():
        ConversationTaskRuntime()._execute(store, cid, turn,
            SimpleNamespace(answer_question_stream=stream), lambda _: None, lambda c: c, None, runtime)
    observation = store.execution_observation(cid, 'task', state.attempt_id)
    assert observation['kind'] == kind
    if coalesce:
        assert (observation['pending_fragments'], observation['pending_characters']) == (0, 0)
        assert (observation['adapter_pending_fragments'], observation['adapter_pending_characters']) == (1, 4)
        assert observation['adapter_count_scope'] == 'raw_fragments'
    else:
        assert (observation['pending_fragments'], observation['pending_characters']) == (1, 4)
    assert store.task(cid, 'task')['status'] != 'completed'


def test_unknown_baseline_cannot_undo_source_redaction(tmp_path, monkeypatch):
    store = cs.ConversationStore(tmp_path)
    cid = store.create()['id']
    store.begin_task(cid, {'task_id': 'task', 'request_id': 'q', 'question': 'q',
        'status': 'running', 'events': [], 'answer': 'private original', 'result': {'answer': 'private original'}})
    original = cs.atomic_write
    def uncertain(path, data):
        original(path, data)
        raise ws.CommitUncertainError('directory failed')
    monkeypatch.setattr(cs, 'atomic_write', uncertain)
    with pytest.raises(ws.CommitUncertainError):
        store.update_task(cid, 'task', status='completed', answer='new unconfirmed', result={'answer': 'new unconfirmed'})
    redacted = store.get(cid)
    redacted['turns'][0].update(source_redacted=True, answer='[hidden]', result={}, events=[])
    visible = store.with_research_views(redacted)['turns'][0]
    assert visible['status'] == 'interrupted' and visible['source_redacted']
    assert 'private original' not in str(visible) and 'new unconfirmed' not in str(visible)
