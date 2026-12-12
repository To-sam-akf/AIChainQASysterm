"""Falsification tests for P14 censoring, thresholds, scheduling and timings."""
import importlib.util
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from analysis import compare,complete_values
from meter import CallCounts

THRESHOLDS = json.loads((HERE.parent/'perf-p9/config.json').read_text())['diagnostic_thresholds']


def test_censored_bounds_never_enter_complete_median():
    rows=[dict(status='completed',drain_s=3),dict(status='completed',drain_s=4),
          dict(status='unfinished',drain_s=None,drain_lower_bound_s=1000)]
    assert complete_values(rows,'drain_s')==[3,4]
    result=compare(rows,[dict(status='completed',drain_s=1)]*3,'drain_s','D_vs_C',THRESHOLDS,correctness=True)
    assert result['decision']=='not_evaluable' and result['base']['n']==2


def test_tail_and_full_consumption_have_separate_decisions():
    c=[dict(status='completed',drain_s=3,consumption_s=365)]*3
    d=[dict(status='completed',drain_s=1,consumption_s=363)]*3
    assert compare(c,d,'drain_s','D_vs_C',THRESHOLDS,correctness=True)['decision']=='candidate'
    result=compare(c,d,'consumption_s','D_vs_C',THRESHOLDS,correctness=True)
    assert result['decision']=='not_met' and not result['official_D_metric']
    assert compare(c,d,'drain_s','D_vs_C',THRESHOLDS,correctness=False)['decision']=='not_met'


def test_nested_exclusive_subtracts_only_measured_direct_children():
    now=[0]
    meter=CallCounts(clock=lambda:now[0])
    meter.mark_start()
    def child():now[0]+=5
    def outer():
        now[0]+=10
        meter.measure('child',child)
        now[0]+=7
    meter.measure('outer',outer)
    measured=meter.snapshot()['timed_calls']
    assert measured['outer']==dict(calls=1,inclusive_ns=22,exclusive_ns=17)
    assert measured['child']==dict(calls=1,inclusive_ns=5,exclusive_ns=5)


def test_failed_measured_call_unwinds_stack():
    meter=CallCounts()
    def failed():raise OSError('injected')
    try:meter.measure('failure',failed)
    except OSError:pass
    result=meter.snapshot()
    assert result['observed_through_dump']['failure.failed']==1
    assert result['in_flight']==[]


def test_full_schedule_three_BC_pairs_and_three_CD_pairs():
    spec=importlib.util.spec_from_file_location('p14_bench',HERE/'bench.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    names=['p1','correctness','local','store','safety','threads','snapshot','combined_poll','combined','coalesced']
    rows=module.schedule(dict.fromkeys(names),False)
    formal=[r for r in rows if r[-1]=='full_replay']
    assert len(formal)==114
    for rate in [20,5]:
        for name in names[:-1]:
            selected=[r for r in formal if r[0]==rate and r[4]==name]
            assert [''.join(r[1] for r in selected if r[2]==rep) for rep in [1,2,3]]==['BC','CB','BC']
        selected=[r for r in formal if r[0]==rate and r[1]=='C' and r[4] in {'combined','coalesced'}]
        assert [[r[4] for r in selected if r[2]==rep] for rep in [1,2,3]]==[
            ['combined','coalesced'],['coalesced','combined'],['combined','coalesced']]
