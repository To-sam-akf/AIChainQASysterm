import hashlib
from unittest.mock import MagicMock

import pytest

from aika.dynamic_graph_query import DynamicGraphQuery
from aika.retrieval_errors import RetrievalFailure


def query():
    store,driver=MagicMock(),MagicMock()
    return DynamicGraphQuery(store,driver,database='test',namespace='test'),store,driver


def test_empty_graph_does_not_issue_remote_write_or_query():
    reader,store,driver=query()
    store.pool.connection.return_value.__enter__.return_value.execute.return_value.fetchall.return_value=[]
    assert reader.search(['甲']) == []
    driver.session.assert_not_called()


def test_fault_is_not_empty_and_does_not_leak_driver_message():
    reader,store,_=query()
    store.pool.connection.side_effect=RuntimeError('secret password')
    with pytest.raises(RetrievalFailure) as exc:
        reader.search(['甲'])
    assert exc.value.reason_code=='service_unavailable'
    assert 'secret' not in str(exc.value)


def test_hydration_rechecks_source_and_verifies_quote_hash():
    reader,store,_=query()
    connection=store.pool.connection.return_value.__enter__.return_value
    connection.execute.return_value.fetchall.return_value=[dict(text='关系证据',span_start=0,span_end=4,
        evidence_id='e',source_id='dg_test',payload_hash='hash',payload={'relations':[{'assertion_id':'a','evidence_ids':['e']}]},
        quote_hash=hashlib.sha256('关系证据'.encode()).hexdigest(),chunk_id='knowledge:d:1:0')]
    result=reader._hydrate('a','commit',names=['甲'],company='')
    assert result[0]['ref_id']=='knowledge:d:1:0'
    sql=connection.execute.call_args.args[0]
    assert "d.deleted_at IS NULL" in sql and "e.review_status='accepted'" in sql
    connection.execute.return_value.fetchall.return_value[0]['quote_hash']='bad'
    with pytest.raises(ValueError): reader._hydrate('a','commit',names=['甲'],company='')


def test_traversal_is_bounded_and_does_not_expand_unknown_or_denied_edges():
    reader,_,_=query()
    from unittest.mock import Mock
    def edge(identifier,subject,obj,polarity='supports',disclosed='2024-01-01'):
        return dict(assertion_id=identifier,evidence_id=identifier,document_id='doc',document_version=1,
            subject=subject,object=obj,predicate='HAS_PRODUCT',polarity=polarity,disclosed_at=disclosed)
    reader._search=Mock(side_effect=[
        [edge('a','甲','乙'),edge('denied','甲','丙','denies'),edge('unknown','甲','丁',disclosed=None)],
        [edge('b','乙','戊')],
    ])
    results=reader.search(['甲'],max_hops=2,as_of='2024-12-31')
    assert [row['assertion_id'] for row in results]==['a','denied','b']
    assert reader._search.call_args_list[1].args[0]==['乙']
    assert results[-1]['hop']==2
    with pytest.raises(ValueError): reader.search(['甲'],max_hops=4)


def test_lazy_dynamic_failure_is_explicit_without_leaking_service_details(monkeypatch):
    from aika.dynamic_graph_query import LazyDynamicGraphQuery
    def unavailable(*args): raise RuntimeError('secret endpoint detail')
    monkeypatch.setattr('aika.dynamic_graph_query.build_query_service',unavailable)
    reader=LazyDynamicGraphQuery(None,{})
    with pytest.raises(RetrievalFailure) as failure:reader.search(['甲'])
    assert failure.value.reason_code=='service_unavailable'
    assert 'secret' not in str(failure.value)
    reader.close()
