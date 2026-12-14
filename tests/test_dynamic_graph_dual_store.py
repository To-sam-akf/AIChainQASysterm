"""Explicit opt-in dual-store tests; dedicated local Neo4j only."""
import os
from uuid import uuid4
from urllib.parse import urlsplit

import pytest
from tests.support.dynamic_graph_postgres import graph_db, publish_graph

pytestmark=pytest.mark.integration
# Snapshot before any application dotenv loader is invoked.
NEO4J_TEST_URI=os.environ.get('AIKA_TEST_NEO4J_URI','')


@pytest.fixture
def neo_graph(request):
    if not request.config.getoption('--allow-destructive-postgres'):
        pytest.skip('real dual-store tests require explicit destructive test opt-in')
    uri=urlsplit(NEO4J_TEST_URI)
    if (uri.scheme!='bolt' or uri.hostname!='127.0.0.1' or uri.port!=57687
        or uri.username or uri.password or uri.path or uri.query or uri.fragment):
        pytest.fail('require explicit dedicated test Neo4j at bolt://127.0.0.1:57687')
    from neo4j import GraphDatabase
    from aika.dynamic_graph_projection import Neo4jDynamicWriter
    driver=GraphDatabase.driver(NEO4J_TEST_URI,auth=None)
    namespace='aika_test_'+uuid4().hex
    writer=Neo4jDynamicWriter(driver,database='neo4j',namespace=namespace,batch_size=1)
    try:
        writer.create_constraints()
        yield writer,driver
    finally:
        with driver.session(database='neo4j') as session:
            session.run('''MATCH(n) WHERE n.namespace=$namespace AND
                (n:AIKADynamicEntity OR n:AIKADynamicAssertion OR n:AIKADynamicCommit)
                DETACH DELETE n''',namespace=namespace).consume()
        driver.close()


def test_real_dual_store_repeated_delivery_and_query_source_filter(graph_db,neo_graph):
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_sources import graph_source_status
    from aika.dynamic_graph_lifecycle import revoke_graph_source
    writer,driver=neo_graph
    identity,original,_=publish_graph(graph_db)
    # The fixture has a confirmed PG payload under its original namespace.
    # Build a new real-delivery generation with the dedicated test namespace.
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=graph_db.claim(identity.task_id)
    graph_db.persist_candidates(identity.task_id,task['generation'])
    payload=graph_db.build_projection(identity.task_id,task['generation'],writer.namespace)
    graph_db.prepare_outbox(payload)
    first=writer.write(payload)
    second=writer.write(payload)
    assert first==second
    graph_db.confirm_projection(payload,second)
    reader=DynamicGraphQuery(graph_db,driver,database='neo4j',namespace=writer.namespace)
    rows=reader.search(['甲公司'])
    assert len(rows)==1 and rows[0]['text']=='甲公司生产冷板。'
    assert graph_source_status(graph_db,rows[0]['graph_source_dependency'])=='valid'
    with driver.session(database='neo4j') as session:
        count=session.run('MATCH(a:AIKADynamicAssertion) WHERE a.outbox_id=$id RETURN count(a) AS n',id=payload.outbox_id).single()['n']
    assert count==1
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_documents SET deleted_at=now(),status='deleted' WHERE document_id=%s",(identity.document_id,))
        revoke_graph_source(c,identity.document_id)
    assert reader.search(['甲公司'])==[]
    # A retained remote edge must not bypass the revoked PostgreSQL source.
    with driver.session(database='neo4j') as session:
        assert session.run('MATCH(a:AIKADynamicAssertion) WHERE a.outbox_id=$id RETURN count(a) AS n',id=payload.outbox_id).single()['n']==1
    assert payload.outbox_id in graph_db.collect_obsolete(writer)


def test_real_dual_store_relation_enters_qa_evidence_card(graph_db,neo_graph,monkeypatch):
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_sources import graph_source_status
    from aika.qa_retrieval import query_graph
    from aika.professional_qa import cards_from_graph_records
    from aika.question_planner import QuestionPlan
    from tests.support.dynamic_graph_postgres import publish_in_namespace
    writer,driver=neo_graph
    identity,_=publish_in_namespace(graph_db,writer)
    reader=DynamicGraphQuery(graph_db,driver,database='neo4j',namespace=writer.namespace)
    # The static CSV source is irrelevant here; the dynamic reader and PG/Neo4j are real.
    monkeypatch.setattr('aika.qa_retrieval.search_csv_graph',lambda *_args,**_kwargs:[])
    plan=QuestionPlan(question='甲公司的产品',answer_type='company_profile',companies=['甲公司'])
    rows=query_graph(None,plan,[],csv_graph=object(),graph_backend='csv',graph_client=None,
                     graph_limit=20,dynamic_graph_query=reader)
    cards=cards_from_graph_records(rows,plan)
    assert len(cards)==1
    card=cards[0]
    assert card.document_id==identity.document_id
    assert card.semantic_ref_id==f'knowledge:{identity.document_id}:1:0'
    assert card.evidence=='甲公司生产冷板。'
    assert card.version=='1' and card.graph_source_dependency
    assert graph_source_status(graph_db,card.graph_source_dependency)=='valid'


