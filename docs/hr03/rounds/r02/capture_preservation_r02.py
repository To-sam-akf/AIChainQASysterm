"""Persisted-baseline preservation record for HR-03 r02.

Compares the current worktree against the durable copy of the r01 opening
snapshot, checks that only the declared r02 repair scope changed/added files,
and asserts HR-01/HR-02/RR-01 and the old r01 seals are untouched.
"""
import datetime
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest

ALLOWED_CHANGED = {
    'aika/hybrid_runtime/__init__.py','aika/hybrid_runtime/__main__.py',
    'aika/hybrid_runtime/corpus.py','aika/hybrid_runtime/providers.py',
    'aika/hybrid_runtime/runner.py',
    'docs/hr03/README.md','docs/hr03/current.json',
    'docs/project-tracking/HANDOFF.md','docs/project-tracking/HYBRID-RETRIEVAL-HANDOFF.md',
    'docs/project-tracking/PROGRESS.md','docs/project-tracking/DECISIONS.md',
    'docs/project-tracking/features.json',
}
ALLOWED_ADDED_EXACT = {'tests/test_hybrid_runtime_r02.py','docs/hr03/vector-manifest-r02.json',
                       'docs/hr03/artifact-manifest-r02.json'}
PRE_R02_ADDED = {'docs/hr03/independent-review-r01.md'}
ALLOWED_ADDED_PREFIX = 'docs/hr03/rounds/r02/'


def main():
    round_dir = ROOT/'docs/hr03/rounds/r02'
    baseline_path = round_dir/'baseline-before-hashes.json'
    before_r02_path = round_dir/'before-r02-hashes.json'
    artifact_r01_path = ROOT/'docs/hr03/artifact-manifest.json'
    destination = round_dir/'preservation-r02.json'
    if destination.exists():
        raise ValueError('refuse to overwrite r02 preservation')
    before = json.loads(baseline_path.read_text())
    old = json.loads((ROOT/'docs/hr03/preservation.json').read_text())
    before_r02 = json.loads(before_r02_path.read_text())['files']
    r01_sealed = json.loads(artifact_r01_path.read_text())['files']
    current_files = subprocess.check_output(
        ['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    current = {p for p in current_files if p}
    changed = {p for p,sha in before.items() if p not in current or digest((ROOT/p).read_bytes()) != sha}
    added = {p for p in current if p not in before}
    r01_changed = set(old['existing_files_changed'])
    r01_added = set(old['new_files'])
    sealed_changed = {p for p,h in r01_sealed.items() if p in current and digest((ROOT/p).read_bytes()) != h}
    shared_changed = {p for p,h in before_r02.items() if p in current and digest((ROOT/p).read_bytes()) != h}
    r02_changed = sorted((changed-r01_changed) | sealed_changed | shared_changed)
    r02_added = sorted((added-r01_added)-PRE_R02_ADDED)
    unexpected_changed = sorted(set(r02_changed)-ALLOWED_CHANGED)
    unexpected_added = sorted(p for p in r02_added
                              if p not in ALLOWED_ADDED_EXACT and not p.startswith(ALLOWED_ADDED_PREFIX))
    if unexpected_changed or unexpected_added:
        raise AssertionError('r02 scope drift: changed=%r added=%r' % (unexpected_changed,unexpected_added))
    protected_changed = [p for p in changed if p.startswith(('docs/hr01/','docs/hr02/','goldfish_')) or 'rr01' in p.lower() or 'RR-01' in p]
    protected_added = [p for p in added if p.startswith(('docs/hr01/','docs/hr02/','goldfish_')) or 'rr01' in p.lower() or 'RR-01' in p]
    protected = sorted(set(protected_changed)|set(protected_added))
    if protected:
        raise AssertionError('protected files changed/added: %r' % protected)
    old_preserved_names = ['docs/hr03/independent-review-r01.md','docs/hr03/artifact-manifest.json',
                           'docs/hr03/verification.json','docs/hr03/resource-usage.json',
                           'docs/hr03/preservation.json','docs/hr03/ROUTES.md','docs/project-tracking/AGENTS.md']
    old_preserved = {name: digest((ROOT/name).read_bytes())==before_r02[name] for name in old_preserved_names}
    if not all(old_preserved.values()):
        raise AssertionError('old r01 file changed: %r' % [k for k,v in old_preserved.items() if not v])
    old_features = json.loads((round_dir/'features-before-r02.json').read_text())
    now_features = json.loads((ROOT/'docs/project-tracking/features.json').read_text())
    old_tasks = {t['id']:t for t in old_features['tasks']}
    now_tasks = {t['id']:t for t in now_features['tasks']}
    other_tasks_unchanged = all(now_tasks[tid]==old_tasks[tid] for tid in old_tasks if tid!='HR-03')
    parallel_unchanged = old_features['parallel_workstreams']==now_features['parallel_workstreams']
    if not other_tasks_unchanged or not parallel_unchanged:
        raise AssertionError('non-HR03 task state changed')
    head = subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    branch = subprocess.check_output(['git','branch','--show-current'],cwd=ROOT,text=True).strip()
    if head != 'f0758d3a042dde9eb7f32229df44a16b229d9565' or branch != 'docs/hybrid-retrieval-plan-20261130':
        raise AssertionError('branch/HEAD changed')
    shared_before_after = {p:{'before':before_r02[p],'after':digest((ROOT/p).read_bytes())}
                           for p in sorted(shared_changed)}
    report = {
        'status':'PASS_HR03_R02_PRESERVATION',
        'created_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'cwd':str(ROOT),'branch':branch,'head':head,
        'baseline_file':'docs/hr03/rounds/r02/baseline-before-hashes.json',
        'baseline_sha256':digest(baseline_path.read_bytes()),
        'baseline_files':len(before),
        'r01_historical_changed':sorted(r01_changed),
        'r01_historical_added':sorted(r01_added),
        'r02_changed':r02_changed,
        'r02_added':r02_added,
        'r02_changed_hashes':{p:digest((ROOT/p).read_bytes()) for p in r02_changed},
        'r02_added_hashes':{p:digest((ROOT/p).read_bytes()) for p in r02_added},
        'shared_docs_before_after':shared_before_after,
        'hr01_hr02_rr_changed':protected,
        'old_r01_files_unchanged':old_preserved,
        'features_other_tasks_unchanged':other_tasks_unchanged,
        'parallel_workstreams_unchanged':parallel_unchanged,
        'limits':'compares this worktree and the persisted r01 opening baseline only; not a real-time claim about other worktrees'
    }
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'changed':len(r02_changed),'added':len(r02_added),
                      'baseline_files':len(before),'hr01_hr02_rr_changed':protected}))


if __name__ == '__main__':
    main()
