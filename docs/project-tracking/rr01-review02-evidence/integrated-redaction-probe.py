"""Actual offline QA/LangGraph/role events, followed by real API redaction.
Only generation and retrieval sources are controlled. No DB/network model.
"""
import json
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from aika.qa_engine import QAEngine
from aika.rag_index import RagHit
from aika.agents.roles import role_context
from aika.api import redact_deleted_sources

DOC = 'e' * 32
SECRET = '浪潮信息LPO私有替代风险'
class Index:
    def search(self, question, *, top_k, filters):
        private = '风险 反证 不及预期 替代 约束' in question
        text = SECRET + '。' if private else '浪潮信息CPO产品存在风险。'
        return [RagHit(chunk_id=f'knowledge:{DOC}:1:0' if private else 'public', report_id=DOC if private else 'public',
            source_title='私有报告' if private else '公开报告', source_tier='1', source_type='annual_report',
            page='1', section='风险', content_type='text', table_id='', company='浪潮信息',
            text=text, snippet=text, score=10)]
engine = QAEngine(rag_index=Index(), llm_client=None)
def generate(*args, **kw):
    text = '浪潮信息CPO产品存在风险[E1]。'
    yield {'type': 'answer_delta', 'content': text}
    yield {'type': 'answer_complete', 'answer': text, 'reasoning_content': ''}
engine._generate_answer_stream = generate
role_events = []
with role_context(role_events.append):
    stream = list(engine.answer_question_stream('浪潮信息未来产品风险？', thinking_enabled=False))
result = next(e['result'] for e in stream if e['type'] == 'final')
conversation = {'turns': [{'answer': result['answer'], 'result': result,
    'events': role_events + [e for e in stream if e['type'] == 'answer_delta']}]}
@contextmanager
def connection():
    yield SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchall=lambda: [{'document_id': DOC}]))
service = SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection)))
with patch('aika.api.knowledge_base', return_value=service):
    redacted = redact_deleted_sources(conversation)
def paths(value, prefix='$'):
    if isinstance(value, dict):
        return sum([paths(v, prefix + '.' + k) for k,v in value.items()], [])
    if isinstance(value, list):
        return sum([paths(v, f'{prefix}[{i}]') for i,v in enumerate(value)], [])
    return [prefix] if isinstance(value, str) and SECRET in value else []
leaks = paths(redacted)
review = result['diagnostics']['research_review']
assert DOC in review['source_documents'], 'private counter-source not retrieved'
assert result['verification']['conflict_groups'], 'real deterministic conflict absent'
assert 'answer_reviewer' not in result['diagnostics']['llm_calls'] or not result['diagnostics']['llm_calls']['answer_reviewer']
print(json.dumps({'probe': 'actual_langgraph_result_and_roles_redaction', 'contract': 'FAIL' if leaks else 'PASS',
    'counter_searches': review['counter_searches'], 'initial_status': review['initial_verification']['status'],
    'final_status': result['verification']['status'], 'review_scrubbed': redacted['turns'][0]['result']['diagnostics']['research_review'].get('source_deleted'),
    'answer_scrubbed': redacted['turns'][0]['answer'] == '[来源已删除]', 'leaked_paths': leaks,
    'llm_calls': result['diagnostics']['llm_calls']}, ensure_ascii=False))
raise SystemExit(1 if leaks else 0)
