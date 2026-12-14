from unittest.mock import MagicMock

from aika.dynamic_graph_projection import ProjectionReceipt
from aika.dynamic_graph_store import DynamicGraphStore
from tests.support.dynamic_graph import payload


def test_unreviewed_replacement_does_not_switch_head_or_revoke_old_evidence():
    pool = MagicMock()
    store = DynamicGraphStore(pool)
    store._lock_source = MagicMock(return_value={'status':'writing'})
    p = payload().model_copy(update={'relations':(), 'entities':()})
    c = pool.connection.return_value.__enter__.return_value
    # select immutable outbox, update receipt, select pending, mark partial
    selected = MagicMock()
    selected.fetchone.return_value={'payload_hash':p.payload_hash,'status':'pending'}
    pending = MagicMock()
    pending.fetchone.return_value={'exists':1}
    c.execute.side_effect=[selected,MagicMock(),pending,MagicMock()]
    store.confirm_projection(p, ProjectionReceipt.for_payload(p))
    sql = '\n'.join(call.args[0] for call in c.execute.call_args_list)
    assert "status='partial'" in sql
    assert 'UPDATE knowledge_graph_heads' not in sql
    assert 'SET revoked=true' not in sql


def test_gc_rechecks_current_head_before_remote_deletion():
    pool=MagicMock()
    store=DynamicGraphStore(pool)
    writer=MagicMock(namespace='test')
    c=pool.connection.return_value.__enter__.return_value
    selected=MagicMock()
    selected.fetchall.return_value=[{'outbox_id':'old','document_id':'doc'}]
    changed=MagicMock()
    changed.fetchone.return_value=None
    c.execute.side_effect=[selected,MagicMock(),changed]
    assert store.collect_obsolete(writer)==[]
    writer.collect_projection.assert_not_called()


def test_gc_rejects_other_namespace_and_preserves_postgres_receipt_on_remote_failure():
    import pytest
    pool=MagicMock()
    store=DynamicGraphStore(pool)
    writer=MagicMock(namespace='test')
    c=pool.connection.return_value.__enter__.return_value
    selected=MagicMock()
    selected.fetchall.return_value=[{'outbox_id':'old','document_id':'doc'}]
    row=MagicMock()
    row.fetchone.return_value={'outbox_id':'old','payload':{'namespace':'other'}}
    c.execute.side_effect=[selected,MagicMock(),row]
    assert store.collect_obsolete(writer)==[]
    writer.collect_projection.assert_not_called()
    row.fetchone.return_value['payload']['namespace']='test'
    c.execute.side_effect=[selected,MagicMock(),row]
    writer.collect_projection.side_effect=TimeoutError()
    with pytest.raises(TimeoutError): store.collect_obsolete(writer)
    assert not any('collected_at=now()' in call.args[0] for call in c.execute.call_args_list)
