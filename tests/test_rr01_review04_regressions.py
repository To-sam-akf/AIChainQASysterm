"""Review04 compound unknowns and numeric modifier ownership."""
import json
import subprocess
import sys

from tests.test_rr01_review02_regressions import reviewed


def test_independent_review04_contracts():
    result = subprocess.run([sys.executable, 'docs/project-tracking/rr01-review04-evidence/additional-probes.py'],
        capture_output=True, text=True, timeout=30)
    rows = [json.loads(line) for line in result.stdout.splitlines() if line.startswith('{')]
    assert result.returncode == 0, result.stdout + result.stderr
    assert rows[-1]['summary'] == {'PASS': 22, 'FAIL': 0}


def test_per_share_modifier_belongs_to_second_metric_and_keeps_first_total_valid():
    text = '公司甲营业收入100亿元 每股净利润12元'
    final, _, verification, audit, _ = reviewed('公司甲营业收入金额是多少？', text+'[E1]。', text+'。')
    assert audit['rounds'][0]['requirements'][0]['status'] == 'covered'
    assert audit['status'] == verification['status'] == 'pass'
    assert final == text+'[E1]。' and not audit['edits']
