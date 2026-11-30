"""Additional independent review failures: precise financial indicators and provenance."""
import json
import subprocess
import sys

import pytest

from tests.test_rr01_review02_regressions import reviewed


def test_independent_review03_contracts():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review03-evidence/independent-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[-1]['summary'] == {'PASS': 23, 'FAIL': 0}


@pytest.mark.parametrize('metric', ['净利润', '归母净利润', '扣非净利润', '毛利润', '营业利润', '利润总额',
                                   '营业收入', '主营业务收入', '其他业务收入'])
def test_specific_financial_metric_can_pass_with_exact_support(metric):
    question = f'公司甲{metric}金额是多少？'
    text = f'公司甲{metric}12亿元'
    final, _, verification, audit, _ = reviewed(question, text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'covered'
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']


@pytest.mark.parametrize('question,text', [
    ('公司甲归母净利润金额是多少？', '公司甲扣非归母净利润12亿元'),
    ('公司甲净利润金额是多少？', '公司甲每股净利润12元'),
    ('公司甲净利润金额是多少？', '公司甲净利润12元/股'),
    ('公司甲销售费用金额是多少？', '公司甲管理费用12亿元'),
])
def test_financial_qualifier_and_denominator_cannot_be_substituted(question, text):
    final, _, verification, audit, _ = reviewed(question, text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']
