"""Verify the r02 additive seals without changing code, models or databases."""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime import RUNTIME_VERSION, runtime_code_sha256
from aika.hybrid_runtime.corpus import digest


def check_hash(name, expected):
    actual = digest((ROOT/name).read_bytes())
    if actual != expected:
        raise AssertionError('hash mismatch: '+name)


def main():
    out = ROOT/'docs/hr03'
    round_dir = out/'rounds/r02'
    artifact_path = out/'artifact-manifest-r02.json'
    evidence_path = round_dir/'evidence-manifest-r02.json'
    artifact = json.loads(artifact_path.read_text())
    evidence = json.loads(evidence_path.read_text())
    check_hash('docs/hr03/artifact-manifest-r02.json', digest(artifact_path.read_bytes()))
    if evidence['artifact_manifest_r02_sha256'] != digest(artifact_path.read_bytes()):
        raise AssertionError('evidence does not seal artifact r02')
    for name, sha in artifact['files'].items():
        check_hash(name, sha)
    for name, sha in evidence['files'].items():
        check_hash(name, sha)
    for name, item in evidence['runtime_assets'].items():
        path = ROOT/name
        if not path.is_file():
            raise AssertionError('runtime asset missing: '+name)
        if digest(path.read_bytes()) != item['sha256'] or path.stat().st_size != item['size']:
            raise AssertionError('runtime asset mismatch: '+name)
    for name, sha in evidence['old_seals'].items():
        check_hash(name, sha)
    r01 = json.loads((out/'artifact-manifest.json').read_text())
    if evidence['old_seals']['docs/hr03/artifact-manifest.json'] != digest((out/'artifact-manifest.json').read_bytes()):
        raise AssertionError('old artifact manifest changed')
    if r01['files']['docs/hr03/verify.py'] != digest((out/'verify.py').read_bytes()):
        raise AssertionError('old verify.py changed')
    if evidence['old_seals']['docs/hr03/independent-review-r01.md'] != 'fd2e63e4cf53c13aa653781f74c86203508cd95c25e5cb81fe2bea2ca3b00d26':
        raise AssertionError('r01 review hash changed')
    vector = json.loads((out/'vector-manifest-r02.json').read_text())
    if not vector.get('tokenizers'):
        raise AssertionError('tokenizer identity missing')
    if vector['source_manifest_sha256'] != digest((out/'vector-current-manifest.json').read_bytes()):
        raise AssertionError('vector r02 source manifest mismatch')
    if vector['index_sha256'] != digest((out/'runtime/vectors.npz').read_bytes()):
        raise AssertionError('vector index mismatch')
    current = json.loads((out/'current.json').read_text())
    if current.get('status') != 'in_progress':
        raise AssertionError('HR-03 current is not in_progress')
    features = json.loads((ROOT/'docs/project-tracking/features.json').read_text())
    tasks = {t['id']:t for t in features['tasks']}
    if tasks['HR-03']['status'] != 'in_progress' or 'done' in tasks['HR-03']['history']:
        raise AssertionError('HR-03 status/history changed')
    if tasks['HR-04']['status'] != 'planned':
        raise AssertionError('HR-04 was started')
    if current.get('formal_experiment_baseline') is not False or current.get('next_stage_started') is not False:
        raise AssertionError('formal baseline/next stage flag changed')
    links = 0
    for md in out.rglob('*.md'):
        text = md.read_text()
        if not text.endswith('\n') or any(line != line.rstrip() for line in text.splitlines()):
            raise AssertionError('whitespace/end-newline: '+str(md))
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',text):
            if '://' in target or target.startswith('#'):
                continue
            destination = (md.parent/target.split('#')[0]).resolve()
            if not destination.is_relative_to(ROOT) or not destination.exists():
                raise AssertionError('broken relative link: %s -> %s' % (md,target))
            links += 1
    for path in list((ROOT/'aika/hybrid_runtime').glob('*.py')) + list((ROOT/'docs/hr03/rounds/r02').glob('*.py')) + \
                [ROOT/'tests/test_hybrid_runtime.py', ROOT/'tests/test_hybrid_runtime_r02.py']:
        ast.parse(path.read_text(),filename=str(path))
    print(json.dumps({'status':'PASS_R02_OFFLINE_REPAIR_SEAL','runtime_version':RUNTIME_VERSION,
                      'runtime_code_sha256':runtime_code_sha256(),'artifact_files':len(artifact['files']),
                      'evidence_files':len(evidence['files']),'runtime_assets':len(evidence['runtime_assets']),
                      'old_seals':len(evidence['old_seals']),'relative_links_checked':links,
                      'tokenizers':vector['tokenizers'],'hr03_status':tasks['HR-03']['status'],
                      'limits':'offline seal verification only; no model/DB/real FULL; HR-03 remains in_progress'},
                     ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
