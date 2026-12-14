"""Real graph SQL integration in a dedicated local database and temporary schema.

Bootstrap intentionally omits BM25/vector extensions: these tests prove graph
SQL and transaction behavior, not the complete production retrieval migration.
"""
from pathlib import Path
from uuid import uuid4
import hashlib

import pytest

from tests.support.dynamic_graph_postgres import graph_db, seed, snapshot, publish_graph

pytestmark=pytest.mark.integration








def test_real_postgres_prepare_review_and_confirm(graph_db):
    from aika.dynamic_graph_projection import ProjectionReceipt
    identity,chunk,quote=seed(graph_db)
    first=graph_db.enqueue(identity)
    assert graph_db.enqueue(identity)['task_id']==first['task_id']
    task=graph_db.claim(identity.task_id)
    graph_db.save_snapshot(snapshot(identity,chunk,quote),task['generation'])
    counts=graph_db.persist_candidates(identity.task_id,task['generation'])
    assert counts['evidence']==1
    payload=graph_db.build_projection(identity.task_id,task['generation'],'isolated')
    assert not payload.relations
    graph_db.prepare_outbox(payload)
    graph_db.confirm_projection(payload,ProjectionReceipt.for_payload(payload))
    assert graph_db.get_task(identity.task_id)['status']=='partial'
    evidence=graph_db.list_candidates(identity.task_id)[0]
    graph_db.review_evidence(identity.task_id,evidence['evidence_id'],evidence['assertion_id'],
        expected_status='pending_review',status='accepted',actor='test',reason='synthetic original checked')
    task=graph_db.claim(identity.task_id)
    graph_db.persist_candidates(identity.task_id,task['generation'])
    payload=graph_db.build_projection(identity.task_id,task['generation'],'isolated')
    assert len(payload.relations)==1
    graph_db.prepare_outbox(payload)
    graph_db.confirm_projection(payload,ProjectionReceipt.for_payload(payload))
    assert graph_db.get_task(identity.task_id)['status']=='ready'


def test_real_postgres_unknown_budget_does_not_repeat_physical_request(graph_db):
    from aika.dynamic_graph_budget import GraphBudgetedCall,GraphCallLimits,GraphBudgetBlocked
    identity,_,_=seed(graph_db)
    graph_db.enqueue(identity);task=graph_db.claim(identity.task_id)
    physical=[]
    def provider(*args):
        physical.append(1)
        raise TimeoutError()
    call=GraphBudgetedCall(graph_db,identity.task_id,task['generation'],GraphCallLimits(
        model_identity='fake',max_calls=1,max_input_characters=1000,max_output_tokens=100),provider)
    key=identity.task_id+':chunk'
    with pytest.raises(TimeoutError):call([],key)
    with pytest.raises(GraphBudgetBlocked):call([],key)
    assert physical==[1]


def test_real_postgres_deletion_rejects_late_generation(graph_db):
    from aika.dynamic_graph_store import GraphTaskConflict
    from aika.dynamic_graph_lifecycle import revoke_graph_source
    identity,chunk,quote=seed(graph_db)
    graph_db.enqueue(identity);task=graph_db.claim(identity.task_id)
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_documents SET deleted_at=now(),status='deleted' WHERE document_id=%s",(identity.document_id,))
        revoke_graph_source(c,identity.document_id)
    with pytest.raises(GraphTaskConflict):
        graph_db.save_snapshot(snapshot(identity,chunk,quote),task['generation'])




def test_real_postgres_query_source_review_and_multisource_deletion(graph_db):
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_sources import graph_source_status
    from aika.dynamic_graph_lifecycle import revoke_graph_source
    first,p1,_=publish_graph(graph_db)
    second,p2,_=publish_graph(graph_db,document_id='2'*32)
    assert p1.relations[0].assertion_id==p2.relations[0].assertion_id
    reader=DynamicGraphQuery(graph_db,None,database='test',namespace='isolated')
    rows=reader._hydrate(p1.relations[0].assertion_id,p1.outbox_id,names=['甲公司'],company='')
    source=rows[0]['graph_source_dependency']
    assert graph_source_status(graph_db,source)=='valid'
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_documents SET deleted_at=now(),status='deleted' WHERE document_id=%s",(first.document_id,))
        revoke_graph_source(c,first.document_id)
    assert graph_source_status(graph_db,source)=='deleted'
    rows=reader._hydrate(p2.relations[0].assertion_id,p2.outbox_id,names=['甲公司'],company='')
    assert len(rows)==1 and rows[0]['document_id']==second.document_id
    evidence=graph_db.list_candidates(second.task_id)[0]
    graph_db.review_evidence(second.task_id,evidence['evidence_id'],evidence['assertion_id'],
        expected_status='accepted',status='pending_review',actor='test',reason='withdraw approval')
    assert graph_source_status(graph_db,rows[0]['graph_source_dependency'])=='stale'


