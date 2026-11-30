"""Offline current-artifact consistency. Never equates this with integration/review PASS."""
import ast
import csv
import json
from pathlib import Path
import re
import sys
import unicodedata

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from aika.hybrid_runtime.corpus import digest,normalized,open_readonly,page_id
from aika.hybrid_runtime.runner import VARIANTS
from aika.hybrid_eval.schema import load_cases


def quote_range(text,quote):
    chars,offsets = [],[]
    for i,char in enumerate(text):
        for value in unicodedata.normalize('NFKC',char).lower():
            if not value.isspace():
                chars.append(value);offsets.append(i)
    key = normalized(quote)
    at = ''.join(chars).find(key)
    assert at>=0 and key
    return offsets[at],offsets[at+len(key)-1]+1


def main():
    out = ROOT/'docs/hr03'
    runtime = out/'runtime'
    corpus = runtime/'corpus-v3.sqlite'
    manifest = json.loads((out/'corpus-v3-manifest.json').read_text())
    assert digest(corpus.read_bytes())==manifest['sqlite_sha256']
    for name,sha in manifest['inputs'].items():
        assert digest((ROOT/name).read_bytes())==sha,name
    db = open_readonly(corpus)
    assert {r['name'] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}=={'pages','postings'}
    pages = {r['chunk_id']:json.loads(r['body']) for r in db.execute('SELECT chunk_id,body FROM pages')}
    db.close()
    assert len(pages)==1711 and len({p['report_id'] for p in pages.values()})==9
    extracted = {}
    for cid,page in pages.items():
        if page['extracted_path'] not in extracted:
            extracted[page['extracted_path']] = (ROOT/page['extracted_path']).read_text().split('\f')
        assert extracted[page['extracted_path']][page['physical_page']-1]==page['text']
        assert page_id(page['pdf_sha256'],page['physical_page'],page['text'])==cid
        assert digest(page['text'])==page['text_sha256']
        assert page['char_start']==0 and page['char_end']==len(page['text'])
    graph_path = runtime/manifest['graph']['index_file']
    assert digest(graph_path.read_bytes())==manifest['graph']['index_sha256']
    graph = open_readonly(graph_path)
    edges = [json.loads(r['body']) for r in graph.execute('SELECT body FROM edges')]
    graph.close()
    assert len(edges)==manifest['graph']['located_edges']==918
    audit = []
    for edge in edges:
        page = pages[edge['chunk_id']]
        prop = edge['properties']
        assert prop['source_report_id']==page['report_id'] and int(prop['page'])==page['physical_page']
        assert edge['time_key']==page['time_key'] and edge['head']==prop['head_name'] and edge['tail']==prop['tail_name']
        assert edge['relation']==prop['relation']
        start,end = quote_range(page['text'],prop['evidence'])
        audit.append({'relation_id':prop['relation_id'],'chunk_id':page['chunk_id'],'physical_page':page['physical_page'],
                      'char_start':start,'char_end':end,'actual_slice_sha256':digest(page['text'][start:end]),
                      'normalization':'NFKC/whitespace/case only; no semantic equivalence claim'})
    audit_path = runtime/'graph-source-audit.jsonl'
    audit_data = ''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in audit)
    if audit_path.exists():
        assert audit_path.read_text()==audit_data
    else:
        audit_path.write_text(audit_data)
    vector = json.loads((out/'vector-current-manifest.json').read_text())
    assert vector['corpus_sha256']==manifest['sqlite_sha256'] and vector['pages']==1711 and vector['segments']==14897
    assert vector['dimension']==512 and vector['model']=='BAAI/bge-small-zh-v1.5'
    assert digest((runtime/'vectors.npz').read_bytes())==vector['index_sha256']
    for name,sha in vector['model_file_hashes'].items():
        assert digest((runtime/'model-cache'/name).read_bytes())==sha
    cases = load_cases(out/'bound-v2/cases.private.jsonl')
    assert len(cases)==10 and len({c['group_id'] for c in cases})==4
    assert all(c['mapping_status']=='bound' and c['judgment_pool_status']=='pending' and c['split']=='dev' for c in cases)
    mappings = json.loads((out/'bound-v2/anchor-map.private.json').read_text())
    assert len({m['anchor_id'] for m in mappings})==23 and len({m['chunk_id'] for m in mappings})==14
    by_case = {c['case_id']:c for c in cases}
    for m in mappings:
        page = pages[m['chunk_id']]
        anchor = by_case[m['case_id']]['anchors'][m['anchor_id']]
        assert page['pdf_sha256']==m['pdf_sha256']==anchor['pdf_sha256']
        actual = page['text'][m['char_start']:m['char_end']]
        assert actual==anchor['quote'] and digest(actual)==m['quote_sha256']
    assert by_case['HR01-09']['units'][0]['metric_scope']['unit'] is None
    assert next(u for u in by_case['HR01-08']['units'] if u['unit_id']=='r2')['evidence_sets']==[['E21','E11']]
    assert by_case['HR01-10']['paths']==[]
    traces = {}
    for path in sorted((out/'preflight').glob('*.json')):
        trace = json.loads(path.read_text())
        traces[path.name] = trace
        enabled = VARIANTS[trace['variant']]
        assert trace['total_calls']==len(trace['calls'])<=trace['budget']['max_calls']
        assert all(c['channel'] in enabled for c in trace['calls'])
        assert trace['context_bytes']<=trace['budget']['context_bytes']
        assert len(trace['evidence'])<=trace['budget']['final_k']
        for page in trace['evidence']:
            assert page==pages[page['chunk_id']]
        if trace['status']=='ok':
            assert trace['context_bytes']==len(json.dumps(trace['evidence'],ensure_ascii=False,separators=(',',':')).encode())
        if trace['status'] in ('failed','timeout'):
            assert not trace['evidence']
        for call in trace['calls']:
            if call['channel'] in ('B','G'):
                assert call['query']==trace['question']
            assert digest(call['query'])==call['query_sha256']
            for hit in call.get('candidates',[]):
                assert hit['chunk_id'] in pages
    assert traces['b-v1.json']['status']=='ok' and [c['channel'] for c in traces['b-v1.json']['calls']]==['B']
    assert traces['bvg-v1.json']['status']=='ok' and [c['channel'] for c in traces['bvg-v1.json']['calls']]==['B','V','G']
    reservations = [json.loads(line) for line in (runtime/'hyde-ledger.jsonl').read_text().splitlines()]
    assert len(reservations)<=2 and all(r['max_tokens']<=192 and r['prompt_bytes']<=4096 and r['retries']==0 for r in reservations)
    responses = [json.loads((runtime/f"hyde-response-{r['reservation']}.json").read_text()) for r in reservations]
    assert responses[-1].get('http_status')==401
    # Keep HR02 historical seal; the one shared live gate test legitimately evolved.
    old_seal = json.loads((ROOT/'docs/hr02/artifact-manifest.json').read_text())['files']
    changed = [name for name,sha in old_seal.items() if digest((ROOT/name).read_bytes())!=sha]
    assert changed==['tests/test_task_gate.py'],changed
    links = 0
    for p in list(out.rglob('*.md'))+[ROOT/'docs/project-tracking/HR-03-contract.md']:
        for target in re.findall(r'\[[^\]]+\]\(([^)]+)\)',p.read_text()):
            if '://' in target or target.startswith('#'):
                continue
            destination = (p.parent/target.split('#')[0]).resolve()
            assert destination.is_relative_to(ROOT) and destination.exists(),(p,target)
            links += 1
    for p in list((ROOT/'aika/hybrid_runtime').glob('*.py'))+[ROOT/'tests/test_hybrid_runtime.py']:
        ast.parse(p.read_text(),filename=str(p))
    seal_path = out/'artifact-manifest.json'
    if seal_path.exists():
        for name,sha in json.loads(seal_path.read_text())['files'].items():
            assert digest((ROOT/name).read_bytes())==sha,name
    print(json.dumps({'status':'PASS_HR03_SOURCE_AND_TRACE_CONSISTENCY','pages':1711,'reports':9,'located_graph_edges':918,
                      'embedding_segments':14897,'bound_cases':10,'source_anchors':23,'bound_pages':14,
                      'graph_quote_audit_sha256':digest(audit_data),'preflight_B':'ok','preflight_BVG':'ok',
                      'real_HyDE_preflight':'failed_http_401','independent_review':'pending',
                      'historical_HR02_seal_difference':changed,'relative_links_checked':links,
                      'limits':'consistency only; no effect comparison, formal baseline or HR03 acceptance'},ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
