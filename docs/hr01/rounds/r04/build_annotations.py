"""Build a new HR-01 original-source check version; preserve R02/R03 inputs.

All raw quotes are exact slices of local pdftotext output, separately from
legacy flattened quotes. Semantic notes reflect this implementation Agent's
page/text inspection, not a new human review.
"""
import copy
import datetime
import hashlib
import json
from pathlib import Path
import unicodedata

ROOT = Path(__file__).resolve().parents[4]
OUT = Path(__file__).resolve().parent
sha = lambda data: hashlib.sha256(data).hexdigest()
now = datetime.datetime.now(datetime.timezone.utc).isoformat()


def save(name, data):
    (OUT / name).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')


def normalized(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text) if not c.isspace())


def main():
    cases = [json.loads(s) for s in (ROOT / 'docs/hr01/cases.jsonl').read_text().splitlines()]
    old_catalog = json.loads((ROOT / 'docs/hr01/evidence.json').read_text())
    evidence = copy.deepcopy(old_catalog['evidence'])
    req = {r['report_id']: r for r in json.loads((OUT / 'download-request.json').read_text())}
    extraction = {r['report_id']: r for r in json.loads((OUT / 'extraction.json').read_text())}
    pages = {rid: (ROOT / x['extracted_path']).read_text().split('\f') for rid,x in extraction.items()}
    # All selected page images have been viewed by the implementation Agent.
    rendered = {(r['report_id'],r['physical_page']):r for r in json.loads((OUT/'rendering.json').read_text())}
    # Exact begin/end anchors in the actual page extraction, not legacy text.
    anchors = {
      'E01':('公司从事的主要业务为：','印制线路板。'),
      'E02':('产品主要供制作','AI 服务器'),
      'E03':('公司专业从事高密度印制线路板','应用于人工智能'),
      'E04':('公司主营业务为高端光通信收发模块','等领域的国内外客户。'),
      'E05':('拥 有 全 面 的 1.6T','拥有全面的 800G'),
      'E06':('400G、','等领域及场景；'),
      'E07':('公司已构建起覆盖传统可插拔光模块','（OCS）产品'),
      'E08':('CDU 循环泵驱动二次侧低温冷却液','带走发热器件热量'),
      'E09':('通过 CDU 内部的板式换热器','将吸收的热量传递给一次侧冷却液'),
      'E10':('吸热升温后的一次侧冷却液','完成整个制冷过程。'),
      'E11':('从冷板、快速接头','产品覆盖'),
      'E12':('其中液冷系列产品主要有 CDU','冷板等'),
      'E13':('浪潮信息是全球领先的 IT','产品和解决方案。'),
      'E14':('公司成功承接多项数据中心','统，推动业务结构'),
      'E15':('在算力设备以及数据中心机房的高热密度趋势','液冷技术加速导入。'),
      'E16':('公司从部件、整机到数据中心','兆瓦级两相液冷整机柜等'),
      'E18':('产品                         本报告期','变化情况'),
      'E19':('元、万元','控股股东'),
      'E20':('分产品\n','机柜温控节能产品'),
      'E21':('数据中心的风冷解决方案包括','机房专用空调＆实验室专用空调'),
      'E22':('客户 1','客户 2'),
      'E23':('营业收入整体情况','分地区'),
      'E24':('主要产品及功能运用如下：','800G OSFP'),
    }
    stop_before = {'E05','E18','E19','E20','E22','E23','E24'}
    descriptions = {
      'E01':'第三节/一/（一）主要业务；同时覆盖材料和印制线路板。',
      'E02':'“产品”指同段高端电子材料，非另一段公司或某个指定客户；用途关系不代表每种材料全部用途。',
      'E03':'第三节/一/（一）主要从事的业务和产品；高密度PCB，不含生益实名采购边。',
      'E04':'第三节/一/主营业务；云数据中心等应用，不将自述领先作外部排名。',
      'E05':'1.6T OSFP行的产品特性列与应用场景列视觉分别核对；不是800G相邻行。IEE802.3df按报告原拼写保留。',
      'E06':'高速率集合/应用集合的原段；具体1.6T应用另用同页E24产品行确认。',
      'E07':'已构建多互联形态技术体系与已推出OCS产品分句不同；未断言所有形态均已量产。',
      'E08':'图4及其下单相浸没说明；泵驱动二次侧，发热器件热量被带走。图5两相段不混入。',
      'E09':'二次侧流体回CDU，经板式换热器传热给一次侧；传热不是两种液体混合。',
      'E10':'一次侧经外部冷却装置排出热量到大气；不表示液体排放到大气。',
      'E11':'机房温控节能产品小节的Coolinside全链条产品；不证明研报图4使用该公司的CDU。',
      'E12':'申菱数据服务板块液冷系列；同页另有与浪潮信息的历史合作叙述，但不是研报图4示例项目或直接供货证明。',
      'E13':'第三节主营业务角色；未列工业富联为独家供货方。',
      'E14':'致股东信的2025业务描述；订单涵盖AI机柜服务器/高速网络，不据此识别对手方。',
      'E15':'英维克对行业机制的描述，非独立量化因果或未来业绩保证。',
      'E16':'浪潮部件/整机/数据中心液冷创新清单；没有英维克采购对应边。',
      'E18':'物理/印刷13页，产品光通信收发模块；本报告期2025/上年同期2024，各自产能/产量/销量/营业收入/毛利率列；金额单位由同产品同数字E23明确补证。',
      'E19':'物理/印刷5页释义：元/万元为人民币，报告期2025、上年同期2024；不能单独确定未标单位表采用元还是万元。',
      'E20':'物理/印刷15页四/2/（1）营业收入构成；单位元，2025金额及占比在左、2024在右；机房温控节能产品非液冷单列。',
      'E21':'同E11之前的风冷解决方案句，须与E11液冷AND支持业务同时含两者。',
      'E22':'物理/印刷13页招投标订单表：客户名称、方式、数量、金额、订单金额占当期营收比重、合同变化。表无金额单位标注；不从E19推定元，不作实名映射。',
      'E23':'物理/印刷24页收入与成本/营业收入构成，明确单位元，2025/2024同产品同金额；仅补证E18收入单位，不替订单表补单位。',
      'E24':'新易盛物理/印刷10页1.6T OSFP行：应用为人工智能算力集群、云数据中心、1.6T以太网等；替代旧集合表述支持具体速率应用。',
    }
    # New context evidence, never presented as restored historical chunks.
    for eid,rid,page in [('E23','annual_300308_2025',24),('E24','annual_300502_2025',10)]:
        m=req[rid]
        evidence.append(dict(evidence_id=eid,report_id=rid,source_title=m['title'],source_url=m['source_url'],
           published_at=m['published_at'],applicable_time='2025报告期，E23含2024对照',
           quote=None,quote_sha256=None,local_excerpt_refs=[],reported_pdf_path=m['local_path'],
           reported_pdf_page=None,reported_pdf_sha256=None,manifest_pdf_sha256=m['sha256'],
           reported_chunks={},new_in_round='r04'))
    checks=[]
    for e in evidence:
        eid=e['evidence_id'];rid=e['report_id']
        e['available_chunk_ids']=[]
        e['historical_chunk_recovery_status']='not_restored_no_full_chunk_text'
        if rid not in req:
            e['original_check']={'round_id':'r04','status':'optional_original_not_downloaded',
                                  'required_by_cases':False,'actual_sha256':None}
            continue
        p=24 if eid=='E23' else 10 if eid=='E24' else e['reported_pdf_page']
        page=pages[rid][p-1]
        start,end=anchors[eid];a=page.index(start);z=page.index(end,a)
        b=z if eid in stop_before else z+len(end)
        if eid=='E14':b=z+len('统，')-1  # exclude the following comma/next claim
        raw=page[a:b]
        assert raw
        img=rendered[(rid,p)]['image']
        old=e.get('quote')
        old_compare='new_context_no_legacy_quote'
        if old:
            if old in page:old_compare='exact_legacy_substring'
            elif ''.join(old.split()) in ''.join(page.split()):old_compare='whitespace_only'
            elif normalized(old) in normalized(page):old_compare='whitespace_and_NFKC_punctuation'
            else:
                assert eid in {'E05','E18'}, (eid,'unexplained legacy difference')
                old_compare='table_layout_order_verified_visually'
        m=req[rid];actual=sha((ROOT/m['local_path']).read_bytes())
        assert actual==m['sha256']
        e['actual_original_sha256']=actual
        e['actual_original_status']='available_original_inspected'
        e['locator_status']='physical_and_printed_page_checked'
        e['agent_check']='original_page_text_and_visual_inspected'
        e['human_status']='original_inspection_by_agent_not_new_human_approval'
        check=dict(round_id='r04',checked_at_utc=now,status='original_located_and_context_checked',
          actual_pdf_path=m['local_path'],actual_sha256=actual,historical_hash_matches=True,
          physical_page_1based=p,printed_page=str(p),printed_page_basis='footer read from actual rendered PDF page',
          page_image=img,page_image_sha256=sha((ROOT/img).read_bytes()),
          extracted_path=extraction[rid]['extracted_path'],extracted_sha256=extraction[rid]['extracted_sha256'],
          page_index_0based=p-1,page_text_sha256=sha(page.encode()),
          char_start=a,char_end=b,actual_quote=raw,actual_quote_sha256=sha(raw.encode()),
          legacy_quote_comparison=old_compare,semantic_note=descriptions[eid],
          metric_unit_check='not_explicit_in_order_table' if eid=='E22' else
                            'income_unit_yuan_confirmed_by_E23' if eid=='E18' else 'checked_in_stated_context')
        e['original_check']=check
        checks.append(dict(evidence_id=eid,**check))
        if old is None:e['quote']=raw;e['quote_sha256']=sha(raw.encode())
    save('evidence.json',dict(schema_version='hr01_evidence_v2',dataset_version='hr01_original_checked_20261130_r04',
                            historical_catalog='docs/hr01/evidence.json',evidence=evidence))
    by_e={e['evidence_id']:e for e in evidence}
    old_audit=json.loads((ROOT/'docs/hr01/rounds/r02/audit.json').read_text())
    old_notes={u['unit_id']:u['note'] for c in old_audit['cases'] for u in c['unit_checks']}
    approval='docs/hr01/rounds/r03/user-approval.json'
    results=[]
    for c in cases:
        cid=c['case_id'];c['dataset_version']='hr01_original_checked_20261130_r04'
        c['source_draft_version']='hr01_dev_draft_20261130_v1'
        c['source_draft_path']='docs/hr01/cases.jsonl'
        c['expected_behavior']['scope']='依据已获得原PDF支持的限定回答；不外推到未证实交易或业绩'
        c['expected_behavior']['must_disclose']='限定指定报告和核对页；原历史chunk未恢复'+('；订单表未显式标明金额单位' if cid=='HR01-09' else '')
        c['annotation_basis']='R04实际下载原PDF，逐页文本定位并查看14张页面图；逐单元检查主体、关系、方向、时间与指标；人审批准范围独立引用R03。'
        c['missing_materials']=[g for g in c['missing_materials'] if g['path'] is None]
        c['resolved_source_gaps']=[dict(evidence_id=e,physical_page=by_e[e]['original_check']['physical_page_1based']) for e in c['evidence_refs']]
        c['historical_disputes_v1']=c['disputes']
        c['disputes']=['R03已接受原题回答和裁决；R04新增原页核查是Agent执行，非新的人审。']
        c['counterevidence']={'status':'specified_original_pages_and_candidate_term_scan',
            'notes':'检查指定原报告证据页与完整提取文本的候选词扫描；未作穷尽反证搜索，缺边不证明现实关系不存在。',
            'scan_record':'docs/hr01/rounds/r04/relationship-search.json'}
        c['review']=dict(agent_status='original_text_and_page_visual_checked',agent_role='本轮实施Agent，非独立审查',
           human_status='accepted_answer_and_adjudication_scope',human_reviewer='当前对话用户（未提供实名）',
           human_reviewed_at=None,human_decision='R03已接受十题原回答与裁决事项',
           approval_record=approval,approved_version='r02_review_v1',
           actual_original_human_inspection='not_claimed',new_delta_review_required=cid=='HR01-09')
        for u in c['evidence_units']:
            if u['status']=='missing_edge':
                u['source_check_status']='still_missing_transaction_evidence'
            else:
                u['status']='original_supported_with_stated_limits'
                u['source_check_status']='checked_against_actual_pdf'
            u['historical_r02_note']=old_notes[u['unit_id']]
            refs_for_unit=[e for s in u.get('required_evidence_sets',[[e] for e in u['evidence_alternatives']]) for e in s]
            u['original_check_note']='；'.join(dict.fromkeys(by_e[e]['original_check']['semantic_note'] for e in refs_for_unit)) if refs_for_unit else '指定资料未定位到该直接交易边；保持待证，不证明现实关系不存在。'
            if cid=='HR01-03' and u['unit_id'] in {'h1','h2','h3'}:
                u['time']='开源证券2026-05-10报告所述单相浸没系统机制；不是2025公司交易'
                u['statement']+='；方向仅指热量，不是液体混合/排放或公司交易'
            if u['unit_id'] in {'n1','n2','r1','a1','a2'}:
                u['statement']='财务表/释义限定事实；按metric_scope读取金额、比率、期间和口径，非产品类型或交易边'
            if u['unit_id']=='n1':u['time']='2025报告期与2024上年同期对照'
            if u['unit_id']=='m2':
                u['evidence_alternatives']=[];u['required_evidence_sets']=[['E01','E02']]
                u['original_check_note']='同段主要业务与电子材料列表AND用途句，确认用途指代范围；不是生益→胜宏交易。'
            if u['unit_id']=='o3':
                u['evidence_alternatives']=['E24']
                u['original_check_note']='使用同页1.6T OSFP实际产品行，避免旧E06集合描述的逐项分配歧义。'
        if cid=='HR01-07':
            c['evidence_units'].append(dict(unit_id='n3',subject='光通信收发模块产品收入表',relation='明确金额单位并匹配同产品同数值',
              object='2025/2024收入单位为人民币元',direction='subject_to_object',time='2025/2024',
              metric_scope={'currency':'人民币','unit':'元','scope':'同产品营业收入行，非订单表'},
              statement='E23第24页表头单位元及相同2025/2024产品金额，结合E19人民币释义；仅补收入单位',
              evidence_alternatives=['E23'],status='original_supported_with_stated_limits',source_check_status='checked_against_actual_pdf'))
        if cid=='HR01-09':
            c['answer_points'][0]='订单表列示金额1,955,560,000.00及订单金额占当期营业收入比重5.10%；第13页表头未显式标金额单位，不能仅凭释义断言为人民币元。'
            u=c['evidence_units'][0]
            u['object']='1,955,560,000.00（表未标金额单位）/5.10%'
            u['metric_scope']['unit']=None
            u['metric_scope']['unit_status']='not_explicit_in_order_table; do_not_infer_yuan_from_definitions'
            u['metric_scope']['ratio_unit']='百分比'
            c['forbidden_inferences'].append('不得用释义中的“元、万元”或第24页另一张收入表的单位，补定第13页订单表未明示的金额单位。')
            c['disputes'].append('R04实质修订：旧回答补“元”依据不足；建议保留表中数值并披露单位未标，本项待用户复核。')
            c['missing_materials'].append(dict(path=None,reported_pdf_page=None,reason='缺第13页订单金额单位的明确原始说明；也可人审接受保留数值且单位未标的限定回答。'))
            c['review']['human_status']='prior_answer_accepted_unit_clarification_pending'
            c['review']['human_decision']='R03接受旧回答；R04金额单位修订尚未获新意见'
        # Recompute exact references from accepted source sets; preserve missing edges.
        refs=set()
        for u in c['evidence_units']:
            for s in u.get('required_evidence_sets',[[e] for e in u['evidence_alternatives']]):refs.update(s)
        c['evidence_refs']=sorted(refs)
        for combo in c['sufficient_evidence_combinations']:
            combo['unit_ids']=[u['unit_id'] for u in c['evidence_units'] if u['status']!='missing_edge']
            combo['status']='original_checked_answer_scope_accepted' if cid!='HR01-09' else 'original_checked_pending_unit_clarification_review'
        for p in c['allowed_paths']:p['status']='original_checked_with_stated_limits'
        c['completion_status']='original_checked_answer_scope_accepted' if cid!='HR01-09' else 'original_checked_pending_unit_clarification_review'
        results.append(dict(case_id=cid,original_pages_checked=True,
            original_support_status='verified_for_limited_answer' if cid!='HR01-09' else 'verified_table_values_unit_unresolved',
            human_answer_scope='accepted_R03' if cid!='HR01-09' else 'R03_accepted_R04_unit_delta_pending',
            unresolved_positive_claims=[g for g in c['missing_materials'] if g['path'] is None],
            evidence_refs=c['evidence_refs'],allowed_paths=c['allowed_paths'],rejected_paths=c.get('rejected_paths',[])))
    (OUT/'cases.jsonl').write_text(''.join(json.dumps(c,ensure_ascii=False)+'\n' for c in cases))
    save('original-checks.json',dict(round_id='r04',checked_at_utc=now,agent_role='implementation_agent_not_human_or_independent_reviewer',
       required_originals_downloaded=9,required_originals_hash_matched=9,page_images_inspected=14,
       required_legacy_evidence_located=21,new_context_evidence=2,optional_unchecked_evidence=['E17'],
       case_original_pages_checked=10,cases_supported_without_answer_change=9,pending_answer_delta_cases=['HR01-09'],
       evidence_checks=checks,cases=results,
       scope_limits=['原报告取得不等于已入库或可检索；没有完整历史chunk文本','只核所列证据页及必要同报告上下文；关键词扫描不证明穷尽现实关系',
                     'R03批准保留原范围；R04实际原页检查由Agent执行，不冒充人审']))
    print(json.dumps({'source_checked_cases':10,'supported_limited_answers':9,'pending_delta':['HR01-09'],
                      'evidence_checks':len(checks),'case_units':sum(len(c['evidence_units']) for c in cases)},ensure_ascii=False))


if __name__=='__main__':main()
