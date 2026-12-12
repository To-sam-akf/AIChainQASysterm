"""Lossy process-local wake hints. Disk remains the only replay authority.

The thread-local deferral scope covers *all* nested session locks, including
calls through another Store wrapper. No hub lock is acquired inside that scope.
"""
from contextlib import contextmanager
import asyncio
import logging
import threading


class Subscription:
    def __init__(self, hub, key, loop):
        self.hub, self.key, self.loop = hub, key, loop
        self.version = hub.version
        self.closed = False
        self.waiter = None
        self.queued = False

    def read_version(self):
        with self.hub.lock:
            return self.version

    def wait_after(self, version):
        """Compare and arm atomically, on the owning event loop."""
        with self.hub.lock:
            if self.waiter is not None:
                self.waiter.cancel()
            future = self.loop.create_future()
            if self.closed or self.version != version:
                future.set_result(None)
            else:
                self.waiter = future
            return future

    def _deliver(self):
        with self.hub.lock:
            self.queued = False
            future, self.waiter = self.waiter, None
        if future is not None and not future.done():
            future.set_result(None)

    def close(self):
        with self.hub.lock:
            if self.closed:
                return
            self.closed = True
            self.hub.subscribers.discard(self)
            future, self.waiter = self.waiter, None
        if future is not None and not future.done():
            # close is called by the owner loop, including response finally.
            future.cancel()


class NotificationHub:
    def __init__(self):
        self.lock = threading.Lock()
        self.version = 0
        self.subscribers = set()

    def subscribe(self, directory, cid, tid):
        with self.lock:
            watch = Subscription(self, (str(directory.resolve()), cid, tid), asyncio.get_running_loop())
            self.subscribers.add(watch)
            return watch

    def publish(self, directory=None, cid=None):
        root = str(directory.resolve()) if directory is not None else None
        with self.lock:
            self.version += 1
            for watch in tuple(self.subscribers):
                if root is not None and watch.key[:2] != (root, cid):
                    continue
                watch.version = self.version
                if watch.waiter is not None and not watch.queued:
                    watch.queued = True
                    try:
                        watch.loop.call_soon_threadsafe(watch._deliver)
                    except RuntimeError:
                        watch.closed = True
                        watch.waiter = None
                        self.subscribers.discard(watch)

    def stats(self):
        with self.lock:
            return {'subscribers': len(self.subscribers),
                    'queued': sum(s.queued for s in self.subscribers)}


hub = NotificationHub()
_scope = threading.local()


def _publish(directory=None, cid=None):
    try:
        hub.publish(directory, cid)
    except Exception:
        # Never turn an acknowledged commit into a failure/retry.
        logging.getLogger(__name__).warning('commit_notification_failed')


def committed(directory, cid):
    if getattr(_scope, 'depth', 0):
        _scope.pending.add((directory, cid))
    else:
        _publish(directory, cid)


def sources_changed():
    """Call after the source transaction exits, never while holding a DB lock."""
    if getattr(_scope, "depth", 0):
        _scope.pending.add((None, None))
    else:
        _publish()


@contextmanager
def defer_notifications():
    if not getattr(_scope, 'depth', 0):
        _scope.pending = set()
    _scope.depth = getattr(_scope, 'depth', 0) + 1
    try:
        yield
    finally:
        _scope.depth -= 1
        if not _scope.depth:
            pending, _scope.pending = _scope.pending, set()
            for directory, cid in pending:
                _publish(directory, cid)
