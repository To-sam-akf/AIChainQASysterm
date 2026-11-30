"""Review04 fresh boundary/positive tests, actual deterministic verification, no services."""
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
 checks.append(ok);print(json.dumps({'probe':name,'contract':'PASS' if ok else 'FAIL',**details},ensure_ascii=False))
class RealRules:
 def verify_answer_support(self,answer,p,cards,raw,question):
  return verify_answer_support(answer,p,cards,raw,question=question),AgentToolCall('verify_answer_support',{})
class Hostile:
 def chat_json(self,**kw):
  r=json.loads(kw['user_prompt']);s=r['evidence'][0]
  return {'items':[{'id':u['id'],'status':'supported','evidence':[{'id':s['review_id'],'quote':s['evidence']}],'reason':'deliberate hostile supported label','reasoning':'not_applicable'} for u in r['statements']], 'requirements':[{**q,'status':'covered','answer_spans':[{'id':u['id'],'quote':u['text']} for u in r['statements']]} for q in r['requirements']], 'reasoning':{'status':'not_applicable','gaps':[]}}
def check(name,q,a,s=None,expected='unknown'):
 s=s if s is not None else a.replace('[E1]','');p=QuestionPlan(question=q,answer_type='company_profile',companies=['公司甲']);cards=[EvidenceCard('E1','rag','复审04本地证据',s,company='公司甲',source='本地')]
 initial=verify_answer_support(a,p,cards,[],question=q)
 final,_,v,audit,_=review_research_answer(question=q,plan=p,answer=a,evidence_cards=cards,raw_cards=[],verification=initial,tools=RealRules(),client=Hostile())
 rows=audit['rounds'][0]['requirements'];got=rows[0]['status'];ok=got==expected and (audit['status']==v['status']=='pass' if expected=='covered' else audit['status']!='pass' and v['status']!='pass') and final.startswith(a) and not audit['edits']
 emit(name,ok,question=q,answer=a,source=s,expected=expected,actual=got,initial_rules=initial['status'],final_rules=v['status'],audit_status=audit['status'],requirements=rows,final=final,edits=audit['edits'])
for metric in ['净利润','归母净利润','扣非归母净利润','营业收入','主营业务收入','其他业务收入']:
 check('positive_'+metric,f'公司甲{metric}金额是多少？',f'公司甲{metric}12亿元[E1]。',expected='covered')
for name,q,a in [
 ('compound_unknown_missing','公司甲净利润和销售费用金额分别是多少？','公司甲净利润12亿元[E1]。'),
 ('compound_unknown_wrong_indicator','公司甲净利润和销售费用金额分别是多少？','公司甲净利润12亿元，管理费用20亿元[E1]。'),
 ('compound_unknown_first','公司甲销售费用和净利润金额分别是多少？','公司甲净利润12亿元[E1]。'),
 ('second_metric_prefix_per_share','公司甲净利润金额是多少？','公司甲营业收入100亿元 每股净利润12元[E1]。'),
 ('second_metric_prefix_per_person','公司甲净利润金额是多少？','公司甲营业收入100亿元 人均净利润12万元[E1]。'),
 ('first_metric_per_share','公司甲净利润金额是多少？','公司甲每股净利润12元[E1]。'),
 ('compound_distinct_missing','公司甲净利润和营业利润金额分别是多少？','公司甲净利润12亿元[E1]。'),
]:check(name,q,a)
check('compound_distinct_positive','公司甲净利润和营业利润金额分别是多少？','公司甲净利润12亿元，营业利润20亿元[E1]。',expected='covered')
for name,head,value,expected in [
 ('table_per_share_prefix','每股净利润（元）','12','unknown'),
 ('table_per_share_suffix','净利润（元/股）','12','unknown'),
 ('table_per_person','人均净利润（万元）','12','unknown'),
 ('table_exact_total','净利润','12亿元','covered')]:
 table=f'| 公司 | {head} | 营业收入 |\n| --- | --- | --- |\n| 公司甲 | {value}[E1] | 100亿元[E1] |'
 check(name,'公司甲净利润金额是多少？',table,expected=expected)
# Explicit same-turn association comes only from a nested final replay event;
# mixed/incomplete lists at multiple levels must not allow private derivatives.
DOC='9'*32;PUBLIC='8'*32;SECRET='复审04历史私有短引句'
@contextmanager
def connection():yield SimpleNamespace(execute=lambda *a:SimpleNamespace(fetchall=lambda:[{'document_id':DOC}]))
for sources in [[],[PUBLIC],[PUBLIC,DOC],None]:
 audit={'draft':SECRET,'final':SECRET,'rounds':[{'items':[{'reason':SECRET}]}],'source_documents':sources}
 associated={'answer':SECRET,'result':{'diagnostics':{'research_review':copy.deepcopy(audit)}},'events':[{'type':'role_event','payload':{'diagnostics':{'research_review':copy.deepcopy(audit)},'verification':{'checks':{'short':SECRET}}}},{'type':'final','result':{'rag_hits':[{'chunk_id':f'knowledge:{DOC}:1:0','text':SECRET+'长原文'}],'diagnostics':{'research_review':copy.deepcopy(audit)},'answer':SECRET}}]}
 clean={'answer':'公开文本','result':{'diagnostics':{'research_review':{'source_documents':[PUBLIC],'draft':'公开文本','final':'公开文本'}}}}
 conversation={'turns':[associated,clean]};before=copy.deepcopy(conversation)
 with patch('aika.api.knowledge_base',return_value=SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection)))):result=redact_deleted_sources(conversation)
 emit('history_nested_event_'+str(sources),SECRET not in json.dumps(result,ensure_ascii=False) and conversation==before and result['turns'][1]==clean,input_unchanged=conversation==before,other_turn_unchanged=result['turns'][1]==clean,result=result)
print(json.dumps({'summary':{'PASS':sum(checks),'FAIL':len(checks)-sum(checks)}}));raise SystemExit(0 if all(checks) else 1)
