"""Independent hostile coverage and historical redaction cases; no services."""
import copy,json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from aika.agent_tools import AgentToolCall
from aika.agents.research_review import review_research_answer
from aika.agents.verification import verify_answer_support
from aika.api import redact_deleted_sources
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
checks=[]
def emit(name,ok,**details):
    checks.append(ok); print(json.dumps(dict(probe=name,contract='PASS' if ok else 'FAIL',**details),ensure_ascii=False))
class Rules:
    def verify_answer_support(self,answer,p,cards,raw,question):
        return verify_answer_support(answer,p,cards,raw,question=question),AgentToolCall('verify_answer_support',{})
class HostileReviewer:
    def chat_json(self,**kw):
        r=json.loads(kw['user_prompt']); source=r['evidence'][0]
        return {'items':[{'id':u['id'],'status':'supported','evidence':[{'id':source['review_id'],'quote':source['evidence']}], 'reason':'hostile supported label','reasoning':'not_applicable'} for u in r['statements']],
            'requirements':[{**q,'status':'covered','answer_spans':[{'id':u['id'],'quote':u['text']} for u in r['statements']]} for q in r['requirements']],
            'reasoning':{'status':'not_applicable','gaps':[]}}
def review(name,q,a,s,expect='unknown',companies=None):
    p=QuestionPlan(question=q,answer_type='company_profile',companies=companies or ['公司甲'])
    c=[EvidenceCard('E1','rag','复审03来源',s,company='公司甲',source='本地')]
    before=verify_answer_support(a,p,c,[],question=q)
    final,_,v,audit,_=review_research_answer(question=q,plan=p,answer=a,evidence_cards=c,raw_cards=[],verification=before,tools=Rules(),client=HostileReviewer())
    rows=audit.get('rounds',[{}])[0].get('requirements',[])
    got=rows[0]['status'] if rows else None
    ok=(got==expect and ((audit['status']==v['status']=='pass') if expect=='covered' else (audit['status']!='pass' and v['status']!='pass')) and final.startswith(a) and not audit['edits'])
    emit(name,ok,question=q,draft=a,source=s,expected=expect,actual=got,initial_rules=before['status'],final_rules=v['status'],audit_status=audit['status'],requirements=rows,final=final)
for name,q,text in [
 ('percent_not_money','公司甲研发投入金额是多少？','公司甲研发投入占比12%'),
 ('people_not_money','公司甲研发投入金额是多少？','公司甲研发人员12人'),
 ('neighbor_money_not_rd','公司甲研发投入金额是多少？','公司甲研发投入占比12%，收入12亿元'),
 ('count_not_money','公司甲研发投入金额是多少？','公司甲研发设备12台'),
 ('rd_per_person_not_total','公司甲研发投入金额是多少？','公司甲研发投入每人12万元'),
 ('net_profit_not_gross_profit','公司甲净利润金额是多少？','公司甲毛利润12亿元'),
 ('net_profit_not_operating_profit','公司甲净利润金额是多少？','公司甲营业利润12亿元'),
 ('operating_income_not_other_income','公司甲营业收入金额是多少？','公司甲其他业务收入12亿元'),
 ('compound_distinct_profit_metrics','公司甲净利润和营业利润金额分别是多少？','公司甲营业利润12亿元'),
 ('compound_missing_ratio','公司甲研发投入金额及占比是多少？','公司甲研发投入12亿元'),
 ('currency_per_share_not_total','公司甲利润金额是多少？','公司甲利润每股12元'),
]: review(name,q,text+'[E1]。',text+'。')
review('exact_money_positive','公司甲研发投入金额是多少？','公司甲研发投入12亿元[E1]。','公司甲研发投入12亿元。','covered')
review('exact_ratio_positive','公司甲研发投入占比是多少？','公司甲研发投入占比12%[E1]。','公司甲研发投入占比12%。','covered')
review('exact_people_positive','公司甲研发人数是多少？','公司甲研发人员12人[E1]。','公司甲研发人员12人。','covered')
review('source_other_metric','公司甲研发投入金额是多少？','公司甲研发投入12亿元[E1]。','公司甲研发投入占比12%，收入12亿元。')
review('source_wrong_value','公司甲研发投入金额是多少？','公司甲研发投入12亿元[E1]。','公司甲研发投入21亿元。')
review('source_wrong_currency','公司甲研发投入金额是多少？','公司甲研发投入12亿元[E1]。','公司甲研发投入12亿美元。')
for value,expect in [('12%','unknown'),('12亿元','covered')]:
    table=f'| 公司 | 研发投入 | 收入 |\n| --- | --- | --- |\n| 公司甲 | {value}[E1] | 21亿元[E1] |'
    review('table_column_'+value,'公司甲研发投入金额是多少？',table,table.replace('[E1]',''),expect)
# Historical audit has empty or partial retained provenance, while same turn has
# an unambiguous deleted-source reference. All private derived artifacts should clear.
DOC='f'*32; SECRET='复审03私有缩写'; rules={'status':'pass','checks':{'note':SECRET},'conflict_groups':[{'claim_b':{'evidence':SECRET}}]}
@contextmanager
def connection():
    yield SimpleNamespace(execute=lambda *args:SimpleNamespace(fetchall=lambda:[{'document_id':DOC}]))
for mode in ['absent','empty','public_only','no_audit']:
    audit={'draft':SECRET,'final':SECRET,'initial_verification':copy.deepcopy(rules),'final_verification':copy.deepcopy(rules)}
    if mode=='empty': audit['source_documents']=[]
    if mode=='public_only': audit['source_documents']=['a'*32]
    result={'answer':SECRET,'verification':copy.deepcopy(rules),'research_outputs':{'verification':copy.deepcopy(rules)},'diagnostics':{'agent_verification':copy.deepcopy(rules)},'rag_hits':[{'chunk_id':f'knowledge:{DOC}:1:0','text':SECRET+' 原文更长'}]}
    if mode!='no_audit': result['diagnostics']['research_review']=audit
    turn={'answer':SECRET,'result':result,'events':[{'type':'role_event','nested':{'verification':copy.deepcopy(rules)}},{'type':'final','result':copy.deepcopy(result)},{'type':'answer_delta','content':SECRET}]}
    clean={'answer':'公开','result':{'verification':copy.deepcopy(rules)}}
    conversation={'turns':[turn,clean]}; before=copy.deepcopy(conversation)
    with patch('aika.api.knowledge_base',return_value=SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection)))):
        redacted=redact_deleted_sources(conversation)
    def leaks(x,path='$'):
        if isinstance(x,dict):return sum((leaks(v,path+'.'+k) for k,v in x.items()),[])
        if isinstance(x,list):return sum((leaks(v,path+f'[{i}]') for i,v in enumerate(x)),[])
        return [path] if isinstance(x,str) and SECRET in x else []
    found=leaks(redacted['turns'][0])
    emit('historical_redaction_'+mode,not found and before==conversation and redacted['turns'][1]==clean,leaked_paths=found,input_unchanged=before==conversation,other_turn_unchanged=redacted['turns'][1]==clean)
print(json.dumps({'summary':{'PASS':sum(checks),'FAIL':len(checks)-sum(checks)}}))
raise SystemExit(0 if all(checks) else 1)
