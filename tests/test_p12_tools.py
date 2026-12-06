"""Offline checks for release tooling; no real provider or database access."""
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import subprocess
import sys
from types import SimpleNamespace

import pytest

from scripts import verify_p12_integration as tool
from tests.p0_harness import offline_scope


@pytest.mark.parametrize("module", ["scripts.verify_p12_integration", "aika.api"])
def test_imports_do_not_load_test_dependencies_or_open_services(tmp_path, module):
    program = '''
import importlib, importlib.abc, pathlib, socket, sys
from unittest.mock import patch
class NoTestImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'tests', 'pytest'}:
            raise AssertionError('loaded test dependency: ' + fullname)
sys.meta_path.insert(0, NoTestImports())
def forbidden(*args, **kwargs):
    raise AssertionError('import or local backup attempted network access')
with patch.object(socket.socket, 'connect', forbidden), patch.object(socket, 'create_connection', forbidden):
    module = importlib.import_module(sys.argv[1])
    if sys.argv[1] == 'scripts.verify_p12_integration':
        source = pathlib.Path(sys.argv[2]) / 'source'
        source.mkdir()
        (source / 'saved.json').write_text('local saved result')
        assert module.backup(source, source.parent / 'backup') == module.tree_hashes(source)
    else:
        assert not any(name.startswith('scripts.support') for name in sys.modules)
assert not any(name.split('.')[0] in {'tests', 'pytest'} for name in sys.modules)
'''
    result = subprocess.run([sys.executable, "-c", program, module, str(tmp_path)],
                            cwd=tool.ROOT, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_frozen_code_identity_tracks_acceptance_support_changes(tmp_path):
    directory = tmp_path / "scripts/support"
    directory.mkdir(parents=True)
    observer = directory / "research_observation.py"
    observer.write_text("original observation helper")
    files = directory / "acceptance_files.py"
    files.write_text("original backup helper")
    before = tool.code_hashes(tmp_path)
    assert before["scripts/support/research_observation.py"] == tool.sha(observer)
    assert before["scripts/support/acceptance_files.py"] == tool.sha(files)
    observer.write_text("changed observation helper")
    after = tool.code_hashes(tmp_path)
    assert before != after
    assert before["scripts/support/acceptance_files.py"] == after["scripts/support/acceptance_files.py"]


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    root = tmp_path / "fixture"
    metadata = root / "data/metadata"
    metadata.mkdir(parents=True)
    rows = []
    for code, company in tool.COMPANIES.items():
        rid = f"annual_{code}_2025"
        paths = [f"data/raw_pdfs/{rid}.pdf", f"data/parsed_text/{rid}.txt",
                 f"data/parsed_text/{rid}.jsonl", f"data/chunks/{rid}.jsonl"]
        for name in paths:
            p = root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("synthetic local preparation fixture, not real annual report")
        rows.append(dict(report_id=rid, company=company, year="2025", title="fixture", published_at="2026-04-01",
            downloaded_at="2026-05-15", source_url="https://example.test/report", sha256=tool.sha(root / paths[0]),
            local_path=paths[0]))
    with (metadata / "reports_manifest.csv").open("w") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    (metadata / "companies_extended.csv").write_text("fixture")
    (root / "data/curated").mkdir()
    (root / "data/curated/entities.csv").write_text("fixture")
    monkeypatch.setattr(tool, "code_hashes", lambda root=tool.ROOT: {})
    output = tmp_path / "prepared"
    with offline_scope(tmp_path):
        manifest = tool.prepare(output, root)
    return root, output, manifest


def test_prepare_is_local_freezes_versions_and_never_overwrites(prepared):
    root, output, manifest = prepared
    assert manifest["real_integration"] == "not_run"
    assert manifest["usage"] == manifest["cost"] == "unknown"
    assert len(manifest["reports"]) == 3
    assert manifest["input_hashes"] == tool.tree_hashes(output / "inputs")
    assert tool.validate_bundle(output) == manifest
    with pytest.raises(FileExistsError):
        tool.prepare(output, root)
    (output / "acceptance.env.template").write_text("LLM_API_KEY=secret")
    with pytest.raises(ValueError, match="template"):
        tool.validate_bundle(output)


def test_frozen_input_tampering_refuses_real_start_before_network(prepared):
    _, output, _ = prepared
    (output / "inputs/data/curated/entities.csv").write_text("changed")
    with pytest.raises(ValueError, match="inputs"):
        tool.serve_real(output, "none", "first", 8012)


def test_physical_cap_shared_by_threads_and_reopened_ledger(tmp_path):
    path = tmp_path / "calls.jsonl"
    def attempt(index):
        calls = tool.PhysicalCalls(path, {"model": 4})
        try:
            calls.append({"event": "reserved", "kind": "model", "id": str(index)}, reserve=True)
            return True
        except RuntimeError:
            return False
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(12))) == 4
    assert not attempt(13)
    command = [sys.executable, "-c", "from pathlib import Path; from scripts.verify_p12_integration import PhysicalCalls; "
        "PhysicalCalls(Path(__import__('sys').argv[1]), {'model':4}).append({'event':'reserved','kind':'model'},reserve=True)", str(path)]
    result = subprocess.run(command, cwd=tool.ROOT, capture_output=True, text=True)
    assert result.returncode != 0 and "cap reached" in result.stderr
    assert len(path.read_text().splitlines()) == 4
    path.write_text(path.read_text() + '{"torn":')
    with pytest.raises(json.JSONDecodeError):
        attempt(14)