def test_real_dual_store_readonly_postgres_role_can_query_but_not_write(graph_db,neo_graph,destructive_postgres_url):
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    from urllib.parse import urlsplit,urlunsplit
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_store import DynamicGraphStore
    from tests.support.dynamic_graph_postgres import publish_in_namespace
    writer,driver=neo_graph
    publish_in_namespace(graph_db,writer)
    with graph_db.pool.connection() as c:
        schema=c.execute('SELECT current_schema() AS name').fetchone()['name']
    role='dg_reader_'+uuid4().hex[:12]
    try:
        with graph_db.pool.connection() as c:
            c.execute(sql.SQL('CREATE ROLE {} LOGIN').format(sql.Identifier(role)))
            c.execute(sql.SQL('GRANT USAGE ON SCHEMA {} TO {}').format(
                sql.Identifier(schema),sql.Identifier(role)))
            c.execute(sql.SQL('GRANT SELECT ON ALL TABLES IN SCHEMA {} TO {}').format(
                sql.Identifier(schema),sql.Identifier(role)))
        parsed=urlsplit(destructive_postgres_url)
        reader_url=urlunsplit((parsed.scheme,f'{role}@{parsed.hostname}:{parsed.port}',
                               parsed.path,parsed.query,parsed.fragment))
        pool=ConnectionPool(reader_url,min_size=1,max_size=1,open=True,
                            kwargs={'row_factory':dict_row,'options':f'-csearch_path={schema}'})
        try:
            reader=DynamicGraphQuery(DynamicGraphStore(pool),driver,database='neo4j',namespace=writer.namespace)
            reader.check_connection()
            rows=reader.search(['甲公司'])
            assert len(rows)==1 and rows[0]['text']=='甲公司生产冷板。'
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with pool.connection() as c:
                    c.execute("INSERT INTO knowledge_graph_heads(document_id) VALUES ('readonly-denied')")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                with pool.connection() as c:
                    c.execute("UPDATE knowledge_graph_evidence SET revoked=true")
        finally:
            pool.close()
    finally:
        with psycopg.connect(destructive_postgres_url,autocommit=True) as admin:
            admin.execute(sql.SQL('DROP OWNED BY {}').format(sql.Identifier(role)))
            admin.execute(sql.SQL('DROP ROLE IF EXISTS {}').format(sql.Identifier(role)))


def test_real_dual_store_lost_receipt_replays_original_intent_without_model(graph_db,neo_graph):
    from aika.dynamic_graph_execution import DynamicGraphExecutor
    from aika.dynamic_graph_query import DynamicGraphQuery
    writer,driver=neo_graph
    identity,_,_=publish_graph(graph_db)
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=graph_db.claim(identity.task_id)
    graph_db.persist_candidates(identity.task_id,task['generation'])
    payload=graph_db.build_projection(identity.task_id,task['generation'],writer.namespace)
    graph_db.prepare_outbox(payload)
    class LostReceipt:
        namespace=writer.namespace
        calls=0
        def write(self,value):
            receipt=writer.write(value)
            self.calls+=1
            if self.calls==1: raise TimeoutError('simulated transport loss after real Neo4j commit')
            return receipt
    transport=LostReceipt()
    def no_model(*args):raise AssertionError('recovery must not call extraction')
    runner=DynamicGraphExecutor(graph_db,transport,load_batches=no_model,budgeted_call=no_model)
    with pytest.raises(TimeoutError):runner.deliver(payload)
    assert graph_db.get_task(identity.task_id)['status']=='failed'
    result=runner.run(identity.task_id)
    assert result['status']=='ready' and result['generation']==payload.generation
    assert transport.calls==2
    reader=DynamicGraphQuery(graph_db,driver,database='neo4j',namespace=writer.namespace)
    assert len(reader.search(['甲公司']))==1


