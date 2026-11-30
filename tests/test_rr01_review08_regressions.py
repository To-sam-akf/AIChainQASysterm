"""Review08: numeric punctuation stays in the source; no partial amount parsing."""
import json
import subprocess
import sys

import pytest

from tests.test_rr01_review02_regressions import reviewed


def test_independent_review08_contracts():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review08-evidence/additional-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[-1]['summary'] == {'PASS': 10, 'FAIL': 0}


@pytest.mark.parametrize('count', ['1,000', '1，000', '1,00', '1 000', "1'000"])
@pytest.mark.parametrize('metric,expected', [('净利润', 'unknown'), ('营业收入', 'covered')])
def test_numeric_commas_keep_denominator_and_neighbor_separate(count, metric, expected):
    text = f'公司甲营业收入100亿元 每{count}名员工的净利润12万元'
    final, _, verification, audit, _ = reviewed(f'公司甲{metric}金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == expected
    if expected == 'unknown':
        assert audit['status'] != 'pass' and verification['status'] != 'pass'
    else:
        assert audit['status'] == verification['status'] == 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']


@pytest.mark.parametrize('amount,expected', [('1,000万元', 'covered'), ('1,00万元', 'unknown')])
def test_amount_grouping_is_not_silently_rewritten_or_partially_used(amount, expected):
    text = '公司甲净利润'+amount
    final, _, verification, audit, _ = reviewed('公司甲净利润金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == expected
    if expected == 'unknown':
        assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']
