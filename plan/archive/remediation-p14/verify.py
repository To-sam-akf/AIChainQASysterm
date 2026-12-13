"""Read-only event/identity/byte checks plus a non-overwriting restore."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree(path):
    return {str(p.relative_to(path)):sha(p) for p in sorted(path.rglob('*')) if p.is_file()
            and '__pycache__' not in p.parts and p.suffix != '.pyc'}


def verify(root, source, stages):
    protected = json.loads((root / 'protected-before.json').read_text())
    for directory, files in protected.items():
        assert {n:sha(Path(directory)/n) for n in files} == files, directory
    repo = Path(__file__).resolve().parents[3]
    for name, expected in tree(root/source).items():
        if name.startswith('aika/'):
            assert sha(repo/name) == expected, ('source drift', name)
    meta = json.loads((root / 'p3-fixture/fixture.json').read_text())
    frames = [json.loads(line) for line in (root/'p3-fixture/fragments.jsonl').read_text().splitlines()]
    assert len(frames) == 1811 and len(''.join(f['content'] for f in frames)) == 2903
    filename = 'conversation_' + meta['conversation_id'] + '.json'
    seed = json.loads((root/'p3-fixture/seed'/filename).read_text())['turns'][0]
    checks = []
    for stage in stages:
        base = root/stage
        cfg = json.loads((base/'config.json').read_text())
        assert sha(base/'config.json') == (base/'config.sha256').read_text().split()[0]
        for name, expected in cfg['scripts_sha256'].items():
            assert sha(base/name) == expected, ('script drift', name)
        completed_runs = list((base/'runs').glob('*/execution-complete.json'))
        assert len(completed_runs) == 1, ('ambiguous completed run', stage)
        run = completed_runs[0].parent
        for row in json.loads((run/'runs.json').read_text()):
            case = run/row['run_id']
            saved = json.loads((case/'conversations'/filename).read_text())['turns'][0]
            count = 8 if row['phase']=='warmup' else cfg['fragments']
            expected = ''.join(f['content'] for f in frames[:count])
            assert saved['research'] == {**seed['research'], 'revision':saved['research']['revision']}
            assert saved['events'][:len(seed['events'])] == seed['events']
            assert len({e['event_id'] for e in saved['events']}) == len(saved['events'])
            assert [e['seq'] for e in saved['events']] == list(range(1,len(saved['events'])+1))
            added = saved['events'][len(seed['events']):]
            deltas = [e for e in added if e['type']=='answer_delta']
            assert all(e['attempt_id']==seed['research']['attempt_id'] for e in added)
            assert all(e['generation_id']==meta['generation_id'] for e in deltas)
            revisions = [e['revision'] for e in deltas]
            assert revisions == list(range(seed['research']['revision']+1,saved['research']['revision']+1))
            suffix = saved['answer'][len(seed['answer']):]
            assert saved['answer'].startswith(seed['answer']) and expected.startswith(suffix)
            assert ''.join(e['content'] for e in deltas) == suffix
            received = (case/'received-prefix.txt').read_text() if row['group']=='C' else None
            if received is not None:
                assert suffix.startswith(received) and expected.startswith(received)
                received_events=json.loads((case/'client-events.json').read_text())
                assert [e[0] for e in received_events]==list(range(1,len(received_events)+1))
                assert json.loads((case/'client-anomalies.json').read_text())==[]
            if row['status']=='completed':
                assert expected == suffix
                if received is not None:assert received == expected
                hashes = [hashlib.sha256(t.encode()).hexdigest() for t in ([expected,suffix,received] if received is not None else [expected,suffix])]
                assert len(set(hashes)) == 1
            else:
                hashes = None
            for name, expected_hash in tree(root/'p3-fixture/seed').items():
                if name != filename:
                    assert sha(case/'conversations'/name) == expected_hash
            checks.append(dict(stage=stage,run=row['run_id'],status=row['status'],
                variant=row['variant'],group=row['group'],raw_fragments=count,input_characters=len(expected),
                persisted_characters=len(suffix),received_characters=len(received) if received is not None else None,
                body_hashes=hashes,full_research_except_revision=True,
                history_event_ids_seq_attempt_generation_revision=True,original_objects=True))
    # Restore the complete original conversation directory to a fresh path.
    backup = root/'backup'
    restore = root/('restore-'+str(time.time_ns()))
    shutil.copytree(backup,restore)
    before = tree(backup)
    assert tree(restore) == before
    for key in list(os.environ):
        if any(t in key.upper() for t in ['API_KEY','DATABASE_URL','EMBEDDING','LLM_','PROXY']):
            os.environ.pop(key,None)
    os.environ.update(QA_MODE='demo',QA_DISABLE_POSTGRES='true',PYTHONDONTWRITEBYTECODE='1')
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(repo),str(repo/'plan/archive/remediation-p1')]
    # Match the original harness: requests/urllib3 probes local IPv6 support on
    # import. Preload it before installing the no-network execution guard.
    import requests  # noqa: F401
    from isolation import OfflineGuard
    guard = OfflineGuard(root)
    guard.install()
    from aika.conversation_store import ConversationStore
    from aika.research_state import readable_research
    restored = []
    for directory in [backup,restore]:
        store = ConversationStore(directory)
        entries = turns = 0
        for path in sorted(directory.glob('conversation_*.json')):
            document = store._load_path(path)
            store.capture(document['id'])
            for turn in document['turns']:
                turns += 1
                if turn.get('research'):
                    state = readable_research(turn['research'])
                    store.workspace.verify(state)
                    entries += len(state.manifest)
        assert tree(directory) == before
        restored.append(dict(directory=directory.name,files=len(before),turns=turns,manifest_entries=entries))
    assert not guard.counts, dict(guard.counts)
    result = dict(status='passed',rounds=checks,restores=restored,
        protected_files=sum(map(len,protected.values())),source_matches_frozen=True,
        scope='byte visibility and committed prefix correctness; not power-loss durability or external integration')
    output = root/('integrity-'+str(time.time_ns())+'.json')
    output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('source')
    parser.add_argument('stages',nargs='*')
    args = parser.parse_args()
    verify(args.root,args.source,args.stages)
