"""Dedicated PostgreSQL test schema and graph lifecycle fixtures."""
from pathlib import Path
from uuid import uuid4
import hashlib
import pytest

@pytest.fixture
def graph_db(destructive_postgres_url):
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    from aika.dynamic_graph_store import DynamicGraphStore
    schema='dg_test_'+uuid4().hex
    root=Path(__file__).resolve().parents[2]
    with psycopg.connect(destructive_postgres_url,autocommit=True) as admin:
        admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
    pool=None
    try:
        pool=ConnectionPool(destructive_postgres_url,min_size=1,max_size=4,open=True,
                            kwargs={'row_factory':dict_row,'options':f'-csearch_path={schema}'})
        with pool.connection() as c:
            c.execute((root/'db/migrations/002_dynamic_knowledge.sql').read_text())
            c.execute('''CREATE TABLE rag_chunks(chunk_id text PRIMARY KEY,report_id text NOT NULL,
                kind text NOT NULL,page text NOT NULL DEFAULT '',text text NOT NULL)''')
            c.execute((root/'db/migrations/003_dynamic_graph.sql').read_text())
            # Repeat migration verifies additive idempotency on this isolated schema.
            c.execute((root/'db/migrations/003_dynamic_graph.sql').read_text())
        yield DynamicGraphStore(pool)
    finally:
        if pool is not None: pool.close()
        with psycopg.connect(destructive_postgres_url,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))


def seed(store,version=1,document_id=None):
    from aika.dynamic_graph_models import GraphTaskIdentity
    identity=GraphTaskIdentity(document_id=document_id or '1'*32,document_version=version,extractor_version='v1')
    quote='甲公司生产冷板。'
    chunk=f'knowledge:{identity.document_id}:{version}:0'
    with store.pool.connection() as c:
        c.execute('''INSERT INTO knowledge_documents(document_id,title,source_type,active_version,status)
            VALUES (%s,'合成测试','text',%s,'ready') ON CONFLICT(document_id) DO UPDATE SET active_version=EXCLUDED.active_version''',
            (identity.document_id,version))
        c.execute('INSERT INTO knowledge_versions(document_id,version) VALUES (%s,%s)',(identity.document_id,version))
        c.execute("INSERT INTO rag_chunks(chunk_id,report_id,kind,text) VALUES (%s,%s,'user_knowledge',%s)",
                  (chunk,identity.document_id,quote))
    return identity,chunk,quote


def snapshot(identity,chunk,quote):
    from aika.dynamic_graph_extraction import ExtractionSnapshot
    from aika.dynamic_graph_models import RelationCandidate
    candidate=RelationCandidate.model_validate(dict(subject={'name':'甲公司','entity_type':'Company'},
        predicate='HAS_PRODUCT',object={'name':'冷板','entity_type':'Product'},
        evidence=dict(document_id=identity.document_id,document_version=identity.document_version,
            chunk_id=chunk,page='',start=0,end=len(quote),quote=quote,quote_hash=hashlib.sha256(quote.encode()).hexdigest())))
    return ExtractionSnapshot(identity=identity,input_hash='input',candidates=(candidate,),rejected_count=0,chunk_count=1)


def publish_graph(store,document_id=None):
    from aika.dynamic_graph_projection import ProjectionReceipt
    identity,chunk,quote=seed(store,document_id=document_id)
    store.enqueue(identity);task=store.claim(identity.task_id)
    store.save_snapshot(snapshot(identity,chunk,quote),task['generation'])
    store.persist_candidates(identity.task_id,task['generation'])
    empty=store.build_projection(identity.task_id,task['generation'],'isolated')
    store.prepare_outbox(empty);store.confirm_projection(empty,ProjectionReceipt.for_payload(empty))
    evidence=store.list_candidates(identity.task_id)[0]
    store.review_evidence(identity.task_id,evidence['evidence_id'],evidence['assertion_id'],
        expected_status='pending_review',status='accepted',actor='test',reason='reviewed original')
    task=store.claim(identity.task_id);store.persist_candidates(identity.task_id,task['generation'])
    payload=store.build_projection(identity.task_id,task['generation'],'isolated')
    store.prepare_outbox(payload);store.confirm_projection(payload,ProjectionReceipt.for_payload(payload))
    return identity,payload,evidence



def publish_in_namespace(store, writer):
    """Republish an accepted relation under a real test writer namespace."""
    identity,_,_=publish_graph(store)
    with store.pool.connection() as c:
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=store.claim(identity.task_id)
    store.persist_candidates(identity.task_id,task['generation'])
    payload=store.build_projection(identity.task_id,task['generation'],writer.namespace)
    store.prepare_outbox(payload)
    store.confirm_projection(payload,writer.write(payload))
    return identity,payload
