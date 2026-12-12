"""Bounded, process-local readers for durable SSE replay (never execution).

Cancellation detaches a waiter. A running thread owns its slot until it returns;
cancelled queue entries still occupy the physical queue until a worker drains it.
"""
from __future__ import annotations

import os
import queue
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Callable


class SSEBusy(RuntimeError):
    pass


@dataclass(frozen=True)
class SSEConfig:
    workers: int = 2
    queue_capacity: int = 4
    max_connections: int = 8
    heartbeat_seconds: float = 1.0
    poll_seconds: float = 0.1
    catchup_seconds: float = 1.0
    notifications_enabled: bool = True
    wait_timeout_seconds: float = 30.0
    retry_after_seconds: int = 1

    @classmethod
    def from_env(cls, environment=None):
        import math
        env = os.environ if environment is None else environment
        defaults = cls()
        values = {}
        for name in cls.__dataclass_fields__:
            default = getattr(defaults, name)
            try:
                raw = env.get('AIKA_SSE_' + name.upper(), default)
                if isinstance(default, bool):
                    if str(raw).lower() not in {"true", "false", "1", "0"}:
                        raise ValueError()
                    values[name] = str(raw).lower() in {"true", "1"}
                    continue
                value = type(default)(raw)
                if not math.isfinite(value) or value <= 0:
                    raise ValueError()
            except (ValueError, TypeError, OverflowError):
                from aika.qa_config import QAConfigurationError
                raise QAConfigurationError('AIKA_SSE_' + name.upper() + ' must be positive and finite') from None
            values[name] = value
        return cls(**values)


class ConnectionLease:
    def __init__(self, pool):
        self.pool = pool
        self.closed = False

    def close(self):
        with self.pool._lock:
            if not self.closed:
                self.closed = True
                self.pool._connections -= 1


class SSEWorkerPool:
    def __init__(self, config=None):
        self.config = config or SSEConfig.from_env()
        # Queue(0) means unbounded, hence positive validation even for injections.
        if min(self.config.workers, self.config.queue_capacity, self.config.max_connections) <= 0:
            raise ValueError('SSE capacities must be positive')
        self._queue = queue.Queue(maxsize=self.config.queue_capacity)
        self._lock = threading.Lock()
        self._closing = threading.Event()
        self._connections = self._running = self._submitted = self._completed = 0
        self._threads = [threading.Thread(target=self._worker, name=f'aika-sse-{i}', daemon=True)
                         for i in range(self.config.workers)]
        for thread in self._threads:
            thread.start()

    @property
    def closing(self):
        return self._closing.is_set()

    def connect(self):
        with self._lock:
            if self.closing or self._connections >= self.config.max_connections:
                raise SSEBusy('SSE reader capacity exhausted')
            self._connections += 1
        return ConnectionLease(self)

    def submit(self, function: Callable):
        future = Future()
        with self._lock:
            if self.closing:
                raise SSEBusy('SSE readers are shutting down')
            try:
                self._queue.put_nowait((future, function))
            except queue.Full:
                raise SSEBusy('SSE reader queue exhausted') from None
            self._submitted += 1
        return future

    def stats(self):
        with self._lock:
            return {'running': self._running, 'queued': self._queue.qsize(),
                    'connections': self._connections, 'submitted': self._submitted,
                    'completed': self._completed, 'threads': sum(t.is_alive() for t in self._threads)}

    def _worker(self):
        while not self.closing or not self._queue.empty():
            try:
                job = self._queue.get(timeout=0.05)
            except queue.Empty:
                continue
            future, function = job
            try:
                if self.closing:
                    future.cancel()
                if future.set_running_or_notify_cancel():
                    with self._lock:
                        self._running += 1
                    try:
                        future.set_result(function())
                    except BaseException as exc:
                        future.set_exception(exc)
                    finally:
                        with self._lock:
                            self._running -= 1
            finally:
                with self._lock:
                    self._completed += 1
                self._queue.task_done()
                # Do not retain an orphan's result while the worker is idle.
                del future, function, job

    def close(self):
        with self._lock:
            self._closing.set()
        # Running calls cannot be killed safely. Keep the same pool registered
        # until every real worker exits, including during application shutdown.
        for thread in self._threads:
            thread.join()


_pool = None
_pool_lock = threading.Lock()


def get_sse_pool():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = SSEWorkerPool()
        return _pool


def shutdown_sse_pool():
    global _pool
    # Never hold this lock while joining: existing streams must observe closing.
    with _pool_lock:
        pool = _pool
    if pool is not None:
        pool.close()
        with _pool_lock:
            if _pool is pool:
                _pool = None
