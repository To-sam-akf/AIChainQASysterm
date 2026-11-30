import hashlib,json,subprocess,time
from pathlib import Path
S=Path('/home/sanmu/AIQASYS');E=S/'docs/project-tracking/rr01-review10-evidence';H=S/'docs/project-tracking/rr01-review09-evidence'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
sealed={str(p.relative_to(S)):digest(p) for p in H.rglob('*') if p.is_file()};sealed['docs/project-tracking/RR-01-REVIEW-09.md']=digest(S/'docs/project-tracking/RR-01-REVIEW-09.md');(E/'review09-original-artifacts-sealed.json').write_text(json.dumps(sealed,indent=2))
w=json.loads((H/'workspace.json').read_text());r=Path(w['repo']);manifest=json.loads((H/'copy-manifest.json').read_text());source=json.loads((H/'source-before.json').read_text());frozen=json.loads((S/'docs/project-tracking/rr01-fix02-evidence/followup6/code-hashes.json').read_text())
paths=['aika/api.py','aika/agents/research_review.py','aika/langgraph_runner.py','aika/agents/verification.py','tests/test_research_review.py','docs/project-tracking/rr01-review07-evidence/additional-probes.py','docs/project-tracking/rr01-review08-evidence/additional-probes.py']
checks={p:{'old_workspace':digest(r/p),'old_copy_manifest':manifest.get(p),'old_source_before':source.get(p),'followup6_frozen':frozen.get(p),'matches':digest(r/p)==manifest.get(p)==source.get(p) and (p not in frozen or digest(r/p)==frozen[p])} for p in paths}
probe='docs/project-tracking/rr01-review09-evidence/additional-probes.py';checks[probe]={'source':digest(S/probe),'old_workspace':digest(r/probe),'matches':digest(S/probe)==digest(r/probe)}
logs=[]
for c in map(json.loads,(H/'commands.jsonl').read_text().splitlines()):
 t=(H/c['output']).read_text();rows=[]
 for line in t.splitlines():
  try:rows.append(json.loads(line))
  except json.JSONDecodeError:pass
 logs.append({'label':c['label'],'exit_code':c['exit_code'],'summary':next((x['summary'] for x in rows if 'summary' in x),None),'pytest_tail':t.splitlines()[-1] if c['label']=='targeted' else None,'sha256':digest(H/c['output'])})
old=next(json.loads(x) for x in (H/'commands.jsonl').read_text().splitlines() if json.loads(x)['label']=='additional')
env=old['environment'];argv=old['argv'];started=time.time();p=subprocess.run(argv,cwd=r,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60)
(E/'historical09-replay.log').write_text(p.stdout)
rec={'label':'historical09-replay','argv':argv,'cwd':str(r),'environment':env,'exit_code':p.returncode,'seconds':time.time()-started,'output':'historical09-replay.log','historical_code_not_current':True}
with (E/'commands.jsonl').open('a') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
original_rows=[json.loads(x) for x in (H/'additional.log').read_text().splitlines()];new_rows=[json.loads(x) for x in p.stdout.splitlines()];same=original_rows==new_rows
result={'historical_workspace':w,'code_hashes':checks,'historical_logs':logs,'replay_exit_code':p.returncode,'replay_json_rows_identical':same,'summary':new_rows[-1],'old_report_contract_only':(S/'docs/project-tracking/RR-01-REVIEW-09.md').read_text().count('## ')==1,'old_sealed_still_unchanged':all(digest(S/x)==h for x,h in sealed.items())}
(E/'history09-audit.json').write_text(json.dumps(result,indent=2,ensure_ascii=False));print(json.dumps(result,ensure_ascii=False));assert all(x['matches'] for x in checks.values()) and same and p.returncode==1 and result['old_sealed_still_unchanged']
