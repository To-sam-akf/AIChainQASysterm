import hashlib
import json

import pytest

from aika.dynamic_graph_extraction import ExtractionBatch, ExtractionLimits, extract_snapshot
from aika.dynamic_graph_models import GraphTaskIdentity


IDENTITY = GraphTaskIdentity(document_id='doc', document_version=1, extractor_version='v1')
TEXT = '甲公司生产乙产品'
BATCH = ExtractionBatch(chunk_id='knowledge:doc:1:0', page='2', text=TEXT)


def relation():
    return {'subject': {'name': '甲公司', 'entity_type': 'Company'}, 'predicate': 'HAS_PRODUCT',
            'object': {'name': '乙产品', 'entity_type': 'Product'}, 'review_status': 'accepted',
            'evidence': {'document_id': 'doc', 'document_version': 1,
                         'chunk_id': BATCH.chunk_id, 'page': '2', 'start': 0, 'end': len(TEXT),
                         'quote': TEXT, 'quote_hash': hashlib.sha256(TEXT.encode()).hexdigest()}}


def test_model_cannot_self_approve_and_duplicates_do_not_expand_snapshot():
    calls = []
    def call(messages, key):
        calls.append(key)
        assert json.loads(messages[1]['content'])['chunk']['text'] == TEXT
        return json.dumps({'relations': [relation(), relation()]})
    first = extract_snapshot(IDENTITY, (BATCH,), call=call)
    second = extract_snapshot(IDENTITY, (BATCH,), call=call)
    assert first == second
    assert len(first.candidates) == 1
    assert first.candidates[0].review_status == 'pending_review'
    assert calls[0] == calls[1]
    changed = BATCH.model_copy(update={'text': TEXT + '。'})
    extract_snapshot(IDENTITY, (changed,), call=lambda messages, key: calls.append(key) or '{"relations":[]}')
    assert calls[-1] != calls[0]


def test_false_source_page_or_hash_rejected_without_accepting_other_chunk():
    rows = []
    for patch in ({'page': '3'}, {'document_version': 2}, {'quote': '并不存在的原文'},
                  {'chunk_id': 'knowledge:doc:1:1'}):
        row = relation()
        row['evidence'].update(patch)
        rows.append(row)
    snapshot = extract_snapshot(IDENTITY, (BATCH,), call=lambda *_: json.dumps({'relations': rows}))
    assert not snapshot.candidates
    assert snapshot.rejected_count == 4


def test_limits_checked_before_model_and_oversized_response_rejected():
    def forbidden(*args):
        raise AssertionError('must reject input before call')
    with pytest.raises(ValueError):
        extract_snapshot(IDENTITY, (BATCH, BATCH), call=forbidden)
    with pytest.raises(ValueError):
        extract_snapshot(IDENTITY, (BATCH,), call=forbidden, limits=ExtractionLimits(max_chunk_characters=1))
    with pytest.raises(ValueError):
        extract_snapshot(IDENTITY, (BATCH,), call=lambda *_: 'x'*20, limits=ExtractionLimits(max_response_bytes=10))


def test_server_aligns_unique_quote_and_computes_hash_without_model_crypto():
    row=relation()
    for key in ('start','end','quote_hash'): row['evidence'].pop(key)
    result=extract_snapshot(IDENTITY,(BATCH,),call=lambda *_:json.dumps({'relations':[row]}))
    assert result.candidates[0].evidence.start==0
    assert result.candidates[0].evidence.quote_hash==hashlib.sha256(TEXT.encode()).hexdigest()
    repeated=BATCH.model_copy(update={'text':TEXT+TEXT})
    result=extract_snapshot(IDENTITY,(repeated,),call=lambda *_:json.dumps({'relations':[row]}))
    assert result.rejected_count==1 and not result.candidates
