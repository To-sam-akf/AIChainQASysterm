"""Negative controls run only in separate disposable subprocesses."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def child(category):
    from driver import guard_for
    g = guard_for('client', 1)
    if category == 'counter_signal':
        from counts import CallCounts
        import signal
        counts = CallCounts()
        observed = []
        signal.signal(signal.SIGTERM, lambda *_: observed.append(counts.snapshot()))
        with counts.lock:
            os.kill(os.getpid(), signal.SIGTERM)
        assert len(observed) == 1 and not g.counts
        print(json.dumps({'negative_control': category, 'reentrant_dump': True}))
        return
    def forbidden():
        if category == 'network':
            socket.socket().connect(('203.0.113.1', 443))
        elif category == 'localhost':
            socket.socket().connect(('127.0.0.1', 2))
        elif category == 'write':
            Path('/tmp/aika-p1-forbidden-write').write_text('must not exist')
        elif category == 'database':
            __import__('psycopg')
        elif category == 'llm':
            from aika.llm_client import OpenAICompatibleClient
            OpenAICompatibleClient()
        elif category == 'embedding':
            from aika.embedding_client import OpenAICompatibleEmbeddingClient
            OpenAICompatibleEmbeddingClient()
        elif category == 'subprocess':
            subprocess.run([sys.executable, '-c', 'pass'], check=True)
    try:
        forbidden()
    except Exception:
        assert sum(g.counts.values()) == 1, dict(g.counts)
        print(json.dumps({'negative_control': category, 'blocked': dict(g.counts)}))
    else:
        raise AssertionError(category + ' was not blocked')


def main():
    from driver import pin_check, write
    from pins import sha, verify
    import shutil
    pin_check()
    results = []
    for name in ['network', 'localhost', 'write', 'database', 'llm', 'embedding', 'subprocess', 'counter_signal']:
        result = subprocess.run([sys.executable, __file__, '--child', name],
            env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}, capture_output=True, text=True, check=True, timeout=10)
        results.append(json.loads(result.stdout))
    # Real mutated copies exercise rejection, without editing the frozen root.
    scratch = ROOT / ('selftest-' + str(__import__('time').time_ns()))
    scratch.mkdir()
    for name in ['config.json', 'config.sha256']:
        shutil.copy2(ROOT / name, scratch / name)
    config = json.loads((scratch / 'config.json').read_text())
    config['code_sha256'] = {next(iter(config['code_sha256'])): '0' * 64}
    write(scratch / 'config.json', config)
    (scratch / 'config.sha256').write_text(sha(scratch / 'config.json') + '  config.json\n')
    try:
        verify(scratch)
    except AssertionError as exc:
        assert 'application code drift' in str(exc)
        results.append({'negative_control': 'code_identity', 'blocked': str(exc)})
    else:
        raise AssertionError('code identity gate disabled')
    (scratch / 'config.json').write_text('{}\n')
    try:
        verify(scratch)
    except AssertionError as exc:
        assert 'config drift' in str(exc)
        results.append({'negative_control': 'config_identity', 'blocked': str(exc)})
    else:
        raise AssertionError('config integrity gate disabled')
    import replay_fixture
    scratch_fixture = scratch / 'p3-fixture'
    shutil.copytree(ROOT / 'p3-fixture', scratch_fixture)
    scratch_fixture.chmod(0o755)
    for p in scratch_fixture.rglob('*'):
        p.chmod(0o755 if p.is_dir() else 0o644)
    # For this fixture gate test only, code identity has already passed against ROOT.
    # Keep verify_pins active and pointing at the real immutable config.
    replay_fixture.FIXTURE = scratch_fixture
    fragments = scratch_fixture / 'fragments.jsonl'
    fragments.write_text(fragments.read_text() + '\n')
    try:
        replay_fixture.load_fixture()
    except AssertionError as exc:
        assert 'input drift' in str(exc)
        results.append({'negative_control': 'input_identity', 'blocked': str(exc)})
    else:
        raise AssertionError('input integrity gate disabled')
    fragments.unlink()
    try:
        replay_fixture.load_fixture()
    except FileNotFoundError:
        results.append({'negative_control': 'missing_fixture', 'blocked': True})
    else:
        raise AssertionError('missing fixture silently replaced')
    write(ROOT / 'selftest-results.json', {'passed': True, 'controls': results,
        'note': 'intentional denied attempts; excluded from formal experiment call counts'})
    print(json.dumps(results, ensure_ascii=False))


if __name__ == '__main__':
    if len(sys.argv) > 1:
        child(sys.argv[2])
    else:
        main()
