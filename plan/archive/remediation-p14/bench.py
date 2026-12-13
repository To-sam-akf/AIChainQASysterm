"""Create new, guarded P14 experiments from immutable historical snapshots."""
import argparse
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('p13_builder',REPO/'plan/archive/remediation-p13/bench.py')
p13 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p13)
sub,write,sha = p13.builder.sub,p13.builder.write,p13.builder.sha


def variants(root):
    sources = json.loads((root/'sources.json').read_text())
    out = {name:dict(source=name,coalescing=False,notifications=False,catchup_seconds=.1)
           for name in ['p1','correctness','local','store','safety','threads','snapshot']}
    out['combined_poll'] = dict(source='combined',coalescing=False,notifications=False,catchup_seconds=.1)
    out['combined'] = dict(source='combined',coalescing=False,notifications=True,catchup_seconds=1)
    out['coalesced'] = dict(source='combined',coalescing=True,notifications=True,catchup_seconds=1)
    for value in out.values():
        value['repo'] = sources[value['source']]['path']
    return out


def schedule(specs, short):
    # C/D and B/C orders are BC/CD, DC/CB, BC/CD, respectively. Each
    # adjacent source comparison is forward, reverse, forward within a rate.
    names = list(specs)
    warm = [[rate,group,0,0,name,'warmup'] for rate in [20,5] for name in names
            for group in ('C' if name=='coalesced' else 'BC')]
    if short:
        return [[20,group,0,0,name,'short_probe'] for name in names
                for group in ('C' if name=='coalesced' else 'BC')]
    formal = [[rate,group,repeat,0,name,'full_replay'] for rate in [20,5]
              for repeat in [1,2,3] for name in (names[::-1] if repeat==2 else names)
              for group in ('C' if name=='coalesced' else 'CB' if repeat==2 else 'BC')]
    return warm+formal


