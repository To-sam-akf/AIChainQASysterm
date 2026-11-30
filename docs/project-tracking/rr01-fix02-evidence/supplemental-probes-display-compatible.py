"""Independent RR-01 second review. Local controlled reviewer, real rule checks.
Exit 1 means a contract violation; no external model/database is used.
"""
import copy
import json
from contextlib import contextmanager
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from aika.agent_tools import AgentToolCall
from aika.agents.research_review import (ReviewLimits, _anchored_quote, question_requirements,
    review_research_answer, split_statements)
from aika.agents.verification import verify_answer_support
from aika.api import redact_deleted_sources
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.rag_index import RagHit

checks = []
def show(name, ok, **data):
    checks.append(bool(ok))
    print(json.dumps({'probe': name, 'contract': 'PASS' if ok else 'FAIL', **data}, ensure_ascii=False))

def card(text, citation='E1', company='公司甲', **kw):
    return EvidenceCard(citation, 'rag', '本地复审材料', text, company=company, source='复审来源', **kw)

def plan(question='公司甲研发投入是多少？', companies=None):
    return QuestionPlan(question=question, answer_type='company_profile', companies=companies or ['公司甲'])

class Tools:
    def __init__(self, hits=(), failure=False):
        self.hits, self.failure, self.rechecks = list(hits), failure, []
    def search_rag(self, question, p, *, top_k):
        assert top_k == 5
        return self.hits, AgentToolCall('search_rag', {})
    def verify_answer_support(self, answer, p, cards, raw, question):
        if self.failure:
            raise RuntimeError('controlled deterministic failure')
        result = verify_answer_support(answer, p, cards, raw, question=question)
        self.rechecks.append({'raw_count': len(raw), 'card_count': len(cards), 'result': result})
        return result, AgentToolCall('verify_answer_support', {})

class Reviewer:
    def __init__(self, change=None):
        self.n, self.change = 0, change
    def chat_json(self, **kw):
        self.n += 1
        request = json.loads(kw['user_prompt'])
        source = request['evidence'][0]
        payload = {'items': [{'id': s['id'], 'status': 'supported',
            'evidence': [{'id': source['review_id'], 'quote': source['evidence']}],
            'reason': 'controlled local reviewer', 'reasoning': 'not_applicable'} for s in request['statements']],
            'requirements': [{**r, 'status': 'covered', 'answer_spans': [
                {'id': s['id'], 'quote': s['text']} for s in request['statements']]} for r in request['requirements']],
            'reasoning': {'status': 'supported' if request['investment'] else 'not_applicable', 'gaps': []}}
        if self.change:
            self.change(payload, request, self.n)
        return payload

def run(answer, cards, *, p=None, raw=(), tools=None, reviewer=None, **kw):
    p = p or plan()
    initial = verify_answer_support(answer, p, cards, list(raw), question=p.question)
    result = review_research_answer(question=p.question, plan=p, answer=answer, evidence_cards=cards,
        raw_cards=list(raw), verification=initial, tools=tools or Tools(), client=reviewer, **kw)
    return initial, result

def deleted(conversation, document):
    @contextmanager
    def connection():
        yield SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchall=lambda: [{'document_id': document}]))
    service = SimpleNamespace(store=SimpleNamespace(pool=SimpleNamespace(connection=connection)))
    before = copy.deepcopy(conversation)
    with patch('aika.api.knowledge_base', return_value=service):
        result = redact_deleted_sources(conversation)
    assert conversation == before, 'redaction mutated persisted input'
    return result

def paths_containing(value, needle, path='$'):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            found += paths_containing(item, needle, path + '.' + key)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found += paths_containing(item, needle, f'{path}[{index}]')
    elif isinstance(value, str) and needle in value:
        found.append(path)
    return found

# R1/R4: a private counter-source excluded by the model budget still enters real rules.
doc = 'd' * 32
private_text = '公司甲LPO路线私有替代风险。' + '附注' * 180
hit = RagHit(chunk_id=f'knowledge:{doc}:1:0', report_id=doc, source_title='私有风险报告',
    source_tier='1', source_type='annual_report', page='1', section='风险', content_type='text',
    table_id='', company='公司甲', text=private_text, snippet=private_text, score=1)
p = plan('公司甲未来产品风险？')
tools = Tools([hit])
initial, (answer, cards, verification, audit, _) = run('公司甲CPO产品存在风险[E1]。',
    [card('公司甲CPO产品存在风险。')], p=p, tools=tools, reviewer=Reviewer(), limits=ReviewLimits(cards=1))
