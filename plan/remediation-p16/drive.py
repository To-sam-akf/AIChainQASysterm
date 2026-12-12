"""Run two separately isolated C/D tasks through the real browser and HTTP."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import threading
import time

import requests
from dotenv import dotenv_values
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def free_port():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        return listener.getsockname()[1]


def run(root):
    values = dotenv_values(REPO / '.env')
    env = {**os.environ, **{k: v for k, v in values.items() if v is not None},
           'PYTHONPATH': str(REPO), 'PYTHONDONTWRITEBYTECODE': '1'}
    config = dict(request_limits={'model': 24, 'embedding': 2}, max_reserved_tokens=400000,
                  max_cost_micros=10000000, reserved_cny_micros_per_token=33,
                  deadline_unix=time.time() + 1800, models={'model': values['LLM_MODEL']},
                  model_endpoint=values['LLM_BASE_URL'].rstrip('/') + '/chat/completions',
                  question='请依据2025年度资料，说明英维克的主营业务及其与AI服务器液冷应用的关系，保留证据引用和资料缺口。',
                  price_basis='CNY 33 per million reserved input/output tokens, conservative reserve; no refunds for unknown',
                  price_source='https://api-docs.deepseek.com/zh-cn/quick_start/pricing/',
                  variants=['C', 'D'], postgres_enabled=False, embedding_enabled=False,
                  source='frozen real curated CSV; real model API; two new tasks')
    if (root / 'continuation.json').exists():
        inherited = json.loads((root / 'continuation.json').read_text())
        for key in ('request_limits', 'max_reserved_tokens', 'max_cost_micros',
                    'reserved_cny_micros_per_token', 'deadline_unix'):
            config[key] = inherited['config'][key]
        config.update(output_tokens=4096, continuation=inherited)
    config['scripts_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                for p in HERE.glob('*.py')}
    (root / 'config.json').open('x').write(json.dumps(config, ensure_ascii=False, indent=2) + '\n')
    if not (root / 'physical-calls.jsonl').exists():
        (root / 'physical-calls.jsonl').open('x').close()
    (root / 'source-pins.json').open('x').write(json.dumps({str(p.relative_to(REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (REPO / 'aika').rglob('*.py')}, indent=2) + '\n')
    (root / 'data-pins.json').open('x').write(json.dumps({p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (root / 'curated').iterdir() if p.is_file()}, indent=2) + '\n')
    for label in config['variants']:
        port, web_port = free_port(), free_port()
        with (root / (label + '-server.log')).open('x') as server_log, (root / (label + '-web.log')).open('x') as web_log:
            server = subprocess.Popen([sys.executable, str(HERE / 'server.py'), str(root), label, str(port)],
                                      cwd=REPO, env=env, stdout=server_log, stderr=subprocess.STDOUT)
            web = subprocess.Popen(['npm', '--prefix', 'web', 'run', 'dev', '--', '--host', '127.0.0.1',
                                    '--port', str(web_port), '--strictPort'], cwd=REPO,
                                   env={**env, 'VITE_API_PROXY_TARGET': f'http://127.0.0.1:{port}'},
                                   stdout=web_log, stderr=subprocess.STDOUT, start_new_session=True)
            case = root / label
            try:
                deadline = time.monotonic() + 40
                local = requests.Session()
                local.trust_env = False
                for url in [f'http://127.0.0.1:{port}/api/p16-clock', f'http://127.0.0.1:{web_port}']:
                    while True:
                        assert server.poll() is None and web.poll() is None, 'Local server stopped'
                        try:
                            if local.get(url, timeout=1).status_code == 200:
                                break
                        except requests.RequestException:
                            pass
                        assert time.monotonic() < deadline, 'Local server readiness timeout'
                        time.sleep(.1)
                browser_task(root, case, config, port, web_port)
            finally:
                server.terminate()
                try:
                    server.wait(20)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
                    (case / 'forced-stop.txt').write_text('Server did not stop in 20s\n')
                import signal
                os.killpg(web.pid, signal.SIGTERM)
                web.wait(10)
            (case / 'process-exit.json').write_text(json.dumps({'server': server.returncode, 'web': web.returncode}) + '\n')


def browser_task(root, case, config, port, web_port):
    session = requests.Session()
    session.trust_env = False
    base = f'http://127.0.0.1:{port}'
    clocks = []
    def calibrate():
        for _ in range(7):
            before = time.monotonic_ns()
            remote = session.get(base + '/api/p16-clock', timeout=5).json()['mono_ns']
            clocks.append(dict(before_ns=before, server_ns=remote, after_ns=time.monotonic_ns()))
    calibrate()
    records = []
    browser_times = []
    stop = threading.Event()
    task_ready = threading.Event()
    identity = {}
    def http_observe():
        while not stop.wait(.1):
            documents = session.get(base + '/api/conversations', timeout=10).json()['conversations']
            if documents:
                cid = documents[0]['id']
                turn_rows = session.get(base + '/api/conversations/' + cid, timeout=10).json()['turns']
                if turn_rows:
                    identity.update(cid=cid, tid=turn_rows[0]['task_id'])
                    task_ready.set()
                    path = f"/api/conversations/{cid}/tasks/{identity['tid']}/events?after_seq=0"
                    with session.get(base + path, stream=True, timeout=600) as response:
                        response.raise_for_status()
                        for line in response.iter_lines(decode_unicode=True):
                            records.append(dict(at_ns=time.monotonic_ns(), line=line))
                    return
    observer = threading.Thread(target=http_observe)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=shutil.which('google-chrome') or shutil.which('chromium'),
                                             headless=True, args=['--no-sandbox'])
        page = browser.new_page()
        page.add_init_script("""window.p16 = {dom:[], reads:[], clocks:[]};
        const originalFetch = window.fetch;
        window.fetch = async (...args) => {
          const response = await originalFetch(...args);
          if (!(response.headers.get('content-type') || '').includes('text/event-stream')) return response;
          const reader = response.body.getReader();
          const body = new ReadableStream({async pull(controller) {
            const item = await reader.read();
            window.p16.reads.push({at:performance.now(),bytes:item.value?.length||0});
            if(item.done) controller.close(); else controller.enqueue(item.value);
          },cancel(reason){return reader.cancel(reason);}});
          return new Response(body,{status:response.status,headers:response.headers});
        };
        new MutationObserver(() => {
          const answer = document.querySelector('.assistant-message .answer-text');
          if(answer) window.p16.dom.push({at:performance.now(),text:answer.textContent});
        }).observe(document,{subtree:true,characterData:true,childList:true});""")
        page.goto(f'http://127.0.0.1:{web_port}', wait_until='networkidle')
        def browser_clock():
            page.evaluate("""async () => {for(let i=0;i<7;i++) {
              const before=performance.now();const r=await fetch('/api/p16-clock');const v=await r.json();
              window.p16.clocks.push({before,server_ns:v.mono_ns,after:performance.now()});}}""")
        browser_clock()
        toggle = page.get_by_role('button', name='思考模式：开', exact=True)
        if toggle.count():
            toggle.click()
        page.locator('textarea').fill(config['question'])
        observer.start()
        page.get_by_role('button', name='发送问题', exact=True).click()
        deadline = min(time.monotonic() + 600, time.monotonic() + config['deadline_unix'] - time.time())
        terminal = None
        while time.monotonic() < deadline:
            page.wait_for_timeout(250)
            if task_ready.is_set():
                path = f"/api/conversations/{identity['cid']}/tasks/{identity['tid']}/research"
                response = session.get(base + path, timeout=10)
                if response.status_code == 200:
                    snapshot = response.json()
                    if snapshot.get('status') not in {'pending', 'running'}:
                        terminal = snapshot
                        break
        page.wait_for_timeout(500)
        browser_clock()
        browser_times = page.evaluate('window.p16')
        (case / 'browser.json').write_text(json.dumps(browser_times, ensure_ascii=False) + '\n')
        (case / 'terminal.json').write_text(json.dumps(terminal, ensure_ascii=False) + '\n')
        page.screenshot(path=str(case / 'browser.png'), full_page=True)
        browser.close()
    stop.set()
    observer.join(20)
    assert not observer.is_alive(), 'HTTP observation still active'
    calibrate()
    (case / 'http.json').write_text(json.dumps(records, ensure_ascii=False) + '\n')
    (case / 'clock.json').write_text(json.dumps(clocks) + '\n')
    (case / 'identity.json').write_text(json.dumps(identity) + '\n')
    assert terminal is not None, 'No terminal task within observation window'


if __name__ == '__main__':
    run(Path(sys.argv[1]).resolve())
