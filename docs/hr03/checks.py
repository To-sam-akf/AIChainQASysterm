"""Capture each actual offline check independently, including expected historical failure."""
import datetime
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT/'docs/hr03'


def main():
    logs = OUT/'logs'
    logs.mkdir(exist_ok=True)
    destination = OUT/'verification.json'
    if destination.exists():
        raise ValueError('refuse to overwrite verification run')
    destination.write_text(json.dumps({'round':'HR03-r01','status':'running; not a completed check'})+'\n')
    functions = ("import runpy; ns=runpy.run_path('tests/test_task_gate.py'); "
                 "fs=sorted((n,f) for n,f in ns.items() if n.startswith('test_') and callable(f)); "
                 "[(f(),print('PASS',n)) for n,f in fs]; print('plain gate functions:',len(fs),'(not pytest)')")
    commands = [
        ('pwd',['pwd'],0),
        ('git-status',['git','status','--short','--branch'],0),
        ('git-worktrees',['git','worktree','list'],0),
        ('git-head',['git','rev-parse','HEAD'],0),
        ('init-status',['./docs/project-tracking/init.sh','status'],0),
        ('runtime-tests',['python3','-B','-m','unittest','discover','-s','tests','-p','test_hybrid_runtime.py','-v'],0),
        ('evaluation-tests',['python3','-B','-m','unittest','discover','-s','tests','-p','test_hybrid_eval.py','-v'],0),
        ('gate-functions',['python3','-B','-c',functions],0),
        ('task-gate',['python3','-B','docs/project-tracking/task_gate.py'],0),
        ('hr01-current',['python3','-B','docs/hr01/validate.py'],0),
        ('hr02-historical-seal',['python3','-B','docs/hr02/verify.py'],1),
        ('hr03-current',['python3','-B','docs/hr03/verify.py'],0),
        ('diff-check',['git','diff','--check'],0),
        ('python-test-tools',['python3','-B','-c',"import importlib.util;print({'pytest_available':importlib.util.find_spec('pytest') is not None})"],0),
        ('runtime-dependencies',['/tmp/aika-hr03-runtime-venv/bin/python','-B','-c',
          "import sys,json,importlib.metadata as m;print(json.dumps({'python':sys.version,'packages':{d.metadata['Name']:d.version for d in m.distributions()}},indent=2))"],0),
    ]
    records = []
    for name,argv,expected in commands:
        observed = datetime.datetime.now(datetime.timezone.utc).isoformat()
        result = subprocess.run(argv,cwd=ROOT,capture_output=True,text=True)
        path = logs/(name+'.json')
        assert not path.exists(),path
        record = {'name':name,'argv':argv,'cwd':str(ROOT),'observed_at_utc':observed,
                  'exit_code':result.returncode,'expected_exit_code':expected,
                  'stdout':result.stdout,'stderr':result.stderr}
        if name=='hr02-historical-seal':
            assert 'AssertionError: tests/test_task_gate.py' in result.stderr
            record['interpretation'] = 'actual FAIL of immutable HR02 historical seal after the shared live gate test evolved; not called PASS'
        path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
        records.append({k:v for k,v in record.items() if k not in ('stdout','stderr')})
        records[-1]['raw_log'] = str(path.relative_to(ROOT))
        print(name,result.returncode,flush=True)
    report = {'round':'HR03-r01','scope':'actual offline checks, not pytest, no paid/model/DB calls in this script',
              'records':records,'all_exit_codes_match_expectations':all(r['exit_code']==r['expected_exit_code'] for r in records),
              'earlier_operations':'docs/hr03/operation-ledger.json',
              'failed_checks':['HR02 historical seal: shared tests/test_task_gate.py evolved'],
              'failed_preflights':['FULL v1 configuration check','FULL v2 URLError','FULL v3 HTTP401'],
              'skipped':['pytest unavailable; no install','full business checks/tests','10x6 quality/effect comparison','answer generation/scoring','database writes/migrations','HR04 and later'],
              'not_verified':['real HyDE completion and FULL integration','independent context review','online Neo4j nine-report graph coverage','production Qwen2048 retrieval','formal experiment baseline and token/cost policy'],
              'status':'structural checks recorded; HR03 remains in_progress'}
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    if not report['all_exit_codes_match_expectations']:
        raise SystemExit(1)


if __name__=='__main__':
    main()
