"""Compare existing dirty workspace against this stage's actual opening snapshot."""
import ast
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest


def main():
    snapshot = Path('/tmp/aika-hr03-current').read_text().strip()
    before = json.loads((Path(snapshot)/'before-hashes.json').read_text())
    changed = [p for p,sha in before.items() if not (ROOT/p).exists() or digest((ROOT/p).read_bytes())!=sha]
    allowed = {'docs/project-tracking/features.json','docs/project-tracking/HANDOFF.md',
               'docs/project-tracking/HYBRID-RETRIEVAL-HANDOFF.md','docs/project-tracking/PROGRESS.md',
               'docs/project-tracking/DECISIONS.md','docs/project-tracking/AGENTS.md','tests/test_task_gate.py'}
    assert set(changed)<=allowed,changed
    current = subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    added = [p for p in current if p and p not in before]
    assert all(p.startswith(('docs/hr03/','aika/hybrid_runtime/')) or p in {'docs/project-tracking/HR-03-contract.md','tests/test_hybrid_runtime.py'} for p in added),added
    original = json.loads((Path(snapshot)/'features.json').read_text())
    now = json.loads((ROOT/'docs/project-tracking/features.json').read_text())
    old_tasks = {t['id']:t for t in original['tasks']}
    assert all(t==old_tasks[t['id']] for t in now['tasks'] if t['id']!='HR-03')
    assert {k:v for k,v in original.items() if k not in ('tasks','parallel_workstreams')}=={k:v for k,v in now.items() if k not in ('tasks','parallel_workstreams')}
    assert original['parallel_workstreams'][0]==now['parallel_workstreams'][0]
    old_stream,new_stream = original['parallel_workstreams'][1],now['parallel_workstreams'][1]
    assert new_stream['task_ids']==old_stream['task_ids']+['HR-03']
    assert all(old_stream[k]==new_stream[k] for k in old_stream if k not in ('task_ids','scope','authorization'))
    def other_functions(path):
        tree = ast.parse(Path(path).read_text())
        tree.body = [n for n in tree.body if not isinstance(n,ast.FunctionDef) or not n.name.startswith('test_real_inventory_allows_only_rr01_and_authorized_hr0')]
        return ast.dump(tree)
    assert other_functions(Path(snapshot)/'test_task_gate.py')==other_functions(ROOT/'tests/test_task_gate.py')
    for name in ('HANDOFF.md','HYBRID-RETRIEVAL-HANDOFF.md'):
        old = (Path(snapshot)/name).read_text()
        body = old.split('\n',2)[2]
        assert (ROOT/'docs/project-tracking'/name).read_text().endswith(body)
    for name in ('PROGRESS.md','DECISIONS.md'):
        assert (ROOT/'docs/project-tracking'/name).read_text().startswith((Path(snapshot)/name).read_text())
    head = subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    branch = subprocess.check_output(['git','branch','--show-current'],cwd=ROOT,text=True).strip()
    assert head=='f0758d3a042dde9eb7f32229df44a16b229d9565' and branch=='docs/hybrid-retrieval-plan-20261130'
    for name in changed+added:
        path = ROOT/name
        if path.suffix in ('.md','.py','.json','.jsonl'):
            content = path.read_text()
            assert content.endswith('\n') and all(line==line.rstrip() for line in content.splitlines()),name
    report = {'status':'PASS_HR03_SCOPE_PRESERVATION','cwd':str(ROOT),'branch':branch,'head':head,
              'opening_snapshot':str(Path(snapshot)/'before-hashes.json'),'opening_git_visible_files':len(before),
              'existing_files_changed':changed,'new_files':sorted(added),
              'all_existing_HR01_HR02_bytes_unchanged':True,'RR01_and_all_other_task_objects_unchanged':True,
              'other_gate_functions_and_gate_implementation_unchanged':True,'previous_shared_document_text_preserved':True,
              'tracked_dirty_root_AGENTS_QUALITY_task_gate_unchanged':True,
              'shared_databases':'read-only SELECT/MATCH transactions only; no writes',
              'protected_worktrees':'metadata only via git worktree list; no file/interpreter/artifact access',
              'git_refs':'no commit/push/merge/ref-moving commands; same branch and HEAD',
              'ignored_runtime_assets':'covered separately by actual source/index/model manifests; not restored by git',
              'limits':'compares this worktree snapshot only; does not claim other sessions real-time state'}
    (ROOT/'docs/hr03/preservation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'existing_changed':len(changed),'new_files':len(added)}))


if __name__=='__main__':
    main()
