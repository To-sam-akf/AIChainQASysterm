"""Summarize verified P13 replay, excluding censored runs from medians."""
import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import statistics


def stats(values):
    values = [v for v in values if v is not None]
    return dict(n=len(values),median=statistics.median(values) if values else None,
        min=min(values) if values else None,max=max(values) if values else None)


def quantile(values, p):
    return sorted(values)[max(0,math.ceil(len(values)*p)-1)] if values else None


def summarize(stage, destination):
    completed = list((stage/'runs').glob('*/execution-complete.json'))
    assert len(completed) == 1
    run = completed[0].parent
    assert json.loads((run/'verification.json').read_text())['status'] == 'passed'
    derived = json.loads((run/'derived-runs.json').read_text())
    raw = {r['run_id']:r for r in json.loads((run/'runs.json').read_text())}
    cfg = json.loads((stage/'config.json').read_text())
    rows = []
    traces = {}
    for row in derived:
        case = run/row['run_id']
        original = raw[row['run_id']]
        state = original['state_at_cutoff']
        trace = json.loads((case/'server-trace.json').read_text())
        counts = json.loads((case/'call-counts.json').read_text())['observed_through_dump']
        adapter = json.loads((case/'adapter.json').read_text())
        clock = json.loads((case/'clock.json').read_text())
        events = json.loads((case/'client-events.json').read_text())
        # All timestamps below are translated into the server clock domain.
        relative = clock['client_before']['offset_child_minus_parent_ns'] - clock['server_before']['offset_child_minus_parent_ns']
        meta = json.loads((stage/'p3-fixture/fixture.json').read_text())
        received = [e for e in events if e[0]>meta['last_seq'] and e[2]=='answer_delta']
        durable = [e for e in trace['durable'] if e[2]=='answer_delta']
        emissions = trace['coalescer']
        accepted = adapter['accepted_fragments']
        row.update(label='D' if row['variant']=='candidate' else 'C',counts=counts,adapter=adapter,
            planned_fragments=cfg['fragments'],accepted_raw_fragments=accepted,
            first_durable_after_start_s=(durable[0][1]-state['start'])/1e9 if durable else None,
            first_client_after_start_s=(received[0][1]-relative-state['start'])/1e9 if received else None,
            first_adapter_wait_s=emissions[0][4] if emissions else None,
            adapter_emission_age_p95_s=quantile([e[4] for e in emissions],.95),
            adapter_emission_age_max_s=max([e[4] for e in emissions],default=None),
            adapter_raw_per_emission=accepted/adapter['emitted_events'] if adapter['emitted_events'] else None,
            call_density_per_planned_raw={k:v/cfg['fragments'] for k,v in counts.items()},
            call_density_per_accepted_raw={k:v/accepted for k,v in counts.items()} if accepted else {},
            counter_boundary='post-measurement dump inclusive; may contain post-cutoff work; not exclusive time',
            adapter_timing_boundary='first raw accepted into adapter to emit start; emit/sink cost separate')
        # Keep requests crossing the persistence-window boundary censored.
        serveroff = clock['server_before']['offset_child_minus_parent_ns']
        start = state['start']-serveroff
        end = min(original['cutoff_ns'],(state['persist_end'] or original['cutoff_ns']+serveroff)-serveroff)
        health = json.loads((case/'health.json').read_text())
        selected = [h for h in health if start<=h[0] and h[1]<=end]
        row.update(health_n=len(selected),health_errors=sum(h[2]!=200 for h in selected),
            health_latency_p95_s=quantile([(h[1]-h[0])/1e9 for h in selected if h[2]==200],.95),
            health_cross_boundary_lower_bound_s=[(end-h[0])/1e9 for h in health if start<=h[0]<end<h[1]])
        rows.append(row)
        traces[row['run_id']] = {name:dict(path=str(case/name),sha256=hashlib.sha256((case/name).read_bytes()).hexdigest())
            for name in ['server-trace.json','client-events.json','clock.json','telemetry.json','health.json',
                         'call-counts.json','result.json','adapter.json','received-prefix.txt','saved-prefix.txt']}
    summaries = []
    comparisons = []
    keys = ['production_s','drain_s','consumption_s','heartbeat_delay_p95_s','capture_p95_s',
            'projection_p95_s','sse_conversation_held_total_s','persistence_conversation_wait_total_s',
            'persistence_conversation_held_total_s','server_cpu_fraction','server_rss_max_mib','max_backlog',
            'first_durable_after_start_s','first_client_after_start_s','first_adapter_wait_s',
            'adapter_emission_age_p95_s','adapter_emission_age_max_s','health_latency_p95_s']
    for rate in [20,5]:
        for label in ['C','D']:
            selected = [r for r in rows if r['rate']==rate and r['label']==label]
            summaries.append(dict(rate=rate,label=label,rounds=len(selected),
                completed=sum(r['status']=='completed' for r in selected),
                metrics={k:stats([r.get(k) for r in selected]) for k in keys},
                counts={k:stats([r['counts'].get(k,0) for r in selected]) for k in sorted(set().union(*(r['counts'] for r in selected)))},
                adapters=[r['adapter'] for r in selected]))
        for metric in ['drain_s','consumption_s']:
            c = [r[metric] for r in rows if r['rate']==rate and r['label']=='C' and r['status']=='completed' and r.get(metric) is not None]
            d = [r[metric] for r in rows if r['rate']==rate and r['label']=='D' and r['status']=='completed' and r.get(metric) is not None]
            decision = dict(rate=rate,metric=metric,complete_n=[len(c),len(d)])
            if len(c)!=3 or len(d)!=3:
                decision.update(decision='not_evaluable',reason='three complete repetitions per group required; censored bounds excluded')
            else:
                cm,dm = statistics.median(c),statistics.median(d)
                delta = cm-dm
                ratio = delta/cm if cm>0 else None
                overlap = max(0,min(max(c),max(d))-max(min(c),min(d)))
                width = min(max(c)-min(c),max(d)-min(d))
                heavy = overlap/width>=.5 if width>0 else min(c)==max(c)==min(d)==max(d)
                decision.update(decision='candidate' if ratio is not None and ratio>=.30 and delta>=1 else 'not_met',
                    absolute_reduction_s=delta,relative_reduction=ratio,C_range=[min(c),max(c)],D_range=[min(d),max(d)],
                    heavy_overlap=heavy,followup='more repetitions required' if heavy else None)
            comparisons.append(decision)
    destination.mkdir(parents=True,exist_ok=False)
    for name,value in [('runs.json',rows),('summary.json',summaries),('comparisons.json',comparisons),('trace-index.json',traces)]:
        (destination/name).write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
    flatkeys = ['run_id','phase','label','rate','repeat','status','production_s','drain_s','drain_lower_bound_s',
                'consumption_s','saved_prefix_chars','received_prefix_chars','accepted_raw_fragments',
                'first_client_after_start_s','first_adapter_wait_s','heartbeat_delay_p95_s','health_n','health_errors']
    with (destination/'summary.csv').open('w',newline='') as f:
        writer = csv.DictWriter(f,flatkeys,lineterminator='\n')
        writer.writeheader()
        writer.writerows({k:r.get(k) for k in flatkeys} for r in rows)
    for name in ['config.json','config.sha256']:
        (destination/name).write_bytes((stage/name).read_bytes())
    print(json.dumps(dict(rounds=len(rows),completed=sum(r['status']=='completed' for r in rows),comparisons=comparisons)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',type=Path)
    parser.add_argument('destination',type=Path)
    args = parser.parse_args()
    summarize(args.stage,args.destination)