def test_physical_interceptor_counts_before_send_and_blocks_redirects(tmp_path, monkeypatch):
    import requests
    sent = []
    def fake(url, **kwargs):
        rows = [json.loads(line) for line in (tmp_path / "calls.jsonl").read_text().splitlines()]
        assert rows[-1]["event"] == "reserved"
        sent.append((url, kwargs))
        return SimpleNamespace(status_code=200, json=lambda: {"usage": {"total_tokens": 7}})
    monkeypatch.setattr(requests, "post", fake)
    calls = tool.PhysicalCalls(tmp_path / "calls.jsonl", {"model": 1})
    with calls.intercept({"https://provider.test/v1/chat/completions": "model"}):
        requests.post("https://provider.test/v1/chat/completions", json={"messages": "private prompt"})
        with pytest.raises(RuntimeError, match="cap"):
            requests.post("https://provider.test/v1/chat/completions")
        with pytest.raises(RuntimeError, match="allowlist"):
            requests.post("https://outside.test/v1/chat/completions")
    assert len(sent) == 1 and sent[0][1]["allow_redirects"] is False
    text = (tmp_path / "calls.jsonl").read_text()
    assert "private prompt" not in text and "total_tokens" in text


@pytest.mark.parametrize("url", ["", "postgresql://localhost/aiqasys", "postgresql://remote/aika_p12_run",
    "postgresql://localhost/aika_p12_", "postgresql://localhost/aika_p12_run?options=write",
    "postgresql://localhost/aika_p12_run/other"])
def test_dedicated_database_guard(url):
    with pytest.raises(ValueError):
        tool.dedicated_database(url)


def test_backup_and_restore_preserve_complete_workspace(tmp_path, monkeypatch):
    from aika.conversation_tasks import ConversationTaskRuntime
    from aika.conversation_store import ConversationStore
    from tests.support.recovery import stopped
    from scripts.support.research_observation import observe, assert_preserved
    monkeypatch.setenv("QA_RESEARCH_RESUME_ENABLED", "true")
    source, backup, restored = (tmp_path / name for name in ("source", "backup", "restored"))
    with offline_scope(tmp_path):
        store, cid, engine = stopped(source, "generate_answer")
        before = observe(store, cid, "research")
        original = tool.tree_hashes(source)
        assert tool.backup(source, backup) == original
        assert tool.backup(backup, restored) == original
        fresh = ConversationStore(restored)
        state = fresh.task(cid, "research")["research"]
        runtime = ConversationTaskRuntime()
        try:
            runtime.execute_research_checkpoint(fresh, cid, "research", engine,
                expected_checkpoint_id=state["checkpoint_id"], expected_revision=state["revision"])
        finally:
            runtime.shutdown()
        assert fresh.task(cid, "research")["status"] == "completed"
        assert_preserved(before, observe(fresh, cid, "research"))
        assert tool.tree_hashes(source) == tool.tree_hashes(backup) == original
        with pytest.raises(FileExistsError):
            tool.backup(backup, source)
        with pytest.raises(ValueError):
            tool.backup(source, source / "nested")


