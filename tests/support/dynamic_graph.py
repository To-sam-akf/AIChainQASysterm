"""Shared deterministic graph constructors; no service calls."""
import hashlib
from types import SimpleNamespace
from aika.dynamic_graph_models import GraphTaskIdentity
from aika.dynamic_graph_projection import ProjectionEntity,ProjectionPayload,ProjectionRelation
TEXT='甲公司生产乙产品'
BATCH=SimpleNamespace(chunk_id='knowledge:doc:1:0')

def payload():
    return ProjectionPayload(namespace='test', identity=GraphTaskIdentity(
        document_id='doc', document_version=1, extractor_version='v1'), generation=1,
        entities=(ProjectionEntity(entity_id='a', name='甲', entity_type='Company'),
                  ProjectionEntity(entity_id='b', name='乙', entity_type='Product')),
        relations=(ProjectionRelation(assertion_id='r', subject_id='a', object_id='b',
                                     predicate='HAS_PRODUCT', polarity='supports', evidence_ids=('e',)),))


def relation():
    return {'subject': {'name': '甲公司', 'entity_type': 'Company'}, 'predicate': 'HAS_PRODUCT',
            'object': {'name': '乙产品', 'entity_type': 'Product'}, 'review_status': 'accepted',
            'evidence': {'document_id': 'doc', 'document_version': 1,
                         'chunk_id': BATCH.chunk_id, 'page': '2', 'start': 0, 'end': len(TEXT),
                         'quote': TEXT, 'quote_hash': hashlib.sha256(TEXT.encode()).hexdigest()}}
