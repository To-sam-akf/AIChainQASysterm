"""Validate the R02 local availability ledger and proposed human review scope.

Run with system Python from this worktree; no services or file writes.
Checks must be refreshed in a new round when reports or annotations change.
This cannot certify PDF truth, semantic support, or human approval.
"""
import csv
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/hr01'
ROUND = OUT / 'rounds/r02'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def local(name):
    path = (ROOT / name).resolve()
    assert path.is_relative_to(ROOT), name
    return path


def read_json(path):
    return json.loads(path.read_text())


def main():
    cases = [json.loads(s) for s in (OUT / 'cases.jsonl').read_text().splitlines()]
    by_case = {c['case_id']: c for c in cases}
    evidence = read_json(OUT / 'evidence.json')['evidence']
    by_evidence = {e['evidence_id']: e for e in evidence}
    manifest = list(csv.DictReader(local('data/metadata/reports_manifest.csv').open()))
    by_report = {r['report_id']: r for r in manifest}
    requests = read_json(ROUND / 'source-requests.json')
    audit = read_json(ROUND / 'audit.json')
    scope = read_json(ROUND / 'review-scope.json')
    human = read_json(ROUND / 'human-review.json')
    required_ids = {by_evidence[e]['report_id'] for c in cases for e in c['evidence_refs']}
    assert len(required_ids) == requests['required_count'] == 9
    assert {s['report_id'] for s in requests['sources'] if s['required']} == required_ids
    assert len(requests['sources']) == 10
    assert requests['input_manifest_sha256'] == sha(local('data/metadata/reports_manifest.csv').read_bytes())
    for s in requests['sources']:
        m = by_report[s['report_id']]
        assert s['historical_manifest'] == m
        assert not local(m['local_path']).exists(), 'New report: record a new original-check round'
        assert s['actual_sha256'] is None and s['hash_comparison'] == 'not_performed_missing_file'
        assert s['physical_pages'] is None and s['printed_pages'] is None
        es = [e for e in evidence if e['report_id'] == s['report_id']]
        assert s['historical_pages'] == sorted({e['reported_pdf_page'] for e in es})
        assert s['evidence_ids'] == [e['evidence_id'] for e in es]
        assert s['affected_cases'] == [c['case_id'] for c in cases if set(c['evidence_refs']) & set(s['evidence_ids'])]
        assert all(0 < p <= int(m['pages']) for p in s['historical_pages'])
    for d, files in audit['original_directories'].items():
        current = sorted(str(p.relative_to(ROOT)) for p in local('data/' + d).rglob('*')
                         if p.is_file() and p.name != '.gitkeep')
        assert current == sorted(files) == [], 'New source/chunk: refresh the ledger'
    assert not [r for r in manifest if r['local_path'] and local(r['local_path']).is_file()]
    for e in evidence:
        records = [r for r in e['agent_check_rounds'] if r['round_id'] == 'r02']
        assert len(records) == 1
        r = records[0]
        assert r['actual_original_sha256'] is None and r['physical_page'] is None and r['printed_page'] is None
        assert r['hash_comparison'] == r['original_context_check'] == 'not_performed_missing_file'
        assert r['human_status'] == 'pending'
        assert local(r['record']).is_file()
    assert len(audit['cases']) == len(cases) == 10
    unit_count = 0
    for a in audit['cases']:
        c = by_case[a['case_id']]
        assert a['original_check'] == 'missing_originals' and a['human_status'] == 'pending'
        assert a['actual_original_differences'] is None
        assert a['differences_status'] == 'unassessable_missing_originals'
        assert len(a['unit_checks']) == len(c['evidence_units'])
        for u, check in zip(c['evidence_units'], a['unit_checks']):
            for k in ['unit_id', 'subject', 'relation', 'object', 'direction', 'time', 'metric_scope']:
                assert u[k] == check[k]
            sets = u.get('required_evidence_sets', [[e] for e in u['evidence_alternatives']])
            assert check['evidence_sets'] == sets
            assert check['source_status'] == ('missing_original' if sets else 'missing_edge')
            assert check['note']
            unit_count += 1
    assert unit_count == 35
    r2 = next(u for u in by_case['HR01-08']['evidence_units'] if u['unit_id'] == 'r2')
    assert r2['required_evidence_sets'] == [['E21', 'E11']] and r2['evidence_alternatives'] == []
    assert by_case['HR01-10']['allowed_paths'] == []
    assert by_case['HR01-10']['rejected_paths'][0]['edge_unit_ids'] == ['b1', 'b2', 'b3']
    assert all('E17' not in c['evidence_refs'] for c in cases)
    # Shared fact citations must remain in one group or explicitly cross-linked.
    overlaps, near_pairs = [], []
    def bigrams(question):
        q = re.sub(r'[\W_]+', '', question.split('缺口。')[-1])
        return {q[i:i+2] for i in range(len(q)-1)}
    for i, a in enumerate(cases):
        for b in cases[i+1:]:
            shared = set(a['evidence_refs']) & set(b['evidence_refs'])
            linked = (a['group_id'] == b['group_id'] or a['group_id'] in b['related_groups']
                      or b['group_id'] in a['related_groups'])
            if shared:
                assert linked, (a['case_id'], b['case_id'], shared)
                overlaps.append([a['case_id'], b['case_id'], sorted(shared)])
            x, y = bigrams(a['question']), bigrams(b['question'])
            similarity = len(x & y) / len(x | y)
            if similarity >= 0.30:
                assert linked, 'Potential near-duplicate across unlinked groups'
                near_pairs.append([a['case_id'], b['case_id'], round(similarity, 4)])
    for name, h in scope['files'].items():
        assert sha(local(name).read_bytes()) == h, 'Review content changed: refresh scope'
    assert scope['cases'] == {c['case_id']: sha(json.dumps(c, ensure_ascii=False, sort_keys=True,
                                  separators=(',', ':')).encode()) for c in cases}
    assert human['proposed_scope_sha256'] == sha(local(human['proposed_scope_manifest']).read_bytes())
    assert {r['case_id'] for r in human['records']} == by_case.keys()
    for r in human['records']:
        assert r['human_status'] == 'pending'
        assert all(v is None for k, v in r.items() if k not in {'case_id', 'human_status'})
    # The supplement must copy complete saved quote strings byte-for-byte after decoding.
    context = (ROUND / 'saved-context.md').read_text()
    for eid in ['E02', 'E05', 'E07', 'E08', 'E18', 'E19', 'E20', 'E22']:
        e = by_evidence[eid]; ref = e['local_excerpt_refs'][0]
        row = json.loads(local(ref['path']).read_text().splitlines()[ref['line']-1])
        quote = row['sources'][ref['source_index']]['quotes'][ref['quote_index']]
        assert '```text\n' + quote + '\n```' in context
        assert sha(quote.encode()) in context
    link_count = 0
    files = list(OUT.rglob('*.md')) + [local('docs/project-tracking/' + n) for n in
            ['HANDOFF.md', 'PROGRESS.md', 'HYBRID-RETRIEVAL-HANDOFF.md', 'HR-01-contract.md']]
    for p in files:
        content = p.read_text()
        assert content.endswith('\n') and all(s == s.rstrip() for s in content.splitlines()), p
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', content):
            if '://' in target or target.startswith('#'):
                continue
            dest = (p.parent / target.split('#')[0]).resolve()
            assert dest.is_relative_to(ROOT) and dest.exists(), (p, target)
            link_count += 1
    print(json.dumps(dict(status='PASS_R02_LOCAL_LEDGER_AND_REVIEW_SCOPE_ONLY',
          case_count=10, unit_checks=unit_count, source_requests=9, required_sources_available=0,
          original_verified_cases=0, original_differences='unassessable', human_reviewed_cases=0,
          shared_evidence_pairs=overlaps, near_pairs_bigram_jaccard_ge_030=near_pairs,
          near_duplicate_limit='Heuristic + explicit groups only; no semantic independence certification',
          relative_links_checked=link_count), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
