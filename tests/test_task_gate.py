"""Lightweight gate rejection paths and local command behavior (no services)."""
import importlib.util
import json
import os
from copy import deepcopy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('task_gate', ROOT / 'docs/project-tracking/task_gate.py')
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def inventory():
    return {'features': [{'id': 'F1'}], 'tasks': [
        {'id': 'T1', 'status': 'done', 'evidence': 'targeted checks passed'},
        {'id': 'T2', 'status': 'in_progress', 'dependencies': ['T1']},
        {'id': 'T3', 'status': 'in_progress'}]}


class TaskGateTests(unittest.TestCase):
    def test_goal_subtasks_need_no_contract_review_history_or_wip_registration(self):
        self.assertEqual(gate.validate(inventory()), [])

    def test_duplicate_ids_and_malformed_inventory(self):
        d = inventory(); d['tasks'][0]['id'] = 'F1'
        self.assertIn('unique', ' '.join(gate.validate(d)))
        for malformed in (None, [], {'tasks': {}}, {'features': [None]},
                          {'tasks': [{'id': []}]}, {'tasks': [{'id': ' '}]}):
            self.assertTrue(gate.validate(malformed), malformed)

    def test_unknown_and_circular_dependencies_in_features_and_tasks(self):
        for group in ('features', 'tasks'):
            d = inventory(); d[group][0]['dependencies'] = ['missing']
            self.assertIn('unknown dependency', ' '.join(gate.validate(d)))
            d[group][0]['dependencies'] = [d[group][0]['id']]
            self.assertIn('cycle', ' '.join(gate.validate(d)))

    def test_invalid_dependency_shape_is_rejected(self):
        for deps in (None, {}, 'T1', [[]]):
            d = inventory(); d['tasks'][1]['dependencies'] = deps
            self.assertIn('dependencies', ' '.join(gate.validate(d)))

    def test_real_dependency_blocks_active_and_done_but_not_planned(self):
        for status in ('in_progress', 'done', 'planned'):
            d = inventory(); d['tasks'][0]['status'] = 'planned'
            d['tasks'][1].update(status=status, evidence='finished')
            errors = ' '.join(gate.validate(d))
            self.assertEqual('unfinished dependency T1' in errors, status != 'planned')

    def test_done_requires_real_result_summary_not_a_separate_command(self):
        for evidence in ('', ' ', None, {}, False):
            d = inventory(); d['tasks'][0]['evidence'] = evidence
            self.assertIn('completion evidence', ' '.join(gate.validate(d)))

    def test_blocked_requires_a_reason(self):
        d = inventory(); d['tasks'][1]['status'] = 'blocked'
        self.assertIn('missing blocker', ' '.join(gate.validate(d)))
        d['tasks'][1]['blocker'] = 'required source unavailable'
        self.assertEqual(gate.validate(d), [])

    def test_valid_statuses_and_optional_modes(self):
        for mode in ('Explore', 'Standard', 'Strict'):
            d = inventory(); d['tasks'][1]['mode'] = mode
            self.assertEqual(gate.validate(d), [])
        for field in ('status', 'mode'):
            for value in ('unknown', None, []):
                d = inventory(); d['tasks'][1][field] = value
                self.assertIn('invalid ' + field, ' '.join(gate.validate(d)))

    def test_legacy_history_is_optional_without_transition_approvals(self):
        d = inventory(); d['tasks'][0]['history'] = ['planned', 'done']
        self.assertEqual(gate.validate(d), [])
        for history in ([], None, ['planned'], ['invalid', 'done'], [[]]):
            d['tasks'][0]['history'] = history
            self.assertIn('invalid history', ' '.join(gate.validate(d)))

    def test_workspace_declarations_need_no_authorization_text_or_task_whitelist(self):
        d = inventory(); d['parallel_workstreams'] = [
            {'id': 'a', 'worktree': '/work/a', 'scope': 'implementation'},
            {'id': 'b', 'worktree': '/work/b', 'scope': 'experiments'}]
        # Multiple tasks may belong to one workspace. New tasks need no membership approval.
        d['parallel_workstreams'][0]['task_ids'] = ['T2', 'T3']
        self.assertEqual(gate.validate(d), [])
        d['tasks'].append({'id': 'T4', 'status': 'in_progress'})
        self.assertEqual(gate.validate(d), [])
        d['parallel_workstreams'] = []
        self.assertEqual(gate.validate(d), [])

    def test_invalid_workspace_declarations_are_rejected(self):
        for streams in (None, {}, '', ['invalid']):
            d = inventory(); d['parallel_workstreams'] = streams
            self.assertTrue(gate.validate(d))
        base = {'id': 'a', 'scope': 'work', 'worktree': '/work/a'}
        for field, value in (('id', []), ('scope', ''), ('worktree', 'relative'),
                             ('task_ids', 'T1'), ('task_ids', ['missing']),
                             ('task_ids', [[]]), ('task_ids', ['T1', 'T1'])):
            d = inventory(); s = deepcopy(base); s[field] = value
            d['parallel_workstreams'] = [s]
            self.assertTrue(gate.validate(d), (field, value))
        d = inventory(); d['parallel_workstreams'] = [base, dict(base, worktree='/work/b')]
        self.assertIn('unique', ' '.join(gate.validate(d)))

    def test_overlap_and_symlink_aliases_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp); (base / 'a').mkdir(); (base / 'alias').symlink_to(base / 'a')
            for path in (base / 'a', base / 'a/child', base, base / 'alias'):
                d = inventory(); d['parallel_workstreams'] = [
                    {'id': 'a', 'scope': 'first', 'worktree': str(base / 'a')},
                    {'id': 'b', 'scope': 'second', 'worktree': str(path)}]
                self.assertIn('overlapping worktree', ' '.join(gate.validate(d)))

    def test_real_inventory_preserves_dependencies_without_stage_whitelist(self):
        d = json.loads(Path(gate.__file__).with_name('features.json').read_text())
        self.assertEqual(gate.validate(d), [])
        tasks = {t['id']: t for t in d['tasks']}
        self.assertEqual(tasks['HR-04']['dependencies'], ['HR-03'])
        # Exercise the dependency in a copy; the real experiment may be complete.
        tasks['HR-04'].update(status='in_progress', history=['planned', 'in_progress'])
        self.assertEqual(gate.validate(d), [])
        tasks['HR-03'].update(status='planned', history=['planned'])
        self.assertIn('unfinished dependency HR-03', ' '.join(gate.validate(d)))

    def test_gate_cli_accepts_real_inventory_and_rejects_bad_copy(self):
        result = subprocess.run([sys.executable, gate.__file__], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'Task gate: OK')
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / 'task_gate.py'; shutil.copyfile(gate.__file__, script)
            for data in ({'tasks': [{'id': 'bad', 'status': 'done'}]}, None, '{bad json'):
                (Path(tmp) / 'features.json').write_text(json.dumps(data) if not isinstance(data, str) else data)
                result = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 1, result.stdout)


class InitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        tracking = self.root / 'docs/project-tracking'; tracking.mkdir(parents=True)
        for name in ('init.sh', 'task_gate.py'):
            shutil.copyfile(ROOT / 'docs/project-tracking' / name, tracking / name)
        (tracking / 'features.json').write_text(json.dumps(inventory()))
        self.script = tracking / 'init.sh'

    def run_init(self, *args):
        return subprocess.run(['bash', str(self.script), *args], capture_output=True, text=True)

    def test_gate_and_empty_check_work_without_a_venv_or_frontend(self):
        for command in ('task-gate', 'check', 'verify-task'):
            result = self.run_init(command)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('Task gate: OK', result.stdout)
            if command != 'task-gate':
                self.assertIn('尚未运行任务测试', result.stdout)

    def test_targeted_check_forwards_arguments_and_clears_service_configuration(self):
        python = self.root / '.venv/bin/python'; python.parent.mkdir(parents=True)
        # Stub only the test runner; the actual standard-library inventory gate still executes.
        python.write_text('#!' + sys.executable + '\n' + '''import os, subprocess, sys
if sys.argv[1:3] == ['-m', 'pytest']:
    assert sys.argv[3:] == ['-q', 'tests/test_target.py', '-k', 'a or b']
    for key in ('DATABASE_URL', 'TEST_DATABASE_URL', 'LLM_API_KEY', 'EMBEDDING_MODEL'):
        assert os.environ[key] == ''
    assert os.environ['QA_DISABLE_POSTGRES'] == 'true'
    assert os.environ['QA_GRAPH_BACKEND'] == 'csv'
    print('targeted runner stub: OK')
    sys.exit(7)  # Failures must propagate through both aliases.
sys.exit(subprocess.call([sys.executable, *sys.argv[1:]]))
''')
        python.chmod(0o755)
        for command in ('check', 'verify-task'):
            result = self.run_init(command, 'tests/test_target.py', '-k', 'a or b')
            self.assertEqual(result.returncode, 7, result.stderr)
            self.assertIn('targeted runner stub: OK', result.stdout)

    def test_bad_inventory_stops_check_before_testing(self):
        (self.script.parent / 'features.json').write_text('{bad json')
        result = self.run_init('check', 'tests/test_target.py')
        self.assertEqual(result.returncode, 1)
        self.assertIn('invalid inventory', result.stderr)
        self.assertNotIn('缺少 Python 环境', result.stderr)

    def test_unknown_command_is_rejected(self):
        self.assertEqual(self.run_init('unknown').returncode, 2)


if __name__ == '__main__':
    unittest.main()
