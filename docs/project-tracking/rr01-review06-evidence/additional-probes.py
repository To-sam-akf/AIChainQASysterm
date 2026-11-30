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
# Review06 new bounded checks, actual rules and hostile covered labels.
for name,q,a,expected in [
 ('asset_before_money','公司甲总资产和净利润金额分别是多少？','公司甲净利润12亿元[E1]。','unknown'),
 ('asset_middle_countword','公司甲净利润、总资产和营业利润分别几元？','公司甲净利润12亿元，营业利润20亿元[E1]。','unknown'),
 ('patent_after_howmany','公司甲净利润和专利数分别是多少？','公司甲净利润12亿元[E1]。','unknown'),
 ('asset_before_sum','公司甲总资产和净利润数额分别是？','公司甲净利润12亿元[E1]。','unknown'),
 ('asset_after_sum','公司甲净利润和总资产数额分别是？','公司甲净利润12亿元[E1]。','unknown'),
 ('extended_per_share','公司甲净利润金额是多少？','公司甲营业收入100亿元 每股经调整后的净利润12元[E1]。','unknown'),
 ('extended_neighbor','公司甲营业收入金额是多少？','公司甲营业收入100亿元 每股经调整后的净利润12元[E1]。','covered'),
 ('per_employee_total','公司甲净利润金额是多少？','公司甲营业收入100亿元 每名员工的净利润12万元[E1]。','unknown'),
 ('per_employee_neighbor','公司甲营业收入金额是多少？','公司甲营业收入100亿元 每名员工的净利润12万元[E1]。','covered'),
 ('context_positive','请问公司甲，净利润金额是多少？','公司甲净利润12亿元[E1]。','covered'),
]:check(name,q,a,expected=expected)
print(json.dumps({'summary':{'PASS':sum(checks),'FAIL':len(checks)-sum(checks)}}));raise SystemExit(0 if all(checks) else 1)
