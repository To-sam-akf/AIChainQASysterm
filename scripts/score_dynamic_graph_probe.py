#!/usr/bin/env python3
"""Score recorded probe outputs after extraction; reference labels never reach the model."""
import argparse
import json
from pathlib import Path
import sys


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--corpus',required=True,type=Path)
    parser.add_argument('--gold',required=True,type=Path)
    parser.add_argument('--probe-dir',required=True,type=Path)
    parser.add_argument('--output-dir',required=True,type=Path)
    args=parser.parse_args()
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from aika.eval.dynamic_graph import load_corpus,score,SCORING_VERSION,content_hash
    from aika.dynamic_graph_models import normalized_name
    corpus=load_corpus(args.corpus);gold=json.loads(args.gold.read_text())
    outcomes=json.loads((args.probe_dir/'outcomes.json').read_text())
    if outcomes['corpus_hash']!=content_hash(corpus):raise ValueError('probe corpus mismatch')
    # Resolve opaque reference IDs only by exact, same-type reference mentions.
    # Model-provided aliases cannot promote an unmatched mention to a known ID.
    reference={}
    for sample in gold['samples']:
        for entity in sample['entities']:
            key=(entity['entity_type'],normalized_name(entity['mention']))
            reference.setdefault(key,set()).add(entity['canonical_id'])
    def entity_id(entity):
        key=(entity['entity_type'],normalized_name(entity['name']))
        ids=reference.get(key,set())
        return next(iter(ids)) if len(ids)==1 else 'unresolved:'+':'.join(key)
    samples=[]
    for result in outcomes['samples']:
        entities={};relations=[]
        for candidate in result.get('snapshot',{}).get('candidates',[]):
            subject,obj=candidate['subject'],candidate['object']
            for entity in (subject,obj):
                key=(entity['name'],entity['entity_type'])
                entities[key]=dict(mention=entity['name'],entity_type=entity['entity_type'],canonical_id=entity_id(entity))
            relations.append(dict(subject_id=entity_id(subject),object_id=entity_id(obj),predicate=candidate['predicate'],
                polarity=candidate['polarity'],valid_from=candidate['valid_from'],valid_to=candidate['valid_to'],
                disclosed_at=candidate['disclosed_at'],evidence=candidate['evidence'],review_status=candidate['review_status']))
        samples.append(dict(sample_id=result['sample_id'],status=result['status'],entities=list(entities.values()),relations=relations,
            physical_calls=result.get('physical_calls'),total_tokens=result.get('total_tokens'),elapsed_seconds=result.get('elapsed_seconds')))
    predictions=dict(corpus_hash=content_hash(corpus),scoring_version=SCORING_VERSION,samples=samples)
    report=score(corpus,gold,predictions)
    report['alignment_policy']='exact_same_type_reference_mentions_after_extraction; model_aliases_untrusted'
    report['annotation_status']=gold.get('annotation_status','unknown')
    args.output_dir.mkdir()
    (args.output_dir/'predictions.json').write_text(json.dumps(predictions,ensure_ascii=False,indent=2)+'\n')
    (args.output_dir/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False))


if __name__=='__main__':main()
