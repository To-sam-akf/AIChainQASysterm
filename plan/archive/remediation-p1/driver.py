"""P5 local HTTP SSE and same-process store contention; no research graph."""
import argparse,ast,asyncio,csv,hashlib,inspect,json,math,mmap,os,queue,re,resource
import select,signal,socket,statistics,struct,subprocess,sys,textwrap,threading,time,types
from pathlib import Path
ROOT=Path(__file__).resolve().parent;REPO=Path(json.loads((ROOT/'config.json').read_text())['repo'])
sys.path[:0]=[str(ROOT),str(REPO)]
for _key in list(os.environ):
    if any(t in _key.upper() for t in ['API_KEY','DATABASE_URL','EMBEDDING','LLM_','PROXY']):
        os.environ.pop(_key,None)
os.environ.update(QA_DISABLE_POSTGRES='true',QA_RESEARCH_RESUME_ENABLED='false')
N=time.perf_counter_ns
KEYS=['start','producer_end','enqueued','dequeued','max_backlog','first_get','last_accept','last_commit','commits','persist_end','producer_complete','producer_end_backlog','max_enqueue_lag','client_chars','client_seq']
class State:
    def __init__(self,p,create=False):
        self.f=open(p,'w+b' if create else 'r+b')
        if create:self.f.truncate(4096)
        self.m=mmap.mmap(self.f.fileno(),4096)
    def get(self,k):return struct.unpack_from('q',self.m,KEYS.index(k)*8)[0]
    def set(self,k,v):struct.pack_into('q',self.m,KEYS.index(k)*8,int(v))
    def snapshot(self):return {k:self.get(k) for k in KEYS}
def write(p,v):Path(p).write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')
PRINT_LOCK=threading.Lock()
def message(kind,**kw):
    with PRINT_LOCK:print(json.dumps({'kind':kind,**kw}),flush=True)
def guard_for(role,port):
    # Preserve P1-P4 guard; extend only the named local transport in a new module.
    import requests
    from p5_guard import LocalGuard
    g=LocalGuard(ROOT,role,port);g.install();return g
def controls(start,stop):
    for line in sys.stdin:
        cmd=json.loads(line)
        if cmd['kind']=='clock':message('clock',token=cmd['token'],ts=N())
        elif cmd['kind']=='start':start.set()
        elif cmd['kind']=='stop':stop.set();return

def extract_sink(store,cid,turn,runtime):
    from aika.conversation_tasks import ConversationTaskRuntime
    original=ConversationTaskRuntime._execute;tree=ast.parse(textwrap.dedent(inspect.getsource(original))).body[0];nodes=[]
    for node in tree.body:
        if isinstance(node,ast.Try):break
        nodes.append(node)
    assert [n.name for n in nodes if isinstance(n,ast.FunctionDef)]==['flush','sink']
    factory=ast.FunctionDef(name='factory',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=n) for n in ['store','conversation_id','turn','research']],kwonlyargs=[],kw_defaults=[],defaults=[]),body=nodes+[ast.Return(ast.Tuple(elts=[ast.Name(id='sink',ctx=ast.Load()),ast.Name(id='flush',ctx=ast.Load())],ctx=ast.Load()))],decorator_list=[])
    ns=dict(original.__globals__);exec(compile(ast.fix_missing_locations(ast.Module(body=[factory],type_ignores=[])),'<p5-original-sink>','exec'),ns)
    return (*ns['factory'](store,cid,turn,runtime),hashlib.sha256(ast.dump(ast.Module(body=nodes,type_ignores=[])).encode()).hexdigest())

