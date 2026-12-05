"""Real graph continuation with isolated files and counted fake services."""
from collections import Counter
from contextlib import contextmanager
import json
from pathlib import Path
import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.agents.roles import role_context
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.qa_engine import QAEngine
from aika.research_runtime import TaskResearchRuntime
from tests.test_centralized_multi_agent import SingleRagIndex, StructuredMultiAgentLLM
from tests.test_conversation_roles import request


class StopAfterCommit(BaseException):
    pass


class CountedModel(StructuredMultiAgentLLM):
    def __init__(self): self.counts=Counter()
    def chat_json(self, **kwargs):
        self.counts['json']+=1
        return super().chat_json(**kwargs)
    def chat_messages(self, **kwargs):
        self.counts['answer']+=1
        return super().chat_messages(**kwargs)
    def chat_text(self, **kwargs):
        self.counts['answer']+=1
        return super().chat_text(**kwargs)


class CountedIndex(SingleRagIndex):
    def __init__(self): self.count=0
    def search(self,*args,**kwargs):
        self.count+=1
        return super().search(*args,**kwargs)


def setup(directory):
    store=ConversationStore(directory);cid=store.create()['id']
    engine=QAEngine(rag_index=CountedIndex(),llm_client=CountedModel())
    turn={'task_id':'research','question':'浪潮信息有哪些AI服务器业务？','status':'pending',
          'lead_role_id':'chief','thinking_enabled':False,'reasoning_effort':'',
          'request_id':'request','request_signature':'signature','events':[],'answer':'','result':{}}
    runtime=TaskResearchRuntime.initial(store,cid,turn,engine)
    runtime.initialize_inputs(turn,[])
    store.begin_task(cid,turn);runtime.start()
    return store,cid,engine,runtime


def run_until(store,cid,engine,runtime,boundary):
    original=runtime.checkpoint_stage
    def checkpoint(stage,graph,next_node):
        original(stage,graph,next_node)
        if stage==boundary:raise StopAfterCommit()
    runtime.checkpoint_stage=checkpoint
    with role_context(runtime.event,'chief',fallback_tools=False):
        if boundary=='initial':return
        with pytest.raises(StopAfterCommit):
            engine.answer_question(runtime.state().original_question,thinking_enabled=False,research_runtime=runtime)


BOUNDARIES=[('initial','plan'),('plan','dispatch'),('dispatch','query_wave'),
 ('query_wave','graphrag_join'),('graphrag_join','review'),('review','summarize'),
 ('summarize','generate_answer'),('generate_answer','verify_answer'),('verify_answer','publish')]


@pytest.mark.parametrize('boundary,next_node',BOUNDARIES)
def test_each_real_graph_boundary_resumes_without_replaying_committed_nodes(tmp_path,boundary,next_node,monkeypatch):
    store,cid,engine,runtime=setup(tmp_path)
    run_until(store,cid,engine,runtime,boundary)
    old=runtime.state();assert old.next_node==next_node
    model_before=engine.llm_client.counts.copy();reads_before=engine.rag_index.count
    assert store.recover_tasks()==1
    saved=store.task(cid,'research')['research']
    from aika.langgraph_runner import LangGraphAgentRunner
    visited=[]
    original=TaskResearchRuntime.begin_stage
    def began(self,stage,graph_state=None):
        visited.append(stage)
        return original(self,stage,graph_state)
    monkeypatch.setattr(TaskResearchRuntime,'begin_stage',began)
    result=ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
        expected_checkpoint_id=saved['checkpoint_id'],expected_revision=saved['revision'],source_status=lambda _:'valid')
    final=store.task(cid,'research')
    assert final['status']=='completed', final.get('error')
    assert result==final['result'] and result['answer']
    assert final['research']['budget']['calls_reserved']>=old.budget.calls_reserved
    assert not visited or visited[0]==next_node
    if boundary in {'query_wave','graphrag_join','review','summarize','generate_answer','verify_answer'}:
        assert engine.rag_index.count==reads_before
    if boundary in {'generate_answer','verify_answer'}:
        assert model_before['answer'] > 0
        assert engine.llm_client.counts['answer']==model_before['answer']
    if boundary=='verify_answer':
        assert engine.llm_client.counts==model_before
    final_before=json.dumps(final,sort_keys=True,ensure_ascii=False)
    again=ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
        expected_checkpoint_id='obsolete',expected_revision=0)
    assert again['answer']==result['answer']
    assert json.dumps(store.task(cid,'research'),sort_keys=True,ensure_ascii=False)==final_before


