"""Bounded readers and scheduler probes; all services and files are isolated."""
import asyncio
from dataclasses import replace
import threading
from types import SimpleNamespace

import pytest

from aika import api_streaming as streams
from aika.sse_workers import SSEBusy, SSEConfig, SSEWorkerPool


def pool_config(**changes):
    return replace(SSEConfig(), heartbeat_seconds=.025, poll_seconds=.005,
                   catchup_seconds=.005, notifications_enabled=False,
                   wait_timeout_seconds=.2, **changes)


async def eventually(check, timeout=2):
    end = asyncio.get_running_loop().time() + timeout
    while not check():
        assert asyncio.get_running_loop().time() < end
        await asyncio.sleep(.005)


@pytest.mark.parametrize('key,value', [('WORKERS', '0'), ('QUEUE_CAPACITY', '-1'),
    ('MAX_CONNECTIONS', 'nan'), ('HEARTBEAT_SECONDS', 'inf'),
    ('POLL_SECONDS', '0'), ('WAIT_TIMEOUT_SECONDS', '-1'), ('RETRY_AFTER_SECONDS', 'x')])
def test_invalid_capacity_and_wait_configuration(key, value):
    from aika.qa_config import QAConfigurationError
    with pytest.raises(QAConfigurationError):
        SSEConfig.from_env({'AIKA_SSE_' + key: value})


def test_cancelled_queue_entries_do_not_create_unbounded_executor_backlog():
    pool = SSEWorkerPool()
    release = threading.Event()
    entered = [threading.Event(), threading.Event()]
    ran_cancelled = []
    def block(index):
        entered[index].set()
        release.wait(3)
    try:
        running = [pool.submit(lambda i=i: block(i)) for i in range(2)]
        assert all(e.wait(1) for e in entered)
        queued = [pool.submit(lambda: ran_cancelled.append(True)) for _ in range(4)]
        for job in queued:
            assert job.cancel()
        for _ in range(100):
            with pytest.raises(SSEBusy):
                pool.submit(lambda: None)
        stats = pool.stats()
        assert (stats['running'], stats['queued'], stats['submitted']) == (2, 4, 6)
        assert not any(f.cancel() for f in running)
    finally:
        release.set()
        pool.close()
    assert not ran_cancelled
    assert pool.stats()['completed'] == 6
    assert pool.stats()['threads'] == 0


def test_connection_limit_and_idempotent_unregister():
    pool = SSEWorkerPool()
    try:
        leases = [pool.connect() for _ in range(8)]
        with pytest.raises(SSEBusy):
            pool.connect()
        for lease in leases:
            lease.close()
            lease.close()
        assert pool.stats()['connections'] == 0
    finally:
        pool.close()


@pytest.mark.parametrize('slow', ['capture', 'projection'])
def test_blocking_reader_allows_heartbeats_and_health_and_cleans_waiter(monkeypatch, slow):
    async def run():
        pool = SSEWorkerPool(pool_config())
        release, entered = threading.Event(), threading.Event()
        main = threading.get_ident()
        identities = []
        document = {'id': 'c', 'turns': [{'task_id': 't', 'status': 'running',
            'events': [{'seq': 1, 'type': 'answer_delta', 'content': 'saved'}]}]}
        def block(value):
            identities.append(threading.get_ident())
            entered.set()
            release.wait(3)
            return value
        store = SimpleNamespace(capture=lambda _: block(document) if slow == 'capture' else document)
        if slow == 'projection':
            monkeypatch.setattr(streams, 'public_conversation', lambda *a: block(document))
            monkeypatch.setattr(streams, 'public_increment', lambda *a: block((document['turns'][0]['events'], None, False)))
        stream = streams.conversation_task_events(store, 'c', 't', pool=pool)
        try:
            first = asyncio.create_task(anext(stream))
            await eventually(entered.is_set)
            # A separate ASGI request must complete before the blocked read.
            import httpx
            from fastapi import FastAPI
            app = FastAPI()
            @app.get('/health')
            async def health():
                return {'ok': True}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url='http://local') as client:
                assert (await asyncio.wait_for(client.get('/health'), .1)).json() == {'ok': True}
            assert await asyncio.wait_for(first, .1) == ': keep-alive\n\n'
            assert identities == [identities[0]] and identities[0] != main
            await stream.aclose()
            assert pool.stats()['connections'] == 0
            assert pool.stats()['running'] == 1
            assert pool.stats()['submitted'] == 1
        finally:
            release.set()
            await stream.aclose()
            await asyncio.to_thread(pool.close)
    asyncio.run(run())


def test_timeout_and_disconnect_cycles_keep_actual_job_slots(monkeypatch):
    async def run():
        config = replace(pool_config(), wait_timeout_seconds=.045)
        pool = SSEWorkerPool(config)
        release = threading.Event()
        calls = []
        def blocked(*args):
            calls.append(threading.get_ident())
            release.wait(3)
            return streams.ReplayBatch((), 0, False)
        monkeypatch.setattr(streams, 'read_batch', blocked)
        try:
            for _ in range(20):
                stream = streams.conversation_task_events(None, 'c', 't', pool=pool)
                frames = [frame async for frame in stream]
                assert all(f == ': keep-alive\n\n' for f in frames)
                stats = pool.stats()
                assert stats['connections'] == 0 and stats['running'] <= 2 and stats['queued'] <= 4
            assert len(calls) == 2
            assert pool.stats()['submitted'] == 6
        finally:
            release.set()
            await asyncio.to_thread(pool.close)
    asyncio.run(run())


