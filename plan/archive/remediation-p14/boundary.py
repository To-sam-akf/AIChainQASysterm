"""Independent real HTTP cursor reconnect and controlled SIGKILL probes.

No timing from these controlled probes enters the performance samples.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import types


def write(path,value):path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n')
def sha(value):return hashlib.sha256(value).hexdigest()
def tree(path):return {str(p.relative_to(path)):sha(p.read_bytes()) for p in path.rglob('*') if p.is_file()}


def configure(args):
    sys.dont_write_bytecode=True
    os.environ.update(AIKA_SSE_VARIANT='combined',QA_MODE='demo',QA_DISABLE_POSTGRES='true',
        AIKA_STREAM_COALESCE_ENABLED=str(args.variant=='D').lower())
    sys.path.insert(0,str(args.root/'probe'))
    import driver
    return driver


def guarded(args):
    driver=configure(args)
    guard=driver.guard_for('client' if args.mode=='client' else 'server',args.port or 0)
    from contextlib import contextmanager
    @contextmanager
    def denied():raise AssertionError('unexpected source service');yield
    stub=types.SimpleNamespace(pool=types.SimpleNamespace(connection=denied))
    deps=types.ModuleType('aika.api_deps')
    deps.source_reader=lambda:types.SimpleNamespace(store=stub)
    deps._cached_qa_engine=lambda:types.SimpleNamespace(retrieval_store=stub)
    sys.modules['aika.api_deps']=deps
    return driver,guard


def source_runtime(args):
    from replay_fixture import load_fixture,clone_seed
    from isolation import SnapshotSources
    from aika.conversation_store import ConversationStore
    from aika.research_state import ResearchState
    from aika.research_runtime import TaskResearchRuntime
    from aika.research_context import ContextBudget
    meta,frames=load_fixture()
    clone_seed(args.case/'conversations')
    store=ConversationStore(args.case/'conversations')
    cid,tid=meta['conversation_id'],meta['task_id']
    state=ResearchState.model_validate(store.task(cid,tid)['research'])
    ec=state.effective_config
    runtime=TaskResearchRuntime(store,cid,tid,state.attempt_id,
        budget=ContextBudget(*(ec[k] for k in ['context_window','context_output_reserve','context_overhead','context_margin'])),
        source_status=SnapshotSources(state))
    runtime.active_generation=next(o for o in state.budget.operations if o.operation_id==meta['generation_id'])
    return store,cid,tid,runtime,meta,frames


def worker(args):
    driver,guard=guarded(args)
    if args.mode=='client':
        import httpx
        meta=json.loads((args.root/'p3-fixture/fixture.json').read_text())
        cursor=meta['last_seq'];parts=[];received=[];legs=[]
        expected=''.join(json.loads(line)['content'] for line in (args.root/'p3-fixture/fragments.jsonl').read_text().splitlines())
        with httpx.Client(trust_env=False,timeout=30) as client:
            for leg in [1,2]:
                entries=[];deltas=0
                with client.stream('GET',f'http://127.0.0.1:{args.port}/events',params={'after_seq':cursor}) as response:
                    assert response.status_code==200
                    block=[]
                    for line in response.iter_lines():
                        if line:block.append(line);continue
                        if not block:continue
                        seq,kind,data=driver.parse_block('\n'.join(block));block=[]
                        if seq is None:continue
                        assert seq==cursor+1,(cursor,seq)
                        cursor=seq;entries.append(seq);received.append(seq)
                        if kind=='answer_delta':parts.append(data['content']);deltas+=1
                        if leg==1 and deltas==2 or leg==2 and len(''.join(parts))==len(expected):break
                legs.append(entries)
        actual=''.join(parts)
        assert actual==expected and set(legs[0]).isdisjoint(legs[1])
        write(args.case/'client-result.json',dict(legs=legs,seq=received,characters=len(actual),
            input_sha256=sha(expected.encode()),received_sha256=sha(actual.encode()),guard_denied=dict(guard.counts)))
        assert not guard.counts
        return
    if args.mode=='inspect':
        from aika.conversation_store import ConversationStore
        from aika.research_state import readable_research
        meta=json.loads((args.root/'p3-fixture/fixture.json').read_text())
        store=ConversationStore(args.case/'conversations')
        before=tree(store.directory)
        turn=store.task(meta['conversation_id'],meta['task_id'])
        seed=json.loads((args.root/'p3-fixture/seed'/('conversation_'+meta['conversation_id']+'.json')).read_text())['turns'][0]
        ready=json.loads((args.case/'ready.json').read_text())
        suffix=turn['answer'][len(seed['answer']):]
        assert sha(suffix.encode())==ready['committed_sha256'] and len(suffix)==ready['committed_characters']
        assert turn['research']=={**seed['research'],'revision':turn['research']['revision']}
        assert turn['events'][:len(seed['events'])]==seed['events']
        assert len({e['event_id'] for e in turn['events']})==len(turn['events'])
        assert [e['seq'] for e in turn['events']]==list(range(1,len(turn['events'])+1))
        store.workspace.verify(readable_research(turn['research']))
        assert tree(store.directory)==before and not guard.counts
        write(args.case/'inspect-result.json',dict(committed_characters=len(suffix),read_only=True,
            uncommitted_observed_characters=ready['received_characters']-len(suffix),
            tail=ready['tail'],guard_denied=dict(guard.counts),scope='controlled between-writes SIGKILL, not mid-fsync or token continuation'))
        return
    store,cid,tid,runtime,meta,frames=source_runtime(args)
    if args.mode=='cut':
        from aika.langgraph_runner import LangGraphAgentRunner
        from aika.conversation_sink import TaskEventSink
        from aika.stream_coalescer import StreamCoalescer
        inner=TaskEventSink(store,cid,tid,runtime,clock=lambda:0)
        sink=StreamCoalescer(inner,clock=lambda:0) if args.variant=='D' else inner
        runtime.delivery_sink=sink
        for index,frame in enumerate(frames[:64],1):
            runtime.observe_model_fragment(types.SimpleNamespace(content=frame['content']))
            LangGraphAgentRunner._callback({'research_runtime':runtime,'progress_callback':sink},
                {'type':'answer_delta','content':frame['content']})
            if index==32:sink.flush()
        turn=store.task(cid,tid)
        seed=json.loads((args.root/'p3-fixture/seed'/('conversation_'+cid+'.json')).read_text())['turns'][0]
        suffix=turn['answer'][len(seed['answer']):]
        expected=''.join(f['content'] for f in frames[:32])
        assert suffix==expected
        write(args.case/'ready.json',dict(committed_characters=len(suffix),committed_sha256=sha(suffix.encode()),
            received_characters=sum(len(f['content']) for f in frames[:64]),tail=sink.report_tail(),
            clock='held at zero to force a known uncommitted tail; not a performance sample'))
        driver.message('ready')
        threading.Event().wait()
        return
    assert args.mode=='server'
    # Five real atomic commits containing all original P3 text. This prepares a
    # read-only full-prefix fixture, not a model or performance replay.
    for offset in range(0,len(frames),400):
        runtime.event({'type':'answer_delta','content':''.join(f['content'] for f in frames[offset:offset+400])})
    before=tree(store.directory)
    execution=[]
    def forbidden(*args,**kwargs):execution.append(1);raise AssertionError('GET attempted execution')
    from aika.langgraph_runner import LangGraphAgentRunner
    from aika.research_runtime import TaskResearchRuntime
    LangGraphAgentRunner.run_stream=forbidden
    for name in ['event','commit','publish']:setattr(TaskResearchRuntime,name,forbidden)
    from aika import api_streaming
    from aika.sse_workers import shutdown_sse_pool
    from fastapi import FastAPI
    from fastapi.responses import StreamingResponse
    import uvicorn
    app=FastAPI()
    @app.get('/events')
    async def events(after_seq:int=0):
        return StreamingResponse(api_streaming.conversation_task_events(store,cid,tid,after_seq),media_type='text/event-stream')
    listener=socket.socket(fileno=args.fd)
    service=uvicorn.Server(uvicorn.Config(app,log_level='error',lifespan='off'))
    start,stop=threading.Event(),threading.Event()
    threading.Thread(target=driver.controls,args=(start,stop),daemon=True).start()
    async def run():
        task=asyncio.create_task(service.serve(sockets=[listener]))
        while not service.started:await asyncio.sleep(.01)
        driver.message('ready')
        while not stop.is_set():await asyncio.sleep(.02)
        service.should_exit=True
        await task
        await asyncio.to_thread(shutdown_sse_pool)
    asyncio.run(run())
    assert tree(store.directory)==before and not execution and not guard.counts
    write(args.case/'server-result.json',dict(GET_bytes_unchanged=True,execution_attempts=execution,guard_denied=dict(guard.counts)))


def drive(args):
    driver=configure(args)
    out=args.root/'probe/boundaries'
    out.mkdir()
    rows=[]
    script=Path(__file__).resolve()
    for variant in ['C','D']:
        case=out/('reconnect-'+variant);case.mkdir()
        listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(128)
        port=listener.getsockname()[1]
        common=['--root',str(args.root),'--case',str(case),'--port',str(port),'--variant',variant]
        server=driver.Peer([sys.executable,str(script),'server',*common,'--fd',str(listener.fileno())],case/'server.log',(listener.fileno(),))
        listener.close()
        try:
            server.until('ready',timeout=60)
            with (case/'client.log').open('w') as log:
                subprocess.run([sys.executable,str(script),'client',*common],check=True,stdout=log,stderr=subprocess.STDOUT)
        finally:server.stop()
        rows.append(dict(kind='reconnect',variant=variant,client=json.loads((case/'client-result.json').read_text()),server=json.loads((case/'server-result.json').read_text())))
        case=out/('cut-'+variant);case.mkdir()
        common=['--root',str(args.root),'--case',str(case),'--variant',variant]
        process=driver.Peer([sys.executable,str(script),'cut',*common],case/'cut.log')
        try:
            process.until('ready',timeout=60)
            process.p.kill();process.p.wait(10)
            assert process.p.returncode==-signal.SIGKILL
        finally:process.stop(True)
        with (case/'inspect.log').open('w') as log:
            subprocess.run([sys.executable,str(script),'inspect',*common],check=True,stdout=log,stderr=subprocess.STDOUT)
        rows.append(dict(kind='SIGKILL',variant=variant,exit_code=-signal.SIGKILL,inspection=json.loads((case/'inspect-result.json').read_text())))
    write(out/'results.json',rows)
    print(json.dumps(dict(cases=len(rows),status='passed')))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode',choices=['drive','server','client','cut','inspect'])
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--case',type=Path)
    parser.add_argument('--variant',default='C')
    parser.add_argument('--port',type=int)
    parser.add_argument('--fd',type=int)
    args=parser.parse_args()
    (drive if args.mode=='drive' else worker)(args)
