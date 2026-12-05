"""Actual SIGKILL/restart of P7 graphs with file-recorded fake service calls.

The child mode is invoked as a module by these tests. It uses no HTTP endpoint,
network, database or paid model; JSONL calls survive process death.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.agents.roles import role_context
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.qa_engine import QAEngine
from aika.research_runtime import TaskResearchRuntime
from tests.test_centralized_multi_agent import SingleRagIndex, StructuredMultiAgentLLM


def record(root, phase, kind, **fields):
    row=json.dumps({'phase':phase,'kind':kind,**fields},ensure_ascii=False,separators=(',',':'))+'\n'
    fd=os.open(root/'calls.jsonl',os.O_APPEND|os.O_CREAT|os.O_WRONLY,0o600)
    try:
        os.write(fd,row.encode());os.fsync(fd)
    finally:
        os.close(fd)


class FileModel(StructuredMultiAgentLLM):
    def __init__(self,root,phase,parallel):
        self.root,self.phase,self.parallel=root,phase,parallel
    def chat_json(self,**kwargs):
        system=kwargs['system_prompt']
        category=next((name for fragment,name in [('中心调度 Agent','dispatch'),('查询 Agent','rewrite'),
            ('证据审核 Agent','review'),('证据归纳 Agent','summary')] if fragment in system),'planning')
        record(self.root,self.phase,'model',method='chat_json',category=category)
        if self.parallel and category=='dispatch':
            return {'assignments':[
                {'agent_type':'rag','query':'A查询','filters':{},'coverage_goals':[]},
                {'agent_type':'research','query':'B查询','filters':{},'coverage_goals':[]}]}
        return super().chat_json(**kwargs)
    def chat_messages(self,**kwargs):
        record(self.root,self.phase,'model',method='chat_messages',category='answer')
        return super().chat_messages(**kwargs)
    def chat_text(self,**kwargs):
        record(self.root,self.phase,'model',method='chat_text',category='answer')
        return super().chat_text(**kwargs)


class FileIndex(SingleRagIndex):
    def __init__(self,root,phase):self.root,self.phase=root,phase
    def search(self,*args,**kwargs):
        record(self.root,self.phase,'read',assignment='A')
        return super().search(*args,**kwargs)


class FileMemory:
    def __init__(self,root,phase):self.root,self.phase=root,phase
    def search(self,*args,**kwargs):
        record(self.root,self.phase,'read',assignment='B')
        if self.phase=='first':
            metadata=json.loads((self.root/'task.json').read_text())
            store=ConversationStore(self.root/'conversations')
            deadline=time.monotonic()+5
            while time.monotonic()<deadline:
                state=store.task(metadata['cid'],'research')['research']
                if any(receipt['assignment_id']=='r0-rag' and receipt['status']=='completed'
                       for receipt in state['assignment_receipts'].values()):
                    record(self.root,self.phase,'kill',boundary='partial-query')
                    os.kill(os.getpid(),signal.SIGKILL)
                time.sleep(.01)
            raise AssertionError('A receipt was not committed while B was in progress')
        return []


def engine_for(root,phase,parallel):
    return QAEngine(rag_index=FileIndex(root,phase),
        research_memory=FileMemory(root,phase) if parallel else None,
        llm_client=FileModel(root,phase,parallel))


def child(root,boundary,phase):
    # Even module execution (without pytest's conftest) forbids all network I/O.
    from tests.p0_harness import offline_scope
    with offline_scope(root):
        engine=engine_for(root,phase,boundary=='partial-query')
        store=ConversationStore(root/'conversations')
        if phase=='first':
            cid=store.create()['id']
            turn={'task_id':'research','question':'浪潮信息有哪些AI服务器业务？','status':'pending',
                'lead_role_id':'chief','thinking_enabled':False,'reasoning_effort':'',
                'request_id':'request','request_signature':'signature','events':[],'answer':'','result':{}}
            runtime=TaskResearchRuntime.initial(store,cid,turn,engine)
            runtime.initialize_inputs(turn,[])
            store.begin_task(cid,turn);runtime.start()
            (root/'task.json').write_text(json.dumps({'cid':cid}))
            original=runtime.checkpoint_stage
            def checkpoint(stage,graph,next_node):
                original(stage,graph,next_node)
                record(root,phase,'checkpoint',node=stage,next_node=next_node)
                if stage==boundary:
                    record(root,phase,'kill',boundary=boundary)
                    os.kill(os.getpid(),signal.SIGKILL)
            runtime.checkpoint_stage=checkpoint
            with role_context(runtime.event,'chief',fallback_tools=False):
                engine.answer_question(turn['question'],thinking_enabled=False,research_runtime=runtime)
            raise AssertionError('first process passed intended SIGKILL boundary')
        cid=json.loads((root/'task.json').read_text())['cid']
        assert store.recover_tasks()==1
        for _ in range(2):assert store.recover_tasks()==0
        saved=store.task(cid,'research')['research']
        before=TaskResearchRuntime.begin_stage
        def begin(self,stage,graph_state=None):
            record(root,phase,'node',node=stage)
            return before(self,stage,graph_state)
        TaskResearchRuntime.begin_stage=begin
        result=ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id=saved['checkpoint_id'],expected_revision=saved['revision'],
            source_status=lambda _:'valid')
        final=store.task(cid,'research')
        assert final['status']=='completed',final.get('error')
        assert result==final['result'] and result['answer']
        # Terminal replay returns the same report, with no node or service work.
        before_replay=(root/'calls.jsonl').read_bytes()
        again=ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id='obsolete',expected_revision=0)
        assert again['answer']==result['answer']
        assert (root/'calls.jsonl').read_bytes()==before_replay
        (root/'result.json').write_text(json.dumps({'status':final['status'],
            'calls_reserved':final['research']['budget']['calls_reserved'],
            'max_calls':final['research']['budget']['limits']['max_calls'],
            'report_artifact_id':final['research']['report_artifact_id']}))


def run_child(root,boundary,phase):
    env={**os.environ,'TEST_DATABASE_URL':'','DATABASE_URL':'','LLM_API_KEY':'','EMBEDDING_MODEL':'',
        'QA_DISABLE_POSTGRES':'true','QA_GRAPH_BACKEND':'csv'}
    return subprocess.run([sys.executable,'-m','tests.test_research_resume_process',str(root),boundary,phase],
        cwd=Path(__file__).parents[1],env=env,capture_output=True,text=True,timeout=20)


def rows(root):
    return [json.loads(row) for row in (root/'calls.jsonl').read_text().splitlines()]


@pytest.mark.parametrize('boundary,next_node',[('generate_answer','verify_answer'),('verify_answer','publish')])
def test_process_kill_after_complete_draft_or_verification_resumes_exact_node(tmp_path,boundary,next_node):
    first=run_child(tmp_path,boundary,'first')
    assert first.returncode==-signal.SIGKILL,(first.stdout,first.stderr)
    cid=json.loads((tmp_path/'task.json').read_text())['cid']
    store=ConversationStore(tmp_path/'conversations')
    interrupted=store.task(cid,'research')['research']
    assert interrupted['next_node']==next_node
    before_calls=interrupted['budget']['calls_reserved']
    original_refs={key:entry['content_hash'] for key,entry in interrupted['manifest'].items()}
    second=run_child(tmp_path,boundary,'resume')
    assert second.returncode==0,(second.stdout,second.stderr)
    log=rows(tmp_path)
    resumed=[row for row in log if row['phase']=='resume']
    assert not any(row['kind']=='read' for row in resumed)
    assert not any(row['kind']=='model' and row['category']=='answer' for row in resumed)
    visited=[row['node'] for row in resumed if row['kind']=='node']
    assert visited==(['verify_answer'] if next_node=='verify_answer' else [])
    if next_node=='publish':assert not any(row['kind']=='model' for row in resumed)
    final=store.task(cid,'research')['research']
    assert final['status']=='completed'
    assert before_calls<=final['budget']['calls_reserved']<=final['budget']['limits']['max_calls']
    assert all(final['manifest'][key]['content_hash']==value for key,value in original_refs.items())
    assert len([op for op in final['budget']['operations'] if op['kind']=='artifact' and op['method']=='draft' and op['status']=='succeeded'])==1


def test_process_kill_during_parallel_wave_reuses_a_and_retries_only_b(tmp_path):
    first=run_child(tmp_path,'partial-query','first')
    assert first.returncode==-signal.SIGKILL,(first.stdout,first.stderr)
    cid=json.loads((tmp_path/'task.json').read_text())['cid']
    store=ConversationStore(tmp_path/'conversations')
    interrupted=store.task(cid,'research')['research']
    assert interrupted['next_node']=='query_wave'
    a=next(receipt for receipt in interrupted['assignment_receipts'].values() if receipt['assignment_id']=='r0-rag')
    assert a['status']=='completed'
    assert not any(receipt['assignment_id']=='r0-research' for receipt in interrupted['assignment_receipts'].values())
    a_artifact=interrupted['manifest'][a['artifact_refs'][0]]
    a_path=store.workspace.object_path(cid,'research',a_artifact['content_hash'])
    a_hash=hashlib.sha256(a_path.read_bytes()).hexdigest()
    second=run_child(tmp_path,'partial-query','resume')
    assert second.returncode==0,(second.stdout,second.stderr)
    log=rows(tmp_path)
    reads=Counter(row['assignment'] for row in log if row['kind']=='read')
    assert reads=={'A':1,'B':2}
    resumed=[row for row in log if row['phase']=='resume']
    assert next(row['node'] for row in resumed if row['kind']=='node')=='query_wave'
    assert not any(row['kind']=='model' and row['category'] in {'planning','dispatch'} for row in resumed)
    final=store.task(cid,'research')['research']
    assert final['status']=='completed'
    assert final['assignment_receipts'][a['receipt_id']]==a
    assert hashlib.sha256(a_path.read_bytes()).hexdigest()==a_hash
    b_ops=[op for op in final['budget']['operations'] if op['kind']=='read' and op['owner_id']=='r0-research']
    assert [op['retry_index'] for op in b_ops]==[0,1]
    assert [op['status'] for op in b_ops]==['unknown','succeeded']
    assert final['budget']['retrieval_rounds_started']==1
    assert final['budget']['calls_reserved']<=final['budget']['limits']['max_calls']


if __name__=='__main__':
    child(Path(sys.argv[1]),sys.argv[2],sys.argv[3])
