"""Additive r02 vector manifest: preserve r01 manifest, add tokenizer library identity."""
import datetime
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest


def main():
    out = ROOT/'docs/hr03'
    runtime = out/'runtime'
    source = out/'vector-current-manifest.json'
    destination = out/'vector-manifest-r02.json'
    if destination.exists():
        raise ValueError('refuse to overwrite r02 vector manifest')
    manifest = json.loads(source.read_text())
    if digest((runtime/'vectors.npz').read_bytes()) != manifest['index_sha256']:
        raise ValueError('vector index hash mismatch')
    if digest((runtime/'corpus-v3.sqlite').read_bytes()) != manifest['corpus_sha256']:
        raise ValueError('corpus hash mismatch')
    for relative,sha in manifest['model_file_hashes'].items():
        if digest((runtime/'model-cache'/relative).read_bytes()) != sha:
            raise ValueError('model artifact hash mismatch: '+relative)
    dependencies = json.loads((out/'logs/runtime-dependencies.json').read_text())
    packages = json.loads(dependencies['stdout'])['packages']
    tokenizers = packages.get('tokenizers')
    if not tokenizers:
        raise ValueError('tokenizers version missing from r01 dependency log')
    manifest['tokenizers'] = tokenizers
    manifest['supersedes'] = 'docs/hr03/vector-current-manifest.json'
    manifest['source_manifest_sha256'] = digest(source.read_bytes())
    manifest['sealed_at_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    manifest['r02_note'] = 'additive identity record; vectors/model/pooling unchanged; r01 manifest preserved'
    if destination.exists():
        raise ValueError('refuse to overwrite r02 vector manifest')
    destination.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':'VECTOR_MANIFEST_R02_OK','tokenizers':tokenizers,
                      'index_sha256':manifest['index_sha256'],'source_manifest_sha256':manifest['source_manifest_sha256']}))


if __name__ == '__main__':
    main()
