"""P12 preparation and supervised acceptance backend. No network by default.

--prepare freezes local inputs; --offline runs fake-provider process exercises.
--real serves the ordinary API for a real browser, with capped provider calls and
test-process-only pause points. It requires separate authorization; never CI.
--backup-source copies a stopped session directory to a NEW destination.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import csv
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from urllib.parse import urlsplit, unquote
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

COMPANIES = {"300308": "中际旭创", "300502": "新易盛", "300394": "天孚通信"}
STATUS = "离线机制已验证，真实集成待验收"
QUESTION = ("资料截止2026-05-15，比较中际旭创、新易盛、天孚通信2025年度的产品业务、"
            "营业收入、研发投入和主要风险；逐公司列出原文引用、时期及单位，"
            "区分研发费用和研发总投入，资料不足保留缺口，最后综合比较。")


def stamp():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def write_new(path, value):
    """Never overwrite prior evidence, including a failed run's evidence."""
    with Path(path).open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def tree_hashes(directory):
    root = Path(directory).resolve()
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Symlinks are not accepted in an acceptance backup")
        if path.is_file():
            result[str(path.relative_to(root))] = sha(path)
    return result


def backup(source, destination):
    if Path(source).is_symlink() or Path(destination).is_symlink():
        raise ValueError("Backup roots must not be symlinks")
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if not source.is_dir() or destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("Use disjoint source and new destination directories")
    before = tree_hashes(source)
    shutil.copytree(source, destination)  # existing destination is an error
    if tree_hashes(source) != before or tree_hashes(destination) != before:
        raise ValueError("Source changed during copy; keep both copies and stop writers before retrying")
    return before


def code_hashes(root=ROOT):
    paths = [root / "main.py", root / "pyproject.toml", root / "uv.lock",
             root / "web/package-lock.json", root / "scripts/verify_p12_integration.py",
             root / "tests/research_fault_harness.py"]
    paths += list((root / "aika").rglob("*.py")) + list((root / "web/src").rglob("*.ts*"))
    # Company/keyword lookup still uses repository metadata defaults at runtime.
    paths += list((root / "data/metadata").glob("*.csv"))
    return {str(p.relative_to(root)): sha(p) for p in sorted(paths) if p.is_file()}


def physical_limits(manifest):
    limits = manifest["limits"]
    if limits.get("task_model_calls") != 12 or any(
        type(limits.get(key)) is not int or limits[key] <= 0
        for key in ("physical_model_requests", "physical_embedding_requests")
    ):
        raise ValueError("Frozen physical limits must be positive integers; task model limit remains 12")
    return {"model": limits["physical_model_requests"], "embedding": limits["physical_embedding_requests"]}


def ledger_rows(raw):
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if raw and not raw.endswith(b"\n"):
        raise ValueError("Physical ledger has an incomplete final line")
    if any(not isinstance(row, dict) or row.get("event") not in {"reserved", "response", "unknown"}
           or row.get("kind") not in {"model", "embedding"} for row in rows):
        raise ValueError("Invalid physical ledger event")
    return rows


def check_ledger(stream, baseline=None):
    stream.seek(0)
    raw = stream.read()
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    rows = ledger_rows(raw)
    if baseline:
        stat = os.fstat(stream.fileno())
        if ((stat.st_dev, stat.st_ino) != (baseline["device"], baseline["inode"])
                or len(raw) < baseline["length"]
                or hashlib.sha256(raw[:baseline["length"]]).hexdigest() != baseline["sha256"]):
            raise ValueError("Frozen cumulative ledger identity or historical prefix changed")
    return raw, {kind: sum(r["event"] == "reserved" and r["kind"] == kind for r in rows)
                 for kind in ("model", "embedding")}


