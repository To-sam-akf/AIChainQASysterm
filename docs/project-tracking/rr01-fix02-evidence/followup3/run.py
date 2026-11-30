"""Run each verification with a whitelist environment and retain the exact log."""
import sys,pathlib,subprocess,json,time
out=pathlib.Path(__file__).resolve().parent
workspace=json.loads((out/'workspace.json').read_text()); repo=pathlib.Path(workspace['repo'])
env={'HOME':workspace['home'],'PATH':'/home/sanmu/.nvm/versions/node/v24.15.0/bin:/usr/local/bin:/usr/bin:/bin','PYTHONPATH':str(repo),'TEST_DATABASE_URL':'','DATABASE_URL':'','LLM_API_KEY':'','EMBEDDING_API_KEY':'','EMBEDDING_MODEL':'','QA_DISABLE_POSTGRES':'true','QA_GRAPH_BACKEND':'csv','PYTHONDONTWRITEBYTECODE':'1'}
name,*cmd=sys.argv[1:]; start=time.time()
with (out/(name+'.log')).open('w') as log:
    result=subprocess.run(cmd,cwd=repo,env=env,stdout=log,stderr=subprocess.STDOUT)
record={'name':name,'command':cmd,'cwd':str(repo),'environment':env,'exit_code':result.returncode,'elapsed_seconds':round(time.time()-start,2)}
with (out/'commands.jsonl').open('a') as log: log.write(json.dumps(record)+'\n')
print(json.dumps(record)); print((out/(name+'.log')).read_text()[-3000:])
raise SystemExit(result.returncode)
