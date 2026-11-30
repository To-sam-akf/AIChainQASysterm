import os,sys,json,subprocess,time
from pathlib import Path
E=Path(__file__).resolve().parent; w=json.loads((E/'workspace.json').read_text()); repo=Path(w['repo'])
env={'PATH':str(repo/'.venv/bin')+':/usr/local/bin:/usr/bin:/bin','HOME':w['home'],'PYTHONPATH':str(repo),'LANG':'C.UTF-8','LC_ALL':'C.UTF-8','PYTHONDONTWRITEBYTECODE':'1','QA_DISABLE_POSTGRES':'true','QA_GRAPH_BACKEND':'csv','TEST_DATABASE_URL':'','DATABASE_URL':'','LLM_API_KEY':'','LLM_BASE_URL':'','LLM_MODEL':'','OPENAI_API_KEY':'','ANTHROPIC_API_KEY':'','EMBEDDING_API_KEY':'','EMBEDDING_MODEL':'','EMBEDDING_BASE_URL':'','NEO4J_URI':'','NEO4J_PASSWORD':''}
label=sys.argv[1]; argv=sys.argv[2:]; started=time.time()
p=subprocess.run(argv,cwd=repo,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=180)
(E/(label+'.log')).write_text(p.stdout)
rec={'label':label,'argv':argv,'cwd':str(repo),'environment':env,'exit_code':p.returncode,'seconds':time.time()-started,'output':label+'.log'}
with (E/'commands.jsonl').open('a') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
print(json.dumps(rec,ensure_ascii=False));print(p.stdout[-1600:]);sys.exit(p.returncode)
