"""Single-flight P14 pipeline. Never restarts or overwrites a previous run."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main(root):
    lock=(root/'execution.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    status=root/'pipeline.json'
    assert not status.exists(),'pipeline already started; inspect its live process and evidence, do not restart'
    repo=Path(__file__).resolve().parents[2]
    tools=Path(__file__).resolve().parent
    stage=root/'formal-v2'
    cfg=json.loads((stage/'config.json').read_text())
    for name,value in json.loads((root/'tools-sha256.json').read_text()).items():
        assert hashlib.sha256((tools/name).read_bytes()).hexdigest()==value,('tool drift',name)
    job=dict(pid=os.getpid(),started_ns=time.time_ns(),status='running',phase='driver',stage=str(stage),
             process_start_ticks=Path('/proc/self/stat').read_text().split()[21],
             boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
             formal_rounds=sum(r[-1]=='full_replay' for r in cfg['schedule']),
             warmups=sum(r[-1]=='warmup' for r in cfg['schedule']))
    def save():status.write_text(json.dumps(job,indent=2)+'\n')
    def execute(phase,command):
        job.update(phase=phase,child_pid=None);save()
        with (root/(phase+'.log')).open('x') as log:
            child=subprocess.Popen([sys.executable,*map(str,command)],cwd=repo,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},stdout=log,stderr=subprocess.STDOUT)
            job['child_pid']=child.pid;save()
            code=child.wait()
        if code:raise RuntimeError(f'{phase} exited {code}; evidence retained')
    save()
    try:
        execute('formal-driver',[stage/'driver.py','drive'])
        run=Path((root/'formal-driver.log').read_text().splitlines()[0])
        job['run_directory']=str(run);save()
        execute('formal-analyze',[stage/'analyze.py',run])
        execute('formal-verify',[tools/'verify.py',root,'sources/combined','probe','formal-v2'])
        execute('formal-results',[tools/'results.py',root,stage,root/'results'])
        job.update(status='complete',finished_ns=time.time_ns(),child_pid=None);save()
        print(json.dumps(job))
    except BaseException as error:
        job.update(status='failed',error_type=type(error).__name__,error=str(error),finished_ns=time.time_ns())
        save()
        raise


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    main(parser.parse_args().root)
