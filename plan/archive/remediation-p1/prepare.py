"""Create an append-only P1 execution root. No business or historical writes."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

REPO = Path(__file__).resolve().parents[3]
OLD = Path('/tmp/aika-stream-perf-yUs0ZU')
HERE = Path(__file__).resolve().parent


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def manifest(root):
    result = {}
    for p in sorted(root.rglob('*')):
        if p.is_symlink():
            raise RuntimeError(f'Symlink requires explicit review: {p}')
        if p.is_file() and '__pycache__' not in p.parts:
            result[str(p.relative_to(root))] = {'bytes': p.stat().st_size, 'sha256': sha(p)}
    return result


def copy_verified(source, target):
    before = manifest(source)
    shutil.copytree(source, target)
    assert before == manifest(source) == manifest(target), str(source)
    for name in before:
        a, b = (source / name).stat(), (target / name).stat()
        assert (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino), name
    return before


def main():
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    root = Path.home() / '.codex/experiments' / ('aika-persistence-p1-' + stamp)
    root.mkdir(parents=True, exist_ok=False)
    root.chmod(0o700)
    (root / 'backup').mkdir()
    for name, args in [('status.txt', ['status', '--short', '--untracked-files=all']),
                       ('head.txt', ['rev-parse', 'HEAD']),
                       ('unstaged.patch', ['diff', '--binary']),
                       ('staged.patch', ['diff', '--cached', '--binary'])]:
        (root / 'backup' / name).write_bytes(subprocess.check_output(['git', *args], cwd=REPO))
    print(root, flush=True)
    old_cfg = json.loads((OLD / 'config.json').read_text())
    for name, expected in old_cfg['git']['code_sha256'].items():
        assert sha(REPO / name) == expected, ('unreviewed code drift', name)
    originals = json.loads((OLD / 'source-hashes.json').read_text())['originals']
    for name, info in originals.items():
        assert sha(Path(name)) == info['sha256'], ('original drift', name)
    # Preserve all historical outcomes, including unsuccessful/intermediate runs.
    history = {str(OLD): manifest(OLD)}
    for name in ['perf-p7', 'perf-p8', 'perf-p9']:
        history[str(REPO / 'plan' / name)] = manifest(REPO / 'plan' / name)
    write(root / 'history-before.json', history)
    backups = {}
    for source, name in [(REPO / 'data/conversations', 'current-conversations'),
                         (OLD / 'source', 'historical-source'),
                         (OLD / 'p3-fixture', 'p3-fixture')]:
        backups[name] = copy_verified(source, root / 'backup' / name)
    snapshot = root / 'code-snapshot'
    snapshot.mkdir()
    for directory in ['aika', 'tests/support']:
        shutil.copytree(REPO / directory, snapshot / directory,
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for name in ['pyproject.toml', 'uv.lock', 'AGENTS.md']:
        shutil.copy2(REPO / name, snapshot / name)
    backups['code-snapshot'] = manifest(snapshot)
    write(root / 'backup-manifest.json', backups)
    copy_verified(root / 'backup/p3-fixture', root / 'p3-fixture')
    # Re-read the complete backup in a separate directory before using any fixture.
    copy_verified(root / 'backup/current-conversations', root / 'restore-check')
    copy_verified(root / 'backup/historical-source/conversations', root / 'fixtures/historical-defect/conversations')
    (root / 'fixtures/synthetic').mkdir(parents=True)
    (root / 'runs').mkdir()
    source_meta = json.loads((root / 'p3-fixture/fixture.json').read_text())
    write(root / 'fixture-provenance.json', {
        'performance': {'kind': 'historical-derived-P3', 'real_resume': False,
                        'source': str(OLD / 'p3-fixture'), 'metadata': source_meta},
        'historical_defect': {'kind': 'historical-independent-copy', 'audits_added': False,
                              'contract': 'legacy; no upgrade or publish in p1'},
        'synthetic': {'kind': 'synthetic-new-task', 'historical': False,
                      'contract': 'current schema only; future contract not implemented'}})
    write(root / 'originals.json', originals)
    for name in ['driver.py', 'replay_fixture.py', 'p5_guard.py', 'isolation.py',
                 'analyze.py', 'pins.py', 'counts.py', 'verify.py', 'selftest.py']:
        shutil.copy2(HERE / name, root / name)
    thresholds = json.loads((REPO / 'plan/archive/perf-p9/config.json').read_text())
    cfg = {
        'schema_version': 1, 'phase': 'remediation-p1', 'mode': 'Explore',
        'root': str(root), 'repo': str(snapshot), 'original_repo': str(REPO),
        'head': (root / 'backup/head.txt').read_text().strip(),
        'python': sys.version, 'executable': sys.executable, 'uname': list(os.uname()),
        'code_sha256': {n: v['sha256'] for n, v in manifest(snapshot).items()},
        'scripts_sha256': {n: sha(root / n) for n in ['driver.py', 'replay_fixture.py',
            'p5_guard.py', 'isolation.py', 'analyze.py', 'pins.py', 'counts.py', 'verify.py', 'selftest.py']},
        'fixture_json_sha256': sha(root / 'p3-fixture/fixture.json'),
        'originals_manifest_sha256': sha(root / 'originals.json'),
        'backup_manifest_sha256': sha(root / 'backup-manifest.json'),
        'historical_manifest_sha256': sha(root / 'history-before.json'),
        'cache': 'warm-cache; no cache eviction', 'warmup_fragments': 8,
        'warmup': [[r, g] for r in [20, 5] for g in 'BC'],
        'idle': {'repeats': 3, 'seconds': 60},
        'schedule': [[r, g, rep] for r in [20, 5] for rep, order in [(1, 'BC'), (2, 'CB'), (3, 'BC')] for g in order],
        'rates': [20, 5], 'timeouts_s': {'20': 180, '5': 422},
        'production_schedule': 'start_ns + index * 1_000_000_000 // rate; independent thread; original unbounded Queue',
        'clock': 'perf_counter_ns; 11 IPC samples before/after; near-cutoff calibration on censoring',
        'heartbeat_period_ms': 50, 'sink_ms': 250,
        'instrumentation': 'P5 equivalent lightweight timing plus symmetric call counters; traces dumped after timing',
        'diagnostic_thresholds': thresholds['diagnostic_thresholds'],
        'censoring_policy': thresholds['censoring_policy'],
        'switches': {'audit': False, 'new_publication_contract': False,
            'runtime_state_reuse': False, 'store_context_reuse': False,
            'exception_reclassification': False, 'sse_threaded_capture': False,
            'independent_snapshot': False, 'commit_notifications': False,
            'generation_changes': False, 'D_merge': False},
        'inactive_future_parameters': {'D_characters': 64, 'D_wait_ms': 100,
            'notification_timeout_s': None, 'sse_heartbeat_s': None,
            'worker_capacity': None, 'graceful_flush_deadline_s': None},
        'source_policy': 'SnapshotSources: frozen fixture assumption only; no real source/database verification',
        'scoring': 'integrity and persistence/protocol performance only; no research-quality rescore',
        'paid_call_budget': 0, 'external_calls_budget': 0,
        'allowed_business_code_changes': [], 'os_sandbox': False,
        'network_policy': 'parent prebound exclusive 127.0.0.1 listener; client may connect only to its port; no proxies/redirects',
    }
    write(root / 'config.json', cfg)
    (root / 'config.sha256').write_text(sha(root / 'config.json') + '  config.json\n')
    # Permission changes affect only copies. Keep backups and source snapshot immutable.
    for base in [root / 'backup', snapshot, root / 'p3-fixture']:
        for p in base.rglob('*'):
            p.chmod(0o555 if p.is_dir() else 0o444)
        base.chmod(0o555)
    (HERE / 'execution-root.txt').write_text(str(root) + '\n')
    print('PREPARED ' + str(root), flush=True)


if __name__ == '__main__':
    main()
