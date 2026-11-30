"""Align identical page content across the split-index build; no model redefinition."""
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest,open_readonly


def main():
    out = ROOT/'docs/hr03'
    runtime = out/'runtime'
    old,new = runtime/'corpus-v2.sqlite',runtime/'corpus-v3.sqlite'
    def pages(path):
        db = open_readonly(path)
        result = {r['chunk_id']:json.loads(r['body']) for r in db.execute('SELECT chunk_id,body FROM pages')}
        db.close()
        return result
    original,current = pages(old),pages(new)
    assert original == current and len(current)==1711
    manifest = json.loads((out/'vector-manifest.json').read_text())
    assert manifest['corpus_sha256']==digest(old.read_bytes())
    assert manifest['index_sha256']==digest((runtime/'vectors.npz').read_bytes())
    manifest['embedding_origin_corpus_sha256'] = manifest['corpus_sha256']
    manifest['corpus_sha256'] = digest(new.read_bytes())
    manifest['alignment'] = {'reason':'split graph into a separate file so G-disabled routes cannot read graph data',
                             'all_original_and_current_page_objects_identical':True,'pages_compared':len(current),
                             'vector_bytes_unchanged':True,'model_and_pooling_unchanged':True}
    destination = out/'vector-current-manifest.json'
    if destination.exists():
        raise ValueError('refuse to overwrite manifest')
    destination.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(manifest['alignment']))


if __name__=='__main__':
    main()
