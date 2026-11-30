"""SCORING SIDE ONLY. Never imported by the runtime runner or source builders."""
import copy
import json
from pathlib import Path

from aika.hybrid_eval.schema import load_cases, validate_case
from .corpus import digest, open_readonly


def bind(root, corpus, private_cases, output):
    root, output = Path(root),Path(output)
    if output.exists():
        raise ValueError('refuse to overwrite bound annotation version')
    db = open_readonly(corpus)
    pages = [json.loads(r['body']) for r in db.execute('SELECT body FROM pages')]
    db.close()
    by_page = {(p['report_id'],p['physical_page']):p for p in pages}
    bound, mappings = [], []
    for original in load_cases(private_cases):
        case = copy.deepcopy(original)
        direct = {a for unit in case['units'] for alt in unit['evidence_sets'] for a in alt}
        judgments = {}
        for aid, anchor in case['anchors'].items():
            page = by_page[(anchor['report_id'],anchor['physical_page'])]
            if page['pdf_sha256'] != anchor['pdf_sha256'] or digest((root/anchor['pdf_path']).read_bytes()) != anchor['pdf_sha256']:
                raise ValueError('binding PDF identity mismatch')
            if page['extracted_path'] != anchor['extracted_path']:
                raise ValueError('binding extraction version mismatch')
            full = (root/anchor['extracted_path']).read_text().split('\f')[anchor['physical_page']-1]
            start,end = anchor['char_start'],anchor['char_end']
            if full != page['text'] or full[start:end] != anchor['quote'] or digest(full[start:end]) != anchor['quote_sha256']:
                raise ValueError('binding actual page/quote range mismatch')
            if aid in direct:
                entry = judgments.setdefault(page['chunk_id'],{'grade':2,'anchor_ids':[]})
                entry['anchor_ids'].append(aid)
            mappings.append({'case_id':case['case_id'],'anchor_id':aid,'chunk_id':page['chunk_id'],
                             'pdf_sha256':page['pdf_sha256'],'text_sha256':page['text_sha256'],
                             'physical_page':page['physical_page'],'char_start':start,'char_end':end,
                             'quote_sha256':anchor['quote_sha256'],'printed_page':anchor['printed_page']})
        case['judgments'] = judgments
        case['mapping_status'] = 'bound'
        case['judgment_pool_status'] = 'pending' # Other retrieved pages unknown, never automatically grade 0.
        validate_case(case)
        bound.append(case)
    output.mkdir(parents=True)
    (output/'cases.private.jsonl').write_text(''.join(json.dumps(c,ensure_ascii=False)+'\n' for c in bound))
    (output/'anchor-map.private.json').write_text(json.dumps(mappings,ensure_ascii=False,indent=2)+'\n')
    manifest = {'role':'scoring-side source binding; not experiment gold freeze','cases':len(bound),
                'distinct_anchors':len({m['anchor_id'] for m in mappings}),
                'distinct_pages':len({m['chunk_id'] for m in mappings}),
                'corpus_sha256':digest(Path(corpus).read_bytes()),
                'input_cases_sha256':digest(Path(private_cases).read_bytes()),
                'bound_cases_sha256':digest((output/'cases.private.jsonl').read_bytes()),
                'judgment_pool_status':'pending','other_pages':'unjudged, not negative',
                'human_review':'existing HR01 scope only; new retrieval outputs not human reviewed'}
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    return manifest
