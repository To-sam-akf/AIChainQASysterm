"""RR-01 independent negatives promoted to executable preservation contracts."""
import json
import subprocess
import sys

import pytest

from aika.agents.research_review import ReviewLimits
from tests.test_research_review import Client, Tools, card, run


@pytest.fixture(scope='module')
def original_probes():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review-probes.py'],
                            capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    return result, {r['probe']: r for r in rows if 'probe' in r}


@pytest.mark.parametrize('name', [
    'deleted_source_outside_pool', 'compound_fact_loss', 'table_fallback_row_deletion',
    'fallback_compound_deletion', 'stale_deterministic_verification',
    'partial_quote_replacement', 'numeric_whitespace_quote', 'invalid_payload_safe',
])
def test_original_review_contracts(original_probes, name):
    process, rows = original_probes
    assert name in rows, process.stderr
    assert rows[name]['contract'] == 'PASS', rows[name]


@pytest.mark.parametrize('join', ['且', '兼有', '并伴随', '；', '，', ' / '])
def test_preserve_all_neighboring_facts_without_conjunction_enumeration(join):
    draft = f'公司甲研发投入10亿元{join}收入99亿元[E1]。'
    def change(result, request, n):
        result['items'][-1].update(status='contradiction', evidence=[{
            'id': 'E1', 'quote': '公司甲收入20亿元。'}])
    answer, _, verification, audit, _ = run(Client(change), answer=draft,
        cards=[card('公司甲研发投入10亿元。公司甲收入20亿元。')])
    assert '研发投入10亿元' in answer
    assert not (audit['status'] == 'pass' and '研发投入10亿元' not in answer)


def test_model_covered_label_without_answer_location_cannot_pass():
    def change(result, request, n):
        for req in result['requirements']:
            req.pop('answer_spans', None)
    _, _, verification, audit, _ = run(Client(change))
    assert audit['status'] != 'pass' and verification['status'] != 'pass'


@pytest.mark.parametrize('span', [{'id': 'S99', 'quote': '伪造'},
                                  {'id': 'S1', 'quote': '公司甲研发'}])
def test_wrong_task_answer_location_cannot_pass(span):
    def change(result, request, n):
        for req in result['requirements']:
            req['answer_spans'] = [span]
    _, _, verification, audit, _ = run(Client(change))
    assert audit['status'] != 'pass' and verification['status'] != 'pass'


@pytest.mark.parametrize('source,quote', [
    ('公司甲研发投入1 0亿元。', '公司甲研发投入10亿元。'),
    ('公司甲研发投入1\n0亿元。', '公司甲研发投入10亿元。'),
    ('公司甲研发投入1. 0亿元。', '公司甲研发投入1.0亿元。'),
])
def test_quotes_never_join_numeric_tokens(source, quote):
    def change(result, request, n):
        result['items'][0]['evidence'][0]['quote'] = quote
    answer, _, verification, audit, _ = run(Client(change), cards=[card(source)])
    assert not audit['edits'] and verification['status'] != 'pass'


def test_prefix_quote_cannot_replace_or_pass_even_with_covered_labels():
    def change(result, request, n):
        result['items'][0].update(status='contradiction' if n == 1 else 'supported',
                                 evidence=[{'id': 'E1', 'quote': '公司甲研发'}])
    draft = '公司甲研发投入99亿元[E1]。'
    answer, _, verification, audit, _ = run(Client(change), answer=draft)
    assert not audit['edits'] and answer.startswith(draft)
    assert audit['status'] != 'pass'


def test_numeric_question_requires_substantive_answer_even_with_valid_locations():
    def change(result, request, n):
        for req in result['requirements']:
            req['answer_spans'] = [{'id': s['id'], 'quote': s['text']} for s in request['statements']]
    _, _, verification, audit, _ = run(Client(change), answer='公司甲开展研发[E1]。',
                                        cards=[card('公司甲开展研发。')])
    assert audit['status'] != 'pass' and verification['status'] != 'pass'


@pytest.mark.parametrize('limits,raw_only,empty', [
    (ReviewLimits(cards=0), False, False),
    (ReviewLimits(evidence_chars=1), False, False),
    (ReviewLimits(cards=0), True, False),
    (ReviewLimits(), True, True),
])
def test_source_retention_is_independent_of_pool_budget(monkeypatch, limits, raw_only, empty):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from aika.api import redact_deleted_sources
    from aika.agents.research_review import review_research_answer
    from tests.test_research_review import plan
    document = 'b' * 32
    private = card('' if empty else '公司甲私有研发投入10亿元。',
                   semantic_ref_id=f'knowledge:{document}:1:0')
    p = plan()
    draft = '公司甲私有研发投入10亿元[E1]。'
    _, _, _, audit, _ = review_research_answer(question=p.question, plan=p, answer=draft,
        evidence_cards=[] if raw_only else [private], raw_cards=[private] if raw_only else [],
        verification={'status': 'pass'}, tools=Tools(), client=None, limits=limits)
    assert document in audit['source_documents']
    assert not any(document in json.dumps(row) for row in audit['evidence'])
    @contextmanager
    def connection():
        yield SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchall=lambda: [{'document_id': document}]))
    monkeypatch.setattr('aika.api.knowledge_base', lambda: SimpleNamespace(
        store=SimpleNamespace(pool=SimpleNamespace(connection=connection))))
    original = {'turns': [{'answer': draft, 'result': {'answer': draft, 'diagnostics': {'research_review': audit}},
        'events': [{'type': 'answer_delta', 'content': draft}, {'type': 'final', 'result': {'answer': draft}}]}]}
    redacted = redact_deleted_sources(original)
    review = redacted['turns'][0]['result']['diagnostics']['research_review']
    assert review['source_deleted'] and '私有' not in json.dumps(redacted, ensure_ascii=False)
    assert original['turns'][0]['result']['diagnostics']['research_review']['draft'] == draft


