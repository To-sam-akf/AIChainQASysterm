"""Review07 contracts; the pre-existing qualitative rule failure stays visible."""
import json
import subprocess
import sys

from tests.test_rr01_review02_regressions import reviewed


def test_independent_review07_p1s_and_existing_control_failure():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review07-evidence/additional-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    probes = {row['probe']: row for row in rows if 'probe' in row}
    failed = [row for row in probes.values() if row['contract'] == 'FAIL']
    assert result.returncode == 1, result.stdout + result.stderr
    assert [row['probe'] for row in failed] == ['qualitative_income_source'], result.stdout
    assert failed[0]['initial_rules'] == failed[0]['final_rules'] == 'fail'
    assert rows[-1]['summary'] == {'PASS': 9, 'FAIL': 1}


def test_numbered_employee_denominator_cannot_answer_total():
    text = '公司甲营业收入100亿元 每10名员工调整后的净利润12万元'
    final, _, verification, audit, _ = reviewed('公司甲净利润金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']


def test_completed_per_unit_value_does_not_lend_its_modifier_to_next_income():
    text = '公司甲研发投入每人12万元 营业收入100亿元'
    final, _, verification, audit, _ = reviewed('公司甲营业收入金额是多少？', text+'[E1]。', text+'。')
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']


def test_numbered_denominator_does_not_poison_previous_income():
    text = '公司甲营业收入100亿元 每10名员工调整后的净利润12万元'
    final, _, verification, audit, _ = reviewed('公司甲营业收入金额是多少？', text+'[E1]。', text+'。')
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']


def test_equipment_purchase_amount_positive():
    text = '公司甲设备采购额12万元，净利润12亿元'
    final, _, verification, audit, _ = reviewed('公司甲设备采购额和净利润金额分别是多少？', text+'[E1]。', text+'。')
    row = audit['rounds'][0]['requirements'][0]
    assert {'metric': '数量', 'dimension': 'money'} in row['quantity_constraints']
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']
