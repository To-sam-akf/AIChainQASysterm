"""Append-only short comparisons derived from p1, with new code/input pins.

freeze ROOT NAME; configure ROOT STAGE BASELINE CANDIDATE [--diagnostic].
Run ROOT/STAGE/driver.py drive, then analyze.py RUN_DIRECTORY. Historical
scripts/results are only read. All peers retain the original offline guard.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

REPO = Path(__file__).resolve().parents[3]
P1 = REPO / 'plan/archive/remediation-p1'


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree(root):
    return {str(p.relative_to(root)): sha(p) for p in sorted(Path(root).rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts and p.suffix != '.pyc'}


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def sub(source, old, new):
    assert source.count(old) == 1, old
    return source.replace(old, new, 1)


def freeze(root, name):
    target = root / name
    target.mkdir()
    for d in ['aika', 'tests']:
        shutil.copytree(REPO / d, target / d, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    for f in ['pyproject.toml', 'uv.lock', 'AGENTS.md']:
        shutil.copy2(REPO / f, target / f)
    write(root / (name + '-hashes.json'), tree(target))


def configure(root, stage, baseline, candidate, diagnostic):
    target = root / stage
    target.mkdir()
    (target / 'runs').mkdir()
    shutil.copytree(root / 'p3-fixture', target / 'p3-fixture')
    for name in ['isolation.py', 'p5_guard.py', 'replay_fixture.py', 'counts.py']:
        shutil.copy2(P1 / name, target / name)
    counts = (target / 'counts.py').read_text()
    counts = counts.replace("        self.wrap(os, 'fsync', 'os.fsync')", """        from aika import conversation_store, research_workspace
        self.wrap(conversation_store, 'decode_json', 'session.decode_json')
        self.wrap(research_workspace, 'decode_json', 'object.decode_json')
        self.wrap(os, 'fsync', 'os.fsync')""")
    (target / 'counts.py').write_text(counts)
    driver = (P1 / 'driver.py').read_text()
    start, end = driver.index('def extract_sink('), driver.index('\ndef server(')
    driver = driver[:start] + "def extract_sink(store,cid,turn,runtime):\n    from aika.conversation_sink import TaskEventSink\n    sink=TaskEventSink(store,cid,turn['task_id'],runtime)\n    return sink,sink.flush,hashlib.sha256(inspect.getsource(TaskEventSink).encode()).hexdigest()\n" + driver[end:]
    driver = sub(driver, "['repo'])", "['repos'][os.environ.get('AIKA_SSE_VARIANT','baseline')])")
    driver = sub(driver, "os.environ.update(QA_DISABLE_POSTGRES='true',QA_RESEARCH_RESUME_ENABLED='false')", "os.environ.update(QA_MODE='demo',QA_DISABLE_POSTGRES='true',QA_RESEARCH_RESUME_ENABLED='false')")
    start, end = driver.index('    schedule=['), driver.index("    write(out/'config.json'")
    driver = driver[:start] + "    schedule=json.loads((ROOT/'config.json').read_text())['schedule']\n" + driver[end:]
    driver = sub(driver, 'for index,(rate,group,rep,idle) in enumerate(schedule,1):',
        "for index,(rate,group,rep,idle,variant,phase) in enumerate(schedule,1):\n        os.environ['AIKA_SSE_VARIANT']=variant")
    driver = sub(driver, "        row['setup_begin_ns']=setup_begin", "        row.update(variant=variant,phase=phase)\n        row['setup_begin_ns']=setup_begin")
    driver = sub(driver, "'p1-'+", "'sse-'+")
    driver = sub(driver, 'def durable_write(path,conversation):', 'def durable_write(path,conversation,**kw):')
    driver = sub(driver, 'result=original_write(path,conversation);end=N()', 'result=original_write(path,conversation,**kw);end=N()')
    driver = sub(driver, "if a.probe or a.warmup:common+=['--fragments','8']", "common+=['--fragments','8']")
    # Role attribution is operation based; workers no longer run on main_ident.
    driver = sub(driver, "main_ident=threading.get_ident();capture_id=[0];captured_seq=[meta['last_seq']]", "main_ident=threading.get_ident();capture_id=[0];captured_seq=[meta['last_seq']];roles=threading.local()")
    driver = sub(driver, "'sse' if threading.get_ident()==main_ident else 'persistence'", "getattr(roles,'actor','persistence')")
    driver = sub(driver, 'start=N();result=original_capture(*args,**kw);end=N();capture_id[0]+=1', "roles.actor='sse';start=N()\n        try:result=original_capture(*args,**kw)\n        finally:roles.actor='persistence'\n        end=N();capture_id[0]+=1")
    driver = sub(driver, "start=N();result=original_projection(*args,**kw);end=N();rows['projection'].append", "roles.actor='sse';start=N()\n        try:result=original_projection(*args,**kw)\n        finally:roles.actor='persistence'\n        end=N();rows['projection'].append")
    # p10 incremental projection has its own shared source-policy entrypoint.
    driver = sub(driver, '    streaming.public_conversation=projection', """    streaming.public_conversation=projection
    if hasattr(streaming, 'public_increment'):
        original_increment=streaming.public_increment
        def increment(*args,**kw):
            roles.actor='sse';start=N()
            try:return original_increment(*args,**kw)
            finally:
                roles.actor='persistence';rows['projection'].append((capture_id[0],start,N(),captured_seq[0]))
        streaming.public_increment=increment""")
    # Independent parent-side real HTTP health sampling; same work in both variants.
    driver = sub(driver, '    app=FastAPI()', "    app=FastAPI()\n    @app.get('/health')\n    async def health():return {'ok':True}")
    driver = sub(driver, "        print('START '+case.name,flush=True);", "        health_rows=[];health_stop=threading.Event();health_thread=None\n        print('START '+case.name,flush=True);")
    driver = sub(driver, "            if group=='C':", """            def sample_health():
                import httpx
                with httpx.Client(trust_env=False,timeout=.5) as health_client:
                    while not health_stop.wait(.1):
                        begin=N()
                        try:
                            response=health_client.get(f'http://127.0.0.1:{port}/health')
                            health_rows.append([begin,N(),response.status_code,None])
                        except Exception as exc:health_rows.append([begin,N(),None,type(exc).__name__])
            health_thread=threading.Thread(target=sample_health,daemon=True);health_thread.start()
            if group=='C':""")
    driver = sub(driver, "        finally:\n            listener.close()", "        finally:\n            health_stop.set()\n            if health_thread:health_thread.join(2)\n            write(case/'health.json',health_rows)\n            listener.close()")
    # Explicitly drain SSE readers before dumping/closing services (no new work).
    driver = sub(driver, '        await task;dump()', "        await task\n        if hasattr(streaming,'get_sse_pool'):\n            from aika.sse_workers import shutdown_sse_pool\n            await asyncio.to_thread(shutdown_sse_pool)\n        dump()")
    (target / 'driver.py').write_text(driver)
    analyzer = (P1 / 'analyze.py').read_text()
    analyzer = sub(analyzer, "['repo']]", "['repos']['baseline']]")
    analyzer = sub(analyzer, "['run_id','rate','group','repeat','phase','status']", "['run_id','rate','group','repeat','phase','status','variant']")
    analyzer = sub(analyzer, '    if probe:frames=frames[:8]', '    frames=frames[:8]')
    start, end = analyzer.index('    # Raw per-round observations'), analyzer.index("    write(out/'derived-runs.json'")
    analyzer = analyzer[:start] + "    csvwrite(out/'summary.csv',rows);csvwrite(out/'event-latencies.csv',latencies)\n" + analyzer[end:]
    (target / 'analyze.py').write_text(analyzer)
    (target / 'pins.py').write_text('''import hashlib,json
from pathlib import Path
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def tree(p):return {str(f.relative_to(p)):sha(f) for f in sorted(p.rglob('*')) if f.is_file() and '__pycache__' not in f.parts and f.suffix!='.pyc'}
def verify(root):
 root=Path(root);cfg=json.loads((root/'config.json').read_text())
 assert sha(root/'config.json')==(root/'config.sha256').read_text().split()[0]
 for name,h in cfg['scripts_sha256'].items():assert sha(root/name)==h,('script drift',name)
 for variant,files in cfg['code_sha256'].items():assert tree(Path(cfg['repos'][variant]))==files,('source drift',variant)
 assert tree(root/'p3-fixture')==cfg['fixture_sha256'],'fixture drift'
 protected=Path(cfg['protected_manifest']);assert sha(protected)==cfg['protected_manifest_sha256']
 for directory,files in json.loads(protected.read_text()).items():assert tree(Path(directory))==files,('original drift',directory)
 return cfg
''')
    schedule = [[r, g, 0, 0, v, 'warmup'] for r in [20, 5] for g in 'BC' for v in ['baseline', 'candidate']]
    if not diagnostic:
        schedule += [[r, g, n, 0, v, 'short_replay'] for r in [20, 5] for g in 'BC'
                     for n, order in [(1, ['baseline','candidate']), (2, ['candidate','baseline']), (3, ['baseline','candidate'])] for v in order]
    repos = {'baseline': str(root / baseline), 'candidate': str(root / candidate)}
    codes = {v: tree(Path(p)) for v,p in repos.items()}
    changed = [n for n in sorted(set(codes['baseline']) | set(codes['candidate']))
               if n.startswith('aika/') and codes['baseline'].get(n) != codes['candidate'].get(n)]
    cfg = {'phase': stage, 'mode': 'Strict', 'repos': repos, 'code_sha256': codes,
           'allowed_business_code_changes': changed, 'schedule': schedule, 'fragments': 8,
           'rates': [20,5], 'sink_ms':250, 'heartbeat_ms':50, 'timeouts_s': {'20':180,'5':422},
           'sse': {'workers':2,'queue_capacity':4,'max_connections':8,'per_connection_inflight':1,
                   'heartbeat_seconds':1,'poll_seconds':.1,'wait_timeout_seconds':30,'retry_after_seconds':1},
           'cache':'warm-cache', 'source_policy':'SnapshotSources fixture, not real source validity',
           'paid_calls':0,'external_calls':0, 'diagnostic':diagnostic,
           'scripts_sha256':{n:sha(target/n) for n in ['driver.py','analyze.py','pins.py','counts.py','isolation.py','p5_guard.py','replay_fixture.py']},
           'fixture_sha256':tree(target/'p3-fixture'), 'fixture_json_sha256':sha(target/'p3-fixture/fixture.json'),
           'protected_manifest':str(root/'protected-before.json'), 'protected_manifest_sha256':sha(root/'protected-before.json'),
           'derivation':{n:sha(P1/n) for n in ['driver.py','analyze.py','counts.py','pins.py','isolation.py','p5_guard.py','replay_fixture.py']},
           'builder_sha256':sha(__file__)}
    write(target/'config.json',cfg)
    (target/'config.sha256').write_text(sha(target/'config.json')+'  config.json\n')
    print(target)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['freeze','configure'])
    parser.add_argument('root',type=Path)
    parser.add_argument('names',nargs='+')
    parser.add_argument('--diagnostic',action='store_true')
    args=parser.parse_args()
    if args.mode=='freeze':freeze(args.root,*args.names)
    else:configure(args.root,*args.names,args.diagnostic)
