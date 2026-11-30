"""Audit the original workspace against pre-edit hashes; do not touch Git index."""
from pathlib import Path
import hashlib,json,subprocess
out=Path(__file__).resolve().parent; source=out.parents[2]
allowed={'aika/api.py','aika/agents/research_review.py','docs/project-tracking/reviewer-completion-contract.md','docs/project-tracking/RR-01-FIX.md','docs/project-tracking/HANDOFF.md','docs/project-tracking/PROGRESS.md','docs/project-tracking/features.json','docs/project-tracking/DECISIONS.md','goldfish_review_report.md'}
initial=json.loads((out/'initial-manifest.json').read_text())
changed=[]; missing=[]
for name,before in initial.items():
    path=source/name
    if not path.exists(): missing.append(name)
    elif hashlib.sha256(path.read_bytes()).hexdigest()!=before: changed.append(name)
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True)
index=subprocess.check_output(['git','diff','--cached','--binary'],cwd=source)
result={'initial_files':len(initial),'changed_initial_files':changed,'unexpected_changes':sorted(set(changed)-allowed),'missing_initial_files':missing,'unchanged_initial_files':len(initial)-len(changed)-len(missing),'head_unchanged':head==(out/'initial-head.txt').read_text(),'index_unchanged':index==(out/'initial-index.txt').read_bytes()}
(out/'scope-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
assert not result['unexpected_changes'] and not missing and result['head_unchanged'] and result['index_unchanged']
