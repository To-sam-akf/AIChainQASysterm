"""Process-local offline guard; import and install before AIKA modules.

Not an OS sandbox. Native code, child processes and unguarded future entrypoints
are outside its guarantees. No service sockets, including localhost, are allowed
in P1. Install explicitly in every later experimental process.
"""
import collections
import importlib.abc
import os
from pathlib import Path
import sys


class BoundaryViolation(RuntimeError):
    pass


class LocalGuard:
    def __init__(self, root, role, port):
        self.role, self.port, self.allowed = role, port, []
        self.root = Path(root).resolve()
        self.counts = collections.Counter()

    def deny(self, category):
        self.counts[category] += 1
        raise BoundaryViolation('offline boundary: ' + category)

    def install(self):
        guard = self
        forbidden = {'psycopg', 'psycopg2', 'psycopg_pool', 'neo4j',
                     'asyncpg', 'pg8000', 'sqlalchemy'}
        if forbidden.intersection(sys.modules):
            raise RuntimeError('install guard before database imports')

        class Imports(importlib.abc.MetaPathFinder):
            def find_spec(self, fullname, path=None, target=None):
                if fullname.split('.')[0] in forbidden:
                    guard.deny('database_import')
        sys.meta_path.insert(0, Imports())

        def inside(path):
            if isinstance(path, int):
                return True
            try:
                return Path(os.fsdecode(path)).resolve().is_relative_to(guard.root)
            except (TypeError, ValueError):
                return False

        def audit(event, args):
            if event in {'socket.connect', 'socket.connect_ex', 'socket.bind',
                         'socket.getaddrinfo', 'socket.sendto', 'socket.sendmsg'}:
                address = args[1] if len(args)>1 else None
                permitted = event in {'socket.connect', 'socket.connect_ex'} and guard.role == 'client' and address == ('127.0.0.1', guard.port)
                if event == 'socket.getaddrinfo':
                    permitted = guard.role == 'client' and args[0] == '127.0.0.1' and args[1] == guard.port
                if permitted:
                    guard.allowed.append([event, str(address)])
                else:
                    guard.deny('network')
            if event in {'subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork', 'pty.spawn'}:
                guard.deny('child_process')
            if event == 'open':
                path, mode, flags = args
                write = (isinstance(mode, str) and any(x in mode for x in 'wax+')) or (
                    isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
                if write and not inside(path):
                    guard.deny('write_outside_root')
            if event in {'os.remove', 'os.rmdir', 'os.mkdir', 'os.chmod'} and not inside(args[0]):
                guard.deny('write_outside_root')
            if event == 'os.rename' and not all(inside(p) for p in args[:2]):
                guard.deny('write_outside_root')
        sys.addaudithook(audit)
        import requests
        def http(*args, **kwargs):
            guard.deny('http')
        requests.sessions.Session.send = http
        from aika.llm_client import OpenAICompatibleClient
        from aika.embedding_client import OpenAICompatibleEmbeddingClient
        def llm(*args, **kwargs):
            guard.deny('llm')
        def embedding(*args, **kwargs):
            guard.deny('embedding')
        for name in ['__init__', 'chat_text', 'chat_json', 'chat_messages', 'stream_chat_messages']:
            setattr(OpenAICompatibleClient, name, llm)
        for name in ['__init__', 'embed_texts', '_embed_batch']:
            setattr(OpenAICompatibleEmbeddingClient, name, embedding)


class OfflineLLM:
    model = 'offline-no-generation-p1'
    max_tokens = 4096

    def __init__(self, guard):
        self.guard = guard

    def chat_text(self, *args, **kwargs):
        self.guard.deny('llm')

    chat_json = chat_text
    chat_messages = chat_text
    stream_chat_messages = chat_text


class SnapshotSources:
    """Fixture assumptions only; does not assert current real source validity."""
    def __init__(self, state):
        self.known = {(s.source_id, str(s.version))
                      for a in state.manifest.values() for s in a.source_dependencies}
        self.calls = 0

    def __call__(self, source):
        self.calls += 1
        source = source.model_dump() if hasattr(source, 'model_dump') else source
        return 'valid' if (source.get('source_id'), str(source.get('version'))) in self.known else 'unavailable'