def test_database_snapshot_rejects_changed_data_without_writing_db(tmp_path):
    class Connection:
        changed = False
        def execute(self, sql):
            assert sql.startswith("SELECT md5(")
            return SimpleNamespace(fetchall=lambda: [{"row_hash": "changed" if self.changed else "original"}])
    connection = Connection()
    first = tool.database_snapshot(connection, tmp_path)
    assert tool.database_snapshot(connection, tmp_path) == first
    connection.changed = True
    with pytest.raises(ValueError, match="corpus changed"):
        tool.database_snapshot(connection, tmp_path)


def test_parallel_query_boundary_writes_one_marker(tmp_path):
    pause = tool.BoundaryPause(tmp_path, "partial-query")
    with ThreadPoolExecutor(8) as pool:
        futures = [pool.submit(pause, SimpleNamespace(cid="session", tid="task")) for _ in range(8)]
        try:
            assert pause.paused.wait(2)
            marker = json.loads((tmp_path / "boundary.json").read_text())
            assert marker["cid"] == "session" and marker["tid"] == "task"
        finally:
            pause.release.set()
        for future in futures:
            future.result(timeout=2)
    assert list(tmp_path.iterdir()) == [tmp_path / "boundary.json"]


def test_report_chunks_bind_db_text_and_embedding_version(tmp_path):
    directory = tmp_path / "inputs/data/chunks"
    directory.mkdir(parents=True)
    records = {}
    for code, company in tool.COMPANIES.items():
        rid = f"annual_{code}_2025"
        records[rid] = {"chunk_id": code, "report_id": rid, "company": company, "page": "2", "text": "fixture",
            "source_url": "https://example.test/report", "embedding_model": "Qwen/Qwen3-Embedding-8B",
            "embedding_status": "ready", "has_embedding": True}
        (directory / (rid + ".jsonl")).write_text(json.dumps(records[rid]))
    class Connection:
        def execute(self, sql, params):
            assert sql.startswith("SELECT ")
            return SimpleNamespace(fetchall=lambda: [records[params[0]]])
    assert len(tool.verify_report_chunks(Connection(), tmp_path)) == 3
    records["annual_300308_2025"]["text"] = "different version"
    with pytest.raises(ValueError, match="do not match"):
        tool.verify_report_chunks(Connection(), tmp_path)
    records["annual_300308_2025"]["text"] = "fixture"
    records["annual_300308_2025"]["embedding_model"] = "different embedding"
    with pytest.raises(ValueError, match="embedding"):
        tool.verify_report_chunks(Connection(), tmp_path)
    records["annual_300308_2025"]["embedding_model"] = "Qwen/Qwen3-Embedding-8B"
    records["annual_300308_2025"]["has_embedding"] = False
    with pytest.raises(ValueError, match="embedding"):
        tool.verify_report_chunks(Connection(), tmp_path)


