"""Durable physical-call reservations for graph jobs without conversation state."""
from __future__ import annotations

import hashlib
import json

from psycopg.types.json import Jsonb

from aika.dynamic_graph_models import Contract
from pydantic import Field


class GraphBudgetBlocked(ValueError):
    pass


class GraphCallLimits(Contract):
    model_identity: str = Field(min_length=1)
    max_calls: int = Field(ge=0)
    max_input_characters: int = Field(ge=0)
    max_output_tokens: int = Field(gt=0)
    context_window: int | None = Field(default=None,gt=0)
    context_margin: int = Field(default=1024,ge=0)


class GraphBudgetedCall:
    """Provider must issue exactly one physical request with no internal retries.

    Provider signature: (messages, max_output_tokens) -> (text, usage). A durable
    reservation is never refunded for exceptions or an unknown provider outcome.
    Cached results are only read while their document version remains active.
    """
    def __init__(self, store, task_id: str, generation: int, limits: GraphCallLimits, provider):
        self.store, self.task_id, self.generation = store, task_id, generation
        self.limits, self.provider = limits, provider

    def __call__(self, messages, operation_key):
        raw = json.dumps(messages, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        # UTF-8 bytes provide a deliberately conservative text-token estimate;
        # hidden provider framing is covered by the explicitly frozen margin.
        # This is not a claim of exact tokenizer measurement.
        if self.limits.context_window is not None and (
            len(raw.encode('utf-8'))+self.limits.max_output_tokens+self.limits.context_margin>self.limits.context_window
        ):
            raise GraphBudgetBlocked('graph model context limit exceeded before physical request')
        request_hash = hashlib.sha256(json.dumps({
            'messages': messages, 'model': self.limits.model_identity,
            'max_output_tokens': self.limits.max_output_tokens,
        }, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        cached = self.reserve(operation_key, request_hash, len(raw))
        if cached is not None:
            return cached
        try:
            text, usage = self.provider(messages, self.limits.max_output_tokens)
            if not isinstance(text, str) or not text.strip():
                raise ValueError('empty graph model output')
            # Persist only standard numeric counters, not arbitrary provider fields.
            safe_usage = {key: value for key, value in (usage or {}).items()
                          if key in ('prompt_tokens', 'completion_tokens', 'total_tokens')
                          and type(value) is int and value >= 0}
            self.settle(operation_key, request_hash, text, safe_usage or None)
            return text
        except Exception:
            self.mark_unknown(operation_key)
            raise

    def reserve(self, key, request_hash, input_characters):
        if not key.startswith(self.task_id + ':'):
            raise GraphBudgetBlocked('operation belongs to another graph task')
        with self.store.pool.connection() as c, c.transaction():
            self.store._lock_source(c, self.task_id, self.generation)
            c.execute('''INSERT INTO knowledge_graph_budgets
                (task_id,model_identity,max_calls,max_input_characters,max_output_tokens,context_window,context_margin)
                VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(task_id) DO NOTHING''',
                (self.task_id, self.limits.model_identity, self.limits.max_calls,
                 self.limits.max_input_characters, self.limits.max_output_tokens,self.limits.context_window,self.limits.context_margin))
            budget = c.execute('SELECT * FROM knowledge_graph_budgets WHERE task_id=%s FOR UPDATE',
                               (self.task_id,)).fetchone()
            if any(budget[key] != value for key, value in self.limits.model_dump().items()):
                raise GraphBudgetBlocked('frozen graph model budget changed')
            previous = c.execute('SELECT * FROM knowledge_graph_operations WHERE operation_key=%s', (key,)).fetchone()
            if previous:
                if previous['request_hash'] != request_hash or previous['task_id'] != self.task_id:
                    raise GraphBudgetBlocked('operation input changed')
                if previous['status'] != 'succeeded':
                    raise GraphBudgetBlocked('operation outcome unknown; automatic repetition refused')
                return previous['response_text']
            if (budget['calls_reserved'] >= budget['max_calls'] or
                    budget['input_characters_reserved'] + input_characters > budget['max_input_characters']):
                raise GraphBudgetBlocked('graph extraction budget exhausted')
            c.execute('''UPDATE knowledge_graph_budgets SET calls_reserved=calls_reserved+1,
                input_characters_reserved=input_characters_reserved+%s WHERE task_id=%s''',
                (input_characters, self.task_id))
            c.execute('''INSERT INTO knowledge_graph_operations
                (operation_key,task_id,generation,request_hash,status) VALUES (%s,%s,%s,%s,'reserved')''',
                (key, self.task_id, self.generation, request_hash))
            return None

    def settle(self, key, request_hash, text, usage):
        with self.store.pool.connection() as c, c.transaction():
            self.store._lock_source(c, self.task_id, self.generation)
            row = c.execute('''UPDATE knowledge_graph_operations SET status='succeeded',
                response_text=%s,usage=%s,settled_at=now() WHERE operation_key=%s
                AND task_id=%s AND generation=%s AND request_hash=%s AND status='reserved'
                RETURNING operation_key''', (text, Jsonb(usage), key, self.task_id, self.generation, request_hash)).fetchone()
            if not row:
                raise GraphBudgetBlocked('graph operation no longer active')

    def mark_unknown(self, key):
        # This audit settlement is safe even if the source was meanwhile revoked.
        with self.store.pool.connection() as c, c.transaction():
            c.execute('''UPDATE knowledge_graph_operations SET status='unknown',settled_at=now()
                WHERE operation_key=%s AND task_id=%s AND generation=%s AND status='reserved' ''',
                (key, self.task_id, self.generation))
