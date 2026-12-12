"""P8 isolated probes. Production methods retained; writes only named temporary case."""
import argparse, asyncio, hashlib, http.client, json, os, signal, socket, sys, threading, time, traceback, types
from pathlib import Path
sys.dont_write_bytecode=True
REPO=Path(__file__).resolve().parents[2]; ROOT=Path('/tmp/aika-stream-perf-yUs0ZU')
sys.path[:0]=[str(REPO),str(ROOT)]
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def sha(b):return hashlib.sha256(b).hexdigest()
def main(a):
    import requests
    if a.mode in ['server','client']:
        from p5_guard import LocalGuard
        g=LocalGuard(a.case,a.mode,a.port)
    else:
        from isolation import OfflineGuard
        g=OfflineGuard(a.case)
    g.install()
    from replay_fixture import load_fixture, clone_seed, tree_manifest, verify_pins
    from isolation import SnapshotSources
    meta,frames=load_fixture();cid,tid=meta['conversation_id'],meta['task_id']
    from aika.conversation_store import ConversationStore
    from aika.research_state import ResearchState
    from aika.research_runtime import TaskResearchRuntime
    from aika.research_context import ContextBudget
    # Offline source reader seam: any actual source query is an error.
    class Pool:
        def connection(self):raise AssertionError('unexpected source connection')
    deps=types.ModuleType('aika.api_deps');deps.source_reader=lambda:types.SimpleNamespace(store=types.SimpleNamespace(pool=Pool()))
    sys.modules['aika.api_deps']=deps
    def runtime(store):
        turn=store.task(cid,tid);s=ResearchState.model_validate(turn['research']);ec=s.effective_config
        rt=TaskResearchRuntime(store,cid,tid,s.attempt_id,budget=ContextBudget(*(ec[k] for k in ['context_window','context_output_reserve','context_overhead','context_margin'])),source_status=SnapshotSources(s))
        rt.active_generation=next(o for o in s.budget.operations if o.operation_id==meta['generation_id'])
        return rt,turn
    if a.mode=='client':
        from p6 import parse_block
        rows=[];cursor=meta['last_seq'];segments=[]
        for leg in [1,2]:
            c=http.client.HTTPConnection('127.0.0.1',a.port,timeout=30)
            c.request('GET',f'/events?after_seq={cursor}');res=c.getresponse();assert res.status==200
            block=[];legrows=[]
            while True:
                line=res.readline().decode('utf-8');assert line
                if line.strip():block.append(line.rstrip('\r\n'));continue
                seq,kind,data=parse_block('\n'.join(block));block=[]
                assert kind not in ['final','research_snapshot','resync'],kind
                if seq is None:continue
                assert seq==cursor+1,(seq,cursor);cursor=seq
                entry={'seq':seq,'type':kind,'data':data};rows.append(entry);legrows.append(entry)
                if kind=='answer_delta':segments.append(data['content'])
                if (leg==1 and len(legrows)==3) or cursor==a.last:break
            res.close();c.close()
            write(a.case/f'leg-{leg}.json',legrows)
        (a.case/'received.txt').write_text(''.join(segments))
        write(a.case/'client.json',{'rows':len(rows),'last_cursor':cursor,'sha256':sha(''.join(segments).encode()),'guard':dict(g.counts),'allowed_local':g.allowed});return
    if a.mode=='server':
        from aika.api_streaming import conversation_task_events
        from fastapi import FastAPI
        from fastapi.responses import StreamingResponse
        import uvicorn
        store=ConversationStore(a.case/'conversations');before=tree_manifest(a.case/'conversations');attempts=[]
        def forbidden(*args,**kw):attempts.append('execution');raise AssertionError('GET attempted research execution')
        from aika.langgraph_runner import LangGraphAgentRunner
        LangGraphAgentRunner.run_stream=forbidden;TaskResearchRuntime.event=forbidden;TaskResearchRuntime.publish=forbidden
        app=FastAPI()
        @app.get('/events')
        async def events(after_seq:int=0):return StreamingResponse(conversation_task_events(store,cid,tid,after_seq),media_type='text/event-stream')
        listener=socket.socket(fileno=a.fd)
        server=uvicorn.Server(uvicorn.Config(app,log_level='error',lifespan='off'))
        signal.signal(signal.SIGTERM,lambda *_:setattr(server,'should_exit',True))
        async def run():
            task=asyncio.create_task(server.serve(sockets=[listener]))
            while not server.started:await asyncio.sleep(.01)
            print('READY',flush=True)
            await task
        asyncio.run(run())
        assert tree_manifest(a.case/'conversations')==before
        write(a.case/'server.json',{'GET_bytes_unchanged':True,'execution_attempts':attempts,'guard':dict(g.counts)});return
    work=clone_seed(a.case/'conversations');store=ConversationStore(work);rt,turn=runtime(store)
    if a.mode=='publish':
        for directory in (work/'workspaces').rglob('*'):
            if directory.is_dir():directory.chmod(0o755)
        (work/'workspaces').chmod(0o755)
        # P3 seed has original completed comparison item and final_result but is running.
        s=rt.state();item=next(i for i in s.plan.items if i.kind=='comparison')
        final=store.workspace.read(cid,tid,s.manifest[item.result_refs[-1]].content_hash)
        before=(work/f'conversation_{cid}.json').read_bytes()
        originals={p:sha(p.read_bytes()) for p in (work/'workspaces').rglob('*.json')}
        try:rt.publish(final)
        except Exception as exc:
            (a.case/'current-code-stack.txt').write_text(traceback.format_exc())
            assert 'Partial outcome requires blocked items with explicit gaps' in traceback.format_exc(),traceback.format_exc()
            assert before==(work/f'conversation_{cid}.json').read_bytes()
            assert all(sha(p.read_bytes())==digest for p,digest in originals.items())
            added=[str(p.relative_to(work)) for p in (work/'workspaces').rglob('*.json') if p not in originals]
            write(a.case/'publish.json',{'label':'离线复现当前代码缺陷；非历史现场堆栈','exception':type(exc).__name__,'message':str(exc),'comparison_outcome':item.outcome,'unfinished_items':[{'id':i.id,'status':i.status,'gap_refs':i.gap_refs} for i in s.plan.items if i.status!='completed'],'report_chars':len(final['answer']),'report_sha256':sha(final['answer'].encode()),'conversation_unchanged':before==(work/f'conversation_{cid}.json').read_bytes(),'guard':dict(g.counts),'original_objects_unchanged':True,'new_unreferenced_objects':added})
        else:raise AssertionError('expected original partial publish defect')
        verify_pins();return
    # Terminate after a real sink accepts a nonempty uncommitted delta. Hold only the consumer.
    from p6 import extract_sink
    from p6_adapter import BatchAdapter
    from replay_fixture import ReplayProducer
    from aika.langgraph_runner import LangGraphAgentRunner
    sink,flush,ast_hash=extract_sink(store,cid,turn,rt)
    selected=frames[:64];raws={};outputs=[];accepted=[];produced=[];held=threading.Event()
    class Recorder:
        def planned(self,e,planned):
            row={'fragment':len(produced)+1,'char_start':sum(len(v['content']) for v in produced),'char_end':sum(len(v['content']) for v in produced)+len(e['content'])}
            produced.append(e);raws[id(e)]=row
        def emit(self,kind,**kw):
            if kind=='producer_finished':
                write(a.case/'producer-done.json',{'chars':sum(len(v['content']) for v in produced),'fragments':len(produced),'guard':dict(g.counts)})
    producer=ReplayProducer(selected,20,Recorder());runner=object.__new__(LangGraphAgentRunner);runner.research_runtime=rt
    def invoke(*args,progress_callback,**kw):
        adapter=BatchAdapter(progress_callback,True,outputs,lambda e,r:None)
        result=producer.invoke(*args,progress_callback=lambda e:adapter.accept(e,raws[id(e)]),**kw);adapter.close();return result
    runner._invoke=invoke
    for e in runner.run_stream('P8 original-fragment cut probe; no graph'):
        if e['type']!='answer_delta':continue
        sink(e);accepted.append(e['content'])
        pending=dict(zip(sink.__code__.co_freevars,[c.cell_contents for c in sink.__closure__]))['pending_delta']
        if len(accepted)>=10 and pending:
            saved=store.task(cid,tid);suffix=saved['answer'][len(turn['answer']):]
            write(a.case/'cut-ready.json',{'accepted_chars':sum(map(len,accepted)),'sink_pending_chars':sum(map(len,pending)),'saved_chars':len(suffix),'saved_sha256':sha(suffix.encode()),'emitted_chars':sum(r['chars'] for r in outputs),'guard':dict(g.counts),'ast_sha256':ast_hash})
            held.wait()  # parent sends SIGKILL after independent producer finishes; deliberately no flush
    raise AssertionError('cut boundary was not reached')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['client','server','cut','publish']);p.add_argument('--case',type=Path,required=True);p.add_argument('--port',type=int);p.add_argument('--fd',type=int);p.add_argument('--last',type=int);main(p.parse_args())