def test_real_neo4j_failure_between_batches_rolls_back_marker_and_entities(graph_db,neo_graph):
    writer,driver=neo_graph
    identity,_,_=publish_graph(graph_db)
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=graph_db.claim(identity.task_id)
    graph_db.persist_candidates(identity.task_id,task['generation'])
    payload=graph_db.build_projection(identity.task_id,task['generation'],writer.namespace)
    graph_db.prepare_outbox(payload)
    original=writer._write_transaction
    def interrupted(tx,value,batch_size):
        class TransactionProxy:
            def run(self,query,**parameters):
                if 'MATCH (s:AIKADynamicEntity' in query:
                    raise RuntimeError('injected failure after real entity batches')
                return tx.run(query,**parameters)
        return original(TransactionProxy(),value,batch_size)
    writer._write_transaction=interrupted
    with pytest.raises(RuntimeError): writer.write(payload)
    with driver.session(database='neo4j') as session:
        assert session.run('MATCH(n) WHERE n.namespace=$namespace RETURN count(n) AS n',namespace=writer.namespace).single()['n']==0
    writer._write_transaction=original
    receipt=writer.write(payload)
    receipt.verify(payload)
    graph_db.confirm_projection(payload,receipt)
    assert graph_db.get_task(identity.task_id)['status']=='ready'


def test_real_api_upload_review_retry_delete_with_budgeted_fake_model(graph_db,neo_graph):
    import json
    import time
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from aika import api_deps
    from aika.api_routes.knowledge import router
    from aika.knowledge_base import KnowledgeBase
    from aika.dynamic_graph_budget import GraphCallLimits,GraphBudgetedCall
    from aika.dynamic_graph_execution import DynamicGraphExecutor
    from aika.dynamic_graph_service import DynamicGraphService
    from aika.dynamic_graph_query import DynamicGraphQuery
    writer,driver=neo_graph
    # Same column contract for text writes; embedding is disabled and remains NULL.
    # This does not claim validation of the production vector/BM25 extensions.
    with graph_db.pool.connection() as c:
        for column in ('company','source_title','source_url','source_type','search_text','semantic_text','content_hash','embedding_status','embedding_model'):
            c.execute(f"ALTER TABLE rag_chunks ADD COLUMN {column} text NOT NULL DEFAULT ''")
        c.execute('ALTER TABLE rag_chunks ADD COLUMN embedding double precision[], ADD COLUMN embedded_at timestamptz')
    calls=[]
    def provider(messages,_output_limit):
        request=json.loads(messages[1]['content']);batch=request['chunk'];identity=request['identity']
        calls.append(identity)
        return json.dumps({'relations':[dict(subject={'name':'甲公司','entity_type':'Company'},
            predicate='HAS_PRODUCT',object={'name':'冷板','entity_type':'Product'},
            evidence=dict(document_id=identity['document_id'],document_version=identity['document_version'],
                          chunk_id=batch['chunk_id'],page=batch['page'],quote=batch['text']))]}),None
    def batches(identity):
        with graph_db.pool.connection() as c:
            return c.execute('SELECT chunk_id,page,text FROM knowledge_graph_source_chunks WHERE document_id=%s AND document_version=%s',
                             (identity.document_id,identity.document_version)).fetchall()
    limits=GraphCallLimits(model_identity='deterministic-test-provider',max_calls=2,max_input_characters=200000,max_output_tokens=1000)
    executor=DynamicGraphExecutor(graph_db,writer,load_batches=batches,
        budgeted_call_factory=lambda tid,generation:GraphBudgetedCall(graph_db,tid,generation,limits,provider))
    graph=DynamicGraphService(graph_db,executor,extractor_version='test-api-v2')
    knowledge=KnowledgeBase(SimpleNamespace(pool=graph_db.pool),graph_service=graph)
    app=FastAPI();app.include_router(router,prefix='/api')
    app.dependency_overrides[api_deps.knowledge_base]=lambda:knowledge
    client=TestClient(app)
    def eventually(read,predicate):
        deadline=time.monotonic()+10
        value=None
        while time.monotonic()<deadline:
            value=read()
            if predicate(value):return value
            time.sleep(.02)
        raise AssertionError(f'API state did not converge: {value}')
    try:
        response=client.post('/api/knowledge/documents',json={'kind':'text','content':'甲公司生产冷板。','graph_requested':True})
        assert response.status_code==201,response.text
        doc=response.json()['document_id'];base=f'/api/knowledge/documents/{doc}'
        eventually(lambda:client.get(base).json(),lambda row:row['status']=='ready')
        eventually(lambda:client.get(base+'/graph?version=1').json(),lambda row:row.get('status')=='partial')
        eventually(lambda:not graph._jobs,bool)
        row=client.get(base+'/graph/candidates?version=1').json()['candidates'][0]
        response=client.post(base+'/graph/review',json=dict(version=1,evidence_id=row['evidence_id'],assertion_id=row['assertion_id'],
            expected_status='pending_review',status='accepted',actor='test',reason='checked synthetic source'))
        assert response.status_code==200,response.text
        assert client.post(base+'/graph',json={'version':1}).status_code==202
        eventually(lambda:client.get(base+'/graph?version=1').json(),lambda row:row.get('status')=='ready')
        assert len(calls)==1
        documents=client.get('/api/knowledge/documents').json()['documents']
        assert documents[0]['status']=='ready' and documents[0]['graph_status']=='ready'
        reader=DynamicGraphQuery(graph_db,driver,database='neo4j',namespace=writer.namespace)
        assert reader.search(['甲公司'])[0]['document_id']==doc
        assert client.delete(base).status_code==204
        assert client.get(base).status_code==404
        assert reader.search(['甲公司'])==[]
    finally:
        knowledge.shutdown()


