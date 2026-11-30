"""Standard-library checks for HR-01 draft structure and LOCAL EXCERPT provenance.

Run from the authorized worktree: python3 -B docs/hr01/validate.py
This does not certify PDF truth, semantic entailment, human review or retrieval.
"""
import csv
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'docs/hr01'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local(name):
    path = (ROOT / name).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError(f'outside authorized worktree: {name}')
    return path


def main():
    # v2 retains v1 below and its archived bytes; current-source checks supersede missing-PDF assertions.
    current = OUT / "current.json"
    if current.exists():
        import runpy
        version = json.loads(current.read_text())
        validator = local(version["validator"])
        runpy.run_path(str(validator))["main"]()
        return
    cases = [json.loads(s) for s in (OUT / 'cases.jsonl').read_text().splitlines()]
    catalog = json.loads((OUT / 'evidence.json').read_text())['evidence']
    evidence = {e['evidence_id']: e for e in catalog}
    inventory = json.loads((OUT / 'inventory.json').read_text())
    assert len(cases) == 10 and len({c['case_id'] for c in cases}) == 10
    assert len(evidence) == len(catalog) == 22
    required = set('schema_version dataset_version case_id split group_id group_reason related_groups question question_source category cutoff applicable_time expected_behavior answer_points evidence_units sufficient_evidence_combinations positive_claim_sufficient_combinations allowed_paths alternative_path_policy evidence_refs negative_examples counterevidence forbidden_inferences annotation_basis disputes missing_materials completion_status review'.split())
    seen_questions, signatures, groups = set(), {}, {}
    legacy = {r['case_id']: r for r in map(json.loads, local('data/eval/benchmark_v2_dev.jsonl').read_text().splitlines())}
    for c in cases:
        assert required <= c.keys(), c['case_id']
        assert c['split'] == 'dev'
        assert c['category'] in {'two_hop', 'three_hop', 'company_comparison', 'demand_transmission', 'simple_numeric', 'insufficient_or_conflicting'}
        normalized = re.sub(r'[\W_]+', '', c['question'])
        assert normalized and normalized not in seen_questions, 'duplicate question'
        seen_questions.add(normalized)
        assert c['question_source']['type'] in {'user_provided', 'adapted_existing_candidate', 'agent_business_scenario_candidate'}
        assert not c['question_source']['user_historical_question']
        for ref in c['question_source']['references']:
            assert local(ref['path']).is_file() and ref['case_id'] in legacy
        assert c['cutoff']['publication_date'] == '2026-05-15'
        assert not c['cutoff']['ingestion_as_of_verified']
        assert c['expected_behavior']['mode'] in {'complete', 'partial', 'withhold_judgment'}
        assert c['answer_points'] and c['forbidden_inferences'] and c['negative_examples'] and c['disputes'] and c['missing_materials']
        review = c['review']
        assert review['human_status'] == 'pending'
        assert all(review[k] is None for k in ['human_reviewer', 'human_reviewed_at', 'human_decision'])
        units = {u['unit_id']: u for u in c['evidence_units']}
        assert len(units) == len(c['evidence_units'])
        refs = set()
        supported = set()
        for u in units.values():
            assert set('unit_id subject relation object direction time metric_scope statement evidence_alternatives status'.split()) <= u.keys()
            assert all(u[k] for k in ['subject', 'relation', 'object', 'direction', 'time', 'statement'])
            sets = u.get('required_evidence_sets', [[e] for e in u['evidence_alternatives']])
            if sets:
                supported.add(u['unit_id'])
                for combo in sets:
                    assert combo and len(combo) == len(set(combo))
                    assert set(combo) <= evidence.keys()
                    refs.update(combo)
                assert u['status'] == 'provisional_excerpt_only'
            else:
                assert u['status'] == 'missing_edge'
        assert refs == set(c['evidence_refs'])
        assert c['sufficient_evidence_combinations']
        for combo in c['sufficient_evidence_combinations']:
            assert combo['status'] == 'provisional_pending_original_and_human'
            assert combo['unit_ids'] and len(combo['unit_ids']) == len(set(combo['unit_ids']))
            assert set(combo['unit_ids']) == supported, 'do not omit required facts or add missing edges'
        for p in c['allowed_paths']:
            assert p['status'] == 'provisional_excerpt_only'
            assert p['hop_count'] == len(p['edge_unit_ids'])
            assert set(p['edge_unit_ids']) <= supported
            edges = [units[i] for i in p['edge_unit_ids']]
            assert all(a['object'] == b['subject'] for a, b in zip(edges, edges[1:])), 'discontinuous path'
        for p in c.get('rejected_paths', []):
            assert p['status'] == 'blocked_missing_edges'
            assert all(units[i]['status'] == 'missing_edge' for i in p['edge_unit_ids'])
        signature = tuple(sorted(refs))
        if signature in signatures:
            assert c['group_id'] == signatures[signature], 'same evidence set split across groups'
        signatures[signature] = c['group_id']
        groups.setdefault(c['group_id'], []).append(c['case_id'])
        for gap in c['missing_materials']:
            if gap['path']:
                assert not local(gap['path']).exists(), 'new original available: recheck annotations'
                assert isinstance(gap['reported_pdf_page'], int) and gap['reported_pdf_page'] > 0
    # These overlap checks are about key facts, not every incidental shared citation.
    by_id = {c['case_id']: c for c in cases}
    for pair in [('HR01-01', 'HR01-10'), ('HR01-02', 'HR01-04'), ('HR01-03', 'HR01-06'), ('HR01-06', 'HR01-08'), ('HR01-07', 'HR01-09')]:
        assert by_id[pair[0]]['group_id'] == by_id[pair[1]]['group_id']
    assert 'servers' in by_id['HR01-10']['related_groups']
    manifest = list(csv.DictReader(local('data/metadata/reports_manifest.csv').open()))
    manifest_by_id = {r['report_id']: r for r in manifest}
    ref_count = 0
    for e in catalog:
        assert digest(e['quote'].encode()) == e['quote_sha256']
        assert e['actual_original_sha256'] is None and e['available_chunk_ids'] == []
        assert not local(e['reported_pdf_path']).exists()
        assert e['locator_status'] == 'historical_pdf_page_unverified'
        assert e['human_status'] == 'pending'
        m = manifest_by_id[e['report_id']]
        assert m['local_path'] == e['reported_pdf_path']
        assert m['sha256'] == e['manifest_pdf_sha256'] == e['reported_pdf_sha256']
        assert 0 < e['reported_pdf_page'] <= int(m['pages'])
        assert e['published_at'][:7] <= '2026-05'
        assert e['local_excerpt_refs']
        for ref in e['local_excerpt_refs']:
            raw = local(ref['path']).read_bytes()
            assert digest(raw) == ref['file_sha256']
            row = json.loads(raw.decode().splitlines()[ref['line'] - 1])
            assert row['case_id'] == ref['case_id']
            s = row['sources'][ref['source_index']]
            assert s['source_id'] == ref['source_id'] and s['report_id'] == e['report_id']
            assert s['pdf_page'] == e['reported_pdf_page']
            assert s['chunks'] == e['reported_chunks']
            quote = s['quotes'][ref['quote_index']]
            assert quote[ref['char_start']:ref['char_end']] == e['quote']
            ref_count += 1
    for path, info in inventory['input_files'].items():
        raw = local(path).read_bytes()
        assert digest(raw) == info['sha256'], path
        count = len(list(csv.DictReader(raw.decode().splitlines()))) if path.endswith('.csv') else len(raw.decode().splitlines())
        assert count == info['count']
    assert inventory['manifest_records'] == len(manifest) == 64
    assert not inventory['manifest_existing_local_files']
    assert all(not paths for paths in inventory['original_directories'].values())
    for directory in inventory['original_directories']:
        assert not [p for p in local('data/' + directory).rglob('*') if p.is_file() and p.name != '.gitkeep']
    # Check local Markdown links in this deliverable and the new contract.
    markdown = list(OUT.glob('*.md')) + [local('docs/project-tracking/HR-01-contract.md')]
    link_count = 0
    for p in markdown:
        text = p.read_text()
        assert text.endswith('\n') and all(line == line.rstrip() for line in text.splitlines()), str(p)
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)', text):
            if '://' in target or target.startswith('#'):
                continue
            target_path = (p.parent / target.split('#')[0]).resolve()
            assert target_path.is_relative_to(ROOT) and target_path.exists(), (p, target)
            link_count += 1
    result = dict(status='PASS_LOCAL_DRAFT_CHECKS_ONLY',case_count=len(cases),evidence_count=len(catalog),local_excerpt_locations_checked=ref_count,group_members=groups,links_checked=link_count,original_verified_cases=0,human_approved_cases=0,limits=['未验证PDF真伪/页码/完整chunk/语义蕴含','未执行检索实验、指标评分、真实服务或独立审查'])
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