def server(a):
    g=guard_for('server',a.port)
    from contextlib import contextmanager
    @contextmanager
    def denied_connection():raise AssertionError('unexpected source query');yield
    stub=types.SimpleNamespace(pool=types.SimpleNamespace(connection=denied_connection))
    deps=types.ModuleType('aika.api_deps');deps.source_reader=lambda:types.SimpleNamespace(store=stub);deps._cached_qa_engine=lambda:types.SimpleNamespace(retrieval_store=stub)
    sys.modules['aika.api_deps']=deps
    from replay_fixture import load_fixture,ReplayProducer
    from isolation import SnapshotSources
    from aika.conversation_store import ConversationStore
    from aika.research_state import ResearchState
    from aika.research_runtime import TaskResearchRuntime
    from aika.research_context import ContextBudget
    from aika.langgraph_runner import LangGraphAgentRunner
    from aika import conversation_store as cs,langgraph_runner as runner_module,api_streaming as streaming
    from fastapi import FastAPI
    from fastapi.responses import StreamingResponse
    import uvicorn
    case=Path(a.case);sh=State(case/'shared.bin');meta,frames=load_fixture()
    if a.fragments:frames=frames[:a.fragments]
    cid,tid=meta['conversation_id'],meta['task_id'];store=ConversationStore(case/'conversations');seed=store.task(cid,tid)
    state=ResearchState.model_validate(seed['research']);store.workspace.verify(state);ec=state.effective_config
    runtime=TaskResearchRuntime(store,cid,tid,state.attempt_id,budget=ContextBudget(*(ec[k] for k in ['context_window','context_output_reserve','context_overhead','context_margin'])),source_status=SnapshotSources(state))
    runtime.active_generation=next(o for o in state.budget.operations if o.operation_id==meta['generation_id'])
    sink,flush,adapter=extract_sink(store,cid,seed,runtime)
    rows={k:[] for k in ['queue','batches','durable','locks','capture','projection','yield','send','heartbeat']}
    from counts import CallCounts
    counts=CallCounts();counts.install()
    main_ident=threading.get_ident();capture_id=[0];captured_seq=[meta['last_seq']]
    class Lock:
        def __init__(self,original,name):self.original=original;self.name=name;self.local=threading.local()
        def acquire(self,*args,**kw):
            stack=getattr(self.local,'stack',[])
            row=[self.name,'sse' if threading.get_ident()==main_ident else 'persistence',N(),0,0,len(stack)]
            rows['locks'].append(row);ok=self.original.acquire(*args,**kw);row[3]=N()
            if ok:stack.append(row);self.local.stack=stack
            return ok
        def release(self):
            row=self.local.stack.pop();row[4]=N();self.original.release()
        def __enter__(self):self.acquire();return self
        def __exit__(self,*exc):self.release()
    class LockMap(dict):
        def setdefault(self,key,default=None):
            if key not in self:self[key]=Lock(default,'conversation')
            return self[key]
    cs._LOCKS=LockMap({k:Lock(v,'conversation') for k,v in cs._LOCKS.items()});cs._LOCKS_GUARD=Lock(cs._LOCKS_GUARD,'map')
    original_write=store._write;previous_seq=[meta['last_seq']]
    def durable_write(path,conversation):
        result=original_write(path,conversation);end=N();turn=next(t for t in conversation['turns'] if t['task_id']==tid)
        # Record only new tail; no whole-document serialization/hash in wrapper.
        for e in turn['events'][previous_seq[0]:]:rows['durable'].append((e['seq'],end,e['type'],len(e.get('content','')),e.get('revision')))
        previous_seq[0]=turn['events'][-1]['seq'];return result
    store._write=durable_write
    original_event=runtime.event
    def event(e):
        start=N();result=original_event(e);end=N()
        if e.get('type')=='answer_delta':
            rows['batches'].append((start,end,len(e['content'])));sh.set('last_commit',end);sh.set('commits',len(rows['batches']))
        return result
    runtime.event=event
    original_capture=store.capture
    def capture(*args,**kw):
        start=N();result=original_capture(*args,**kw);end=N();capture_id[0]+=1
        turn=next(t for t in result['turns'] if t['task_id']==tid);captured_seq[0]=turn['events'][-1]['seq']
        rows['capture'].append((capture_id[0],start,end,captured_seq[0]));return result
    store.capture=capture
    original_projection=streaming.public_conversation
    def projection(*args,**kw):
        start=N();result=original_projection(*args,**kw);end=N();rows['projection'].append((capture_id[0],start,end,captured_seq[0]));return result
    streaming.public_conversation=projection
    class CountQueue(queue.Queue):
        def _put(self,e):
            super()._put(e)
            if e.get('type')=='answer_delta':
                sh.set('enqueued',sh.get('enqueued')+1);sh.set('max_backlog',max(sh.get('max_backlog'),sh.get('enqueued')-sh.get('dequeued')))
                rows['queue'].append((N(),sh.get('enqueued'),sh.get('dequeued')))
        def _get(self):
            e=super()._get()
            if e.get('type')=='answer_delta':
                now=N();sh.set('dequeued',sh.get('dequeued')+1)
                if not sh.get('first_get'):sh.set('first_get',now)
                rows['queue'].append((now,sh.get('enqueued'),sh.get('dequeued')))
            return e
    runner_module.queue=types.SimpleNamespace(Queue=CountQueue)
    class Recorder:
        def planned(self,e,planned):sh.set('max_enqueue_lag',max(sh.get('max_enqueue_lag'),N()-planned))
        def emit(self,kind,**kw):
            if kind=='producer_start':sh.set('start',kw['start_ns'])
            if kind=='producer_finished':
                sh.set('producer_end',N());sh.set('producer_complete',1);sh.set('producer_end_backlog',sh.get('enqueued')-sh.get('dequeued'))
    producer=ReplayProducer(frames,a.rate or 20,Recorder());runner=object.__new__(LangGraphAgentRunner);runner.research_runtime=runtime;runner._invoke=producer.invoke
    start_event=threading.Event();stop_event=threading.Event();dumped=[False]
    def dump():
        if dumped[0]:return
        dumped[0]=True;write(case/'call-counts.json',counts.snapshot());write(case/'server-trace.json',rows);write(case/'server-guard.json',{'denied':dict(g.counts),'allowed_local':g.allowed})
        write(case/'adapter.json',{'ast_sha256':adapter});write(case/'server-state.json',sh.snapshot())
    def terminate(sig,frame):
        signal.signal(signal.SIGTERM,signal.SIG_IGN);producer.cancel.set();dump();os._exit(124)
    signal.signal(signal.SIGTERM,terminate)
    threading.Thread(target=controls,args=(start_event,stop_event),daemon=True).start()
    def consume():
        try:
            for e in runner.run_stream('offline remediation P1 replay; no graph'):
                if e['type']=='answer_delta':sink(e);sh.set('last_accept',N())
            flush();sh.set('persist_end',N());message('persisted',ts=sh.get('persist_end'))
        except BaseException as exc:
            write(case/'server-error.json',{'type':type(exc).__name__,'message':str(exc)});message('error',error=str(exc));raise
    app=FastAPI()
    async def blocks():
        stream=streaming.conversation_task_events(store,cid,tid,0)
        try:
            async for block in stream:
                match=re.search(r'^id: (\d+)',block)
                if match:rows['yield'].append((int(match[1]),N(),capture_id[0]))
                yield block
        finally:await stream.aclose()
    @app.get('/events')
    async def events():return StreamingResponse(blocks(),media_type='text/event-stream',headers={'Cache-Control':'no-cache','X-Accel-Buffering':'no'})
    class SendProbe:
        def __init__(self,app):self.app=app
        async def __call__(self,scope,receive,send):
            async def wrapped(msg):
                seq=None
                if msg['type']=='http.response.body':
                    match=re.search(rb'^id: (\d+)',msg.get('body',b''))
                    if match:seq=int(match[1])
                before=N();await send(msg);after=N()
                if seq is not None:rows['send'].append((seq,before,after))
            await self.app(scope,receive,wrapped)
    listener=socket.socket(fileno=a.fd)
    assert listener.getsockname()==('127.0.0.1',a.port)
    svc=uvicorn.Server(uvicorn.Config(SendProbe(app),host='127.0.0.1',port=a.port,log_level='error',lifespan='off',loop='asyncio',http='h11',timeout_graceful_shutdown=2,access_log=False))
    async def main():
        task=asyncio.create_task(svc.serve(sockets=[listener]))
        while not svc.started:
            if task.done():await task
            await asyncio.sleep(.01)
        message('ready',ts=N())
        async def heartbeat():
            planned=N()+50_000_000
            while not stop_event.is_set():
                await asyncio.sleep(max(0,(planned-N())/1e9));actual=N();missed=max(0,(actual-planned)//50_000_000)
                rows['heartbeat'].append((planned,actual,missed));planned+=(missed+1)*50_000_000
        hb=asyncio.create_task(heartbeat())
        while not start_event.is_set() and not stop_event.is_set():await asyncio.sleep(.005)
        counts.mark_start()
        if a.group=='idle':
            sh.set('start',N());await asyncio.sleep(a.idle_seconds);sh.set('persist_end',N());message('persisted',ts=sh.get('persist_end'))
        elif not stop_event.is_set():asyncio.create_task(asyncio.to_thread(consume))
        while not stop_event.is_set():await asyncio.sleep(.01)
        producer.cancel.set();hb.cancel();svc.should_exit=True
        await task;dump()
    asyncio.run(main())

def parse_block(block):
    event=None;seq=None;payload=[]
    for line in block.splitlines():
        if line.startswith('event:'):event=line[6:].strip()
        elif line.startswith('id:'):seq=int(line[3:].strip())
        elif line.startswith('data:'):payload.append(line[5:].lstrip())
    return seq,event,json.loads('\n'.join(payload)) if payload else {}

def client(a):
    g=guard_for('client',a.port)
    import httpx
    case=Path(a.case);sh=State(case/'shared.bin');meta=json.loads((ROOT/'p3-fixture/fixture.json').read_text())
    frames=[json.loads(s) for s in (ROOT/'p3-fixture/fragments.jsonl').read_text().splitlines()]
    if a.fragments:frames=frames[:a.fragments]
    expected=''.join(f['content'] for f in frames)
    rows=[];anomalies=[];parts=[];last=0;began=N();caught=None;headers=None;received=None
    start_event=threading.Event();stop_event=threading.Event()
    threading.Thread(target=controls,args=(start_event,stop_event),daemon=True).start()
    def dump():
        write(case/'client-events.json',rows);write(case/'client-anomalies.json',anomalies)
        write(case/'client-timing.json',{'begin_ns':began,'headers_ns':headers,'caught_ns':caught,'received_ns':received,'last_seq':last,'chars':sum(map(len,parts))})
        (case/'received-prefix.txt').write_text(''.join(parts));write(case/'client-guard.json',{'denied':dict(g.counts),'allowed_local':g.allowed})
    def terminate(sig,frame):signal.signal(signal.SIGTERM,signal.SIG_IGN);dump();os._exit(124)
    signal.signal(signal.SIGTERM,terminate)
    try:
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=None) as c:
            with c.stream('GET',f'http://127.0.0.1:{a.port}/events') as response:
                headers=N();assert response.status_code==200 and response.headers['content-type'].startswith('text/event-stream')
                block=[]
                for line in response.iter_lines():
                    if line!='':block.append(line);continue
                    if not block:continue
                    seq,kind,data=parse_block('\n'.join(block));block=[];ts=N()
                    if seq is None:
                        if kind is not None:anomalies.append({'kind':kind,'seq':None,'ts':ts})
                        continue
                    if seq!=last+1:anomalies.append({'kind':'gap_or_duplicate','expected':last+1,'actual':seq,'ts':ts})
                    last=seq;sh.set('client_seq',last);rows.append((seq,ts,kind,len(data.get('content',''))))
                    if seq==meta['last_seq']:
                        caught=ts;message('caught',ts=ts,seq=seq)
                    if seq>meta['last_seq'] and kind=='answer_delta':
                        parts.append(data.get('content',''));sh.set('client_chars',sum(map(len,parts)))
                        if sum(map(len,parts))>=len(expected):
                            received=ts;assert ''.join(parts)==expected;break
        assert received and not anomalies
        message('received',ts=received,seq=last,chars=len(expected));dump()
        while not stop_event.wait(.02):pass
    except BaseException as exc:
        dump();write(case/'client-error.json',{'type':type(exc).__name__,'message':str(exc)});message('error',error=str(exc));raise

