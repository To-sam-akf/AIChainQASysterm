import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location('task_gate', Path(__file__).resolve().parents[1] / 'docs/project-tracking/task_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def valid():
    return {'features': [{'id': 'F1', 'dependencies': []}], 'tasks': [
        {'id': 'T1', 'dependencies': [], 'status': 'done', 'risk_mode': 'standard',
         'evidence': 'pytest 12 passed'},
        {'id': 'T2', 'dependencies': ['T1'], 'status': 'in_progress', 'risk_mode': 'explore'}]}


def test_valid_inventory():
    assert gate.validate(valid()) == []


def test_duplicate_unknown_and_cycle():
    d = valid(); d['features'].append({'id': 'F1', 'dependencies': ['missing']})
    assert any('unique' in e for e in gate.validate(d))
    assert any('unknown' in e for e in gate.validate(d))
    d = valid(); d['tasks'][0]['dependencies'] = ['T2']
    assert any('cycle' in e for e in gate.validate(d))


def test_lightweight_rules_drop_wip_contract_and_history():
    d = valid()
    d['tasks'].append({'id': 'T3', 'dependencies': [], 'status': 'in_progress'})
    assert gate.validate(d) == []


def test_status_blocker_evidence_dependency_and_risk_mode():
    d = valid(); d['tasks'][0]['status'] = 'unknown'
    assert any('invalid status' in e for e in gate.validate(d))
    d = valid(); d['tasks'][0]['status'] = 'done'; d['tasks'][0]['evidence'] = ''
    assert any('evidence' in e for e in gate.validate(d))
    d = valid(); d['tasks'][1].update(status='blocked', blocker='等待授权')
    assert gate.validate(d) == []
    d = valid(); d['tasks'][1].update(status='blocked', blocker='')
    assert any('blocker' in e for e in gate.validate(d))
    d = valid(); d['tasks'][0]['status'] = 'in_progress'
    assert any('unfinished dependency' in e for e in gate.validate(d))
    d = valid(); d['tasks'][0]['risk_mode'] = 'yolo'
    assert any('risk_mode' in e for e in gate.validate(d))
