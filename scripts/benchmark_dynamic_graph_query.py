#!/usr/bin/env python3
"""Isolated dynamic graph query latency diagnostic; no model and no production target."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from urllib.parse import unquote, urlsplit
from uuid import uuid4
import sys


def validate_postgres(url: str) -> None:
    parsed = urlsplit(url)
    name = unquote(parsed.path.lstrip('/'))
    if (parsed.scheme not in {'postgres', 'postgresql'} or parsed.hostname not in {'localhost', '127.0.0.1'}
            or parsed.query or parsed.fragment or '/' in name or not name.startswith('aika_test_')):
        raise ValueError('require dedicated local aika_test_* database without URL options')


def _payload(identity, chunk_id):
    from aika.dynamic_graph_extraction import ExtractionSnapshot
    from aika.dynamic_graph_models import EvidenceSpan, EntityCandidate, RelationCandidate
    def candidate(predicate, subject, obj, start, quote_text, tail=None):
        end = start + len(quote_text)
        return RelationCandidate(subject=EntityCandidate(name=subject[0], entity_type=subject[1]),
            predicate=predicate, object=EntityCandidate(name=obj[0], entity_type=obj[1]),
            evidence=EvidenceSpan(document_id=identity.document_id, document_version=identity.document_version,
                chunk_id=chunk_id, page='1', start=start, end=end, quote=quote_text,
                quote_hash=hashlib.sha256(quote_text.encode()).hexdigest()))
    suffix = identity.document_id[1:9]
    company, product, component = f'公司{suffix}', f'产品{suffix}', f'部件{suffix}'
    first = f'{company}生产{product}。'
    second = f'{product}依赖{component}。'
    snapshot = ExtractionSnapshot(identity=identity, input_hash='benchmark', chunk_count=1,
        rejected_count=0, candidates=(candidate('HAS_PRODUCT', (company, 'Company'), (product, 'Product'), 0, first),
                                      candidate('DEPENDS_ON', (product, 'Product'), (component, 'Product'), len(first), second)))
    return snapshot


def main():
    parser = argparse.ArgumentParser(description='专用本地 PostgreSQL+Neo4j 动态图查询延迟诊断，不调用模型')
    parser.add_argument('--postgres-url', required=True)
    parser.add_argument('--neo4j-uri', default='bolt://127.0.0.1:57687')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--documents', type=int, default=4)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--allow-destructive', action='store_true')
    args = parser.parse_args()
    if not args.allow_destructive:
        parser.error('explicit --allow-destructive is required for the isolated temporary schema')
    if args.neo4j_uri != 'bolt://127.0.0.1:57687':
        parser.error('only the dedicated local test Neo4j at bolt://127.0.0.1:57687 is permitted')
    if not 2 <= args.documents <= 10 or not 3 <= args.rounds <= 10:
        parser.error('documents must be 2-10 and rounds 3-10')
    try:
        validate_postgres(args.postgres_url)
    except ValueError as exc:
        parser.error(str(exc))
    if args.output.exists():
        parser.error('refusing to overwrite a previous diagnostic result')
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    import psycopg
    from psycopg import sql
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool
    from neo4j import GraphDatabase
    from aika.dynamic_graph_models import GraphTaskIdentity
    from aika.dynamic_graph_projection import Neo4jDynamicWriter, ProjectionReceipt
    from aika.dynamic_graph_query import DynamicGraphQuery
    from aika.dynamic_graph_store import DynamicGraphStore
    from aika.dynamic_graph_extraction import ExtractionSnapshot  # noqa: F401  (contract import check)
    schema = 'dg_query_' + uuid4().hex
    namespace = 'aika_test_query_' + uuid4().hex
    driver = GraphDatabase.driver(args.neo4j_uri, auth=None)
    pool = None
    try:
        with psycopg.connect(args.postgres_url, autocommit=True) as admin:
            admin.execute(sql.SQL('CREATE SCHEMA {}').format(sql.Identifier(schema)))
        pool = ConnectionPool(args.postgres_url, min_size=1, max_size=2, open=True,
                              kwargs={'row_factory': dict_row, 'options': f'-csearch_path={schema}'})
        with pool.connection() as c:
            c.execute((root / 'db/migrations/002_dynamic_knowledge.sql').read_text())
            c.execute('''CREATE TABLE rag_chunks(chunk_id text PRIMARY KEY,report_id text NOT NULL,
                kind text NOT NULL,page text NOT NULL DEFAULT '',text text NOT NULL)''')
            c.execute((root / 'db/migrations/003_dynamic_graph.sql').read_text())
        store = DynamicGraphStore(pool)
        writer = Neo4jDynamicWriter(driver, database='neo4j', namespace=namespace, batch_size=256)
        writer.create_constraints()
        companies = {}
        for index in range(args.documents):
            document_id = f'q{uuid4().hex}'
            identity = GraphTaskIdentity(document_id=document_id, document_version=1, extractor_version='benchmark-q1')
            snapshot = _payload(identity, f'knowledge:{document_id}:1:0')
            chunk_id = snapshot.candidates[0].evidence.chunk_id
            text = snapshot.candidates[0].evidence.quote + snapshot.candidates[1].evidence.quote
            with pool.connection() as c:
                c.execute("INSERT INTO knowledge_documents(document_id,title,source_type,active_version,status) VALUES (%s,'查询基准','text',1,'ready')",
                          (document_id,))
                c.execute('INSERT INTO knowledge_versions(document_id,version) VALUES (%s,1)', (document_id,))
                c.execute("INSERT INTO rag_chunks(chunk_id,report_id,kind,page,text) VALUES (%s,%s,'user_knowledge','1',%s)",
                          (chunk_id, document_id, text))
            store.enqueue(identity)
            task = store.claim(identity.task_id)
            store.save_snapshot(snapshot, task['generation'])
            store.persist_candidates(identity.task_id, task['generation'])
            empty = store.build_projection(identity.task_id, task['generation'], 'isolated')
            store.prepare_outbox(empty)
            store.confirm_projection(empty, ProjectionReceipt.for_payload(empty))
            for evidence in store.list_candidates(identity.task_id):
                store.review_evidence(identity.task_id, evidence['evidence_id'], evidence['assertion_id'],
                    expected_status='pending_review', status='accepted', actor='benchmark', reason='synthetic original')
            task = store.claim(identity.task_id)
            store.persist_candidates(identity.task_id, task['generation'])
            payload = store.build_projection(identity.task_id, task['generation'], namespace)
            store.prepare_outbox(payload)
            store.confirm_projection(payload, writer.write(payload))
            companies[document_id] = snapshot.candidates[0].subject.name
        reader = DynamicGraphQuery(store, driver, database='neo4j', namespace=namespace, timeout=10)
        for name in companies.values():
            reader.search([name], limit=20, max_hops=1)
        results = []
        import time
        for iteration in range(args.rounds):
            order = ('hops1', 'hops2') if iteration % 2 == 0 else ('hops2', 'hops1')
            for mode in order:
                started = time.perf_counter()
                total_rows = 0
                for document_id, name in companies.items():
                    rows = reader.search([name], limit=20, max_hops=1 if mode == 'hops1' else 2)
                    total_rows += len(rows)
                    if mode == 'hops2':
                        assert len(rows) >= 2, (document_id, rows)
                results.append({'round': iteration + 1, 'mode': mode,
                                'seconds': round(time.perf_counter() - started, 6),
                                'rows': total_rows, 'documents': len(companies)})
        report = {
            'method_version': 'v1_query_latency',
            'scope': ('isolated local PostgreSQL+Neo4j synthetic data; per round searches every document '
                      'sequentially; includes PostgreSQL head/evidence checks and Neo4j reads; excludes '
                      'fixture setup and publication; no model call; not a production latency claim'),
            'documents': args.documents,
            'rounds': args.rounds,
            'rows': results,
            'median_seconds': {mode: median(row['seconds'] for row in results if row['mode'] == mode)
                               for mode in ('hops1', 'hops2')},
            'median_ms_per_document': {mode: round(1000 * median(row['seconds'] for row in results
                                         if row['mode'] == mode) / len(companies), 3)
                                       for mode in ('hops1', 'hops2')},
        }
        with args.output.open('x') as output:
            output.write(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
        print(json.dumps(report, ensure_ascii=False))
        return 0
    finally:
        try:
            with driver.session(database='neo4j') as session:
                session.run('''MATCH(n) WHERE n.namespace=$namespace AND
                    (n:AIKADynamicEntity OR n:AIKADynamicAssertion OR n:AIKADynamicCommit)
                    DETACH DELETE n''', namespace=namespace).consume()
        except Exception:
            pass
        driver.close()
        if pool is not None:
            pool.close()
        try:
            with psycopg.connect(args.postgres_url, autocommit=True) as admin:
                admin.execute(sql.SQL('DROP SCHEMA {} CASCADE').format(sql.Identifier(schema)))
        except Exception:
            pass


if __name__ == '__main__':
    raise SystemExit(main())