def test_extended_limits_inherit_account_and_refuse_replacement(prepared, tmp_path):
    root, original, _ = prepared
    original_ledger = original / "physical-calls.jsonl"
    account = tool.PhysicalCalls(original_ledger, {"model": 48, "embedding": 24})
    for i in range(44):
        account.append({"event": "reserved", "kind": "model", "id": str(i)}, reserve=True)
    for i in range(2):
        account.append({"event": "reserved", "kind": "embedding", "id": "embed"+str(i)}, reserve=True)
    old = original_ledger.read_bytes()
    output = tmp_path / "extended"
    manifest = tool.prepare(output, root, model_request_limit=60, call_ledger=original_ledger)
    assert manifest["ledger_baseline"]["counts"] == {"model": 44, "embedding": 2}
    assert tool.physical_limits(tool.validate_bundle(output)) == {"model": 60, "embedding": 24}
    path = output / "physical-calls.jsonl"
    assert path.stat().st_ino == original_ledger.stat().st_ino
    def attempt(i):
        calls = tool.PhysicalCalls(path, tool.physical_limits(manifest), manifest["ledger_baseline"])
        try:
            calls.append({"event": "reserved", "kind": "model", "id": "new"+str(i)}, reserve=True)
            return True
        except RuntimeError:
            return False
    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(attempt, range(24))) == 16
    assert original_ledger.read_bytes().startswith(old)
    assert tool.validate_bundle(output) == manifest
    command = [sys.executable, "-c", "import json,sys; from pathlib import Path; "
        "from scripts.verify_p12_integration import PhysicalCalls,physical_limits; "
        "m=json.loads(Path(sys.argv[2]).read_text()); "
        "PhysicalCalls(Path(sys.argv[1]),physical_limits(m),m['ledger_baseline']).append("
        "{'event':'reserved','kind':'model'},reserve=True)", str(path), str(output / "manifest.json")]
    result = subprocess.run(command, cwd=tool.ROOT, capture_output=True, text=True)
    assert result.returncode != 0 and "cap reached" in result.stderr
    saved = path.read_bytes()
    path.unlink()
    path.write_bytes(saved)
    with pytest.raises(ValueError, match="identity"):
        tool.validate_bundle(output)
    with pytest.raises(ValueError, match="identity"):
        attempt(99)
    assert original_ledger.read_bytes() == saved


@pytest.mark.parametrize("damage", ["truncate", "prefix", "missing", "bad_event"])
def test_frozen_ledger_damage_refuses_before_send(prepared, damage, monkeypatch):
    _, output, manifest = prepared
    path = output / "physical-calls.jsonl"
    calls = tool.PhysicalCalls(path, tool.physical_limits(manifest), manifest["ledger_baseline"])
    calls.append({"event": "reserved", "kind": "model", "id": "first"}, reserve=True)
    # Freeze this consumed prefix in a second preparation.
    root = prepared[0]
    second = output.parent / "second"
    m = tool.prepare(second, root, call_ledger=path)
    p = second / "physical-calls.jsonl"
    if damage == "truncate":
        p.write_bytes(b"")
    elif damage == "prefix":
        p.write_bytes(p.read_bytes().replace(b"first", b"other"))
    elif damage == "missing":
        p.unlink()
    else:
        with p.open("ab") as stream:
            stream.write(b'{"event":"reset","kind":"model"}\n')
    import requests
    monkeypatch.setattr(requests, "post", lambda *a, **k: pytest.fail("damaged ledger sent a request"))
    with tool.PhysicalCalls(p, tool.physical_limits(m), m["ledger_baseline"]).intercept({"https://provider.test": "model"}):
        with pytest.raises((ValueError, FileNotFoundError)):
            requests.post("https://provider.test")


@pytest.mark.parametrize("limit", [0, -1, True, 1.5])
def test_invalid_frozen_limit_rejected_before_preparation(tmp_path, limit):
    with pytest.raises(ValueError, match="positive integers"):
        tool.prepare(tmp_path / "invalid", model_request_limit=limit)
    assert not (tmp_path / "invalid").exists()


def test_real_cli_cannot_override_frozen_limits(tmp_path):
    result = subprocess.run([sys.executable, "scripts/verify_p12_integration.py", "--real",
        "--output-dir", str(tmp_path), "--model-request-limit", "999"],
        cwd=tool.ROOT, capture_output=True, text=True)
    assert result.returncode == 2 and "only be frozen" in result.stderr
