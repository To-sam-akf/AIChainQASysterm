"""P11 deterministic race tests, with disposable durable stores."""
import asyncio
from dataclasses import replace
import threading

import pytest

from aika import api_streaming as streams, commit_notifications as notices
from aika.conversation_store import ConversationStore
from aika.sse_workers import SSEConfig, SSEWorkerPool
from tests.support.workspace import make_store, current


def append(store, cid, text):
    state = current(store, cid)
    return store.update_task(cid, 'task', attempt_id=state.attempt_id,
        expected_revision=state.revision, event={'type': 'answer_delta', 'content': text})


def test_compare_and_arm_covers_both_sides_of_wait(tmp_path):
    async def run():
        hub = notices.NotificationHub()
        watch = hub.subscribe(tmp_path, 'c', 't')
        version = watch.read_version()
        await asyncio.to_thread(hub.publish, tmp_path, 'c')
        assert watch.wait_after(version).done()  # commit before arm
        future = watch.wait_after(watch.read_version())
        await asyncio.to_thread(hub.publish, tmp_path, 'c')
        await asyncio.wait_for(future, 1)  # commit after arm
        watch.close()
        assert hub.stats()['subscribers'] == 0
    asyncio.run(run())


def test_coalesced_thread_notifications_have_bounded_callbacks(tmp_path):
    async def run():
        hub = notices.NotificationHub()
        watch = hub.subscribe(tmp_path, 'c', 't')
        future = watch.wait_after(watch.read_version())
        def flood():
            for _ in range(2000):
                hub.publish(tmp_path, 'c')
            # owner loop is blocked on join, so queued callbacks cannot run.
            assert hub.stats() == {'subscribers': 1, 'queued': 1}
        thread = threading.Thread(target=flood)
        thread.start()
        thread.join(2)
        assert not thread.is_alive()
        await asyncio.wait_for(future, 1)
        assert watch.read_version() == 2000
        watch.close()
    asyncio.run(run())


def test_nested_commit_publishes_only_after_all_session_locks(tmp_path, monkeypatch):
    store, cid, _ = make_store(tmp_path)
    seen = []
    def publish(directory, identity):
        assert getattr(notices._scope, 'depth', 0) == 0
        finished = threading.Event()
        thread = threading.Thread(target=lambda: (store.get(cid), finished.set()))
        thread.start()
        assert finished.wait(2), 'notification still holds the session lock'
        thread.join()
        seen.append(identity)
    monkeypatch.setattr(notices.hub, 'publish', publish)
    append(store, cid, 'committed')  # update_task nests several locked entries
    assert seen == [cid]


def test_notification_failure_does_not_turn_commit_into_failure(tmp_path, monkeypatch):
    store, cid, _ = make_store(tmp_path)
    monkeypatch.setattr(notices.hub, 'publish', lambda *a: (_ for _ in ()).throw(RuntimeError('injected')))
    append(store, cid, 'exactly once')
    assert ConversationStore(tmp_path).task(cid, 'task')['answer'] == 'exactly once'


@pytest.mark.parametrize('lost', [False, True])
def test_read_before_wait_race_and_complete_loss_replay_disk(tmp_path, monkeypatch, lost):
    store, cid, _ = make_store(tmp_path)
    async def run():
        config = replace(SSEConfig(), catchup_seconds=.04, heartbeat_seconds=.01, poll_seconds=.005)
        pool = SSEWorkerPool(config)
        entered, release = threading.Event(), threading.Event()
        original = streams.read_batch
        calls = []
        def capture(*args):
            batch = original(*args)
            calls.append(batch.cursor)
            if len(calls) == 1:
                entered.set()
                assert release.wait(2)
            return batch
        monkeypatch.setattr(streams, 'read_batch', capture)
        if lost:
            monkeypatch.setattr(notices.hub, 'publish', lambda *a: None)
        stream = streams.conversation_task_events(store, cid, 'task', pool=pool)
        async def consume():
            async for frame in stream:
                if 'durable-tail' in frame:
                    return frame
        task = asyncio.create_task(consume())
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            await asyncio.to_thread(append, store, cid, 'durable-tail')
            release.set()
            assert 'durable-tail' in await asyncio.wait_for(task, 2)
            assert len(calls) >= 2
        finally:
            release.set()
            task.cancel()
            await stream.aclose()
            await asyncio.to_thread(pool.close)
        assert notices.hub.stats()['subscribers'] == 0
    asyncio.run(run())


