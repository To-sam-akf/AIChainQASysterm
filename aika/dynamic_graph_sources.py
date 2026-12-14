"""Persistent identities and live authorization for graph-derived originals."""
from __future__ import annotations

import hashlib
import json


def source_identity(task_id, assertion_id, evidence_id):
    raw = json.dumps([task_id, assertion_id, evidence_id], separators=(',', ':'))
    return 'dg_' + hashlib.sha256(raw.encode()).hexdigest()


def manifest_supports(payload, assertion_id, evidence_id):
    return isinstance(payload, dict) and any(
        relation.get('assertion_id') == assertion_id and evidence_id in relation.get('evidence_ids', [])
        for relation in payload.get('relations', []) if isinstance(relation, dict))


def graph_source_status(store, source):
    with store.pool.connection() as c:
        row = c.execute('''SELECT e.*,d.deleted_at,h.revoked AS head_revoked,
            h.active_task_id,h.active_generation,b.payload,b.payload_hash,b.status AS outbox_status,
            a.review_status AS assertion_review,s.resolution_status AS subject_status,o.resolution_status AS object_status,ch.text
            FROM knowledge_graph_evidence e JOIN knowledge_documents d USING(document_id)
            JOIN knowledge_graph_assertions a USING(assertion_id)
            JOIN knowledge_graph_entities s ON s.entity_id=a.subject_id
            JOIN knowledge_graph_entities o ON o.entity_id=a.object_id
            LEFT JOIN knowledge_graph_heads h ON h.document_id=e.document_id
            LEFT JOIN knowledge_graph_outbox b ON b.task_id=h.active_task_id AND b.generation=h.active_generation
            LEFT JOIN knowledge_graph_source_chunks ch ON ch.chunk_id=e.chunk_id
            WHERE e.source_id=%s''', (source['source_id'],)).fetchone()
    if not row:
        return 'stale'
    if row['deleted_at']:
        return 'deleted'
    if (row['revoked'] or row['head_revoked'] or row['subject_status']!='resolved' or row['object_status']!='resolved' or row['review_status'] != 'accepted'
            or row['assertion_review'] != 'accepted' or row['active_task_id'] != row['task_id']
            or row['outbox_status'] != 'confirmed' or row['payload_hash'] != source['version']
            or not manifest_supports(row['payload'],row['assertion_id'],row['evidence_id'])):
        return 'stale'
    text = row['text']
    if not isinstance(text,str) or not 0 <= row['span_start'] < row['span_end'] <= len(text):
        return 'unavailable'
    quote = text[row['span_start']:row['span_end']]
    actual = hashlib.sha256(quote.encode()).hexdigest()
    return 'valid' if actual == row['quote_hash'] == source['content_hash'] else 'stale'
