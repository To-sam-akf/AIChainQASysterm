import os,sys,subprocess,json,hashlib,shutil,tempfile,fnmatch,time
from pathlib import Path
SRC=Path('/home/sanmu/AIQASYS'); E=SRC/'docs/project-tracking/rr01-review07-evidence'
def sh(argv,cwd=SRC):
 p=subprocess.run(argv,cwd=cwd,text=True,capture_output=True); rec={'argv':argv,'cwd':str(cwd),'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
 with (E/'prepare-commands.jsonl').open('a') as f:f.write(json.dumps(rec,ensure_ascii=False)+'\n')
 if p.returncode: raise RuntimeError(rec)
 return p.stdout
paths=set(sh(['git','ls-files','--cached','--others','--exclude-standard']).splitlines())
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
manifest={p:digest(SRC/p) for p in sorted(paths) if (SRC/p).is_file() and not p.startswith('docs/project-tracking/rr01-review07-evidence/') and p!='docs/project-tracking/RR-01-REVIEW-07.md'}
(E/'source-before.json').write_text(json.dumps(manifest,indent=2)); (E/'git-status-before.txt').write_text(sh(['git','status','--short'])); head=sh(['git','rev-parse','HEAD']).strip(); (E/'index-before.txt').write_text(sh(['git','diff','--cached','--raw']))
base=Path(tempfile.mkdtemp(prefix='aika-rr01-review07-')); repo=base/'repo'; home=base/'home'; home.mkdir()
def ignore(directory,names):
 rel=Path(directory).relative_to(SRC); banned={'.git','.venv','node_modules','__pycache__','.pytest_cache','.ruff_cache','.mypy_cache','.codex','.agents','.claude','dist','.DS_Store'}
 if str(rel)=='data':banned|={'conversations','tasks','logs','feedback','uploads','runtime','knowledge','postgres','neo4j'}
 return {n for n in names if n in banned or fnmatch.fnmatch(n,'.env*')}
shutil.copytree(SRC,repo,ignore=ignore)
(repo/'.venv').symlink_to(SRC/'.venv',target_is_directory=True)
if (SRC/'web/node_modules').exists():(repo/'web/node_modules').symlink_to(SRC/'web/node_modules',target_is_directory=True)
sh(['git','init','-q'],repo);sh(['git','fetch','--no-tags',str(SRC),head],repo);sh(['git','update-ref','refs/heads/independent-review07',head],repo);sh(['git','symbolic-ref','HEAD','refs/heads/independent-review07'],repo);sh(['git','read-tree',head],repo)
(E/'workspace.json').write_text(json.dumps({'repo':str(repo),'home':str(home),'head':head},indent=2))
(E/'copy-manifest.json').write_text(json.dumps({str(p.relative_to(repo)):digest(p) for p in repo.rglob('*') if p.is_file() and not p.is_symlink() and not any(x in p.relative_to(repo).parts for x in ['.git','.venv','node_modules'])},indent=2))
print(json.dumps({'repo':str(repo),'home':str(home),'head':head}))
