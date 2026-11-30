import json,hashlib,subprocess
from pathlib import Path
root=Path.cwd();out=root/'docs/project-tracking/rr01-review08-evidence'; records=[]
paths=['docs/project-tracking/rr01-fix-evidence/eval-smoke.log','docs/project-tracking/rr01-review02-evidence/eval-smoke.log','docs/project-tracking/rr01-review03-evidence/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/followup/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/followup2/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/followup3/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/followup3/eval-smoke-final.log','docs/project-tracking/rr01-fix02-evidence/followup4/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/followup4/eval-smoke-final.log','docs/project-tracking/rr01-fix02-evidence/followup5/eval-smoke.log']
for rel in paths:
 p=root/rel;t=p.read_text();decoder=json.JSONDecoder();i=0;objects=[]
 while i<len(t):
  j=t.find('{',i)
  if j<0:break
  try:o,n=decoder.raw_decode(t[j:])
  except json.JSONDecodeError:i=j+1;continue
  objects.append(o);i=j+n
 summaries=[x for x in objects if isinstance(x,dict) and isinstance(x.get('summary'),dict)]
 qa=next(x for x in summaries if 'overall_score' in x['summary']);agent=next(x for x in summaries if 'max_score' in x['summary'])
 row={'path':rel,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'qa':qa['summary'],'agent':agent['summary'],'demo_completed':'Agent status: completed' in t,'engine':qa['environment']['engine_status']}
 row['PASS']=(qa['summary']['passed'],qa['summary']['warned'],qa['summary']['failed'])==(1,4,0) and agent['summary']['score']==agent['summary']['max_score']==2 and row['demo_completed']
 records.append(row)
(out/'smoke-audit.json').write_text(json.dumps(records,indent=2,ensure_ascii=False))
expected=json.loads((root/'docs/project-tracking/rr01-fix02-evidence/followup5/code-hashes.json').read_text())
hashes={p:{'expected':h,'actual':hashlib.sha256((root/p).read_bytes()).hexdigest(),'matches':h==hashlib.sha256((root/p).read_bytes()).hexdigest()} for p,h in expected.items()}
# Compare each original source with the untouched copy actually executed.
source=Path('/home/sanmu/AIQASYS')
for rel in ['docs/project-tracking/rr01-review03-evidence/independent-probes.py','docs/project-tracking/rr01-review02-evidence/integrated-redaction-probe.py','docs/project-tracking/rr01-review04-evidence/additional-probes.py','docs/project-tracking/rr01-review05-evidence/additional-probes.py','docs/project-tracking/rr01-review06-evidence/additional-probes.py','docs/project-tracking/rr01-review07-evidence/additional-probes.py']:
 hashes[rel]={'matches':(root/rel).read_bytes()==(source/rel).read_bytes(),'actual':hashlib.sha256((root/rel).read_bytes()).hexdigest()}
(out/'code-probe-hash-audit.json').write_text(json.dumps(hashes,indent=2))
for rel in ['docs/project-tracking/RR-01-FIX.md','docs/project-tracking/HANDOFF.md','docs/project-tracking/PROGRESS.md','docs/project-tracking/features.json','docs/project-tracking/reviewer-completion-contract.md']:
 text=(root/rel).read_text();print(json.dumps({'document':rel,'correction_mentions':[x for x in text.splitlines() if ('更正' in x or '纠正' in x) and ('smoke' in x or '摘要' in x or 'QA' in x)]},ensure_ascii=False))
print(json.dumps({'smoke':records,'hashes':hashes},ensure_ascii=False));assert all(r['PASS'] for r in records) and all(r['matches'] for r in hashes.values())

sealed=json.loads((root/'docs/project-tracking/rr01-review04-evidence/review04-sealed-hashes.json').read_text())
preserved={p:h==hashlib.sha256((root/p).read_bytes()).hexdigest() for p,h in sealed.items()}
(out/'review04-preservation.json').write_text(json.dumps(preserved,indent=2));print(json.dumps({'review04_sealed_preserved':preserved}));assert all(preserved.values())

sealed05=json.loads((root/'docs/project-tracking/rr01-review05-evidence/review05-sealed-hashes.json').read_text())
preserved05={p:h==hashlib.sha256((root/p).read_bytes()).hexdigest() for p,h in sealed05.items()}
(out/'review05-preservation.json').write_text(json.dumps(preserved05,indent=2));print(json.dumps({'review05_sealed_preserved':preserved05}));assert all(preserved05.values())

sealed06=json.loads((root/'docs/project-tracking/rr01-review06-evidence/review06-sealed-hashes.json').read_text())
preserved06={p:h==hashlib.sha256((root/p).read_bytes()).hexdigest() for p,h in sealed06.items()}
(out/'review06-preservation.json').write_text(json.dumps(preserved06,indent=2));print(json.dumps({'review06_sealed_preserved':preserved06}));assert all(preserved06.values())

sealed07=json.loads((root/'docs/project-tracking/rr01-review07-evidence/review07-sealed-hashes.json').read_text())
preserved07={p:h==hashlib.sha256((root/p).read_bytes()).hexdigest() for p,h in sealed07.items()}
(out/'review07-preservation.json').write_text(json.dumps(preserved07,indent=2));print(json.dumps({'review07_sealed_preserved':preserved07}));assert all(preserved07.values())
