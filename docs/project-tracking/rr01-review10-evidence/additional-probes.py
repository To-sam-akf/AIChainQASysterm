"""Independent final boundary controls. Local hostile labels and real rules only."""
import json
from tests.test_rr01_review02_regressions import reviewed
checks=[]
def check(name,q,a,expected,source=None):
 source = source if source is not None else a.replace('[E1]','')
 final,_,verification,audit,_=reviewed(q,a,source)
 rows=audit.get('rounds',[{}])[0].get('requirements',[])
 actual=rows[0]['status'] if rows else None
 exact=all(source[l['source_start']:l['source_end']]==l['quote'] for i in audit.get('rounds',[{}])[0].get('items',[]) for l in i['evidence'])
 preserved=final.startswith(a) and audit['draft']==a and audit['edits']==[]
 ok=actual==expected and exact and preserved and ((audit['status']==verification['status']=='pass' and final==a) if expected=='covered' else (audit['status']!='pass' and verification['status']!='pass'))
 row={'probe':name,'contract':'PASS' if ok else 'FAIL','question':q,'answer':a,'source':source,'expected':expected,'actual':actual,'audit_status':audit['status'],'final_rules':verification['status'],'exact_source_positions':exact,'original_preserved':preserved,'requirements':rows,'final':final}
 checks.append(ok);print(json.dumps(row,ensure_ascii=False))
q='公司甲净利润金额是多少？'
for i,number in enumerate(['2\u00a000','2\u200900',"2’00",'2`00','2,\t000','2\t,000','2 , 000','2， 000','2,,000','2.3.00','2/00','2e+3','2_000']):
 check('invalid_fragment_'+str(i),q,'公司甲净利润'+number+'万元[E1]。','unknown')
for i,number in enumerate(['0','200.00','2,000.50','12,345,678.90']):
 check('legal_fragment_'+str(i),q,'公司甲净利润'+number+'万元[E1]。','covered')
for i,count in enumerate(['2 , 000','2，\t000',"2’000",'2\u00a0000']):
 a='公司甲营业收入100亿元 每'+count+'名员工的净利润12万元[E1]。'
 check('denominator_'+str(i),q,a,'unknown')
 check('correct_neighbor_'+str(i),'公司甲营业收入金额是多少？',a,'covered')
for i,value in enumerate(['12%','12名','12台','12万元/10人','12万元／10人']):
 check('wrong_dimension_'+str(i),q,'公司甲净利润'+value+'[E1]。','unknown')
for i,prefix in enumerate(['每股的','每名员工的','单股']):
 check('denominator_words_'+str(i),q,'公司甲'+prefix+'净利润12万元[E1]。','unknown')
for i,header in enumerate(['净利润（万元/10人）','净利润（万元／10人）','每2 , 000名员工净利润','净利润']):
 a='| 公司 | '+header+' | 营业收入 |\n| --- | --- | --- |\n| 公司甲 | 12万元[E1] | 100亿元[E1] |'
 check('table_profit_'+str(i),q,a,'covered' if i==3 else 'unknown')
 check('table_neighbor_'+str(i),'公司甲营业收入金额是多少？',a,'covered')
print(json.dumps({'summary':{'PASS':sum(checks),'FAIL':len(checks)-sum(checks)}}))
raise SystemExit(0 if all(checks) else 1)
