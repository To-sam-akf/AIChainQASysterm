"""Validate the feature/task inventory with the lightweight Harness V2 rules.

Only constraints that carry real risk are checked:

- IDs are nonempty and globally unique;
- dependencies exist and do not form a cycle (per collection);
- status is one of the known values;
- a blocked item names its blocker, a done task points at evidence;
- a task in progress or done has all its task dependencies done;
- an optional ``risk_mode`` is one of explore/standard/strict.

Stage contracts, WIP limits and transition histories are deliberately not
enforced: they added process without protecting delivery.
"""
import json
import sys
from pathlib import Path

STATUSES = {'planned', 'in_progress', 'done', 'blocked'}
RISK_MODES = {'explore', 'standard', 'strict'}


def dependency_errors(label, lookup):
    errors = []
    visiting, visited = set(), set()

    def visit(node):
        if node in visiting:
            errors.append(f'{label} dependency cycle: {node}')
            return
        if node in visited:
            return
        visiting.add(node)
        for dep in lookup[node].get('dependencies', []):
            if dep not in lookup:
                errors.append(f'{label} {node}: unknown dependency {dep}')
            else:
                visit(dep)
        visiting.remove(node)
        visited.add(node)

    for node in lookup:
        visit(node)
    return errors


def validate(data):
    errors = []
    features, tasks = data.get('features', []), data.get('tasks', [])
    all_items = features + tasks
    ids = [item.get('id') for item in all_items]
    if any(not isinstance(i, str) or not i for i in ids) or len(ids) != len(set(ids)):
        errors.append('IDs must be nonempty and globally unique')
    for label, items in [('feature', features), ('task', tasks)]:
        errors.extend(dependency_errors(label, {item.get('id'): item for item in items}))
    task_by_id = {t.get('id'): t for t in tasks}
    for task in tasks:
        ident, status = task.get('id'), task.get('status')
        if status not in STATUSES:
            errors.append(f'{ident}: invalid status {status!r}')
            continue
        mode = task.get('risk_mode')
        if mode is not None and mode not in RISK_MODES:
            errors.append(f'{ident}: invalid risk_mode {mode!r}')
        if status == 'blocked' and not str(task.get('blocker', '')).strip():
            errors.append(f'{ident}: missing blocker')
        if status == 'done' and not str(task.get('evidence', '')).strip():
            errors.append(f'{ident}: missing evidence')
        if status in {'in_progress', 'done'}:
            for dep in task.get('dependencies', []):
                if dep in task_by_id and task_by_id[dep].get('status') != 'done':
                    errors.append(f'{ident}: unfinished dependency {dep}')
    return errors


def main():
    try:
        data = json.loads(Path(__file__).with_name('features.json').read_text(encoding='utf-8'))
        errors = validate(data)
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        errors = [f'invalid inventory: {exc}']
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print('Task gate: OK')
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
