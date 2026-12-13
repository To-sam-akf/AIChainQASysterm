"""Symmetric synchronous call counts and per-thread nested time accounting.

Exclusive time subtracts direct measured children on the same thread only.
Neither inclusive nor exclusive totals across threads are wall-clock time.
"""
from collections import Counter
import functools
import inspect
import threading
import time


class CallCounts:
    def __init__(self, clock=time.perf_counter_ns):
        self.clock = clock
        self.values = Counter()
        self.times = {}
        self.before = {}
        self.before_times = {}
        self.lock = threading.RLock()
        self.local = threading.local()
        self.active = {}

    def mark_start(self):
        with self.lock:
            self.before = dict(self.values)
            self.before_times = {k:dict(v) for k,v in self.times.items()}

    def measure(self, label, fn, *args, **kwargs):
        stack = getattr(self.local, 'stack', None)
        if stack is None:
            stack = self.local.stack = []
        frame = dict(label=label,start_ns=self.clock(),child_ns=0)
        stack.append(frame)
        with self.lock:
            self.values[label+'.started'] += 1
            self.active[threading.get_ident()] = stack
        failed = False
        try:
            return fn(*args, **kwargs)
        except BaseException:
            failed = True
            raise
        finally:
            duration = self.clock()-frame['start_ns']
            stack.pop()
            if stack:
                stack[-1]['child_ns'] += duration
            with self.lock:
                self.values[label+('.failed' if failed else '.completed')] += 1
                item = self.times.get(label,dict(calls=0,inclusive_ns=0,exclusive_ns=0))
                self.times[label] = dict(calls=item['calls']+1,
                    inclusive_ns=item['inclusive_ns']+duration,
                    exclusive_ns=item['exclusive_ns']+max(0,duration-frame['child_ns']))
                if not stack:
                    self.active.pop(threading.get_ident(),None)

    def wrap(self, owner, name, label):
        original = getattr(owner,name)
        raw = inspect.getattr_static(owner,name)
        @functools.wraps(original)
        def counted(*args,**kwargs):
            return self.measure(label,original,*args,**kwargs)
        setattr(owner,name,staticmethod(counted) if isinstance(raw,staticmethod) else counted)

    def install(self):
        from aika.conversation_store import ConversationStore
        from aika.research_workspace import ResearchWorkspace
        from aika.research_runtime import TaskResearchRuntime
        from aika.langgraph_runner import LangGraphAgentRunner
        from isolation import SnapshotSources
        import os
        for owner,names in [(ConversationStore,['_load_path','_write','get','task','capture']),
                            (ResearchWorkspace,['read','verify']),
                            (TaskResearchRuntime,['state','require_active','commit']),
                            (SnapshotSources,['__call__'])]:
            for name in names:
                self.wrap(owner,name,owner.__name__+'.'+name)
        self.wrap(LangGraphAgentRunner,'_callback','LangGraph.callback')
        from aika import conversation_store,research_workspace
        self.wrap(conversation_store,'decode_json','session.decode_json')
        self.wrap(research_workspace,'decode_json','object.decode_json')
        self.wrap(os,'fsync','os.fsync')
        from pathlib import Path
        original = Path.read_bytes
        def read(path):
            kind = 'object' if 'objects' in path.parts else 'temporary' if path.suffix=='.tmp' else 'session'
            value = self.measure(kind+'.file_read',original,path)
            with self.lock:
                self.values[kind+'.read_bytes'] += len(value)
                self.values[kind+'.file_reads'] += 1
            return value
        Path.read_bytes = read

    def snapshot(self):
        with self.lock:
            now = self.clock()
            return dict(setup=self.before,
                observed_through_dump={k:v-self.before.get(k,0) for k,v in self.values.items()},
                timed_calls={k:{field:value-self.before_times.get(k,{}).get(field,0)
                               for field,value in item.items()} for k,item in self.times.items()},
                in_flight=[dict(thread=tid,label=f['label'],elapsed_lower_bound_ns=now-f['start_ns'])
                           for tid,stack in self.active.items() for f in tuple(stack)],
                timing_records_missing_at_dump={k:max(0,self.values[k+'.completed']+self.values[k+'.failed']-v['calls'])
                                               for k,v in self.times.items()},
                boundary='post-window dump; completed/failed calls only for timing; open calls censored',
                timing='exclusive subtracts direct measured same-thread children; parallel totals are not wall time')
