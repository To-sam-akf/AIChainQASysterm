"""Verify recorded real P16 prefixes, rendered DOM and read-only reconnect."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
from unittest.mock import patch

import httpx
from playwright.sync_api import sync_playwright


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def tree(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


async def replay(directory, cid, tid, answer):
    from aika import api, api_deps
    from aika.conversation_store import ConversationStore
    from aika.sse_workers import shutdown_sse_pool
    store = ConversationStore(directory)
    app = api.create_app()
    app.dependency_overrides[api_deps.get_conversation_store] = lambda: store
    engine_calls = []
    def factory():
        engine_calls.append(True)
        raise AssertionError('Replay attempted execution')
    app.dependency_overrides[api_deps.get_qa_engine_factory] = lambda: factory
    prefix = f'/api/conversations/{cid}/tasks/{tid}'
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://isolated') as client:
        response = await client.get(prefix + '/events?after_seq=0')
        assert response.status_code == 200
        ids = [int(line[4:]) for line in response.text.splitlines() if line.startswith('id: ')]
        assert ids == list(range(1, max(ids) + 1))
        cursor = ids[len(ids) // 2]
        resumed = await client.get(prefix + '/events?after_seq=' + str(cursor))
        resumed_ids = [int(line[4:]) for line in resumed.text.splitlines() if line.startswith('id: ')]
        assert resumed_ids == list(range(cursor + 1, max(ids) + 1))
        for result in (response, resumed):
            frames = [frame for frame in result.text.split('\n\n') if frame.startswith('event: final\n')]
            assert len(frames) == 1
            final = json.loads(frames[0].split('\ndata: ', 1)[1])
            assert final['turn']['answer'] == answer
        snapshot = (await client.get(prefix + '/research')).json()
        denied = await client.post(prefix + '/resume', json={'request_id': 'p16-disabled-recovery',
            'expected_checkpoint_id': snapshot['checkpoint_id'], 'expected_revision': snapshot['revision']})
        assert denied.status_code == (200 if snapshot['status'] == 'completed' else 503)
        assert not engine_calls
        for fmt in ('md', 'json'):
            exported = await client.get(f'/api/conversations/{cid}/export?format={fmt}')
            assert exported.status_code == 200
    shutdown_sse_pool()
    return dict(replayed_ids=len(ids), reconnect_after_seq=cursor, reconnect_ids=len(resumed_ids),
                disabled_resume_http=denied.status_code, engine_calls=0)


def verify(root, web_url):
    from tests.p0_harness import offline_scope
    from aika.conversation_store import ConversationStore
    from aika.research_state import readable_research
    ledger_before = (root / 'physical-calls.jsonl').read_bytes()
    output = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('google-chrome'), headless=True,
                                             args=['--no-sandbox'])
        page = browser.new_page()
        page.goto(web_url, wait_until='networkidle')
        for label in ('C', 'D'):
            case = root / label
            original = case / 'conversation_data_dir'
            before = tree(original)
            restored = root / (label + '-replay-' + str(time.time_ns()))
            shutil.copytree(original, restored)
            document = json.loads(next(original.glob('conversation_*.json')).read_text())
            turn = document['turns'][0]
            answer = turn['answer']
            traces = [json.loads(line) for line in (case / 'trace.jsonl').read_text().splitlines()]
            raw = []
            finishes = []
            for event in traces:
                if event['event'] != 'provider_line' or not event['line'].startswith('data:'):
                    continue
                line = event['line'][5:].strip()
                if line == '[DONE]':
                    continue
                row = json.loads(line)
                for choice in row.get('choices', []):
                    raw.append(choice.get('delta', {}).get('content', ''))
                    if choice.get('finish_reason'):
                        finishes.append(choice['finish_reason'])
            raw_text = ''.join(raw)
            streamed_text = ''.join(e.get('content', '') for e in turn['events'] if e.get('type') == 'answer_delta')
            assert raw_text == streamed_text, 'Model draft differs from committed generation events'
            lines = [r['line'] for r in json.loads((case / 'http.json').read_text())]
            final_rows = [json.loads(line[6:]) for index, line in enumerate(lines)
                          if index and lines[index - 1] == 'event: final' and line.startswith('data: ')]
            assert len(final_rows) == 1 and final_rows[0]['turn']['answer'] == answer
            terminal = json.loads((case / 'terminal.json').read_text())
            assert terminal['answer'] == answer and terminal['status'] in {'completed', 'interrupted', 'blocked', 'failed'}
            observed_dom = json.loads((case / 'browser.json').read_text())['dom'][-1]['text']
            expected_dom = page.evaluate('''async answer => {
              const React = await import('/node_modules/.vite/deps/react.js');
              const client = await import('/node_modules/.vite/deps/react-dom_client.js');
              const markdown = await import('/src/components/markdown.tsx');
              const host = document.createElement('div');document.body.appendChild(host);
              const root = client.default.createRoot(host);root.render(React.default.createElement(React.default.Fragment,null,...markdown.renderAnswerMarkdown(answer)));
              await new Promise(r => setTimeout(r,100));const text=host.textContent;root.unmount();host.remove();return text;
            }''', answer)
            assert observed_dom == expected_dom, (label, len(observed_dom), len(expected_dom))
            with offline_scope(root):
                store = ConversationStore(restored)
                state = readable_research(store.task(document['id'], turn['task_id'])['research'])
                store.workspace.verify(state)
                if state.status == 'completed':
                    from aika.research_publication import validate_publication_contract
                    def read(key):
                        return store.workspace.read(document['id'], turn['task_id'], state.manifest[key].content_hash)
                    final = read(state.report_artifact_id)
                    assert final['answer'] == answer == turn['result']['answer']
                    validate_publication_contract(final, state, read=read)
                with ThreadPoolExecutor(1) as executor:
                    replay_result = executor.submit(
                        lambda: asyncio.run(replay(restored, document['id'], turn['task_id'], answer))).result()
            assert tree(original) == before == tree(restored)
            output[label] = dict(status=turn['status'], reason=state.reason_code, characters=len(answer),
                body_sha256=digest(answer), provider_equals_generation_events=True, published_equals_saved_equals_http_equals_snapshot=True,
                raw_draft_sha256=digest(raw_text), final_differs_from_raw_draft=raw_text != answer,
                rendered_dom_sha256=digest(expected_dom), rendered_dom_matches=True,
                provider_finish_reasons=finishes, manifest_objects=len(state.manifest),
                full_state_sha256=digest(json.dumps(turn['research'], sort_keys=True)),
                original_and_copy_unchanged=True, replay=replay_result)
        browser.close()
    assert (root / 'physical-calls.jsonl').read_bytes() == ledger_before
    (root / 'verification.json').open('x').write(json.dumps(output, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(output, ensure_ascii=False))


if __name__ == '__main__':
    verify(Path(sys.argv[1]), sys.argv[2])
