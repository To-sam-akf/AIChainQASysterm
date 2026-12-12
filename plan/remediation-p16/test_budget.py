import importlib.util
import json
from pathlib import Path
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

spec = importlib.util.spec_from_file_location('p16_budget', Path(__file__).with_name('budget.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def budget(tmp_path, **updates):
    config = dict(deadline_unix=time.time() + 60, request_limits={'model': 2, 'embedding': 1},
                  max_reserved_tokens=20000, reserved_cny_micros_per_token=33,
                  max_cost_micros=10000000, models={'model': 'fixture'})
    config.update(updates)
    path = tmp_path / 'config.json'
    path.write_text(json.dumps(config))
    (tmp_path / 'ledger.jsonl').touch(exist_ok=False)
    return module.PhysicalBudget(path, tmp_path / 'ledger.jsonl')


def payload():
    return dict(messages=[dict(role='user', content='预算反例')], max_tokens=100)


def test_concurrent_requests_and_unknown_stay_reserved(tmp_path):
    account = budget(tmp_path)
    def reserve(_):
        try:
            return account.reserve('model', payload())
        except module.BudgetExceeded:
            return None
    with ThreadPoolExecutor(6) as executor:
        admitted = [r for r in executor.map(reserve, range(6)) if r]
    assert len(admitted) == 2
    account.record(dict(event='unknown', id=admitted[0]['id']))
    with pytest.raises(module.BudgetExceeded):
        account.reserve('model', payload())


@pytest.mark.parametrize('constraint', ['token', 'fee', 'deadline', 'torn'])
def test_before_send_limits(tmp_path, constraint):
    options = {'token': {'max_reserved_tokens': 1}, 'fee': {'max_cost_micros': 1},
               'deadline': {'deadline_unix': time.time() - 1}, 'torn': {}}[constraint]
    account = budget(tmp_path, **options)
    if constraint == 'torn':
        account.ledger.write_bytes(b'{')
    with pytest.raises(module.BudgetExceeded):
        account.reserve('model', payload())


def test_known_usage_releases_only_excess_reservation(tmp_path):
    account = budget(tmp_path, request_limits={'model': 3, 'embedding': 1}, max_reserved_tokens=10000)
    first = account.reserve('model', payload())
    account.reserve('model', payload())
    with pytest.raises(module.BudgetExceeded):
        account.reserve('model', payload())
    account.record(dict(event='usage', id=first['id'], usage={'total_tokens': 100}))
    account.reserve('model', payload())


def test_usage_above_reservation_stops_new_requests(tmp_path):
    account = budget(tmp_path)
    first = account.reserve('model', payload())
    account.record(dict(event='usage', id=first['id'], usage={'total_tokens': first['reserved_tokens'] + 1}))
    with pytest.raises(module.BudgetExceeded):
        account.reserve('model', payload())
