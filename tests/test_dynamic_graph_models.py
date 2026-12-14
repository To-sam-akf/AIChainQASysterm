import hashlib

import pytest
from pydantic import ValidationError

from aika.dynamic_graph_models import EntityCandidate, EvidenceSpan, GraphTaskIdentity, RelationCandidate


def span():
    quote = '甲公司生产乙产品'
    return EvidenceSpan(document_id='doc', document_version=1, chunk_id='knowledge:doc:1:0',
                        start=0, end=len(quote), quote=quote, quote_hash=hashlib.sha256(quote.encode()).hexdigest())


def test_source_binding_rejects_wrong_version_chunk_and_fabricated_quote():
    identity = GraphTaskIdentity(document_id='doc', document_version=1, extractor_version='v1')
    evidence = span()
    evidence.verify(evidence.quote, identity)
    for update in ({'document_version': 2}, {'chunk_id': 'knowledge:other:1:0'},
                   {'quote_hash': 'bad'}, {'end': 999}, {'start': 1}):
        with pytest.raises(ValueError):
            evidence.model_copy(update=update).verify(evidence.quote, identity)


def test_relation_direction_and_conflicts_have_independent_identity():
    company = EntityCandidate(name='甲公司', entity_type='Company')
    product = EntityCandidate(name='乙产品', entity_type='Product')
    relation = RelationCandidate(subject=company, predicate='HAS_PRODUCT', object=product, evidence=span())
    assert relation.review_status == 'pending_review'
    assert relation.assertion_id('a','b') != relation.model_copy(update={'polarity':'denies'}).assertion_id('a','b')
    with pytest.raises(ValidationError):
        RelationCandidate(subject=product, predicate='HAS_PRODUCT', object=company, evidence=span())


def test_task_key_changes_with_extractor_and_document_version():
    identity = GraphTaskIdentity(document_id='doc', document_version=1, extractor_version='v1')
    assert identity.task_id == identity.model_copy().task_id
    assert identity.task_id != identity.model_copy(update={'extractor_version':'v2'}).task_id
    assert identity.task_id != identity.model_copy(update={'document_version':2}).task_id


def test_relation_dates_reject_ambiguous_or_reversed_intervals():
    from tests.support.dynamic_graph import relation
    for values in ({'valid_from':'2024年'}, {'valid_from':'2025-01-01','valid_to':'2024-01-01'}):
        with pytest.raises(ValidationError):
            RelationCandidate.model_validate(dict(relation(),**values))


def test_dynamic_business_types_are_explicit_and_preserve_direction():
    from tests.support.dynamic_graph import relation
    from aika.dynamic_graph_models import DYNAMIC_RELATION_SIGNATURES
    for predicate,subject_type,object_type in (
        ('SUPPLIES','Company','Company'),('PUBLISHES','Institution','Standard'),
        ('LEADS','Person','Institution'),('HAS_METRIC','Institution','Metric')):
        row=relation()
        row.update(predicate=predicate,subject={'name':'甲','entity_type':subject_type},object={'name':'乙','entity_type':object_type})
        assert RelationCandidate.model_validate(row).predicate==predicate
    schema=RelationCandidate.model_json_schema()
    assert set(schema['properties']['predicate']['enum'])==set(DYNAMIC_RELATION_SIGNATURES)
    assert 'Person' in schema['$defs']['EntityCandidate']['properties']['entity_type']['enum']
    row=relation();row.update(predicate='LEADS',subject={'name':'甲','entity_type':'Institution'},object={'name':'乙','entity_type':'Person'})
    with pytest.raises(ValidationError):RelationCandidate.model_validate(row)
