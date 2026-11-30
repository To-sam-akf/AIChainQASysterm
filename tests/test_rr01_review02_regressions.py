"""Review-02 contracts: offline real rules, hostile coverage labels, source deletion."""
import copy
import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from aika.agent_tools import AgentToolCall
from aika.agents.research_review import review_research_answer
from aika.agents.verification import verify_answer_support
from aika.api import redact_deleted_sources
from tests.test_research_review import Client, card, plan


class RealRules:
    def verify_answer_support(self, answer, p, cards, raw, question):
        return verify_answer_support(answer, p, cards, raw, question=question), AgentToolCall('verify_answer_support', {})


def reviewed(question, answer, source, transform=None):
    p = plan(question)
    cards = [card(source)]
    initial = verify_answer_support(answer, p, cards, [], question=question)
    return review_research_answer(question=question, plan=p, answer=answer,
        evidence_cards=cards, raw_cards=[], verification=initial, tools=RealRules(), client=Client(transform))


@pytest.mark.parametrize('legacy', [False, True, 'no_audit'])
@pytest.mark.parametrize('association', ['source_documents', 'rag_hits'])
def test_deleted_source_scrubs_all_derived_rules_without_touching_other_turns(monkeypatch, legacy, association):
    document = 'd' * 32
    secret = '私有LPO短引文'
    rules = {'status': 'pass', 'checks': {'private_diagnostic': secret},
        'conflict_groups': [{'claim_b': {'evidence': secret, 'title': secret}}], 'evidence_gaps': [{'gap': secret}]}
    audit = {'draft': secret, 'final': secret, 'initial_verification': copy.deepcopy(rules),
             'final_verification': copy.deepcopy(rules)}
    result = {'answer': secret, 'verification': copy.deepcopy(rules),
              'research_outputs': {'verification': copy.deepcopy(rules)},
              'diagnostics': {'agent_verification': copy.deepcopy(rules)}}
    if legacy != 'no_audit':
        result['diagnostics']['research_review'] = audit
    if association == 'source_documents' and not legacy:
        audit['source_documents'] = [document]  # private card omitted by model budget
    else:
        result['rag_hits'] = [{'chunk_id': f'knowledge:{document}:1:0', 'text': secret + '完整原文'}]
    events = [{'type': 'role_event', 'verification': copy.deepcopy(rules)},
              {'type': 'final', 'result': copy.deepcopy(result)}, {'type': 'answer_delta', 'content': secret}]
    clean = {'answer': '公开答案', 'result': {'answer': '公开答案', 'verification': copy.deepcopy(rules)}}
    original = {'turns': [{'answer': secret, 'result': result, 'events': events}, clean]}
    before = copy.deepcopy(original)
    @contextmanager
    def connection():
        yield SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchall=lambda: [{'document_id': document}]))
    monkeypatch.setattr('aika.api.knowledge_base', lambda: SimpleNamespace(
        store=SimpleNamespace(pool=SimpleNamespace(connection=connection))))
    redacted = redact_deleted_sources(original)
    turn = redacted['turns'][0]
    assert secret not in json.dumps(turn, ensure_ascii=False)
    assert turn['answer'] == turn['result']['answer'] == '[来源已删除]'
    for snapshot in [turn['result']['verification'], turn['result']['research_outputs']['verification'],
                     turn['result']['diagnostics']['agent_verification'], turn['events'][0]['verification']]:
        assert snapshot['status'] == 'warn' and snapshot['source_deleted'] is True
    assert redacted['turns'][1] == clean
    assert original == before


def test_actual_offline_langgraph_and_role_events_source_deletion():
    script = Path('docs/project-tracking/rr01-review02-evidence/integrated-redaction-probe.py')
    result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    output = json.loads(result.stdout)
    assert output['contract'] == 'PASS' and output['leaked_paths'] == []
    assert output['llm_calls']['total'] == 0