def test_real_postgres_unreviewed_new_version_keeps_old_active_graph(graph_db):
    from aika.dynamic_graph_sources import graph_source_status
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_projection import ProjectionReceipt
    first,payload,_=publish_graph(graph_db)
    reader=DynamicGraphQuery(graph_db,None,database='test',namespace='isolated')
    before=reader._hydrate(payload.relations[0].assertion_id,payload.outbox_id,names=['甲公司'],company='')[0]
    newer,chunk,quote=seed(graph_db,version=2)
    graph_db.enqueue(newer);task=graph_db.claim(newer.task_id)
    graph_db.save_snapshot(snapshot(newer,chunk,quote),task['generation'])
    graph_db.persist_candidates(newer.task_id,task['generation'])
    pending=graph_db.build_projection(newer.task_id,task['generation'],'isolated')
    assert not pending.relations
    graph_db.prepare_outbox(pending);graph_db.confirm_projection(pending,ProjectionReceipt.for_payload(pending))
    assert graph_source_status(graph_db,before['graph_source_dependency'])=='valid'
    assert graph_db.get_task(newer.task_id)['status']=='partial'


def test_real_postgres_merge_cannot_be_undone_by_review_and_explicit_rollback_preserves_history(graph_db):
    from aika.dynamic_graph_merges import EntityMerges
    from aika.dynamic_graph_sources import graph_source_status
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_store import GraphTaskConflict
    identity,payload,evidence=publish_graph(graph_db)
    source=payload.relations[0].subject_id
    target='trusted-target-company'
    with graph_db.pool.connection() as c:
        c.execute('''INSERT INTO knowledge_graph_entities
            (entity_id,entity_type,canonical_name,normalized_name,resolution_status)
            VALUES (%s,'Company','甲法人主体','甲法人主体','resolved')''',(target,))
        before=c.execute('SELECT count(*) AS n FROM knowledge_graph_assertions').fetchone()['n']
    reader=DynamicGraphQuery(graph_db,None,database='test',namespace='isolated')
    dependency=reader._hydrate(payload.relations[0].assertion_id,payload.outbox_id,names=['甲公司'],company='')[0]['graph_source_dependency']
    merge=EntityMerges(graph_db.pool).merge(source,target,source_revision=0,target_revision=0,actor='test',reason='same legal entity confirmed')
    assert graph_source_status(graph_db,dependency)=='stale'
    with pytest.raises(GraphTaskConflict,match='merged entity'):
        graph_db.review_evidence(identity.task_id,evidence['evidence_id'],evidence['assertion_id'],
            expected_status='accepted',status='accepted',actor='test',reason='must not resurrect merged entity')
    EntityMerges(graph_db.pool).revert(merge['merge_id'],actor='test',reason='undo equivalence correction')
    with graph_db.pool.connection() as c:
        assert c.execute('SELECT count(*) AS n FROM knowledge_graph_assertions').fetchone()['n']==before
        row=c.execute('SELECT resolution_status,catalog_revision FROM knowledge_graph_entities WHERE entity_id=%s',(source,)).fetchone()
        assert row['resolution_status']=='resolved' and row['catalog_revision']==2
    assert graph_source_status(graph_db,dependency)=='valid'


@pytest.mark.parametrize('failed_delivery',[False,True])
def test_real_postgres_merge_refuses_projection_in_flight(graph_db,failed_delivery):
    from aika.dynamic_graph_merges import EntityMerges
    from aika.dynamic_graph_store import GraphTaskConflict
    identity,payload,_=publish_graph(graph_db)
    source=payload.relations[0].subject_id
    target='merge-target'
    with graph_db.pool.connection() as c:
        c.execute("INSERT INTO knowledge_graph_entities(entity_id,entity_type,canonical_name,normalized_name,resolution_status) VALUES (%s,'Company','甲法人','甲法人','resolved')",(target,))
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=graph_db.claim(identity.task_id)
    graph_db.persist_candidates(identity.task_id,task['generation'])
    prepared=graph_db.build_projection(identity.task_id,task['generation'],'isolated')
    graph_db.prepare_outbox(prepared)
    if failed_delivery:
        graph_db.fail_task(identity.task_id,task['generation'],'writing','graph_unavailable',retryable=True)
    with pytest.raises(GraphTaskConflict,match='in flight'):
        EntityMerges(graph_db.pool).merge(source,target,source_revision=0,target_revision=0,actor='test',reason='must wait for projection')
    with graph_db.pool.connection() as c:
        assert c.execute('SELECT resolution_status FROM knowledge_graph_entities WHERE entity_id=%s',(source,)).fetchone()['resolution_status']=='resolved'
        assert c.execute('SELECT count(*) AS n FROM knowledge_graph_entity_merges').fetchone()['n']==0