def test_legacy_audit_uses_deleted_source_association_from_its_turn(monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from aika.api import redact_deleted_sources
    document = 'c' * 32
    @contextmanager
    def connection():
        yield SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchall=lambda: [{'document_id': document}]))
    monkeypatch.setattr('aika.api.knowledge_base', lambda: SimpleNamespace(
        store=SimpleNamespace(pool=SimpleNamespace(connection=connection))))
    original = {'turns': [{'answer': '', 'result': {'answer': '',
        'evidence_cards': [{'semantic_ref_id': f'knowledge:{document}:1:0', 'evidence': '原文'}],
        'diagnostics': {'research_review': {'draft': '私有摘要', 'final': '私有终稿', 'evidence': []}}}, 'events': []}]}
    result = redact_deleted_sources(original)
    assert '私有' not in json.dumps(result, ensure_ascii=False)


def test_exact_source_whitespace_is_preserved_with_offsets():
    from aika.agents.research_review import _anchored_quote
    source = '前一句。\n公司甲研发投入1 0亿元。\n后一句。'
    quote = '公司甲研发投入1 0亿元。'
    link = _anchored_quote(source, quote)
    assert source[link['source_start']:link['source_end']] == quote == link['quote']


def test_complete_numeric_repair_preserves_all_other_bytes_and_source_offsets():
    def change(result, request, n):
        if n == 1:
            result['items'][0]['status'] = 'contradiction'
    draft = '公司甲研发投入99亿元[E1]。'
    source = '公司甲研发投入10亿元。'
    answer, _, verification, audit, _ = run(Client(change), answer=draft, cards=[card(source)])
    assert answer == draft.replace('99', '10')
    assert audit['status'] == verification['status'] == 'pass'
    edit = audit['edits'][0]
    link = edit['source_quote']
    assert source[link['source_start']:link['source_end']] == link['quote']
    assert audit['rounds'][-1]['requirements'][0]['answer_spans'][0]['quote'] == answer


def test_table_deterministic_failure_retains_exact_rows_and_fail():
    from aika.agents.verification import verify_answer_support
    from aika.agents.research_review import review_research_answer
    from tests.test_research_review import plan
    draft = '| 公司 | 研发 |\n| --- | --- |\n| 公司甲 | 10亿元[E1] |\n| 公司甲 | 99亿元[E1] |'
    cards = [card('公司甲研发投入10亿元。')]
    p = plan()
    initial = verify_answer_support(draft, p, cards, [], question=p.question)
    assert initial['status'] == 'fail'
    answer, _, verification, audit, _ = review_research_answer(question=p.question, plan=p,
        answer=draft, evidence_cards=cards, raw_cards=[], verification=initial, tools=Tools(), client=None)
    assert answer.startswith(draft) and audit['edits'] == []
    assert verification['status'] == 'fail' and audit['status'] == 'warn'


def test_complete_compound_quote_changes_only_the_wrong_number():
    source = '公司甲研发投入10亿元且收入20亿元。'
    draft = '公司甲研发投入10亿元且收入99亿元[E1]。'
    def change(result, request, n):
        if n == 1:
            result['items'][0]['status'] = 'contradiction'
    answer, _, verification, audit, _ = run(Client(change), answer=draft, cards=[card(source)])
    assert answer == draft.replace('99', '20')
    assert verification['status'] == audit['status'] == 'pass'
    assert len(audit['edits']) == 1


def test_stale_previous_round_answer_span_cannot_pass_after_repair():
    draft = '公司甲研发投入99亿元[E1]。'
    def change(result, request, n):
        if n == 1:
            result['items'][0]['status'] = 'contradiction'
        for req in result['requirements']:
            req['answer_spans'] = [{'id': 'S1', 'quote': draft}]
    answer, _, verification, audit, _ = run(Client(change), answer=draft)
    assert audit['edits'] and '10亿元' in answer
    assert audit['status'] != 'pass' and verification['status'] != 'pass'


def test_year_does_not_count_as_the_requested_amount():
    def change(result, request, n):
        for req in result['requirements']:
            req['answer_spans'] = [{'id': s['id'], 'quote': s['text']} for s in request['statements']]
    _, _, verification, audit, _ = run(Client(change), answer='公司甲2025年开展研发[E1]。',
                                        cards=[card('公司甲2025年开展研发。')])
    assert audit['status'] != 'pass' and verification['status'] != 'pass'


def test_task_coverage_cannot_omit_a_real_company_while_marking_it_covered():
    from aika.agents.research_review import review_research_answer
    from aika.question_planner import QuestionPlan
    p = QuestionPlan(question='对比浪潮信息与中科曙光的研发投入。', answer_type='company_compare',
                     companies=['浪潮信息', '中科曙光'])
    source = card('浪潮信息研发投入10亿元。')
    _, _, verification, audit, _ = review_research_answer(question=p.question, plan=p,
        answer='浪潮信息研发投入10亿元[E1]。', evidence_cards=[source], raw_cards=[],
        verification={'status': 'pass'}, tools=Tools(), client=Client())
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert next(r for r in audit['rounds'][0]['requirements'] if r['requirement'] == '中科曙光')['status'] == 'unknown'