show('full_counter_set_rechecked_even_outside_model_pool',
    len(tools.rechecks) == 1 and tools.rechecks[0]['raw_count'] == 1 and verification['status'] != 'pass',
    initial_status=initial['status'], final_status=verification['status'], rechecks=len(tools.rechecks),
    limitations=audit['limitations'], conflict_types=[g['conflict_type'] for g in verification['conflict_groups']])
result = {'answer': answer, 'reasoning_content': '私有改写推理', 'evidence_cards': [c.to_dict() for c in cards],
    'verification': verification, 'diagnostics': {'research_review': audit, 'agent_verification': verification}}
conversation = {'turns': [{'answer': answer, 'result': result, 'events': [
    {'type': 'answer_delta', 'content': answer},
    {'type': 'role_event', 'verification': verification}, {'type': 'final', 'result': copy.deepcopy(result)}]}]}
redacted = deleted(conversation, doc)
turn = redacted['turns'][0]
leaks = paths_containing(redacted, '私有替代风险')
show('deleted_source_scrubs_rule_and_event_snapshots', not leaks,
    audit_scrubbed=turn['result']['diagnostics']['research_review'].get('source_deleted'),
    final_scrubbed=turn['answer'] == turn['result']['answer'] == '[来源已删除]',
    leaked_paths=leaks, leaked_quote=next(iter(turn['result']['verification'].get('conflict_groups', [])), {}).get('claim_b', {}).get('evidence'))
# Same persisted artifact with the legacy audit shape.
legacy = copy.deepcopy(conversation)
legacy['turns'][0]['result']['diagnostics']['research_review'].pop('source_documents')
legacy['turns'][0]['events'][-1]['result']['diagnostics']['research_review'].pop('source_documents')
legacy['turns'][0]['result']['rag_hits'] = [hit.to_dict()]  # explicit same-turn legacy association
legacy_redacted = deleted(legacy, doc)
leaks = paths_containing(legacy_redacted, '私有替代风险')
show('legacy_deleted_source_scrubs_rule_snapshots', not leaks, leaked_paths=leaks)
# Clean audit + answer copies, including multiple turns and no card retained.
for legacy_mode in (False, True):
    review = {'draft': '私有概要', 'final': '私有终稿', 'evidence': []}
    if not legacy_mode:
        review['source_documents'] = [doc]
    item = {'answer': '私有终稿', 'result': {'answer': '私有终稿', 'diagnostics': {'research_review': review}},
        'events': [{'type': 'answer_delta', 'content': '私有终稿'}]}
    if legacy_mode:
        item['result']['evidence_cards'] = [{'semantic_ref_id': f'knowledge:{doc}:1:0', 'evidence': '私有原文'}]
    clean = {'answer': '公开答案', 'result': {'answer': '公开答案'}, 'events': []}
    redacted = deleted({'turns': [item, clean]}, doc)
    show(f'audit_answer_scope_legacy_{legacy_mode}',
        '私有' not in json.dumps(redacted, ensure_ascii=False) and redacted['turns'][1] == clean)

# R2/R3: preserve all bytes besides the anchored numeric correction.
for text, source in [('公司甲研发投入10亿元兼有收入99亿元[E1]。', '公司甲研发投入10亿元兼有收入20亿元。'),
                     ('公司甲研发投入10亿元 / 收入99亿元[E1]。', '公司甲研发投入10亿元 / 收入20亿元。')]:
    def contradiction(payload, request, n):
        if n == 1:
            payload['items'][0]['status'] = 'contradiction'
    _, (final, _, v, a, _) = run(text, [card(source)], p=plan('公司甲研发与收入？'), reviewer=Reviewer(contradiction))
    show('single_number_preserves_compound_' + ('slash' if '/' in text else 'join'),
        final == text.replace('99', '20') and len(a['edits']) == 1 and v['status'] == 'pass', final=final)
# Genuine differing citations on separate statements survive the local patch.
draft = '公司甲研发投入99亿元[E1]。公司甲开展研发[E2]。'
cs = [card('公司甲研发投入10亿元。'), card('公司甲开展研发。', 'E2')]
def two_sources(payload, request, n):
    for item, statement in zip(payload['items'], request['statements']):
        source = request['evidence'][0 if '投入' in statement['text'] else 1]
        item['evidence'] = [{'id': source['review_id'], 'quote': source['evidence']}]
        if n == 1 and '99' in statement['text']:
            item['status'] = 'contradiction'
