"""Timing observations for interrupted real tasks; no complete-task medians."""
import hashlib
import json
from pathlib import Path
import statistics
import sys


def rows(path):
    return json.loads(path.read_text())


def calibrate(samples, browser=False):
    if browser:
        options = [dict(offset_ms=r['server_ns'] / 1e6 - (r['before'] + r['after']) / 2,
                        uncertainty_ms=(r['after'] - r['before']) / 2) for r in samples]
    else:
        options = [dict(offset_ms=(r['server_ns'] - (r['before_ns'] + r['after_ns']) / 2) / 1e6,
                        uncertainty_ms=(r['after_ns'] - r['before_ns']) / 2e6) for r in samples]
    first = min(options[:7], key=lambda r: r['uncertainty_ms'])
    last = min(options[7:], key=lambda r: r['uncertainty_ms'])
    return dict(before=first, after=last, drift_ms=last['offset_ms'] - first['offset_ms'])


def summarize(root):
    result = {'scope': 'two real tasks with completed model streams; business verification blocked publication', 'cases': {}}
    for label in ('C', 'D'):
        case = root / label
        trace = [json.loads(line) for line in (case / 'trace.jsonl').read_text().splitlines()]
        browser = rows(case / 'browser.json')
        parent_clock = calibrate(rows(case / 'clock.json'))
        browser_clock = calibrate(browser['clocks'], True)
        callbacks = [r for r in trace if r['event'] == 'callback_enter']
        sink = [r for r in trace if r['event'] == 'sink_enter']
        commits = [r for r in trace if r['event'] == 'committed' and r['type'] == 'answer_delta']
        provider = []
        for r in trace:
            if r['event'] == 'provider_line' and r['line'].startswith('data:') and r['line'][5:].strip() != '[DONE]':
                value = json.loads(r['line'][5:])
                if any(c.get('delta', {}).get('content') for c in value.get('choices', [])):
                    provider.append(r)
        first_dom = next(r for r in browser['dom'] if r['text'].strip() and r['text'] != '正在生成答案')
        # Conservative total offset error uses both calibration endpoints and
        # measured drift rather than subtracting unrelated process clocks.
        dom_error = max(browser_clock[k]['uncertainty_ms'] for k in ('before', 'after')) + abs(browser_clock['drift_ms'])
        parent_error = max(parent_clock[k]['uncertainty_ms'] for k in ('before', 'after')) + abs(parent_clock['drift_ms'])
        dom_server_ms = first_dom['at'] + browser_clock['before']['offset_ms']
        last_id = None
        latencies = []
        matches = 0
        http = rows(case / 'http.json')
        commit_times = {r['seq']: r['at_ns'] for r in commits}
        for record in http:
            line = record['line']
            if line.startswith('id: '):
                last_id = int(line[4:])
            elif line.startswith('data: ') and last_id in commit_times:
                payload = json.loads(line[6:])
                if 'content' in payload:
                    # Parent monotonic -> server monotonic via paired samples.
                    corrected = record['at_ns'] + parent_clock['before']['offset_ms'] * 1e6
                    latencies.append((corrected - commit_times[last_id]) / 1e6)
                    matches += 1
        result['cases'][label] = dict(raw_fragments=len(provider), callback_fragments=len(callbacks),
            sink_emissions=len(sink), body_commits=len(commits),
            raw_application_arrival_span_s=(provider[-1]['at_ns'] - provider[0]['at_ns']) / 1e9,
            callback_span_s=(callbacks[-1]['at_ns'] - callbacks[0]['at_ns']) / 1e9,
            first_raw_to_callback_ms=(callbacks[0]['at_ns'] - provider[0]['at_ns']) / 1e6,
            first_callback_to_sink_ms=(sink[0]['at_ns'] - callbacks[0]['at_ns']) / 1e6,
            first_raw_to_commit_ms=(commits[0]['at_ns'] - provider[0]['at_ns']) / 1e6,
            first_raw_to_dom_ms=dom_server_ms - provider[0]['at_ns'] / 1e6,
            observed_partial_body_tail_s=(commits[-1]['at_ns'] - provider[-1]['at_ns']) / 1e9,
            save_to_http_median_ms=statistics.median(latencies) if latencies else None,
            matched_save_http=matches, parent_clock=parent_clock, browser_clock=browser_clock,
            dom_error_bound_ms=dom_error, http_error_bound_ms=parent_error,
            browser_stream_reads=len(browser['reads']), dom_mutations=len(browser['dom']),
            task_status=rows(case / 'terminal.json')['status'], complete_consumption_s=None, complete_drain_s=None)
    physical = [json.loads(line) for line in (root / 'physical-calls.jsonl').read_text().splitlines()]
    reserved = [r for r in physical if r['event'] == 'reserved']
    known = {}
    reservations = {}
    max_held = 0
    for row in physical:
        if row['event'] == 'reserved':
            reservations[row['id']] = row
        elif row['event'] == 'usage' and isinstance(row.get('usage'), dict):
            total = row['usage'].get('total_tokens')
            if type(total) is int and total >= 0:
                assert row['id'] not in known or known[row['id']] == total
                known[row['id']] = total
        held = sum(known.get(key, value['reserved_tokens']) for key, value in reservations.items())
        assert all(known.get(key, value['reserved_tokens']) <= value['reserved_tokens'] for key, value in reservations.items())
        assert held <= 400000 and held * 33 <= 10000000 and len(reservations) <= 24
        max_held = max(held, max_held)
    result['budget'] = dict(model_requests=sum(r['kind'] == 'model' for r in reserved),
        embedding_requests=sum(r['kind'] == 'embedding' for r in reserved),
        original_epoch_requests=11, followup_requests=len(reserved) - 11,
        known_receipts=len(known), accounted_tokens=held, accounted_cny_at_reserve_rate=held * 33 / 1e6,
        maximum_held_tokens=max_held, maximum_held_cny=max_held * 33 / 1e6,
        unknown_reservations=sum(key not in known for key in reservations), actual_billed_cny='unknown',
        every_ledger_prefix_within_original_caps=True)
    result['verification'] = rows(root / 'verification.json')
    (root / 'summary.json').open('x').write(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    summarize(Path(sys.argv[1]))
