"""Isolated real-provider P16 server with local timing and physical budgets."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from unittest.mock import patch

from budget import PhysicalBudget


def serve(root, label, port):
    config_path = root / 'config.json'
    config = json.loads(config_path.read_text())
    case = root / label
    case.mkdir()
    for name in ('CONVERSATION_DATA_DIR', 'AGENT_TASK_DIR', 'FEEDBACK_DIR', 'EVAL_RUN_DIR'):
        os.environ[name] = str(case / name.lower())
    os.environ.update(QA_MODE='research', QA_GRAPH_BACKEND='csv', QA_DISABLE_POSTGRES='true',
                      PGOPTIONS='-c default_transaction_read_only=on',
                      KG_DATA_DIR=str(root / 'curated'), EMBEDDING_MODEL='',
                      AIKA_STREAM_COALESCE_ENABLED=str(label == 'D').lower(),
                      AIKA_SSE_NOTIFICATIONS_ENABLED='true', AIKA_SSE_CATCHUP_SECONDS='1',
                      LLM_MAX_TOKENS=str(config.get('output_tokens', 1024)), QA_MULTI_AGENT_MAX_LLM_CALLS='12',
                      QA_MULTI_AGENT_TASK_TIMEOUT_SECONDS='300')
    lock = threading.Lock()
    def observe(row):
        with lock, (case / 'trace.jsonl').open('a') as stream:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    from aika import api
    from aika.conversation_store import ConversationStore
    from aika.langgraph_runner import LangGraphAgentRunner
    from aika.conversation_sink import TaskEventSink
    original_write = ConversationStore._atomic_conversation_write
    original_callback = LangGraphAgentRunner._callback
    original_sink = TaskEventSink.__call__

    def write(store, path, before, after):
        result = original_write(store, path, before, after)
        previous = {t.get('task_id'): len(t.get('events', [])) for t in (before or {}).get('turns', [])}
        for turn in after.get('turns', []):
            for event in turn.get('events', [])[previous.get(turn.get('task_id'), 0):]:
                observe(dict(event='committed', at_ns=time.monotonic_ns(), tid=turn.get('task_id'),
                             seq=event.get('seq'), type=event.get('type'),
                             chars=len(event.get('content', '')), generation=event.get('generation_id')))
        return result

    def callback(state, event):
        if event.get('type') == 'answer_delta':
            observe(dict(event='callback_enter', at_ns=time.monotonic_ns(), chars=len(event.get('content', ''))))
        return original_callback(state, event)

    def sink(self, event):
        if event.get('type') == 'answer_delta':
            observe(dict(event='sink_enter', at_ns=time.monotonic_ns(), chars=len(event.get('content', ''))))
        return original_sink(self, event)

    class Timings:
        def __init__(self, app):
            self.app = app
        async def __call__(self, scope, receive, send):
            async def timed_send(message):
                if message['type'] == 'http.response.body' and b'data:' in message.get('body', b''):
                    observe(dict(event='sse_send', at_ns=time.monotonic_ns(), path=scope.get('path'),
                                 body_sha256=hashlib.sha256(message['body']).hexdigest(), bytes=len(message['body'])))
                await send(message)
            await self.app(scope, receive, timed_send)

    app = api.create_app()
    app.add_middleware(Timings)
    @app.get('/api/p16-clock')
    def clock():
        return {'mono_ns': time.monotonic_ns()}

    import uvicorn
    account = PhysicalBudget(config_path, root / 'physical-calls.jsonl')
    targets = {config['model_endpoint']: 'model'}
    with account.intercept(targets, observe), patch.object(ConversationStore, '_atomic_conversation_write', write), \
            patch.object(LangGraphAgentRunner, '_callback', staticmethod(callback)), \
            patch.object(TaskEventSink, '__call__', sink):
        uvicorn.run(app, host='127.0.0.1', port=port, log_level='warning')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('label', choices=['C', 'D'])
    parser.add_argument('port', type=int)
    args = parser.parse_args()
    serve(args.root, args.label, args.port)
