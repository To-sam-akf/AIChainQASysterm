"""Review05: every unresolved quantitative task and complete modifier phrases."""
import json
import subprocess
import sys

import pytest

from tests.test_rr01_review02_regressions import reviewed


def test_independent_review05_contracts():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review05-evidence/additional-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[-1]['summary'] == {'PASS': 10, 'FAIL': 0}


@pytest.mark.parametrize('question', ['公司甲总资产和净利润金额分别是多少？', '公司甲总资产和净利润分别几元？'])
def test_unrecognized_asset_metric_is_not_dropped_before_known_profit(question):
    text = '公司甲净利润12亿元'
    final, _, verification, audit, _ = reviewed(question, text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']


def test_extended_per_share_modifier_cannot_answer_total_profit():
    text = '公司甲营业收入100亿元 每股调整后的净利润12元'
    final, _, verification, audit, _ = reviewed('公司甲净利润金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'unknown'
    assert audit['status'] != 'pass' and verification['status'] != 'pass'
    assert final.startswith(text+'[E1]。') and not audit['edits']


def test_extended_modifier_preserves_correct_neighbor_coverage():
    text = '公司甲营业收入100亿元 每股调整后的净利润12元'
    final, _, verification, audit, _ = reviewed('公司甲营业收入金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'covered'
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']
