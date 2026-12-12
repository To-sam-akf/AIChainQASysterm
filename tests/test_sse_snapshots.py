"""Concurrent committed-prefix capture, incremental redaction and slow sends."""
import asyncio
from contextlib import contextmanager
from dataclasses import replace
import json
import threading
from types import SimpleNamespace

import pytest

from aika import api_deps, api_projection, api_streaming as streams
from aika import conversation_store as cs
from aika import research_protocol as protocol
from aika.research_checkpoint import ResearchUpdates
from aika.sse_workers import SSEConfig, SSEWorkerPool
from tests.support.workspace import query_store, current, artifact


def payloads(batch):
    result = []
    for frame in batch.frames:
        kind = next(line[7:] for line in frame.splitlines() if line.startswith('event: '))
        data = next(line[6:] for line in frame.splitlines() if line.startswith('data: '))
        result.append((kind, json.loads(data)))
    return result


def source_service(monkeypatch, state):
    @contextmanager
    def connection():
        class Connection:
            def execute(self, *args):
                if state['status'] == 'unavailable':
                    raise RuntimeError('private source diagnostics')
                rows = [] if state['status'] == 'missing' else [{'document_id': 'a'*32,
                    'deleted_at': 'deleted' if state['status'] == 'deleted' else None,
                    'active_version': 2 if state['status'] == 'stale' else 1, 'status': 'ready'}]
                return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: rows[0] if rows else None)
        yield Connection()
    monkeypatch.setattr(api_deps, 'source_reader', lambda: SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection))))


def append(store, cid, state, text):
    return store.update_task(cid, state.task_id, event={'type':'answer_delta','content':text},
                             attempt_id=state.attempt_id, expected_revision=state.revision)


@pytest.mark.parametrize('block_at', ['view', 'verify'])
def test_capture_N_is_detached_and_writer_N_plus_1_does_not_wait(tmp_path, monkeypatch, block_at):
    store, cid, state = query_store(tmp_path)
    old = store.task(cid, state.task_id)
    entered, release, committed = threading.Event(), threading.Event(), threading.Event()
    results, errors = [], []
    target = store if block_at == 'view' else store.workspace
    name = 'with_research_views' if block_at == 'view' else 'verify'
    original = getattr(target, name)
    def slow(*args, **kwargs):
        if threading.current_thread().name == 'snapshot-reader':
            entered.set()
            assert release.wait(3)
        return original(*args, **kwargs)
    monkeypatch.setattr(target, name, slow)
    def reader():
        try:
            results.append(store.capture(cid))
        except BaseException as exc:
            errors.append(exc)
    def writer():
        try:
            append(store, cid, state, 'N+1 committed')
            committed.set()
        except BaseException as exc:
            errors.append(exc)
    thread = threading.Thread(target=reader, name='snapshot-reader')
    thread.start()
    writer_thread = None
    try:
        assert entered.wait(1)
        writer_thread = threading.Thread(target=writer)
        writer_thread.start()
        assert committed.wait(2), 'projection/verification held the writer lock'
    finally:
        release.set()
        thread.join(3)
        if writer_thread:
            writer_thread.join(3)
    assert not errors
    captured = results[0]['turns'][0]
    assert captured['research']['revision'] == state.revision
    assert captured['events'] == old['events'] and captured.get('answer','') == old.get('answer','')
    live = store.task(cid, state.task_id)
    assert live['research']['revision'] == state.revision+1 and live['answer'].endswith('N+1 committed')
    live['research']['manifest'].clear()
    assert results[0]['turns'][0]['research']['manifest'] == old['research']['manifest']


def test_unknown_commit_observation_does_not_mix_into_previously_captured_revision(tmp_path, monkeypatch):
    from aika import research_workspace as ws
    store, cid, state = query_store(tmp_path)
    document, health = store._capture_document(cid)
    before = store.task(cid, state.task_id)
    original = cs.atomic_write
    def uncertain(path, data):
        original(path, data)
        raise ws.CommitUncertainError('directory sync failed')
    monkeypatch.setattr(cs, 'atomic_write', uncertain)
    with pytest.raises(ws.CommitUncertainError):
        append(store, cid, state, 'unconfirmed private text')
    captured = store.with_research_views(document, parse_audits=False, _health=health)['turns'][0]
    assert captured['research']['revision'] == state.revision and captured['events'] == before['events']
    assert 'commit_outcome' not in captured['recovery']
    later = store.capture(cid)['turns'][0]
    assert later['status'] == 'interrupted' and later['recovery']['commit_outcome'] == 'unknown'
    assert later['events'] == before['events'] and 'unconfirmed private text' not in str(later)


def test_increment_projects_only_new_events_and_keeps_snapshot_revision(tmp_path, monkeypatch):
    store, cid, state = query_store(tmp_path)
    cursor = protocol.last_seq(store.task(cid, state.task_id))
    append(store, cid, state, 'committed delta')
    seen = []
    original = protocol.public_event
    def counted(event, **kwargs):
        seen.append(event['seq'])
        return original(event, **kwargs)
    monkeypatch.setattr(protocol, 'public_event', counted)
    monkeypatch.setattr(streams, 'public_conversation', lambda *a: pytest.fail('ordinary delta built full snapshot'))
    batch = streams.read_batch(store, cid, state.task_id, cursor)
    events = payloads(batch)
    assert [body['seq'] for _,body in events] == seen
    assert seen and min(seen)>cursor and len(seen) == batch.cursor-cursor
    assert [body['content'] for kind,body in events if kind=='answer_delta'] == ['committed delta']
    assert all(body['revision']==state.revision+1 for _,body in events)
    assert streams.read_batch(store,cid,state.task_id,batch.cursor).frames == ()


