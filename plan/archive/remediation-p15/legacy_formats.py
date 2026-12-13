"""Exercise v1/v2 read projections in disposable copies of a saved task."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

from aika.conversation_store import ConversationConflictError, ConversationStore
from tests.p0_harness import offline_scope


def hashes(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


def run(source, root):
    root.mkdir()
    original = hashes(source)
    observations = []
    for version in (1, 2):
        target = root / ('schema-' + str(version))
        shutil.copytree(source, target)
        path = next(target.glob('conversation_*.json'))
        document = json.loads(path.read_text())
        state = document['turns'][0]['research']
        state.update(schema_version=version, runner_version=1)
        for op in state['budget']['operations']:
            op['status'] = {'prepared': 'reserved', 'succeeded': 'completed'}.get(op['status'], op['status'])
        path.write_text(json.dumps(document, ensure_ascii=False))
        before = hashes(target)
        cid, tid = document['id'], document['turns'][0]['task_id']
        with offline_scope(root):
            store = ConversationStore(target)
            turn = store.get(cid)['turns'][0]
            view = store.research_view(cid, tid)
            assert view['read_only'] and not view['can_resume']
            assert view['reason_code'] == 'config_incompatible'
            for fmt in ('md', 'json'):
                body = store.export(cid, fmt)[0]
                if fmt == 'json':
                    assert json.loads(body)['turns'][0]['answer'] == turn['answer']
                else:
                    assert turn['answer'] in body
            try:
                store.resume_research_state(cid, tid, request_id='legacy-no-execute',
                    expected_checkpoint_id=state['checkpoint_id'], expected_revision=state['revision'])
            except ConversationConflictError:
                pass
            else:
                raise AssertionError('Legacy execution was accepted')
        assert before == hashes(target)
        observations.append(dict(schema_version=version, runner_version=1, read_and_export=True,
            execute_refused=True, original_bytes_preserved=True, scope='synthetic legacy projection'))
    assert hashes(source) == original
    (root / 'verification.json').write_text(json.dumps(observations, indent=2) + '\n')
    print(json.dumps(observations))


if __name__ == '__main__':
    run(Path(sys.argv[1]), Path(sys.argv[2]))
