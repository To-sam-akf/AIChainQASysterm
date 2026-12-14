import pytest
from pydantic import ValidationError

from aika.dynamic_graph_models import GraphTaskIdentity
from aika.dynamic_graph_projection import (
    Neo4jDynamicWriter, ProjectionEntity, ProjectionPayload, ProjectionReceipt, ProjectionRelation,
)


def payload():
    return ProjectionPayload(namespace='test', identity=GraphTaskIdentity(
        document_id='doc', document_version=1, extractor_version='v1'), generation=1,
        entities=(ProjectionEntity(entity_id='a', name='甲', entity_type='Company'),
                  ProjectionEntity(entity_id='b', name='乙', entity_type='Product')),
        relations=(ProjectionRelation(assertion_id='r', subject_id='a', object_id='b',
                                     predicate='HAS_PRODUCT', polarity='supports', evidence_ids=('e',)),))


def test_receipt_binds_exact_payload_and_counts():
    p = payload()
    receipt = ProjectionReceipt.for_payload(p)
    receipt.verify(p)
    for changed in (p.model_copy(update={'generation': 2}), p.model_copy(update={'namespace': 'other'})):
        with pytest.raises(ValueError):
            receipt.verify(changed)
    with pytest.raises(ValueError):
        receipt.model_copy(update={'relation_count': 0}).verify(p)


def test_dangling_entities_and_duplicate_assertions_rejected():
    p = payload().model_dump()
    p['relations'][0]['object_id'] = 'unknown'
    with pytest.raises(ValidationError):
        ProjectionPayload.model_validate(p)
    p = payload().model_dump()
    p['relations'] += p['relations']
    with pytest.raises(ValidationError):
        ProjectionPayload.model_validate(p)


class Result:
    def __init__(self, marker=None): self.marker = marker
    def single(self): return self.marker
    def consume(self): pass


class Transaction:
    def __init__(self, marker): self.marker, self.calls = marker, []
    def run(self, query, **params):
        self.calls.append((query, params))
        return Result(self.marker)


def test_confirmed_delivery_does_not_repeat_writes_and_conflicting_hash_refused():
    p = payload()
    tx = Transaction({'payload_hash': p.payload_hash, 'complete': True})
    assert Neo4jDynamicWriter._write_transaction(tx, p) == ProjectionReceipt.for_payload(p)
    assert len(tx.calls) == 1
    tx = Transaction({'payload_hash': 'other', 'complete': True})
    with pytest.raises(ValueError):
        Neo4jDynamicWriter._write_transaction(tx, p)
    assert len(tx.calls) == 1


def test_new_projection_parameterized_and_cannot_write_other_namespace():
    p = payload()
    tx = Transaction({'payload_hash': p.payload_hash, 'complete': False})
    Neo4jDynamicWriter._write_transaction(tx, p).verify(p)
    assert len(tx.calls) == 4
    assert tx.calls[-1][1]['relations'] == 1
    writer = Neo4jDynamicWriter(None, database='isolated', namespace='different')
    with pytest.raises(ValueError): writer.write(p)
    writer = Neo4jDynamicWriter(None, database='isolated', namespace='test', max_records=1)
    with pytest.raises(ValueError): writer.write(p)


def test_writer_refuses_missing_unique_constraints_before_projection():
    from unittest.mock import MagicMock
    p = payload()
    driver = MagicMock()
    session = driver.session.return_value.__enter__.return_value
    session.run.return_value = []
    writer = Neo4jDynamicWriter(driver, database='test', namespace='test')
    with pytest.raises(ValueError, match='unique constraints'):
        writer.write(p)
    session.execute_write.assert_not_called()


def test_batches_share_one_commit_marker_and_receipt_is_last():
    p=payload()
    tx=Transaction({'payload_hash':p.payload_hash,'complete':False})
    receipt=Neo4jDynamicWriter._write_transaction(tx,p,batch_size=1)
    receipt.verify(p)
    # One marker, two entity batches, one relationship batch, final receipt.
    assert len(tx.calls)==5
    assert all(len(params['rows'])<=1 for _,params in tx.calls if 'rows' in params)
    assert 'p.complete=true' in tx.calls[-1][0]
