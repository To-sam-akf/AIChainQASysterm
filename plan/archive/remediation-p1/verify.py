"""Verify backups/fixtures or final historical preservation under offline guard."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
cfg = json.loads((ROOT / 'config.json').read_text())
sys.path[:0] = [str(ROOT), cfg['repo']]
# Apply the same credential clearing used by every driver worker.
from driver import write
import requests
from isolation import OfflineGuard
G = OfflineGuard(ROOT)
G.install()
from replay_fixture import load_fixture, tree_manifest
from aika.conversation_store import ConversationStore
from aika.research_state import ResearchState, BudgetLimits
from aika.research_workspace import ResearchWorkspace


def sha(p):
    h = hashlib.sha256()
    with p.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def verify_tree(directory):
    n = 0
    for p in directory.glob('conversation_*.json'):
        conversation = json.loads(p.read_text())
        for turn in conversation['turns']:
            if turn.get('research'):
                state = ResearchState.model_validate(turn['research'])
                ResearchWorkspace(directory).verify(state)
                n += 1
    return n


def main(final=False):
    meta, frames = load_fixture()
    assert len(frames) == 1811 and sum(len(f['content']) for f in frames) == 2903
    seed = ROOT / 'p3-fixture/seed'
    turn = json.loads((seed / f"conversation_{meta['conversation_id']}.json").read_text())['turns'][0]
    state = ResearchState.model_validate(turn['research'])
    assert len(turn['events']) == 1383 and len(state.manifest) == 130
    refs = {h for a in state.manifest.values() for h in [a.content_hash, a.original_object_hash] if h}
    assert len(refs) == 176
    final_entry = next(a for a in state.manifest.values() if a.type == 'final_result')
    report = ResearchWorkspace(seed).read(state.conversation_id, state.task_id, final_entry.content_hash)['answer']
    assert len(report) == 4636
    verified = {}
    for relative in ['backup/current-conversations', 'restore-check',
                     'backup/historical-source/conversations', 'fixtures/historical-defect/conversations',
                     'backup/p3-fixture/seed', 'p3-fixture/seed']:
        verified[relative] = verify_tree(ROOT / relative)
    backups = json.loads((ROOT / 'backup-manifest.json').read_text())
    for name, files in backups.items():
        base = ROOT / name if name == 'code-snapshot' else ROOT / 'backup' / name
        assert {p['path']: {'bytes': p['bytes'], 'sha256': p['sha256']} for p in tree_manifest(base)} == files
    assert tree_manifest(ROOT / 'restore-check') == tree_manifest(ROOT / 'backup/current-conversations')
    if not final:
        store = ConversationStore(ROOT / 'fixtures/synthetic/conversations')
        cid = store.create(title='SYNTHETIC p1 — never historical')['id']
        fresh = ResearchState.initial(conversation_id=cid, task_id='synthetic-p1-new-task',
            question='SYNTHETIC: 比较甲公司与乙公司的业务、风险及资料缺口',
            model_id='offline-no-generation', companies=['甲公司', '乙公司'],
            dimensions=['business', 'risk'], cutoff_date=None,
            effective_config={'agent_runner': 'langgraph', 'mode': 'demo',
                              'graph_backend': 'csv', 'data_version': 'synthetic-p1-v1'},
            budget_limits=BudgetLimits(max_calls=0, max_retrieval_rounds=0, max_retries=0))
        store.begin_task(cid, {'task_id': fresh.task_id, 'request_id': 'synthetic-p1',
            'request_signature': 'synthetic-p1-v1', 'question': fresh.original_question,
            'status': fresh.status, 'events': [], 'research': fresh.model_dump(mode='json')})
        assert verify_tree(ROOT / 'fixtures/synthetic/conversations') == 1
        write(ROOT / 'fixtures/synthetic/identity.json', {'kind': 'synthetic-new-task',
            'historical': False, 'conversation_id': cid, 'task_id': fresh.task_id,
            'audit_decisions': 'not produced', 'future_publication_contract': 'not implemented',
            'model_calls': 0})
    else:
        for base, files in json.loads((ROOT / 'history-before.json').read_text()).items():
            actual = {str(p.relative_to(base)): {'bytes': p.stat().st_size, 'sha256': sha(p)}
                      for p in sorted(Path(base).rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
            assert actual == files, ('historical result drift', base)
        for name, expected in cfg['code_sha256'].items():
            if name.startswith('aika/'):
                assert sha(Path(cfg['original_repo']) / name) == expected, ('working business code drift', name)
    assert not G.counts
    result = {'passed': True, 'verified_task_counts': verified,
              'input': {'fragments': len(frames), 'chars': 2903, 'historical_events': 1383,
                        'referenced_objects': len(refs), 'report_chars': len(report),
                        'report_sha256': hashlib.sha256(report.encode()).hexdigest()},
              'guard_denied': dict(G.counts), 'historical_preservation': final,
              'limitations': 'local JSON copies; SnapshotSources does not verify live external sources'}
    write(ROOT / ('final-integrity.json' if final else 'backup-verification.json'), result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--final', action='store_true')
    main(parser.parse_args().final)
