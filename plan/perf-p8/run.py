"""Orchestrate new temporary P8 probes; no external service or historical writes."""
import csv, hashlib, json, os, shutil, socket, subprocess, sys, time
from pathlib import Path
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[1];ROOT=Path('/tmp/aika-stream-perf-yUs0ZU')
sys.path[:0]=[str(ROOT),str(REPO)]
from replay_fixture import load_fixture,verify_pins,tree_manifest

def sha(s):return hashlib.sha256(s.encode() if isinstance(s,str) else s).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def waitfile(p,proc):
    start=time.monotonic()
    while not p.exists():
        if proc.poll() is not None:raise RuntimeError(f'worker exited {proc.returncode}, see {p.parent}')
        if time.monotonic()-start>60:raise TimeoutError(str(p))
        time.sleep(.05)

def main():
    verify_pins();meta,frames=load_fixture();out=Path('/tmp')/('aika-p8-'+str(time.time_ns()));out.mkdir();print(out,flush=True)
    write(out/'p1-before.json',{'original_pins':json.loads((ROOT/'source-hashes.json').read_bytes()),'verified':True})
    cid,tid=meta['conversation_id'],meta['task_id'];seed=json.loads((ROOT/'p3-fixture/seed'/f'conversation_{cid}.json').read_bytes())['turns'][0]
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'}
    def spawn(mode,case,*extra,fd=()):
        log=open(case/f'{mode}.log','w')
        p=subprocess.Popen([sys.executable,str(HERE/'worker.py'),mode,'--case',str(case),*map(str,extra)],stdout=log,stderr=subprocess.STDOUT,env=env,pass_fds=fd)
        return p,log
    # Replay already committed D prefix over real localhost HTTP, with an actual closed connection.
    replay=out/'reconnect';replay.mkdir();old=ROOT/'runs/p6-1796654032021458733/02-20-D-1/conversations'
    shutil.copytree(old,replay/'conversations');doc=json.loads((replay/'conversations'/f'conversation_{cid}.json').read_bytes());turn=doc['turns'][0]
    sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen();port=sock.getsockname()[1]
    server,log=spawn('server',replay,'--port',port,'--fd',sock.fileno(),fd=(sock.fileno(),));sock.close()
    try:
        start=time.monotonic()
        while 'READY' not in (replay/'server.log').read_text():
            if server.poll() is not None:raise RuntimeError('server failed')
            if time.monotonic()-start>40:raise TimeoutError('server ready')
            time.sleep(.05)
        client,clog=spawn('client',replay,'--port',port,'--last',turn['events'][-1]['seq']);client.wait(timeout=60);clog.close();assert client.returncode==0
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait();raise
        log.close()
    assert server.returncode==0
    expected=''.join(e.get('content','') for e in turn['events'][len(seed['events']):] if e['type']=='answer_delta')
    assert (replay/'received.txt').read_text()==expected
    legs=[json.loads((replay/f'leg-{i}.json').read_bytes()) for i in [1,2]]
    write(out/'reconnect.json',{'source':str(old),'saved_new_chars':len(expected),'hash':sha(expected),'first_cursor':legs[0][-1]['seq'],'second_start':legs[1][0]['seq'],'last_cursor':legs[1][-1]['seq'],'hash_equal':True,'GET':json.loads((replay/'server.json').read_bytes()),'client':json.loads((replay/'client.json').read_bytes()),'scope':'saved D prefix, no active production; not complete original input delivery'})
    cut=out/'cut';cut.mkdir();proc,log=spawn('cut',cut)
    try:
        waitfile(cut/'cut-ready.json',proc);waitfile(cut/'producer-done.json',proc)
        proc.kill();proc.wait(timeout=10)
    finally:
        if proc.poll() is None:proc.kill();proc.wait()
        log.close()
    ready=json.loads((cut/'cut-ready.json').read_bytes());done=json.loads((cut/'producer-done.json').read_bytes());saved=json.loads((cut/'conversations'/f'conversation_{cid}.json').read_bytes())['turns'][0]
    text=''.join(e.get('content','') for e in saved['events'][len(seed['events']):] if e['type']=='answer_delta');expected=''.join(f['content'] for f in frames[:64])
    assert expected.startswith(text) and len(text)==ready['saved_chars'] and sha(text)==ready['saved_sha256']
    assert done['chars']==len(expected) and ready['accepted_chars']==len(text)+ready['sink_pending_chars']
    assert saved['events'][:len(seed['events'])]==seed['events']
    for k in ['budget','plan','manifest']:assert saved['research'][k]==seed['research'][k]
    write(out/'cut.json',{'signal':'SIGKILL','exit_code':proc.returncode,'input_fragments':64,'input_chars':len(expected),'saved_prefix_chars':len(text),'saved_prefix_sha256':sha(text),'input_sha256':sha(expected),'uncommitted_tail_chars':len(expected)-len(text),'sink_pending_lost_chars':ready['sink_pending_chars'],'not_yet_sink_accepted_chars':len(expected)-ready['accepted_chars'],'observed':ready,'producer':done,'state_after':saved['status'],'historical_budget_plan_manifest_unchanged':True,'scope':'controlled consumer hold with original D/sink/store/fsync; no claim of mid-write crash coverage or model recovery'})
    publish=out/'publish';publish.mkdir();proc,log=spawn('publish',publish);proc.wait(timeout=60);log.close();assert proc.returncode==0
    verify_pins();write(out/'p1-after.json',{'verified':True,'external_calls':0,'basis':'guard counts from every worker; no remote transport permitted; only inherited localhost SSE socket allowed','process_guard_not_OS_sandbox':True})
    for p in out.rglob('*.json'):
        if p.name in ['server.json','client.json','cut-ready.json','producer-done.json','publish.json']:
            d=json.loads(p.read_bytes());assert d.get('guard')=={},p
    dest=HERE/'results';dest.mkdir(exist_ok=True)
    for name in ['reconnect.json','cut.json','p1-before.json','p1-after.json']:
        shutil.copyfile(out/name,dest/name)
    for p in [publish/'publish.json',publish/'current-code-stack.txt',replay/'leg-1.json',replay/'leg-2.json']:
        shutil.copyfile(p,dest/p.name)
    write(dest/'execution.json',{'temporary_root':str(out),'passed':True,'no_business_changes':True})
    print('PASS',flush=True)
if __name__=='__main__':main()
