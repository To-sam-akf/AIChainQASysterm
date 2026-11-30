from pathlib import Path
import json,hashlib,subprocess,os
root=Path('/home/sanmu/AIQASYS');e=root/'docs/project-tracking/rr01-review07-evidence';before=json.loads((e/'source-before.json').read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
changed=[p for p,h in before.items() if (root/p).is_file() and sha(root/p)!=h];missing=[p for p in before if not (root/p).is_file()]
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=root,text=True).strip();index=subprocess.check_output(['git','diff','--cached','--raw'],cwd=root,text=True);status=subprocess.check_output(['git','status','--short'],cwd=root,text=True)
(e/'git-status-after.txt').write_text(status)
w=json.loads((e/'workspace.json').read_text());result={'existing_files':len(before),'unchanged':len(before)-len(changed)-len(missing),'changed':changed,'missing':missing,'head':head,'head_unchanged':head==w['head'],'index_unchanged':index==(e/'index-before.txt').read_text(),'only_reviewer_files_authorized':['docs/project-tracking/RR-01-REVIEW-07.md','docs/project-tracking/rr01-review07-evidence/']}
(e/'scope-check.json').write_text(json.dumps(result,indent=2,ensure_ascii=False));print(json.dumps(result,ensure_ascii=False));assert not changed and not missing and result['head_unchanged'] and result['index_unchanged']
