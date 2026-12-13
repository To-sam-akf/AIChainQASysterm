"""Isolated p7 comparison, derived explicitly from the immutable p1 harness.

prepare captures the current (pre-p7) application; candidate freezes only the
two authorized edits. drive and analyze are generated in the execution root.
No old pins or historical results are rewritten. All commands are offline.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
from datetime import datetime, timezone

REPO = Path(__file__).resolve().parents[3]
P1 = REPO / "plan/archive/remediation-p1"
ALLOWED = ["aika/conversation_store.py"]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def manifest(root):
    return {str(p.relative_to(root)): sha(p) for p in sorted(Path(root).rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


def copy_verified(source, target):
    before = manifest(source)
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    assert before == manifest(source) == manifest(target), str(source)
    for name in before:
        a, b = (source / name).stat(), (target / name).stat()
        assert (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino), name


def snapshot(target):
    target.mkdir()
    for name in ["aika", "tests"]:
        copy_verified(REPO / name, target / name)
    for name in ["pyproject.toml", "uv.lock", "AGENTS.md"]:
        shutil.copy2(REPO / name, target / name)


def replace_once(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new, 1)


def protect(root):
    paths = [REPO / "data", REPO / "tests/fixtures"]
    paths += [REPO / "plan" / name for name in ["remediation-p1", "perf-p7", "perf-p8", "perf-p9"]]
    return {str(p): manifest(p) for p in paths}


def prepare():
    root = Path.home() / ".codex/experiments" / ("aika-persistence-p7-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    root.mkdir(parents=True, exist_ok=False)
    root.chmod(0o700)
    for name, args in [("head.txt", ["rev-parse", "HEAD"]), ("status.txt", ["status", "--short"]),
                       ("unstaged.patch", ["diff", "--binary"]), ("staged.patch", ["diff", "--cached", "--binary"])]:
        (root / name).write_bytes(subprocess.check_output(["git", *args], cwd=REPO))
    write(root / "protected-before.json", protect(root))
    snapshot(root / "baseline")
    copy_verified(REPO / "data/conversations", root / "backup")
    copy_verified(root / "backup", root / "restore-check")
    old = Path((P1 / "execution-root.txt").read_text().strip())
    old_config = json.loads((old / "config.json").read_text())
    assert sha(old / "p3-fixture/fixture.json") == old_config["fixture_json_sha256"]
    copy_verified(old / "p3-fixture", root / "p3-fixture")
    write(root / "inputs.json", {"source": str(old), "fixture": manifest(root / "p3-fixture"),
                                "backup": manifest(root / "backup"), "baseline": manifest(root / "baseline"),
                                "p1_scripts": manifest(P1)})
    (root / "runs").mkdir()
    print(root)


def candidate(root):
    assert not (root / "config.json").exists(), "already frozen"
    snapshot(root / "candidate")
    inputs = json.loads((root / "inputs.json").read_text())
    baseline = inputs["baseline"]
    after = manifest(root / "candidate")
    # Tests/documentation are not business changes; every application byte is pinned.
    changed = sorted(name for name in set(baseline) | set(after)
                     if name.startswith("aika/") and baseline.get(name) != after.get(name))
    assert changed == sorted(ALLOWED), changed
    for name in ["isolation.py", "p5_guard.py", "replay_fixture.py"]:
        shutil.copy2(P1 / name, root / name)
    counts = (P1 / "counts.py").read_text()
    counts = replace_once(counts, "        self.wrap(os, 'fsync', 'os.fsync')", """        from aika import conversation_store, research_workspace
        self.wrap(conversation_store, 'decode_json', 'session.decode_json')
        self.wrap(research_workspace, 'decode_json', 'object.decode_json')
        self.wrap(os, 'fsync', 'os.fsync')""")
    counts = counts.replace("        self.wrap(os, 'fsync', 'os.fsync')", "        self.wrap(os, 'fsync', 'os.fsync')\n        self.install_bytes()")
    counts += "\n    def install_bytes(self):\n        from pathlib import Path\n        original = Path.read_bytes\n        def read(path):\n            value = original(path)\n            kind = 'object' if 'objects' in path.parts else 'temporary' if path.suffix == '.tmp' else 'session'\n            with self.lock:\n                self.values[kind + '.read_bytes'] += len(value)\n                self.values[kind + '.file_reads'] += 1\n            return value\n        Path.read_bytes = read\n"
    (root / "counts.py").write_text(counts)
    driver = (P1 / "driver.py").read_text()
    driver = replace_once(driver, "['repo'])", "['repos'][os.environ.get('AIKA_P7_VARIANT','baseline')])")
    start = driver.index("    schedule=[")
    end = driver.index("    write(out/'config.json'", start)
    driver = driver[:start] + "    schedule=json.loads((ROOT/'config.json').read_text())['schedule']\n" + driver[end:]
    driver = replace_once(driver, "for index,(rate,group,rep,idle) in enumerate(schedule,1):", "for index,(rate,group,rep,idle,variant,phase) in enumerate(schedule,1):\n        os.environ['AIKA_P7_VARIANT']=variant")
    driver = replace_once(driver, "        row['setup_begin_ns']=setup_begin", "        row.update(variant=variant,phase=phase)\n        row['setup_begin_ns']=setup_begin")
    driver = replace_once(driver, "'p1-'+", "'p7-'+")
    driver = replace_once(driver, "def durable_write(path,conversation):", "def durable_write(path,conversation,**kw):")
    driver = replace_once(driver, "result=original_write(path,conversation);end=N()", "result=original_write(path,conversation,**kw);end=N()")
    driver = replace_once(driver, "if a.probe or a.warmup:common+=['--fragments','8']", "if phase in {'warmup','short_replay'}:common+=['--fragments','8']")
    (root / "driver.py").write_text(driver)
    analyzer = (P1 / "analyze.py").read_text()
    analyzer = replace_once(analyzer, "['repo']]", "['repos']['baseline']]")
    analyzer = replace_once(analyzer, "['run_id','rate','group','repeat','phase','status']", "['run_id','rate','group','repeat','phase','status','variant']")
    start = analyzer.index("    # Raw per-round observations")
    end = analyzer.index("    write(out/'derived-runs.json'", start)
    analyzer = analyzer[:start] + "    csvwrite(out/'summary.csv',rows);csvwrite(out/'event-latencies.csv',latencies)\n" + analyzer[end:]
    analyzer = replace_once(analyzer, "    if probe:frames=frames[:8]", "    all_frames=frames")
    analyzer = replace_once(analyzer, "    for r in raw:", "    for r in raw:\n        frames=all_frames[:8] if r['phase'] in {'warmup','short_replay'} else all_frames\n        expected=''.join(f['content'] for f in frames)")
    (root / "analyze.py").write_text(analyzer)
    (root / "pins.py").write_text('''"""p7 source/input pins; verifies both variants without weakening p1."""
import hashlib,json
from pathlib import Path
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def tree(p):
    return {str(f.relative_to(p)):sha(f) for f in sorted(p.rglob('*')) if f.is_file() and '__pycache__' not in f.parts and f.suffix!='.pyc'}
def verify(root):
    root=Path(root);cfg=json.loads((root/'config.json').read_text())
    assert sha(root/'config.json')==(root/'config.sha256').read_text().split()[0]
    assert cfg['allowed_business_code_changes']==['aika/conversation_store.py']
    assert cfg['switches']=={'store_loaded_context':True}
    for name,h in cfg['scripts_sha256'].items():assert sha(root/name)==h,('script drift',name)
    for variant,files in cfg['code_sha256'].items():assert tree(Path(cfg['repos'][variant]))==files,('source drift',variant)
    for name,files in cfg['immutable'].items():assert tree(root/name)==files,('input drift',name)
    assert sha(root/'protected-before.json')==cfg['protected_manifest_sha256']
    for directory,files in json.loads((root/'protected-before.json').read_text()).items():
        assert tree(Path(directory))==files,('original drift',directory)
    return cfg
''')
    # Explicit warmup then three alternating pairs for each transport/rate.
    schedule = [[rate, group, 0, 0, variant, "warmup"]
                for rate in [20, 5] for group in "BC" for variant in ["baseline", "candidate"]]
    schedule += [[rate, group, rep, 0, variant, "short_replay"]
                 for rate in [20, 5] for group in "BC"
                 for rep, order in [(1, ["baseline", "candidate"]), (2, ["candidate", "baseline"]), (3, ["baseline", "candidate"])]
                 for variant in order]
    schedule += [[rate, group, rep, 0, variant, "full_replay"]
                 for rate in [20, 5] for group in "BC"
                 for rep, order in [(1, ["baseline", "candidate"]), (2, ["candidate", "baseline"]), (3, ["baseline", "candidate"])]
                 for variant in order]
    cfg = {"phase": "remediation-p7", "mode": "Strict", "repos": {v: str(root / v) for v in ["baseline", "candidate"]},
           "code_sha256": {"baseline": baseline, "candidate": after}, "allowed_business_code_changes": ALLOWED,
           "switches": {"store_loaded_context": True}, "schedule": schedule, "fragments": {"warmup": 8, "short_replay": 8, "full_replay": 1811},
           "source_policy": "SnapshotSources fixture assumptions, not real source validity",
           "sink_ms": 250, "heartbeat_ms": 50, "rates": [20, 5], "timeouts_s": {"20": 180, "5": 422},
           "cache": "warm-cache", "paid_calls": 0, "external_calls": 0,
           "boundary": "setup excluded; observed counts include post-cutoff-to-dump work",
           "scripts_sha256": {name: sha(root / name) for name in ["driver.py", "counts.py", "pins.py", "analyze.py", "replay_fixture.py", "isolation.py", "p5_guard.py"]},
           "immutable": {name: manifest(root / name) for name in ["p3-fixture", "backup", "restore-check"]},
           "protected_manifest_sha256": sha(root / "protected-before.json"),
           "derivation": {"p1_scripts": inputs["p1_scripts"], "bench_sha256": sha(__file__)}}
    write(root / "config.json", cfg)
    (root / "config.sha256").write_text(sha(root / "config.json") + "  config.json\n")
    for directory in ["baseline", "candidate", "p3-fixture", "backup", "restore-check"]:
        for path in (root / directory).rglob("*"):
            path.chmod(0o555 if path.is_dir() else 0o444)
        (root / directory).chmod(0o555)
    print(root)


def summarize(root, out):
    rows = json.loads((out / "derived-runs.json").read_text())
    raw = {r["run_id"]: r for r in json.loads((out / "runs.json").read_text())}
    for row in rows:
        row["calls"] = json.loads((out / row["run_id"] / "call-counts.json").read_text())["observed_through_dump"]
    pairs = []
    for rate in [20, 5]:
        for group in "BC":
            for repeat in [1, 2, 3]:
                pair = {v: next(r for r in rows if (r["rate"], r["group"], r["repeat"], r["variant"]) == (rate, group, repeat, v)) for v in ["baseline", "candidate"]}
                b, c = pair["baseline"], pair["candidate"]
                counts = {key: {"baseline": b["calls"].get(key, 0), "candidate": c["calls"].get(key, 0),
                                "delta": c["calls"].get(key, 0) - b["calls"].get(key, 0)} for key in sorted(set(b["calls"]) | set(c["calls"]))}
                pairs.append({"rate": rate, "group": group, "repeat": repeat,
                              "baseline": b["run_id"], "candidate": c["run_id"], "calls": counts,
                              "drain_delta_s": c["drain_s"] - b["drain_s"] if c["drain_s"] is not None and b["drain_s"] is not None else None})
    write(out / "paired-counts.json", pairs)
    flat = []
    for row in rows:
        item = {key: row.get(key) for key in ["run_id", "phase", "variant", "rate", "group", "repeat", "status", "saved_prefix_chars", "production_s", "consumption_s", "drain_s", "heartbeat_delay_p95_s"]}
        item.update(row["calls"])
        flat.append(item)
    keys = list(dict.fromkeys(k for r in flat for k in r))
    with (out / "counts-summary.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, keys); writer.writeheader(); writer.writerows(flat)
    # SSE captures vary with scheduling; persistence-thread attribution is a
    # separate single-point probe, never inferred by subtracting total C counts.
    write(out / "p7-summary.json", {"rounds": len(rows), "short_replays": sum(r["phase"] == "short_replay" for r in rows),
          "completed": sum(r["status"] == "completed" for r in rows), "pairs": len(pairs),
          "all_persistence_complete": all(r["persistence_complete"] for r in rows),
          "protection_limits": sorted(set(r["limit_s"] for r in raw.values())),
          "scope": "8 fragments; no full-workload tail claim; replay overrides _invoke",
          "protected_unchanged": protect(root) == json.loads((root / "protected-before.json").read_text())})
    print(json.dumps(json.loads((out / "p7-summary.json").read_text())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["prepare", "candidate", "summarize"])
    parser.add_argument("root", nargs="?", type=Path)
    parser.add_argument("out", nargs="?", type=Path)
    args = parser.parse_args()
    if args.mode == "prepare":
        prepare()
    elif args.mode == "candidate":
        candidate(args.root)
    else:
        summarize(args.root, args.out)
