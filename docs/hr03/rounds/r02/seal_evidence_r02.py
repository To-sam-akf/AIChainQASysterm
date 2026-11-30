"""Seal r02 evidence: tracked evidence, old r01 seals and present runtime assets."""
import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest

EXTRA_FILES = [
    'tests/test_hybrid_runtime.py',
    'tests/test_hybrid_eval.py',
    'tests/test_hybrid_runtime_r02.py',
    'docs/project-tracking/HR-03-contract.md',
    'docs/project-tracking/features.json',
    'docs/project-tracking/HANDOFF.md',
    'docs/project-tracking/HYBRID-RETRIEVAL-HANDOFF.md',
    'docs/project-tracking/PROGRESS.md',
    'docs/project-tracking/DECISIONS.md',
    'docs/hr02/prepared-v2/tasks.public.jsonl',
    'docs/hr01/rounds/r04/download-request.json',
    'docs/hr01/rounds/r04/extraction.json',
    'data/curated_merged/relations.csv',
]
EXCLUDE = {
    'docs/hr03/rounds/r02/evidence-manifest-r02.json',
    'docs/hr03/rounds/r02/logs/old-verify-r02.json',
    'docs/hr03/rounds/r02/logs/verify-r02-postseal.json',
}


def main():
    destination = ROOT/'docs/hr03/rounds/r02/evidence-manifest-r02.json'
    if destination.exists():
        raise ValueError('refuse to overwrite r02 evidence manifest')
    artifact_path = ROOT/'docs/hr03/artifact-manifest-r02.json'
    if not artifact_path.exists():
        raise ValueError('artifact manifest r02 missing')
    files = {}
    for path in sorted((ROOT/'docs/hr03').rglob('*')):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        if rel.startswith('docs/hr03/runtime/') or rel in EXCLUDE:
            continue
        files[rel] = digest(path.read_bytes())
    for rel in EXTRA_FILES:
        path = ROOT/rel
        if not path.is_file():
            raise ValueError('missing evidence file: '+rel)
        files[rel] = digest(path.read_bytes())
    runtime = {}
    for path in sorted((ROOT/'docs/hr03/runtime').rglob('*')):
        if path.is_file():
            rel = path.relative_to(ROOT).as_posix()
            runtime[rel] = {'size':path.stat().st_size,'sha256':digest(path.read_bytes())}
    old_seals = {}
    for rel in ('docs/hr03/artifact-manifest.json','docs/hr03/independent-review-r01.md',
                'docs/hr03/verification.json','docs/hr03/resource-usage.json',
                'docs/hr03/preservation.json','docs/hr03/ROUTES.md'):
        old_seals[rel] = digest((ROOT/rel).read_bytes())
    manifest = {
        'role':'HR03 r02 additive evidence seal; includes r01 historical seals and present runtime assets',
        'created_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'artifact_manifest_r02_sha256':digest(artifact_path.read_bytes()),
        'old_seals':old_seals,
        'files':dict(sorted(files.items())),
        'runtime_assets':runtime,
        'runtime_note':'docs/hr03/runtime is gitignored; hashes identify local assets and are verified when present',
        'exclude_from_seal':sorted(EXCLUDE),
        'limits':'offline evidence seal only; not a real-service acceptance'
    }
    destination.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':'EVIDENCE_MANIFEST_R02_OK','files':len(files),'runtime_assets':len(runtime),
                      'sha256':digest(destination.read_bytes())}))


if __name__ == '__main__':
    main()