def test_checkpoint_object_failure_does_not_advance_node(tmp_path,monkeypatch):
    store,cid,engine,runtime=setup(tmp_path)
    old=runtime.state()
    def broken(*args,**kwargs):raise OSError('private service details')
    monkeypatch.setattr(runtime,'_graph_object',broken)
    with pytest.raises(OSError):
        with role_context(runtime.event,'chief',fallback_tools=False):
            engine.answer_question(old.original_question,research_runtime=runtime)
    after=runtime.state()
    assert after.checkpoint_id==old.checkpoint_id and after.next_node=='plan'
    assert after.plan==old.plan
    assert not any(e.get('status')=='completed' and e.get('type')=='role_event' for e in store.task(cid,'research')['events'])


def test_changed_engine_config_refuses_resume_without_model_or_budget_reset(tmp_path):
    from aika.research_operations import OperationBlocked
    store,cid,engine,runtime=setup(tmp_path)
    run_until(store,cid,engine,runtime,'plan');store.recover_tasks()
    saved=runtime.state();engine.multi_agent_max_llm_calls+=1
    before=engine.llm_client.counts.copy()
    with pytest.raises(OperationBlocked) as error:
        ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id=saved.checkpoint_id,expected_revision=saved.revision)
    assert error.value.reason_code=='config_incompatible'
    assert runtime.state().budget==saved.budget and engine.llm_client.counts==before


def sourced_setup(directory):
    from dataclasses import replace
    from aika.llm_client import ChatTextResult
    store,cid,engine,runtime=setup(directory)
    class Index(CountedIndex):
        def search(self,*args,**kwargs):
            original=super().search(*args,**kwargs)[0]
            return [replace(original,chunk_id='knowledge:'+'a'*32+':1:0',
                report_id='knowledge:'+'a'*32, text='浪潮信息布局AI服务器。DELETED_SENTINEL',snippet='DELETED_SENTINEL',score=20.0),original]
    class Model(CountedModel):
        reject_deleted=False
        def __init__(self):
            super().__init__()
            self.resumed_inputs=[]
        def record_input(self,method,kwargs):
            if self.reject_deleted:
                self.resumed_inputs.append((method,json.dumps(kwargs,ensure_ascii=False)))
        def chat_json(self,**kwargs):
            self.record_input('chat_json',kwargs)
            return super().chat_json(**kwargs)
        def chat_messages(self,**kwargs):
            self.record_input('chat_messages',kwargs)
            if self.reject_deleted:
                self.counts['answer']+=1
                return ChatTextResult(content='核心判断：浪潮信息布局AI服务器 [E2]。')
            return super().chat_messages(**kwargs)
        def chat_text(self,**kwargs):
            self.record_input('chat_text',kwargs)
            if self.reject_deleted:
                self.counts['answer']+=1
                return '核心判断：浪潮信息布局AI服务器 [E2]。'
            return super().chat_text(**kwargs)
    engine.rag_index=Index();engine.llm_client=Model();runtime.source_status=lambda _:'valid'
    return store,cid,engine,runtime


def test_deleted_source_revokes_completion_and_generates_safe_limited_report(tmp_path):
    store,cid,engine,runtime=sourced_setup(tmp_path)
    run_until(store,cid,engine,runtime,'summarize')
    before=runtime.state();assert any(item.status=='completed' for item in before.plan.items)
    store.recover_tasks();saved=runtime.state()
    engine.llm_client.reject_deleted=True
    reads=engine.rag_index.count
    result=ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
        expected_checkpoint_id=saved.checkpoint_id,expected_revision=saved.revision,
        source_status=lambda source:'deleted' if (source.source_id if hasattr(source,'source_id') else source['source_id'])=='a'*32 else 'valid')
    after=runtime.state()
    assert after.status=='completed' and after.outcome=='partial'
    assert after.invalidated_artifacts and engine.rag_index.count==reads
    assert 'DELETED_SENTINEL' not in result['answer']
    assert any(method in {'chat_text','chat_messages'} for method,_ in engine.llm_client.resumed_inputs)
    assert all('DELETED_SENTINEL' not in payload for _,payload in engine.llm_client.resumed_inputs)
    assert any(item.status=='blocked' and item.gap_refs for item in after.plan.items)
    assert after.citation_registry==before.citation_registry
    assert after.budget.calls_reserved>=before.budget.calls_reserved


