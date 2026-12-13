"""Symmetric low-overhead call counts, independent of historical P5 timing."""
from collections import Counter
import functools
import threading


class CallCounts:
    def __init__(self):
        self.values = Counter()
        # SIGTERM dumps run on the main thread and can interrupt a counter update.
        self.lock = threading.RLock()
        self.before = {}

    def mark_start(self):
        with self.lock:
            self.before = dict(self.values)

    def wrap(self, owner, name, label):
        original = getattr(owner, name)

        @functools.wraps(original)
        def counted(*args, **kwargs):
            with self.lock:
                self.values[label + '.started'] += 1
            try:
                result = original(*args, **kwargs)
            except BaseException:
                with self.lock:
                    self.values[label + '.failed'] += 1
                raise
            with self.lock:
                self.values[label + '.completed'] += 1
            return result

        setattr(owner, name, counted)

    def install(self):
        from aika.conversation_store import ConversationStore
        from aika.research_workspace import ResearchWorkspace
        from aika.research_runtime import TaskResearchRuntime
        from isolation import SnapshotSources
        import os
        for owner, names in [(ConversationStore, ['_load_path', '_write', 'get', 'task', 'capture']),
                             (ResearchWorkspace, ['read', 'verify']),
                             (TaskResearchRuntime, ['state', 'require_active', 'commit']),
                             (SnapshotSources, ['__call__'])]:
            for name in names:
                self.wrap(owner, name, owner.__name__ + '.' + name)
        self.wrap(os, 'fsync', 'os.fsync')

    def snapshot(self):
        with self.lock:
            return {'setup': self.before, 'observed_through_dump': {
                key: value - self.before.get(key, 0) for key, value in self.values.items()},
                'boundary': 'counter snapshot at post-measurement dump; may include cutoff-to-termination work'}
