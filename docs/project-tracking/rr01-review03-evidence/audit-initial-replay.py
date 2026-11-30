"""Parse top-level JSON from actual historical CLI output independently."""
import hashlib,json,difflib
from pathlib import Path
root=Path.cwd(); out=root/'docs/project-tracking/rr01-review03-evidence'
records=[]
for rel in ['docs/project-tracking/rr01-fix-evidence/eval-smoke.log','docs/project-tracking/rr01-review02-evidence/eval-smoke.log','docs/project-tracking/rr01-fix02-evidence/eval-smoke.log']:
 p=root/rel; text=p.read_text(); decoder=json.JSONDecoder(); objects=[]; i=0
 while i<len(text):
  start=text.find('{',i)
  if start<0: break
  try: obj,end=decoder.raw_decode(text[start:])
  except json.JSONDecodeError: i=start+1; continue
  objects.append(obj); i=start+end
 summaries=[o for o in objects if isinstance(o,dict) and 'summary' in o]
 qa=next(o for o in summaries if 'overall_score' in o['summary']); agent=next(o for o in summaries if 'max_score' in o['summary'])
 r={'path':rel,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'qa':qa['summary'],'agent':agent['summary'],'demo_completed':'Agent status: completed' in text,'engine':qa['environment']['engine_status']}
 assert (r['qa']['passed'],r['qa']['warned'],r['qa']['failed'])==(1,4,0)
 assert r['agent']['score']==r['agent']['max_score']==2 and r['demo_completed']
 records.append(r)
(out/'independent-smoke-audit.json').write_text(json.dumps(records,ensure_ascii=False,indent=2)+'\n')
# Check recorded delivery hashes, and the display-only probe delta ourselves.
delivery=json.loads((root/'docs/project-tracking/rr01-fix02-evidence/delivery-hashes.json').read_text())
verified={path:hashlib.sha256((root/path).read_bytes()).hexdigest()==h for path,h in delivery.items()}
assert all(verified.values()),verified

original=(root/'docs/project-tracking/rr01-review02-evidence/supplemental-probes.py').read_text()
adapted=(root/'docs/project-tracking/rr01-fix02-evidence/supplemental-probes-display-compatible.py').read_text()
expected=original.replace("turn['result']['verification']['conflict_groups'][0]['claim_b']['evidence']","next(iter(turn['result']['verification'].get('conflict_groups', [])), {}).get('claim_b', {}).get('evidence')")
assert adapted==expected
(out/'display-diff.txt').write_text(''.join(difflib.unified_diff(original.splitlines(True),adapted.splitlines(True),fromfile='original',tofile='display-compatible')))
(out/'delivery-hash-audit.json').write_text(json.dumps(verified,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'historical_smoke':records,'delivery_hashes':verified,'display_delta_exact':True},ensure_ascii=False))
