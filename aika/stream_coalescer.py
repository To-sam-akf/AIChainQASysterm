"""Optional task-local buffering before the unchanged durable 250ms sink.

The deadline belongs to the oldest fragment, not the most recent arrival.
Only the sink commits; this layer never acknowledges durability.
"""
from contextvars import copy_context
import os
import threading
import time

from aika.research_operations import ExecutionStopped
from aika.task_lifecycle import current_lifecycle, require_execution_active


def coalescing_enabled(environment=None):
    env = os.environ if environment is None else environment
    value = str(env.get('AIKA_STREAM_COALESCE_ENABLED', 'false')).lower()
    if value not in {'true', 'false', '1', '0'}:
        from aika.qa_config import QAConfigurationError
        raise QAConfigurationError('AIKA_STREAM_COALESCE_ENABLED must be true or false')
    return value in {'true', '1'}


def task_delivery_sink(store, cid, tid, research=None):
    from aika.conversation_sink import TaskEventSink
    sink = TaskEventSink(store, cid, tid, research)
    return StreamCoalescer(sink) if coalescing_enabled() else sink


class StreamCoalescer:
    coalescing = True
    max_characters = 64
    max_seconds = .1

    def __init__(self, sink, *, clock=time.monotonic):
        self.sink = sink
        sink.delivery_adapter = self
        self.lock = sink.lock
        self.condition = threading.Condition(self.lock)
        self.clock = clock
        self.fragments = []
        self.characters = 0
        self.identity = None
        self.context = None
        self.deadline = None
        self.thread = None
        self.closed = self.frozen = False
        self.accepted_fragments = self.accepted_characters = 0
        self.emitted_fragments = self.emitted_characters = self.emitted_events = 0
        self.rejected_fragments = self.rejected_characters = 0
        self.timer_emissions = 0
        self.max_timer_overshoot_seconds = 0

    @property
    def failure(self):
        return self.sink.failure

    @property
    def pending(self):
        with self.lock:
            return self.fragments + self.sink.pending

    def _check(self):
        if self.failure is not None:
            raise self.failure
        require_execution_active()
        if self.frozen or self.closed:
            raise ExecutionStopped('cancelled', '合并层已停止接受新片段')

    def _start_timer(self):
        if self.thread is not None:
            return
        thread = threading.Thread(target=self._timer, name='aika-stream-coalescer', daemon=False)
        scope = current_lifecycle.get()
        if scope:
            scope.start_thread(thread)
        else:
            thread.start()
        self.thread = thread

    def _emit(self):
        if not self.fragments:
            return
        event = {'type': 'answer_delta', 'content': ''.join(self.fragments), **self.identity}
        accepted_before = self.sink.accepted_fragments
        def deliver():
            # Move the callback's original disk activity check to each merged
            # event; keep it in addition to the sink's own activity check.
            if self.sink.research:
                self.sink.research.require_active()
            self.sink(event)
        try:
            self.context.run(deliver)
        except Exception as exc:
            if self.failure is None:
                self.sink.abort(exc)
            raise
        finally:
            # Acceptance transfers ownership even if the following automatic
            # sink flush is cancelled. Shutdown must never append it twice.
            if self.sink.accepted_fragments > accepted_before:
                self.emitted_fragments += len(self.fragments)
                self.emitted_characters += self.characters
                self.emitted_events += 1
                self.fragments.clear()
                self.characters = 0
                self.identity = self.context = self.deadline = None
                self.condition.notify_all()

    def _timer(self):
        with self.condition:
            while not self.closed and not self.frozen and self.failure is None:
                if self.deadline is None:
                    # Also observes lifecycle freezing without taking its lock.
                    self.condition.wait(self.max_seconds)
                    continue
                remaining = self.deadline - self.clock()
                if remaining > 0:
                    self.condition.wait(remaining)
                    continue
                self.max_timer_overshoot_seconds = max(self.max_timer_overshoot_seconds, -remaining)
                try:
                    self._emit()
                    self.timer_emissions += 1
                except Exception as exc:
                    # The producer must observe this failure at its next call or
                    # explicit flush. No background retry of an unknown write.
                    if self.failure is None:
                        try:
                            self.sink.abort(exc)
                        except Exception:
                            pass
                    return

    def __call__(self, event):
        with self.condition:
            try:
                self._check()
                if self.sink.research:
                    event = self.sink.research.bind_event(event)
            except Exception:
                if event.get('type') == 'answer_delta':
                    self.rejected_fragments += 1
                    self.rejected_characters += len(event.get('content', ''))
                raise
            if event.get('type') != 'answer_delta':
                self.flush()
                return self.sink(event)
            identity = {k: event[k] for k in ('attempt_id', 'generation_id') if k in event}
            if self.fragments and self.identity != identity:
                # Commit/check the old identity before accepting a new one.
                self._emit()
            self._start_timer()
            if not self.fragments:
                self.identity = identity
                self.context = copy_context()
                self.deadline = self.clock() + self.max_seconds
            content = event.get('content', '')
            self.fragments.append(content)
            self.characters += len(content)
            self.accepted_fragments += 1
            self.accepted_characters += len(content)
            if self.characters >= self.max_characters or self.clock() >= self.deadline:
                self._emit()
            self.condition.notify_all()

    def flush(self):
        with self.condition:
            if self.failure is not None:
                raise self.failure
            self._emit()
            self.sink.flush()

    def flush_on_shutdown(self):
        # The lifecycle flusher has its own deadline/context. Do not restore
        # the stopped producer context while submitting its accepted tail.
        with self.condition:
            if self.fragments:
                self.context = copy_context()
            self.flush()

    def abort(self, error):
        with self.condition:
            try:
                self.sink.abort(error)
            finally:
                self.condition.notify_all()

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
            thread = self.thread
        if thread is not None and thread is not threading.current_thread():
            thread.join()

    def report_tail(self):
        with self.lock:
            self.sink.lifecycle = getattr(self, 'lifecycle', None)
            counts = self.sink.report_tail()
            counts['adapter'] = dict(accepted_fragments=self.accepted_fragments,
                accepted_characters=self.accepted_characters,
                emitted_raw_fragments=self.emitted_fragments,
                emitted_characters=self.emitted_characters, emitted_events=self.emitted_events,
                pending_fragments=len(self.fragments), pending_characters=self.characters,
                rejected_fragments=self.rejected_fragments, rejected_characters=self.rejected_characters,
                timer_emissions=self.timer_emissions,
                max_timer_overshoot_seconds=self.max_timer_overshoot_seconds,
                count_scope='raw_fragments', durable=False)
            sink = self.sink
            sink.store.observe_stream_tail(sink.cid, sink.tid,
                sink.research.attempt_id if sink.research else None, **counts)
            attempt = sink.research.attempt_id if sink.research else None
            observed = sink.store.execution_observation(sink.cid, sink.tid, attempt)
            if observed:
                sink.store.observe_execution_failure(sink.cid, sink.tid, attempt, observed['kind'],
                    adapter_pending_fragments=len(self.fragments),
                    adapter_pending_characters=self.characters, adapter_count_scope='raw_fragments')
            import json
            import logging
            logging.getLogger(__name__).info('stream_adapter_tail task_id=%s counts=%s',
                sink.tid, json.dumps(counts['adapter'], sort_keys=True))
            return counts
