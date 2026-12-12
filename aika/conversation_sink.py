"""One synchronous, bounded-lifetime task sink with explicit failure propagation."""
import threading
import time

from aika.research_errors import persistence_error
from aika.research_operations import ExecutionStopped
from aika.task_lifecycle import require_execution_active


class TaskEventSink:
    def __init__(self, store, cid, tid, research=None, *, clock=time.monotonic):
        self.store, self.cid, self.tid, self.research = store, cid, tid, research
        self.clock = clock
        self.lock = threading.RLock()
        self.pending = []
        self.last_flush = clock()
        self.failure = None
        self._failed_pending = None
        self.rejected_fragments = self.rejected_characters = 0
        self.frozen = False
        self.pending_identity = None
        self.accepted_fragments = self.accepted_characters = 0
        self.committed_fragments = self.committed_characters = 0
        self.accepted_by_generation = {}
        self.confirmed_last_seq = self.confirmed_answer_characters = None

    def _check(self):
        if self.failure is not None:
            raise self.failure
        require_execution_active()
        if self.research:
            self.research.require_active()
        elif self.cid in self.store.execution_disabled:
            from aika.research_errors import ResearchPersistenceError
            raise ResearchPersistenceError(kind='write')
        elif self.store.task(self.cid, self.tid)['status'] not in {'pending', 'running'}:
            raise ExecutionStopped('stale_attempt', '任务已终止，拒绝迟到片段')

    def _failed(self, error, incoming=None):
        if incoming and incoming.get('type') == 'answer_delta':
            self.rejected_fragments += 1
            self.rejected_characters += len(incoming.get('content', ''))
        failure = error if isinstance(error, ExecutionStopped) else persistence_error(error)
        frozen = self.frozen or getattr(getattr(self, 'delivery_adapter', None), 'frozen', False)
        if (frozen and isinstance(failure, ExecutionStopped)
                and (self.failure is None or isinstance(self.failure, ExecutionStopped))):
            # Shutdown owns this already accepted tail. A cancelled producer
            # cannot clear it or poison the private, deadline-limited flush.
            self.report_tail()
            self.store.observe_execution_failure(self.cid, self.tid,
                self.research.attempt_id if self.research else None, failure.kind,
                pending_fragments=len(self.pending), pending_characters=sum(map(len, self.pending)),
                rejected_fragments=self.rejected_fragments, rejected_characters=self.rejected_characters,
                count_scope='sink_fragments')
            raise failure
        if (self.failure is None or failure.kind == 'commit_unknown'
                or isinstance(self.failure, ExecutionStopped) and not isinstance(failure, ExecutionStopped)):
            self.failure = failure
        if self._failed_pending is None:
            self._failed_pending = (len(self.pending), sum(map(len, self.pending)))
        attempt = self.research.attempt_id if self.research else None
        self.store.observe_execution_failure(self.cid, self.tid, attempt, self.failure.kind,
            pending_fragments=self._failed_pending[0], pending_characters=self._failed_pending[1],
            rejected_fragments=self.rejected_fragments, rejected_characters=self.rejected_characters,
            count_scope='sink_fragments')
        if isinstance(self.failure, ExecutionStopped):
            # The counters above describe the deliberately discarded tail.
            self.pending.clear()
        elif self.research:
            self.research.persistence_failed(self.failure)
        if self.failure is error:
            raise self.failure
        raise self.failure from error

    def _flush(self):
        self._check()
        if self.pending:
            event = {'type': 'answer_delta', 'content': ''.join(self.pending)}
            if self.pending_identity:
                event.update(self.pending_identity)
            if self.research:
                saved = self.research.event(event)
            else:
                saved = self.store.update_task(self.cid, self.tid, event=event)
                if saved['status'] not in {'pending', 'running'}:
                    raise ExecutionStopped('stale_attempt', '任务已终止，拒绝迟到片段')
            if saved is not None:
                self.confirmed_last_seq = max((e.get('seq', 0) for e in saved.get('events', [])), default=0)
                self.confirmed_answer_characters = len(saved.get('answer', ''))
            self.committed_fragments += len(self.pending)
            self.committed_characters += sum(map(len, self.pending))
            self.pending.clear()
            self.pending_identity = None
        self.last_flush = self.clock()

    def flush(self):
        with self.lock:
            try:
                self._flush()
            except Exception as exc:
                self._failed(exc)

    def abort(self, error):
        with self.lock:
            self._failed(error)

    def report_tail(self):
        with self.lock:
            attempt = self.research.attempt_id if self.research else None
            counts = dict(accepted_fragments=self.accepted_fragments,
                accepted_characters=self.accepted_characters,
                sink_committed_fragments=self.committed_fragments,
                sink_committed_characters=self.committed_characters,
                pending_fragments=len(self.pending), pending_characters=sum(map(len, self.pending)),
                rejected_fragments=self.rejected_fragments, rejected_characters=self.rejected_characters,
                confirmed_last_seq=self.confirmed_last_seq,
                confirmed_answer_characters=self.confirmed_answer_characters,
                shutdown_flush_incomplete=bool(getattr(getattr(self, 'lifecycle', None), 'flush_incomplete', False)),
                count_scope='sink_fragments', upstream_tail='unknown', durable=False)
            if self.research:
                received = self.research.stream_observation()
                counts['model_stream_received'] = received
                counts['not_accepted_characters'] = {generation: max(0,
                    value['characters'] - self.accepted_by_generation.get(generation, 0))
                    for generation, value in received.items()}
            self.store.observe_stream_tail(self.cid, self.tid, attempt, **counts)
            import logging
            import json
            logging.getLogger(__name__).info('stream_tail task_id=%s counts=%s', self.tid,
                json.dumps(counts, sort_keys=True))
            return counts

    def flush_on_shutdown(self):
        with self.lock:
            if self.pending:
                self.flush()

    def __call__(self, event):
        with self.lock:
            accepted = False
            identity_rejected = False
            try:
                if self.frozen:
                    raise ExecutionStopped('cancelled', '服务关闭，停止接受新片段')
                self._check()
                if self.research:
                    try:
                        event = self.research.bind_event(event)
                    except ExecutionStopped:
                        identity_rejected = True
                        raise
                if event['type'] == 'answer_delta':
                    identity = {key: event[key] for key in ('attempt_id', 'generation_id') if key in event}
                    if self.pending and identity != self.pending_identity:
                        raise ExecutionStopped('stale_attempt', '不同 generation 的缓冲不能合并')
                    self.pending_identity = identity
                    self.pending.append(event.get('content', ''))
                    self.accepted_fragments += 1
                    self.accepted_characters += len(event.get('content', ''))
                    generation = event.get('generation_id', 'unknown')
                    self.accepted_by_generation[generation] = self.accepted_by_generation.get(generation, 0) + len(event.get('content', ''))
                    accepted = True
                    if self.clock() - self.last_flush >= .25:
                        self._flush()
                else:
                    self._flush()
                    if self.research:
                        self.research.event(event)
                    else:
                        self.store.update_task(self.cid, self.tid, event=event)
            except Exception as exc:
                if identity_rejected:
                    if event.get('type') == 'answer_delta':
                        self.rejected_fragments += 1
                        self.rejected_characters += len(event.get('content', ''))
                    self.report_tail()
                    raise
                self._failed(exc, None if accepted else event)
