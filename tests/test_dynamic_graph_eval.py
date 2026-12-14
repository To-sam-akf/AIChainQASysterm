from copy import deepcopy

import pytest

from aika.eval.dynamic_graph import SCORING_VERSION,content_hash,load_corpus,score


def data():
    corpus={'schema_version':1,'samples':[{'sample_id':'s','document_id':'d','version':1,'chunks':[]}]}
    row=dict(sample_id='s',entities=[dict(mention='甲',entity_type='Company',canonical_id='a')],relations=[dict(
        subject_id='a',predicate='HAS_PRODUCT',object_id='b',polarity='supports',
        evidence=dict(chunk_id='knowledge:d:1:0',page='1',start=0,end=2,quote_hash='h'))])
    gold=dict(corpus_hash=content_hash(corpus),scoring_version=SCORING_VERSION,samples=[row])
    predictions=deepcopy(gold)
    predictions["samples"][0]["status"]="ready"
    return corpus,gold,predictions


def test_exact_match_and_unknown_usage_are_distinct():
    corpus,gold,predictions=data()
    result=score(corpus,gold,predictions)
    assert result['entity']['precision']==result['relation']['recall']==result['evidence']['recall']==1
    assert result['physical_calls'] is None and result['total_tokens'] is None
    assert result['pending_review_ratio']==1
    assert result['alignment_policy']=='exact_same_type_reference_mentions_after_extraction; model_aliases_untrusted'
    assert result['annotation_status']=='unknown'


def test_wrong_polarity_and_wrong_location_do_not_score_as_supported_fact():
    corpus,gold,predictions=data()
    predictions['samples'][0]['relations'][0]['polarity']='denies'
    result=score(corpus,gold,predictions)
    assert result['relation']['precision']==0 and result['evidence']['recall']==0
    predictions['samples'][0]['relations'][0]['polarity']='supports'
    predictions['samples'][0]['relations'][0]['evidence']['page']='2'
    result=score(corpus,gold,predictions)
    assert result['relation']['precision']==1 and result['evidence']['precision']==0


def test_missing_samples_or_changed_data_refuse_comparison():
    corpus,gold,predictions=data()
    predictions['samples']=[]
    with pytest.raises(ValueError):score(corpus,gold,predictions)
    corpus['samples'][0]['version']=2
    with pytest.raises(ValueError):score(corpus,gold,predictions)


def test_corpus_loader_rejects_embedded_answer_labels(tmp_path):
    path=tmp_path/'corpus.json'
    path.write_text('{"schema_version":1,"samples":[],"gold":{}}')
    with pytest.raises(ValueError):load_corpus(path)
