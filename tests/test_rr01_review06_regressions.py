"""Review06: amount wording, generic denominators and qualitative controls."""
import json
import subprocess
import sys

import pytest

from tests.test_rr01_review02_regressions import reviewed


def test_independent_review06_contracts():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review06-evidence/additional-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[-1]['summary'] == {'PASS': 10, 'FAIL': 0}


def test_per_employee_amount_cannot_answer_total_profit():
    text = '公司甲营业收入100亿元 每位技术员工的净利润12万元'
    final, _, verification, audit, _ = reviewed('公司甲净利润数额分别是？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']


def test_per_employee_modifier_does_not_poison_neighbor_income():
    text = '公司甲营业收入100亿元 每位技术员工的净利润12万元'
    final, _, verification, audit, _ = reviewed('公司甲营业收入金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'covered'
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']


def test_data_center_word_is_not_an_amount_question():
    text = '公司甲数据中心采用液冷技术路线'
    final, _, verification, audit, _ = reviewed('公司甲数据中心技术路线？', text+'[E1]。', text+'。')
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']


@pytest.mark.parametrize('value,expected', [('12台', 'unknown'), ('12万元', 'covered')])
def test_explicit_equipment_money_is_not_dropped_as_a_default_count(value, expected):
    text = f'公司甲设备{value}，净利润12亿元'
    final, _, verification, audit, _ = reviewed('公司甲设备金额和净利润金额分别是多少？', text+'[E1]。', text+'。')
    row = audit['rounds'][0]['requirements'][0]
    assert {'metric': '数量', 'dimension': 'money'} in row['quantity_constraints']
    assert row['status'] == expected
    if expected == 'unknown':
        assert audit['status'] != 'pass' and verification['status'] != 'pass'
    else:
        assert audit['status'] == verification['status'] == 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']
