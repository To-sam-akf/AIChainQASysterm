"""Explicit synchronous job body for a bounded background worker.

Construction and read APIs never execute jobs. Model calls must be supplied by a
persistent budgeted executor, not a raw provider client.
"""
from __future__ import annotations

from aika.dynamic_graph_extraction import ExtractionBatch, ExtractionSnapshot, extract_snapshot
from aika.dynamic_graph_models import GraphTaskIdentity
from aika.dynamic_graph_projection import ProjectionPayload
from aika.dynamic_graph_store import GraphTaskConflict


class DynamicGraphExecutor:
    def __init__(self, store, writer, *, load_batches, budgeted_call=None, budgeted_call_factory=None,
                 require_active=lambda: None, auto_accept=False, auto_accept_predicates=None):
        self.store, self.writer = store, writer
        self.load_batches, self.budgeted_call = load_batches, budgeted_call
        self.budgeted_call_factory = budgeted_call_factory
        self.require_active = require_active
        self.auto_accept = auto_accept
        self.auto_accept_predicates = auto_accept_predicates

    def run(self, task_id: str):
        self.require_active()
        # A remote commit may already exist. Reuse its original generation and
        # payload instead of claiming a new generation or rerunning extraction.
        pending = self.store.resumable_outbox(task_id)
        if pending:
            return self.deliver(ProjectionPayload.model_validate(pending['payload']))
        task = self.store.claim(task_id)
        generation = task['generation']
        stage = 'extracting'
        try:
            identity = GraphTaskIdentity(document_id=task['document_id'],
                document_version=task['document_version'], extractor_version=task['extractor_version'])
            if task['snapshot']:
                snapshot = ExtractionSnapshot.model_validate(task['snapshot'])
                if snapshot.identity != identity:
                    raise ValueError('stored extraction identity mismatch')
            else:
                self.require_active()
                batches = tuple(ExtractionBatch.model_validate(row) for row in self.load_batches(identity))
                call = (self.budgeted_call_factory(task_id, generation)
                        if self.budgeted_call_factory else self.budgeted_call)
                if call is None:
                    raise ValueError('durable budgeted extraction caller required')
                snapshot = extract_snapshot(identity, batches, call=call)
                self.require_active()
                self.store.save_snapshot(snapshot, generation)
            stage = 'resolving'
            self.require_active()
            self.store.persist_candidates(task_id, generation, auto_accept=self.auto_accept,
                auto_accept_predicates=self.auto_accept_predicates)
            payload = self.store.build_projection(task_id, generation, self.writer.namespace)
            self.store.prepare_outbox(payload)
        except GraphTaskConflict:
            self.store.mark_superseded(task_id,generation)
            raise
        except Exception:
            try:
                self.store.fail_task(task_id, generation, stage,
                    'extraction_failed' if stage == 'extracting' else 'resolution_failed', retryable=True)
            except GraphTaskConflict:
                self.store.mark_superseded(task_id,generation)
            raise
        return self.deliver(payload)

    def deliver(self, payload):
        self.require_active()
        try:
            self.store.begin_delivery(payload)
            receipt = self.writer.write(payload)
            receipt.verify(payload)
            self.require_active()
            self.store.confirm_projection(payload, receipt)
            return self.store.get_task(payload.identity.task_id)
        except GraphTaskConflict:
            self.store.mark_superseded(payload.identity.task_id,payload.generation)
            raise
        except Exception:
            try:
                self.store.fail_task(payload.identity.task_id, payload.generation, 'writing',
                                     'graph_unavailable', retryable=True)
            except GraphTaskConflict:
                self.store.mark_superseded(payload.identity.task_id,payload.generation)
            raise
