"""Opt-in graph service assembly. Does not migrate or issue model requests."""
from __future__ import annotations

import hashlib
import os
import threading

from aika.dynamic_graph_budget import GraphBudgetedCall, GraphCallLimits
from aika.dynamic_graph_execution import DynamicGraphExecutor
from aika.dynamic_graph_projection import Neo4jDynamicWriter
from aika.dynamic_graph_service import DynamicGraphService, GraphServiceUnavailable
from aika.dynamic_graph_store import DynamicGraphStore


def build_graph_service(source_store):
    if os.getenv('KNOWLEDGE_GRAPH_ENABLED', 'false').strip().lower() not in ('true', '1', 'yes'):
        return None
    # These settings deliberately have no fallback to the static graph credentials.
    required = ('KNOWLEDGE_GRAPH_NEO4J_URI', 'KNOWLEDGE_GRAPH_NEO4J_USER',
                'KNOWLEDGE_GRAPH_NEO4J_PASSWORD', 'KNOWLEDGE_GRAPH_NEO4J_DATABASE',
                'KNOWLEDGE_GRAPH_NAMESPACE', 'KNOWLEDGE_GRAPH_MAX_CALLS',
                'KNOWLEDGE_GRAPH_MAX_INPUT_CHARACTERS', 'KNOWLEDGE_GRAPH_MAX_OUTPUT_TOKENS',
                'KNOWLEDGE_GRAPH_CONTEXT_WINDOW')
    if any(not os.getenv(key, '').strip() for key in required):
        raise GraphServiceUnavailable('dynamic graph configuration incomplete')
    from aika.llm_client import OpenAICompatibleClient
    from neo4j import GraphDatabase
    # Extraction can use a smaller/cheaper model without changing research LLM settings.
    def setting(name, fallback):
        return os.getenv(name, '').strip() or os.getenv(fallback, '').strip()
    client = OpenAICompatibleClient(
        api_key=setting('KNOWLEDGE_GRAPH_LLM_API_KEY', 'LLM_API_KEY'),
        base_url=setting('KNOWLEDGE_GRAPH_LLM_BASE_URL', 'LLM_BASE_URL'),
        model=setting('KNOWLEDGE_GRAPH_LLM_MODEL', 'LLM_MODEL'),
        request_attempt_limit=1, max_retries=1)
    model_identity = hashlib.sha256((client.base_url + '\n' + client.model).encode()).hexdigest()
    limits = GraphCallLimits(model_identity=model_identity,
        max_calls=int(os.environ['KNOWLEDGE_GRAPH_MAX_CALLS']),
        max_input_characters=int(os.environ['KNOWLEDGE_GRAPH_MAX_INPUT_CHARACTERS']),
        max_output_tokens=int(os.environ['KNOWLEDGE_GRAPH_MAX_OUTPUT_TOKENS']),
        context_window=int(os.environ['KNOWLEDGE_GRAPH_CONTEXT_WINDOW']),
        context_margin=int(os.getenv('KNOWLEDGE_GRAPH_CONTEXT_MARGIN','1024')))
    client.max_tokens = limits.max_output_tokens
    stopped = threading.Event()
    def require_active():
        if stopped.is_set():
            raise GraphServiceUnavailable('graph service stopping')
    def provider(messages, output_tokens):
        require_active()
        if output_tokens != client.max_tokens:
            raise ValueError('frozen output limit mismatch')
        result = client.chat_messages(messages=messages, temperature=0, thinking_enabled=False)
        if result.finish_reason != 'stop':
            raise ValueError('incomplete graph model output')
        return result.content, result.usage
    store = DynamicGraphStore(source_store.pool)
    def load_batches(identity):
        with source_store.pool.connection() as c:
            rows = c.execute('''SELECT chunk_id,page,text FROM knowledge_graph_source_chunks
                WHERE document_id=%s AND document_version=%s ORDER BY chunk_id''',
                (identity.document_id, identity.document_version)).fetchall()
            return [dict(row, page=str(row['page'] or '')) for row in rows]
    from aika.dynamic_graph_models import DYNAMIC_RELATION_SIGNATURES
    allowed_predicates = tuple(dict.fromkeys(
        value.strip() for value in os.getenv('KNOWLEDGE_GRAPH_AUTO_ACCEPT_PREDICATES', '').split(',')
        if value.strip()))
    unsupported = [value for value in allowed_predicates if value not in DYNAMIC_RELATION_SIGNATURES]
    if unsupported:
        raise GraphServiceUnavailable('unsupported auto-accept predicate: ' + ', '.join(unsupported))
    auto_accept = os.getenv('KNOWLEDGE_GRAPH_AUTO_ACCEPT', 'true').strip().lower() in ('true', '1', 'yes')
    driver = GraphDatabase.driver(os.environ['KNOWLEDGE_GRAPH_NEO4J_URI'],
        auth=(os.environ['KNOWLEDGE_GRAPH_NEO4J_USER'], os.environ['KNOWLEDGE_GRAPH_NEO4J_PASSWORD']))
    try:
        writer = Neo4jDynamicWriter(driver, database=os.environ['KNOWLEDGE_GRAPH_NEO4J_DATABASE'],
                                    namespace=os.environ['KNOWLEDGE_GRAPH_NAMESPACE'])
        executor = DynamicGraphExecutor(store, writer, load_batches=load_batches,
            budgeted_call_factory=lambda task_id, generation: GraphBudgetedCall(
                store, task_id, generation, limits, provider), require_active=require_active,
            auto_accept=auto_accept,
            auto_accept_predicates=allowed_predicates or None)
        service = DynamicGraphService(store, executor, extractor_version='dynamic-graph-v3',
            on_stop=stopped.set, on_close=driver.close)
        return service
    except BaseException:
        driver.close()
        raise