def test_real_postgres_probe_uses_durable_snapshot_without_reading_gold(graph_db):
    import json
    from aika.dynamic_graph_probe import probe_sample
    from aika.dynamic_graph_budget import GraphCallLimits
    doc='9'*32;quote='甲公司生产冷板。'
    sample=dict(sample_id='probe',document_id=doc,version=1,chunks=[dict(chunk_id=f'knowledge:{doc}:1:0',page='',text=quote)])
    calls=[]
    def provider(messages,limit):
        value=json.loads(messages[1]['content'])
        assert 'gold' not in value and set(value)=={'identity','chunk','relation_schema'}
        calls.append(1)
        return json.dumps({'relations':[dict(subject={'name':'甲公司','entity_type':'Company'},predicate='HAS_PRODUCT',
            object={'name':'冷板','entity_type':'Product'},evidence=dict(document_id=doc,document_version=1,
            chunk_id=f'knowledge:{doc}:1:0',page='',quote=quote))]}),None
    limits=GraphCallLimits(model_identity='probe-test',max_calls=1,max_input_characters=200000,max_output_tokens=1000,context_window=65536)
    first=probe_sample(graph_db,sample,provider=provider,limits=limits)
    second=probe_sample(graph_db,sample,provider=provider,limits=limits)
    assert calls==[1]
    assert first['snapshot']==second['snapshot']
    assert first['physical_calls']==1 and first['total_tokens'] is None


@pytest.mark.parametrize('provider_failed',[False,True])
def test_real_postgres_superseded_worker_is_cancelled_without_overwriting_new_source(graph_db,provider_failed):
    import json
    from aika.dynamic_graph_execution import DynamicGraphExecutor
    from aika.dynamic_graph_store import GraphTaskConflict
    from types import SimpleNamespace
    identity,chunk,quote=seed(graph_db)
    graph_db.enqueue(identity)
    def call(messages,key):
        seed(graph_db,version=2)
        if provider_failed:raise TimeoutError('old request failed after version changed')
        return json.dumps({'relations':[]})
    runner=DynamicGraphExecutor(graph_db,SimpleNamespace(namespace='isolated'),
        load_batches=lambda _:[dict(chunk_id=chunk,page='',text=quote)],budgeted_call=call)
    with pytest.raises(TimeoutError if provider_failed else GraphTaskConflict):runner.run(identity.task_id)
    task=graph_db.get_task(identity.task_id)
    assert task['status']=='cancelled' and task['error_code']=='source_superseded'
    with graph_db.pool.connection() as c:
        assert c.execute('SELECT active_version FROM knowledge_documents WHERE document_id=%s',(identity.document_id,)).fetchone()['active_version']==2
    assert not graph_db.mark_superseded(identity.task_id,task['generation']+1)


