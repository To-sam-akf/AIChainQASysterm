"""Bounded explicitly triggered graph jobs and public status projection."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from aika.dynamic_graph_models import GraphTaskIdentity


class GraphServiceUnavailable(RuntimeError):
    pass


PUBLIC_TASK_FIELDS = ('task_id', 'document_id', 'document_version', 'extractor_version',
                      'generation', 'status', 'failure_stage', 'error_code', 'retryable', 'counts')


def public_task(task):
    return {key: task[key] for key in PUBLIC_TASK_FIELDS if key in task}


class DynamicGraphService:
    def __init__(self, store, executor, *, extractor_version: str, workers=1, capacity=4, on_stop=lambda: None, on_close=lambda: None):
        if not extractor_version or workers < 1 or capacity < workers:
            raise ValueError('invalid graph worker configuration')
        self.store, self.executor, self.extractor_version = store, executor, extractor_version
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='dynamic-graph')
        self._slots = threading.BoundedSemaphore(capacity)
        self._lock = threading.RLock()
        self._jobs = {}
        self._closed = False
        self._on_stop, self._on_close = on_stop, on_close

    def status(self, document_id, version):
        identity = GraphTaskIdentity(document_id=document_id, document_version=version,
                                     extractor_version=self.extractor_version)
        try:
            return public_task(self.store.get_task(identity.task_id))
        except KeyError:
            if self.store.request_intent(document_id,version):
                return {'status':'failed','document_id':document_id,'document_version':version,
                        'failure_stage':'queued','error_code':'process_interrupted','retryable':True}
            return {'status': 'not_requested', 'document_id': document_id, 'document_version': version}

    def request(self, document_id, version):
        identity = GraphTaskIdentity(document_id=document_id, document_version=version,
                                     extractor_version=self.extractor_version)
        with self._lock:
            if self._closed:
                raise GraphServiceUnavailable('graph worker stopped')
            if identity.task_id in self._jobs:
                return self.status(document_id, version)
            if not self._slots.acquire(blocking=False):
                raise GraphServiceUnavailable('graph worker capacity exceeded')
            try:
                task = self.store.enqueue(identity)
                if task['status'] in ('ready', 'partial'):
                    self._slots.release()
                    return public_task(task)
                future = self._pool.submit(self.executor.run, identity.task_id)
                self._jobs[identity.task_id] = future
                future.add_done_callback(lambda result: self._complete(identity.task_id, result))
                return public_task(task)
            except BaseException:
                self._slots.release()
                raise

    def _complete(self, task_id, future):
        # Executor persists classified failures. Do not log provider exceptions.
        with self._lock:
            self._jobs.pop(task_id, None)
            self._slots.release()
        if not future.cancelled():
            future.exception()

    def shutdown(self):
        with self._lock:
            self._closed = True
        self._on_stop()
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._on_close()

    def candidates(self, document_id, version):
        identity = GraphTaskIdentity(document_id=document_id, document_version=version,
                                     extractor_version=self.extractor_version)
        return self.store.list_candidates(identity.task_id)

    def review(self, document_id, version, **review):
        identity = GraphTaskIdentity(document_id=document_id, document_version=version,
                                     extractor_version=self.extractor_version)
        with self._lock:
            if self._closed or identity.task_id in self._jobs:
                raise GraphServiceUnavailable('graph job is active or stopping')
            result = self.store.review_evidence(identity.task_id, **review)
        from aika.commit_notifications import sources_changed
        sources_changed()
        return result

    def recover(self):
        return self.store.mark_interrupted()

    def document_ready(self, document_id, version):
        """Called only after the text transaction commits; graph failure is independent."""
        with self.store.pool.connection() as c:
            row = c.execute('SELECT graph_requested FROM knowledge_versions WHERE document_id=%s AND version=%s',
                            (document_id, version)).fetchone()
        if not row or not row['graph_requested']:
            return
        identity = GraphTaskIdentity(document_id=document_id, document_version=version,
                                     extractor_version=self.extractor_version)
        try:
            self.store.enqueue(identity)
            self.request(document_id, version)
        except Exception:
            with self.store.pool.connection() as c, c.transaction():
                c.execute("UPDATE knowledge_versions SET graph_schedule_error='queue_unavailable' WHERE document_id=%s AND version=%s",
                          (document_id,version))
                c.execute("""UPDATE knowledge_graph_tasks SET status='failed',failure_stage='queued',
                    error_code='queue_unavailable',retryable=true WHERE task_id=%s AND status='queued'""",
                          (identity.task_id,))
