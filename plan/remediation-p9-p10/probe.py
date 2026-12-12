"""Real local HTTP blocking/heartbeat/disconnect probes; no model or database.

Run with ROOT and a frozen variant name. Writes only new probe directories.
"""
import argparse
import asyncio
import gc
import json
from pathlib import Path
import resource
import socket
import sys
import threading
import time
import tracemalloc
import types
from types import SimpleNamespace

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('root',type=Path)
parser.add_argument('variant')
args=parser.parse_args()
sys.path[:0]=[str(args.root/args.variant),str(Path(__file__).resolve().parents[1]/'remediation-p1')]
# The source guard forbids database imports, physical models and all connections
# except this probe's inherited 127.0.0.1 listener and the named client port.
import requests
listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen(128)
port=listener.getsockname()[1]
from p5_guard import LocalGuard
guard=LocalGuard(args.root,'client',port)
guard.install()
import httpx
import uvicorn
from fastapi import FastAPI,Request
from aika import api_streaming as streams
# Isolate the dependency container, as in the original local replay driver.
# Full Web imports optional database adapters even without opening connections;
# keep that import boundary closed for this scheduler-only probe.
deps=types.ModuleType('aika.api_deps')
def no_sources():raise AssertionError('fixture has no external source')
deps.source_reader=no_sources
from fastapi import HTTPException
deps.http_error_from_store=lambda exc:HTTPException(status_code=500,detail='probe read failed')
sys.modules['aika.api_deps']=deps
from aika.sse_workers import SSEWorkerPool,SSEConfig

N=time.perf_counter
out=args.root/('probes-'+args.variant+'-'+str(time.time_ns()))
out.mkdir()
results={'variant':args.variant,'config':vars(SSEConfig()),'blocking':[]}


def rss():
    return int(Path('/proc/self/statm').read_text().split()[1])*resource.getpagesize()


async def main():
    pool=SSEWorkerPool()
    streams.get_sse_pool=lambda:pool
    entered=threading.Event();release=threading.Event();slow={'kind':None};threads=[]
    document={'id':'c','turns':[{'task_id':'t','status':'running','answer':'saved',
        'events':[{'seq':1,'type':'answer_delta','content':'saved'}], 'recovery':{},'result':{}}]}
    def block():
        threads.append(threading.get_ident());entered.set();release.wait(60)
    def capture(_):
        if slow['kind']=='capture':block()
        return document
    store=SimpleNamespace(capture=capture,get=lambda _:document,task=lambda *a:document['turns'][0])
    original_projection=streams.public_conversation
    def projection(*a,**kw):
        if slow['kind']=='projection':block()
        return original_projection(*a,**kw)
    streams.public_conversation=projection
    if hasattr(streams,'public_increment'):
        original_increment=streams.public_increment
        def increment(*a,**kw):
            if slow['kind']=='projection':block()
            return original_increment(*a,**kw)
        streams.public_increment=increment
    app=FastAPI()
    @app.get('/health')
    async def health():return {'ok':True}
    @app.get('/events')
    async def events(request:Request):return await streams.stream_response(store,'c','t',request=request)
    server=uvicorn.Server(uvicorn.Config(app,log_level='error',lifespan='off',loop='asyncio',http='h11'))
    task=asyncio.create_task(server.serve(sockets=[listener]))
    while not server.started:
        if task.done():await task
        await asyncio.sleep(.005)
    async with httpx.AsyncClient(trust_env=False,base_url=f'http://127.0.0.1:{port}',timeout=3) as client:
        assert (await client.get('/health')).status_code==200
        for kind in ['capture','projection']:
            slow['kind']=kind;entered.clear();release.clear();threads.clear()
            began=N();heartbeats=[];health_rows=[];stop=asyncio.Event();looprows=[]
            async def ticker():
                planned=N()+.05
                while not stop.is_set():
                    await asyncio.sleep(max(0,planned-N()));actual=N()
                    looprows.append([planned,actual]);planned=actual+.05
            async def read():
                async with client.stream('GET','/events') as response:
                    assert response.status_code==200
                    async for line in response.aiter_lines():
                        if line.startswith(':'):heartbeats.append(N())
                        if line.startswith('id:'):return
            reader=asyncio.create_task(read());tick=asyncio.create_task(ticker())
            end=N()+2.25
            while N()<end:
                start=N();reply=await client.get('/health');health_rows.append([start,N(),reply.status_code])
                await asyncio.sleep(.1)
            assert entered.is_set() and heartbeats and not reader.done()
            retained=pool.stats();release.set();await asyncio.wait_for(reader,3)
            stop.set();await tick
            assert all(t!=threading.get_ident() for t in threads)
            assert max(end-start for start,end,_ in health_rows)<.5
            results['blocking'].append({'kind':kind,'begin':began,'heartbeats':heartbeats,
                'health':health_rows,'loop_ticks':looprows,'blocked_stats':retained,'thread_ids':threads.copy()})
        # Repeated early close, timeout and reconnect: cancelled captures still
        # occupy real worker/queue slots, so admission must stop growing.
        slow['kind']='capture';release.clear();entered.clear()
        tracemalloc.start();memory=[];stats=[];codes=[]
        async def disconnect():
            try:
                async with client.stream('GET','/events',timeout=.13) as response:
                    codes.append(response.status_code)
                    if response.status_code==200:
                        await asyncio.sleep(.015)
            except httpx.HTTPError as exc:codes.append(type(exc).__name__)
        for index in range(15):
            await asyncio.gather(*(disconnect() for _ in range(8)))
            await asyncio.sleep(.15)
            gc.collect();memory.append([index,rss(),*tracemalloc.get_traced_memory()]);stats.append(pool.stats())
            assert stats[-1]['running']<=2 and stats[-1]['queued']<=4 and stats[-1]['connections']<=8
        release.set();slow['kind']=None
        deadline=N()+3
        while (pool.stats()['running'] or pool.stats()['queued'] or pool.stats()['connections']) and N()<deadline:
            await asyncio.sleep(.02)
        assert pool.stats()['running']==pool.stats()['queued']==pool.stats()['connections']==0
        gc.collect();results['disconnects']={'attempts':120,'http_results':codes,'memory':memory,
            'pool':stats,'after_release':pool.stats(),'memory_scope':'fixed one-event fixture; RSS/current Python allocations, no arbitrary-session-size cap'}
        tracemalloc.stop()
    server.should_exit=True
    await task
    await asyncio.to_thread(pool.close)
    assert pool.stats()['threads']==0
    results['guard']={'denied':dict(guard.counts),'allowed_local':guard.allowed}
    assert not guard.counts

try:
    asyncio.run(main())
    results['status']='passed'
finally:
    (out/'probe.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
print(out)