def pin_check():
    from replay_fixture import load_fixture
    return load_fixture()

class Peer:
    def __init__(self,cmd,log,pass_fds=()):
        self.log=open(log,'w');self.p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=self.log,pass_fds=pass_fds,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},bufsize=0);self.messages=[];self.pending=[];self.buffer=b'';self.token=0
    def send(self,kind,**kw):self.p.stdin.write((json.dumps({'kind':kind,**kw})+'\n').encode());self.p.stdin.flush()
    def read(self,seconds=0):
        if b'\n' not in self.buffer and select.select([self.p.stdout],[],[],seconds)[0]:
            self.buffer+=os.read(self.p.stdout.fileno(),65536)
        if b'\n' in self.buffer:
            line,self.buffer=self.buffer.split(b'\n',1);msg=json.loads(line);self.messages.append(msg)
            if msg['kind']=='error':raise RuntimeError(msg)
            return msg
        return None
    def poll(self,seconds=0):return self.pending.pop(0) if self.pending else self.read(seconds)
    def until(self,kind,timeout=120,token=None):
        for i,msg in enumerate(self.pending):
            if msg['kind']==kind and (token is None or msg.get('token')==token):return self.pending.pop(i)
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            msg=self.read(.05)
            if msg:
                if msg['kind']==kind and (token is None or msg.get('token')==token):return msg
                self.pending.append(msg)
            if self.p.poll() is not None:raise RuntimeError(f'peer exited {self.p.returncode}: {self.log.name}')
        raise TimeoutError(kind)
    def calibrate(self):
        samples=[]
        for i in range(11):
            self.token+=1;sent=N();self.send('clock',token=self.token);msg=self.until('clock',token=self.token);recv=N();samples.append([sent,recv,msg['ts']])
        best=min(samples,key=lambda x:x[1]-x[0]);offset=best[2]-(best[0]+best[1])//2
        return {'samples':samples,'offset_child_minus_parent_ns':offset,'uncertainty_ns':(best[1]-best[0]+1)//2,'parent_end_ns':N()}
    def stop(self,expired=False):
        if self.p.poll() is None:
            if expired:self.p.terminate()
            else:self.send('stop')
            try:self.p.wait(timeout=10)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
        self.log.close()

def telemetry(pid):
    try:
        stat=Path(f'/proc/{pid}/stat').read_text().split();return [N(),pid,int(stat[13]),int(stat[14]),int(stat[23]),list(os.getloadavg())]
    except FileNotFoundError:return [N(),pid,None,None,None,list(os.getloadavg())]

def drive(a):
    from replay_fixture import clone_seed
    meta,frames=pin_check();out=ROOT/'runs'/('p1-'+('warmup-probe-' if a.warmup else 'probe-' if a.probe else '')+str(time.time_ns()));out.mkdir();print(out,flush=True)
    schedule=[(0,'idle',i,60) for i in range(1,4)]+[(rate,group,rep,0) for rate in [20,5] for rep,order in [(1,'BC'),(2,'CB'),(3,'BC')] for group in order]
    if a.warmup:schedule=[(rate,group,0,0) for rate in [20,5] for group in 'BC']
    if a.probe:schedule=[(0,'idle',0,1),(20,'B',0,0),(20,'C',0,0),(5,'B',0,0),(5,'C',0,0),(20,'C',-1,0)]
    write(out/'config.json',{'mode':'Explore','cache':'warm-cache','schedule':schedule,'scripts_sha256':{n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in ['driver.py','p5_guard.py','counts.py','pins.py','replay_fixture.py']},'p3_fixture_sha256':hashlib.sha256((ROOT/'p3-fixture/fixture.json').read_bytes()).hexdigest(),'clock':'perf_counter_ns; 11 IPC samples before/after','heartbeat_period_ms':50,'timeouts':meta['effective_run_timeouts_seconds'],'python':sys.version,'uname':list(os.uname()),'cpu_count':os.cpu_count(),'baseline':'contemporary lightweight B/C; P4 historical reference only'})
    results=[]
    for index,(rate,group,rep,idle) in enumerate(schedule,1):
        setup_begin=N();case=out/f'{index:02}-{rate}-{group}-{rep}';case.mkdir();sh=State(case/'shared.bin',True);clone_seed(case/'conversations');copy_end=N()
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(128);port=listener.getsockname()[1]
        common=['--case',str(case),'--port',str(port),'--rate',str(rate),'--group',group]
        if a.probe or a.warmup:common+=['--fragments','8']
        print('START '+case.name,flush=True);peers=[];measurements=[];clock={};error=None;expired=False;persisted=False;received=group!='C';start_parent=None
        try:
            srv=Peer([sys.executable,str(Path(__file__)),'server',*common,'--fd',str(listener.fileno()),'--idle-seconds',str(idle)],case/'server.log',(listener.fileno(),));peers.append(srv);listener.close();srv.until('ready');clock['server_before']=srv.calibrate()
            cli=None
            if group=='C':
                cli=Peer([sys.executable,str(Path(__file__)),'client',*common],case/'client.log');peers.append(cli);clock['client_before']=cli.calibrate();cli.until('caught')
            limit=.15 if rep==-1 else idle+5 if group=='idle' else meta['effective_run_timeouts_seconds'][str(rate)]
            srv.send('start');start_parent=N();last_sample=0
            while True:
                for peer in peers:
                    msg=peer.poll(.005)
                    if msg:
                        if msg['kind']=='persisted':persisted=True
                        if msg['kind']=='received':received=True
                    if peer.p.poll() is not None:raise RuntimeError(f'peer exited early: {peer.log.name}')
                now=N()
                if now-last_sample>=1_000_000_000:
                    measurements.extend(telemetry(p.p.pid) for p in peers);last_sample=now
                if persisted and received:break
                start=sh.get('start')
                if start and limit>2 and (now-start)/1e9>=limit-1 and 'server_near_cutoff' not in clock:
                    clock['server_near_cutoff']=srv.calibrate()
                    if cli:clock['client_near_cutoff']=cli.calibrate()
                if (start and (now-start)/1e9>=limit) or (not start and (now-start_parent)/1e9>=120):expired=True;break
            # Calibrate before shutdown even on a truncated run. Snapshot cutoff explicitly.
            cutoff=N();snapshot=sh.snapshot()
            if not expired:
                clock['server_after']=srv.calibrate()
                if cli:clock['client_after']=cli.calibrate()
            for peer in reversed(peers):peer.stop(expired)
            if expired:
                # Post-stop calibration is impossible; retain pre-run uncertainty and mark drift unavailable.
                clock['after_unavailable_reason']='protection deadline; peers terminated immediately; use near-cutoff calibration when available'
        except BaseException as exc:
            error={'type':type(exc).__name__,'message':str(exc)};cutoff=N();snapshot=sh.snapshot()
            for peer in reversed(peers):peer.stop(True)
        finally:
            listener.close()
        row={'run_id':case.name,'rate':rate,'group':group,'repeat':rep,'phase':'warmup' if a.warmup else 'probe' if a.probe else 'baseline' if group=='idle' else 'formal','status':'failed' if error else 'unfinished' if expired else 'completed','persistence_complete':persisted,'http_complete':received if group=='C' else None,'cutoff_ns':cutoff,'start_parent_ns':start_parent,'limit_s':limit if start_parent else None,'state_at_cutoff':snapshot,'error':error}
        row['setup_begin_ns']=setup_begin;row['copy_end_ns']=copy_end
        write(case/'ipc.json',[p.messages for p in peers])
        write(case/'result.json',row);write(case/'clock.json',clock);write(case/'telemetry.json',measurements);results.append(row);write(out/'runs.json',results)
        print('DONE '+json.dumps(row),flush=True)
        if error:raise RuntimeError(error)
        if a.probe and rep==-1:assert expired
    pin_check();write(out/'execution-complete.json',{'rounds':len(results),'status':'completed','unfinished':sum(r['status']=='unfinished' for r in results)});print('COMPLETE '+str(out),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['drive','server','client']);p.add_argument('--probe',action='store_true');p.add_argument('--warmup',action='store_true');p.add_argument('--case');p.add_argument('--port',type=int);p.add_argument('--fd',type=int);p.add_argument('--rate',type=int);p.add_argument('--group');p.add_argument('--fragments',type=int);p.add_argument('--idle-seconds',type=float,default=60);a=p.parse_args()
    {'drive':drive,'server':server,'client':client}[a.mode](a)
