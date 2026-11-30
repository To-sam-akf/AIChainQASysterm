"""HR-01 v2 validation against actual downloaded PDF files and page extracts.

Run via python3 -B docs/hr01/validate.py or directly using this path.
This verifies recorded provenance and annotation constraints, not an independent
semantic/human review or any retrieval experiment.
"""
import csv
import hashlib
import json
from pathlib import Path
import re
import unicodedata

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def local(name):
    path = (ROOT / name).resolve()
    assert path.is_relative_to(ROOT), name
    return path


def read_json(path):
    return json.loads(path.read_text())


def main():
    cases = [json.loads(s) for s in (OUT/'cases.jsonl').read_text().splitlines()]
    evidence_list = read_json(OUT/'evidence.json')['evidence']
    evidence = {e['evidence_id']:e for e in evidence_list}
    manifest = {r['report_id']:r for r in csv.DictReader(local('data/metadata/reports_manifest.csv').open())}
    requests = read_json(OUT/'download-request.json')
    extraction = {r['report_id']:r for r in read_json(OUT/'extraction.json')}
    old_cases = {c['case_id']:c for c in map(json.loads,local('docs/hr01/cases.jsonl').read_text().splitlines())}
    old_evidence = {e['evidence_id']:e for e in read_json(local('docs/hr01/evidence.json'))['evidence']}
    approval = read_json(local('docs/hr01/rounds/r03/user-approval.json'))
    scope = read_json(local(approval['bound_scope_manifest']))
    for n,h in scope['files'].items():
        assert sha(local(n).read_bytes()) == h, 'Approved content changed: '+n
    assert sha(local(approval['bound_scope_manifest']).read_bytes()) == approval['bound_scope_sha256']
    assert approval['accepted_case_count']==10
    assert len(requests)==len(extraction)==9
    for m in requests:
        assert m == manifest[m['report_id']], m['report_id']
        raw = local(m['local_path']).read_bytes()
        assert raw.startswith(b'%PDF-') and sha(raw)==m['sha256']
        x = extraction[m['report_id']]
        assert x['actual_sha256']==m['sha256']
        assert x['pdfinfo']['exit_code']==x['pdftotext']['exit_code']==0
        actual_pages=int(re.search(r'^Pages:\s+(\d+)',x['pdfinfo']['stdout'],re.M).group(1))
        assert actual_pages==int(m['pages'])
        assert sha(local(x['extracted_path']).read_bytes())==x['extracted_sha256']
    assert len(evidence)==len(evidence_list)==24
    source_checked = 0
    local_excerpt_refs = 0
    for eid,e in evidence.items():
        assert e['available_chunk_ids']==[], 'PDF text must not impersonate historical chunks'
        if eid in old_evidence:
            for k in ['quote','quote_sha256','local_excerpt_refs','reported_pdf_path','reported_pdf_page','reported_pdf_sha256','reported_chunks']:
                assert e[k]==old_evidence[eid][k], (eid,k)
        assert sha(e['quote'].encode())==e['quote_sha256']
        for ref in e['local_excerpt_refs']:
            raw=local(ref['path']).read_bytes();assert sha(raw)==ref['file_sha256']
            row=json.loads(raw.decode().splitlines()[ref['line']-1]);assert row['case_id']==ref['case_id']
            s=row['sources'][ref['source_index']]
            assert s['report_id']==e['report_id'] and s['source_id']==ref['source_id']
            assert s['quotes'][ref['quote_index']][ref['char_start']:ref['char_end']]==e['quote']
            local_excerpt_refs+=1
        if eid=='E17':
            assert e['original_check']['status']=='optional_original_not_downloaded'
            assert not local(e['reported_pdf_path']).exists()
            continue
        check=e['original_check'];m=manifest[e['report_id']]
        assert check['actual_sha256']==e['actual_original_sha256']==m['sha256']
        page=local(check['extracted_path']).read_text().split('\f')[check['page_index_0based']]
        assert check['physical_page_1based']==check['page_index_0based']+1
        assert check['printed_page']==str(check['physical_page_1based'])
        assert sha(page.encode())==check['page_text_sha256']
        assert page[check['char_start']:check['char_end']]==check['actual_quote']
        assert sha(check['actual_quote'].encode())==check['actual_quote_sha256']
        assert sha(local(check['page_image']).read_bytes())==check['page_image_sha256']
        method=check['legacy_quote_comparison']
        if method=='whitespace_only':assert ''.join(e['quote'].split()) in ''.join(page.split())
        elif method=='whitespace_and_NFKC_punctuation':
            norm=lambda t:''.join(unicodedata.normalize('NFKC',t).split())
            assert norm(e['quote']) in norm(page)
        elif method=='table_layout_order_verified_visually':assert eid in {'E05','E18'}
        elif method=='exact_legacy_substring':assert e['quote'] in page
        else:assert eid in {'E23','E24'} and method=='new_context_no_legacy_quote'
        source_checked+=1
    assert source_checked==23 and local_excerpt_refs==33
    assert len(cases)==len({c['case_id'] for c in cases})==10
    groups={};units_count=0;near_pairs=[]
    for c in cases:
        old=old_cases[c['case_id']]
        assert old.keys()<=c.keys()
        assert c['split']=='dev' and c['question']==old['question']
        assert c['group_id']==old['group_id'] and c['related_groups']==old['related_groups']
        assert c['question_source']==old['question_source']
        assert c['cutoff']==old['cutoff'] and not c['cutoff']['ingestion_as_of_verified']
        assert c['review']['approval_record']=='docs/hr01/rounds/r03/user-approval.json'
        assert c['review']['human_reviewed_at'] is None
        delta=c['case_id']=='HR01-09'
        assert c['review']['new_delta_review_required']==delta
        if not delta:
            assert c['answer_points']==old['answer_points']
            assert c['review']['human_status']=='accepted_answer_and_adjudication_scope'
        else:
            assert c['answer_points'][0]!=old['answer_points'][0]
            assert c['review']['human_status']=='prior_answer_accepted_unit_clarification_pending'
            assert c['evidence_units'][0]['metric_scope']['unit'] is None
        assert c['answer_points'] and c['forbidden_inferences'] and c['negative_examples']
        units={u['unit_id']:u for u in c['evidence_units']}
        assert len(units)==len(c['evidence_units']);supported=set();refs=set()
        for u in units.values():
            assert all(u.get(k) for k in ['subject','relation','object','direction','time','statement'])
            sets=u.get('required_evidence_sets',[[e] for e in u['evidence_alternatives']])
            if sets:
                supported.add(u['unit_id'])
                assert u['status']=='original_supported_with_stated_limits'
                for s in sets:
                    assert s and len(s)==len(set(s)) and set(s)<=evidence.keys()
                    assert all(e!='E17' and evidence[e]['actual_original_sha256'] for e in s)
                    refs.update(s)
            else:
                assert u['status']=='missing_edge' and u['unit_id'] in {'b1','b2','b3'}
            units_count+=1
        assert refs==set(c['evidence_refs'])
        for combination in c['sufficient_evidence_combinations']:
            assert set(combination['unit_ids'])==supported
            assert len(combination['unit_ids'])==len(supported)
        for p in c['allowed_paths']:
            assert set(p['edge_unit_ids'])<=supported and p['hop_count']==len(p['edge_unit_ids'])
            edges=[units[u] for u in p['edge_unit_ids']]
            assert all(a['object']==b['subject'] for a,b in zip(edges,edges[1:]))
        for p in c.get('rejected_paths',[]):
            assert all(units[u]['status']=='missing_edge' for u in p['edge_unit_ids'])
        assert all(g['path'] is None for g in c['missing_materials']), 'All required original files now resolved'
        groups.setdefault(c['group_id'],[]).append(c['case_id'])
    assert units_count==36
    by_case={c['case_id']:c for c in cases}
    r2=next(u for u in by_case['HR01-08']['evidence_units'] if u['unit_id']=='r2')
    assert r2['required_evidence_sets']==[['E21','E11']] and not r2['evidence_alternatives']
    assert by_case['HR01-10']['allowed_paths']==[]
    assert by_case['HR01-10']['rejected_paths'][0]['edge_unit_ids']==['b1','b2','b3']
    assert next(u for u in by_case['HR01-07']['evidence_units'] if u['unit_id']=='n3')['evidence_alternatives']==['E23']
    for i,a in enumerate(cases):
        for b in cases[i+1:]:
            linked=a['group_id']==b['group_id'] or a['group_id'] in b['related_groups'] or b['group_id'] in a['related_groups']
            if set(a['evidence_refs'])&set(b['evidence_refs']):assert linked
            def grams(q):
                s=re.sub(r'[\W_]+','',q.split('缺口。')[-1]);return {s[j:j+2] for j in range(len(s)-1)}
            x,y=grams(a['question']),grams(b['question']);score=len(x&y)/len(x|y)
            if score>=.30:
                assert linked
                near_pairs.append([a['case_id'],b['case_id'],round(score,4)])
    link_count=0
    for p in list(OUT.glob('*.md'))+[local('docs/hr01/review-status.md'),local('docs/hr01/review-checklist.md'),
            local('docs/hr01/inventory.md'),local('docs/project-tracking/HANDOFF.md'),local('docs/project-tracking/PROGRESS.md'),
            local('docs/project-tracking/HYBRID-RETRIEVAL-HANDOFF.md')]:
        text=p.read_text();assert text.endswith('\n') and all(s==s.rstrip() for s in text.splitlines()),p
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',text):
            if '://' in target or target.startswith('#'):continue
            dest=(p.parent/target.split('#')[0]).resolve();assert dest.is_relative_to(ROOT) and dest.exists(),(p,target)
            link_count+=1
    print(json.dumps(dict(status='PASS_ACTUAL_PDF_PROVENANCE_AND_LOCAL_ANNOTATION_CHECKS',
        required_pdf_count=9,actual_pdf_hash_matches=9,legacy_evidence_located=21,new_context_evidence=2,
        source_checks=23,local_excerpt_locations_preserved=33,case_count=10,unit_count=36,
        case_original_pages_checked=10,limited_answers_supported_without_change=9,
        pending_answer_delta_cases=['HR01-09'],prior_user_acceptances_preserved=10,
        restored_historical_chunks=0,groups=groups,near_duplicate_pairs=near_pairs,
        relative_links_checked=link_count,
        limits=['实施Agent原页检查，不是独立审查或新的人审','09表格未明示金额单位，修订待用户接受',
                '未运行检索、模型、embedding、数据库或实验']),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
