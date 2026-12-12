"""Task-owned threads/executors, drained before shared clients are closed."""
from contextlib import contextmanager
from contextvars import ContextVar
import threading
import time
import math
import os

current_lifecycle = ContextVar("conversation_lifecycle", default=None)
_tail_flush = threading.local()


def shutdown_flush_seconds(environment=None):
    env = os.environ if environment is None else environment
    try:
        value = float(env.get('AIKA_SHUTDOWN_FLUSH_SECONDS', '5'))
        if not math.isfinite(value) or value <= 0:
            raise ValueError()
    except (ValueError, TypeError, OverflowError):
        from aika.qa_config import QAConfigurationError
        raise QAConfigurationError('AIKA_SHUTDOWN_FLUSH_SECONDS must be positive and finite') from None
    return value


def require_flush_deadline():
    """Recheck after acquiring a contended disk lock, before starting a write."""
    deadline = getattr(_tail_flush, 'deadline', None)
    if deadline is not None and time.monotonic() >= deadline:
        from aika.research_operations import ExecutionStopped
        raise ExecutionStopped('cancelled', '关闭尾刷期限已到，缓冲尚未提交')


class ExecutionLifecycle:
    def __init__(self):
        self.stopping = threading.Event()
        self.lock = threading.RLock()
        self.threads = []
        self.executors = []
        self.sinks = set()
        self.flush_thread = None
        self.flush_incomplete = False

    def require_active(self):
        if self.stopping.is_set() and getattr(_tail_flush, 'scope', None) is not self:
            from aika.research_operations import ExecutionStopped
            raise ExecutionStopped("cancelled", "服务正在关闭，执行已停止")
        require_flush_deadline()

    def register_sink(self, sink):
        with self.lock:
            self.require_active()
            sink.lifecycle = self
            self.sinks.add(sink)

    def unregister_sink(self, sink):
        with self.lock:
            if not self.stopping.is_set():
                self.sinks.discard(sink)

    def start_tail_flush(self, deadline):
        """One managed flusher per existing execution; never cancels disk work."""
        with self.lock:
            if self.flush_thread is not None or not self.sinks:
                return self.flush_thread
            sinks = tuple(self.sinks)
            def flush():
                _tail_flush.scope, _tail_flush.deadline = self, deadline
                try:
                    with self.using():
                        for sink in sinks:
                            try:
                                sink.flush_on_shutdown()
                            except Exception:
                                self.flush_incomplete = True
                finally:
                    _tail_flush.scope = _tail_flush.deadline = None
                    for sink in sinks:
                        sink.report_tail()
            thread = threading.Thread(target=flush, name='aika-tail-flush', daemon=False)
            self.flush_thread = thread
            self.threads.append(thread)
            try:
                thread.start()
            except RuntimeError:
                self.threads.remove(thread)
                self.flush_thread = None
                self.flush_incomplete = True
                return None
            return thread

    def start_thread(self, thread):
        with self.lock:
            self.require_active()
            thread.daemon = False
            thread.start()
            self.threads.append(thread)

    def add_executor(self, executor):
        with self.lock:
            self.require_active()
            self.executors.append(executor)

    def stop(self):
        with self.lock:
            # Assignment is nonblocking even when a sink owns its lock in fsync.
            for sink in self.sinks:
                sink.frozen = True
            self.stopping.set()
            for executor in self.executors:
                executor.shutdown(wait=False, cancel_futures=True)

    def drain(self):
        # Parent graph workers may register query executors before returning.
        with self.lock:
            threads = list(self.threads)
        for thread in threads:
            if thread is not threading.current_thread():
                thread.join()
        with self.lock:
            executors = list(self.executors)
        for executor in executors:
            executor.shutdown(wait=True, cancel_futures=True)

    @contextmanager
    def using(self):
        token = current_lifecycle.set(self)
        try:
            yield
        finally:
            current_lifecycle.reset(token)


def require_execution_active():
    lifecycle = current_lifecycle.get()
    if lifecycle:
        lifecycle.require_active()