def test_real_postgres_rollback_preserves_text_rag_and_can_reapply(destructive_postgres_url):
    """Operational rollback removes only additive graph objects; text data survives."""
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    from aika.dynamic_graph_lifecycle import revoke_graph_source
    root=Path(__file__).resolve().parents[1]
    schema='dg_rollback_'+uuid4().hex
    with psycopg.connect(destructive_postgres_url,autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    try:
        with psycopg.connect(destructive_postgres_url,autocommit=True,row_factory=dict_row,
                             options=f'-csearch_path={schema}') as c:
            c.execute((root/'db/migrations/002_dynamic_knowledge.sql').read_text())
            c.execute('''CREATE TABLE rag_chunks(chunk_id text PRIMARY KEY,report_id text NOT NULL,
                kind text NOT NULL,page text NOT NULL DEFAULT '',text text NOT NULL)''')
            c.execute("""INSERT INTO knowledge_documents(document_id,title,source_type,active_version,status)
                VALUES ('rollback-doc','回滚测试','text',1,'ready')""")
            c.execute("INSERT INTO knowledge_versions(document_id,version,raw_text) VALUES ('rollback-doc',1,'甲公司生产冷板。')")
            c.execute("""INSERT INTO rag_chunks(chunk_id,report_id,kind,text)
                VALUES ('knowledge:rollback-doc:1:0','rollback-doc','user_knowledge','甲公司生产冷板。')""")
            c.execute((root/'db/migrations/003_dynamic_graph.sql').read_text())
            c.execute("""INSERT INTO knowledge_graph_tasks(task_id,document_id,document_version,extractor_version)
                VALUES ('task-rollback','rollback-doc',1,'v1')""")
            c.execute((root/'db/rollback/003_dynamic_graph_rollback.sql').read_text())
            assert c.execute("SELECT to_regclass('knowledge_graph_tasks') AS graph_table").fetchone()['graph_table'] is None
            assert c.execute("SELECT to_regclass('knowledge_graph_evidence') AS graph_table").fetchone()['graph_table'] is None
            document=c.execute('SELECT title,status,active_version FROM knowledge_documents WHERE document_id=%s',
                               ('rollback-doc',)).fetchone()
            assert document=={'title':'回滚测试','status':'ready','active_version':1}
            assert c.execute("SELECT raw_text FROM knowledge_versions WHERE document_id=%s AND version=1",
                             ('rollback-doc',)).fetchone()['raw_text']=='甲公司生产冷板。'
            assert c.execute('SELECT count(*) AS n FROM rag_chunks').fetchone()['n']==1
            columns={row['column_name'] for row in c.execute("""SELECT column_name FROM information_schema.columns
                WHERE table_schema=%s AND table_name='knowledge_versions'""",(schema,)).fetchall()}
            assert 'graph_requested' not in columns and 'graph_schedule_error' not in columns
            # The application deletion hook degrades to a no-op on the rolled-back schema.
            revoke_graph_source(c,'rollback-doc')
            assert c.execute('SELECT count(*) AS n FROM rag_chunks').fetchone()['n']==1
            # Re-running the additive migration restores graph support without touching text rows.
            c.execute((root/'db/migrations/003_dynamic_graph.sql').read_text())
            assert c.execute("SELECT to_regclass('knowledge_graph_tasks') AS graph_table").fetchone()['graph_table'] is not None
            assert c.execute('SELECT count(*) AS n FROM rag_chunks').fetchone()['n']==1
    finally:
        with psycopg.connect(destructive_postgres_url,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def test_real_postgres_audit_export_is_redacted_and_scoped(graph_db):
    import json
    from aika.dynamic_graph_export import export_audit
    identity,payload,evidence=publish_graph(graph_db)
    package=export_audit(graph_db,document_id=identity.document_id)
    assert package['schema_version']==1
    assert [task['task_id'] for task in package['tasks']]==[identity.task_id]
    assert package['tasks'][0]['status']=='ready'
    assert [item['evidence_id'] for item in package['evidence']]==[evidence['evidence_id']]
    assert package['evidence'][0]['review_status']=='accepted'
    assert len(package['assertions'])==1 and len(package['entities'])==2
    assert len(package['reviews'])==1 and package['reviews'][0]['reason']=='reviewed original'
    assert package['outbox'][0]['payload_hash'] and 'payload' not in package['outbox'][0]
    serialized=json.dumps(package,ensure_ascii=False)
    assert '甲公司生产冷板。' not in serialized
    assert 'snapshot' not in package['tasks'][0]
    assert 'response_text' not in serialized
    assert package['source_chunk_counts'][0]['chunks']==1
    assert export_audit(graph_db,document_id='missing-document')['tasks']==[]
    with pytest.raises(ValueError):
        export_audit(graph_db,limit=0)


def test_real_postgres_audit_export_reports_truncation(graph_db):
    from aika.dynamic_graph_export import export_audit
    publish_graph(graph_db)
    publish_graph(graph_db,document_id='2'*32)
    package=export_audit(graph_db,limit=1)
    assert package['limits']=={'rows_per_table':1,'truncated':True}
    assert len(package['tasks'])==1


def test_real_postgres_auto_accept_projects_without_manual_review(graph_db):
    from aika.dynamic_graph_projection import ProjectionReceipt
    identity,chunk,quote=seed(graph_db)
    graph_db.enqueue(identity)
    task=graph_db.claim(identity.task_id)
    graph_db.save_snapshot(snapshot(identity,chunk,quote),task['generation'])
    assert graph_db.persist_candidates(identity.task_id,task['generation'],auto_accept=True)['evidence']==1
    # Repeating the policy on the same generation records no duplicate review.
    assert graph_db.auto_accept_candidates(identity.task_id,task['generation'])==0
    payload=graph_db.build_projection(identity.task_id,task['generation'],'isolated')
    assert len(payload.relations)==1
    graph_db.prepare_outbox(payload)
    graph_db.confirm_projection(payload,ProjectionReceipt.for_payload(payload))
    assert graph_db.get_task(identity.task_id)['status']=='ready'
    with graph_db.pool.connection() as c:
        review=c.execute('''SELECT actor,previous_status,next_status FROM knowledge_graph_reviews
            WHERE task_id=%s''',(identity.task_id,)).fetchone()
        evidence=c.execute('SELECT review_status FROM knowledge_graph_evidence WHERE task_id=%s',
                           (identity.task_id,)).fetchone()
        entity=c.execute("SELECT resolution_status FROM knowledge_graph_entities WHERE canonical_name='甲公司'").fetchone()
    assert review=={'actor':'policy:auto-accept-v1','previous_status':'pending_review','next_status':'accepted'}
    assert evidence['review_status']=='accepted' and entity['resolution_status']=='resolved'


def test_real_postgres_auto_accept_predicate_whitelist_keeps_other_candidates_pending(graph_db):
    import hashlib
    from aika.dynamic_graph_extraction import ExtractionSnapshot
    from aika.dynamic_graph_models import EvidenceSpan, EntityCandidate, RelationCandidate
    identity,chunk,_=seed(graph_db)
    text='甲公司生产冷板。甲公司供应乙公司。'
    first,second='甲公司生产冷板。','甲公司供应乙公司。'
    def candidate(predicate,subject,obj,quote):
        start=text.index(quote)
        evidence=EvidenceSpan(document_id=identity.document_id,document_version=1,chunk_id=chunk,
            page='',start=start,end=start+len(quote),quote=quote,
            quote_hash=hashlib.sha256(quote.encode()).hexdigest())
        return RelationCandidate(subject=EntityCandidate(name=subject[0],entity_type=subject[1]),
            predicate=predicate,object=EntityCandidate(name=obj[0],entity_type=obj[1]),evidence=evidence)
    with graph_db.pool.connection() as c:
        c.execute('UPDATE rag_chunks SET text=%s WHERE chunk_id=%s',(text,chunk))
        c.execute('UPDATE knowledge_graph_source_chunks SET text=%s WHERE chunk_id=%s',(text,chunk))
    snapshot=ExtractionSnapshot(identity=identity,input_hash='whitelist',chunk_count=1,rejected_count=0,
        candidates=(candidate('HAS_PRODUCT',('甲公司','Company'),('冷板','Product'),first),
                    candidate('SUPPLIES',('甲公司','Company'),('乙公司','Company'),second)))
    graph_db.enqueue(identity)
    task=graph_db.claim(identity.task_id)
    graph_db.save_snapshot(snapshot,task['generation'])
    counts=graph_db.persist_candidates(identity.task_id,task['generation'],auto_accept=True,
                                       auto_accept_predicates=('HAS_PRODUCT',))
    assert counts['evidence']==2
    with graph_db.pool.connection() as c:
        rows={row['predicate']:row['review_status'] for row in c.execute(
            '''SELECT a.predicate,e.review_status FROM knowledge_graph_evidence e
            JOIN knowledge_graph_assertions a USING(assertion_id) WHERE e.task_id=%s''',
            (identity.task_id,)).fetchall()}
    assert rows=={'HAS_PRODUCT':'accepted','SUPPLIES':'pending_review'}
    payload=graph_db.build_projection(identity.task_id,task['generation'],'isolated')
    assert {relation.predicate for relation in payload.relations}=={'HAS_PRODUCT'}


def test_real_postgres_unified_view_projects_current_accepted_relation(graph_db):
    from aika.dynamic_graph_view import load_dynamic_view
    identity,payload,evidence=publish_graph(graph_db)
    view=load_dynamic_view(graph_db)
    assert view['state']=={'enabled':True,'state':'available','entities':2,'relations':1}
    row=view['relations'][0]
    assert row['relation_id']==payload.relations[0].assertion_id
    assert row['head_name']=='甲公司' and row['tail_name']=='冷板'
    assert row['evidence']=='甲公司生产冷板。'
    assert row['source_report_id']==identity.document_id
    assert row['origin']=='dynamic'
