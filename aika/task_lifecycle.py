"""Task-owned threads/executors, drained before shared clients are closed."""
from contextlib import contextmanager
from contextvars import ContextVar
import threading

current_lifecycle = ContextVar("conversation_lifecycle", default=None)


class ExecutionLifecycle:
    def __init__(self):
        self.stopping = threading.Event()
        self.lock = threading.RLock()
        self.threads = []
        self.executors = []

    def require_active(self):
        if self.stopping.is_set():
            from aika.research_operations import OperationBlocked
            raise OperationBlocked("transient_error", "服务正在关闭，执行已停止")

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
