"""Validate AI grading against source text and publish conditional dev estimates."""
import collections
import copy
import csv
import hashlib
import json
from pathlib import Path
import statistics
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from aika.hybrid_eval.scoring import aggregate, score_retrieval

OUT = ROOT/'docs/hr04/final'


def read(path):
    return json.loads(Path(path).read_text())


def write(name, obj):
    with (OUT/name).open('x') as stream:
        stream.write(json.dumps(obj, ensure_ascii=False, indent=2)+'\n')


def lines(name, rows):
    with (OUT/name).open('x') as stream:
        stream.write(''.join(json.dumps(row, ensure_ascii=False)+'\n' for row in rows))


def locate(text, quote):
    if not isinstance(quote, str) or len(quote.strip()) < 8:
        return None
    start = text.find(quote)
    if start >= 0:
        return {'start': start, 'end': start+len(quote), 'actual_quote': quote, 'method': 'exact'}
    chars, offsets = [], []
    for index, char in enumerate(text):
        for c in unicodedata.normalize('NFKC', char):
            if not c.isspace():
                chars.append(c); offsets.append(index)
    needle = ''.join(c for c in unicodedata.normalize('NFKC', quote) if not c.isspace())
    start = ''.join(chars).find(needle)
    if not needle or start < 0:
        return None
    a, b = offsets[start], offsets[start+len(needle)-1]+1
    return {'start': a, 'end': b, 'actual_quote': text[a:b], 'method': 'whitespace_NFKC_with_original_offsets'}


def complete_numeric_anchor(anchor, text):
    # Frozen compound numeric facts cannot gain full credit from a table that
    # contains only the current-period amount, or revenue instead of its share.
    compact = ''.join(c for c in unicodedata.normalize('NFKC', text) if not c.isspace()).replace(',', '')
    required = {
        'E18': ['37456518745.90', '22885756727.93', '42.61%', '34.65%'],
        'E20': ['3448477492.62', '56.83%'],
        'E22': ['1955560000.00', '5.10%'],
        'E23': ['37456518745.90', '22885756727.93', '单位:元'],
    }.get(anchor, [])
    return all(value in compact for value in required)


