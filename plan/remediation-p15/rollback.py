"""Copy and verify complete conversation directories using isolated processes."""
import argparse
import asyncio
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch


def sha_bytes(value):
    return hashlib.sha256(value).hexdigest()


def tree(directory):
    hashes = {}
    for path in sorted(directory.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlink in conversation tree: {path}")
        if path.is_file():
            hashes[path.relative_to(directory).as_posix()] = sha_bytes(path.read_bytes())
    return hashes


def fingerprint(value):
    return sha_bytes(json.dumps(value, sort_keys=True, ensure_ascii=False).encode())


def probe(root, directory, action):
    # Offline guard is loaded from the selected source tree.
    from tests.p0_harness import offline_scope
    from aika.conversation_store import ConversationConflictError, ConversationStore

    # The replay fixtures represent known, intact frozen sources. Real source
    # deletion/unavailability is separately covered by the protocol suite.
    with offline_scope(root), ExitStack() as overrides:
        from aika import api_projection
        overrides.enter_context(patch("aika.api_deps.source_reader", return_value=SimpleNamespace(store=None)))
        overrides.enter_context(patch("aika.research_runtime.live_source_status", return_value="valid"))
        if hasattr(api_projection, "source_policy_inputs"):
            overrides.enter_context(patch.object(api_projection, "source_policy_inputs", return_value=(set(), {})))
        store = ConversationStore(directory)
        if action == "legacy-seed":
            cid = store.create()["id"]
            store.append_turn(cid, {"task_id": "legacy", "question": "旧格式问题",
                                   "answer": "旧格式正文", "status": "completed"})
            return {"created_old_format_fixture": True}
        before = tree(directory)
        rows = []
        for summary in store.list():
            cid = summary["id"]
            document = store._load_path(store._path_for_id(cid))
            captured = store.capture(cid) if action != "old-reader" else document
            for raw, turn in zip(document["turns"], captured["turns"], strict=True):
                tid = raw["task_id"]
                # Use the original JSON for identity and compare the supported
                # projection separately, so an unavailable reader is visible.
                research = raw.get("research")
                if research is None:
                    assert store.research_view(cid, tid)["reason_code"] == "legacy_no_checkpoint"
                    for fmt in ("json", "md"):
                        assert raw["answer"] in store.export(cid, fmt)[0]
                    rows.append({"legacy_read_export": True})
                    continue
                view = store.research_view(cid, tid)
                if action == "old-reader":
                    assert view["read_only"] and view["reason_code"] in {"config_incompatible", "checkpoint_invalid"}
                    exports = {fmt: fingerprint(store.export(cid, fmt)[0]) for fmt in ("json", "md")}
                    try:
                        store.update_title(cid, "禁止旧版本覆盖")
                    except ConversationConflictError:
                        pass
                    else:
                        raise AssertionError("Old Store accepted an incompatible write")
                    assert store.recover_tasks() == 0
                    rows.append({"recovery_reason": view["reason_code"], "export_sha256": exports,
                                 "refused_title_write": True, "startup_writes": 0})
                    continue
                from aika.research_state import readable_research
                from aika.research_publication import validate_publication_contract
                state = readable_research(research)
                assert not view["read_only"], view
                store.workspace.verify(state)
                assert turn["research"] == research and turn["events"] == raw["events"]
                record = {"research_sha256": fingerprint(research),
                          "identity": {k: research[k] for k in ("schema_version", "runner_version", "config_fingerprint")},
                          "plan_sha256": fingerprint(research["plan"]),
                          "budget_sha256": fingerprint(research["budget"]),
                          "receipt_sha256": fingerprint(research["assignment_receipts"]),
                          "events_sha256": fingerprint(raw["events"]),
                          "objects": len(state.manifest)}
                if state.effective_config.get("publication_contract_version") == 1:
                    def read(key):
                        return store.workspace.read(cid, tid, state.manifest[key].content_hash)
                    final = read(state.report_artifact_id)
                    assert final["answer"] == turn["answer"] == turn["result"]["answer"]
                    validate_publication_contract(final, state, read=read)
                    record["contract_sha256"] = fingerprint(read(final["publication_contract_ref"]))
                if action == "replay":
                    record.update(asyncio.run(replay(store, cid, tid, raw)))
                rows.append(record)
        assert before == tree(directory), "Read/replay changed the restored directory"
        return {"files": len(before), "tree_sha256": fingerprint(before), "records": rows}


async def replay(store, cid, tid, turn):
    from aika.api_streaming import conversation_task_events
    from aika.commit_notifications import hub
    from aika.conversation_sink import TaskEventSink
    from aika.sse_workers import get_sse_pool, shutdown_sse_pool
    from aika.stream_coalescer import StreamCoalescer, task_delivery_sink

    expected_notifications = os.environ["AIKA_SSE_NOTIFICATIONS_ENABLED"] == "true"
    expected_merge = os.environ["AIKA_STREAM_COALESCE_ENABLED"] == "true"
    pool = get_sse_pool()
    assert pool.config.notifications_enabled == expected_notifications
    sink = task_delivery_sink(store, cid, tid)
    try:
        assert isinstance(sink, StreamCoalescer if expected_merge else TaskEventSink)
        frames = [frame async for frame in conversation_task_events(store, cid, tid, pool=pool)]
        final = json.loads(next(frame.split("\ndata: ", 1)[1] for frame in frames
                                if frame.startswith("event: final\n")))
        assert final["turn"]["answer"] == turn["answer"]
        assert final["snapshot"]["last_seq"] == max(event["seq"] for event in turn["events"])
    finally:
        if expected_merge:
            sink.close()
        shutdown_sse_pool()
    stats = pool.stats()
    assert stats["connections"] == stats["threads"] == stats["queued"] == stats["running"] == 0
    assert hub.stats() == {"subscribers": 0, "queued": 0}
    return {"notifications_enabled": expected_notifications, "merge_enabled": expected_merge,
            "replay_sha256": fingerprint(frames), "worker_stats_after_shutdown": stats}


def run(root, old, baseline, audited):
    root.mkdir()
    repo = Path(__file__).resolve().parents[2]
    pydir = Path(sys.executable).parent
    original = {p: tree(p) for p in (baseline, audited)}

    def child(code, directory, action, **switches):
        env = {**os.environ, "PYTHONPATH": str(code), "PYTHONDONTWRITEBYTECODE": "1",
               "CONVERSATION_DATA_DIR": str(directory), **switches}
        proc = subprocess.run([str(pydir / "python"), str(Path(__file__).resolve()),
                               "_probe", str(root), str(directory), action],
                              cwd=code, env=env, capture_output=True, text=True, timeout=60)
        if proc.returncode:
            raise RuntimeError(proc.stderr)
        return json.loads(proc.stdout.splitlines()[-1])

    legacy = root / "legacy-source"
    child(old, legacy, "legacy-seed")
    original[legacy] = tree(legacy)
    results = {}
    for name, source in (("legacy", legacy), ("baseline", baseline), ("audited", audited)):
        backup = root / (name + "-backup")
        restored = root / (name + "-restored")
        shutil.copytree(source, backup)
        shutil.copytree(backup, restored)
        assert tree(restored) == original[source] == tree(backup)
        results[name] = child(repo, restored, "current-reader")
    new_result = root / "audited-restored"
    previous_reader = root / "old-reader-disposable"
    shutil.copytree(new_result, previous_reader)
    results["old_reader_new_contract"] = child(old, previous_reader, "old-reader")
    assert tree(previous_reader) == original[audited]
    results["switch_restarts"] = [
        child(repo, new_result, "replay", AIKA_SSE_NOTIFICATIONS_ENABLED=notifications,
              AIKA_STREAM_COALESCE_ENABLED=merge)
        for notifications, merge in (("true", "true"), ("false", "true"), ("true", "false"), ("false", "false"))
    ]
    assert len({row["records"][0]["replay_sha256"] for row in results["switch_restarts"]}) == 1
    assert tree(new_result) == original[audited]
    for source, expected in original.items():
        assert tree(source) == expected
    for name, source in (("legacy", legacy), ("baseline", baseline), ("audited", audited)):
        assert tree(root / (name + "-backup")) == original[source]
        assert tree(root / (name + "-restored")) == original[source]
    results["originals_backups_and_restores_unchanged"] = True
    results["old_source_commit"] = subprocess.check_output(["git", "-C", str(old), "rev-parse", "HEAD"], text=True).strip()
    (root / "verification.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
    print(root / "verification.json")


if __name__ == "__main__":
    if sys.argv[1:2] == ["_probe"]:
        print(json.dumps(probe(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]), ensure_ascii=False))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        for name in ("new_root", "old_checkout", "full_baseline", "audited_conversations"):
            parser.add_argument(name, type=Path)
        args = parser.parse_args()
        run(*(p.resolve() for p in vars(args).values()))
