"""The interrupted rate is replaced as a whole, never by cherry-picked rows."""
import importlib.util
from pathlib import Path

HERE=Path(__file__).resolve().parent


def module(name):
    spec=importlib.util.spec_from_file_location('p14_'+name,HERE/(name+'.py'))
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value)
    return value


def samples():
    bench=module('bench')
    names=['p1','correctness','local','store','safety','threads','snapshot','combined_poll','combined','coalesced']
    schedule=bench.schedule(dict.fromkeys(names),False)
    rows=[dict(rate=r[0],group=r[1],repeat=r[2],variant=r[4],phase=r[5],status='completed',run_id=str(i))
          for i,r in enumerate(schedule) if r[5]=='full_replay']
    return schedule,rows


def test_primary_uses_all_20_from_old_and_all_5_from_new():
    schedule,rows=samples()
    old20=[r for r in rows if r['rate']==20]
    old5=[{**r,'status':'unfinished' if i%2 else 'completed','run_id':'old5-'+str(i)}
          for i,r in enumerate([r for r in rows if r['rate']==5][:4])]
    new5=[r for r in rows if r['rate']==5]
    primary,supplemental=module('recovery').select_primary(old20+old5,new5,{'schedule':schedule})
    assert len(primary)==114 and supplemental==old5
    assert not any(r['run_id'].startswith('old5-') for r in primary)
    assert all(r in primary for r in new5)


def test_incomplete_new_epoch_cannot_complete_the_matrix():
    schedule,rows=samples()
    old=[r for r in rows if r['rate']==20]
    new=[r for r in rows if r['rate']==5][:-1]
    try:module('recovery').select_primary(old,new,{'schedule':schedule})
    except AssertionError:return
    raise AssertionError('missing sample accepted')


def test_supplemental_missing_traces_do_not_change_primary_coverage():
    trace={'missing_trace_files':['primary-missing']}
    module('recovery').add_interruption(trace,{'missing_trace_files':['aborted-missing']})
    assert trace['primary_missing_trace_files']==['primary-missing']
    assert trace['missing_trace_files']==['primary-missing','aborted-missing']
