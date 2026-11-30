"""Fixed numeric boundary matrix: real rules and hostile coverage labels, no services."""
import json
import subprocess
import sys

import pytest

from tests.test_rr01_review02_regressions import reviewed


def assert_preserved(final, audit, draft, source):
    assert final.startswith(draft) and audit['draft'] == draft and not audit['edits']
    for item in audit['rounds'][0]['items']:
        for link in item['evidence']:
            assert source[link['source_start']:link['source_end']] == link['quote']


def test_independent_review09_contracts():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review09-evidence/additional-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[-1]['summary'] == {'PASS': 10, 'FAIL': 0}


@pytest.mark.parametrize('number', ['2 00', "2'00", '2, 000', '2 ,000', '2,34,567', '2，000', '2.00.0', '2/00', '2e3'])
def test_invalid_numeric_fragment_cannot_supply_a_suffix_amount(number):
    text = f'公司甲净利润{number}万元'
    draft, source = text+'[E1]。', text+'。'
    final, _, verification, audit, _ = reviewed('公司甲净利润金额是多少？', draft, source)
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert_preserved(final, audit, draft, source)


@pytest.mark.parametrize('number', ['200', '2.5', '2,000', '2,345,678'])
def test_complete_legal_numeric_fragment_can_pass(number):
    text = f'公司甲净利润{number}万元'
    draft, source = text+'[E1]。', text+'。'
    final, _, verification, audit, _ = reviewed('公司甲净利润金额是多少？', draft, source)
    assert audit['status'] == verification['status'] == 'pass'
    assert final == draft
    assert_preserved(final, audit, draft, source)


@pytest.mark.parametrize('count', ['2, 000', '2 ,000', '2， 000', '2\t,000'])
@pytest.mark.parametrize('metric,expected', [('净利润', 'unknown'), ('营业收入', 'covered')])
def test_numeric_separator_whitespace_keeps_denominator_ownership(count, metric, expected):
    text = f'公司甲营业收入100亿元 每{count}名员工的净利润12万元'
    draft, source = text+'[E1]。', text+'。'
    final, _, verification, audit, _ = reviewed(f'公司甲{metric}金额是多少？', draft, source)
    assert audit['rounds'][0]['requirements'][0]['status'] == expected
    if expected == 'unknown':
        assert audit['status'] != 'pass' and verification['status'] != 'pass'
    else:
        assert audit['status'] == verification['status'] == 'pass'
    assert_preserved(final, audit, draft, source)


@pytest.mark.parametrize('header,expected', [('净利润（万元/10人）', 'unknown'), ('净利润', 'covered')])
def test_table_denominator_is_not_a_bare_money_unit(header, expected):
    draft = f'| 公司 | {header} | 营业收入 |\n| --- | --- | --- |\n| 公司甲 | 12万元[E1] | 100亿元[E1] |'
    source = draft.replace('[E1]', '')
    final, _, verification, audit, _ = reviewed('公司甲净利润金额是多少？', draft, source)
    assert audit['rounds'][0]['requirements'][0]['status'] == expected
    if expected == 'unknown':
        assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert_preserved(final, audit, draft, source)
