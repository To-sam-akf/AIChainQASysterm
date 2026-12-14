from unittest.mock import MagicMock

from aika.dynamic_graph_view import (dynamic_view_enabled, graph_with_dynamic_view,
                                     load_dynamic_view, merge_graph_view)
from aika.frontend_data import LocalKnowledgeGraph


def connection_row():
    quote = '甲公司生产冷板。'
    return dict(assertion_id='a1', predicate='HAS_PRODUCT', polarity='supports',
                valid_from=None, valid_to=None, disclosed_at=None,
                subject_id='e1', subject_name='甲公司', subject_type='Company',
                object_id='e2', object_name='冷板', object_type='Product',
                evidence_id='ev1', document_id='doc1', document_version=1,
                chunk_id='knowledge:doc1:1:0', page='1', span_start=0, span_end=len(quote),
                chunk_text=quote, document_title='公告')


def fake_store(rows):
    store = MagicMock()
    connection = store.pool.connection.return_value.__enter__.return_value
    connection.execute.return_value.fetchall.return_value = rows
    return store, connection


def base_graph():
    return LocalKnowledgeGraph(
        [dict(entity_id='c1', type='Company', name='甲公司', normalized_name='甲公司',
              properties='{}', source_report_ids='[]', review_status='accepted',
              is_core_company='true')],
        [dict(relation_id='r1', head_type='Company', head_name='甲公司', relation='HAS_PRODUCT',
              tail_type='Product', tail_name='冷板', evidence='curated quote',
              source_report_id='report', source_title='研报', page='2', section='',
              source_tier='primary', confidence='1.0', review_status='accepted')])


def test_view_projects_accepted_supports_relation_with_exact_quote(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_GRAPH_ENABLED', 'true')
    store, connection = fake_store([connection_row()])
    view = load_dynamic_view(store)
    assert view['state'] == {'enabled': True, 'state': 'available', 'entities': 2, 'relations': 1}
    relation = view['relations'][0]
    assert relation['origin'] == 'dynamic'
    assert (relation['head_name'], relation['relation'], relation['tail_name']) == ('甲公司', 'HAS_PRODUCT', '冷板')
    assert relation['evidence'] == '甲公司生产冷板。'
    assert relation['source_report_id'] == 'doc1' and relation['source_title'] == '公告'
    assert {row['type'] for row in view['entities']} == {'Company', 'Product'}
    sql = connection.execute.call_args_list[-1].args[0]
    assert "b.status='confirmed'" in sql and "a.polarity='supports'" in sql
    assert "d.deleted_at IS NULL" in sql and "e.review_status='accepted'" in sql


def test_missing_quote_or_database_degrades_without_hiding_curated(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_GRAPH_ENABLED', 'true')
    row = dict(connection_row(), chunk_text='')
    store, _ = fake_store([row])
    assert load_dynamic_view(store)['relations'] == []
    broken = MagicMock()
    broken.pool.connection.side_effect = RuntimeError('db down with secret')
    view = load_dynamic_view(broken)
    assert view['state']['state'] == 'unavailable' and view['relations'] == []
    merged = graph_with_dynamic_view(base_graph(), broken)
    assert len(merged.relations) == 1 and merged.dynamic_state['state'] == 'unavailable'


def test_merge_deduplicates_curated_relation_and_keeps_dynamic_origin(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_GRAPH_ENABLED', 'true')
    store, _ = fake_store([connection_row()])
    merged = graph_with_dynamic_view(base_graph(), store)
    # Same semantic relation already exists in curated CSV; keep one edge.
    assert len(merged.relations) == 1
    assert merged.dynamic_state['state'] == 'available'
    # A new dynamic relation would be appended, but this fixture only has one.
    view = load_dynamic_view(store)
    relation = dict(view['relations'][0], tail_name='冷却液', relation='USES_TECHNOLOGY')
    merged = merge_graph_view(base_graph(), {'entities': view['entities'], 'relations': [relation],
                                             'state': view['state']})
    assert len(merged.relations) == 2
    assert merged.relations[-1]['origin'] == 'dynamic'


def test_view_switch_defaults_to_graph_service_switch(monkeypatch):
    monkeypatch.delenv('KNOWLEDGE_GRAPH_VIEW_ENABLED', raising=False)
    monkeypatch.setenv('KNOWLEDGE_GRAPH_ENABLED', 'true')
    assert dynamic_view_enabled() is True
    monkeypatch.setenv('KNOWLEDGE_GRAPH_VIEW_ENABLED', 'false')
    assert dynamic_view_enabled() is False
    monkeypatch.delenv('KNOWLEDGE_GRAPH_ENABLED', raising=False)
    monkeypatch.delenv('KNOWLEDGE_GRAPH_VIEW_ENABLED', raising=False)
    merged = graph_with_dynamic_view(base_graph(), None)
    assert merged.dynamic_state['state'] == 'disabled' and len(merged.relations) == 1
