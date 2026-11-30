"""Record the user's actual HR01-09 unit adjudication; no new source claims."""
import copy
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).resolve().parent
PREV=OUT.parent/'r04'
sha=lambda b:hashlib.sha256(b).hexdigest()


def save(name,data):
    (OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


def main():
    cases=[json.loads(s) for s in (PREV/'cases.jsonl').read_text().splitlines()]
    proposed_scope=json.loads((PREV/'delta-review-scope.json').read_text())
    for n,h in proposed_scope['files'].items():assert sha((ROOT/n).read_bytes())==h,n
    user_text='默认为人民币元，因为这是一个中国公司，他们的结算单位绝对是人民币元。'
    record=dict(record_version='hr01_user_adjudication_r05_v1',
        reviewer={'identity':'当前对话用户','real_name':None,'basis':'本对话实际用户消息'},
        source_message={'role':'user','text':user_text,'message_id':None},
        reviewed_at=None,time_basis='用户未提供实际审核完成时间；不以记录观察时间代替',
        approval_observed_at_utc='2026-11-30T04:27:17Z',
        observation_time_basis='收到本次消息后clock.curr_time真实返回2026-11-30 04:27:17 UTC',
        reviewed_proposal='docs/hr01/rounds/r04/delta-review-scope.json',
        reviewed_proposal_sha256=sha((PREV/'delta-review-scope.json').read_bytes()),
        case_id='HR01-09',decision='use_CNY_yuan_as_human_adjudicated_case_default',
        accepted_amount_unit='人民币元',scope='只裁决HR01-09默认呈现金额口径，不将单位认定为原表明确披露',
        source_unit_explicit=False,source_unit_status='not_explicit_in_order_table',
        source_inspection_record='docs/hr01/rounds/r04/original-checks.json',
        epistemic_note='保留用户原话及理由；中国公司身份本身不能证明每笔结算币种，此处按用户指定默认口径标注，不把一般断言写成来源事实。',
        supersedes_pending_delta='HR01-09金额单位限定修订待人审',
        earlier_10_case_approval='docs/hr01/rounds/r03/user-approval.json')
    for c in cases:
        c['dataset_version']='hr01_dev_adjudicated_20261130_r05'
        if c['case_id']!='HR01-09':continue
        c['answer_points'][0]='按本题人审约定默认人民币元列示：客户1订单金额1,955,560,000.00元，占当期营业收入5.10%；原表未明示金额单位，该币种/单位来自人审默认口径。'
        u=c['evidence_units'][0]
        u['object']='1,955,560,000.00元（人审默认人民币元，原表未明示）/5.10%'
        u['metric_scope']['unit']='人民币元'
        u['metric_scope']['unit_status']='human_adjudicated_default_not_source_explicit'
        u['metric_scope']['unit_basis']='docs/hr01/rounds/r05/user-adjudication.json'
        u['metric_scope']['source_unit_explicit']=False
        u['source_check_status']='table_values_verified_unit_defaulted_by_human'
        u['statement']='原表确认金额数值及比重；人民币元按本题人审默认约定，不声称原表披露该单位；订单金额非确认收入。'
        c['expected_behavior']['must_disclose']='限定指定报告和核对页；历史chunk未恢复；本题按人审约定默认人民币元，原订单表未明示单位。'
        c['disputes'].append('R05用户明确裁决默认人民币元；单位争议按本题约定解决，保留原表未标注事实，不升级为原表已证单位。')
        c['missing_materials']=[g for g in c['missing_materials'] if not g['reason'].startswith('缺第13页订单金额单位')]
        c['resolved_unit_dispute']={'status':'human_adjudicated_case_default','source_unit_explicit':False,
                                  'unit':'人民币元','record':'docs/hr01/rounds/r05/user-adjudication.json'}
        for combo in c['sufficient_evidence_combinations']:combo['status']='original_values_checked_human_unit_default_adjudicated'
        c['review']['human_status']='accepted_answer_scope_with_adjudicated_unit_default'
        c['review']['human_decision']='R03接受原回答与裁决；R05明确指定此题默认人民币元，保留原表未明示标注'
        c['review']['new_delta_review_required']=False
        c['review']['unit_adjudication_record']='docs/hr01/rounds/r05/user-adjudication.json'
        c['completion_status']='dev_annotation_accepted_with_human_unit_default'
    (OUT/'cases.jsonl').write_text(''.join(json.dumps(c,ensure_ascii=False)+'\n' for c in cases))
    record['result_case_canonical_sha256']=sha(json.dumps(next(c for c in cases if c['case_id']=='HR01-09'),ensure_ascii=False,sort_keys=True,separators=(',',':')).encode())
    record['result_cases_file_sha256']=sha((OUT/'cases.jsonl').read_bytes())
    record['result_dataset_version']='hr01_dev_adjudicated_20261130_r05'
    save('user-adjudication.json',record)
    save('acceptance.json',dict(task_id='HR-01',scope='10题开发标注与原来源核对；非正式实验或独立测试基线',
        criteria=[
          {'criterion':'十题关键报告来源可获得并有实际哈希/页码/语境追溯','status':'met','evidence':'docs/hr01/rounds/r04/original-checks.json'},
          {'criterion':'已接受路径逐边核对，缺边交易路径不接受','status':'met','evidence':'docs/hr01/rounds/r04/cases.jsonl'},
          {'criterion':'实际用户接受十题回答与裁决，并裁决最后单位问题','status':'met_with_explicit_unit_assumption','evidence':['docs/hr01/rounds/r03/user-approval.json','docs/hr01/rounds/r05/user-adjudication.json']},
          {'criterion':'本轮门禁/追溯/范围检查','status':'verification_pending','evidence':'docs/hr01/rounds/r05/verification.json'}],
        accepted_dev_cases=10,unresolved_review_items=[],source_unit_explicit=False,
        case_default_assumptions=[{'case_id':'HR01-09','assumption':'人民币元','basis':'真实用户裁决；不是原表披露'}],
        remaining_outside_HR01=['历史chunk未恢复、未入库/建索引','正式题集、代码/索引/模型基线未冻结','HR-02～HR-07/CE未推进，费用/服务未授权运行'],
        final_acceptance_status='verification_pending'))
    print('Recorded actual HR01-09 CNY default adjudication; preserved the source-unit omission')


if __name__=='__main__':main()
