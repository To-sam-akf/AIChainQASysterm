"""Read-only live-process validation; a stale journal is not a live job."""
import argparse
import json
import os
from pathlib import Path
import struct
import time


def status(root):
    journal=json.loads((root/'pipeline.json').read_text())
    process=Path('/proc')/str(journal['pid'])
    live=False
    if process.exists():
        try:
            fields=(process/'stat').read_text().split()
            live=fields[2] not in {'Z','X'} and fields[21]==journal['process_start_ticks'] and Path('/proc/sys/kernel/random/boot_id').read_text().strip()==journal['boot_id']
        except FileNotFoundError:pass
    result=dict(pipeline=journal['status'],phase=journal['phase'],pid=journal['pid'],live_process=live,
                child_pid=journal.get('child_pid'))
    path=root/'formal-driver.log'
    lines=path.read_text().splitlines() if path.exists() else []
    if lines and lines[0].startswith('/'):
        run=Path(lines[0]);result['run_directory']=str(run)
        try:
            rows=json.loads((run/'runs.json').read_text()) if (run/'runs.json').exists() else []
        except json.JSONDecodeError:
            result['observation']='concurrent snapshot write; retry same live job'
            return result
        formal=[r for r in rows if r['phase']=='full_replay']
        result.update(finished_warmups=sum(r['phase']=='warmup' for r in rows),
            finished_formal=len(formal),formal_completed=sum(r['status']=='completed' for r in formal),
            formal_unfinished=sum(r['status']=='unfinished' for r in formal),formal_failed=sum(r['status']=='failed' for r in formal))
        active=next((line[6:] for line in reversed(lines) if line.startswith('START ')),None)
        if active:
            result['active_case']=active
            index=int(active.split('-')[0])-1
            config=json.loads((Path(journal['stage'])/'config.json').read_text())
            result['active_configuration']=config['schedule'][index]
            shared=run/active/'shared.bin'
            if shared.exists():
                v=struct.unpack_from('15q',shared.read_bytes())
                result['sample']=dict(elapsed_s=round((time.perf_counter_ns()-v[0])/1e9,2) if v[0] else None,
                    produced=v[2],dequeued=v[3],client_characters=v[13],persisted=bool(v[9]))
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    print(json.dumps(status(parser.parse_args().root),ensure_ascii=False))
