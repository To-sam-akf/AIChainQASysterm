"""Warm-cache P7 microprobes; only --out temporary directory is writable.

Every timing has one warmup and ten measured calls, without instrumentation.
A separate untimed call records I/O census. Synthetic fixtures append objects,
never shrink or rewrite the source manifest; event and object axes are separate.
"""
import argparse
import copy
import csv
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import time

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def main(root, out):
    assert str(out.resolve()).startswith('/tmp/'), 'probe writes only a temporary directory'
    out.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(root))
    # urllib3 performs a local IPv6 capability check on import, before guard, as in P4-P6.
    import requests  # noqa: F401
    from isolation import OfflineGuard
    guard = OfflineGuard(out)
    guard.install()
    from replay_fixture import load_fixture, tree_manifest, verify_pins
    from aika.research_state import ResearchState
    from aika.research_workspace import ResearchWorkspace, atomic_write, decode_json, encode_json
    verify_pins()
    meta, _ = load_fixture()
    for name in ['p3-config.json', 'p5-config.json', 'p6-config.json']:
        cfg = json.loads((root/name).read_bytes())
        for script, expected in cfg['scripts_sha256'].items():
            assert sha((root/script).read_bytes()) == expected, script
    before = tree_manifest(root/'p3-fixture/seed')
    cid, tid = meta['conversation_id'], meta['task_id']
    source = root/'p3-fixture/seed'
    path = source/f'conversation_{cid}.json'
    data = path.read_bytes(); payload = decode_json(data)
    raw_state = payload['turns'][0]['research']
    state = ResearchState.model_validate(raw_state)
    workspace = ResearchWorkspace(source); workspace.verify(state)
    refs = {h for a in state.manifest.values() for h in [a.content_hash, a.original_object_hash] if h}
    bytes_per_verify = sum(workspace.object_path(cid, tid, h).stat().st_size for h in refs)
    probes, census, fixtures = [], [], []

    def measure(fixture, operation, fn):
        fn()  # warmup, not part of the ten samples
        for i in range(10):
            cpu = time.process_time_ns(); start = time.perf_counter_ns()
            fn()
            end = time.perf_counter_ns(); cpu_end = time.process_time_ns()
            probes.append(dict(fixture=fixture, operation=operation, repeat=i+1,
                               start_ns=start, end_ns=end, wall_ns=end-start, cpu_ns=cpu_end-cpu))
        # Untimed census with restored patches even on failure.
        count = dict(fixture=fixture, operation=operation, file_reads=0, file_read_bytes=0,
                     object_reads=0, verify=0, fsync=0, file_fsync=0, directory_fsync=0,
                     commits=0, lock_wait='not applicable: no locks in isolated operation')
        old_read, old_object, old_verify, old_sync = Path.read_bytes, ResearchWorkspace.read, ResearchWorkspace.verify, os.fsync
        sync_order = []
        def read(p):
            b = old_read(p); count['file_reads'] += 1; count['file_read_bytes'] += len(b)
            return b
        def obj(w, *args):
            count['object_reads'] += 1
            return old_object(w, *args)
        def verify(w, s):
            count['verify'] += 1
            return old_verify(w, s)
        def sync(fd):
            kind = 'directory_fsync' if stat.S_ISDIR(os.fstat(fd).st_mode) else 'file_fsync'
            count['fsync'] += 1; count[kind] += 1; sync_order.append(kind)
            return old_sync(fd)
        Path.read_bytes, ResearchWorkspace.read, ResearchWorkspace.verify, os.fsync = read, obj, verify, sync
        try:
            fn()
        finally:
            Path.read_bytes, ResearchWorkspace.read, ResearchWorkspace.verify, os.fsync = old_read, old_object, old_verify, old_sync
        count['sync_order'] = json.dumps(sync_order)
        census.append(count)
        print(fixture, operation, flush=True)
        return count

    def run(fixture, blob, raw, ws, st, session_path):
        c = measure(fixture, 'session_read', lambda: session_path.read_bytes())
        assert c['file_read_bytes'] == len(blob) and c['file_reads'] == 1
        measure(fixture, 'session_decode', lambda: decode_json(blob))
        measure(fixture, 'state_model_validate', lambda: ResearchState.model_validate(raw))
        c = measure(fixture, 'workspace_verify', lambda: ws.verify(st))
        hashes = {h for a in st.manifest.values() for h in [a.content_hash, a.original_object_hash] if h}
        assert c['object_reads'] == c['file_reads'] == len(hashes) and c['verify'] == 1
        expected_bytes = sum(ws.object_path(cid, tid, h).stat().st_size for h in hashes)
        assert c['file_read_bytes'] == expected_bytes
        fixtures.append(dict(fixture=fixture, session_bytes=len(blob), events=len(decode_json(blob)['turns'][0]['events']),
                             manifest=len(st.manifest), unique_objects=len(hashes), verify_bytes=expected_bytes,
                             session_sha256=sha(blob), state_sha256=sha(encode_json(raw)),
                             source='fixed real P3 late-stage seed' if fixture=='fixed' else 'synthetic additive; not original task measurement'))

    run('fixed', data, raw_state, workspace, state, path)
    target = out/'atomic/session.json'
    target.parent.mkdir()
    count = measure('fixed', 'atomic_write', lambda: atomic_write(target, data))
    assert target.read_bytes() == data and count['file_read_bytes'] == len(data)
    assert count['fsync'] == 4 and count['file_fsync'] == 1 and count['directory_fsync'] == 3
    assert json.loads(count['sync_order']) == ['directory_fsync','directory_fsync','file_fsync','directory_fsync']
    assert not list(target.parent.glob('.*.tmp'))

    # No trustworthy earlier stage sessions are available in frozen P1-P6 inputs.
    # Append unrelated, valid operation_output entries, retaining all original refs and bytes.
    fixture_root = out/'synthetic'
    fixture_root.mkdir()
    import shutil
    shutil.copytree(source/'workspaces', fixture_root/'workspaces')
    # copytree preserves the frozen seed's read-only modes. Only new copied directories become writable.
    for directory in (fixture_root/'workspaces').rglob('*'):
        if directory.is_dir(): directory.chmod(0o755)
    (fixture_root/'workspaces').chmod(0o755)
    ws = ResearchWorkspace(fixture_root)
    extras = {}
    for i in range(390):
        key = f'p7-synthetic-{i:04d}'
        obj = encode_json({'synthetic': True, 'ordinal': i, 'payload': 'x'*4096})
        digest = sha(obj)
        ws.object_path(cid, tid, digest).write_bytes(obj)
        extras[key] = dict(artifact_id=key, content_hash=digest, type='operation_output', plan_item_id=None,
                           stage='generate_answer', source_dependencies=[], artifact_dependencies=[])
    diff = []
    for label, n in [('small',0),('medium',130),('large',390)]:
        candidate = copy.deepcopy(payload)
        candidate['turns'][0]['research']['manifest'].update(dict(list(extras.items())[:n]))
        raw = candidate['turns'][0]['research']; st = ResearchState.model_validate(raw)
        # State validation checks plan/ledger/receipt/artifact DAG closure. Verify checks object hashes+JSON.
        ws.verify(st)
        assert all(raw['manifest'][k] == v for k,v in raw_state['manifest'].items())
        assert candidate['turns'][0]['events'] == payload['turns'][0]['events']
        blob = encode_json(candidate); p = out/f'objects-{label}.json'; p.write_bytes(blob)
        run('objects-'+label, blob, raw, ws, st, p)
        diff.append(dict(fixture='objects-'+label, added_manifest=dict(list(extras.items())[:n]), removed_manifest=[], removed_objects=[], changes=['append manifest entries only'], retained_state_sha256=sha(encode_json(raw_state))))
    # More physical unreferenced files exist in the small/medium directory. verify never enumerates;
    # expose this explicitly: the independent variable is referenced object count, not directory count.
    for label, multiplier in [('small',1),('medium',2),('large',4)]:
        candidate = copy.deepcopy(payload); events = candidate['turns'][0]['events']
        template = copy.deepcopy(events[-1]); last_seq = events[-1]['seq']
        added = len(events)*(multiplier-1)
        for i in range(added):
            event = copy.deepcopy(template); event['seq'] = last_seq+i+1
            events.append(event)
        assert candidate['turns'][0]['research'] == raw_state
        assert [e['seq'] for e in events] == list(range(1, len(events)+1))
        blob = encode_json(candidate); p = out/f'events-{label}.json'; p.write_bytes(blob)
        run('events-'+label, blob, raw_state, workspace, state, p)
        diff.append(dict(fixture='events-'+label, added_events=added, exact_template=template,
                         sequence_rule='original last seq + i + 1; i=0..added_events-1', removed_events=[], changes=['append synthetic copies of last event; no research changes']))
    assert tree_manifest(source) == before
    verify_pins()
    for name, rows in [('samples.csv',probes), ('micro-census.csv',census)]:
        with (out/name).open('w', newline='') as f:
            writer = csv.DictWriter(f, list(rows[0])); writer.writeheader(); writer.writerows(rows)
    write(out/'fixtures.json', fixtures); write(out/'fixture-differences.json', diff)
    write(out/'verification.json', dict(passed=True, warmup_per_operation=1, measured_repeats=10,
          measurements=len(probes), operations=len(census), guard_denied=dict(guard.counts),
          source_before=before, source_after_unchanged=True, code_original_and_P2_P3_P5_P6_pins=True,
          fixed_unique_objects=len(refs), fixed_verify_bytes=bytes_per_verify,
          physical_synthetic_objects=len(refs)+390, unreferenced_objects='retained; verify never enumerates directories',
          real_scale_snapshots='unavailable; no manifest reduction attempted', cache='warm-cache; no eviction',
          atomic_target=str(target), atomic_implementation='production atomic_write; existing parent, 3 directory + 1 file fsync',
          python=sys.version, uname=list(os.uname()), load=list(os.getloadavg()),
          limits=['not OS sandbox','CPU timer includes Python and kernel CPU; wall minus CPU is not disk time',
                  'synthetic event copies are decoder workloads, not a valid executed research history']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path('/tmp/aika-stream-perf-yUs0ZU'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    main(args.root, args.out)