def configure(root,stage,short=False):
    # Reuse the already reviewed P13 transport and guards, not its measurements.
    p13.configure(root,'sources/combined',stage,short)
    target = root/stage
    specs = variants(root)
    source = (target/'driver.py').read_text()
    start,end = source.index('def extract_sink('),source.index('\ndef server(')
    legacy = (REPO/'plan/archive/remediation-p1/driver.py').read_text()
    legacy = legacy[legacy.index('def extract_sink('):legacy.index('\ndef server(')]
    legacy = legacy.replace('def extract_sink(', 'def legacy_sink(',1)
    factory = '''def extract_sink(store,cid,turn,runtime):
    if (REPO/'aika/stream_coalescer.py').exists():
        from aika.stream_coalescer import task_delivery_sink
        sink=task_delivery_sink(store,cid,turn['task_id'],runtime)
    elif (REPO/'aika/conversation_sink.py').exists():
        from aika.conversation_sink import TaskEventSink
        sink=TaskEventSink(store,cid,turn['task_id'],runtime)
    else:
        return legacy_sink(store,cid,turn,runtime)
    return sink,sink.flush,hashlib.sha256(inspect.getsource(type(sink)).encode()).hexdigest()
'''
    source = source[:start]+legacy+'\n'+factory+source[end:]
    source = sub(source,"os.environ['AIKA_STREAM_COALESCE_ENABLED']=str(variant=='candidate').lower()", """spec=json.loads((ROOT/'config.json').read_text())['variants'][variant]
        os.environ['AIKA_STREAM_COALESCE_ENABLED']=str(spec['coalescing']).lower()
        os.environ['AIKA_SSE_NOTIFICATIONS_ENABLED']=str(spec['notifications']).lower()
        os.environ['AIKA_SSE_CATCHUP_SECONDS']=str(spec['catchup_seconds'])""")
    # Top-level defaults must not overwrite the settings inherited by children.
    source = sub(source,"AIKA_SSE_CATCHUP_SECONDS='1',AIKA_SSE_NOTIFICATIONS_ENABLED='true',",'')
    source = sub(source,"sink,flush,adapter=extract_sink(store,cid,seed,runtime)",
        "sink,flush,adapter=extract_sink(store,cid,seed,runtime);raw_returned=[0,0]")
    source = sub(source,"LangGraphAgentRunner._callback({'research_runtime':runtime},e);sh.set('last_accept',N())",
        "LangGraphAgentRunner._callback({'research_runtime':runtime,'progress_callback':sink},e);raw_returned[0]+=1;raw_returned[1]+=len(e.get('content',''));sh.set('last_accept',N())")
    source = sub(source,"'accepted_fragments':sink.accepted_fragments,'accepted_characters':sink.accepted_characters",
        "'accepted_fragments':getattr(sink,'accepted_fragments',raw_returned[0]),'accepted_characters':getattr(sink,'accepted_characters',raw_returned[1])")
    source = sub(source,"'sse-'+","'p14-'+")
    source = sub(source,"row.update(variant=variant,phase=phase)",
        "row.update(variant=variant,phase=phase,coalescing=spec['coalescing'],notifications=spec['notifications'],catchup_seconds=spec['catchup_seconds'])")
    (target/'driver.py').write_text(source)
    shutil.copy2(Path(__file__).with_name('meter.py'),target/'counts.py')
    analyzer = (target/'analyze.py').read_text()
    analyzer = sub(analyzer,"if r['phase']=='warmup':continue","if r['phase']=='warmup':continue")
    # Short probes are homogeneous 8-fragment checks; formal analysis skips warmup.
    (target/'analyze.py').write_text(analyzer)
    cfg = json.loads((target/'config.json').read_text())
    source_info=json.loads((root/'sources.json').read_text())
    names=list(specs)
    differences=[]
    for left,right in zip(names,names[1:]):
        a=source_info[specs[left]['source']]['sha256']
        b=source_info[specs[right]['source']]['sha256']
        differences.append(dict(before=left,after=right,files=sorted(
            n for n in set(a)|set(b) if n.startswith('aika/') and a.get(n)!=b.get(n))))
    cfg.update(mode='Explore',phase='p14',variants=specs,schedule=schedule(specs,short),
        baseline='P1 immutable unoptimized source; historical measurements not reused numerically',
        candidate='ordered frozen stage sources; correctness bridges explicit; combined/coalesced same source',
        worktree_business_edits=[],historical_source_differences=differences,
        sse=dict(workers=2,queue_capacity=4,max_connections=8,heartbeat_seconds=1,poll_seconds=.1,
                 per_variant_notification_and_catchup='variants map; pre-p9 synchronous implementations retain frozen source behavior',
                 diagnostic_loop_heartbeat_seconds=.05),
        fragments=8 if short else 1811,
        repos={**{k:v['repo'] for k,v in specs.items()},'baseline':specs['combined']['repo']},
        code_sha256={**{k:json.loads((root/'sources.json').read_text())[v['source']]['sha256'] for k,v in specs.items()},
                     'baseline':json.loads((root/'sources.json').read_text())['combined']['sha256']},
        comparisons=[['p1','correctness','correctness bridge; no pure performance attribution'],
                     ['correctness','local','runtime local reuse'],['local','store','Store local reuse'],
                     ['store','safety','failure propagation bridge; not attributed as optimization'],
                     ['safety','threads','SSE threading'],['threads','snapshot','lock-outside snapshot'],
                     ['snapshot','combined_poll','tail/generation lifecycle bridge'],
                     ['combined_poll','combined','notification subscription + 1s catchup; writer hooks shared'],
                     ['combined','coalesced','64 characters/100ms merge'],
                     ['p1','combined','combined C versus P1, includes correctness changes'],
                     ['p1','coalesced','combined D versus P1, includes correctness changes']],
        source_policy='same frozen SnapshotSources assumptions, not live source validity',
        callback='independent producer -> queue -> actual source callback(progress_callback=sink); current source uses delivery_sink',
        measurement='symmetric counted/timed wrappers; inclusive/exclusive per thread; no summing parallel totals as wall time',
        thresholds=json.loads((REPO/'plan/archive/perf-p9/config.json').read_text())['diagnostic_thresholds'],
        thresholds_source_sha256=sha(REPO/'plan/archive/perf-p9/config.json'),
        builder_sha256=sha(__file__),meter_sha256=sha(Path(__file__).with_name('meter.py')),
        paid_calls=0,external_calls=0,shared_database_writes=0)
    cfg['scripts_sha256']={n:sha(target/n) for n in cfg['scripts_sha256']}
    write(target/'config.json',cfg)
    (target/'config.sha256').write_text(sha(target/'config.json')+'  config.json\n')
    for p in target.glob('*.py'):
        ast.parse(p.read_text(),filename=str(p))
    print(json.dumps(dict(stage=str(target),rounds=len(cfg['schedule']),short=short)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    parser.add_argument('stage')
    parser.add_argument('--short',action='store_true')
    args=parser.parse_args()
    configure(args.root,args.stage,args.short)
