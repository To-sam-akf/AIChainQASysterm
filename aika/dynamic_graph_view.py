"""Read-only unified graph view: curated CSV plus accepted dynamic relations.

The curated CSV files and the static Neo4j namespace stay untouched. This module
only projects the currently confirmed, accepted, non-revoked dynamic relations
into the same row shape used by ``LocalKnowledgeGraph`` so the existing graph
explorer can show uploaded-document knowledge without a second UI.
"""
from __future__ import annotations

import os
from typing import Any

from aika.dynamic_graph_models import normalized_name
from aika.frontend_data import LocalKnowledgeGraph

DEFAULT_VIEW_LIMIT = 5000
TRUE_VALUES = {'1', 'true', 'yes', 'on', 'enabled'}


def dynamic_view_enabled() -> bool:
    """Opt-in switch; defaults to following the dynamic graph service switch."""
    value = os.getenv('KNOWLEDGE_GRAPH_VIEW_ENABLED')
    if value is None or not value.strip():
        value = os.getenv('KNOWLEDGE_GRAPH_ENABLED', 'false')
    return value.strip().casefold() in TRUE_VALUES


def _relation_rows(store, limit: int) -> list[dict[str, Any]]:
    # One row per assertion; repeated evidence remains available through the
    # dynamic QA reader and PostgreSQL audit tables, not duplicated in the view.
    query = '''SELECT DISTINCT ON (a.assertion_id)
        a.assertion_id,a.predicate,a.polarity,a.valid_from,a.valid_to,a.disclosed_at,
        s.entity_id AS subject_id,s.canonical_name AS subject_name,s.entity_type AS subject_type,
        o.entity_id AS object_id,o.canonical_name AS object_name,o.entity_type AS object_type,
        e.evidence_id,e.document_id,e.document_version,e.chunk_id,e.page,
        e.span_start,e.span_end,ch.text AS chunk_text,d.title AS document_title
        FROM knowledge_graph_heads h
        JOIN knowledge_graph_tasks t ON t.task_id=h.active_task_id
        JOIN knowledge_graph_outbox b ON b.task_id=t.task_id
             AND b.generation=h.active_generation AND b.status='confirmed'
        JOIN knowledge_graph_evidence e ON e.task_id=t.task_id
             AND NOT e.revoked AND e.review_status='accepted'
        JOIN knowledge_graph_assertions a ON a.assertion_id=e.assertion_id
             AND a.review_status='accepted'
        JOIN knowledge_graph_entities s ON s.entity_id=a.subject_id AND s.resolution_status='resolved'
        JOIN knowledge_graph_entities o ON o.entity_id=a.object_id AND o.resolution_status='resolved'
        JOIN knowledge_documents d ON d.document_id=t.document_id AND d.deleted_at IS NULL
        JOIN knowledge_graph_source_chunks ch ON ch.chunk_id=e.chunk_id
             AND ch.document_id=e.document_id
        WHERE NOT h.revoked AND a.polarity='supports'
        ORDER BY a.assertion_id,e.evidence_id LIMIT %s'''
    with store.pool.connection() as connection:
        connection.execute("SELECT set_config('statement_timeout','5000',true)")
        return [dict(row) for row in connection.execute(query, (limit,)).fetchall()]


def _project(rows: list[dict[str, Any]]) -> dict[str, Any]:
    entities: dict[tuple[str, str], dict[str, str]] = {}
    relations: list[dict[str, str]] = []
    for row in rows:
        start, end = int(row['span_start']), int(row['span_end'])
        quote = str(row.get('chunk_text') or '')[start:end]
        if not quote.strip():
            # A stored view without the exact quote is not usable evidence.
            continue
        for prefix in ('subject', 'object'):
            entity_type = str(row[f'{prefix}_type'])
            name = str(row[f'{prefix}_name'])
            entities.setdefault((entity_type, name), {
                'entity_id': str(row[f'{prefix}_id']),
                'type': entity_type,
                'name': name,
                'normalized_name': normalized_name(name),
                'properties': '{"origin":"dynamic"}',
                'source_report_ids': '[]',
                'review_status': 'accepted',
                'is_core_company': 'false',
            })
        relations.append({
            'relation_id': str(row['assertion_id']),
            'head_type': str(row['subject_type']),
            'head_name': str(row['subject_name']),
            'relation': str(row['predicate']),
            'tail_type': str(row['object_type']),
            'tail_name': str(row['object_name']),
            'evidence': quote,
            'source_report_id': str(row['document_id']),
            'source_title': str(row.get('document_title') or ''),
            'page': str(row.get('page') or ''),
            'section': '',
            'source_tier': 'dynamic',
            'confidence': '',
            'review_status': 'accepted',
            'origin': 'dynamic',
            'document_version': str(row.get('document_version') or ''),
        })
    return {'entities': list(entities.values()), 'relations': relations}


def load_dynamic_view(store, *, limit: int = DEFAULT_VIEW_LIMIT) -> dict[str, Any]:
    """Return projected rows and a safe state; never raise into the graph API."""
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 20000:
        raise ValueError('dynamic graph view limit outside bounds')
    try:
        projected = _project(_relation_rows(store, limit))
        return {
            **projected,
            'state': {'enabled': True, 'state': 'available',
                      'entities': len(projected['entities']),
                      'relations': len(projected['relations'])},
        }
    except Exception:
        # A missing migration or unavailable database must not hide curated data.
        return {
            'entities': [], 'relations': [],
            'state': {'enabled': True, 'state': 'unavailable',
                      'entities': 0, 'relations': 0},
        }


def merge_graph_view(base: LocalKnowledgeGraph, view: dict[str, Any]) -> LocalKnowledgeGraph:
    """Merge dynamic rows after curated rows, deduplicating by semantic identity."""
    entity_keys = {(row.get('type', ''), row.get('name', '')) for row in base.entities}
    entities = list(base.entities)
    for row in view.get('entities', []):
        key = (row.get('type', ''), row.get('name', ''))
        if key not in entity_keys:
            entity_keys.add(key)
            entities.append(row)
    relation_keys = {
        (row.get('head_type', ''), row.get('head_name', ''), row.get('relation', ''),
         row.get('tail_type', ''), row.get('tail_name', ''))
        for row in base.relations
    }
    relations = list(base.relations)
    for row in view.get('relations', []):
        key = (row.get('head_type', ''), row.get('head_name', ''), row.get('relation', ''),
               row.get('tail_type', ''), row.get('tail_name', ''))
        if key not in relation_keys:
            relation_keys.add(key)
            relations.append(row)
    return LocalKnowledgeGraph(entities, relations, dynamic_state=dict(view.get('state') or {}))


def graph_with_dynamic_view(base: LocalKnowledgeGraph, store) -> LocalKnowledgeGraph:
    """Merge the optional dynamic overlay; a disabled/missing store degrades safely."""
    if not dynamic_view_enabled():
        return LocalKnowledgeGraph(list(base.entities), list(base.relations),
                                   dynamic_state={'enabled': False, 'state': 'disabled',
                                                  'entities': 0, 'relations': 0})
    if store is None:
        return LocalKnowledgeGraph(list(base.entities), list(base.relations),
                                   dynamic_state={'enabled': True, 'state': 'unavailable',
                                                  'entities': 0, 'relations': 0})
    view = load_dynamic_view(store)
    return merge_graph_view(base, view)
