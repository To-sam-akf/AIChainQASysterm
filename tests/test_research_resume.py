"""P7 graph entry routing and synchronous execution guards, without services."""
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.langgraph_runner import LangGraphAgentRunner
from aika.research_context import ContextBudget


NODES = ['plan','dispatch','query_wave','graphrag_join','review','summarize','generate_answer','verify_answer','publish']


class RoutingRuntime:
    def __init__(self, entry):
        self.budget = ContextBudget(32768,4096,1024,2048)
        self.counter = lambda text: len(text)
        from aika.research_state import BudgetState, BudgetLimits
        self._state = SimpleNamespace(budget=BudgetState(limits=BudgetLimits(max_calls=8,max_retrieval_rounds=4,max_retries=2)), next_node=entry, status='running', effective_config={},
            plan=SimpleNamespace(items=[] if entry == 'plan' else ['existing']))
        self.visited = []
        self.published = 0
    def state(self):
        return self._state
    def require_active(self, allow_completed=False):
        assert self._state.status == 'running' or allow_completed
        return self._state
    def resume_graph_state(self):
        return {'question':'frozen question','timings_ms':{'total':10.0},'errors':[],
            'result':{'answer':'saved final'},'answer':'saved draft'}
    def restore_session(self, graph):
        return object()
    def ensure_initial_checkpoint(self, graph):
        raise AssertionError('resume must not create a fresh checkpoint')
    @contextmanager
    def using(self, stage):
        yield
    def begin_stage(self, stage, graph):
        self.visited.append(stage)
    def prepare_generation(self, graph):
        return None
    def finish_stage(self, stage, graph):
        pass
    def publish(self, result):
        self.visited.append('publish')
        self.published += 1
        self._state.status = 'completed'
        return {**result,'published':True}


class RoutingRunner(LangGraphAgentRunner):
    def _plan_node(self,state): return {}
    def _dispatch_node(self,state): return {}
    def _query_wave_node(self,state): return {}
    def _graphrag_join_node(self,state): return {}
    def _review_node(self,state): return {}
    def _summarize_node(self,state): return {}
    def _generate_answer_node(self,state): return {}
    def _verify_answer_node(self,state): return {'result':{'answer':'verified answer'}}


@pytest.mark.parametrize('entry',NODES)
def test_validated_entry_runs_only_remaining_nodes(entry):
    runtime=RoutingRuntime(entry)
    runner=RoutingRunner(SimpleNamespace(llm_client=None),research_runtime=runtime)
    result=runner.run('must not restart original question')
    assert runtime.visited == NODES[NODES.index(entry):]
    assert runtime.published == 1
    assert result['published']
    assert result['answer'] == ('saved final' if entry == 'publish' else 'verified answer')


def test_graph_rejects_unknown_entry_without_running_nodes():
    runtime=RoutingRuntime('guessed-node')
    runner=RoutingRunner(SimpleNamespace(llm_client=None),research_runtime=runtime)
    with pytest.raises(ValueError,match='checkpoint_invalid'):
        runner.run('q')
    assert runtime.visited == []


def test_invoke_uses_active_config_but_keeps_later_state_reads(monkeypatch):
    runtime = RoutingRuntime("publish")
    runtime._state.effective_config.update(thinking_enabled=True, reasoning_effort="high")
    active, later = runtime._state, SimpleNamespace(**vars(runtime._state))
    later.effective_config = {"thinking_enabled": False, "reasoning_effort": "low"}
    original = runtime.require_active
    def require_active(allow_completed=False):
        result = original(allow_completed)
        # A later read is still needed after dependency construction. Its
        # config must not replace the configuration returned by this guard.
        runtime._state = later
        return result
    monkeypatch.setattr(runtime, "require_active", require_active)
    captured = {}
    runner = RoutingRunner(SimpleNamespace(llm_client=None), research_runtime=runtime)
    runner._graph = SimpleNamespace(invoke=lambda state: captured.update(state) or state)
    runner.run("q", thinking_enabled=False, reasoning_effort="low")
    assert captured["thinking_enabled"] is True
    assert captured["reasoning_effort"] == "high"
    assert captured["llm_options"]["thinking_enabled"] is True
    assert runtime._state is later
    assert active is not later


def test_invoke_active_guard_stops_before_graph_or_config_use(monkeypatch):
    from aika.research_operations import OperationBlocked
    runtime = RoutingRuntime("publish")
    def stopped(*args, **kwargs):
        raise OperationBlocked("checkpoint_invalid", "执行批次已失效")
    monkeypatch.setattr(runtime, "require_active", stopped)
    runner = RoutingRunner(SimpleNamespace(llm_client=None), research_runtime=runtime)
    with pytest.raises(OperationBlocked, match="执行批次已失效"):
        runner.run("q")
    assert runtime.visited == []


def test_synchronous_entry_claim_rejects_parallel_duplicate_before_prepare(tmp_path):
    from aika.conversation_tasks import ConversationTaskRuntime
    from aika.conversation_store import ConversationStore, ConversationConflictError
    runtime,store=ConversationTaskRuntime(),ConversationStore(tmp_path)
    cid=store.create()['id']
    key=(str(store.directory.resolve()),cid,'task')
    runtime._executions.add(key)
    with pytest.raises(ConversationConflictError):
        runtime.execute_research_checkpoint(store,cid,'task',object(),expected_checkpoint_id='checkpoint',expected_revision=0)


def test_resume_context_never_falls_back_to_legacy_or_workflow():
    from aika.qa_engine import QAEngine
    from aika.agents.qa_agent import QAAgent
    from aika.research_operations import OperationBlocked
    engine=QAEngine(data_version="offline-fixture-v1", mode="demo", llm_client=None)
    engine.enable_agent=False
    with pytest.raises(OperationBlocked) as error:
        engine.answer_question('q',research_runtime=object())
    assert error.value.reason_code == 'config_incompatible'
    with pytest.raises(OperationBlocked):
        list(engine.answer_question_stream('q',research_runtime=object()))
    engine.enable_agent=True
    engine.agent_runner='legacy'
    with pytest.raises(OperationBlocked):
        QAAgent(engine).run('q',research_runtime=object())
    with pytest.raises(OperationBlocked):
        list(QAAgent(engine).run_stream('q',research_runtime=object()))
