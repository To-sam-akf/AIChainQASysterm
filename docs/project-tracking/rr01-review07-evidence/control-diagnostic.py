import json
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.agents.verification import verify_answer_support
q='公司甲营业收入来源是什么？';a='公司甲营业收入来自服务器业务[E1]。';s=a.replace('[E1]','')
p=QuestionPlan(question=q,answer_type='company_profile',companies=['公司甲'])
v=verify_answer_support(a,p,[EvidenceCard('E1','rag','复审定性对照',s,company='公司甲',source='本地')],[],question=q)
print(json.dumps({'question':q,'answer':a,'initial_verification':v},ensure_ascii=False))
