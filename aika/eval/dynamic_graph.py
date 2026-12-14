"""Exact, versioned graph quality scoring; never performs extraction or calls models."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from statistics import median
import math


SCORING_VERSION='dynamic-graph-exact-v1'


def content_hash(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def load_corpus(path):
    """The extraction harness reads only corpus bytes, never adjacent gold labels."""
    value=json.loads(Path(path).read_text())
    if set(value) != {'schema_version','samples'} or value['schema_version'] != 1:
        raise ValueError('unsupported graph corpus')
    ids=set()
    for sample in value['samples']:
        if set(sample) != {'sample_id','document_id','version','chunks'} or sample['sample_id'] in ids:
            raise ValueError('invalid or duplicate graph sample')
        ids.add(sample['sample_id'])
    return value


def prf(expected,actual):
    correct=len(expected & actual)
    precision=correct/len(actual) if actual else None
    recall=correct/len(expected) if expected else None
    f1=(2*precision*recall/(precision+recall) if precision is not None and recall is not None and precision+recall else
        0.0 if precision is not None and recall is not None else None)
    return dict(correct=correct,expected=len(expected),predicted=len(actual),precision=precision,recall=recall,f1=f1)


def entity_key(sample,row):
    return (sample,row['mention'],row['entity_type'],row['canonical_id'])


def relation_key(sample,row):
    return (sample,row['subject_id'],row['predicate'],row['object_id'],row['polarity'],
            row.get('valid_from'),row.get('valid_to'),row.get('disclosed_at'))


def evidence_key(sample,row):
    evidence=row['evidence']
    return (*relation_key(sample,row),evidence['chunk_id'],evidence['page'],
            evidence['start'],evidence['end'],evidence['quote_hash'])


def score(corpus,gold,predictions):
    if gold.get('corpus_hash') != content_hash(corpus) or predictions.get('corpus_hash') != content_hash(corpus):
        raise ValueError('graph corpus identity mismatch')
    if gold.get('scoring_version') != SCORING_VERSION or predictions.get('scoring_version') != SCORING_VERSION:
        raise ValueError('incomparable graph scoring versions')
    allowed={sample['sample_id'] for sample in corpus['samples']}
    def indexed(document):
        rows=document['samples']
        ids=[row['sample_id'] for row in rows]
        if len(ids)!=len(set(ids)) or set(ids)!=allowed:
            raise ValueError('every frozen sample must have exactly one explicit outcome')
        return {row['sample_id']:row for row in rows}
    expected,actual=indexed(gold),indexed(predictions)
    e_gold,e_actual,r_gold,r_actual,ev_gold,ev_actual=set(),set(),set(),set(),set(),set()
    alignment_errors=0
    pending=relations=0
    for sample in sorted(allowed):
        label,result=expected[sample],actual[sample]
        if result.get('status') not in ('ready','partial','failed','not_run'):
            raise ValueError('prediction requires explicit execution outcome')
        for row in label['entities']: e_gold.add(entity_key(sample,row))
        for row in result['entities']: e_actual.add(entity_key(sample,row))
        truth={(row['mention'],row['entity_type']):row['canonical_id'] for row in label['entities']}
        alignment_errors+=sum(truth.get((row['mention'],row['entity_type']),row['canonical_id'])!=row['canonical_id'] for row in result['entities'])
        for row in label['relations']:
            r_gold.add(relation_key(sample,row));ev_gold.add(evidence_key(sample,row))
        for row in result['relations']:
            r_actual.add(relation_key(sample,row));ev_actual.add(evidence_key(sample,row))
            relations+=1
            pending+=row.get('review_status','pending_review')=='pending_review'
    outcomes=list(actual.values())
    calls=[row.get('physical_calls') for row in outcomes]
    tokens=[row.get('total_tokens') for row in outcomes]
    latencies=[row.get('elapsed_seconds') for row in outcomes]
    for metric in (calls,tokens,latencies):
        if any(value is not None and (type(value) not in (int,float) or not math.isfinite(value) or value<0) for value in metric):
            raise ValueError('invalid measured usage or latency')
    return dict(scoring_version=SCORING_VERSION,corpus_hash=content_hash(corpus),
        gold_hash=content_hash(gold),predictions_hash=content_hash(predictions),
        entity=prf(e_gold,e_actual),relation=prf(r_gold,r_actual),evidence=prf(ev_gold,ev_actual),
        alignment_errors=alignment_errors,pending_review_ratio=pending/relations if relations else None,
        physical_calls=sum(calls) if all(value is not None for value in calls) else None,
        total_tokens=sum(tokens) if all(value is not None for value in tokens) else None,
        median_elapsed_seconds=median(latencies) if latencies and all(value is not None for value in latencies) else None,
        outcomes={key:sum(row.get('status')==key for row in outcomes) for key in ('ready','partial','failed','not_run')},
        alignment_policy='exact_same_type_reference_mentions_after_extraction; model_aliases_untrusted',
        annotation_status=gold.get('annotation_status','unknown'))
