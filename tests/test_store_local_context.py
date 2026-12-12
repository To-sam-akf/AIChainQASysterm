"""p7: lock-local baseline reuse must not authorize stale/candidate objects."""
import threading
from contextvars import copy_context

import pytest

from aika import conversation_store as cs
from aika.research_checkpoint import ResearchUpdates
from aika.research_state import ArtifactEntry
from tests.support.workspace import make_store, query_store


def test_commit_saves_one_decode_but_preserves_every_workspace_check(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    calls = dict(load=0, verify=0)
    load, verify = store._load_path, store.workspace.verify
    def counted_load(*a, **kw):
        calls['load'] += 1
        return load(*a, **kw)
    def counted_verify(*a, **kw):
        calls['verify'] += 1
        return verify(*a, **kw)
    monkeypatch.setattr(store, '_load_path', counted_load)
    monkeypatch.setattr(store.workspace, 'verify', counted_verify)
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
                                   updates={}, events=[{'type': 'answer_delta', 'content': '正文'}])
    assert calls == {'load': 2, 'verify': 5}


@pytest.mark.parametrize('failure', [False, True])
def test_context_is_single_use_and_does_not_escape_on_success_or_failure(tmp_path, monkeypatch, failure):
    store, cid, state = make_store(tmp_path)
    captured = []
    original = store._commit_loaded_transition
    def inspect(loaded, conversation, turn, **kwargs):
        captured.append(loaded)
        assert loaded.before is not conversation
        assert loaded.before['turns'][0] is not turn
        if failure:
            raise OSError('injected')
        return original(loaded, conversation, turn, **kwargs)
    monkeypatch.setattr(store, '_commit_loaded_transition', inspect)
    if failure:
        with pytest.raises(OSError):
            store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={})
    else:
        store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={})
    loaded = captured[0]
    assert not loaded.active and loaded.before == {}
    with pytest.raises(cs.ConversationConflictError):
        loaded.take(store, loaded.path)
    # An exception must release the lock for another thread.
    done = threading.Event()
    worker = threading.Thread(target=lambda: (store.get(cid), done.set()))
    worker.start(); worker.join(3)
    assert done.is_set()


def test_context_refuses_cross_thread_and_other_store(tmp_path, monkeypatch):
    store, cid, state = make_store(tmp_path)
    original = store._commit_loaded_transition
    errors = []
    def inspect(loaded, *args, **kwargs):
        def misuse():
            try:
                loaded.take(store, loaded.path)
            except cs.ConversationConflictError:
                errors.append('thread')
        t = threading.Thread(target=copy_context().run, args=(misuse,)); t.start(); t.join(3)
        with pytest.raises(cs.ConversationConflictError):
            loaded.take(cs.ConversationStore(tmp_path), loaded.path)
        return original(loaded, *args, **kwargs)
    monkeypatch.setattr(store, '_commit_loaded_transition', inspect)
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={})
    assert errors == ['thread']


def test_candidate_object_is_checked_independently(tmp_path):
    store, cid, state = query_store(tmp_path)
    before = store._new_path(cid).read_bytes()
    entry = ArtifactEntry(artifact_id='bad', type='note', plan_item_id='a', stage='plan', content_hash='a'*64)
    with pytest.raises(cs.ConversationConflictError, match='object_missing'):
        store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
            updates=ResearchUpdates(manifest_additions={'bad': entry}))
    assert store._new_path(cid).read_bytes() == before


def test_object_damage_between_load_and_write_is_still_rejected(tmp_path, monkeypatch):
    store, cid, state = query_store(tmp_path)
    digest = store.save_research_object(cid, 'task', attempt_id=state.attempt_id, value={'note': 'original'})
    entry = ArtifactEntry(artifact_id='note', type='note', plan_item_id='a', stage='plan', content_hash=digest)
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
                                   updates=ResearchUpdates(manifest_additions={'note': entry}))
    before = store._new_path(cid).read_bytes()
    original = store._write
    def damage(path, conversation, **kwargs):
        store.workspace.object_path(cid, 'task', digest).write_bytes(b'corrupted')
        return original(path, conversation, **kwargs)
    monkeypatch.setattr(store, '_write', damage)
    with pytest.raises(cs.ConversationConflictError, match='object_hash_mismatch'):
        store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id, updates={})
    assert store._new_path(cid).read_bytes() == before


def test_revision_unchanged_does_not_cache_live_source(tmp_path):
    store, cid, state = query_store(tmp_path)
    digest = store.save_research_object(cid, 'task', attempt_id=state.attempt_id, value={'note': 'private'})
    entry = ArtifactEntry(artifact_id='note', type='note', plan_item_id='a', stage='plan', content_hash=digest,
        source_dependencies=[{'source_id': 'document', 'version': '1', 'content_hash': digest}])
    store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
                                   updates=ResearchUpdates(manifest_additions={'note': entry}))
    before = store._new_path(cid).read_bytes()
    assert store.read_research_artifact(cid, 'task', 'note', source_status=lambda _: 'valid') == {'note': 'private'}
    with pytest.raises(cs.ConversationConflictError, match='source_deleted'):
        store.read_research_artifact(cid, 'task', 'note', source_status=lambda _: 'deleted')
    assert store._new_path(cid).read_bytes() == before


def test_public_entry_cannot_accept_verification_claim(tmp_path):
    store, cid, state = make_store(tmp_path)
    with pytest.raises(TypeError):
        store.commit_research_transition(cid, 'task', attempt_id=state.attempt_id,
            expected_revision=state.revision, updates={}, events=[], verified=True)


def test_external_config_reentry_cannot_replace_committed_sibling_progress(tmp_path):
    from tests.support.state import initial, turn_for
    from aika.research_state import transition
    store = cs.ConversationStore(tmp_path)
    cid = store.create()['id']
    old = initial(cid)
    store.begin_task(cid, turn_for(old))
    store.interrupt_task(cid, 'task', 'stopped')
    state = initial(cid, 'task2')
    turn = turn_for(state)
    turn.update(request_id='req2', request_signature='sig2')
    store.begin_task(cid, turn)
    active = transition(state, 'running', reason_code='running', public_message='running', safe_next_action='wait')
    store.commit_research(cid, 'task2', active, attempt_id=state.attempt_id, expected_revision=0)
    fired = []
    def config():
        if not fired:
            fired.append(True)
            store.commit_research_transition(cid, 'task2', attempt_id=state.attempt_id, expected_revision=1,
                updates={'research': {'public_message': 'nested'}}, events=[{'type': 'answer_delta', 'content': 'nested'}])
        return {}
    store.local_config = config
    with pytest.raises(cs.ConversationConflictError):
        store.commit_research_transition(cid, 'task2', attempt_id=state.attempt_id, expected_revision=1,
            updates={}, events=[{'type': 'answer_delta', 'content': 'outer'}])
    saved = store.task(cid, 'task2')
    assert fired and saved['answer'] == 'nested' and saved['research']['revision'] == 2
