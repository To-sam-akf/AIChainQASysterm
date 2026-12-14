"""PostgreSQL authority for dynamic graph tasks. Construction performs no I/O."""
from __future__ import annotations

from psycopg.types.json import Jsonb

from aika.dynamic_graph_extraction import ExtractionSnapshot
from aika.dynamic_graph_models import GraphTaskIdentity


class GraphTaskConflict(ValueError):
    """The source or write generation changed; the caller must stop."""


class DynamicGraphStore:
    def __init__(self, pool):
        self.pool = pool

    def enqueue(self, identity: GraphTaskIdentity) -> dict:
        with self.pool.connection() as c, c.transaction():
            # This lock is shared by source deletion/version transitions.
            doc = c.execute('''SELECT active_version,deleted_at FROM knowledge_documents
                WHERE document_id=%s FOR UPDATE''', (identity.document_id,)).fetchone()
            if not doc or doc['deleted_at'] or doc['active_version'] != identity.document_version:
                raise GraphTaskConflict('source version is not active')
            c.execute('''INSERT INTO knowledge_graph_source_chunks
                (chunk_id,document_id,document_version,page,text)
                SELECT chunk_id,%s,%s,COALESCE(page,''),text FROM rag_chunks
                WHERE report_id=%s AND kind='user_knowledge' AND chunk_id LIKE %s
                ON CONFLICT(chunk_id) DO NOTHING''',
                (identity.document_id, identity.document_version, identity.document_id,
                 f'knowledge:{identity.document_id}:{identity.document_version}:%'))
            c.execute('''INSERT INTO knowledge_graph_heads(document_id) VALUES (%s)
                ON CONFLICT(document_id) DO NOTHING''', (identity.document_id,))
            c.execute('''INSERT INTO knowledge_graph_tasks
                (task_id,document_id,document_version,extractor_version)
                VALUES (%s,%s,%s,%s) ON CONFLICT(task_id) DO NOTHING''',
                (identity.task_id, identity.document_id, identity.document_version, identity.extractor_version))
            return dict(c.execute('SELECT * FROM knowledge_graph_tasks WHERE task_id=%s',
                                  (identity.task_id,)).fetchone())

    def claim(self, task_id: str) -> dict:
        with self.pool.connection() as c, c.transaction():
            row = c.execute('SELECT document_id FROM knowledge_graph_tasks WHERE task_id=%s', (task_id,)).fetchone()
            if not row:
                raise KeyError(task_id)
            doc = c.execute('''SELECT active_version,deleted_at FROM knowledge_documents
                WHERE document_id=%s FOR UPDATE''', (row['document_id'],)).fetchone()
            task = c.execute('SELECT * FROM knowledge_graph_tasks WHERE task_id=%s FOR UPDATE', (task_id,)).fetchone()
            if not doc or doc['deleted_at'] or doc['active_version'] != task['document_version']:
                raise GraphTaskConflict('source version is not active')
            if task['status'] not in ('queued', 'failed', 'stale'):
                raise GraphTaskConflict('task is not claimable')
            head = c.execute('''UPDATE knowledge_graph_heads SET write_generation=write_generation+1
                WHERE document_id=%s AND NOT revoked RETURNING write_generation''',
                (row['document_id'],)).fetchone()
            if not head:
                raise GraphTaskConflict('source was revoked')
            return dict(c.execute('''UPDATE knowledge_graph_tasks SET generation=%s,
                status=CASE WHEN snapshot IS NULL THEN 'extracting' ELSE 'resolving' END,
                error_code='',failure_stage='',retryable=false,updated_at=now()
                WHERE task_id=%s RETURNING *''', (head['write_generation'], task_id)).fetchone())

    def save_snapshot(self, snapshot: ExtractionSnapshot, generation: int) -> None:
        with self.pool.connection() as c, c.transaction():
            self._lock_source(c, snapshot.identity.task_id, generation)
            row = c.execute('''UPDATE knowledge_graph_tasks SET snapshot=%s,status='resolving',
                counts=%s,updated_at=now() WHERE task_id=%s AND generation=%s
                AND status='extracting' RETURNING task_id''',
                (Jsonb(snapshot.model_dump(mode='json')), Jsonb({
                    'candidates': len(snapshot.candidates), 'rejected': snapshot.rejected_count,
                    'chunks': snapshot.chunk_count,
                }), snapshot.identity.task_id, generation)).fetchone()
            if not row:
                raise GraphTaskConflict('snapshot stage or generation changed')

    def _lock_source(self, c, task_id: str, generation: int) -> dict:
        row = c.execute('SELECT document_id FROM knowledge_graph_tasks WHERE task_id=%s', (task_id,)).fetchone()
        if not row:
            raise KeyError(task_id)
        doc = c.execute('''SELECT active_version,deleted_at FROM knowledge_documents
            WHERE document_id=%s FOR UPDATE''', (row['document_id'],)).fetchone()
        task = c.execute('SELECT * FROM knowledge_graph_tasks WHERE task_id=%s FOR UPDATE', (task_id,)).fetchone()
        head = c.execute('SELECT * FROM knowledge_graph_heads WHERE document_id=%s FOR UPDATE',
                         (row['document_id'],)).fetchone()
        if (not doc or doc['deleted_at'] or not head or head['revoked']
                or doc['active_version'] != task['document_version']
                or task['generation'] != generation or head['write_generation'] != generation):
            raise GraphTaskConflict('source or generation changed')
        return dict(task)

    def mark_interrupted(self) -> int:
        """Startup reconciliation only marks tasks; it never calls models or Neo4j."""
        with self.pool.connection() as c, c.transaction():
            result = c.execute('''UPDATE knowledge_graph_tasks SET status='failed',
                failure_stage=status,error_code='process_interrupted',retryable=true,updated_at=now()
                WHERE status IN ('queued','extracting','resolving','writing')''')
            return result.rowcount

    def prepare_outbox(self, payload) -> dict:
        """Persist an immutable intent before contacting Neo4j.

        Entity resolution, acceptance and source evidence persistence must have
        completed in the same generation before this boundary is used.
        """
        with self.pool.connection() as c, c.transaction():
            task = self._lock_source(c, payload.identity.task_id, payload.generation)
            if task['status'] not in ('resolving', 'writing'):
                raise GraphTaskConflict('task is not ready to prepare projection')
            existing = c.execute('''SELECT * FROM knowledge_graph_outbox
                WHERE task_id=%s AND generation=%s FOR UPDATE''',
                (payload.identity.task_id, payload.generation)).fetchone()
            if existing:
                if existing['payload_hash'] != payload.payload_hash:
                    raise GraphTaskConflict('immutable outbox payload changed')
                return dict(existing)
            # Only accepted assertions backed by this task may be projected.
            for relation in payload.relations:
                evidence = c.execute('''SELECT e.evidence_id FROM knowledge_graph_evidence e
                    JOIN knowledge_graph_assertions a ON a.assertion_id=e.assertion_id
                    WHERE e.task_id=%s AND e.assertion_id=%s AND NOT e.revoked
                    AND a.review_status='accepted' AND e.review_status='accepted' AND a.subject_id=%s AND a.object_id=%s
                    AND a.predicate=%s AND a.polarity=%s''',
                    (payload.identity.task_id, relation.assertion_id, relation.subject_id,
                     relation.object_id, relation.predicate, relation.polarity)).fetchall()
                if not set(relation.evidence_ids) <= {row['evidence_id'] for row in evidence}:
                    raise GraphTaskConflict('projection lacks accepted source evidence')
            row = c.execute('''INSERT INTO knowledge_graph_outbox
                (outbox_id,task_id,generation,payload_version,payload,payload_hash)
                VALUES (%s,%s,%s,%s,%s,%s) RETURNING *''',
                (payload.outbox_id, payload.identity.task_id, payload.generation, payload.payload_version,
                 Jsonb(payload.model_dump(mode='json')), payload.payload_hash)).fetchone()
            c.execute("UPDATE knowledge_graph_tasks SET status='writing',updated_at=now() WHERE task_id=%s",
                      (payload.identity.task_id,))
            return dict(row)

    def confirm_projection(self, payload, receipt) -> None:
        """Publish only after verifying an exact Neo4j receipt and current source."""
        receipt.verify(payload)
        with self.pool.connection() as c, c.transaction():
            task = self._lock_source(c, payload.identity.task_id, payload.generation)
            row = c.execute('SELECT * FROM knowledge_graph_outbox WHERE outbox_id=%s FOR UPDATE',
                            (payload.outbox_id,)).fetchone()
            if not row or row['payload_hash'] != payload.payload_hash or row['status'] == 'cancelled':
                raise GraphTaskConflict('outbox identity changed')
            if row['status'] == 'confirmed':
                return
            if task['status'] != 'writing':
                raise GraphTaskConflict('task is no longer writing')
            c.execute('''UPDATE knowledge_graph_outbox SET status='confirmed',receipt=%s,
                updated_at=now() WHERE outbox_id=%s''', (Jsonb(receipt.model_dump()), payload.outbox_id))
            pending = c.execute("SELECT 1 FROM knowledge_graph_evidence WHERE task_id=%s AND NOT revoked AND review_status='pending_review' LIMIT 1",
                                (payload.identity.task_id,)).fetchone()
            if not payload.relations and pending:
                # A completed extraction with unreviewed facts is not a validated
                # replacement for the last active graph generation.
                c.execute("UPDATE knowledge_graph_tasks SET status='partial',updated_at=now() WHERE task_id=%s",
                          (payload.identity.task_id,))
                return
            c.execute('''UPDATE knowledge_graph_heads SET active_task_id=%s,active_generation=%s
                WHERE document_id=%s''', (payload.identity.task_id, payload.generation, payload.identity.document_id))
            c.execute('''UPDATE knowledge_graph_evidence SET revoked=true
                WHERE document_id=%s AND task_id<>%s''', (payload.identity.document_id, payload.identity.task_id))
            c.execute('''UPDATE knowledge_graph_tasks SET status=CASE WHEN EXISTS (
                SELECT 1 FROM knowledge_graph_evidence WHERE task_id=%s AND NOT revoked
                AND review_status='pending_review') THEN 'partial' ELSE 'ready' END,updated_at=now()
                WHERE task_id=%s''', (payload.identity.task_id, payload.identity.task_id))

    def revoke_document(self, document_id: str) -> None:
        """Revoke query visibility before asynchronous Neo4j garbage collection."""
        with self.pool.connection() as c, c.transaction():
            c.execute('SELECT document_id FROM knowledge_documents WHERE document_id=%s FOR UPDATE',
                      (document_id,)).fetchone()
            c.execute('''UPDATE knowledge_graph_heads SET revoked=true,
                write_generation=write_generation+1 WHERE document_id=%s''', (document_id,))
            c.execute('UPDATE knowledge_graph_evidence SET revoked=true WHERE document_id=%s', (document_id,))
            c.execute('''UPDATE knowledge_graph_outbox SET status='cancelled',updated_at=now()
                WHERE task_id IN (SELECT task_id FROM knowledge_graph_tasks WHERE document_id=%s)
                AND status<>'confirmed' ''', (document_id,))
            c.execute('''UPDATE knowledge_graph_tasks SET status='cancelled',updated_at=now()
                WHERE document_id=%s''', (document_id,))

    def persist_candidates(self, task_id: str, generation: int, *, auto_accept=False,
                           auto_accept_predicates=None) -> dict:
        """Persist assertions from the stored, verified extraction snapshot.

        auto_accept accepts quote-verified candidates in the same entity-locked
        transaction, avoiding a race where two documents create duplicate
        unresolved entities before either is promoted to the catalog.
        """
        from aika.dynamic_graph_resolution import CatalogEntity, resolve_entity
        from aika.dynamic_graph_sources import source_identity
        from aika.dynamic_graph_models import normalized_name
        with self.pool.connection() as c, c.transaction():
            c.execute('LOCK TABLE knowledge_graph_entities IN SHARE ROW EXCLUSIVE MODE')
            task = self._lock_source(c, task_id, generation)
            if task['status'] != 'resolving' or not task['snapshot']:
                raise GraphTaskConflict('no snapshot available for entity resolution')
            snapshot = ExtractionSnapshot.model_validate(task['snapshot'])
            if snapshot.identity.task_id != task_id:
                raise GraphTaskConflict('snapshot identity mismatch')
            # Catalog lock precedes source/task locks in every catalog mutation.
            rows = c.execute("SELECT * FROM knowledge_graph_entities WHERE resolution_status='resolved'").fetchall()
            catalog = tuple(CatalogEntity(entity_id=row['entity_id'], entity_type=row['entity_type'],
                canonical_name=row['canonical_name'], aliases=tuple(row['aliases']),
                external_id=row['external_id']) for row in rows)
            entity_ids, assertion_ids, evidence_ids = set(), set(), set()
            for candidate in snapshot.candidates:
                # Revalidate against the actual current chunk, never snapshot quote alone.
                source = c.execute('SELECT text,page FROM knowledge_graph_source_chunks WHERE chunk_id=%s AND document_id=%s',
                    (candidate.evidence.chunk_id, snapshot.identity.document_id)).fetchone()
                if not source or str(source['page'] or '') != candidate.evidence.page:
                    raise GraphTaskConflict('source chunk no longer available')
                candidate.evidence.verify(source['text'], snapshot.identity)
                resolved = []
                for entity in (candidate.subject, candidate.object):
                    resolution = resolve_entity(entity, catalog, scope=task_id)
                    c.execute('''INSERT INTO knowledge_graph_entities
                        (entity_id,entity_type,canonical_name,normalized_name,external_id,
                         aliases,resolution_status,resolution_audit)
                        VALUES (%s,%s,%s,%s,'','[]',%s,%s) ON CONFLICT(entity_id) DO NOTHING''',
                        (resolution.entity_id, entity.entity_type, entity.name, normalized_name(entity.name),
                         resolution.status, Jsonb(dict(resolution.model_dump(), claimed_external_id=entity.external_id,
                                                      claimed_aliases=entity.aliases))))
                    entity_ids.add(resolution.entity_id)
                    resolved.append(resolution.entity_id)
                assertion_id = candidate.assertion_id(*resolved)
                c.execute('''INSERT INTO knowledge_graph_assertions
                    (assertion_id,subject_id,predicate,object_id,schema_version,polarity,
                     valid_from,valid_to,disclosed_at,review_status)
                    VALUES (%s,%s,%s,%s,'v1',%s,%s,%s,%s,'pending_review')
                    ON CONFLICT(assertion_id) DO NOTHING''',
                    (assertion_id, resolved[0], candidate.predicate, resolved[1], candidate.polarity,
                     candidate.valid_from, candidate.valid_to, candidate.disclosed_at))
                evidence = candidate.evidence
                c.execute('''INSERT INTO knowledge_graph_evidence
                    (evidence_id,source_id,assertion_id,task_id,document_id,document_version,chunk_id,page,
                     span_start,span_end,quote_hash) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT(evidence_id,assertion_id,task_id) DO NOTHING''',
                    (evidence.evidence_id, source_identity(task_id, assertion_id, evidence.evidence_id), assertion_id, task_id, evidence.document_id,
                     evidence.document_version, evidence.chunk_id, evidence.page,
                     evidence.start, evidence.end, evidence.quote_hash))
                c.execute('''INSERT INTO knowledge_graph_task_assertions(task_id,generation,assertion_id)
                    VALUES (%s,%s,%s) ON CONFLICT DO NOTHING''',(task_id,generation,assertion_id))
                assertion_ids.add(assertion_id)
                evidence_ids.add(evidence.evidence_id)
            if auto_accept:
                self._accept_pending(c, task_id, predicates=auto_accept_predicates)
            counts = dict(task['counts'], entities=len(entity_ids), assertions=len(assertion_ids),
                          evidence=len(evidence_ids))
            c.execute('UPDATE knowledge_graph_tasks SET counts=%s,updated_at=now() WHERE task_id=%s',
                      (Jsonb(counts), task_id))
            return counts

    def get_task(self, task_id: str) -> dict:
        with self.pool.connection() as c:
            row = c.execute('SELECT * FROM knowledge_graph_tasks WHERE task_id=%s', (task_id,)).fetchone()
            if not row:
                raise KeyError(task_id)
            return dict(row)

    def resumable_outbox(self, task_id: str) -> dict | None:
        with self.pool.connection() as c:
            row = c.execute('''SELECT o.* FROM knowledge_graph_outbox o
                JOIN knowledge_graph_tasks t ON t.task_id=o.task_id AND t.generation=o.generation
                JOIN knowledge_graph_heads h ON h.document_id=t.document_id AND h.write_generation=o.generation
                JOIN knowledge_documents d ON d.document_id=t.document_id
                WHERE o.task_id=%s AND o.status IN ('pending','delivering','failed')
                AND NOT h.revoked AND d.deleted_at IS NULL AND d.active_version=t.document_version''',
                (task_id,)).fetchone()
            return dict(row) if row else None

    def begin_delivery(self, payload) -> None:
        with self.pool.connection() as c, c.transaction():
            self._lock_source(c, payload.identity.task_id, payload.generation)
            row = c.execute('''UPDATE knowledge_graph_outbox SET status='delivering',attempts=attempts+1,
                updated_at=now() WHERE outbox_id=%s AND payload_hash=%s
                AND status IN ('pending','failed','delivering') RETURNING outbox_id''',
                (payload.outbox_id, payload.payload_hash)).fetchone()
            if not row:
                raise GraphTaskConflict('outbox cannot be delivered')
            c.execute("UPDATE knowledge_graph_tasks SET status='writing',updated_at=now() WHERE task_id=%s",
                      (payload.identity.task_id,))

    def fail_task(self, task_id: str, generation: int, stage: str, code: str, *, retryable: bool) -> None:
        if stage not in ('extracting', 'resolving', 'writing') or code not in (
            'extraction_failed', 'resolution_failed', 'graph_unavailable', 'invalid_projection',
        ):
            raise ValueError('unsupported public graph failure')
        with self.pool.connection() as c, c.transaction():
            self._lock_source(c, task_id, generation)
            c.execute('''UPDATE knowledge_graph_tasks SET status='failed',failure_stage=%s,
                error_code=%s,retryable=%s,updated_at=now() WHERE task_id=%s
                AND status IN ('extracting','resolving','writing')''', (stage, code, retryable, task_id))
            c.execute('''UPDATE knowledge_graph_outbox SET status='failed',error_code=%s,updated_at=now()
                WHERE task_id=%s AND generation=%s AND status IN ('pending','delivering')''',
                (code, task_id, generation))

    def build_projection(self, task_id: str, generation: int, namespace: str):
        from aika.dynamic_graph_projection import ProjectionEntity, ProjectionRelation, ProjectionPayload
        with self.pool.connection() as c, c.transaction():
            task = self._lock_source(c, task_id, generation)
            if task['status'] != 'resolving':
                raise GraphTaskConflict('task is not resolving')
            rows = c.execute('''SELECT a.*,array_agg(e.evidence_id ORDER BY e.evidence_id) AS evidence_ids
                FROM knowledge_graph_assertions a JOIN knowledge_graph_evidence e USING(assertion_id)
                JOIN knowledge_graph_entities s ON s.entity_id=a.subject_id
                JOIN knowledge_graph_entities o ON o.entity_id=a.object_id
                WHERE e.task_id=%s AND NOT e.revoked AND e.review_status='accepted'
                AND a.review_status='accepted' AND s.resolution_status='resolved'
                AND o.resolution_status='resolved'
                AND EXISTS(SELECT 1 FROM knowledge_graph_task_assertions g WHERE g.task_id=e.task_id
                           AND g.generation=%s AND g.assertion_id=a.assertion_id)
                GROUP BY a.assertion_id ORDER BY a.assertion_id''',
                (task_id,generation)).fetchall()
            relations = tuple(ProjectionRelation(assertion_id=row['assertion_id'], subject_id=row['subject_id'],
                object_id=row['object_id'], predicate=row['predicate'], polarity=row['polarity'],
                evidence_ids=tuple(row['evidence_ids'])) for row in rows)
            ids = sorted({value for row in rows for value in (row['subject_id'], row['object_id'])})
            entities = c.execute('''SELECT * FROM knowledge_graph_entities
                WHERE entity_id=ANY(%s) ORDER BY entity_id''', (ids,)).fetchall() if ids else []
            return ProjectionPayload(namespace=namespace, identity=GraphTaskIdentity(
                document_id=task['document_id'], document_version=task['document_version'],
                extractor_version=task['extractor_version']), generation=generation,
                entities=tuple(ProjectionEntity(entity_id=row['entity_id'], name=row['canonical_name'],
                    entity_type=row['entity_type']) for row in entities), relations=relations)

    def list_candidates(self, task_id: str) -> list[dict]:
        with self.pool.connection() as c:
            rows = c.execute('''SELECT e.evidence_id,e.assertion_id,e.review_status,
                e.document_id,e.document_version,e.chunk_id,e.page,e.span_start,e.span_end,
                e.quote_hash,a.predicate,a.polarity,s.canonical_name AS subject_name,
                o.canonical_name AS object_name,s.entity_type AS subject_type,o.entity_type AS object_type,
                substring(ch.text from e.span_start+1 for e.span_end-e.span_start) AS quote
                FROM knowledge_graph_evidence e JOIN knowledge_graph_assertions a USING(assertion_id)
                JOIN knowledge_graph_entities s ON s.entity_id=a.subject_id
                JOIN knowledge_graph_entities o ON o.entity_id=a.object_id
                JOIN knowledge_graph_source_chunks ch ON ch.chunk_id=e.chunk_id
                JOIN knowledge_documents d ON d.document_id=e.document_id
                WHERE e.task_id=%s AND NOT e.revoked AND d.deleted_at IS NULL
                ORDER BY e.assertion_id,e.evidence_id LIMIT 1000''', (task_id,)).fetchall()
            return [dict(row) for row in rows]

    def review_evidence(self, task_id, evidence_id, assertion_id, *, expected_status,
                        status, actor, reason) -> dict:
        if status not in ('accepted', 'rejected', 'pending_review'):
            raise ValueError('unsupported review status')
        if not actor.strip() or not reason.strip() or len(actor) > 100 or len(reason) > 1000:
            raise ValueError('review actor and reason required within limits')
        with self.pool.connection() as c, c.transaction():
            c.execute('LOCK TABLE knowledge_graph_entities IN SHARE ROW EXCLUSIVE MODE')
            original = c.execute('SELECT * FROM knowledge_graph_tasks WHERE task_id=%s', (task_id,)).fetchone()
            if not original:
                raise KeyError(task_id)
            task = self._lock_source(c, task_id, original['generation'])
            if task['status'] not in ('ready', 'partial', 'stale'):
                raise GraphTaskConflict('cannot review a running or failed task')
            row = c.execute('''SELECT e.*,a.subject_id,a.object_id FROM knowledge_graph_evidence e
                JOIN knowledge_graph_assertions a USING(assertion_id)
                WHERE e.task_id=%s AND e.evidence_id=%s AND e.assertion_id=%s AND NOT e.revoked
                FOR UPDATE OF e''', (task_id, evidence_id, assertion_id)).fetchone()
            if not row or row['review_status'] != expected_status:
                raise GraphTaskConflict('review state changed')
            source = c.execute('SELECT text,page FROM knowledge_graph_source_chunks WHERE chunk_id=%s',
                               (row['chunk_id'],)).fetchone()
            import hashlib
            if (not source or str(source['page'] or '') != row['page'] or
                    hashlib.sha256(source['text'][row['span_start']:row['span_end']].encode()).hexdigest() != row['quote_hash']):
                raise GraphTaskConflict('review evidence no longer matches source')
            if status == 'accepted':
                # Human review explicitly confirms both entity identities for this
                # assertion. Aliases/external IDs from the model remain untrusted.
                entities=c.execute('SELECT resolution_status FROM knowledge_graph_entities WHERE entity_id=ANY(%s) FOR UPDATE',
                                   ([row['subject_id'],row['object_id']],)).fetchall()
                if any(entity['resolution_status']=='merged' for entity in entities):
                    raise GraphTaskConflict('merged entity requires fresh resolution before review')
                c.execute("UPDATE knowledge_graph_entities SET resolution_status='resolved' WHERE entity_id=ANY(%s)",
                          ([row['subject_id'], row['object_id']],))
                c.execute("UPDATE knowledge_graph_assertions SET review_status='accepted' WHERE assertion_id=%s",
                          (assertion_id,))
            c.execute('''INSERT INTO knowledge_graph_reviews
                (task_id,evidence_id,assertion_id,actor,reason,previous_status,next_status)
                VALUES (%s,%s,%s,%s,%s,%s,%s)''',
                (task_id,evidence_id,assertion_id,actor.strip(),reason.strip(),expected_status,status))
            c.execute('''UPDATE knowledge_graph_evidence SET review_status=%s
                WHERE task_id=%s AND evidence_id=%s AND assertion_id=%s''',
                (status,task_id,evidence_id,assertion_id))
            c.execute("UPDATE knowledge_graph_tasks SET status='stale',updated_at=now() WHERE task_id=%s", (task_id,))
            return {'task_id':task_id,'evidence_id':evidence_id,'assertion_id':assertion_id,
                    'review_status':status,'graph_status':'stale'}

    def _accept_pending(self, c, task_id, *, actor='policy:auto-accept-v1',
                        reason='quote-verified candidate accepted by auto-accept policy',
                        predicates=None) -> int:
        if not actor.strip() or not reason.strip() or len(actor) > 100 or len(reason) > 1000:
            raise ValueError('auto-accept actor and reason required within limits')
        allowed = frozenset(predicates) if predicates else None
        rows = c.execute('''SELECT e.evidence_id,e.assertion_id,e.chunk_id,e.page,e.span_start,e.span_end,
            e.quote_hash,a.subject_id,a.object_id,a.predicate
            FROM knowledge_graph_evidence e JOIN knowledge_graph_assertions a USING(assertion_id)
            WHERE e.task_id=%s AND NOT e.revoked AND e.review_status='pending_review'
            FOR UPDATE OF e''', (task_id,)).fetchall()
        accepted = 0
        import hashlib
        for row in rows:
            # A whitelist keeps inferred/high-risk predicates reviewable while
            # still giving unattended uploads useful direct relations.
            if allowed is not None and row['predicate'] not in allowed:
                continue
            source = c.execute('SELECT text,page FROM knowledge_graph_source_chunks WHERE chunk_id=%s',
                               (row['chunk_id'],)).fetchone()
            if (not source or str(source['page'] or '') != row['page'] or
                    hashlib.sha256(source['text'][row['span_start']:row['span_end']].encode()).hexdigest()
                    != row['quote_hash']):
                raise GraphTaskConflict('auto accept evidence no longer matches source')
            entities = c.execute('SELECT resolution_status FROM knowledge_graph_entities WHERE entity_id=ANY(%s) FOR UPDATE',
                                 ([row['subject_id'], row['object_id']],)).fetchall()
            if any(entity['resolution_status'] == 'merged' for entity in entities):
                raise GraphTaskConflict('merged entity requires fresh resolution before accept')
            c.execute("UPDATE knowledge_graph_entities SET resolution_status='resolved' WHERE entity_id=ANY(%s)",
                      ([row['subject_id'], row['object_id']],))
            c.execute("UPDATE knowledge_graph_assertions SET review_status='accepted' WHERE assertion_id=%s",
                      (row['assertion_id'],))
            c.execute("""UPDATE knowledge_graph_evidence SET review_status='accepted'
                WHERE task_id=%s AND evidence_id=%s AND assertion_id=%s""",
                (task_id, row['evidence_id'], row['assertion_id']))
            c.execute('''INSERT INTO knowledge_graph_reviews
                (task_id,evidence_id,assertion_id,actor,reason,previous_status,next_status)
                VALUES (%s,%s,%s,%s,%s,'pending_review','accepted')''',
                (task_id, row['evidence_id'], row['assertion_id'], actor.strip(), reason.strip()))
            accepted += 1
        return accepted

    def auto_accept_candidates(self, task_id, generation, *, actor='policy:auto-accept-v1',
                               reason='quote-verified candidate accepted by auto-accept policy',
                               predicates=None) -> int:
        """Explicit re-run of the auto-accept policy for one resolving generation."""
        with self.pool.connection() as c, c.transaction():
            c.execute('LOCK TABLE knowledge_graph_entities IN SHARE ROW EXCLUSIVE MODE')
            task = self._lock_source(c, task_id, generation)
            if task['status'] != 'resolving':
                raise GraphTaskConflict('auto accept requires a resolving task')
            return self._accept_pending(c, task_id, actor=actor, reason=reason, predicates=predicates)

    def request_intent(self, document_id, version):
        with self.pool.connection() as c:
            row = c.execute("""SELECT v.graph_requested FROM knowledge_versions v
                JOIN knowledge_documents d USING(document_id)
                WHERE v.document_id=%s AND v.version=%s AND d.deleted_at IS NULL""",
                (document_id,version)).fetchone()
            return bool(row and row['graph_requested'])

    def collect_obsolete(self, writer, *, limit=20):
        """Explicit maintenance: never run from query or process startup.

        Keep the source row locked through remote deletion and acknowledgement so
        concurrent publishers cannot reactivate the selected generation. Remote
        success with a lost PostgreSQL acknowledgement is safely repeatable.
        """
        if not 1 <= limit <= 100:
            raise ValueError('graph collection limit outside bounds')
        with self.pool.connection() as c:
            candidates=c.execute('''SELECT o.outbox_id,t.document_id FROM knowledge_graph_outbox o
                JOIN knowledge_graph_tasks t USING(task_id)
                JOIN knowledge_graph_heads h ON h.document_id=t.document_id
                WHERE o.collected_at IS NULL AND o.status IN ('confirmed','cancelled')
                AND (h.revoked OR ((h.active_task_id<>o.task_id OR h.active_generation<>o.generation)
                                   AND h.write_generation>o.generation))
                ORDER BY t.document_id,o.outbox_id LIMIT %s''', (limit,)).fetchall()
        collected=[]
        for candidate in candidates:
            with self.pool.connection() as c, c.transaction():
                c.execute('SELECT document_id FROM knowledge_documents WHERE document_id=%s FOR UPDATE',
                          (candidate['document_id'],)).fetchone()
                row=c.execute('''SELECT o.* FROM knowledge_graph_outbox o
                    JOIN knowledge_graph_tasks t USING(task_id)
                    JOIN knowledge_graph_heads h ON h.document_id=t.document_id
                    WHERE o.outbox_id=%s AND o.collected_at IS NULL AND o.status IN ('confirmed','cancelled')
                    AND (h.revoked OR ((h.active_task_id<>o.task_id OR h.active_generation<>o.generation)
                                      AND h.write_generation>o.generation)) FOR UPDATE OF o,h''',
                    (candidate['outbox_id'],)).fetchone()
                if not row or row['payload'].get('namespace') != writer.namespace:
                    continue
                writer.collect_projection(row['outbox_id'])
                c.execute('''UPDATE knowledge_graph_outbox SET status='cancelled',collected_at=now(),
                    updated_at=now() WHERE outbox_id=%s''', (row['outbox_id'],))
                collected.append(row['outbox_id'])
        return collected

    def document_states(self, document_ids, extractor_version):
        if not document_ids: return {}
        with self.pool.connection() as c:
            rows=c.execute('''SELECT v.document_id,v.version,v.graph_requested,t.status,t.task_id,
                t.failure_stage,t.error_code,t.retryable,t.counts
                FROM knowledge_documents d JOIN knowledge_versions v
                ON v.document_id=d.document_id AND v.version=d.active_version
                LEFT JOIN knowledge_graph_tasks t ON t.document_id=v.document_id
                AND t.document_version=v.version AND t.extractor_version=%s
                WHERE d.document_id=ANY(%s) AND d.deleted_at IS NULL''',
                (extractor_version,document_ids)).fetchall()
        result={}
        for row in rows:
            if row['status'] is not None:
                result[row['document_id']]={'graph_status':row['status'],'graph_counts':row['counts'],
                    'graph_failure_stage':row['failure_stage'],'graph_retryable':row['retryable']}
            else:
                result[row['document_id']]={'graph_status':'failed' if row['graph_requested'] else 'not_requested',
                    'graph_failure_stage':'queued' if row['graph_requested'] else '',
                    'graph_retryable':bool(row['graph_requested'])}
        return result

    def mark_superseded(self,task_id,generation):
        """Retire only an owned obsolete attempt; never touch a newer generation."""
        with self.pool.connection() as c,c.transaction():
            row=c.execute('SELECT document_id FROM knowledge_graph_tasks WHERE task_id=%s',(task_id,)).fetchone()
            if not row:return False
            document=c.execute('SELECT active_version,deleted_at FROM knowledge_documents WHERE document_id=%s FOR UPDATE',
                               (row['document_id'],)).fetchone()
            task=c.execute('SELECT * FROM knowledge_graph_tasks WHERE task_id=%s FOR UPDATE',(task_id,)).fetchone()
            head=c.execute('SELECT write_generation,revoked FROM knowledge_graph_heads WHERE document_id=%s FOR UPDATE',
                           (row['document_id'],)).fetchone()
            if task['generation']!=generation or task['status'] not in ('queued','extracting','resolving','writing'):
                return False
            obsolete=(not document or document['deleted_at'] or document['active_version']!=task['document_version']
                      or not head or head['revoked'] or head['write_generation']!=generation)
            if not obsolete:return False
            c.execute("""UPDATE knowledge_graph_tasks SET status='cancelled',failure_stage=status,
                error_code='source_superseded',retryable=false,updated_at=now() WHERE task_id=%s AND generation=%s""",
                (task_id,generation))
            c.execute("""UPDATE knowledge_graph_outbox SET status='cancelled',updated_at=now()
                WHERE task_id=%s AND generation=%s AND status<>'confirmed'""",(task_id,generation))
            return True
