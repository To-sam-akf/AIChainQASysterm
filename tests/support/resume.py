"""Shared resume fixtures and helpers; no collected tests."""
from collections import Counter
import pytest
from aika.agents.roles import role_context
from aika.conversation_store import ConversationStore
from aika.qa_engine import QAEngine
from aika.research_runtime import TaskResearchRuntime
from tests.support.centralized import SingleRagIndex, StructuredMultiAgentLLM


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


def setup(directory, *, legacy_audit=False):
    store=ConversationStore(directory);cid=store.create()['id']
    engine=QAEngine(data_version="offline-fixture-v1", rag_index=CountedIndex(),llm_client=CountedModel())
    turn={'task_id':'research','question':'浪潮信息有哪些AI服务器业务？','status':'pending',
          'lead_role_id':'chief','thinking_enabled':False,'reasoning_effort':'',
          'request_id':'request','request_signature':'signature','events':[],'answer':'','result':{}}
    runtime=TaskResearchRuntime.initial(store,cid,turn,engine)
    if legacy_audit:
        # Explicit synthetic pre-p3 task, before admission/initial DTO creation.
        from aika.research_state import ResearchState, revised, config_fingerprint
        state = ResearchState.model_validate(turn['research'])
        config = {k: v for k, v in state.effective_config.items() if k not in {'selection_audit_version', 'final_selection_version', 'publication_contract_version'}}
        turn['research'] = revised(state, effective_config=config, config_fingerprint=config_fingerprint(config)).model_dump(mode='json')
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