@pytest.mark.parametrize('question,text', [
    ('公司甲研发投入金额是多少？', '公司甲研发投入占比10%'),
    ('公司甲研发投入金额是多少？', '公司甲研发团队有10个成员'),
    ('公司甲研发投入是多少？', '公司甲研发投入占比10%，收入20亿元'),
    ('公司甲研发投入金额是多少？', '公司甲研发投入占比10%且收入20亿元'),
    ('公司甲研发投入金额是多少？', '公司甲研发人员人均薪酬10万元'),
    ('公司甲研发投入金额是多少？', '公司甲研发设备10台'),
    ('公司甲研发投入占比是多少？', '公司甲研发投入10亿元'),
    ('公司甲研发人数是多少？', '公司甲研发投入10亿元'),
    ('公司甲收入是多少？', '公司甲利润10亿元'),
    ('公司甲利润是多少？', '公司甲收入10亿元'),
    ('公司甲收入金额和利润率是多少？', '公司甲收入10亿元，利润20亿元'),
    ('公司甲研发投入金额及占比是多少？', '公司甲研发投入占比10%'),
    ('公司甲研发投入金额是多少？', '公司甲研发投入每人10万元'),
    ('公司甲研发投入金额、占比是多少？', '公司甲研发投入占比10%'),
    ('公司甲研发投入金额/占比是多少？', '公司甲研发投入占比10%'),
    ('公司甲设备功率是多少？', '公司甲设备功率10%'),
    ('公司甲内存容量是多少？', '公司甲内存容量10%'),
    ('公司甲端口速率是多少？', '公司甲端口速率10GB'),
])
def test_wrong_metric_or_dimension_stays_unknown_and_preserves_facts(question, text):
    draft = text + '[E1]。'
    final, _, verification, audit, _ = reviewed(question, draft, text + '。')
    assert final.startswith(draft) and not audit['edits']
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'


@pytest.mark.parametrize('question,text', [
    ('公司甲研发投入金额是多少？', '公司甲研发投入10亿元'),
    ('公司甲研发投入是多少？', '公司甲研发投入10万元'),
    ('公司甲研发投入金额是多少？', '公司甲研发投入10元'),
    ('公司甲研发投入金额是多少？', '公司甲研发投入10万美元'),
    ('公司甲研发投入占比是多少？', '公司甲研发投入占比10%'),
    ('公司甲研发人数是多少？', '公司甲研发团队有10个成员'),
    ('公司甲收入是多少？', '公司甲收入10亿元'),
    ('公司甲利润是多少？', '公司甲利润10亿元'),
    ('公司甲研发投入金额及占比是多少？', '公司甲研发投入10亿元，研发投入占比10%'),
    ('公司甲研发投入金额、占比是多少？', '公司甲研发投入10亿元，研发投入占比10%'),
    ('公司甲功率是多少？', '公司甲功率10kW'),
    ('公司甲内存容量是多少？', '公司甲内存容量10GB'),
    ('公司甲端口速率是多少？', '公司甲端口速率10Gbps'),
])
def test_matching_metric_and_dimension_can_pass(question, text):
    draft = text + '[E1]。'
    final, _, verification, audit, _ = reviewed(question, draft, text + '。')
    assert final == draft and audit['edits'] == []
    assert audit['status'] == verification['status'] == 'pass', audit


@pytest.mark.parametrize('value,expected', [('10%', 'unknown'), ('10亿元', 'covered')])
def test_table_metric_units_bind_to_their_column_and_keep_complete_rows(value, expected):
    table = f'| 公司 | 研发投入 | 收入 |\n| --- | --- | --- |\n| 公司甲 | {value}[E1] | 20亿元[E1] |'
    final, _, verification, audit, _ = reviewed('公司甲研发投入金额是多少？', table, table.replace('[E1]', ''))
    assert final.startswith(table) and not audit['edits']
    assert audit['rounds'][0]['requirements'][0]['status'] == expected
    if expected == 'unknown':
        assert audit['status'] != 'pass' and verification['status'] != 'pass'


def test_source_must_support_the_same_metric_and_unit_even_with_valid_quotes():
    draft = '公司甲研发投入10亿元[E1]。'
    final, _, verification, audit, _ = reviewed('公司甲研发投入金额是多少？', draft,
        '公司甲研发投入占比10%，收入10亿元。')
    assert final.startswith(draft) and not audit['edits']
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'


def test_reviewer_cannot_remove_frozen_unit_constraints():
    def tamper(payload, request, n):
        for row in payload['requirements']:
            row['quantity_constraints'] = []
    _, _, verification, audit, _ = reviewed('公司甲研发投入金额是多少？',
        '公司甲研发投入占比10%[E1]。', '公司甲研发投入占比10%。', tamper)
    row = audit['rounds'][0]['requirements'][0]
    assert row['quantity_constraints'] == [{'metric': '研发投入', 'dimension': 'money'}]
    assert row['status'] == 'unknown' and verification['status'] != 'pass'
