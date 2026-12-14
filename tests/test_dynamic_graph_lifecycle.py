from unittest.mock import Mock

from aika.dynamic_graph_lifecycle import revoke_graph_source


def test_unmigrated_source_deletion_does_not_touch_graph_tables():
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'graph_table':None}
    revoke_graph_source(connection, 'doc')
    assert connection.execute.call_count == 1


def test_deletion_revokes_before_clearing_extraction_and_retained_source():
    connection = Mock()
    connection.execute.return_value.fetchone.return_value = {'graph_table':'knowledge_graph_tasks'}
    revoke_graph_source(connection, 'doc')
    calls = connection.execute.call_args_list
    assert 'revoked=true' in calls[1].args[0]
    assert 'snapshot=NULL' in calls[4].args[0]
    assert 'response_text=NULL' in calls[5].args[0]
    assert 'DELETE FROM knowledge_graph_source_chunks' in calls[6].args[0]
    assert all(call.args[1] == ('doc',) for call in calls[1:])


def test_graph_status_failure_does_not_hide_text_documents():
    from aika.knowledge_base import KnowledgeBase
    from unittest.mock import MagicMock
    store=MagicMock()
    store.pool.connection.return_value.__enter__.return_value.execute.return_value.fetchall.return_value=[dict(document_id='doc',status='ready')]
    graph=MagicMock()
    graph.store.document_states.side_effect=RuntimeError('unavailable')
    documents=KnowledgeBase(store,graph_service=graph).list()
    assert documents[0]['status']=='ready'
    assert documents[0]['graph_service_state']=='unavailable'
