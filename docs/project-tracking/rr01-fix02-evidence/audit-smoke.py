"""Read top-level JSON reports from preserved mixed CLI logs, never a prose summary."""
import hashlib,json,re,sys
from pathlib import Path
results=[]
for name in sys.argv[1:]:
    path=Path(name); raw=path.read_text(); reports=[]
    for match in re.finditer(r'^\{',raw,re.M):
        obj,_=json.JSONDecoder().raw_decode(raw[match.start():])
        if 'summary' in obj:
            reports.append(obj)
    qa=next(obj for obj in reports if 'passed' in obj['summary'])
    agent=next(obj for obj in reports if 'max_score' in obj['summary'])
    assert qa['summary']['passed']==1 and qa['summary']['warned']==4 and qa['summary']['failed']==0
    assert agent['summary']['score']==agent['summary']['max_score']==2
    results.append({'path':str(path),'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
        'qa_summary':qa['summary'],'agent_summary':agent['summary'],
        'qa_engine_status':qa['environment']['engine_status'],
        'demo_completed':'Agent status: completed' in raw})
print(json.dumps(results,ensure_ascii=False,indent=2))
