"""Read-only correctness audit of authoritative P4-P6 formal and short probes."""
import csv, hashlib, json, sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent;ROOT=Path('/tmp/aika-stream-perf-yUs0ZU')
sys.path[:0]=[str(ROOT),str(HERE.parents[1])]
import requests
from isolation import OfflineGuard
G=OfflineGuard(HERE/'results');G.install()
from replay_fixture import load_fixture,verify_pins
from aika.research_workspace import ResearchWorkspace
from aika.research_state import ResearchState

def sha(b):return hashlib.sha256(b.encode() if isinstance(b,str) else b).hexdigest()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def main():
    verify_pins();meta,frames=load_fixture();cid,tid=meta['conversation_id'],meta['task_id']
    seed=json.loads((ROOT/'p3-fixture/seed'/f'conversation_{cid}.json').read_bytes())['turns'][0]
    full=''.join(f['content'] for f in frames);assert len(full)==2903
    final_entry=next(a for a in seed['research']['manifest'].values() if a['type']=='final_result')
    final=ResearchWorkspace(ROOT/'p3-fixture/seed').read(cid,tid,final_entry['content_hash'])['answer'];assert len(final)==4636 and full!=final
    rows=[];dirs=[]
    for phase in ['p4','p5','p6']:
        config=json.loads((ROOT/(phase+'-config.json')).read_bytes())
        dirs.append(Path(config['authoritative_run']))
        # P4 config predates probe selection; use frozen final successful probe explicitly.
        dirs.append(Path(config.get('probe_run') or ROOT/'runs/p4-probe-1796627014045730006'))
        for name,expected in config.get('scripts_sha256',{}).items():assert sha((ROOT/name).read_bytes())==expected,name
    for directory in dirs:
        for case in sorted(directory.iterdir()):
            if not case.is_dir() or not (case/'result.json').exists():continue
            r=json.loads((case/'result.json').read_bytes());group=r['group'];probe='probe' in directory.name
            inp='' if group=='idle' else ''.join(f['content'] for f in (frames[:8] if probe else frames))
            row={'phase':directory.name,'run_id':case.name,'group':group,'status':r['status'],'input_chars':len(inp),'input_sha256':sha(inp),'historical_prefix':True,'budget_plan_manifest':True,'objects_hash':True,'seq_revision':True,'final_used_to_repair':False,'external_attempts':0,'case_path':str(case)}
            t=json.loads((case/'conversations'/f'conversation_{cid}.json').read_bytes())['turns'][0]
            assert t['events'][:len(seed['events'])]==seed['events']
            for key in ['budget','plan','manifest']:assert t['research'][key]==seed['research'][key],(case,key)
            for f in meta['seed_files']:
                if not f['path'].startswith('conversation_'):assert sha((case/'conversations'/f['path']).read_bytes())==f['sha256']
            ResearchWorkspace(case/'conversations').verify(ResearchState.model_validate(t['research']))
            events=t['events'];assert [e['seq'] for e in events]==list(range(1,len(events)+1))
            assert len({e['event_id'] for e in events})==len(events)
            added=events[len(seed['events']):];rev=seed['research']['revision']
            for e in added:
                assert e['conversation_id']==cid and e['task_id']==tid and e['attempt_id']==seed['research']['attempt_id']
                assert e['revision'] in [rev,rev+1] and e['base_revision']==e['revision']-1
                rev=e['revision']
                assert e['type'] not in ['final','answer','result']
            assert rev==t['research']['revision']
            saved=''.join(e.get('content','') for e in added if e['type']=='answer_delta')
            assert t['answer']==seed['answer']+saved and inp.startswith(saved)
            row.update(persisted_chars=len(saved),persisted_sha256=sha(saved),persisted_full=saved==inp)
            guardfile=case/('guard.json' if directory.name.startswith('p4') else 'server-guard.json')
            guard=json.loads(guardfile.read_bytes());assert (guard.get('denied',{}) if 'denied' in guard else guard)=={}
            if group=='A':
                a=json.loads((case/'acceptance.json').read_bytes());assert a['text_sha256']==sha(inp) and a['chars']==len(inp)
                row.update(memory_hash=a['text_sha256'],persisted_full='N/A: A checks memory only',client_full='N/A',verdict='A memory hash passes (recorded acceptance; raw memory not retained)')
                assert not added
            elif group in ['C','D']:
                client=json.loads((case/'client-events.json').read_bytes());received=(case/'received-prefix.txt').read_text()
                assert json.loads((case/'client-guard.json').read_bytes())['denied']=={}
                seqs=[v[0] for v in client];assert seqs==list(range(1,len(seqs)+1))
                offset=0
                for seq,_,kind,chars in client:
                    assert events[seq-1]['type']==kind
                    if seq>meta['last_seq'] and kind=='answer_delta':
                        content=events[seq-1]['content'];assert len(content)==chars and received[offset:offset+chars]==content;offset+=chars
                assert offset==len(received) and saved.startswith(received)
                assert json.loads((case/'client-anomalies.json').read_bytes())==[]
                complete=r.get('http_complete',False)
                if complete:assert received==saved==inp
                row.update(client_chars=len(received),client_sha256=sha(received),client_full=received==inp,
                           saved_not_received_chars=len(saved)-len(received),uncommitted_input_chars=len(inp)-len(saved),
                           verdict='full selected short input passes' if complete else 'prefix only; full correctness NOT accepted')
            elif group=='idle':
                assert not added;row.update(verdict='idle no mutations',client_full='N/A')
            else:
                complete=r.get('persistence_complete',r['status']=='completed')
                if complete:assert saved==inp
                row.update(client_full='N/A: B has no SSE',uncommitted_input_chars=len(inp)-len(saved),verdict='full persisted input passes; no client' if complete else 'prefix only; full correctness NOT accepted')
            rows.append(row)
    with (HERE/'results/correctness.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,list(dict.fromkeys(k for r in rows for k in r)));w.writeheader();w.writerows(rows)
    verify_pins();assert not G.counts
    write(HERE/'results/audit.json',{'passed_checks':True,'cases':len(rows),'full_original_text':{'chars':len(full),'sha256':sha(full)},'verified_report':{'chars':len(final),'sha256':sha(final),'object_hash':final_entry['content_hash']},'guard':dict(G.counts),'P1_before_after_original_hashes':True,'limits':'unfinished prefix is not full correctness; A only historical recorded memory acceptance; micro or short probes do not establish full 1811-fragment C/D delivery'})
    print('PASS',len(rows),'case checks; full vs prefix verdicts recorded')
if __name__=='__main__':main()
