"""Create a new offline verification copy; never change source Git metadata."""
from pathlib import Path
import hashlib,json,shutil,subprocess,tempfile
source=Path.cwd(); out=Path(__file__).resolve().parent/'followup7'
base=Path(tempfile.mkdtemp(prefix='aika-rr01-numeric-boundaries-')); repo=base/'repo'; (base/'home').mkdir()
excluded={'.git','.venv','node_modules','__pycache__','.pytest_cache','.mypy_cache','.ruff_cache','.codex','.claude','.agents','dist','build','conversations','agent_tasks','logs','feedback','rr01-fix02-evidence'}
def ignore(directory,names):
    return [name for name in names if name in excluded or name.startswith('.env') or name.endswith('.pyc')]
shutil.copytree(source,repo,ignore=ignore)
(repo/'.venv').symlink_to(source/'.venv',target_is_directory=True)
(repo/'web/node_modules').symlink_to(source/'web/node_modules',target_is_directory=True)
subprocess.run(['git','init','-q',str(repo)],check=True)
head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()
subprocess.run(['git','fetch','-q',str(source),head],cwd=repo,check=True)
subprocess.run(['git','update-ref','refs/heads/fix02',head],cwd=repo,check=True)
subprocess.run(['git','symbolic-ref','HEAD','refs/heads/fix02'],cwd=repo,check=True)
subprocess.run(['git','read-tree',head],cwd=repo,check=True)
manifest={str(p.relative_to(repo)):hashlib.sha256(p.read_bytes()).hexdigest() for p in repo.rglob('*') if p.is_file() and '.git' not in p.relative_to(repo).parts and not p.is_symlink() and 'node_modules' not in p.relative_to(repo).parts and '.venv' not in p.relative_to(repo).parts}
(out/'copy-manifest.json').write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+'\n')
(out/'workspace.json').write_text(json.dumps({'source':str(source),'repo':str(repo),'home':str(base/'home'),'head':head},indent=2)+'\n')
print((out/'workspace.json').read_text())