def main():
    import sqlite3
    originals = [json.loads(s) for s in (ROOT/'docs/hr03/bound-v2/cases.private.jsonl').read_text().splitlines()]
    cases = {c['case_id']: copy.deepcopy(c) for c in originals}
    mapping = read(ROOT/'docs/hr02/prepared-v2/tasks.private-map.json')
    traces = [read(p) for folder in [ROOT/'docs/hr04/run-v1/traces', OUT/'traces'] for p in folder.glob('*.json')]
    assert len(traces) == 60 and all(t['status'] == 'ok' for t in traces)
    assert len({(t['request_id'], t['variant']) for t in traces}) == 60
    audit, unresolved, calibration = [], [], []
    with sqlite3.connect((ROOT/'docs/hr03/runtime/corpus-v3.sqlite').as_uri()+'?mode=ro', uri=True) as db:
        for case in originals:
            result = read(OUT/'judgments'/(case['case_id']+'.json'))
            parsed = json.loads(result['raw_content'])
            items = parsed['judgments']
            counts = collections.Counter(x['id'] for x in items)
            predicted = {}
            for item in items:
                ident = item['id']
                if ident not in result['private_page_map'] or counts[ident] != 1:
                    raise ValueError('unknown/duplicate judgment ID')
                chunk_id = result['private_page_map'][ident]
                page = json.loads(db.execute('SELECT body FROM pages WHERE chunk_id=?', (chunk_id,)).fetchone()[0])
                if type(item.get('grade')) is not int or item['grade'] not in (0, 1, 2):
                    raise ValueError('invalid relevance grade')
                matches, anchors, errors, partial_matches = [], [], [], []
                for match in item.get('matches', []):
                    anchor = match.get('anchor_id')
                    quotes = match.get('quotes', [])
                    if isinstance(quotes, str):
                        quotes = [quotes]
                    spans = [locate(page['text'], q) for q in quotes]
                    if anchor not in case['anchors'] or not spans or any(s is None for s in spans):
                        errors.append({'anchor_id': anchor, 'quotes': quotes, 'reason': 'unknown anchor or quote not locatable'})
                    elif not complete_numeric_anchor(anchor, page['text']):
                        partial_matches.append({'anchor_id': anchor, 'reason': 'source page lacks all fields of frozen compound numeric anchor'})
                    else:
                        anchors.append(anchor)
                        matches.append({'anchor_id': anchor, 'spans': spans})
                grade = 1 if item['grade'] == 2 and partial_matches and not anchors and not errors else item['grade']
                valid = not errors and ((grade == 2 and bool(anchors)) or (grade != 2 and not anchors))
                row = {'case_id': case['case_id'], 'chunk_id': chunk_id, 'grade': grade,
                    'anchor_ids': sorted(set(anchors)), 'contradiction': bool(item.get('contradiction')),
                    'reason': item.get('reason'), 'source_report': page['report_id'], 'physical_page': page['physical_page'],
                    'validated_matches': matches, 'partial_numeric_matches_excluded': partial_matches,
                    'original_model_grade': item['grade'], 'quote_validation_passed': valid,
                    'judgment_basis': 'model_assisted_unconfirmed', 'independent_human_review': False}
                audit.append(row)
                if not valid:
                    unresolved.append({**row, 'errors': errors})
                else:
                    predicted[chunk_id] = row
                    if chunk_id not in case['judgments']:
                        cases[case['case_id']]['judgments'][chunk_id] = {
                            'grade': row['grade'], 'anchor_ids': row['anchor_ids'],
                            'contradiction': row['contradiction'], 'judgment_basis': 'model_assisted_unconfirmed'}
            if set(counts) != set(result['private_page_map']):
                raise ValueError('judge omitted pages')
            for chunk_id, human in case['judgments'].items():
                prediction = predicted.get(chunk_id)
                calibration.append({'case_id': case['case_id'], 'chunk_id': chunk_id,
                    'known_grade': human['grade'], 'model_grade': prediction['grade'] if prediction else None,
                    'grade_agrees': bool(prediction and prediction['grade'] == human['grade']),
                    'required_known_anchor_ids': human['anchor_ids'],
                    'model_anchor_ids': prediction['anchor_ids'] if prediction else [],
                    'original_judgment_retained': True})
            selected = {p['chunk_id'] for t in traces if mapping[t['request_id']]['case_id'] == case['case_id'] for p in t['evidence']}
            cases[case['case_id']]['judgment_pool_status'] = 'complete' if selected <= cases[case['case_id']]['judgments'].keys() else 'pending'
            cases[case['case_id']]['notes'] = 'Final-evidence union pooled; original judgments retained; new labels AI-assisted and not human confirmed.'
    lines('judgment-audit.jsonl', audit)
    write('unresolved.json', unresolved)
    write('calibration.json', {'known_positive_pairs': len(calibration),
        'grade_agreements': sum(c['grade_agrees'] for c in calibration), 'details': calibration,
        'limits': 'Hidden existing positives only; not a held-out semantic or negative calibration set.'})
    lines('cases.model-labeled.private.jsonl', cases.values())
    scored, resources = [], []
    for t in traces:
        cid = mapping[t['request_id']]['case_id']
        score = score_retrieval(cases[cid], [p['chunk_id'] for p in t['evidence']], k=6)
        score.update(variant=t['variant'], label_basis='model_assisted_unconfirmed', independent_human_review=False)
        score['status'] = 'provisional'
        for metric in score['metrics'].values():
            if metric['status'] != 'not_applicable':
                metric['status'] = 'provisional'
                metric['reason'] = 'Point estimate conditional on AI labels; not independently human confirmed.'
        scored.append(score)
        resources.append({'case_id': cid, 'variant': t['variant'], 'batch': t['job']['batch'],
            'retrieval_seconds': t['elapsed_seconds'], 'context_bytes': t['context_bytes'],
            'context_tokens_offline': t['context_tokens_offline'], 'returned_pages': len(t['evidence']),
            'initialization_seconds': sum(x['elapsed_seconds'] for x in t.get('provider_initializations', [])),
            'chat_estimated_usd': sum(c.get('model_metadata', {}).get('estimated_usd', 0) for c in t['calls'] if c['channel'] == 'H')})
    variants = {}
    for variant in ['HR_B', 'HR_V', 'HR_BV', 'HR_BVH', 'HR_BVG', 'HR_FULL']:
        rows = [s for s in scored if s['variant'] == variant]
        res = [s for s in resources if s['variant'] == variant]
        variants[variant] = {'quality': aggregate(rows), 'resources': {
            'median_retrieval_seconds': statistics.median(x['retrieval_seconds'] for x in res),
            'mean_context_tokens_offline': statistics.mean(x['context_tokens_offline'] for x in res),
            'mean_context_bytes': statistics.mean(x['context_bytes'] for x in res),
            'remote_chat_estimated_usd': sum(x['chat_estimated_usd'] for x in res),
            'returned_pages_mean': statistics.mean(x['returned_pages'] for x in res)}}
    comparisons = []
    for a, b in [('HR_BV', 'HR_B'), ('HR_BV', 'HR_V'), ('HR_BVH', 'HR_BV'), ('HR_BVG', 'HR_BV'),
                 ('HR_FULL', 'HR_BVH'), ('HR_FULL', 'HR_BVG')]:
        pairs = []
        for cid in cases:
            x = next(s for s in scored if s['case_id'] == cid and s['variant'] == a)
            y = next(s for s in scored if s['case_id'] == cid and s['variant'] == b)
            field = 'evidence_recall' if cases[cid]['coverage_scope'] == 'full' else 'answerable_part_evidence_recall'
            pairs.append({'case_id': cid, 'scope': cases[cid]['coverage_scope'],
                'recall_difference': x['metrics'][field]['value']-y['metrics'][field]['value']
                    if x['metrics'][field]['value'] is not None and y['metrics'][field]['value'] is not None else None})
        values = [p['recall_difference'] for p in pairs if p['recall_difference'] is not None]
        comparisons.append({'treatment': a, 'control': b, 'pairs': pairs,
            'mean_answerable_evidence_recall_difference': statistics.mean(values) if values else None,
            'improved': sum(v > 1e-9 for v in values), 'tied': sum(abs(v) <= 1e-9 for v in values),
            'regressed': sum(v < -1e-9 for v in values), 'unresolved_pairs': 10-len(values)})
    ledger = [json.loads(s) for s in (OUT/'stage-calls.jsonl').read_text().splitlines()]
    finished = [x for x in ledger if x['event'] == 'finished']
    cost = {'stage_estimated_peak_usd': sum(x.get('estimated_usd', 0) for x in finished),
        'retrieval_estimated_peak_usd': sum(x.get('estimated_usd', 0) for x in finished if not x['job_id'].startswith('judge-')),
        'grading_estimated_peak_usd': sum(x.get('estimated_usd', 0) for x in finished if x['job_id'].startswith('judge-')),
        'request_attempts': sum(x['event'] == 'reserved' for x in ledger),
        'total_prompt_tokens': sum(x.get('usage', {}).get('prompt_tokens', 0) for x in finished),
        'total_completion_tokens': sum(x.get('usage', {}).get('completion_tokens', 0) for x in finished),
        'actual_billed_usd': None, 'hard_cap_usd': 1}
    summary = {'scope': 'Completed 10-dev-query six-strategy retrieval comparison; AI-assisted relevance labels, zero new human reviews.',
        'tasks': 60, 'queries': 10, 'independent_fact_groups': 4, 'k': 6, 'context_budget_bytes': 32000,
        'variants': variants, 'cost': cost, 'unresolved_judgments': len(unresolved),
        'formal_independent_test': False, 'full_agent_or_answer_generation': False,
        'grading_basis': 'model_assisted_unconfirmed', 'new_human_reviews': 0}
    lines('scores.jsonl', scored); lines('resources.jsonl', resources)
    write('summary.json', summary); write('paired-comparisons.json', comparisons)
    with (OUT/'metrics.csv').open('x') as stream:
        fields = ['variant', 'full_recall', 'partial_recall', 'complete_evidence', 'direct_precision', 'mean_context_tokens', 'median_retrieval_seconds']
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
        for variant, item in variants.items():
            m, r = item['quality']['metrics'], item['resources']
            writer.writerow({'variant': variant, 'full_recall': m['evidence_recall']['mean'],
                'partial_recall': m['answerable_part_evidence_recall']['mean'], 'complete_evidence': m['complete_evidence']['mean'],
                'direct_precision': m['direct_precision']['mean'], 'mean_context_tokens': r['mean_context_tokens_offline'],
                'median_retrieval_seconds': r['median_retrieval_seconds']})
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