def prepare(output, root=ROOT, *, model_request_limit=48, embedding_request_limit=24, call_ledger=None):
    limits = {"task_model_calls": 12, "physical_model_requests": model_request_limit,
              "physical_embedding_requests": embedding_request_limit}
    physical_limits({"limits": limits})
    output = Path(output).resolve()
    if output.is_relative_to(root.resolve()):
        raise ValueError("Prepare outside the repository to keep inputs and user sessions isolated")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    inputs = output / "inputs"
    inputs.mkdir()
    ledger_path = output / "physical-calls.jsonl"
    if call_ledger is not None:
        if Path(call_ledger).is_symlink():
            raise ValueError("Use a regular cumulative ledger, not a symlink")
        os.link(Path(call_ledger).resolve(), ledger_path)
    else:
        ledger_path.touch(exist_ok=False, mode=0o600)
    with ledger_path.open("rb") as stream:
        fcntl.flock(stream, fcntl.LOCK_SH)
        raw, counts = check_ledger(stream)
        stat = os.fstat(stream.fileno())
        baseline = {"device": stat.st_dev, "inode": stat.st_ino, "length": len(raw),
                    "sha256": hashlib.sha256(raw).hexdigest(), "counts": counts,
                    "inherited": call_ledger is not None}
    if any(counts[kind] > limit for kind, limit in physical_limits({"limits": limits}).items()):
        raise ValueError("Cumulative consumption already exceeds the requested limits")
    reports = []
    with (root / "data/metadata/reports_manifest.csv").open() as stream:
        records = {r["report_id"]: r for r in csv.DictReader(stream)}
    for code, company in COMPANIES.items():
        rid = f"annual_{code}_2025"
        row = records[rid]
        if row["company"] != company or row["year"] != "2025" or row["published_at"] > "2026-05-15":
            raise ValueError("Report identity or cutoff mismatch")
        original = root / row["local_path"]
        if sha(original) != row["sha256"]:
            raise ValueError("Original PDF hash differs from the existing manifest")
        files = [original, root / f"data/parsed_text/{rid}.txt", root / f"data/parsed_text/{rid}.jsonl",
                 root / f"data/chunks/{rid}.jsonl"]
        frozen = {}
        for path in files:
            relative = path.relative_to(root)
            target = inputs / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            frozen[str(relative)] = sha(target)
        reports.append({k: row[k] for k in ("report_id", "company", "year", "title", "published_at",
            "downloaded_at", "source_url", "sha256")} | {"files": frozen})
    # Freeze graph/claims and source registry as well as the three reports.
    shutil.copytree(root / "data/curated", inputs / "data/curated")
    shutil.copytree(root / "data/metadata", inputs / "data/metadata")
    versions = {}
    for name in ("langgraph", "fastapi", "playwright"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = "unavailable"
    manifest = {"created_at": stamp(), "status": "prepared; real integration not run",
        "companies": list(COMPANIES.values()), "cutoff_date": "2026-05-15", "question": QUESTION,
        "reports": reports, "input_hashes": tree_hashes(inputs), "code_hashes": code_hashes(root),
        "versions": versions, "schema_version": 3, "runner_version": 2, "codec_version": 1,
        "models": {"llm": "deepseek-chat", "embedding": "Qwen/Qwen3-Embedding-8B", "dimensions": 2048,
                   "provider_revision": "unknown"},
        "limits": limits, "ledger_baseline": baseline,
        "external_services": ["https://api.deepseek.com/v1", "https://api.siliconflow.cn/v1",
                              "dedicated local PostgreSQL aika_p12_* (read only)"],
        "graph_backend": "csv", "database_snapshot": "pending dedicated environment and authorization",
        "real_integration": "not_run", "usage": "unknown", "cost": "unknown"}
    env = ("# Preparation only. Obtain separate authorization before --real.\n"
           "QA_RESEARCH_RESUME_ENABLED=true\nQA_RESEARCH_WORKSPACE_ENABLED=true\n"
           "QA_AGENT_RUNNER=langgraph\nQA_ENABLE_AGENT=true\nQA_GRAPH_BACKEND=csv\n"
           "QA_MULTI_AGENT_MAX_LLM_CALLS=12\nQA_MULTI_AGENT_TASK_TIMEOUT_SECONDS=600\n"
           "QA_AGENT_MAX_STEPS=4\nQA_MULTI_AGENT_MAX_WORKERS=5\n"
           "RAG_TOP_K=6\nSEMANTIC_TOP_K=8\nQA_GRAPH_LIMIT=50\n"
           "QA_RERANK_TOP_N=12\nQA_EVIDENCE_TOP_N=6\nQA_RERANK_MODE=auto\n"
           "QA_ENABLE_HYDE=true\nQA_HYDE_QUERY_MODE=hybrid\nQA_HYDE_MAX_CHARS=700\n"
           "QA_ENABLE_LLM_PLANNER=false\nQA_ENABLE_LLM_CYPHER=false\nQA_CONTEXTUALIZER_MODE=auto\n"
           "QA_HISTORY_MAX_TURNS=3\nQA_HISTORY_MAX_CHARS=4000\n"
           "QA_HISTORY_COMPRESSION_ENABLED=true\nQA_HISTORY_SUMMARY_MAX_CHARS=1600\n"
           "QA_RESEARCH_CONTEXT_WINDOW=65536\nQA_RESEARCH_OUTPUT_RESERVE=4096\n"
           "QA_RESEARCH_CONTEXT_OVERHEAD=1024\nQA_RESEARCH_CONTEXT_MARGIN=4096\n"
           "LLM_BASE_URL=https://api.deepseek.com/v1\nLLM_MODEL=deepseek-chat\nLLM_MAX_TOKENS=4096\n"
           "EMBEDDING_BASE_URL=https://api.siliconflow.cn/v1\n"
           "EMBEDDING_MODEL=Qwen/Qwen3-Embedding-8B\nEMBEDDING_DIMENSIONS=2048\n"
           "# Supply LLM_API_KEY, EMBEDDING_API_KEY and P12_DATABASE_URL privately.\n")
    (output / "acceptance.env.template").write_text(env)
    manifest["env_template_hash"] = sha(output / "acceptance.env.template")
    write_new(output / "manifest.json", manifest)
    return manifest


class PhysicalCalls:
    """Append-before-send cap shared by every thread and backend restart.

    A reservation whose outcome was lost stays counted. Malformed/torn ledgers
    stop further calls instead of resetting a budget. No prompts or keys logged.
    """
    def __init__(self, path, limits, baseline=None):
        self.path, self.limits, self.baseline = Path(path), limits, baseline

    def append(self, row, *, reserve=False):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # An inherited ledger must exist: never silently recreate a lost account.
        mode = "r+b" if self.baseline else "a+b"
        with self.path.open(mode) as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            _, counts = check_ledger(stream, self.baseline)
            if reserve and counts[row["kind"]] >= self.limits[row["kind"]]:
                raise RuntimeError("P12 physical request cap reached; no request sent")
            stream.seek(0, 2)
            stream.write((json.dumps({"time": stamp(), **row}, ensure_ascii=False) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())

    @contextmanager
    def intercept(self, targets):
        import requests
        from unittest.mock import patch
        original = requests.post
        def capped(url, *args, **kwargs):
            if url not in targets:
                raise RuntimeError("P12 provider destination is outside the frozen allowlist")
            identity, kind = uuid4().hex, targets[url]
            self.append({"event": "reserved", "id": identity, "kind": kind}, reserve=True)
            # Redirects would bypass destination validation and physical counting.
            kwargs["allow_redirects"] = False
            try:
                response = original(url, *args, **kwargs)
                usage = "unknown"
                if not kwargs.get("stream"):
                    try:
                        usage = response.json().get("usage") or "unknown"
                    except (ValueError, AttributeError):
                        pass
                self.append({"event": "response", "id": identity, "kind": kind,
                             "http_status": response.status_code, "usage": usage, "cost": "unknown"})
                return response
            except Exception:
                self.append({"event": "unknown", "id": identity, "kind": kind})
                raise
        with patch.object(requests, "post", capped):
            yield


class BoundaryPause:
    """Only one durable marker even when several queries commit concurrently."""
    def __init__(self, directory, boundary):
        self.directory, self.boundary = directory, boundary
        self.paused, self.release = threading.Event(), threading.Event()
        self.lock = threading.Lock()

    def __call__(self, runtime):
        with self.lock:
            if not self.paused.is_set():
                write_new(self.directory / "boundary.json", {"cid": runtime.cid, "tid": runtime.tid,
                    "boundary": self.boundary, "time": stamp(), "pid": os.getpid()})
                self.paused.set()
                print("P12 boundary saved; terminate this backend and retain this bundle", flush=True)
        self.release.wait()


def dedicated_database(url):
    parsed = urlsplit(url)
    name = unquote(parsed.path.lstrip("/"))
    if (parsed.scheme not in {"postgres", "postgresql"} or parsed.hostname not in {"localhost", "127.0.0.1", "::1"}
            or parsed.query or parsed.fragment or not name.startswith("aika_p12_") or "/" in name or len(name) <= 9):
        raise ValueError("P12_DATABASE_URL must address a dedicated local aika_p12_* database without URL options")
    return name


def validate_bundle(output):
    manifest = json.loads((output / "manifest.json").read_text())
    if tree_hashes(output / "inputs") != manifest["input_hashes"]:
        raise ValueError("Frozen acceptance inputs changed")
    if sha(output / "acceptance.env.template") != manifest["env_template_hash"]:
        raise ValueError("Frozen environment template changed; prepare a new bundle")
    if code_hashes() != manifest["code_hashes"]:
        raise ValueError("Code changed since preparation; prepare a new bundle, keep the old one")
    limits = physical_limits(manifest)
    if manifest.get("ledger_baseline"):
        with (output / "physical-calls.jsonl").open("rb") as stream:
            fcntl.flock(stream, fcntl.LOCK_SH)
            _, counts = check_ledger(stream, manifest["ledger_baseline"])
        if any(counts[kind] > limit for kind, limit in limits.items()):
            raise ValueError("Cumulative ledger exceeds frozen limits")
    return manifest


def database_snapshot(connection, output):
    """Read-only identity of the full retrieval corpus, including source versions.

    SHA-256 aggregates ordered PostgreSQL row MD5s; records never leave the DB.
    This is an environment identity, not a substitute for source text review.
    """
    identity = {}
    for table in ("rag_chunks", "research_claims", "segment_dossiers", "claim_reviews", "retrieval_builds",
                  "knowledge_documents", "knowledge_versions", "retrieval_schema_migrations"):
        # Table names are a closed constant allowlist, never user input.
        rows = connection.execute(f"SELECT md5(to_jsonb(t)::text) AS row_hash FROM {table} t ORDER BY 1").fetchall()
        identity[table] = {"count": len(rows), "sha256_of_ordered_row_md5":
            hashlib.sha256("\n".join(r["row_hash"] for r in rows).encode()).hexdigest()}
    target = output / "database-snapshot.json"
    if target.exists():
        if json.loads(target.read_text()) != identity:
            raise ValueError("Dedicated database corpus changed; keep this run and prepare a new acceptance bundle")
    else:
        write_new(target, identity)
    return identity


def verify_report_chunks(connection, output):
    """Bind the dedicated DB's selected reports to the frozen local source text."""
    identities = {}
    fields = ("chunk_id", "report_id", "company", "page", "text", "source_url")
    def canonical(rows):
        return [{key: str(row.get(key, "")) for key in fields} for row in sorted(rows, key=lambda r: r["chunk_id"])]
    for code in COMPANIES:
        rid = f"annual_{code}_2025"
        with (output / f"inputs/data/chunks/{rid}.jsonl").open() as stream:
            expected = [json.loads(line) for line in stream if line.strip()]
        rows = connection.execute("SELECT chunk_id, report_id, company, page, text, source_url, embedding_model, "
            "embedding_status, embedding IS NOT NULL AS has_embedding "
            "FROM rag_chunks WHERE report_id=%s ORDER BY chunk_id", (rid,)).fetchall()
        if not expected or canonical(rows) != canonical(expected):
            raise ValueError("Dedicated DB report chunks do not match frozen local inputs")
        if any(r["embedding_status"] != "ready" or r["embedding_model"] != "Qwen/Qwen3-Embedding-8B"
               or not r["has_embedding"] for r in rows):
            raise ValueError("Dedicated DB selected reports need the frozen embedding model's ready index")
        identities[rid] = {"chunks": len(rows), "text_identity": hashlib.sha256(
            json.dumps(canonical(rows), ensure_ascii=False, sort_keys=True).encode()).hexdigest()}
    return identities


def serve_real(output, boundary, phase, port):
    """Ordinary browser-facing API, with instrumentation confined to this process."""
    manifest = validate_bundle(output)
    database = os.environ.get("P12_DATABASE_URL", "")
    db_name = dedicated_database(database)
    if not os.environ.get("LLM_API_KEY") or not os.environ.get("EMBEDDING_API_KEY"):
        raise ValueError("Supply both provider keys privately; never pass them on the command line")
    phase_dir = output / "runs" / phase
    phase_dir.mkdir(parents=True, exist_ok=False)
    # Freeze effective settings, rather than inheriting unrelated .env defaults.
    for line in (output / "acceptance.env.template").read_text().splitlines():
        if line and not line.startswith("#"):
            key, value = line.split("=", 1)
            os.environ[key] = value
    os.environ.update(DATABASE_URL=database, TEST_DATABASE_URL="", QA_DISABLE_POSTGRES="false",
        PGOPTIONS="-c default_transaction_read_only=on", CONVERSATION_DATA_DIR=str(output / "conversations"),
        KG_DATA_DIR=str(output / "inputs/data/curated"), AGENT_TASK_DIR=str(output / "agent-tasks"),
        EVAL_RUN_DIR=str(output / "eval-runs"), FEEDBACK_DIR=str(output / "feedback"),
        LLM_THINKING_ENABLED="false", LLM_REASONING_EFFORT="low")
    from aika import api
    from aika.conversation_store import ConversationStore
    from aika.research_runtime import TaskResearchRuntime
    from unittest.mock import patch
    import uvicorn
    # Existing knowledge endpoints must never initialize a management writer.
    def no_management(*args, **kwargs):
        raise RuntimeError("P12 acceptance environment permits research reads only")
    original_engine = api._cached_qa_engine
    snapshot_checked = False
    snapshot_lock = threading.Lock()
    def checked_engine():
        nonlocal snapshot_checked
        engine = original_engine()
        if engine.llm_client is None or engine.retrieval_store is None or engine.semantic_index is None:
            raise RuntimeError("Required real model/retrieval/embedding client missing; no fallback acceptance")
        with engine.retrieval_store.pool.connection() as connection:
            if connection.execute("SHOW transaction_read_only").fetchone()["transaction_read_only"] != "on":
                raise RuntimeError("Dedicated acceptance database must be read only")
            with snapshot_lock:
                if not snapshot_checked:
                    write_new(phase_dir / "report-chunks.json", verify_report_chunks(connection, output))
                    identity = database_snapshot(connection, output)
                    write_new(phase_dir / "database-snapshot.json", identity)
                    snapshot_checked = True
        return engine
    pause = BoundaryPause(phase_dir, boundary)
    paused, release = pause.paused, pause.release
    original_query, original_checkpoint = TaskResearchRuntime.complete_query, TaskResearchRuntime.checkpoint_stage
    def query(runtime, operation, assignment, result):
        original_query(runtime, operation, assignment, result)
        from aika.agents.centralized import result_count
        if (boundary == "partial-query" and result.status == "completed"
                and assignment.agent_type in {"rag", "semantic"} and result_count(result.output) > 0):
            pause(runtime)
    def checkpoint(runtime, stage, graph, next_node):
        original_checkpoint(runtime, stage, graph, next_node)
        if stage == boundary:
            pause(runtime)
    # Graceful shutdown first persists interrupted, then releases the test pause.
    def unblock():
        from aika.conversation_tasks import runtime
        while not release.wait(.05):
            if runtime._closed and paused.is_set():
                marker = json.loads((phase_dir / "boundary.json").read_text())
                turn = ConversationStore(output / "conversations").task(marker["cid"], marker["tid"])
                if turn["status"] not in {"pending", "running"}:
                    release.set()
    threading.Thread(target=unblock, daemon=True).start()
    ledger = PhysicalCalls(output / "physical-calls.jsonl", physical_limits(manifest), manifest.get("ledger_baseline"))
    targets = {"https://api.deepseek.com/v1/chat/completions": "model",
               "https://api.siliconflow.cn/v1/embeddings": "embedding"}
    write_new(phase_dir / "execution.json", {"started_at": stamp(), "pid": os.getpid(),
        "boundary": boundary, "database_name": db_name, "database_writes": "prohibited; read-only transactions",
        "database_snapshot": manifest["database_snapshot"], "limits": manifest["limits"],
        "ledger_baseline": manifest.get("ledger_baseline"), "real_integration": "started; not yet accepted"})
    try:
        with ledger.intercept(targets), patch.object(api, "_cached_qa_engine", checked_engine), \
                patch.object(api, "knowledge_base", no_management), \
                patch.object(TaskResearchRuntime, "complete_query", query), \
                patch.object(TaskResearchRuntime, "checkpoint_stage", checkpoint):
            # Preserve cache lifecycle hooks expected by the application.
            checked_engine.cache_clear = original_engine.cache_clear
            uvicorn.run(api.create_app(), host="127.0.0.1", port=port, log_level="warning")
    finally:
        release.set()


def observe(output, cid, tid, phase):
    from aika.conversation_store import ConversationStore
    from tests.research_fault_harness import observe as inspect
    result = inspect(ConversationStore(output / "conversations"), cid, tid)
    write_new(output / f"observation-{phase}.json", result)
    return result


def offline(output):
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    env = {**os.environ, "TEST_DATABASE_URL": "", "DATABASE_URL": "", "LLM_API_KEY": "",
           "EMBEDDING_API_KEY": "", "EMBEDDING_MODEL": "", "QA_DISABLE_POSTGRES": "true", "QA_GRAPH_BACKEND": "csv"}
    command = [sys.executable, "-m", "pytest", "-q", "--basetemp", str(output / "cases"),
        "--junitxml", str(output / "junit.xml"), "tests/test_research_release.py",
        "tests/test_p12_tools.py",
        "tests/test_research_resume_http_process.py::test_tcp_service_death_and_post_resume",
        "tests/test_research_resume_http_process.py::test_tcp_backup_restore_keeps_original_and_backup_bytes"]
    with (output / "pytest.log").open("x") as log:
        completed = subprocess.run(command, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    write_new(output / "offline.json", {"time": stamp(), "command": command, "exit_code": completed.returncode,
        "providers": "fake", "browser": False, "real_integration": "not_run", "usage": "unknown", "cost": "unknown"})
    return completed.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--real", action="store_true", help="separately authorized browser-facing real backend")
    mode.add_argument("--backup-source", type=Path, help="copy stopped sessions to a new --output-dir")
    mode.add_argument("--observe", nargs=2, metavar=("CID", "TID"))
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--boundary", choices=["none", "partial-query", "generate_answer"], default="none")
    parser.add_argument("--phase", default="first")
    parser.add_argument("--port", type=int, default=8012)
    parser.add_argument("--model-request-limit", type=int, help="prepare only: authorized cumulative model cap (default 48)")
    parser.add_argument("--embedding-request-limit", type=int, help="prepare only: authorized cumulative embedding cap (default 24)")
    parser.add_argument("--call-ledger", type=Path, help="prepare only: hard-link an existing cumulative ledger")
    args = parser.parse_args()
    # Phase is used in a path; reject traversal instead of normalizing it.
    import re
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.phase):
        parser.error("phase must contain only letters, numbers, '_' or '-'")
    output = args.output_dir.resolve()
    if (args.real or args.offline or args.backup_source or args.observe) and any(
            value is not None for value in (args.model_request_limit, args.embedding_request_limit, args.call_ledger)):
        parser.error("limits and call-ledger can only be frozen during preparation")
    if args.real:
        serve_real(output, args.boundary, args.phase, args.port)
    elif args.offline:
        return offline(output)
    elif args.backup_source:
        hashes = backup(args.backup_source, output)
        write_new(output.parent / (output.name + ".sha256.json"), hashes)
    elif args.observe:
        observe(output, *args.observe, args.phase)
    else:
        prepare(output, model_request_limit=48 if args.model_request_limit is None else args.model_request_limit,
                embedding_request_limit=24 if args.embedding_request_limit is None else args.embedding_request_limit,
                call_ledger=args.call_ledger)
        print("Prepared locally; real integration not run. Separate authorization required for --real.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
