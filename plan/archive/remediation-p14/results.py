"""One P14 evidence set: stage, B/C, C/D and combined comparisons."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import statistics

from analysis import compare,complete_values,describe


def load(path):return json.loads(path.read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')


def summarize(root,stage,destination):
    runs=list((stage/'runs').glob('*/execution-complete.json'))
    assert len(runs)==1
    run=runs[0].parent
    assert load(run/'verification.json')['status']=='passed'
    cfg=load(stage/'config.json')
    raw={r['run_id']:r for r in load(run/'runs.json')}
    proofs=[]
    for path in root.glob('integrity-*.json'):
        proof=load(path)
        selected=[r for r in proof.get('rounds',[]) if r['stage']==stage.name]
        if (proof.get('status')=='passed' and len(selected)==len(raw)
                and {r['run'] for r in selected}==set(raw)):
            proofs.append(path)
    assert proofs,'formal per-run integrity proof required before performance decisions'
    proof_path=sorted(proofs)[-1]
    rows=load(run/'derived-runs.json')
    expected=sum(r[-1]=='full_replay' for r in cfg['schedule'])
    assert len(rows)==expected and all(r['status'] in {'completed','unfinished'} for r in rows)
    summaries=[];comparisons=[];stage_effects=[];traces={};missing=[]
    for row in rows:
        case=run/row['run_id']
        counter=load(case/'call-counts.json')
        adapter=load(case/'adapter.json')
        original=raw[row['run_id']]
        state=original['state_at_cutoff']
        clock=load(case/'clock.json')
        trace=load(case/'server-trace.json')
        row.update(label='D' if row['variant']=='coalesced' else row['group'],
            counts=counter['observed_through_dump'],timed_calls=counter['timed_calls'],
            in_flight=counter['in_flight'],timing_records_missing_at_dump=counter['timing_records_missing_at_dump'],
            adapter=adapter,planned_raw_fragments=cfg['fragments'],
            count_boundary=counter['boundary'],timing_definition=counter['timing'])
        accepted=adapter['accepted_fragments']
        row['count_per_accepted_raw']={k:v/accepted for k,v in row['counts'].items()} if accepted else {}
        row['first_adapter_wait_s']=trace['coalescer'][0][4] if trace['coalescer'] else None
        row['adapter_max_age_s']=max((e[4] for e in trace['coalescer']),default=None)
        durable=[e for e in trace['durable'] if e[2]=='answer_delta']
        row['first_durable_after_start_s']=(durable[0][1]-state['start'])/1e9 if durable else None
        if row['group']=='C':
            events=load(case/'client-events.json')
            meta=load(stage/'p3-fixture/fixture.json')
            new=[e for e in events if e[0]>meta['last_seq'] and e[2]=='answer_delta']
            offset=clock['client_before']['offset_child_minus_parent_ns']-clock['server_before']['offset_child_minus_parent_ns']
            row['first_client_after_start_s']=(new[0][1]-offset-state['start'])/1e9 if new else None
        serveroff=clock['server_before']['offset_child_minus_parent_ns']
        start=state['start']-serveroff
        end=min(original['cutoff_ns'],(state['persist_end'] or original['cutoff_ns']+serveroff)-serveroff)
        health=load(case/'health.json')
        selected=[h for h in health if start<=h[0] and h[1]<=end]
        row.update(health_samples=len(selected),health_errors=sum(h[2]!=200 for h in selected),
            health_success_latency_s=describe([(h[1]-h[0])/1e9 for h in selected if h[2]==200]),
            health_cross_boundary_lower_bound_s=[(end-h[0])/1e9 for h in health if start<=h[0]<end<h[1]])
        names=['server-trace.json','clock.json','telemetry.json','health.json','call-counts.json',
               'result.json','adapter.json','saved-prefix.txt','server-guard.json']
        if row['group']=='C':names+=['client-events.json','client-timing.json','client-anomalies.json','client-guard.json','received-prefix.txt']
        traces[row['run_id']]={}
        for name in names:
            path=case/name
            if not path.exists():missing.append(str(path))
            else:traces[row['run_id']][name]=dict(path=str(path),sha256=sha(path))
    for rate in [20,5]:
        for variant in cfg['variants']:
            for group in ('C' if variant=='coalesced' else 'BC'):
                selected=[r for r in rows if (r['rate'],r['variant'],r['group'])==(rate,variant,group)]
                assert len(selected)==3
                timed_labels=sorted(set().union(*(r['timed_calls'] for r in selected)))
                metrics=['production_s','drain_s','consumption_s','heartbeat_delay_p95_s','max_backlog',
                         'persistence_conversation_wait_total_s','persistence_conversation_held_total_s',
                         'sse_conversation_wait_total_s','sse_conversation_held_total_s','capture_p95_s','projection_p95_s',
                         'server_cpu_fraction','server_rss_max_mib','first_adapter_wait_s','adapter_max_age_s',
                         'first_durable_after_start_s','first_client_after_start_s']
                summary=dict(rate=rate,variant=variant,group=group,rounds=3,
                    completed=sum(r['status']=='completed' for r in selected),
                    metrics={k:describe(complete_values(selected,k) if k in {'drain_s','consumption_s'}
                                       else [r[k] for r in selected if r.get(k) is not None]) for k in metrics},
                    count_metrics={k:describe([r['counts'].get(k,0) for r in selected])
                                   for k in sorted(set().union(*(r['counts'] for r in selected)))},
                    timed_calls={k:{field:describe([r['timed_calls'].get(k,{}).get(field,0) for r in selected])
                                    for field in ['calls','inclusive_ns','exclusive_ns']} for k in timed_labels},
                    time_warning='post-window dump of completed/failed same-thread nested calls; not additive wall-clock or CPU time')
                summaries.append(summary)
            if variant!='coalesced':
                b=[r for r in rows if (r['rate'],r['variant'],r['group'])==(rate,variant,'B')]
                c=[r for r in rows if (r['rate'],r['variant'],r['group'])==(rate,variant,'C')]
                for metric in ['drain_s','consumption_s']:
                    comparisons.append(dict(rate=rate,variant=variant,**compare(b,c,metric,'C_vs_B',cfg['thresholds'])))
        c=[r for r in rows if r['rate']==rate and r['variant']=='combined' and r['group']=='C']
        d=[r for r in rows if r['rate']==rate and r['variant']=='coalesced']
        for metric in ['drain_s','consumption_s']:
            comparisons.append(dict(rate=rate,variant='combined C/D',**compare(c,d,metric,'D_vs_C',cfg['thresholds'],correctness=True)))
        for old,new,scope in cfg['comparisons']:
            for group in ('C' if new=='coalesced' else 'BC'):
                for metric in ['drain_s','consumption_s']:
                    a=[r for r in rows if (r['rate'],r['variant'],r['group'])==(rate,old,group)]
                    b=[r for r in rows if (r['rate'],r['variant'],r['group'])==(rate,new,group)]
                    av,bv=complete_values(a,metric),complete_values(b,metric)
                    effect=dict(rate=rate,group=group,before=old,after=new,metric=metric,scope=scope,
                        base=describe(av),new=describe(bv),decision='descriptive' if len(av)==len(bv)==3 else 'not_evaluable')
                    if len(av)==len(bv)==3:
                        delta=statistics.median(av)-statistics.median(bv)
                        effect.update(reduction_s=delta,relative_reduction=delta/statistics.median(av) if statistics.median(av)>0 else None)
                    stage_effects.append(effect)
    destination.mkdir(exist_ok=False)
    write(destination/'runs.json',rows);write(destination/'summary.json',summaries)
    write(destination/'comparisons.json',comparisons);write(destination/'stage-effects.json',stage_effects)
    write(destination/'trace.json',dict(files=traces,missing_trace_files=missing,
        failures=[r for r in raw.values() if r['status']=='failed'],
        integrity_proof=dict(path=str(proof_path),sha256=sha(proof_path)),
        source_differences=cfg['historical_source_differences']))
    keys=['run_id','variant','label','rate','repeat','status','production_s','consumption_s','drain_s',
          'drain_lower_bound_s','saved_prefix_chars','received_prefix_chars','max_backlog','unconsumed_input',
          'heartbeat_delay_p95_s','server_cpu_fraction','server_rss_max_mib','health_errors']
    with (destination/'summary.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,keys,lineterminator='\n');writer.writeheader()
        writer.writerows({k:r.get(k) for k in keys} for r in rows)
    for n in ['config.json','config.sha256']:shutil_copy(stage/n,destination/n)
    assert not missing,missing
    print(json.dumps(dict(formal_rounds=len(rows),completed=sum(r['status']=='completed' for r in rows),
        unfinished=sum(r['status']=='unfinished' for r in rows),summary_cells=len(summaries),missing_trace_files=missing)))


def shutil_copy(source,target):target.write_bytes(source.read_bytes())


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path);parser.add_argument('stage',type=Path);parser.add_argument('destination',type=Path)
    args=parser.parse_args();summarize(args.root,args.stage,args.destination)
