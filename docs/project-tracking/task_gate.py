"""Check inventory consistency, real dependencies and declared workspace isolation.

This is not an authorization engine: user instructions and runtime resource limits
remain authoritative. Contracts, stage whitelists, WIP limits and review rounds
are not prerequisites for ordinary work.
"""
import json
import sys
from pathlib import Path

STATUSES = {'planned', 'in_progress', 'blocked', 'done'}
MODES = {'Explore', 'Standard', 'Strict'}


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def validate_workspaces(data, task_ids):
    """Optional ownership declarations; task_ids are not an execution whitelist."""
    streams = data.get('parallel_workstreams', [])
    if not isinstance(streams, list):
        return ['invalid parallel_workstreams: require a list']
    errors, ids, worktrees, assigned = [], set(), [], set()
    for stream in streams:
        if not isinstance(stream, dict):
            errors.append('invalid parallel workstream: require an object')
            continue
        ident = stream.get('id')
        if not nonempty(ident) or ident in ids:
            errors.append('parallel workstream IDs must be nonempty and unique')
        else:
            ids.add(ident)
        if not nonempty(stream.get('scope')):
            errors.append(f'parallel workstream {ident}: missing scope')
        worktree = stream.get('worktree')
        if not nonempty(worktree) or not Path(worktree).is_absolute():
            errors.append(f'parallel workstream {ident}: require an absolute worktree')
        else:
            try:
                resolved = Path(worktree).resolve()
                if any(resolved == p or resolved in p.parents or p in resolved.parents
                       for p in worktrees):
                    errors.append(f'parallel workstream {ident}: overlapping worktree')
                worktrees.append(resolved)
            except (OSError, RuntimeError, ValueError):
                errors.append(f'parallel workstream {ident}: invalid worktree')
        members = stream.get('task_ids', [])
        if not isinstance(members, list):
            errors.append(f'parallel workstream {ident}: task_ids must be a list')
            continue
        for member in members:
            if not nonempty(member) or member not in task_ids:
                errors.append(f'parallel workstream {ident}: unknown task {member}')
            elif member in assigned:
                errors.append(f'parallel workstream {ident}: duplicate task ownership {member}')
            else:
                assigned.add(member)
    return errors


def validate(data):
    if not isinstance(data, dict):
        return ['invalid inventory: require an object']
    features, tasks = data.get('features', []), data.get('tasks', [])
    if any(not isinstance(items, list) or any(not isinstance(i, dict) for i in items)
           for items in (features, tasks)):
        return ['invalid inventory: features and tasks must be lists of objects']
    items = features + tasks
    ids = [item.get('id') for item in items]
    if any(not nonempty(i) for i in ids) or len(ids) != len(set(ids)):
        return ['IDs must be nonempty and globally unique']
    errors = []
    for item in items:
        deps = item.get('dependencies', [])
        if not isinstance(deps, list) or any(not nonempty(dep) for dep in deps):
            errors.append(f'{item["id"]}: dependencies must be a list of IDs')
    if errors:
        return errors
    for label, group in [('feature', features), ('task', tasks)]:
        lookup = {item['id']: item for item in group}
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
    task_by_id = {t['id']: t for t in tasks}
    errors.extend(validate_workspaces(data, set(task_by_id)))
    for task in tasks:
        ident, status = task['id'], task.get('status')
        if not isinstance(status, str) or status not in STATUSES:
            errors.append(f'{ident}: invalid status')
        mode = task.get('mode', 'Standard')
        if not isinstance(mode, str) or mode not in MODES:
            errors.append(f'{ident}: invalid mode (Explore, Standard or Strict)')
        # Legacy history is optional; no stage-transition state machine.
        if 'history' in task:
            history = task['history']
            if (not isinstance(history, list) or not history or
                    any(not isinstance(s, str) or s not in STATUSES for s in history) or
                    history[-1] != status):
                errors.append(f'{ident}: invalid history')
        if status == 'blocked' and not nonempty(task.get('blocker')):
            errors.append(f'{ident}: missing blocker')
        if status == 'done' and not nonempty(task.get('evidence')):
            errors.append(f'{ident}: missing completion evidence')
        if isinstance(status, str) and status in {'in_progress', 'done'}:
            for dep in task.get('dependencies', []):
                if dep in task_by_id and task_by_id[dep].get('status') != 'done':
                    errors.append(f'{ident}: unfinished dependency {dep}')
    return errors


def main():
    try:
        data = json.loads(Path(__file__).with_name('features.json').read_text(encoding='utf-8'))
        errors = validate(data)
    except (OSError, ValueError, TypeError, AttributeError, RecursionError) as exc:
        errors = [f'invalid inventory: {exc}']
    for error in errors:
        print(error, file=sys.stderr)
    if not errors:
        print('Task gate: OK')
    return int(bool(errors))


if __name__ == '__main__':
    sys.exit(main())
