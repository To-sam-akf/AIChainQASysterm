"""Explicit offline environment, raw logs and actual command records."""
import sys,json,subprocess,time
from pathlib import Path
out=Path(__file__).resolve().parent; w=json.loads((out/'workspace.json').read_text()); repo=Path(w['repo'])
env={'HOME':w['home'],'PATH':'/home/sanmu/.nvm/versions/node/v24.15.0/bin:/usr/local/bin:/usr/bin:/bin','PYTHONPATH':str(repo),'TEST_DATABASE_URL':'','DATABASE_URL':'','LLM_API_KEY':'','OPENAI_API_KEY':'','ANTHROPIC_API_KEY':'','EMBEDDING_API_KEY':'','EMBEDDING_MODEL':'','NEO4J_URI':'','QA_DISABLE_POSTGRES':'true','QA_GRAPH_BACKEND':'csv','PYTHONDONTWRITEBYTECODE':'1'}
name,*argv=sys.argv[1:]; start=time.time()
with (out/(name+'.log')).open('w') as log: p=subprocess.run(argv,cwd=repo,env=env,stdout=log,stderr=subprocess.STDOUT)
record={'name':name,'argv':argv,'cwd':str(repo),'environment':env,'exit_code':p.returncode,'elapsed_seconds':round(time.time()-start,3)}
with (out/'commands.jsonl').open('a') as f: f.write(json.dumps(record)+'\n')
print(json.dumps(record)); print((out/(name+'.log')).read_text()[-3500:]); sys.exit(p.returncode)
