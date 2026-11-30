"""Independent review03 snapshot; no source mutations except new evidence."""
import hashlib,json,os,shutil,subprocess,tempfile,time
from pathlib import Path
source=Path('/home/sanmu/AIQASYS'); out=Path(__file__).resolve().parent
base=Path(tempfile.mkdtemp(prefix='aika-rr01-review03-')); repo=base/'repo'; home=base/'home'; home.mkdir()
exclude={'.git','.venv','node_modules','.codex','.claude','.agents','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','dist','build','conversations','agent_tasks','logs','feedback','rr01-review03-evidence'}
env={'HOME':str(home),'PATH':'/usr/local/bin:/usr/bin:/bin','GIT_CONFIG_NOSYSTEM':'1'}
def command(argv,cwd):
    t=time.time(); p=subprocess.run(argv,cwd=cwd,env=env,capture_output=True,text=True)
    with (out/'prepare-commands.jsonl').open('a') as f: f.write(json.dumps({'argv':argv,'cwd':str(cwd),'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'elapsed':time.time()-t})+'\n')
    p.check_returncode(); return p.stdout
(out/'initial-status.txt').write_text(command(['git','status','--short','--branch'],source))
(out/'initial-index.txt').write_text(command(['git','diff','--cached','--name-only'],source))
head=command(['git','rev-parse','HEAD'],source).strip()
def ignore(directory,names): return [n for n in names if n in exclude or n.startswith('.env') or n.endswith('.pyc')]
shutil.copytree(source,repo,ignore=ignore)
(repo/'.venv').symlink_to(source/'.venv',target_is_directory=True)
(repo/'web/node_modules').symlink_to(source/'web/node_modules',target_is_directory=True)
command(['git','init','-q',str(repo)],base)
command(['git','fetch','-q',str(source),head],repo)
command(['git','update-ref','refs/heads/review03',head],repo)
command(['git','symbolic-ref','HEAD','refs/heads/review03'],repo)
command(['git','read-tree',head],repo)
manifest={}
for root,dirs,files in os.walk(repo):
    dirs[:]=[d for d in dirs if d not in {'.git','.venv','node_modules'}]
    for f in files:
        p=Path(root)/f
        if not p.is_symlink(): manifest[str(p.relative_to(repo))]=hashlib.sha256(p.read_bytes()).hexdigest()
(out/'source-manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
(out/'workspace.json').write_text(json.dumps({'source':str(source),'repo':str(repo),'home':str(home),'head':head},indent=2)+'\n')
print((out/'workspace.json').read_text())
