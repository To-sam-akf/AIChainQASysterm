#!/usr/bin/env python3
"""Actual small-graph writer benchmark, restricted to the dedicated local server."""
import argparse
import json
from pathlib import Path
from statistics import median
import sys
import time
from uuid import uuid4


def main():
    parser=argparse.ArgumentParser(description='专用本地Neo4j写入适配器增量/全量成本诊断，不调用模型')
    parser.add_argument('--uri',required=True)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--documents',type=int,default=4)
    parser.add_argument('--rounds',type=int,default=3)
    args=parser.parse_args()
    if args.uri!='bolt://127.0.0.1:57687' or not 2<=args.documents<=10 or not 1<=args.rounds<=10:
        parser.error('only dedicated local test server and bounded sample counts permitted')
    if args.output.exists():parser.error('refusing to overwrite historical result')
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from neo4j import GraphDatabase
    from aika.dynamic_graph_projection import Neo4jDynamicWriter,ProjectionPayload,ProjectionEntity,ProjectionRelation
    from aika.dynamic_graph_models import GraphTaskIdentity
    counts={'statements':0}
    class CountTx:
        def __init__(self,tx):self.tx=tx
        def run(self,*a,**kw):
            counts['statements']+=1
            return self.tx.run(*a,**kw)
    class CountSession:
        def __init__(self,session):self.session=session
        def __enter__(self):self.session.__enter__();return self
        def __exit__(self,*a):return self.session.__exit__(*a)
        def run(self,*a,**kw):
            counts['statements']+=1
            return self.session.run(*a,**kw)
        def execute_write(self,callback,*a):return self.session.execute_write(lambda tx:callback(CountTx(tx),*a))
    class CountDriver:
        def __init__(self,driver):self.driver=driver
        def session(self,**kw):return CountSession(self.driver.session(**kw))
    run_id=uuid4().hex
    namespaces=[f'aika_test_benchmark_{run_id}_{name}' for name in ('incremental','full')]
    def payload(namespace,doc,generation):
        return ProjectionPayload(namespace=namespace,identity=GraphTaskIdentity(document_id=f'benchmark-{doc}',document_version=1,extractor_version='benchmark-v1'),
            generation=generation,entities=(ProjectionEntity(entity_id='company',name='合成公司',entity_type='Company'),
                ProjectionEntity(entity_id=f'product-{doc}',name=f'合成产品{doc}',entity_type='Product')),
            relations=(ProjectionRelation(assertion_id=f'assertion-{doc}',subject_id='company',object_id=f'product-{doc}',
                predicate='HAS_PRODUCT',polarity='supports',evidence_ids=(f'evidence-{doc}',)),))
    with GraphDatabase.driver(args.uri,auth=None) as driver:
        observed=CountDriver(driver)
        writers={name:Neo4jDynamicWriter(observed,database='neo4j',namespace=namespace) for name,namespace in zip(('incremental','full'),namespaces)}
        def clear(namespace):
            with observed.session(database='neo4j') as session:
                session.run('''MATCH(n) WHERE n.namespace=$namespace AND
                    (n:AIKADynamicEntity OR n:AIKADynamicAssertion OR n:AIKADynamicCommit) DETACH DELETE n''',namespace=namespace).consume()
        try:
            for writer in writers.values():
                writer.create_constraints()
                for doc in range(args.documents):writer.write(payload(writer.namespace,doc,1))
            results=[]
            for iteration in range(args.rounds):
                # Alternate order to reduce a systematic warm-order bias.
                for mode in (('incremental','full') if iteration%2==0 else ('full','incremental')):
                    writer=writers[mode];start_count=counts['statements'];started=time.perf_counter()
                    if mode=='full':clear(writer.namespace)
                    docs=range(args.documents) if mode=='full' else (0,)
                    for doc in docs:writer.write(payload(writer.namespace,doc,iteration+2))
                    elapsed=time.perf_counter()-started;statements=counts['statements']-start_count
                    active=[payload(writer.namespace,doc,iteration+2 if mode=='full' or doc==0 else 1).outbox_id for doc in range(args.documents)]
                    with driver.session(database='neo4j',default_access_mode='READ') as session:
                        facts=list(session.run('''MATCH(a:AIKADynamicAssertion) WHERE a.namespace=$namespace
                            AND a.outbox_id IN $active RETURN a.assertion_id AS id ORDER BY id''',namespace=writer.namespace,active=active))
                    assert [row['id'] for row in facts]==sorted(f'assertion-{doc}' for doc in range(args.documents))
                    results.append(dict(round=iteration+1,mode=mode,statements=statements,
                                        seconds=elapsed,documents_written=len(docs),active_assertions=len(facts)))
            report=dict(method_version='v2_active_view_equality',scope='Neo4j writer microbenchmark only; excludes setup/verification reads; no model/PostgreSQL/production quality inference',documents=args.documents,
                rounds=args.rounds,rows=results,median_seconds={mode:median(row['seconds'] for row in results if row['mode']==mode) for mode in writers})
            with args.output.open('x') as output:output.write(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
            print(json.dumps(report,ensure_ascii=False))
        finally:
            for namespace in namespaces:clear(namespace)


if __name__=='__main__':main()