def test_real_query_limit_cannot_be_consumed_by_unpublished_remote_neighbor(graph_db,neo_graph):
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_models import stable_id
    writer,driver=neo_graph
    identity,_,_=publish_graph(graph_db)
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=graph_db.claim(identity.task_id);graph_db.persist_candidates(identity.task_id,task['generation'])
    payload=graph_db.build_projection(identity.task_id,task['generation'],writer.namespace)
    graph_db.prepare_outbox(payload);graph_db.confirm_projection(payload,writer.write(payload))
    relation=payload.relations[0]
    with driver.session(database='neo4j') as session:
        session.run('''MATCH(s:AIKADynamicEntity {key:$subject}),(o:AIKADynamicEntity {key:$object})
            CREATE(a:AIKADynamicAssertion {key:$key,namespace:$namespace,outbox_id:$commit,assertion_id:'000-unpublished'})
            CREATE(a)-[:SUBJECT]->(s) CREATE(a)-[:OBJECT]->(o)''',
            subject=stable_id('graph-node',writer.namespace,relation.object_id),
            object=stable_id('graph-node',writer.namespace,relation.subject_id),
            key='unpublished-'+writer.namespace,namespace=writer.namespace,commit=payload.outbox_id).consume()
    rows=DynamicGraphQuery(graph_db,driver,database='neo4j',namespace=writer.namespace).search(['甲公司'],limit=1)
    assert len(rows)==1 and rows[0]['assertion_id']==relation.assertion_id


def test_real_worker_sigkill_after_neo4j_commit_recovers_original_outbox(graph_db,neo_graph):
    import json
    import select
    import subprocess
    import sys
    from aika.dynamic_graph_execution import DynamicGraphExecutor
    from aika.dynamic_graph_query import DynamicGraphQuery
    writer,driver=neo_graph
    identity,_,_=publish_graph(graph_db)
    with graph_db.pool.connection() as c:
        c.execute("UPDATE knowledge_graph_tasks SET status='stale' WHERE task_id=%s",(identity.task_id,))
    task=graph_db.claim(identity.task_id);graph_db.persist_candidates(identity.task_id,task['generation'])
    payload=graph_db.build_projection(identity.task_id,task['generation'],writer.namespace)
    graph_db.prepare_outbox(payload);graph_db.begin_delivery(payload)
    child_code='''
import sys,time
from neo4j import GraphDatabase
from aika.dynamic_graph_projection import Neo4jDynamicWriter,ProjectionPayload
payload=ProjectionPayload.model_validate_json(sys.argv[1])
with GraphDatabase.driver(sys.argv[2],auth=None) as driver:
    writer=Neo4jDynamicWriter(driver,database='neo4j',namespace=payload.namespace,batch_size=1)
    writer.write(payload)
    print('REMOTE_COMMITTED',flush=True)
    while True: time.sleep(1)
'''
    child=subprocess.Popen([sys.executable,'-c',child_code,payload.model_dump_json(),NEO4J_TEST_URI],
                           stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        readable,_,_=select.select([child.stdout],[],[],10)
        assert readable,'remote worker did not reach commit checkpoint'
        assert child.stdout.readline().strip()=='REMOTE_COMMITTED'
        child.kill();child.wait(timeout=5)
        assert child.returncode<0
        assert graph_db.get_task(identity.task_id)['status']=='writing'
        graph_db.mark_interrupted()
        def forbidden(*args):raise AssertionError('process recovery must reuse extraction and payload')
        runner=DynamicGraphExecutor(graph_db,writer,load_batches=forbidden,budgeted_call=forbidden)
        recovered=runner.run(identity.task_id)
        assert recovered['status']=='ready' and recovered['generation']==payload.generation
        reader=DynamicGraphQuery(graph_db,driver,database='neo4j',namespace=writer.namespace)
        assert len(reader.search(['甲公司']))==1
        with driver.session(database='neo4j') as session:
            assert session.run('MATCH(a:AIKADynamicAssertion) WHERE a.outbox_id=$id RETURN count(a) AS n',id=payload.outbox_id).single()['n']==1
    finally:
        if child.poll() is None:child.kill();child.wait(timeout=5)
        child.stdout.close();child.stderr.close()
