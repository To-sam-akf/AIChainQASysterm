"""Summarize a verified, isolated p7 series without mixing phases/censored times."""
import argparse
import hashlib
import json
import statistics
from pathlib import Path


def load(path):
    return json.loads(path.read_text())


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def main(root, series, destination):
    destination.mkdir(parents=True, exist_ok=True)
    raw = {r['run_id']: r for r in load(series / 'runs.json')}
    rows = load(series / 'derived-runs.json')
    meta = load(root / 'p3-fixture/fixture.json')
    frames = [json.loads(line) for line in (root / 'p3-fixture/fragments.jsonl').read_text().splitlines()]
    boundaries = {0: 0}
    total = 0
    for i, frame in enumerate(frames, 1):
        total += len(frame['content']); boundaries[total] = i
    index = []
    for row in rows:
        case = series / row['run_id']
        counters = load(case / 'call-counts.json')['observed_through_dump']
        row['calls'] = counters
        row['saved_at_dump_fragments'] = boundaries[row['saved_prefix_chars']]
        row['saved_at_measurement_end_fragments'] = boundaries[row['saved_at_measurement_end_chars']]
        commits = counters.get('TaskResearchRuntime.commit.completed', 0)
        row['counts_scope'] = 'whole instrumented lifecycle through dump; C includes SSE; cutoff progress separate'
        row['per_completed_commit'] = {k: v / commits for k, v in counters.items() if commits and (k.endswith('.started') or k.endswith('.read_bytes'))}
        row['per_produced_fragment'] = {k: v / row['enqueued'] for k, v in counters.items() if row['enqueued'] and (k.endswith('.started') or k.endswith('.read_bytes'))}
        index.append({'run_id': row['run_id'], 'phase': row['phase'], 'variant': row['variant'], 'directory': str(case),
            'files': {p.name: {'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'bytes': p.stat().st_size}
                      for p in sorted(case.iterdir()) if p.is_file() and p.suffix in {'.json', '.log'} }})
    pairs = []
    aggregates = []
    for phase in ['short_replay', 'full_replay']:
        for rate in [20, 5]:
            for group in 'BC':
                for repeat in [1, 2, 3]:
                    chosen = {r['variant']: r for r in rows if (r['phase'], r['rate'], r['group'], r['repeat']) == (phase, rate, group, repeat)}
                    assert set(chosen) == {'baseline', 'candidate'}
                    pairs.append({'phase': phase, 'rate': rate, 'group': group, 'repeat': repeat,
                                  **{v: {'run_id': r['run_id'], 'status': r['status'], 'enqueued': r['enqueued'],
                                    'saved_at_measurement_end_fragments': r['saved_at_measurement_end_fragments'],
                                    'saved_prefix_chars': r['saved_prefix_chars'], 'calls': r['calls']} for v, r in chosen.items()}})
                for variant in ['baseline', 'candidate']:
                    chosen = [r for r in rows if (r['phase'], r['rate'], r['group'], r['variant']) == (phase, rate, group, variant)]
                    complete = [r for r in chosen if r['status'] == 'completed' and r['persistence_complete'] and (group == 'B' or r.get('http_complete'))]
                    aggregate = dict(phase=phase, rate=rate, group=group, variant=variant,
                                     attempted=len(chosen), completed=len(complete), unfinished=sum(r['status'] == 'unfinished' for r in chosen))
                    for field in ['drain_s', 'consumption_s', 'heartbeat_delay_p95_s']:
                        values = [r[field] for r in complete if r.get(field) is not None]
                        aggregate[field] = {'n': len(values), 'median': statistics.median(values), 'min': min(values), 'max': max(values)} if values else None
                    aggregates.append(aggregate)
    write(destination / 'config.json', load(root / 'config.json'))
    write(destination / 'trace-index.json', {'execution_root': str(root), 'series': str(series), 'rounds': index})
    write(destination / 'counts-progress.json', rows)
    write(destination / 'paired-counts.json', pairs)
    write(destination / 'summary.json', {'phase': 'p7', 'rounds': len(rows), 'aggregates': aggregates,
        'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'completion_policy': 'censored timings excluded; unfinished prefix/counts retained; short/full separated'})
    write(destination / 'verification.json', load(series / 'verification.json'))
    (destination / 'config.sha256').write_text(hashlib.sha256((destination / 'config.json').read_bytes()).hexdigest() + '  config.json\n')
    print(json.dumps({'rounds': len(rows), 'destination': str(destination)}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path); parser.add_argument('series', type=Path); parser.add_argument('destination', type=Path)
    args = parser.parse_args(); main(args.root, args.series, args.destination)