def test_preflight_lock_wait_does_not_block_http_and_overload_returns_503(monkeypatch):
    async def run():
        from aika import api, api_deps
        import httpx
        pool = SSEWorkerPool(replace(pool_config(), max_connections=1))
        release, entered = threading.Event(), threading.Event()
        def get(_):
            entered.set()
            release.wait(3)
            return {}
        store = SimpleNamespace(get=get, task=lambda *a: {'events': []})
        monkeypatch.setattr(streams, 'get_sse_pool', lambda: pool)
        api.app.dependency_overrides[api_deps.get_conversation_store] = lambda: store
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(api.app), base_url='http://local') as client:
                path = '/api/conversations/c/tasks/t/events'
                first = asyncio.create_task(client.get(path))
                await eventually(entered.is_set)
                assert (await asyncio.wait_for(client.get('/api/examples'), .1)).status_code == 200
                busy = await client.get(path)
                assert busy.status_code == 503 and busy.headers['retry-after'] == '1'
                assert (await first).status_code == 503
                assert pool.stats()['connections'] == 0
                assert pool.stats()['running'] == 1
        finally:
            release.set()
            await asyncio.to_thread(pool.close)
            api.app.dependency_overrides.clear()
    asyncio.run(run())


def test_closing_pool_keeps_running_thread_and_rejects_new_work():
    pool = SSEWorkerPool()
    entered, release = threading.Event(), threading.Event()
    def block():
        entered.set()
        release.wait(3)
    pool.submit(block)
    assert entered.wait(1)
    closer = threading.Thread(target=pool.close)
    closer.start()
    try:
        assert pool._closing.wait(1)
        assert closer.is_alive() and pool.stats()['running'] == 1
        with pytest.raises(SSEBusy):
            pool.submit(lambda: None)
        with pytest.raises(SSEBusy):
            pool.connect()
    finally:
        release.set()
        closer.join(2)
    assert not closer.is_alive() and pool.stats()['threads'] == 0


@pytest.mark.parametrize('failure', ['start', 'body', 'cancel'])
def test_response_send_failures_close_lease_even_without_background(monkeypatch, failure):
    async def run():
        pool = SSEWorkerPool(pool_config())
        monkeypatch.setattr(streams, 'get_sse_pool', lambda: pool)
        monkeypatch.setattr(streams, '_validate_subscription', lambda *args: None)
        monkeypatch.setattr(streams, 'read_batch', lambda *args: streams.ReplayBatch(('data: saved\n\n',), 1, True))
        try:
            response = await streams.stream_response(None, 'c', 't')
            async def receive():
                await asyncio.Future()
            async def send(message):
                if (failure == 'start' or message['type'] == 'http.response.body'):
                    if failure == 'cancel':
                        raise asyncio.CancelledError()
                    raise OSError('client disconnected')
            with pytest.raises(BaseException):
                await response({'type': 'http', 'asgi': {'spec_version': '2.4'}}, receive, send)
            assert pool.stats()['connections'] == 0
        finally:
            await asyncio.to_thread(pool.close)
    asyncio.run(run())


def test_close_serializes_with_submission_before_workers_exit(monkeypatch):
    pool = SSEWorkerPool()
    entered, allow_put = threading.Event(), threading.Event()
    put = pool._queue.put_nowait
    results = []
    def paused_put(job):
        entered.set()
        allow_put.wait(2)
        put(job)
    monkeypatch.setattr(pool._queue, 'put_nowait', paused_put)
    submitter = threading.Thread(target=lambda: results.append(pool.submit(lambda: 42)))
    submitter.start()
    assert entered.wait(1)
    closer = threading.Thread(target=pool.close)
    closer.start()
    try:
        # close cannot declare shutdown while submit still owns admission.
        assert not pool._closing.wait(.075)
    finally:
        allow_put.set()
        submitter.join(2)
        closer.join(2)
    assert not closer.is_alive() and not submitter.is_alive()
    assert pool.stats()['queued'] == 0 and pool.stats()['completed'] == 1
    assert results[0].done()


def test_detached_running_result_is_released_while_worker_stays_idle():
    async def run():
        import gc
        import weakref
        class LargeResult:
            def __init__(self):
                self.data = bytearray(2*1024*1024)
        pool = SSEWorkerPool(pool_config())
        entered, release = threading.Event(), threading.Event()
        observed = []
        def work():
            value = LargeResult()
            observed.append(weakref.ref(value))
            entered.set()
            release.wait(3)
            return value
        try:
            raw = pool.submit(work)
            waiting = asyncio.wrap_future(raw)
            await eventually(entered.is_set)
            waiting.cancel()
            assert not raw.cancel() and pool.stats()['running']==1
            del raw, waiting
            release.set()
            await eventually(lambda: pool.stats()['completed']==1)
            for _ in range(5):
                await asyncio.sleep(.01)
                gc.collect()
            assert observed[0]() is None
            assert pool.stats()['threads']==2
        finally:
            release.set()
            await asyncio.to_thread(pool.close)
    asyncio.run(run())
