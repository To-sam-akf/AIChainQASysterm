"""P3 fixed corpus, seed cloning and independently scheduled replay producer.

Import only after installing isolation. Never invokes the research graph,
resumes a task, settles a model operation or publishes a result.
"""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import threading
import time
import math

ROOT = Path(__file__).resolve().parent
FIXTURE = ROOT / 'p3-fixture'
DRAFT_KEY = 'operation-923c3aec8a4afbe2fd49ace75befc84ee138a20e70e087b0b64a2de5abe9119f.r0'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def json_write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def verify_pins():
    from pins import verify
    return verify(ROOT)


def changes(old, new, prefix=''):
    if type(old) is dict and type(new) is dict:
        assert set(old) == set(new)
        return [change for key in old for change in changes(old[key], new[key], prefix+'/'+key)]
    if type(old) is list and type(new) is list:
        assert len(old) == len(new)
        return [change for i, (a, b) in enumerate(zip(old,new)) for change in changes(a,b,prefix+'/'+str(i))]
    return [] if old == new else [{'path':prefix,'before':old,'after':new}]


def tree_manifest(directory):
    return [{'path': str(p.relative_to(directory)), 'bytes':p.stat().st_size,
             'sha256':sha(p.read_bytes())}
            for p in sorted(directory.rglob('*')) if p.is_file()]


def read_only(directory):
    for p in directory.rglob('*'):
        if p.is_file():
            p.chmod(0o444)
    for p in sorted((p for p in directory.rglob('*') if p.is_dir()),
                    key=lambda p: len(p.parts), reverse=True):
        p.chmod(0o555)
    directory.chmod(0o555)




def load_fixture():
    from aika.research_state import ResearchState
    from aika.research_workspace import ResearchWorkspace
    verify_pins()
    meta=json.loads((FIXTURE/'fixture.json').read_text())
    for name,h in meta['input_file_hashes'].items():
        assert sha((FIXTURE/name).read_bytes())==h, ('input drift',name)
    assert tree_manifest(FIXTURE/'seed')==meta['seed_files'], 'seed drift'
    frames=[json.loads(line) for line in (FIXTURE/'fragments.jsonl').read_text().splitlines()]
    assert len(frames)==meta['content_fragment_count']
    assert all(f['fragment_id']=='f'+str(i+1) and f['chars']==len(f['content'])
        and f['sha256']==sha(f['content'].encode()) for i,f in enumerate(frames))
    assert all(a['raw_index']<b['raw_index'] for a,b in zip(frames,frames[1:]))
    assert sha(''.join(f['content'] for f in frames).encode())==meta['text_sha256']
    path=FIXTURE/'seed'/('conversation_'+meta['conversation_id']+'.json')
    state=ResearchState.model_validate(json.loads(path.read_text())['turns'][0]['research'])
    ResearchWorkspace(FIXTURE/'seed').verify(state)
    return meta,frames


def clone_seed(destination):
    """Every group/repeat must call this, never clone a preceding run."""
    meta,_=load_fixture()
    destination=Path(destination)
    assert not destination.exists(), 'run already exists'
    shutil.copytree(FIXTURE/'seed',destination)
    assert tree_manifest(destination)==meta['seed_files']

    for p in destination.rglob('*'):
        p.chmod(0o755 if p.is_dir() else 0o644)
    destination.chmod(0o755)
    (destination/('conversation_'+meta['conversation_id']+'.json')).chmod(0o644)
    return destination


class ReplayCancelled(RuntimeError):
    pass


class ReplayProducer:
    def __init__(self, frames, rate, recorder):
        assert rate in (20,5)
        self.frames,self.rate,self.rec=tuple(frames),rate,recorder
        self.creator_thread=threading.get_ident()
        self.worker=None
        self.cancel=threading.Event()
        self.completed=False

    @staticmethod
    def planned_ns(start,index,rate):
        return start + index * 1_000_000_000 // rate

    def invoke(self, question=None, history=None, *, progress_callback, **kwargs):
        assert threading.get_ident()!=self.creator_thread, 'producer must run independently'
        self.worker=threading.current_thread()
        start=time.perf_counter_ns()
        self.rec.emit('producer_start',rate=self.rate,planned_fragments=len(self.frames),
            creator_thread=self.creator_thread,start_ns=start)
        for index,frame in enumerate(self.frames):
            planned=self.planned_ns(start,index,self.rate)
            while True:
                if self.cancel.is_set():
                    raise ReplayCancelled('offline replay cancelled; no completed result')
                remaining=planned-time.perf_counter_ns()
                if remaining<=0:
                    break
                self.cancel.wait(remaining/1e9)
            event={'type':'answer_delta','content':frame['content']}
            fid=self.rec.planned(event,planned)
            self.rec.emit('fragment_source',fragment_id=fid,
                source_fragment_id=frame['fragment_id'],raw_index=frame['raw_index'])
            progress_callback(event)
        self.completed=True
        self.rec.emit('producer_finished',fragments=len(self.frames))
        # Original run_stream enqueues its final sentinel only after this return.
        # It is a transport terminator, never a persisted completed task status.
        return {'result':{'offline_replay':True,'fragments':len(self.frames)}}
