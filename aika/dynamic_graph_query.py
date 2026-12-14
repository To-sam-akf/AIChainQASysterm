"""Bounded Neo4j recall with live PostgreSQL source/evidence authorization."""
from __future__ import annotations

import hashlib

from neo4j import Query

from aika.dynamic_graph_models import normalized_name
from aika.retrieval_errors import retrieve


class DynamicGraphQuery:
    def __init__(self, store, driver, *, database, namespace, timeout=5):
        if not database or not namespace or not 0 < timeout <= 30:
            raise ValueError('explicit query namespace/database and bounded timeout required')
        self.store, self.driver = store, driver
        self.database, self.namespace, self.timeout = database, namespace, timeout

    def search(self, names, *, company='', limit=20, max_hops=1, as_of=None, predicates=()):
        if not 1 <= limit <= 100 or not names or len(names) > 20 or not 1 <= max_hops <= 3:
            raise ValueError('dynamic graph query outside bounds')
        names = [normalized_name(name) for name in names if isinstance(name,str) and name.strip()]
        if not names or any(len(name) > 500 for name in names):
            raise ValueError('valid query entities required')
        from datetime import date
        from aika.dynamic_graph_models import DYNAMIC_RELATION_SIGNATURES
        if as_of is not None and date.fromisoformat(as_of).isoformat() != as_of:
            raise ValueError('cutoff requires ISO date')
        if len(predicates) > 30 or any(value not in DYNAMIC_RELATION_SIGNATURES for value in predicates):
            raise ValueError('invalid relationship filter')
        return retrieve('dynamic_graph', lambda: self._expand(names, company, limit, max_hops, as_of, predicates))

    def _expand(self, names, company, limit, max_hops, as_of, predicates):
        import time
        started=time.monotonic()
        frontier=list(names)
        visited=set()
        seen=set()
        results=[]
        for depth in range(1,max_hops+1):
            if not frontier or len(results)>=limit:
                break
            if time.monotonic()-started >= self.timeout:
                raise TimeoutError('dynamic graph traversal deadline')
            visited.update(frontier)
            rows=self._search(frontier,company,limit-len(results),as_of=as_of,predicates=predicates)
            next_names=set()
            for row in rows:
                if predicates and row['predicate'] not in predicates:
                    continue
                if as_of is not None:
                    # Unknown disclosure time cannot establish knowledge by cutoff.
                    if not row.get('disclosed_at') or row['disclosed_at'] > as_of:
                        continue
                    if row.get('valid_from') and row['valid_from'] > as_of:
                        continue
                    if row.get('valid_to') and row['valid_to'] < as_of:
                        continue
                key=(row['assertion_id'],row['evidence_id'],row['document_id'],row['document_version'])
                if key not in seen:
                    seen.add(key)
                    results.append(dict(row,hop=depth))
                if row.get('polarity') == 'supports':
                    next_names.update(normalized_name(row[field]) for field in ('subject','object'))
            frontier=sorted(next_names-visited)[:20]
        if time.monotonic()-started > self.timeout:
            raise TimeoutError('dynamic graph traversal deadline')
        return results[:limit]

    def _search(self, names, company, limit, *, as_of=None, predicates=()):
        import time
        deadline=time.monotonic()+self.timeout
        # Candidate commit IDs only: they confer no lasting authorization. The
        # second PostgreSQL read below rechecks deletion/review/version changes.
        with self.store.pool.connection() as c:
            c.execute("SELECT set_config('statement_timeout',%s,true)", (str(int(self.timeout*1000)),))
            commits = c.execute('''SELECT DISTINCT b.outbox_id,a.assertion_id FROM knowledge_graph_outbox b
                JOIN knowledge_graph_tasks t ON t.task_id=b.task_id
                JOIN knowledge_graph_heads h ON h.active_task_id=t.task_id AND h.active_generation=b.generation
                JOIN knowledge_documents d ON d.document_id=h.document_id
                JOIN knowledge_graph_evidence e ON e.task_id=t.task_id
                JOIN knowledge_graph_assertions a ON a.assertion_id=e.assertion_id
                JOIN knowledge_graph_entities s ON s.entity_id=a.subject_id
                JOIN knowledge_graph_entities o ON o.entity_id=a.object_id
                WHERE NOT h.revoked AND d.deleted_at IS NULL AND b.status='confirmed'
                AND e.review_status='accepted' AND NOT e.revoked
                AND a.review_status='accepted' AND s.resolution_status='resolved' AND o.resolution_status='resolved'
                AND (%s OR a.predicate=ANY(%s))
                AND (%s::date IS NULL OR (a.disclosed_at IS NOT NULL AND a.disclosed_at::date<=%s::date
                    AND (a.valid_from IS NULL OR a.valid_from::date<=%s::date)
                    AND (a.valid_to IS NULL OR a.valid_to::date>=%s::date)))
                AND EXISTS(SELECT 1 FROM jsonb_array_elements(b.payload->'relations') member
                    WHERE member->>'assertion_id'=a.assertion_id AND (member->'evidence_ids') ? e.evidence_id)
                AND (s.normalized_name=ANY(%s) OR o.normalized_name=ANY(%s)
                     OR s.aliases_normalized && %s OR o.aliases_normalized && %s)
                AND (%s='' OR d.company=%s) ORDER BY b.outbox_id LIMIT 100''',
                (not bool(predicates),list(predicates),as_of,as_of,as_of,as_of,names,names,names,names,company,company)).fetchall()
        ids = sorted({row['outbox_id'] for row in commits})
        assertion_ids=sorted({row['assertion_id'] for row in commits})
        if not ids:
            return []
        with self.driver.session(database=self.database, default_access_mode='READ') as session:
            rows = list(session.run(Query('''MATCH (a:AIKADynamicAssertion)
                WHERE a.namespace=$namespace AND a.outbox_id IN $commits
                AND a.assertion_id IN $assertion_ids
                RETURN a.assertion_id AS assertion_id,a.outbox_id AS outbox_id
                ORDER BY a.assertion_id LIMIT $limit''', timeout=self.timeout),
                namespace=self.namespace, commits=ids, assertion_ids=assertion_ids, limit=limit))
        results = []
        seen = set()
        for row in rows:
            if time.monotonic() >= deadline:
                raise TimeoutError('dynamic graph hydration deadline')
            key = (row['assertion_id'],row['outbox_id'])
            if key in seen or key[1] not in ids:
                continue
            seen.add(key)
            results.extend(self._hydrate(*key, names=names, company=company))
        return results[:limit]

    def _hydrate(self, assertion_id, outbox_id, *, names, company):
        with self.store.pool.connection() as c:
            c.execute("SELECT set_config('statement_timeout',%s,true)", (str(int(self.timeout*1000)),))
            rows = c.execute('''SELECT a.assertion_id,a.predicate,a.polarity,a.valid_from,a.valid_to,a.disclosed_at,
                s.canonical_name AS subject,o.canonical_name AS object,e.evidence_id,e.source_id,e.chunk_id,
                e.document_id,e.document_version,e.page,e.span_start,e.span_end,e.quote_hash,ch.text,
                d.title AS source_title,d.source_url,b.payload_hash,b.payload
                FROM knowledge_graph_assertions a JOIN knowledge_graph_evidence e USING(assertion_id)
                JOIN knowledge_graph_entities s ON s.entity_id=a.subject_id
                JOIN knowledge_graph_entities o ON o.entity_id=a.object_id
                JOIN knowledge_graph_tasks t ON t.task_id=e.task_id
                JOIN knowledge_graph_heads h ON h.active_task_id=t.task_id
                JOIN knowledge_graph_outbox b ON b.task_id=t.task_id AND b.generation=h.active_generation
                JOIN knowledge_documents d ON d.document_id=e.document_id
                JOIN knowledge_graph_source_chunks ch ON ch.chunk_id=e.chunk_id
                WHERE a.assertion_id=%s AND b.outbox_id=%s AND b.status='confirmed'
                AND NOT h.revoked AND d.deleted_at IS NULL AND NOT e.revoked
                AND a.review_status='accepted' AND e.review_status='accepted'
                AND s.resolution_status='resolved' AND o.resolution_status='resolved'
                AND ch.document_id=e.document_id AND ch.document_version=e.document_version
                AND (s.normalized_name=ANY(%s) OR o.normalized_name=ANY(%s)
                     OR s.aliases_normalized && %s OR o.aliases_normalized && %s)
                AND (%s='' OR d.company=%s) ORDER BY e.evidence_id LIMIT 100''',
                (assertion_id,outbox_id,names,names,names,names,company,company)).fetchall()
        evidence = []
        for raw in rows:
            row = dict(raw)
            from aika.dynamic_graph_sources import manifest_supports
            payload = row.pop('payload')
            if not manifest_supports(payload, assertion_id, row['evidence_id']):
                continue
            text = row.pop('text')
            start,end = row.pop('span_start'),row.pop('span_end')
            quote_hash = row.pop('quote_hash')
            if not 0 <= start < end <= len(text):
                raise ValueError('corrupt graph evidence span')
            quote = text[start:end]
            if hashlib.sha256(quote.encode()).hexdigest() != quote_hash:
                raise ValueError('corrupt graph evidence hash')
            row['graph_source_dependency'] = dict(source_id=row.pop('source_id'), version=row['payload_hash'], content_hash=quote_hash)
            row.update(text=quote, ref_id=row['chunk_id'], source_type='user_knowledge', graph_source='dynamic')
            evidence.append(row)
        return evidence

    def close(self):
        self.driver.close()

    def check_connection(self):
        with self.driver.session(database=self.database, default_access_mode='READ') as session:
            row = session.run(Query('RETURN 1 AS ok', timeout=self.timeout)).single()
            if not row or row['ok'] != 1:
                raise ValueError('dynamic graph query connection unavailable')
        with self.store.pool.connection() as c:
            c.execute('SELECT 1 FROM knowledge_graph_heads LIMIT 1').fetchall()
        return True