def test_notification_does_not_publish_uncommitted_body(tmp_path, monkeypatch):
    from aika import conversation_store as cs
    store, cid, _ = make_store(tmp_path)
    seen = []
    monkeypatch.setattr(notices.hub, 'publish', lambda *a: seen.append(a))
    monkeypatch.setattr(cs, 'atomic_write', lambda *a: (_ for _ in ()).throw(OSError('before commit')))
    with pytest.raises(OSError):
        append(store, cid, 'unsaved')
    assert not seen
    assert not store.task(cid, 'task').get('answer')


def test_config_notification_boolean_and_fallback():
    assert SSEConfig.from_env().catchup_seconds == 1
    assert SSEConfig.from_env({'AIKA_SSE_NOTIFICATIONS_ENABLED': 'false'}).notifications_enabled is False
    with pytest.raises(ValueError):
        SSEConfig.from_env({'AIKA_SSE_NOTIFICATIONS_ENABLED': 'maybe'})


def test_registration_precedes_validation_and_first_capture(tmp_path, monkeypatch):
    store, cid, _ = make_store(tmp_path)
    async def run():
        pool = SSEWorkerPool()
        monkeypatch.setattr(streams, 'get_sse_pool', lambda: pool)
        original = streams._validate_subscription
        def validate(*args):
            assert notices.hub.stats()['subscribers'] == 1
            append(store, cid, 'registered-before-read')
            return original(*args)
        monkeypatch.setattr(streams, '_validate_subscription', validate)
        response = await streams.stream_response(store, cid, 'task')
        try:
            async for frame in response.body_iterator:
                if 'registered-before-read' in frame:
                    break
        finally:
            await response.body_iterator.aclose()
            await asyncio.to_thread(pool.close)
        assert notices.hub.stats()['subscribers'] == 0
    asyncio.run(run())


@pytest.mark.parametrize('failure', ['start', 'body', 'cancel'])
def test_enabled_notification_response_failure_cleans_registration(tmp_path, monkeypatch, failure):
    store, cid, _ = make_store(tmp_path)
    async def run():
        pool = SSEWorkerPool()
        monkeypatch.setattr(streams, 'get_sse_pool', lambda: pool)
        response = await streams.stream_response(store, cid, 'task')
        async def receive():
            await asyncio.Future()
        async def send(message):
            if failure == 'start' or message['type'] == 'http.response.body':
                if failure == 'cancel':
                    raise asyncio.CancelledError()
                raise OSError('test disconnect')
        try:
            with pytest.raises(BaseException):
                await response({'type': 'http', 'asgi': {'spec_version': '2.4'}}, receive, send)
            assert notices.hub.stats()['subscribers'] == pool.stats()['connections'] == 0
        finally:
            await asyncio.to_thread(pool.close)
    asyncio.run(run())


def test_terminal_and_deletion_wake_all_task_subscribers(tmp_path):
    store, cid, _ = make_store(tmp_path)
    async def run():
        watch = notices.hub.subscribe(tmp_path, cid, 'task')
        try:
            future = watch.wait_after(watch.read_version())
            await asyncio.to_thread(store.interrupt_task, cid, 'task', 'stop')
            await asyncio.wait_for(future, 1)
            future = watch.wait_after(watch.read_version())
            await asyncio.to_thread(store.delete, cid)
            await asyncio.wait_for(future, 1)
        finally:
            watch.close()
    asyncio.run(run())


def test_exit_after_commit_before_notification_replays_in_new_process(tmp_path):
    import subprocess
    import sys
    store, cid, _ = make_store(tmp_path)
    cursor = store.task(cid, 'task')['events'][-1]['seq']
    program = """
import os, sys
from aika import commit_notifications as notices
from aika.conversation_store import ConversationStore
from tests.support.workspace import current
store=ConversationStore(sys.argv[1]); cid=sys.argv[2]; state=current(store,cid)
notices.hub.publish=lambda *args: os._exit(71)
store.update_task(cid,'task',attempt_id=state.attempt_id,expected_revision=state.revision,
    event={'type':'answer_delta','content':'saved-before-notice'})
"""
    child = subprocess.run([sys.executable, '-c', program, str(tmp_path), cid], capture_output=True, timeout=10)
    assert child.returncode == 71, child.stderr.decode()
    restored = ConversationStore(tmp_path)
    batch = streams.read_batch(restored, cid, 'task', cursor)
    assert 'saved-before-notice' in ''.join(batch.frames)
    seqs = [event['seq'] for event in restored.task(cid, 'task')['events'] if event['seq'] > cursor]
    assert seqs == list(range(cursor + 1, batch.cursor + 1))
