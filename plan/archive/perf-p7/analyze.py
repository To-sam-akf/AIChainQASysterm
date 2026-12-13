"""Read-only P4/P5/P6 cost attribution. No historical artifact is modified."""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path


def dump(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def csvwrite(path, rows):
    with path.open('w', newline='') as f:
        writer = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
        writer.writeheader()
        writer.writerows(rows)


def analyze(root, out):
    ranks, counters, pins = [], [], []
    for phase in ['p4-1796627038872483337', 'p5-1796632584156676017', 'p6-1796654032021458733']:
        for case in sorted((root/'runs'/phase).iterdir()):
            if not case.is_dir() or not (case/'result.json').exists():
                continue
            result = json.loads((case/'result.json').read_bytes())
            if result['phase'] != 'formal' or result['group'] == 'A':
                continue
            base = dict(phase=phase, run_id=case.name, group=result['group'], rate=result['rate'])
            counts = dict(base)
            if phase.startswith('p4'):
                trace = case/'trace.jsonl'
                # Recompute exclusive against all completed direct children; leave unfinished spans out.
                spans, children = {}, defaultdict(int)
                totals = defaultdict(lambda: [0, 0, 0, 0])
                h = hashlib.sha256()
                counts.update(file_read_bytes=0, file_reads=0, object_reads=0, verify=0,
                              commits=0, fsync=0, lock_wait_s=0.0, pending_spans=0, object_read_bytes=0, session_read_bytes=0, temporary_read_bytes=0)
                with trace.open('rb') as f:
                    for line_no, line in enumerate(f, 1):
                        h.update(line)
                        row = json.loads(line)
                        if row['kind'] == 'span':
                            if 'end_ns' not in row:
                                counts['pending_spans'] += 1
                                continue
                            duration = row['end_ns'] - row['ts_ns']
                            assert duration == row['inclusive_ns']
                            spans[row['span_id']] = (row['name'], duration, row['parent_id'], row['thread'], row['task_id'], row['ts_ns'], row['end_ns'], line_no)
                            children[row['parent_id']] += duration
                            name = row['name']
                            if name == 'file.read':
                                counts['file_reads'] += 1
                                counts['file_read_bytes'] += row['bytes']
                                if '/objects/' in row['path']: counts['object_read_bytes'] += row['bytes']
                                elif row['path'].endswith('.tmp'): counts['temporary_read_bytes'] += row['bytes']
                                else: counts['session_read_bytes'] += row['bytes']
                            for key, label in [('object_reads','workspace.read'), ('verify','workspace.verify'), ('commits','store.commit_research_transition')]:
                                counts[key] += name == label
                            counts['fsync'] += name in ['file.fsync', 'directory.fsync']
                        elif row['kind'] == 'lock_acquire' and row['depth_before'] == 0:
                            counts['lock_wait_s'] += row['wait_ns']/1e9
                for sid, (name, duration, parent, thread, task, start, end, line_no) in spans.items():
                    if parent in spans:
                        p = spans[parent]
                        assert (thread, task) == (p[3], p[4]) and p[5] <= start <= end <= p[6]
                    exclusive = duration - children[sid]
                    assert exclusive >= 0
                    vals = totals[name]
                    vals[0] += 1; vals[1] += duration; vals[2] += exclusive
                    if not vals[3]: vals[3] = line_no
                for name, vals in totals.items():
                    ranks.append(dict(base, name=name, count=vals[0], inclusive_s=vals[1]/1e9,
                                      exclusive_s=vals[2]/1e9, trace=str(trace), locator=f'line {vals[3]} (all matching name spans)', scope='whole trace; all recorded B work including tail', semantics='all instrumented direct children removed'))
                counts['scope'] = 'whole raw trace including tail; not paired with P6'
                pins.append(dict(path=str(trace), sha256=h.hexdigest()))
            else:
                trace = case/'server-trace.json'
                raw = trace.read_bytes(); data = json.loads(raw)
                pins.append(dict(path=str(trace), sha256=hashlib.sha256(raw).hexdigest()))
                start = result['state_at_cutoff']['start']
                clock = json.loads((case/'clock.json').read_bytes())
                end = result['state_at_cutoff']['persist_end'] or result['cutoff_ns'] + clock['server_before']['offset_child_minus_parent_ns']
                locks = [v for v in data['locks'] if v[5] == 0 and start <= v[2] <= end]
                counts.update(scope='production start to measurement end; completed calls only',
                              lock_wait_s=sum(v[3]-v[2] for v in locks if v[3] and v[3] <= end)/1e9,
                              pending_locks=sum(not v[3] or v[3]>end for v in locks),
                              file_read_bytes=None, file_reads=None, object_reads=None)
                if 'costs' not in data:
                    counts.update(verify=None, commits=None, fsync=None, missing='P5 has no selected cost or byte instrumentation')
                else:
                    costs = {v[0]:v for v in data['costs']}
                    child = defaultdict(int)
                    for v in costs.values():
                        if v[1] is not None and v[5]:
                            p = costs[v[1]]
                            assert p[2] == v[2] and p[4] <= v[4] and (not p[5] or v[5] <= p[5])
                            child[v[1]] += v[5]-v[4]
                    for v in costs.values():
                        if v[5]: assert v[6] == v[5]-v[4]-child[v[0]] >= 0
                    selected = [(i,v) for i,v in enumerate(data['costs']) if start <= v[4] <= v[5] <= end and v[5]]
                    counts.update(verify=0, commits=0, fsync=0, pending_spans=sum(start<=v[4]<=end and (not v[5] or v[5]>end) for v in costs.values()), missing='P6 does not trace reads/bytes; no inferred counts reported as observed')
                    groups = defaultdict(list)
                    for i,v in selected: groups[(v[2],v[3])].append((i,v))
                    for (actor,name), items in groups.items():
                        ranks.append(dict(base, actor=actor, name=name, count=len(items), inclusive_s=sum(v[5]-v[4] for i,v in items)/1e9,
                                          exclusive_s=sum(v[6] for i,v in items)/1e9, trace=str(trace), locator=f'costs[{items[0][0]}], span_id={items[0][1][0]}; filter actor/name and window', scope=counts['scope'], semantics='only five selected boundaries removed; residual includes uninstrumented children and waits'))
                        for key,label in [('verify','workspace.verify'),('commits','store.commit'),('fsync','fsync')]: counts[key] += len(items) if name==label else 0
            counters.append(counts)
            print(phase, case.name, flush=True)
    meta = json.loads((root/'p3-fixture/fixture.json').read_bytes())
    seed = root/'p3-fixture/seed'
    state = json.loads((seed/f"conversation_{meta['conversation_id']}.json").read_bytes())['turns'][0]['research']
    refs = {h for a in state['manifest'].values() for h in [a['content_hash'], a.get('original_object_hash')] if h}
    object_bytes = sum((seed/'workspaces'/meta['conversation_id']/meta['task_id']/'objects'/(h+'.json')).stat().st_size for h in refs)
    for row in counters:
        if row['phase'].startswith('p6'):
            row['object_reads_lower_bound_inferred'] = row['verify']*len(refs)
            row['object_read_bytes_lower_bound_inferred'] = row['verify']*object_bytes
            row['inference'] = 'completed verify * immutable P3 closure; excludes pending and all other reads; not direct I/O observation'
    csvwrite(out/'cost-ranking.csv', sorted(ranks, key=lambda r:(r['phase'],r['run_id'],-r['exclusive_s'])))
    csvwrite(out/'counters.csv', counters)
    dump(out/'historical-trace-pins.json', pins)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path('/tmp/aika-stream-perf-yUs0ZU'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    analyze(args.root, args.out)