def build_query_service(store, services):
    from neo4j import GraphDatabase
    from aika.dynamic_graph_store import DynamicGraphStore
    if store is None:
        raise ValueError('dynamic graph requires PostgreSQL source verification')
    driver = GraphDatabase.driver(services['QA_DYNAMIC_GRAPH_URI'],
        auth=(services['QA_DYNAMIC_GRAPH_USER'], services['QA_DYNAMIC_GRAPH_PASSWORD']))
    try:
        reader = DynamicGraphQuery(DynamicGraphStore(store.pool), driver,
            database=services['QA_DYNAMIC_GRAPH_DATABASE'], namespace=services['QA_DYNAMIC_GRAPH_NAMESPACE'])
        reader.check_connection()
        return reader
    except BaseException:
        driver.close()
        raise


class LazyDynamicGraphQuery:
    """Optional read capability; service failure never constructs a write client."""
    def __init__(self,store,services):
        from threading import RLock
        self._store,self._services=store,dict(services)
        self._reader=None
        self._lock=RLock()
        self._closed=False

    def _get(self):
        with self._lock:
            if self._closed: raise RuntimeError('dynamic query client closed')
            if self._reader is None:
                self._reader=build_query_service(self._store,self._services)
            return self._reader

    def search(self,*args,**kwargs):
        return retrieve('dynamic_graph',lambda:self._get().search(*args,**kwargs))

    def check_connection(self):
        return self._get().check_connection()

    def close(self):
        with self._lock:
            self._closed=True
            if self._reader is not None: self._reader.close()
