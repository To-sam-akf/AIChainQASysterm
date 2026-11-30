"""Validate the real user's unit default without promoting it to source truth."""
from contextlib import redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import re
import runpy

ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).resolve().parent


def sha(data):return hashlib.sha256(data).hexdigest()


def main():
    # R04 is an immutable source-check version. Its pending state is historical.
    captured=io.StringIO()
    with redirect_stdout(captured):
        runpy.run_path(str(OUT.parent/'r04/validate.py'))['main']()
    underlying=json.loads(captured.getvalue())
    assert underlying['required_pdf_count']==underlying['actual_pdf_hash_matches']==9
    previous=[json.loads(s) for s in (OUT.parent/'r04/cases.jsonl').read_text().splitlines()]
    cases=[json.loads(s) for s in (OUT/'cases.jsonl').read_text().splitlines()]
    review=json.loads((OUT/'user-adjudication.json').read_text())
    assert len(cases)==10 and {c['case_id'] for c in cases}=={c['case_id'] for c in previous}
    proposal=ROOT/review['reviewed_proposal']
    assert sha(proposal.read_bytes())==review['reviewed_proposal_sha256']
    for n,h in json.loads(proposal.read_text())['files'].items():assert sha((ROOT/n).read_bytes())==h,n
    assert review['decision']=='use_CNY_yuan_as_human_adjudicated_case_default'
    assert review['source_unit_explicit'] is False and review['accepted_amount_unit']=='人民币元'
    assert review['reviewed_at'] is None and review['reviewer']['real_name'] is None
    assert review['source_message']['text']=='默认为人民币元，因为这是一个中国公司，他们的结算单位绝对是人民币元。'
    assert sha((OUT/'cases.jsonl').read_bytes())==review['result_cases_file_sha256']
    for old,new in zip(previous,cases):
        assert new['dataset_version']=='hr01_dev_adjudicated_20261130_r05'
        assert new['split']=='dev'
        if new['case_id']!='HR01-09':
            unchanged=dict(new);unchanged['dataset_version']=old['dataset_version']
            assert unchanged==old,new['case_id']
            continue
        # Only the unit adjudication/disclosure changes; no new relationship or number.
        allowed={'dataset_version','answer_points','evidence_units','expected_behavior','disputes',
                 'missing_materials','resolved_unit_dispute','sufficient_evidence_combinations','review','completion_status'}
        for k in old:
            if k not in allowed:assert old[k]==new[k],k
        assert new['answer_points'][1:]==old['answer_points'][1:]
        assert '人审约定默认人民币元' in new['answer_points'][0] and '原表未明示' in new['answer_points'][0]
        assert new['evidence_units'][1:]==old['evidence_units'][1:]
        u=new['evidence_units'][0]
        assert u['evidence_alternatives']==['E22']
        assert u['metric_scope']['unit']=='人民币元'
        assert u['metric_scope']['unit_status']=='human_adjudicated_default_not_source_explicit'
        assert u['metric_scope']['source_unit_explicit'] is False
        assert (ROOT/u['metric_scope']['unit_basis']).resolve()==(OUT/'user-adjudication.json').resolve()
        assert new['review']['new_delta_review_required'] is False
        assert new['review']['human_status']=='accepted_answer_scope_with_adjudicated_unit_default'
        assert new['review']['human_reviewed_at'] is None
        assert sha(json.dumps(new,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())==review['result_case_canonical_sha256']
        assert new['positive_claim_sufficient_combinations']==[] and new['allowed_paths']==[]
    evidence=json.loads((OUT.parent/'r04/evidence.json').read_text())['evidence']
    e22=next(e for e in evidence if e['evidence_id']=='E22')
    assert e22['original_check']['metric_unit_check']=='not_explicit_in_order_table'
    acceptance=json.loads((OUT/'acceptance.json').read_text())
    assert acceptance['accepted_dev_cases']==10 and acceptance['unresolved_review_items']==[]
    assert acceptance['source_unit_explicit'] is False
    links=0
    for p in list(OUT.glob('*.md'))+[ROOT/'docs/hr01/review-status.md',ROOT/'docs/hr01/review-checklist.md',
          ROOT/'docs/hr01/template.md',ROOT/'docs/project-tracking/HANDOFF.md',ROOT/'docs/project-tracking/PROGRESS.md',
          ROOT/'docs/project-tracking/HYBRID-RETRIEVAL-HANDOFF.md']:
        s=p.read_text();assert s.endswith('\n') and all(x==x.rstrip() for x in s.splitlines()),str(p)
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',s):
            if '://' in target or target.startswith('#'):continue
            dest=(p.parent/target.split('#')[0]).resolve()
            assert dest.is_relative_to(ROOT) and dest.exists(),(p,target)
            links+=1
    print(json.dumps(dict(status='PASS_HR01_DEV_SOURCE_CHECKS_AND_HUMAN_ADJUDICATION',
        case_count=10,accepted_dev_cases=10,pending_review_items=0,required_pdfs_hash_matched=9,
        original_source_checks=underlying['source_checks'],unit_count=underlying['unit_count'],
        human_unit_defaults=[{'case_id':'HR01-09','unit':'人民币元','source_unit_explicit':False}],
        other_nine_cases_unchanged=True,prior_source_and_approval_versions_preserved=True,
        relative_links_checked=links,
        limits=['HR01-09人民币元为人审默认，不是原表披露；不能计作原文明确单位证据',
                '仅10题dev；无正式实验、独立测试/代码/索引/模型基线冻结','历史chunk未恢复，非当前入库证明']),
        ensure_ascii=False,indent=2))


if __name__=='__main__':main()