@pytest.mark.parametrize('status', ['deleted','missing','unavailable','stale'])
def test_source_change_without_new_event_forces_safe_snapshot(tmp_path, monkeypatch, status):
    store, cid, state = query_store(tmp_path)
    digest = store.save_research_object(cid,state.task_id,attempt_id=state.attempt_id,value={'statement':'secret-source'})
    entry = {**artifact('a',digest),'type':'note','source_dependencies':[{
        'source_id':'a'*32,'version':'1','content_hash':'a'*64}]}
    store.merge_research_transition(cid,state.task_id,attempt_id=state.attempt_id,
                                    updates=ResearchUpdates(manifest_additions={'a':entry}))
    state = current(store,cid)
    append(store,cid,state,'secret derived answer')
    live = {'status':'valid'}
    source_service(monkeypatch,live)
    cursor = protocol.last_seq(store.task(cid,state.task_id))
    valid = streams.read_batch(store,cid,state.task_id,cursor)
    assert not valid.frames and valid.source_state is None
    live['status'] = status
    changed = streams.read_batch(store,cid,state.task_id,cursor,valid.source_state)
    frames = payloads(changed)
    assert frames and frames[0][0]=='research_snapshot' and changed.cursor==cursor
    snap = frames[0][1]['snapshot']
    assert snap['last_seq']==cursor and not snap['manifest']['a']['available']
    if status != 'stale':
        assert snap['source_redacted'] and 'secret derived answer' not in str(changed.frames)
    again = streams.read_batch(store,cid,state.task_id,cursor,changed.source_state)
    assert not again.frames
    if status != 'stale':
        # A new hidden commit is a full redacted snapshot, never partial state
        # events which could reintroduce an old answer in the browser reducer.
        state = current(store,cid)
        append(store,cid,state,'late secret')
        hidden = streams.read_batch(store,cid,state.task_id,cursor,changed.source_state)
        assert payloads(hidden)[0][0]=='research_snapshot'
        assert 'late secret' not in str(hidden.frames)


def test_slow_send_of_N_allows_commit_and_does_not_duplicate_N(tmp_path, monkeypatch):
    async def run():
        store,cid,state = query_store(tmp_path)
        old_cursor = protocol.last_seq(store.task(cid,state.task_id))
        append(store,cid,state,'N saved')
        captured_revision = state.revision+1
        pool = SSEWorkerPool(replace(SSEConfig(),poll_seconds=.005,catchup_seconds=.005,heartbeat_seconds=.03))
        stream = streams.conversation_task_events(store,cid,state.task_id,old_cursor,pool=pool)
        frames=[]
        blocked,release = asyncio.Event(),asyncio.Event()
        async def slow_sender():
            async for frame in stream:
                if frame.startswith(':'):
                    continue
                frames.append(frame)
                if len(frames)==1:
                    blocked.set()
                    await release.wait()
                if 'N+1 saved' in frame:
                    return
        sender=asyncio.create_task(slow_sender())
        try:
            await asyncio.wait_for(blocked.wait(),2)
            assert pool.stats()['running']==0
            new_state=current(store,cid)
            await asyncio.wait_for(asyncio.to_thread(append,store,cid,new_state,'N+1 saved'),2)
            release.set()
            await asyncio.wait_for(sender,2)
            parsed=payloads(streams.ReplayBatch(tuple(frames),0,False))
            seqs=[body['seq'] for _,body in parsed]
            assert seqs==sorted(set(seqs))
            assert [body['content'] for kind,body in parsed if kind=='answer_delta']==['N saved','N+1 saved']
            assert all(body['revision']==captured_revision for _,body in parsed if body['seq']<=seqs[0])
        finally:
            release.set()
            sender.cancel()
            await asyncio.gather(sender,return_exceptions=True)
            await stream.aclose()
            await asyncio.to_thread(pool.close)
    asyncio.run(run())


def test_source_scanning_does_not_serialize_historical_events(monkeypatch):
    document={'turns':[{'events':[{'type':'answer_delta','content':'old'}]*100}]}
    monkeypatch.setattr(api_projection.json,'dumps',lambda *a,**k: pytest.fail('source scan encoded old history'))
    assert api_projection.source_policy_inputs(document)==(set(),{})


def test_legacy_revision_event_keeps_stream_reference_allowlist():
    document={'id':'c','turns':[{'task_id':'t','status':'running','recovery':{},'events':[{
        'type':'role_event','revision':1,'seq':1,'references':[{'citation_id':'E1','source':'public',
        'raw_text':'must not leave stream','evidence':'private excerpt'}]}]}]}
    store=SimpleNamespace(capture=lambda _:document)
    batch=streams.read_batch(store,'c','t',0)
    ref=payloads(batch)[0][1]['references'][0]
    assert ref=={'citation_id':'E1','source':'public'}
