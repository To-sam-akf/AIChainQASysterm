import hashlib,json,subprocess
from pathlib import Path
S=Path('/home/sanmu/AIQASYS');E=S/'docs/project-tracking/rr01-review10-evidence';w=json.loads((E/'workspace.json').read_text());R=Path(w['repo'])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
before=json.loads((E/'source-before.json').read_text());changed={p:{'before':h,'after':sha(S/p) if (S/p).is_file() else None} for p,h in before.items() if not (S/p).is_file() or sha(S/p)!=h}
permitted_root={'docs/project-tracking/RR-01-FIX-02.md','docs/project-tracking/HANDOFF.md','docs/project-tracking/PROGRESS.md','docs/project-tracking/features.json','docs/project-tracking/DECISIONS.md','goldfish_review_report.md'}
for p,v in changed.items():
 v['attribution']='reviewer09 append' if p=='docs/project-tracking/RR-01-REVIEW-09.md' else ('root declared final validation/documentation' if p in permitted_root or p.startswith('docs/project-tracking/rr01-fix02-evidence/followup7/') else 'UNEXPECTED')
old09seal=json.loads((E/'review09-original-artifacts-sealed.json').read_text());old09artifacts={p:sha(S/p)==h for p,h in old09seal.items() if p!='docs/project-tracking/RR-01-REVIEW-09.md'}
p='docs/project-tracking/RR-01-REVIEW-09.md';oldreport=(R/p).read_bytes();append_only=(S/p).read_bytes().startswith(oldreport) and hashlib.sha256(oldreport).hexdigest()==old09seal[p]
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=S,text=True).strip();index=subprocess.check_output(['git','diff','--cached','--raw'],cwd=S,text=True);status=subprocess.check_output(['git','status','--short'],cwd=S,text=True);(E/'git-status-after.txt').write_text(status)
frozen=json.loads((S/'docs/project-tracking/rr01-fix02-evidence/followup7/code-hashes.json').read_text());frozen_unchanged=all(sha(S/p)==h and sha(R/p)==h for p,h in frozen.items())
summary={'head_unchanged':head==w['head'],'index_unchanged':index==(E/'index-before.txt').read_text(),'baseline_changed':changed,'unexpected_changed':[p for p,v in changed.items() if v['attribution']=='UNEXPECTED'],'original09_artifacts_unchanged':old09artifacts,'report09_append_only':append_only,'current_frozen_10_files_unchanged':frozen_unchanged,'reviewer_scope':['append docs/project-tracking/RR-01-REVIEW-09.md','new docs/project-tracking/RR-01-REVIEW-10.md','new docs/project-tracking/rr01-review10-evidence/']}
(E/'scope-check.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,ensure_ascii=False));assert summary['head_unchanged'] and summary['index_unchanged'] and frozen_unchanged and append_only and all(old09artifacts.values()) and not summary['unexpected_changed']
