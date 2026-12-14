"""Isolated extraction probe using the same durable graph budget/extraction path."""
from __future__ import annotations

import hashlib
import time

from aika.dynamic_graph_budget import GraphBudgetedCall
from aika.dynamic_graph_extraction import ExtractionBatch,ExtractionSnapshot,extract_snapshot
from aika.dynamic_graph_models import GraphTaskIdentity


def probe_sample(store,sample,*,provider,limits,extractor_version='dynamic-graph-v3'):
    identity=GraphTaskIdentity(document_id=sample['document_id'],document_version=sample['version'],extractor_version=extractor_version)
    chunks=tuple(ExtractionBatch.model_validate(row) for row in sample['chunks'])
    digest=hashlib.sha256('\n'.join(row.text for row in chunks).encode()).hexdigest()
    with store.pool.connection() as c,c.transaction():
        existing=c.execute('SELECT content_hash FROM knowledge_versions WHERE document_id=%s AND version=%s',
                           (identity.document_id,identity.document_version)).fetchone()
        if existing and existing['content_hash']!=digest:
            raise ValueError('probe refuses changed version content')
        c.execute('''INSERT INTO knowledge_documents(document_id,title,source_type,active_version,status)
            VALUES (%s,'isolated graph probe','text',%s,'ready') ON CONFLICT(document_id)
            DO UPDATE SET active_version=EXCLUDED.active_version''',(identity.document_id,identity.document_version))
        c.execute('''INSERT INTO knowledge_versions(document_id,version,content_hash) VALUES (%s,%s,%s)
            ON CONFLICT(document_id,version) DO NOTHING''',(identity.document_id,identity.document_version,digest))
        for chunk in chunks:
            c.execute('''INSERT INTO rag_chunks(chunk_id,report_id,kind,page,text)
                VALUES (%s,%s,'user_knowledge',%s,%s) ON CONFLICT(chunk_id) DO NOTHING''',
                (chunk.chunk_id,identity.document_id,chunk.page,chunk.text))
    store.enqueue(identity)
    existing=store.get_task(identity.task_id)
    started=time.monotonic()
    if existing['snapshot'] is not None:
        snapshot=ExtractionSnapshot.model_validate(existing['snapshot'])
    else:
        task=store.claim(identity.task_id)
        call=GraphBudgetedCall(store,identity.task_id,task['generation'],limits,provider)
        try:
            snapshot=extract_snapshot(identity,chunks,call=call)
            store.save_snapshot(snapshot,task['generation'])
        except Exception:
            store.fail_task(identity.task_id,task['generation'],'extracting','extraction_failed',retryable=False)
            raise
    with store.pool.connection() as c:
        budget=c.execute('SELECT calls_reserved FROM knowledge_graph_budgets WHERE task_id=%s',(identity.task_id,)).fetchone()
        usages=c.execute('SELECT usage FROM knowledge_graph_operations WHERE task_id=%s',(identity.task_id,)).fetchall()
    tokens=[row['usage'].get('total_tokens') if row['usage'] else None for row in usages]
    return dict(sample_id=sample['sample_id'],status='partial',snapshot=snapshot.model_dump(mode='json'),
        physical_calls=budget['calls_reserved'] if budget else 0,
        total_tokens=sum(tokens) if tokens and all(value is not None for value in tokens) else None,
        elapsed_seconds=time.monotonic()-started)
