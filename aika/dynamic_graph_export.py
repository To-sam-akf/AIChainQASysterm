"""Read-only, redacted audit export for dynamic graph records.

The export is a human-readable snapshot of task state, evidence links, review
and catalog audit records. It deliberately omits original source text, model
responses, extraction snapshots and outbox payloads; pg_dump remains the
authoritative backup for rollback. No model, Neo4j or write path is used.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any

MAX_LIMIT = 20000

TASK_FIELDS = """task_id,document_id,document_version,extractor_version,generation,status,
    failure_stage,error_code,retryable,counts,created_at,updated_at"""
EVIDENCE_FIELDS = """evidence_id,source_id,assertion_id,task_id,document_id,document_version,
    chunk_id,page,span_start,span_end,quote_hash,review_status,revoked"""
ASSERTION_FIELDS = """assertion_id,subject_id,predicate,object_id,schema_version,polarity,
    valid_from,valid_to,disclosed_at,review_status"""
ENTITY_FIELDS = """entity_id,entity_type,canonical_name,external_id,aliases,resolution_status,
    resolution_audit,catalog_revision"""
OUTBOX_FIELDS = """outbox_id,task_id,generation,payload_version,payload_hash,status,
    attempts,error_code,created_at,updated_at,collected_at"""
BUDGET_FIELDS = """task_id,model_identity,max_calls,max_input_characters,max_output_tokens,
    calls_reserved,input_characters_reserved,context_window,context_margin"""
OPERATION_FIELDS = """operation_key,task_id,generation,request_hash,status,usage,created_at,settled_at"""
REVIEW_FIELDS = """review_id,task_id,evidence_id,assertion_id,actor,reason,
    previous_status,next_status,created_at"""
CATALOG_AUDIT_FIELDS = """audit_id,entity_id,revision,before_value,after_value,actor,reason,
    reverts_audit_id,created_at"""
MERGE_FIELDS = """merge_id,source_id,target_id,source_before,target_before,target_revision,
    actor,reason,reverted_at,revert_actor,revert_reason,created_at"""


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(item) for item in value]
    return value


def _rows(connection, query: str, params, limit: int) -> tuple[list[dict], bool]:
    rows = [dict(row) for row in connection.execute(query, (*params, limit + 1)).fetchall()]
    return [_plain(row) for row in rows[:limit]], len(rows) > limit


def _query(connection, columns: str, table: str, where: str, order: str, params, limit: int):
    return _rows(connection,
                 f"SELECT {columns} FROM {table}{(' WHERE ' + where) if where else ''} ORDER BY {order} LIMIT %s",
                 params, limit)


def export_audit(store, *, document_id: str | None = None, limit: int = 5000) -> dict:
    """Return a JSON-serializable audit package without original text or model output."""
    if document_id is not None and (not isinstance(document_id, str) or not document_id.strip()):
        raise ValueError('document_id must be a nonempty string')
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MAX_LIMIT:
        raise ValueError(f'limit must be between 1 and {MAX_LIMIT}')
    truncated = False
    document_filter = 'document_id=%s' if document_id else ''
    document_params = (document_id,) if document_id else ()
    with store.pool.connection() as c:
        tasks, hit = _query(c, TASK_FIELDS, 'knowledge_graph_tasks', document_filter,
                            'document_id,document_version,task_id', document_params, limit)
        truncated |= hit
        task_ids = [task['task_id'] for task in tasks]
        document_ids = sorted({task['document_id'] for task in tasks})
        heads, hit = (_query(c, 'document_id,active_task_id,active_generation,write_generation,revoked',
                             'knowledge_graph_heads', 'document_id=ANY(%s)', 'document_id',
                             (document_ids,), limit) if document_ids else ([], False))
        truncated |= hit
        evidence, hit = (_query(c, EVIDENCE_FIELDS, 'knowledge_graph_evidence', 'task_id=ANY(%s)',
                                'document_id,document_version,evidence_id', (task_ids,), limit)
                         if task_ids else ([], False))
        truncated |= hit
        assertion_ids = sorted({row['assertion_id'] for row in evidence})
        assertions, hit = (_query(c, ASSERTION_FIELDS, 'knowledge_graph_assertions', 'assertion_id=ANY(%s)',
                                  'assertion_id', (assertion_ids,), limit) if assertion_ids else ([], False))
        truncated |= hit
        entity_ids = sorted({row[key] for row in assertions for key in ('subject_id', 'object_id')})
        entities, hit = (_query(c, ENTITY_FIELDS, 'knowledge_graph_entities', 'entity_id=ANY(%s)',
                                'entity_id', (entity_ids,), limit) if entity_ids else ([], False))
        truncated |= hit
        outbox, hit = (_query(c, OUTBOX_FIELDS, 'knowledge_graph_outbox', 'task_id=ANY(%s)',
                              'task_id,generation', (task_ids,), limit) if task_ids else ([], False))
        truncated |= hit
        budgets, hit = (_query(c, BUDGET_FIELDS, 'knowledge_graph_budgets', 'task_id=ANY(%s)',
                               'task_id', (task_ids,), limit) if task_ids else ([], False))
        truncated |= hit
        operations, hit = (_query(c, OPERATION_FIELDS, 'knowledge_graph_operations', 'task_id=ANY(%s)',
                                  'task_id,operation_key', (task_ids,), limit) if task_ids else ([], False))
        truncated |= hit
        reviews, hit = (_query(c, REVIEW_FIELDS, 'knowledge_graph_reviews', 'task_id=ANY(%s)',
                               'task_id,review_id', (task_ids,), limit) if task_ids else ([], False))
        truncated |= hit
        catalog_audits, hit = (_query(c, CATALOG_AUDIT_FIELDS, 'knowledge_graph_catalog_audits',
                                      'entity_id=ANY(%s)', 'entity_id,revision', (entity_ids,), limit)
                               if entity_ids else ([], False))
        truncated |= hit
        merges, hit = (_query(c, MERGE_FIELDS, 'knowledge_graph_entity_merges',
                              'source_id=ANY(%s) OR target_id=ANY(%s)', 'merge_id',
                              (entity_ids, entity_ids), limit) if entity_ids else ([], False))
        truncated |= hit
        source_chunks = [dict(row) for row in c.execute("""SELECT document_id,document_version,
            count(*) AS chunks FROM knowledge_graph_source_chunks WHERE document_id=ANY(%s)
            GROUP BY document_id,document_version ORDER BY document_id,document_version""",
            (document_ids,)).fetchall()] if document_ids else []
    return {
        'schema_version': 1,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'filter': {'document_id': document_id},
        'limits': {'rows_per_table': limit, 'truncated': truncated},
        'redaction': {'omitted': ['task snapshot', 'outbox payload', 'model response text',
                                  'source chunk text', 'evidence quote text']},
        'tasks': tasks,
        'heads': heads,
        'evidence': evidence,
        'assertions': assertions,
        'entities': entities,
        'outbox': outbox,
        'budgets': budgets,
        'operations': operations,
        'reviews': reviews,
        'catalog_audits': catalog_audits,
        'entity_merges': merges,
        'source_chunk_counts': source_chunks,
    }