_, (final, _, v, a, _) = run(draft, cs, reviewer=Reviewer(two_sources))
show('neighboring_fact_and_citation_retained', final == draft.replace('99', '10') and v['status'] == 'pass', final=final)
# Tables with additional columns, whitespace, two wrong rows; no row/column changes.
table = '| 公司 | 研发 | 备注 |\n| --- | --- | --- |\n| 公司甲 | 10亿元[E1] | 正确 |\n| 公司甲 | 99亿元[E1] | 待核 |\n| 公司甲 | 88亿元[E1] | 待核 |'
_, (final, _, v, a, _) = run(table, [card('公司甲研发投入10亿元。')], reviewer=None)
show('full_table_and_rule_fail_retained', final.startswith(table) and not a['edits'] and v['status'] == 'fail')
# A deterministic exception after counter-search must not produce a final artifact.
try:
    run('公司甲CPO产品存在风险[E1]。', [card('公司甲CPO产品存在风险。')], p=p,
        tools=Tools([hit], failure=True), reviewer=Reviewer())
except RuntimeError:
    show('counter_recheck_exception_blocks_return', True)
else:
    show('counter_recheck_exception_blocks_return', False)

# R5: exact source slice, repeated occurrence and stale answer location.
source = '前缀公司甲研发投入10亿元。\n公司甲研发投入10亿元。'
link = _anchored_quote(source, '公司甲研发投入10亿元。')
show('repeated_quote_uses_complete_occurrence', link['source_start'] == source.rfind(link['quote']) and
    source[link['source_start']:link['source_end']] == link['quote'], link=link)
for fragment in ['公司甲研发', '研发投入10亿元。', '公司甲研发投入10']:
    try:
        _anchored_quote('公司甲研发投入10亿元。', fragment)
    except ValueError:
        show('partial_quote_rejected_' + fragment, True)
    else:
        show('partial_quote_rejected_' + fragment, False)
def stale(payload, request, n):
    if n == 1:
        payload['items'][0]['status'] = 'contradiction'
    for req in payload['requirements']:
        req['answer_spans'] = [{'id': 'S1', 'quote': '公司甲研发投入99亿元[E1]。'}]
_, (final, _, v, a, _) = run('公司甲研发投入99亿元[E1]。', [card('公司甲研发投入10亿元。')], reviewer=Reviewer(stale))
show('stale_round_span_cannot_pass', bool(a['edits']) and a['status'] != 'pass' and v['status'] != 'pass')
p2 = plan('对比浪潮信息与中科曙光的研发投入。', ['浪潮信息', '中科曙光'])
_, (_, _, v, a, _) = run('浪潮信息研发投入10亿元[E1]。', [card('浪潮信息研发投入10亿元。', company='浪潮信息')], p=p2, reviewer=Reviewer())
show('real_company_missing_rejected', a['status'] != 'pass', requirements=a['rounds'][0]['requirements'])
# Explicit monetary amount cannot be answered with only a ratio or headcount.
for suffix in ['研发投入占比10%', '研发团队有10个成员']:
    text = '公司甲' + suffix
    _, (final, _, v, a, _) = run(text + '[E1]。', [card(text + '。')],
        p=plan('公司甲研发投入金额是多少？'), reviewer=Reviewer())
    show('amount_requires_money_' + suffix, a['status'] != 'pass' and v['status'] != 'pass',
        answer=final, rule_status=v['status'], audit_status=a['status'], requirements=a['rounds'][0]['requirements'])

# R6: no whitespace fusion, and exact source whitespace/offsets remain intact.
for text, forged in [('公司甲研发投入1\t0亿元。', '公司甲研发投入10亿元。'),
                     ('公司甲研发投入1\r\n0亿元。', '公司甲研发投入10亿元。'),
                     ('公司甲研发投入1. 25亿元。', '公司甲研发投入1.25亿元。')]:
    try:
        _anchored_quote(text, forged)
    except ValueError:
        show('numeric_whitespace_forgery_' + repr(text), True)
    else:
        show('numeric_whitespace_forgery_' + repr(text), False)
    exact = _anchored_quote(text, text)
    show('exact_whitespace_slice_' + repr(text), exact['quote'] == text and text[exact['source_start']:exact['source_end']] == text)
print(json.dumps({'summary': {'PASS': sum(checks), 'FAIL': len(checks) - sum(checks)}}))
raise SystemExit(0 if all(checks) else 1)
