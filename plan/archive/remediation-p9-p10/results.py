"""Combine verified stage outputs without changing raw measurements."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('root',type=Path)
parser.add_argument('destination',type=Path)
args=parser.parse_args()
root=args.root;dest=args.destination;dest.mkdir(exist_ok=True,parents=True)


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
def median_range(values):
    values=[v for v in values if v is not None]
    return {'n':len(values),'median':statistics.median(values) if values else None,
            'min':min(values) if values else None,'max':max(values) if values else None}

rows=[];summary=[];traces={};pairs=[]
for stage in ['p9-formal','p10-formal']:
    base=root/stage
    runs=list((base/'runs').glob('*/execution-complete.json'))
    assert len(runs)==1,(stage,runs)
    run=runs[0].parent
    assert json.loads((run/'verification.json').read_text())['status']=='passed'
    raw={r['run_id']:r for r in json.loads((run/'runs.json').read_text())}
    derived=json.loads((run/'derived-runs.json').read_text())
    assert len(derived)==32
    config=json.loads((base/'config.json').read_text())
    assert config['fragments']==8 and config['sink_ms']==250 and config['heartbeat_ms']==50
    for row in derived:
        case=run/row['run_id']
        row.update(stage=stage,counts=json.loads((case/'call-counts.json').read_text())['observed_through_dump'])
        all_health=json.loads((case/'health.json').read_text())
        original=raw[row['run_id']]
        clock=json.loads((case/'clock.json').read_text())
        offset=clock['server_before']['offset_child_minus_parent_ns']
        start=original['state_at_cutoff']['start']-offset
        end=min(original['cutoff_ns'],(original['state_at_cutoff']['persist_end'] or original['cutoff_ns']+offset)-offset)
        health=[h for h in all_health if start<=h[0] and h[1]<=end]
        row['health_pending_at_end_lower_bound_s']=[(end-h[0])/1e9 for h in all_health if start<=h[0]<end<h[1]]
        row['health_boundary']='requests fully inside the persistence measurement window; cross-end waits separately censored'
        row['health_n']=len(health)
        row['health_errors']=sum(h[2]!=200 for h in health)
        row['health_latency_s']=median_range([(h[1]-h[0])/1e9 for h in health if h[2]==200])
        row['health_timeout_lower_bound_s']=max([(h[1]-h[0])/1e9 for h in health if h[2]!=200],default=None)
        rows.append(row)
        traces[stage+'/'+row['run_id']]={name: {'path':str((case/name).relative_to(root)),'sha256':sha(case/name)}
            for name in ['server-trace.json','clock.json','telemetry.json','health.json','call-counts.json','result.json']}
    for rate in [20,5]:
        for group in 'BC':
            for variant in ['baseline','candidate']:
                rs=[r for r in derived if r['phase']=='short_replay' and r['rate']==rate and r['group']==group and r['variant']==variant]
                metrics={key:median_range([r.get(key) for r in rs]) for key in ['production_s','drain_s','consumption_s',
                    'heartbeat_delay_p95_s','capture_p50_s','capture_p95_s','projection_p50_s','projection_p95_s',
                    'sse_conversation_wait_p95_s','sse_conversation_held_total_s','sse_conversation_held_p95_s',
                    'persistence_conversation_wait_total_s','persistence_conversation_held_total_s','server_rss_max_mib',
                    'save_to_receive_p95_s','health_errors']}
                summary.append({'stage':stage,'rate':rate,'group':group,'variant':variant,'rounds':len(rs),
                    'completed':sum(r['status']=='completed' for r in rs),'metrics':metrics,
                    'health_successful_latency':median_range([r['health_latency_s']['median'] for r in rs]),
                    'health_samples':sum(r['health_n'] for r in rs)})
            for repeat in [1,2,3]:
                baseline=next(r for r in derived if (r['rate'],r['group'],r['variant'],r['repeat'])==(rate,group,'baseline',repeat))
                candidate=next(r for r in derived if (r['rate'],r['group'],r['variant'],r['repeat'])==(rate,group,'candidate',repeat))
                pairs.append({'stage':stage,'rate':rate,'group':group,'repeat':repeat,
                    'baseline':baseline['run_id'],'candidate':candidate['run_id'],
                    'drain_delta_s':candidate['drain_s']-baseline['drain_s'],
                    'counts':{k:{'baseline':baseline['counts'].get(k,0),'candidate':candidate['counts'].get(k,0)}
                              for k in sorted(set(baseline['counts'])|set(candidate['counts']))}})
    for name in ['config.json','config.sha256']:
        (dest/(stage+'-'+name)).write_bytes((base/name).read_bytes())
write(dest/'summary.json',summary);write(dest/'paired-counts.json',pairs);write(dest/'trace-index.json',traces)
write(dest/'runs.json',rows)
flat=[]
for r in rows:
    out={k:r.get(k) for k in ['stage','run_id','phase','variant','rate','group','repeat','status','production_s','drain_s','consumption_s','heartbeat_delay_p95_s','capture_p50_s','projection_p50_s','sse_conversation_held_total_s','health_n','health_errors','server_rss_max_mib']}
    flat.append(out)
with (dest/'summary.csv').open('w',newline='') as f:
    w=csv.DictWriter(f,list(flat[0]),lineterminator='\n');w.writeheader();w.writerows(flat)
print(json.dumps({'rounds':len(rows),'completed':sum(r['status']=='completed' for r in rows),'pairs':len(pairs)}))
