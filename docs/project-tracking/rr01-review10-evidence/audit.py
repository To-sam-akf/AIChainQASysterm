import hashlib,json
from pathlib import Path
S=Path('/home/sanmu/AIQASYS');R=Path.cwd();E=S/'docs/project-tracking/rr01-review10-evidence'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
frozen=json.loads((S/'docs/project-tracking/rr01-fix02-evidence/followup7/code-hashes.json').read_text())
checks={p:{'expected':h,'source':sha(S/p),'replica':sha(R/p),'matches':sha(S/p)==sha(R/p)==h} for p,h in frozen.items()}
for n in ['07','08','09']:
 p=f'docs/project-tracking/rr01-review{n}-evidence/additional-probes.py';checks[p]={'source':sha(S/p),'replica':sha(R/p),'matches':sha(S/p)==sha(R/p)}
p='docs/project-tracking/rr01-review02-evidence/integrated-redaction-probe.py';checks[p]={'source':sha(S/p),'replica':sha(R/p),'matches':sha(S/p)==sha(R/p)}
(E/'frozen-code-and-probe-audit.json').write_text(json.dumps(checks,indent=2));assert all(x['matches'] for x in checks.values())
sealed_checks={}
for n in ['04','05','06','07','08']:
 p=S/f'docs/project-tracking/rr01-review{n}-evidence/review{n}-sealed-hashes.json';sealed=json.loads(p.read_text());rows={k:{'expected':v,'actual':sha(S/k),'matches':v==sha(S/k)} for k,v in sealed.items()};sealed_checks[n]=rows
(E/'old-sealed-preservation.json').write_text(json.dumps(sealed_checks,indent=2));assert all(v['matches'] for rows in sealed_checks.values() for v in rows.values())
logs=[S/'docs/project-tracking/rr01-fix-evidence/eval-smoke.log',S/'docs/project-tracking/rr01-review02-evidence/eval-smoke.log']+sorted((S/'docs/project-tracking/rr01-fix02-evidence').glob('**/*smoke*.log'))
smoke=[]
for p in logs:
 t=p.read_text();i=0;objects=[];decoder=json.JSONDecoder()
 while i<len(t):
  j=t.find('{',i)
  if j<0:break
  try:o,n=decoder.raw_decode(t[j:])
  except json.JSONDecodeError:i=j+1;continue
  objects.append(o);i=j+n
 summaries=[x for x in objects if isinstance(x,dict) and isinstance(x.get('summary'),dict)]
 q=next((x for x in summaries if 'overall_score' in x['summary']),None);a=next((x for x in summaries if 'max_score' in x['summary']),None)
 if not q or not a:continue
 s=q['summary'];agent=a['summary'];ok=(s['passed'],s['warned'],s['failed'])==(1,4,0) and s['overall_score']==0.7093 and agent['score']==agent['max_score']==2 and 'Agent status: completed' in t
 smoke.append({'path':str(p.relative_to(S)),'sha256':sha(p),'qa':s,'agent':agent,'engine_status':q['environment']['engine_status'],'demo_completed':'Agent status: completed' in t,'PASS':ok})
(E/'smoke-audit.json').write_text(json.dumps(smoke,indent=2,ensure_ascii=False));assert all(x['PASS'] for x in smoke) and any('followup7/eval-smoke.log' in x['path'] for x in smoke)
# Check that the corrected and original mistaken summaries both remain visible.
t=(S/'docs/project-tracking/RR-01-FIX.md').read_text();corrections=[x for x in t.splitlines() if ('更正' in x or '纠正' in x) and ('QA' in x or 'smoke' in x or '摘要' in x)];old_error=('3 pass/2 warn' in t or '3 pass、2 warn' in t or '3/2' in t)
(E/'historical-summary-preservation.json').write_text(json.dumps({'corrections':corrections,'old_wrong_summary_retained':old_error},ensure_ascii=False,indent=2));assert corrections and old_error
print(json.dumps({'frozen_code_and_original_probes':'PASS','old_sealed_files':sum(map(len,sealed_checks.values())),'old_sealed_preservation':'PASS','raw_smoke_logs':len(smoke),'raw_QA':'1 pass/4 warn/0 fail, 0.7093','raw_Agent':'2/2','historic_error_and_correction_retained':True},ensure_ascii=False))
