"""P6 budget/replay failures, isolated filesystem and fake model only."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import signal
import subprocess
import sys

import pytest

from aika.agents.centralized import CentralLLMBudget
from aika.research_context import ContextBudget
from aika.research_runtime import TaskResearchRuntime
from aika.research_state import Operation, ResearchState
from aika.research_operations import OperationBlocked
from tests.test_research_workspace import query_store, current


def runtime(store, cid):
    state = current(store, cid)
    return TaskResearchRuntime(store, cid, 'task', state.attempt_id,
        budget=ContextBudget(32768, 4096, 1024, 2048), source_status=lambda _: 'valid')


class Model:
    def __init__(self):
        self.count = 0
    def chat_text(self, **kwargs):
        self.count += 1
        return 'complete'


def test_reservation_precedes_request_and_success_replays_without_budget(tmp_path):
    store, cid, _ = query_store(tmp_path)
    r = runtime(store, cid)
    model = Model()
    def checked(**kwargs):
        assert current(store, cid).budget.calls_reserved == 1
        assert current(store, cid).budget.operations[-1].status == 'prepared'
        model.count += 1
        return 'complete'
    model.chat_text = checked
    budget = CentralLLMBudget(model, max_calls=999, research_runtime=r)
    assert budget.max_calls == 8
    with r.using('query_wave'):
        assert budget.client('answer').chat_text(user_prompt='q') == 'complete'
        assert budget.client('answer').chat_text(user_prompt='q') == 'complete'
    assert model.count == 1
    restored = CentralLLMBudget(model, max_calls=12, research_runtime=runtime(store, cid))
    assert restored.calls['total'] == 1 and restored.max_calls == 8
    assert restored.diagnostics()['usage'] is None and restored.diagnostics()['cost'] is None


def test_real_kill_after_reservation_never_refunds_and_retries_once(tmp_path):
    store, cid, _ = query_store(tmp_path)
    script = '''
import os,signal,sys
from aika.conversation_store import ConversationStore
from tests.test_research_budget import runtime
from aika.agents.centralized import CentralLLMBudget
store=ConversationStore(sys.argv[1]);r=runtime(store,sys.argv[2])
class Model:
 def chat_text(self,**kwargs): os.kill(os.getpid(),signal.SIGKILL)
with r.using('query_wave'):
 CentralLLMBudget(Model(),max_calls=12,research_runtime=r).client('answer').chat_text(user_prompt='q')
'''
    result = subprocess.run([sys.executable, '-c', script, str(tmp_path), cid], cwd=Path(__file__).parents[1])
    assert result.returncode == -signal.SIGKILL
    assert current(store, cid).budget.calls_reserved == 1
    assert store.recover_tasks() == 1
    for _ in range(3):
        assert store.recover_tasks() == 0
        assert current(store, cid).budget.calls_reserved == 1
        assert current(store, cid).budget.operations[-1].status == 'unknown'
    old = current(store, cid)
    store.resume_research_state(cid, 'task', request_id='retry', expected_checkpoint_id=old.checkpoint_id, expected_revision=old.revision)
    # This fixture freezes a nonzero retry budget; a new retry consumes a second call.
    r = runtime(store, cid)
    model = Model()
    with r.using('query_wave'):
        assert CentralLLMBudget(model, max_calls=12, research_runtime=r).client('answer').chat_text(user_prompt='q') == 'complete'
    assert model.count == 1
    assert current(store, cid).budget.calls_reserved == 2
    assert current(store, cid).budget.retries_started == 1


def test_store_atomically_enforces_answer_reserve_across_adapters(tmp_path):
    store, cid, state = query_store(tmp_path)
    for i in range(5):
        store.reserve_research_operation(cid, 'task', attempt_id=state.attempt_id,
            operation=Operation(operation_id=f'a{i}', attempt_id=state.attempt_id, kind='llm_call',
                status='prepared', role='answer', calls_reserved=1, input_hash='a'*64))
    def reserve(i):
        try:
            store.reserve_research_operation(cid, 'task', attempt_id=state.attempt_id,
                operation=Operation(operation_id=f'p{i}', attempt_id=state.attempt_id, kind='llm_call',
                    status='prepared', role='planning', calls_reserved=1, input_hash='b'*64))
            return True
        except ValueError:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(reserve, range(2))) == 1
    assert current(store, cid).budget.remaining_calls == 2


def test_failed_persist_never_sends_request(tmp_path, monkeypatch):
    store, cid, _ = query_store(tmp_path)
    r, model = runtime(store, cid), Model()
    def broken(*args, **kwargs):
        raise OSError('sensitive-server-response')
    monkeypatch.setattr(store, 'merge_research_transition', broken)
    with pytest.raises(Exception, match='研究成果保存失败'):
        CentralLLMBudget(model, max_calls=12, research_runtime=r).client('answer').chat_text(user_prompt='q')
    assert model.count == 0 and current(store, cid).budget.calls_reserved == 0


def test_incomplete_stream_is_unknown_and_cannot_be_reused(tmp_path):
    from aika.llm_client import ChatStreamChunk
    store, cid, _ = query_store(tmp_path)
    r = runtime(store, cid)
    class Stream:
        def stream_chat_messages(self, **kwargs):
            yield ChatStreamChunk(content='partial')
    with pytest.raises(RuntimeError, match='完整结束'):
        list(CentralLLMBudget(Stream(), max_calls=12, research_runtime=r).client('answer').stream_chat_messages(messages=[{"role": "user", "content": "q"}]))
    op = current(store, cid).budget.operations[-1]
    assert op.status == 'unknown' and not op.artifact_refs
    assert current(store, cid).budget.calls_reserved == 1


def test_new_query_output_tracks_its_own_deleted_source(tmp_path):
    store, cid, _ = query_store(tmp_path)
    r = runtime(store, cid)
    op = r.operations.prepare('read','rag','query_wave',0,{'query':'q'})
    op = r.operations.succeed(op, {'output': {'chunk_id':'knowledge:'+'a'*32+':1:0', 'text':'original'}})
    r.source_status = lambda _: 'deleted'
    with pytest.raises(OperationBlocked, match='来源'):
        r.operations.prepare('read','rag','query_wave',0,{'query':'q'})


def test_old_schema_is_read_only_without_rewriting(tmp_path):
    import json
    store, cid, _ = query_store(tmp_path)
    path = store._new_path(cid)
    data = json.loads(path.read_text())
    data['turns'][0]['research']['schema_version'] = 1
    path.write_text(json.dumps(data))
    before = path.read_bytes()
    assert store.research_view(cid,'task')['read_only']
    assert store.recover_tasks() == 0
    assert path.read_bytes() == before


def test_counter_restore_does_not_change_frozen_mode(tmp_path):
    from types import SimpleNamespace
    from aika.conversation_store import ConversationStore
    from aika.research_context import ModelTokenCounter
    store = ConversationStore(tmp_path)
    cid = store.create()['id']
    engine = SimpleNamespace(llm_client=SimpleNamespace(model='offline-model', max_tokens=4096),
        multi_agent_max_llm_calls=3, agent_max_steps=2, multi_agent_max_workers=2,
        research_token_counter=ModelTokenCounter('offline-model', tokenizer_model_id='offline-model', encode=list))
    turn = {'task_id':'task','question':'q','thinking_enabled':False,'reasoning_effort':'',
            'lead_role_id':'chief','status':'pending','request_id':'r','request_signature':'s','events':[]}
    TaskResearchRuntime.initial(store,cid,turn,engine)
    store.begin_task(cid,turn)
    with pytest.raises(OperationBlocked) as error:
        TaskResearchRuntime.from_checkpoint(store,cid,'task')
    assert error.value.reason_code == 'config_incompatible'
    restored = TaskResearchRuntime.from_checkpoint(store,cid,'task',counter=engine.research_token_counter)
    assert restored.budget.window == 32768
    budget = CentralLLMBudget(Model(),max_calls=12,research_runtime=restored)
    assert budget.max_calls == 3 and budget.reserved_final_calls == 2


def test_exhausted_unknown_calls_never_gain_default_budget(tmp_path):
    store,cid,_ = query_store(tmp_path)
    r = runtime(store,cid)
    for index in range(8):
        op = r.operations.prepare('llm_call','task','query_wave',0,{'request':index},role='answer',method='chat_text',calls_reserved=1)
        r.operations.fail(op,reason_code='operation_outcome_unknown',unknown=True)
    for _ in range(3):
        rebuilt = CentralLLMBudget(Model(),max_calls=12,research_runtime=runtime(store,cid))
        assert rebuilt.max_calls == 8 and rebuilt.calls['total'] == 8
        assert rebuilt.diagnostics()['remaining_calls'] == 0
        with pytest.raises(OperationBlocked) as error:
            r.operations.prepare('llm_call','task','query_wave',0,{'request':'extra'},role='answer',method='chat_text',calls_reserved=1)
        assert error.value.reason_code == 'budget_exhausted'
    assert current(store,cid).budget.calls_reserved == 8


def test_direct_reserve_cannot_bypass_durable_request_identity(tmp_path):
    store,cid,_ = query_store(tmp_path)
    model = Model()
    with pytest.raises(RuntimeError, match='角色客户端'):
        CentralLLMBudget(model,max_calls=12,research_runtime=runtime(store,cid)).reserve('answer','chat_text')
    assert model.count == 0 and current(store,cid).budget.calls_reserved == 0


def test_timed_out_query_closes_model_and_rejects_late_settlement(tmp_path):
    from aika.agents.centralized import AgentAssignment, AgentResult
    store,cid,_=query_store(tmp_path)
    r=runtime(store,cid)
    assignment=AgentAssignment('rag','rag','q',plan_item_ids=['a'])
    read=r.operations.prepare('read','rag','query_wave',0,{'q':'q'})
    call=r.operations.prepare('llm_call','rag','query_wave',0,{'q':'rewrite'},role='planning',method='chat_text',calls_reserved=1)
    r.complete_query(read,assignment,AgentResult(assignment,'timeout',timed_out=True,error='timeout'))
    before=store._new_path(cid).read_bytes()
    with pytest.raises(OperationBlocked,match='迟到'):
        r.operations.succeed(call,{'value_type':'json','value':'late'})
    assert store._new_path(cid).read_bytes()==before
    assert r.fatal_error is None
    rebuilt = runtime(store,cid)
    with pytest.raises(OperationBlocked,match='已关闭'):
        rebuilt.operations.succeed(call,{'value_type':'json','value':'late'})
    assert rebuilt.fatal_error is None and store._new_path(cid).read_bytes()==before
    assert next(o for o in current(store,cid).budget.operations if o.operation_id==call.operation_id).status=='unknown'