def test_source_recovery_write_failure_never_strands_running_attempt(tmp_path,monkeypatch):
    store,cid,engine,runtime=sourced_setup(tmp_path)
    run_until(store,cid,engine,runtime,'summarize');store.recover_tasks();saved=runtime.state()
    original=TaskResearchRuntime._graph_object
    def broken(self,*args,**kwargs):
        raise OSError('private-response')
    monkeypatch.setattr(TaskResearchRuntime,'_graph_object',broken)
    with pytest.raises(OSError):
        ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id=saved.checkpoint_id,expected_revision=saved.revision,source_status=lambda _:'deleted')
    after=runtime.state()
    assert after.status=='failed' and after.next_node==saved.next_node
    assert after.checkpoint_id==saved.checkpoint_id
    assert 'private-response' not in json.dumps(store.task(cid,'research'),ensure_ascii=False)


def test_source_unavailable_preflight_does_not_revoke_history(tmp_path):
    from aika.research_operations import OperationBlocked
    store,cid,engine,runtime=sourced_setup(tmp_path)
    run_until(store,cid,engine,runtime,'summarize');store.recover_tasks();saved=runtime.state()
    with pytest.raises(OperationBlocked) as error:
        ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id=saved.checkpoint_id,expected_revision=saved.revision,source_status=lambda _:'unavailable')
    assert error.value.reason_code=='source_unavailable'
    assert runtime.state()==saved


def test_source_bearing_graph_fields_use_private_validated_object_references(tmp_path):
    from aika.conversation_store import ConversationNotFoundError
    store,cid,engine,runtime=setup(tmp_path)
    run_until(store,cid,engine,runtime,'query_wave')
    state=runtime.state();root=state.manifest[state.graph_checkpoint_ref]
    wire=store.workspace.read(cid,'research',root.content_hash)
    for field in ('retrieval_state','wave_results'):
        ref=wire['state'][field]
        assert set(ref)=={'graph_object_ref','content_hash'}
        assert ref['graph_object_ref'] in root.artifact_dependencies
        assert state.manifest[ref['graph_object_ref']].content_hash==ref['content_hash']
        with pytest.raises(ConversationNotFoundError):
            store.read_research_artifact(cid,'research',ref['graph_object_ref'])
    decoded=runtime._read_graph(state)
    assert 'dto' in decoded['state']['retrieval_state']


@pytest.mark.parametrize('damage',[[], {'bad':'id'}, 'outside-manifest'])
def test_malformed_graph_reference_stops_before_new_attempt(tmp_path,damage):
    from aika.research_operations import OperationBlocked
    store,cid,engine,runtime=setup(tmp_path)
    run_until(store,cid,engine,runtime,'plan');store.recover_tasks();state=runtime.state()
    root=state.manifest[state.graph_checkpoint_ref]
    payload=store.workspace.read(cid,'research',root.content_hash)
    payload['state']['retrieval_state']['graph_object_ref']=damage
    changed=store.workspace.put(cid,'research',payload)
    path=store._new_path(cid);record=json.loads(path.read_text())
    record['turns'][0]['research']['manifest'][state.graph_checkpoint_ref]['content_hash']=changed
    path.write_text(json.dumps(record,ensure_ascii=False))
    before=engine.llm_client.counts.copy()
    with pytest.raises(OperationBlocked) as error:
        ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id=state.checkpoint_id,expected_revision=state.revision)
    assert error.value.reason_code=='checkpoint_invalid'
    assert runtime.state().attempt_id==state.attempt_id and engine.llm_client.counts==before


def test_deleted_source_before_review_saves_gaps_without_publishing(tmp_path):
    from aika.research_operations import OperationBlocked
    store,cid,engine,runtime=sourced_setup(tmp_path)
    run_until(store,cid,engine,runtime,'query_wave');store.recover_tasks();state=runtime.state()
    before=engine.llm_client.counts.copy()
    with pytest.raises(OperationBlocked) as error:
        ConversationTaskRuntime().execute_research_checkpoint(store,cid,'research',engine,
            expected_checkpoint_id=state.checkpoint_id,expected_revision=state.revision,
            source_status=lambda _:'deleted')
    assert error.value.reason_code=='source_deleted'
    after=runtime.state()
    assert after.status=='blocked' and after.invalidated_artifacts
    assert any(item.gap_refs for item in after.plan.items)
    assert after.report_artifact_id is None and engine.llm_client.counts==before
