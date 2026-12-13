"""Pinned original/state-prefix and non-overwriting restore verification."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

root=Path(sys.argv[1]);destination=Path(sys.argv[2])
repo=Path(__file__).resolve().parents[3]

def tree(directory):
    return {str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file() and '__pycache__' not in p.parts and p.suffix!='.pyc'}
def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n')

protected=json.loads((root/'protected-before.json').read_text())
for name,files in protected.items():assert tree(Path(name))==files,('original changed',name)
meta=json.loads((root/'p3-fixture/fixture.json').read_text())
seed=json.loads((root/'p3-fixture/seed'/('conversation_'+meta['conversation_id']+'.json')).read_text())['turns'][0]
checks=[]
for stage in ['p9-formal','p10-formal']:
    run=next((root/stage/'runs').glob('*/execution-complete.json')).parent
    for row in json.loads((run/'runs.json').read_text()):
        directory=run/row['run_id']/'conversations'
        saved=json.loads((directory/('conversation_'+meta['conversation_id']+'.json')).read_text())['turns'][0]
        assert saved['research']=={**seed['research'],'revision':saved['research']['revision']}
        assert saved['events'][:len(seed['events'])]==seed['events']
        assert len({e['event_id'] for e in saved['events']})==len(saved['events'])
        assert [e['seq'] for e in saved['events']]==list(range(1,len(saved['events'])+1))
        added=saved['events'][len(seed['events']):]
        deltas=[e for e in added if e['type']=='answer_delta']
        assert all(e['attempt_id']==seed['research']['attempt_id'] for e in added)
        assert all(e['generation_id']==meta['generation_id'] for e in deltas)
        assert all(e['revision']>seed['research']['revision'] for e in added)
        assert saved['research']['revision']-seed['research']['revision']==len(deltas)
        before=tree(root/'p3-fixture/seed');afterfiles=tree(directory)
        for name,h in before.items():
            if name!='conversation_'+meta['conversation_id']+'.json':
                assert afterfiles[name]==h,(stage,row['run_id'],name)
        checks.append({'stage':stage,'run':row['run_id'],'research_except_revision':True,
                       'history_ids_attempt_generation_seq':True,'original_objects':True})

backup=tree(root/'backup')
assert tree(root/'restore-check')==backup
restore=root/('restore-final-'+str(__import__('time').time_ns()))
shutil.copytree(root/'backup',restore)
assert tree(restore)==backup
# Only read detached copies; guard denies model/database/network, and all
# generated files must remain below this experiment root.
for key in list(os.environ):
    if any(t in key.upper() for t in ['API_KEY','DATABASE_URL','EMBEDDING','LLM_','PROXY']):os.environ.pop(key,None)
os.environ.update(QA_MODE='demo',QA_DISABLE_POSTGRES='true',QA_RESEARCH_RESUME_ENABLED='false',PYTHONDONTWRITEBYTECODE='1')
sys.path[:0]=[str(repo),str(repo/'plan/archive/remediation-p1')]
import requests
from isolation import OfflineGuard
guard=OfflineGuard(root);guard.install()
from aika.conversation_store import ConversationStore
from aika.research_state import readable_research
restored=[]
for directory in [root/'backup',root/'restore-check',restore]:
    before=tree(directory)
    store=ConversationStore(directory)
    conversations=turns=entries=0
    for p in sorted(directory.glob('conversation_*.json')):
        document=store._load_path(p);conversations+=1
        captured=store.capture(document['id'])
        for turn in document['turns']:
            turns+=1
            if turn.get('research'):
                state=readable_research(turn['research']);store.workspace.verify(state)
                entries+=len(state.manifest)
        assert len(captured['turns'])==len(document['turns'])
    assert tree(directory)==before==backup
    restored.append({'directory':directory.name,'conversations':conversations,'turns':turns,'manifest_entries':entries,'files':len(before),'unchanged':True})
assert not guard.counts
pins=tree(root/'p10')
for name,h in pins.items():
    if name.startswith('aika/'):
        assert hashlib.sha256((repo/name).read_bytes()).hexdigest()==h,('final source drift',name)
result={'status':'passed','rounds':checks,'protected_files':sum(len(v) for v in protected.values()),
        'restores':restored,'guard_denied':dict(guard.counts),'final_business_source_matches_frozen_p10':True,
        'scope':'confirmed event prefixes and immutable objects; visible bytes are not proof of power-loss durability'}
assert destination.resolve().is_relative_to(root.resolve()), 'guarded verification output must stay in experiment root'
write(destination/'integrity-restore.json',result)
print(json.dumps({'status':'passed','rounds':len(checks),'protected_files':result['protected_files'],'restores':restored}))
