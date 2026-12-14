import hashlib
from unittest.mock import MagicMock

from aika.dynamic_graph_sources import graph_source_status, source_identity
from aika.research_runtime import source_dependencies


def test_graph_dependency_does_not_depend_on_text_active_version():
    identity=source_identity('task','assertion','evidence')
    dependency=dict(source_id=identity,version='a'*64,content_hash='b'*64)
    refs=source_dependencies(dict(document_id='1'*32,version='1',chunk_id='knowledge:'+('1'*32)+':1:0',
                                  graph_source_dependency=dependency))
    assert len(refs)==1 and refs[0].source_id==identity


def test_live_graph_reference_rejects_revoked_or_not_yet_committed_evidence():
    store=MagicMock()
    quote='原文证据'
    row=dict(subject_status='resolved',object_status='resolved',deleted_at=None,revoked=False,head_revoked=False,review_status='accepted',
        assertion_review='accepted',active_task_id='t',task_id='t',outbox_status='confirmed',payload_hash='h',
        payload={'relations':[{'assertion_id':'a','evidence_ids':['e1']}]},assertion_id='a',evidence_id='e1',
        text=quote,span_start=0,span_end=len(quote),quote_hash=hashlib.sha256(quote.encode()).hexdigest())
    store.pool.connection.return_value.__enter__.return_value.execute.return_value.fetchone.return_value=row
    source=dict(source_id=source_identity('t','a','e1'),version='h',content_hash=row['quote_hash'])
    assert graph_source_status(store,source)=='valid'
    row['review_status']='pending_review'
    assert graph_source_status(store,source)=='stale'
    row['review_status']='accepted';row['evidence_id']='e2'
    assert graph_source_status(store,source)=='stale'
    row['deleted_at']='now'
    assert graph_source_status(store,source)=='deleted'


def test_graph_evidence_uid_and_record_preserve_independent_relationship_sources():
    from aika.research_context import evidence_uid,evidence_record
    base=dict(kind='graph',document_id='1'*32,version='1',chunk_id='knowledge:'+('1'*32)+':1:0',evidence='同一原文支持两条关系')
    first=dict(base,graph_source_dependency=dict(source_id='dg_'+('a'*64),version='b'*64,content_hash='c'*64))
    second=dict(base,graph_source_dependency=dict(source_id='dg_'+('d'*64),version='b'*64,content_hash='c'*64))
    assert evidence_uid(first)!=evidence_uid(second)
    assert evidence_record(first,original_object='e'*64)['graph_source_dependency']==first['graph_source_dependency']


def test_inherited_bare_graph_dependencies_survive_summary_collection():
    dependency=dict(source_id='dg_'+('a'*64),version='b'*64,content_hash='c'*64)
    result=source_dependencies({'source_dependencies':[dependency]})
    assert len(result)==1 and result[0].source_id==dependency['source_id']
