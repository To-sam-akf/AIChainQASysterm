"""Independent acceptance of P8 reconnect and cut artifacts, including disk reread."""
import hashlib,json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=Path('/tmp/aika-stream-perf-yUs0ZU')
sys.path[:0]=[str(ROOT),str(HERE.parents[1])];sys.dont_write_bytecode=True
import requests
from isolation import OfflineGuard
result=HERE/'results';g=OfflineGuard(result);g.install()
from replay_fixture import load_fixture,verify_pins,tree_manifest
from aika.research_workspace import ResearchWorkspace
from aika.research_state import ResearchState

def sha(b):return hashlib.sha256(b.encode() if isinstance(b,str) else b).hexdigest()
verify_pins();meta,frames=load_fixture();cid,tid=meta['conversation_id'],meta['task_id']
seed=json.loads((ROOT/'p3-fixture/seed'/f'conversation_{cid}.json').read_bytes())['turns'][0]
tmp=Path(json.loads((result/'execution.json').read_bytes())['temporary_root'])
for name in ['cut','reconnect']:
    work=tmp/name/'conversations';turn=json.loads((work/f'conversation_{cid}.json').read_bytes())['turns'][0]
    assert turn['events'][:len(seed['events'])]==seed['events']
    for key in ['budget','plan','manifest']:assert turn['research'][key]==seed['research'][key]
    for file in meta['seed_files']:
        if not file['path'].startswith('conversation_'):assert sha((work/file['path']).read_bytes())==file['sha256']
    ResearchWorkspace(work).verify(ResearchState.model_validate(turn['research']))
    assert [e['seq'] for e in turn['events']]==list(range(1,len(turn['events'])+1))
    added=turn['events'][len(seed['events']):];rev=seed['research']['revision']
    for e in added:
        assert e['revision'] in [rev,rev+1] and e['base_revision']==e['revision']-1
        rev=e['revision']
    assert rev==turn['research']['revision']
    text=''.join(e.get('content','') for e in added if e['type']=='answer_delta');assert turn['answer']==seed['answer']+text
    if name=='cut':
        cut=json.loads((result/'cut.json').read_bytes());inp=''.join(f['content'] for f in frames[:64])
        assert inp.startswith(text) and sha(text)==cut['saved_prefix_sha256'] and len(text)==cut['saved_prefix_chars']
        assert len(inp)-len(text)==cut['uncommitted_tail_chars']==cut['sink_pending_lost_chars']+cut['not_yet_sink_accepted_chars']
        assert turn['status']=='running' and cut['exit_code']==-9
    else:
        legs=sum((json.loads((result/f'leg-{i}.json').read_bytes()) for i in [1,2]),[])
        assert [e['seq'] for e in legs]==list(range(meta['last_seq']+1,turn['events'][-1]['seq']+1))
        actual=''.join(e['data']['content'] for e in legs if e['type']=='answer_delta');assert actual==text
        for received,stored in zip(legs,added):
            assert received['type']==stored['type'] and received['data']['revision']==stored['revision']
        d=json.loads((result/'reconnect.json').read_bytes());assert d['GET']['GET_bytes_unchanged'] and d['GET']['execution_attempts']==[]
publish=json.loads((result/'publish.json').read_bytes());assert publish['conversation_unchanged'] and publish['original_objects_unchanged']
assert publish['comparison_outcome']=='partial' and publish['unfinished_items']==[] and publish['report_chars']==4636
assert 'Partial outcome requires blocked items with explicit gaps' in (result/'current-code-stack.txt').read_text()
assert json.loads((result/'audit.json').read_bytes())['cases']==60
assert not g.counts;verify_pins()
print('PASS: real HTTP cursor continuity/content/revision; cut disk prefix and exact tail; historical invariants; independent partial defect; P1 pins unchanged; external attempts 0.')
