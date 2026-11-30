"""Run r02 offline checks and write verification-r02.json + logs. No model/DB."""
import datetime
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ROUND = ROOT/'docs/hr03/rounds/r02'
LOGS = ROUND/'logs'


def main():
    destination = ROUND/'verification-r02.json'
    if destination.exists():
        raise ValueError('refuse to overwrite r02 verification')
    artifact_path = ROOT/'docs/hr03/artifact-manifest-r02.json'
    if not artifact_path.exists():
        raise ValueError('artifact r02 manifest must exist before checks')
    LOGS.mkdir(exist_ok=True)
    tmpdir = Path(tempfile.mkdtemp(prefix='hr03-r02-'))
    functions = ("import runpy; ns=runpy.run_path('tests/test_task_gate.py'); "
                 "fs=sorted((n,f) for n,f in ns.items() if n.startswith('test_') and callable(f)); "
                 "[(f(),print('PASS',n)) for n,f in fs]; print('plain gate functions:',len(fs),'(not pytest)')")
    commands = [
        ('pwd',['pwd'],0),
        ('git-status',['git','status','--short','--branch'],0),
        ('git-head',['git','rev-parse','HEAD'],0),
        ('init-status',['./docs/project-tracking/init.sh','status'],0),
        ('runtime-tests',['python3','-B','-m','unittest','discover','-s','tests','-p','test_hybrid_runtime.py','-v'],0),
        ('runtime-r02-tests',['python3','-B','-m','unittest','discover','-s','tests','-p','test_hybrid_runtime_r02.py','-v'],0),
        ('evaluation-tests',['python3','-B','-m','unittest','discover','-s','tests','-p','test_hybrid_eval.py','-v'],0),
        ('gate-functions',['python3','-B','-c',functions],0),
        ('task-gate',['python3','-B','docs/project-tracking/task_gate.py'],0),
        ('hr01-current',['python3','-B','docs/hr01/validate.py'],0),
        ('hr02-historical-seal',['python3','-B','docs/hr02/verify.py'],1),
        ('diff-check',['git','diff','--check'],0),
        ('auth-diagnosis-check',['python3','-B','docs/hr03/rounds/r02/diagnose_deepseek_auth.py'],0),
        ('cli-hr-b',['python3','-B','-m','aika.hybrid_runtime',
                     '--task-file','docs/hr02/prepared-v2/tasks.public.jsonl',
                     '--request-id','task_e1f3353536d77434669a4804','--variant','HR_B',
                     '--runtime','docs/hr03/runtime','--context-bytes','12000','--final-k','2',
                     '--candidate-depth','3','--max-calls','1','--rrf-constant','10',
                     '--output',str(tmpdir/'b.json')],0),
    ]
    records = []
    for name, argv, expected in commands:
        observed = datetime.datetime.now(datetime.timezone.utc).isoformat()
        result = subprocess.run(argv,cwd=ROOT,capture_output=True,text=True)
        path = LOGS/(name+'.json')
        if path.exists():
            raise ValueError('refuse to overwrite r02 log: '+str(path))
        record = {'name':name,'argv':argv,'cwd':str(ROOT),'observed_at_utc':observed,
                  'exit_code':result.returncode,'expected_exit_code':expected,
                  'stdout':result.stdout,'stderr':result.stderr}
        if name=='hr02-historical-seal':
            if 'AssertionError: tests/test_task_gate.py' not in result.stderr:
                raise AssertionError('HR02 failure is not the expected shared-gate difference')
            record['interpretation'] = 'expected historical seal difference after HR03 gate test evolution; not called PASS'
        path.write_text(json.dumps(record,ensure_ascii=False,indent=2)+'\n')
        records.append({k:v for k,v in record.items() if k not in ('stdout','stderr')})
        records[-1]['raw_log'] = str(path.relative_to(ROOT))
        print(name,result.returncode,flush=True)
    report = {
        'round':'HR03-r02',
        'scope':'offline repair/regression checks; no paid model, no hosted embedding, no shared database, no remote HTTP',
        'artifact_manifest_r02_sha256':__import__('hashlib').sha256(artifact_path.read_bytes()).hexdigest(),
        'records':records,
        'all_exit_codes_match_expectations':all(r['exit_code']==r['expected_exit_code'] for r in records),
        'historical_expected_failures':['HR02 historical seal: shared tests/test_task_gate.py evolved',
                                        'old docs/hr03/verify.py: expected artifact-manifest failure after r02 code changes; run post-seal'],
        'not_verified':['real HyDE/FULL and H→V2→fusion','BVG re-execution without a model run',
                        'shared PostgreSQL/Neo4j re-query','human acceptance','formal experiment baseline'],
        'evidence_manifest_pending':'docs/hr03/rounds/r02/evidence-manifest-r02.json is created after this record; see post-seal verify log',
        'status':'offline r02 checks recorded; HR03 remains in_progress'
    }
    destination.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    if not report['all_exit_codes_match_expectations']:
        raise SystemExit(1)
    print('verification written', destination)


if __name__ == '__main__':
    main()
