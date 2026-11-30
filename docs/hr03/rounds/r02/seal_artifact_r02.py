"""Create the additive r02 implementation/repair manifest; never overwrite r01."""
import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest

FILES = [
    'aika/hybrid_runtime/__init__.py',
    'aika/hybrid_runtime/__main__.py',
    'aika/hybrid_runtime/corpus.py',
    'aika/hybrid_runtime/providers.py',
    'aika/hybrid_runtime/runner.py',
    'tests/test_hybrid_runtime_r02.py',
    'docs/hr03/README.md',
    'docs/hr03/current.json',
    'docs/hr03/vector-manifest-r02.json',
    'docs/hr03/rounds/r02/README.md',
    'docs/hr03/rounds/r02/contract.md',
    'docs/hr03/rounds/r02/deepseek-auth-diagnosis.md',
    'docs/hr03/rounds/r02/preflight-plan-r02.md',
    'docs/hr03/rounds/r02/build-provenance.md',
    'docs/hr03/rounds/r02/baseline-before-hashes.json',
    'docs/hr03/rounds/r02/features-before-r02.json',
    'docs/hr03/rounds/r02/before-r02-hashes.json',
    'docs/hr03/rounds/r02/diagnose_deepseek_auth.py',
    'docs/hr03/rounds/r02/capture_preservation_r02.py',
    'docs/hr03/rounds/r02/seal_vector_manifest_r02.py',
    'docs/hr03/rounds/r02/seal_artifact_r02.py',
    'docs/hr03/rounds/r02/seal_evidence_r02.py',
    'docs/hr03/rounds/r02/verify_r02.py',
    'docs/hr03/rounds/r02/run_checks_r02.py',
    'docs/project-tracking/HANDOFF.md',
    'docs/project-tracking/HYBRID-RETRIEVAL-HANDOFF.md',
    'docs/project-tracking/PROGRESS.md',
    'docs/project-tracking/DECISIONS.md',
    'docs/project-tracking/features.json',
]


def main():
    destination = ROOT/'docs/hr03/artifact-manifest-r02.json'
    if destination.exists():
        raise ValueError('refuse to overwrite r02 artifact manifest')
    missing = [name for name in FILES if not (ROOT/name).is_file()]
    if missing:
        raise ValueError('missing r02 artifact: %r' % missing)
    manifest = {
        'role':'HR03 r02 offline repair implementation/evidence snapshot; additive to r01; not formal experiment baseline',
        'independent_review':'r01 completed; r02 fixes pending independent re-review',
        'supersedes':'docs/hr03/artifact-manifest.json (preserved unchanged)',
        'created_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'files':{name:digest((ROOT/name).read_bytes()) for name in sorted(FILES)},
    }
    destination.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':'ARTIFACT_MANIFEST_R02_OK','files':len(manifest['files']),
                      'sha256':digest(destination.read_bytes())}))


if __name__ == '__main__':
    main()
