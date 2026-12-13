"""Freeze a new P13 experiment, derived from the guarded P9/P10 replay.

python bench.py ROOT SOURCE STAGE [--short]
SOURCE must be a separately frozen checkout. C and D use identical source;
only AIKA_STREAM_COALESCE_ENABLED changes. No historical artifacts are edited.
"""
import argparse
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location('p9_builder', REPO / 'plan/archive/remediation-p9-p10/bench.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


def configure(root, source, stage, short):
    builder.configure(root, stage, source, source, True)
    target = root / stage
    driver = (target / 'driver.py').read_text()
    driver = builder.sub(driver,
        "os.environ.update(QA_MODE='demo',QA_DISABLE_POSTGRES='true',QA_RESEARCH_RESUME_ENABLED='false')",
        "os.environ.update(QA_MODE='demo',QA_DISABLE_POSTGRES='true',QA_RESEARCH_RESUME_ENABLED='false',AIKA_SSE_WORKERS='2',AIKA_SSE_QUEUE_CAPACITY='4',AIKA_SSE_MAX_CONNECTIONS='8',AIKA_SSE_HEARTBEAT_SECONDS='1',AIKA_SSE_POLL_SECONDS='0.1',AIKA_SSE_CATCHUP_SECONDS='1',AIKA_SSE_NOTIFICATIONS_ENABLED='true',AIKA_SSE_WAIT_TIMEOUT_SECONDS='30',AIKA_SSE_RETRY_AFTER_SECONDS='1',AIKA_SHUTDOWN_FLUSH_SECONDS='5')")
    driver = builder.sub(driver,
        "from aika.conversation_sink import TaskEventSink\n    sink=TaskEventSink(store,cid,turn['task_id'],runtime)",
        "from aika.conversation_sink import TaskEventSink\n    from aika.stream_coalescer import task_delivery_sink\n    sink=task_delivery_sink(store,cid,turn['task_id'],runtime)")
    driver = builder.sub(driver, "os.environ['AIKA_SSE_VARIANT']=variant",
        "os.environ['AIKA_SSE_VARIANT']=variant\n        os.environ['AIKA_STREAM_COALESCE_ENABLED']=str(variant=='candidate').lower()")
    driver = builder.sub(driver, "common+=['--fragments','8']",
        "if phase=='warmup' or json.loads((ROOT/'config.json').read_text())['fragments']==8:common+=['--fragments','8']")
    # Queue production remains independent of persistence. The consumer invokes
    # the real production callback, instead of an extra require_active in the
    # transport queue plus a direct sink call. C and D share this wrapper.
    driver = builder.sub(driver, 'runner.research_runtime=runtime;runner._invoke=producer.invoke',
        'runner.research_runtime=None;runner._invoke=producer.invoke;runtime.delivery_sink=sink')
    driver = builder.sub(driver, "if e['type']=='answer_delta':sink(e);sh.set('last_accept',N())",
        "if e['type']=='answer_delta':LangGraphAgentRunner._callback({'research_runtime':runtime},e);sh.set('last_accept',N())")
    driver = builder.sub(driver, "flush();sh.set('persist_end',N());message('persisted',ts=sh.get('persist_end'))",
        "flush()\n            if hasattr(sink,'close'):sink.close()\n            sh.set('persist_end',N());message('persisted',ts=sh.get('persist_end'))")
    driver = builder.sub(driver, "    from counts import CallCounts", """    rows['coalescer']=[]
    if getattr(sink,'coalescing',False):
        original_emit=sink._emit
        def emit():
            if not sink.fragments:return original_emit()
            start=N();fragments=len(sink.fragments);chars=sink.characters
            age=sink.clock()-(sink.deadline-sink.max_seconds)
            try:return original_emit()
            finally:rows['coalescer'].append([start,N(),fragments,chars,age])
        sink._emit=emit
    from counts import CallCounts""")
    driver = builder.sub(driver, "write(case/'adapter.json',{'ast_sha256':adapter})",
        "write(case/'adapter.json',{'ast_sha256':adapter,'enabled':getattr(sink,'coalescing',False),'accepted_fragments':sink.accepted_fragments,'accepted_characters':sink.accepted_characters,'pending_characters':getattr(sink,'characters',0),'emitted_raw_fragments':getattr(sink,'emitted_fragments',0),'emitted_events':getattr(sink,'emitted_events',0),'max_timer_overshoot_seconds':getattr(sink,'max_timer_overshoot_seconds',None),'timer_emissions':getattr(sink,'timer_emissions',None),'snapshot':'post-window diagnostic; not a durability receipt'})")
    (target / 'driver.py').write_text(driver)
    analyzer = (target / 'analyze.py').read_text()
    analyzer = builder.sub(analyzer, '    frames=frames[:8]',
        "    if json.loads((ROOT/'config.json').read_text())['fragments']==8:frames=frames[:8]")
    analyzer = builder.sub(analyzer, "        case=out/r['run_id'];s=r['state_at_cutoff'];", "        case=out/r['run_id'];\n        if r['phase']=='warmup':continue\n        s=r['state_at_cutoff'];")
    (target / 'analyze.py').write_text(analyzer)
    counts = (target / 'counts.py').read_text()
    counts = builder.sub(counts, "        self.wrap(os, 'fsync', 'os.fsync')",
        "        self.wrap(os, 'fsync', 'os.fsync')\n        self.install_bytes()")
    counts += """
    def install_bytes(self):
        from pathlib import Path
        original = Path.read_bytes
        def read(path):
            value = original(path)
            kind = 'object' if 'objects' in path.parts else 'temporary' if path.suffix == '.tmp' else 'session'
            with self.lock:
                self.values[kind + '.read_bytes'] += len(value)
                self.values[kind + '.file_reads'] += 1
            return value
        Path.read_bytes = read
"""
    (target / 'counts.py').write_text(counts)
    pins = (target / 'pins.py').read_text()
    pins = builder.sub(pins, "assert tree(Path(directory))==files,('original drift',directory)",
        "assert {n:sha(Path(directory)/n) for n in files}==files,('original drift',directory)")
    (target / 'pins.py').write_text(pins)
    cfg = json.loads((target / 'config.json').read_text())
    cfg.update(fragments=8 if short else 1811, diagnostic=short,
        baseline='C: identical final source, coalescing disabled',
        candidate='D: identical final source, 64 characters/100ms; original 250ms sink',
        callback='real LangGraphAgentRunner._callback; independent ReplayProducer -> transport queue -> callback',
        timer='one task-owned thread, oldest-fragment deadline; blocking emit/backpressure allowed',
        sse={'workers':2, 'queue_capacity':4, 'max_connections':8, 'heartbeat_seconds':1,
             'catchup_seconds':1, 'notifications_enabled':True, 'diagnostic_loop_heartbeat_seconds':.05},
        thresholds={'drain_reduction_fraction':.30, 'drain_reduction_seconds':1,
                    'heartbeat_p95_diagnostic_seconds':.1},
        loss_contract='adapter and sink are volatile; no raw-fragment durability before commit',
        measurement='inclusive callback/reads/locks/verify/commit/fsync; nested costs not additive; dump counters include post-boundary work',
        coalescer={'max_characters':64, 'max_seconds':.1, 'default_enabled':False},
        schedule=[[r,'C',0,0,v,'warmup'] for r in [20,5] for v in ['baseline','candidate']] +
                 [[r,'C',n,0,v,'short_replay' if short else 'full_replay'] for r in [20,5]
                  for n,order in [(1,['baseline','candidate']),(2,['candidate','baseline']),(3,['baseline','candidate'])]
                  for v in order],
        builder_sha256=builder.sha(__file__), derivation_builder_sha256=builder.sha(builder.__file__))
    cfg['scripts_sha256'] = {n:builder.sha(target/n) for n in cfg['scripts_sha256']}
    builder.write(target / 'config.json', cfg)
    (target / 'config.sha256').write_text(builder.sha(target / 'config.json') + '  config.json\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('source')
    parser.add_argument('stage')
    parser.add_argument('--short', action='store_true')
    args = parser.parse_args()
    configure(args.root, args.source, args.stage, args.short)
