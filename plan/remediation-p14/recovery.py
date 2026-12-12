"""Append-only recovery of the P14 experiment after a verified process loss.

Keep the complete 20/s block from epoch 1. Recollect the entire 5/s block in
epoch 2 rather than splicing a paired comparison across an unplanned gap.
Original 5/s records and the interrupted attempt remain supplemental evidence.
"""
import argparse
import ast
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
REPO=HERE.parents[1]
NEW_STAGE='epoch2-5s'


def load(path):return json.loads(path.read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write_new(path,value):
    with path.open('x') as f:f.write(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def identity_live(job):
    path=Path('/proc')/str(job['pid'])/'stat'
    try:
        fields=path.read_text().split()
        return (fields[2] not in {'Z','X'} and fields[21]==job['process_start_ticks']
                and Path('/proc/sys/kernel/random/boot_id').read_text().strip()==job['boot_id'])
    except FileNotFoundError:return False


def select_primary(old,new,cfg):
    a=[r for r in old if r['phase']=='full_replay' and r['rate']==20]
    b=[r for r in new if r['phase']=='full_replay' and r['rate']==5]
    def key(r):return (r['rate'],r['group'],r['repeat'],r['variant'])
    expected={(r[0],r[1],r[2],r[4]) for r in cfg['schedule'] if r[-1]=='full_replay'}
    primary=a+b
    assert len(a)==len(b)==57 and len(primary)==114
    assert len({key(r) for r in primary})==114 and {key(r) for r in primary}==expected
    assert all(r['status'] in {'completed','unfinished'} for r in primary)
    supplemental=[r for r in old if r['phase']=='full_replay' and r['rate']==5]
    return primary,supplemental


def add_interruption(trace, interruption):
    """Keep primary trace coverage independent of supplemental failures."""
    trace['primary_missing_trace_files']=list(trace['missing_trace_files'])
    trace['interrupted_attempts']=[interruption]
    trace['missing_trace_files']+=interruption['missing_trace_files']
    return trace


def prepare(root):
    assert not identity_live(load(root/'pipeline.json')),'original process still alive'
    assert not (root/'recovery-plan.json').exists(),'recovery already prepared'
    old=root/'formal-v2'
    oldrun=Path((root/'formal-driver.log').read_text().splitlines()[0])
    rows=load(oldrun/'runs.json')
    assert len([r for r in rows if r['phase']=='full_replay' and r['rate']==20])==57
    spec=importlib.util.spec_from_file_location('p14_recovery_builder',HERE/'bench.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.configure(root,NEW_STAGE,False)
    stage=root/NEW_STAGE
    cfg=load(stage/'config.json')
    cfg['schedule']=[r for r in cfg['schedule'] if r[0]==5]
    cfg.update(execution_epoch=2,epoch_policy='entire 5/s block recollected after confirmed process loss',
        original_config_sha256=sha(old/'config.json'),
        original_closed_records_sha256=sha(oldrun/'runs.json'),
        interruption_sha256=sha(root/'interruption-epoch1.json'),
        excluded_original_5s='all old 5/s outcomes supplemental, independent of outcome; no cross-epoch within-rate pairing')
    (stage/'config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n')
    (stage/'config.sha256').write_text(sha(stage/'config.json')+'  config.json\n')
    for n,h in cfg['scripts_sha256'].items():
        assert sha(stage/n)==h==sha(old/n),('measurement script drift',n)
    plan=dict(original_stage='formal-v2',original_run=str(oldrun),new_stage=NEW_STAGE,
        original_closed_record_count=len(rows),original_closed_record_ids=[r['run_id'] for r in rows],
        primary_20_ids=[r['run_id'] for r in rows if r['phase']=='full_replay' and r['rate']==20],
        supplemental_5_ids=[r['run_id'] for r in rows if r['phase']=='full_replay' and r['rate']==5],
        fresh_5_full=57,fresh_5_warmup=19,
        selection='rate/epoch rule frozen before epoch2; all old 5/s outcomes excluded together, not selected by speed',
        within_rate_contemporaneous=True,cross_rate_subtraction=False,
        original_config_sha256=sha(old/'config.json'),new_config_sha256=sha(stage/'config.json'),
        no_measurement_code_changes=True,interruption_sha256=sha(root/'interruption-epoch1.json'))
    write_new(root/'recovery-plan.json',plan)
    tools=root/'recovery-tools';tools.mkdir()
    shutil.copy2(HERE/'recovery.py',tools/'recovery.py')
    # The original verifier is unchanged. This derived verifier explicitly
    # accepts closed records of the stopped epoch, without inventing a
    # successful execution-complete marker for that epoch.
    source=(HERE/'verify.py').read_text()
    source=source.replace('    repo = Path(__file__).resolve().parents[2]',
                          '    repo = Path('+repr(str(REPO))+')')
    old_block="""        completed_runs = list((base/'runs').glob('*/execution-complete.json'))
        assert len(completed_runs) == 1, ('ambiguous completed run', stage)
        run = completed_runs[0].parent"""
    new_block="""        recovery_plan=json.loads((root/'recovery-plan.json').read_text())
        if stage==recovery_plan['original_stage']:
            journal=json.loads((root/'pipeline.json').read_text())
            proc=Path('/proc')/str(journal['pid'])/'stat'
            if proc.exists():
                fields=proc.read_text().split()
                assert fields[21]!=journal['process_start_ticks'] or fields[2] in {'Z','X'}, 'old process is live'
            run=Path(recovery_plan['original_run'])
            closed=json.loads((run/'runs.json').read_text())
            assert [r['run_id'] for r in closed]==recovery_plan['original_closed_record_ids']
        else:
            completed_runs=list((base/'runs').glob('*/execution-complete.json'))
            assert len(completed_runs)==1, ('ambiguous completed run',stage)
            run=completed_runs[0].parent"""
    assert source.count(old_block)==1
    source=source.replace(old_block,new_block)
    (tools/'verify_epochs.py').write_text(source)
    # Reuse the original statistics implementation verbatim after replacing
    # only its single-run loader with an explicitly verified two-epoch bundle.
    source=(HERE/'results.py').read_text()
    start=source.index("    runs=list((stage/'runs').glob")
    end=source.index('    summaries=[];comparisons=[];stage_effects=[];traces={};missing=[]',start)
    loader="""    bundle=load(root/'primary-bundle.json')
    cfg=load(Path(bundle['plan_config']))
    raw={r['sample_id']:r['raw'] for r in bundle['samples']}
    rows=[{**r['derived'],'run_id':r['sample_id'],'case_directory':r['case_directory'],
           'execution_epoch':r['execution_epoch'],'origin_run_id':r['origin_run_id']}
          for r in bundle['samples']]
    proof_path=Path(bundle['integrity_proof'])
    proof=load(proof_path)
    assert proof['status']=='passed' and len(rows)==114
    covered={(r['stage'],r['run']) for r in proof['rounds']}
    assert all((r['origin_stage'],r['origin_run_id']) in covered for r in bundle['samples'])
"""
    source=source[:start]+loader+source[end:]
    needle="        case=run/row['run_id']"
    assert source.count(needle)==1
    source=source.replace(needle,"        case=Path(row['case_directory'])")
    (tools/'summarize_epochs.py').write_text(source)
    shutil.copy2(HERE/'analysis.py',tools/'analysis.py')
    for p in tools.glob('*.py'):ast.parse(p.read_text(),filename=str(p))
    write_new(root/'recovery-tools-sha256.json',{p.name:sha(p) for p in tools.glob('*.py')})
    print(json.dumps(dict(stage=str(stage),formal=57,warmups=19,primary_total=114)))


def bundle(root,proof):
    plan=load(root/'recovery-plan.json')
    oldrun=Path(plan['original_run'])
    newrun=next((root/NEW_STAGE/'runs').glob('*/execution-complete.json')).parent
    oldraw=load(oldrun/'runs.json');newraw=load(newrun/'runs.json')
    cfg=load(root/'formal-v2/config.json')
    primary,supplemental=select_primary(oldraw,newraw,cfg)
    oldderived={r['run_id']:r for r in load(oldrun/'derived-runs.json')}
    newderived={r['run_id']:r for r in load(newrun/'derived-runs.json')}
    samples=[]
    for r in primary:
        epoch=1 if r['rate']==20 else 2
        run=oldrun if epoch==1 else newrun
        derived=oldderived if epoch==1 else newderived
        name=r['run_id']
        samples.append(dict(sample_id=f'epoch{epoch}/{name}',execution_epoch=epoch,
            origin_stage='formal-v2' if epoch==1 else NEW_STAGE,origin_run_id=name,
            case_directory=str(run/name),raw=r,derived=derived[name]))
    write_new(root/'primary-bundle.json',dict(plan_config=str(root/'formal-v2/config.json'),
        integrity_proof=str(proof),recovery_plan=str(root/'recovery-plan.json'),
        samples=samples,supplemental_original_5s=supplemental,
        interruption=str(root/'interruption-epoch1.json')))


def run(root):
    lock=(root/'execution.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert not identity_live(load(root/'pipeline.json'))
    status=root/'recovery-pipeline.json'
    assert not status.exists(),'recovery already launched; inspect its real process, do not restart'
    tools=root/'recovery-tools'
    workspace=Path(load(root/'sources.json')['combined']['origin'])
    toolpins=load(root/'recovery-tools-sha256.json')
    job=dict(pid=os.getpid(),pgid=os.getpgrp(),sid=os.getsid(0),started_ns=time.time_ns(),
        status='running',phase='initial',stage=str(root/NEW_STAGE),
        process_start_ticks=Path('/proc/self/stat').read_text().split()[21],
        boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
        formal_rounds=57,warmups=19,primary_20_preserved=57,primary_total=114)
    def save():
        tmp=status.with_suffix('.tmp')
        tmp.write_text(json.dumps(job,indent=2)+'\n');tmp.replace(status)
    def execute(phase,cmd):
        for n,h in toolpins.items():assert sha(tools/n)==h,('recovery tool drift',n)
        job.update(phase=phase,child_pid=None);save()
        with (root/(phase+'.log')).open('x') as log:
            child=subprocess.Popen([sys.executable,*map(str,cmd)],cwd=workspace,
                env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','AIKA_SSE_VARIANT':'baseline','AIKA_STREAM_COALESCE_ENABLED':'false'},
                stdout=log,stderr=subprocess.STDOUT)
            job['child_pid']=child.pid;save();code=child.wait()
        assert code==0,f'{phase} exited {code}; evidence retained'
    save()
    try:
        execute('epoch2-driver',[root/NEW_STAGE/'driver.py','drive'])
        newrun=Path((root/'epoch2-driver.log').read_text().splitlines()[0])
        job['run_directory']=str(newrun);save()
        execute('epoch2-analyze',[root/NEW_STAGE/'analyze.py',newrun])
        execute('epochs-verify',[tools/'verify_epochs.py',root,'sources/combined','probe','formal-v2',NEW_STAGE])
        proof=Path((root/'epochs-verify.log').read_text().strip().splitlines()[-1])
        bundle(root,proof)
        execute('epochs-results',[tools/'summarize_epochs.py',root,root/'formal-v2',root/'recovered-results'])
        output=root/'recovered-results'
        trace=load(output/'trace.json')
        add_interruption(trace,load(root/'interruption-epoch1.json'))
        trace.update(supplemental_original_5s=load(root/'primary-bundle.json')['supplemental_original_5s'],
            execution_epochs=load(root/'recovery-plan.json'))
        (output/'trace.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2)+'\n')
        shutil.copy2(root/'recovery-plan.json',output/'recovery-plan.json')
        shutil.copy2(root/NEW_STAGE/'config.json',output/'epoch2-config.json')
        job.update(status='complete',phase='complete',finished_ns=time.time_ns(),child_pid=None);save()
    except BaseException as error:
        job.update(status='failed',error_type=type(error).__name__,error=str(error),finished_ns=time.time_ns());save()
        raise


def status(root):
    job=load(root/'recovery-pipeline.json')
    result=dict(pipeline=job['status'],phase=job['phase'],pid=job['pid'],child_pid=job.get('child_pid'),
        live_process=identity_live(job),primary_20_preserved=57,primary_finished=57,
        fresh_5_finished=0,fresh_5_completed=0,fresh_5_unfinished=0,fresh_5_failed=0)
    path=root/'epoch2-driver.log'
    lines=path.read_text().splitlines() if path.exists() else []
    if lines and lines[0].startswith('/'):
        run=Path(lines[0]);result['run_directory']=str(run)
        try:rows=load(run/'runs.json') if (run/'runs.json').exists() else []
        except json.JSONDecodeError:
            result['observation']='concurrent row write; retry same live process';return result
        formal=[r for r in rows if r['phase']=='full_replay']
        result.update(finished_warmups=sum(r['phase']=='warmup' for r in rows),fresh_5_finished=len(formal),
            primary_finished=57+len(formal),fresh_5_completed=sum(r['status']=='completed' for r in formal),
            fresh_5_unfinished=sum(r['status']=='unfinished' for r in formal),fresh_5_failed=sum(r['status']=='failed' for r in formal))
        active=next((s[6:] for s in reversed(lines) if s.startswith('START ')),None)
        if active:
            result['active_case']=active
            result['active_configuration']=load(root/NEW_STAGE/'config.json')['schedule'][int(active.split('-')[0])-1]
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['prepare','run','status']);parser.add_argument('root',type=Path)
    args=parser.parse_args()
    if args.mode=='status':print(json.dumps(status(args.root),ensure_ascii=False))
    else:(prepare if args.mode=='prepare' else run)(args.root)
