"""Extra immutable-prefix/state checks and metric-specific observed-window facts."""
import hashlib
import json
from pathlib import Path
import statistics
import sys

root = Path(sys.argv[1])
repo = Path(__file__).resolve().parents[3]
out = repo / 'plan/archive/remediation-p7/results'
series = Path(json.loads((root / 'formal-complete.json').read_text())['series'])
rows = json.loads((out / 'counts-progress.json').read_text())
meta = json.loads((root / 'p3-fixture/fixture.json').read_text())
seed = json.loads((root / 'p3-fixture/seed' / ('conversation_' + meta['conversation_id'] + '.json')).read_text())['turns'][0]
checks = []
for row in rows:
    case = series / row['run_id']
    saved = json.loads((case / 'conversations' / ('conversation_' + meta['conversation_id'] + '.json')).read_text())['turns'][0]
    expected = {**seed['research'], 'revision': saved['research']['revision']}
    assert saved['research'] == expected, row['run_id']
    assert saved['events'][:len(seed['events'])] == seed['events']
    added = saved['events'][len(seed['events']):]
    assert len({event['event_id'] for event in saved['events']}) == len(saved['events'])
    assert all(event['attempt_id'] == seed['research']['attempt_id'] for event in added)
    deltas = [event for event in added if event['type'] == 'answer_delta']
    assert all(event['generation_id'] == meta['generation_id'] for event in deltas)
    assert saved['research']['revision'] - seed['research']['revision'] == len(deltas)
    assert all(event['revision'] > seed['research']['revision'] for event in added)
    checks.append({'run_id': row['run_id'], 'unchanged_research_except_revision': True,
                   'event_ids_attempt_generation_and_prefix': True,
                   'confirmed_chars_at_cutoff': row['saved_at_measurement_end_chars'],
                   'visible_chars_at_dump': row['saved_prefix_chars']})

observations = []
for rate in [20, 5]:
    for group in 'BC':
        for variant in ['baseline', 'candidate']:
            chosen = [r for r in rows if (r['phase'], r['rate'], r['group'], r['variant']) == ('full_replay', rate, group, variant)]
            observations.append({'rate': rate, 'group': group, 'variant': variant,
                'completed': sum(r['status'] == 'completed' for r in chosen),
                'confirmed_chars_at_cutoff': [r['saved_at_measurement_end_chars'] for r in chosen],
                'visible_chars_at_dump': [r['saved_prefix_chars'] for r in chosen],
                'heartbeat_p95_s_all_observed_windows': [r['heartbeat_delay_p95_s'] for r in chosen],
                'heartbeat_p95_median_all_windows': statistics.median(r['heartbeat_delay_p95_s'] for r in chosen)})

def tree(directory):
    return {str(p.relative_to(directory)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}
protected = json.loads((root / 'protected-before.json').read_text())
for directory, before in protected.items():
    assert tree(Path(directory)) == before, directory
pins = json.loads((root / 'p8-source-pins-final.json').read_text())
assert all(hashlib.sha256((repo / name).read_bytes()).hexdigest() == digest for name, digest in pins.items())
result = {'status': 'passed', 'rounds': checks, 'full_observed_windows': observations,
    'protected_files': sum(map(len, protected.values())), 'protected_hashes_unchanged': True,
    'final_p8_source_unchanged': True,
    'counts_boundary': 'counts.mark_start after start command, before producer; setup excluded; snapshot through dump includes cutoff-to-termination work',
    'durability_boundary': 'confirmed progress only from returned writes before cutoff; raw visible dump suffix is not confirmation of fsync or power-loss durability',
    'heartbeat_boundary': 'all observed windows, including unfinished; summary.json heartbeat aggregates use completed runs only',
    'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
(out / 'additional-integrity.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
print(json.dumps({'status': 'passed', 'rounds': len(checks), 'protected_files': result['protected_files']}))
