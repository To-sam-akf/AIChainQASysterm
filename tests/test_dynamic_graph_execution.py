from unittest.mock import Mock

import pytest

from aika.dynamic_graph_execution import DynamicGraphExecutor
from aika.dynamic_graph_projection import ProjectionReceipt
from tests.support.dynamic_graph import payload


def test_lost_receipt_reuses_exact_outbox_without_model_or_new_generation():
    p = payload()
    store = Mock()
    store.resumable_outbox.return_value = {'payload': p.model_dump()}
    writer = Mock(namespace='test')
    writer.write.return_value = ProjectionReceipt.for_payload(p)
    executor = DynamicGraphExecutor(store, writer, load_batches=Mock(), budgeted_call=Mock())
    executor.run(p.identity.task_id)
    store.claim.assert_not_called()
    executor.budgeted_call.assert_not_called()
    writer.write.assert_called_once_with(p)
    store.confirm_projection.assert_called_once_with(p, writer.write.return_value)


def test_failed_delivery_never_confirms_head_and_records_safe_failure():
    p = payload()
    store, writer = Mock(), Mock(namespace='test')
    writer.write.side_effect = RuntimeError('credential secret')
    executor = DynamicGraphExecutor(store, writer, load_batches=Mock(), budgeted_call=Mock())
    with pytest.raises(RuntimeError):
        executor.deliver(p)
    store.confirm_projection.assert_not_called()
    store.fail_task.assert_called_once_with(p.identity.task_id, p.generation, 'writing',
                                           'graph_unavailable', retryable=True)


def test_stopped_executor_never_delivers_or_claims():
    store, writer = Mock(), Mock(namespace='test')
    def stopped(): raise RuntimeError('stopped')
    executor = DynamicGraphExecutor(store, writer, load_batches=Mock(), budgeted_call=Mock(), require_active=stopped)
    with pytest.raises(RuntimeError): executor.run('task')
    store.resumable_outbox.assert_not_called()
    store.claim.assert_not_called()
    writer.write.assert_not_called()


def test_complete_snapshot_retry_skips_model_and_prepares_projection_before_delivery():
    from aika.dynamic_graph_extraction import ExtractionSnapshot
    p = payload()
    store, writer = Mock(), Mock(namespace='test')
    store.resumable_outbox.return_value = None
    snapshot = ExtractionSnapshot(identity=p.identity, input_hash='frozen', candidates=(), rejected_count=0, chunk_count=1)
    store.claim.return_value = dict(document_id=p.identity.document_id,
        document_version=p.identity.document_version, extractor_version=p.identity.extractor_version,
        generation=p.generation, snapshot=snapshot.model_dump())
    store.build_projection.return_value = p
    writer.write.return_value = ProjectionReceipt.for_payload(p)
    executor = DynamicGraphExecutor(store, writer, load_batches=Mock(), budgeted_call=Mock())
    executor.run(p.identity.task_id)
    executor.load_batches.assert_not_called()
    executor.budgeted_call.assert_not_called()
    store.save_snapshot.assert_not_called()
    names = [call[0] for call in store.mock_calls]
    assert names.index('prepare_outbox') < names.index('begin_delivery') < names.index('confirm_projection')


def _snapshot_executor(auto_accept, predicates=None):
    from aika.dynamic_graph_extraction import ExtractionSnapshot
    p = payload()
    store, writer = Mock(), Mock(namespace='test')
    store.resumable_outbox.return_value = None
    snapshot = ExtractionSnapshot(identity=p.identity, input_hash='frozen', candidates=(), rejected_count=0, chunk_count=1)
    store.claim.return_value = dict(document_id=p.identity.document_id,
        document_version=p.identity.document_version, extractor_version=p.identity.extractor_version,
        generation=p.generation, snapshot=snapshot.model_dump())
    store.build_projection.return_value = p
    writer.write.return_value = ProjectionReceipt.for_payload(p)
    executor = DynamicGraphExecutor(store, writer, load_batches=Mock(), budgeted_call=Mock(),
                                    auto_accept=auto_accept, auto_accept_predicates=predicates)
    return executor, store, p


def test_auto_accept_is_requested_in_the_persist_transaction_when_enabled():
    executor, store, p = _snapshot_executor(True)
    executor.run(p.identity.task_id)
    store.persist_candidates.assert_called_once_with(p.identity.task_id, p.generation,
        auto_accept=True, auto_accept_predicates=None)
    names = [call[0] for call in store.mock_calls]
    assert names.index('persist_candidates') < names.index('build_projection')


def test_auto_accept_is_disabled_by_default():
    executor, store, p = _snapshot_executor(False)
    executor.run(p.identity.task_id)
    store.persist_candidates.assert_called_once_with(p.identity.task_id, p.generation,
        auto_accept=False, auto_accept_predicates=None)


def test_auto_accept_predicate_whitelist_travels_with_the_policy():
    executor, store, p = _snapshot_executor(True, predicates=('HAS_PRODUCT',))
    executor.run(p.identity.task_id)
    store.persist_candidates.assert_called_once_with(p.identity.task_id, p.generation,
        auto_accept=True, auto_accept_predicates=('HAS_PRODUCT',))
