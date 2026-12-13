"""P11 generation failures remain distinct from evidence-limited conclusions."""
import pytest

from aika.generation_policy import GenerationFailure
from aika.llm_client import ChatStreamChunk
from aika.professional_qa import EvidenceCard
from aika.qa_engine import QAEngine, NO_EVIDENCE_ANSWER
from aika.question_planner import heuristic_plan_question


def generation_args(client):
    question = '英维克液冷业务有哪些？'
    return (question, question, [], heuristic_plan_question(question), [],
            [EvidenceCard('E1', 'claim', '液冷业务', '英维克提供液冷产品。', company='英维克')], [], {}, client, [])


@pytest.mark.parametrize('kind', ['missing_model', 'empty_body', 'request_failed'])
def test_research_sync_failure_is_typed_and_never_template(kind):
    class Model:
        def chat_text(self, **kwargs):
            if kind == 'request_failed':
                raise RuntimeError('provider unavailable')
            return '  '
    client = None if kind == 'missing_model' else Model()
    with pytest.raises(GenerationFailure) as caught:
        QAEngine(mode='research')._generate_answer(*generation_args(client))
    assert caught.value.kind == kind
    assert caught.value.partial_result['answer'] == ''
    assert caught.value.partial_result['diagnostics']['generation_failure']['kind'] == kind
    if kind == 'request_failed':
        assert caught.value.__cause__.args == ('provider unavailable',)


def test_demo_template_ignores_model_and_no_evidence_keeps_business_message():
    class Model:
        def chat_text(self, **kwargs): pytest.fail('demo called model')
    engine = QAEngine(mode='demo')
    args = generation_args(Model())
    answer, _ = engine._generate_answer(*args)
    assert '英维克' in answer and '液冷' in answer
    events = list(engine._generate_answer_stream(*args[:-1], thinking_enabled=False, generation_diagnostics=args[-1]))
    assert events[-1]['type'] == 'answer_complete' and events[-1]['answer'] == answer
    empty_args = list(generation_args(None)); empty_args[5] = []
    assert QAEngine()._generate_answer(*empty_args) == (NO_EVIDENCE_ANSWER, '')


def test_stream_client_without_completion_marker_is_not_final_without_runtime():
    class Model:
        def stream_chat_messages(self, **kwargs):
            yield ChatStreamChunk(content='half')
    events = []
    with pytest.raises(GenerationFailure) as caught:
        for event in QAEngine()._generate_answer_stream(*generation_args(Model())[:-1], thinking_enabled=False):
            events.append(event)
    assert caught.value.kind == 'stream_interrupted'
    assert caught.value.partial_result['answer'] == 'half'
    assert [e['type'] for e in events] == ['answer_delta']


@pytest.mark.usefixtures('enabled_research_resume')
def test_ordinary_stream_error_preserves_incomplete_draft_and_explicit_retry(tmp_path):
    from aika.agents.roles import role_context
    from aika.langgraph_runner import LangGraphAgentRunner
    from aika.research_runtime import TaskResearchRuntime
    from aika.conversation_tasks import ConversationTaskRuntime
    from tests.support.resume import setup, run_until, CountedModel
    store, cid, engine, initial = setup(tmp_path / 'conversations')
    run_until(store, cid, engine, initial, 'summarize')
    retrievals = engine.rag_index.count
    class PartialModel(CountedModel):
        def stream_chat_messages(self, **kwargs):
            self.counts['stream'] += 1
            yield ChatStreamChunk(content='P11_HALF_DRAFT')
            raise RuntimeError('provider socket lost')
    model = PartialModel(); engine.llm_client = model
    store.recover_tasks(); state = initial.state()
    runtime = TaskResearchRuntime.prepare_resume(store, cid, 'research', engine,
        expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision, source_status=lambda _: 'valid')
    with role_context(runtime.event, 'chief', fallback_tools=False), pytest.raises(GenerationFailure) as caught:
        LangGraphAgentRunner(engine, research_runtime=runtime)._invoke(state.original_question, None,
            thinking_enabled=False, reasoning_effort=None, streaming=True, progress_callback=runtime.event)
    runtime.fail(caught.value)
    state = runtime.state(); turn = store.task(cid, 'research')
    assert state.status == 'interrupted' and state.reason_code == 'generation_failed'
    assert state.next_node == 'generate_answer' and not state.report_artifact_id
    assert turn['answer'] == 'P11_HALF_DRAFT'
    assert turn['result']['evidence_cards']
    assert not turn['result'].get('verification')
    stream = next(o for o in state.budget.operations if o.method == 'stream_chat_messages')
    assert stream.status == 'unknown' and stream.calls_reserved == 1 and not stream.artifact_refs
    drafts = [e for e in state.manifest.values() if e.type == 'draft']
    assert len(drafts) == 1
    draft = store.read_research_artifact(cid, 'research', drafts[0].artifact_id, source_status=lambda _: 'valid')
    assert draft['status'] == 'incomplete' and draft['answer'] == 'P11_HALF_DRAFT'
    assert model.counts['stream'] == 1 and model.counts['answer'] == 0
    before_calls = state.budget.calls_reserved
    import shutil
    from aika.conversation_store import ConversationStore
    original_dir = store.directory
    original_bytes = {p.relative_to(original_dir): p.read_bytes() for p in original_dir.rglob('*') if p.is_file()}
    shutil.copytree(original_dir, tmp_path / 'backup')
    shutil.copytree(tmp_path / 'backup', tmp_path / 'restored')
    store = ConversationStore(tmp_path / 'restored')
    runtime.store = store
    result = ConversationTaskRuntime().execute_research_checkpoint(store, cid, 'research', engine,
        expected_checkpoint_id=state.checkpoint_id, expected_revision=state.revision, source_status=lambda _: 'valid')
    assert 'P11_HALF_DRAFT' not in result['answer']
    final = runtime.state()
    assert final.status == 'completed' and final.budget.calls_reserved == before_calls + 1
    assert engine.rag_index.count == retrievals
    assert model.counts['stream'] == model.counts['answer'] == 1
    assert next(o for o in final.budget.operations if o.operation_id == stream.operation_id).status == 'unknown'
    assert drafts[0].artifact_id in final.manifest
    for directory in (original_dir, tmp_path / 'backup'):
        assert original_bytes == {p.relative_to(directory): p.read_bytes() for p in directory.rglob('*') if p.is_file()}
    assert store.read_research_artifact(cid, 'research', drafts[0].artifact_id, source_status=lambda _: 'valid') == draft


def test_standalone_research_failure_preserves_evidence(tmp_path, monkeypatch):
    from aika.agents.research_agent import ResearchAgent, TASK_SPECS
    from dataclasses import replace
    # Keep this fault probe focused on generation: the full profile normalizer
    # requests metrics that this deliberately tiny evidence fixture lacks.
    monkeypatch.setitem(TASK_SPECS, 'company_profile', replace(TASK_SPECS['company_profile'], normalizer=lambda goal: goal))
    from aika.agents.store import AgentTaskStore
    from tests.support.resume import CountedModel, CountedIndex
    class BrokenModel(CountedModel):
        def chat_text(self, **kwargs):
            self.counts['answer'] += 1
            raise RuntimeError('provider unavailable')
        def chat_text_with_metadata(self, **kwargs):
            raise RuntimeError('provider unavailable')
        def chat_messages(self, **kwargs):
            raise RuntimeError('provider unavailable')
    engine = QAEngine(llm_client=BrokenModel(), rag_index=CountedIndex(), data_version='offline-fixture-v1')
    store = AgentTaskStore(tmp_path / 'independent')
    result = ResearchAgent(engine, store).run(task_type='company_profile', goal='浪潮信息有哪些AI服务器业务？')
    assert result['status'] == 'failed'
    assert result['evidence_cards']
    assert result['diagnostics']['generation_failure']['kind'] == 'request_failed'
    assert result['final_outputs']['report_markdown'] == ''
    assert result['final_outputs']['evidence_card_count'] == len(result['evidence_cards'])
    assert store.get(result['task_id'])['evidence_cards'] == result['evidence_cards']


def test_stream_preselects_sync_transport_once_when_stream_is_unsupported():
    class Model:
        calls = 0
        def chat_text(self, **kwargs):
            self.calls += 1
            return '有证据的回答 [E1]'
    model = Model()
    events = list(QAEngine()._generate_answer_stream(*generation_args(model)[:-1], thinking_enabled=False))
    assert model.calls == 1
    assert events[-1]['type'] == 'answer_complete'
    assert ''.join(e['content'] for e in events if e['type'] == 'answer_delta') == events[-1]['answer']


@pytest.mark.parametrize('reason', ['stop', '[DONE]', 'length', 'content_filter'])
def test_direct_stream_terminal_contract_without_runtime(reason):
    class Model:
        def stream_chat_messages(self, **kwargs):
            yield ChatStreamChunk(content='answer', finish_reason=reason)
    events = []
    if reason in {'stop', '[DONE]'}:
        events = list(QAEngine()._generate_answer_stream(*generation_args(Model())[:-1], thinking_enabled=False))
        assert events[-1]['type'] == 'answer_complete'
    else:
        with pytest.raises(GenerationFailure) as caught:
            for event in QAEngine()._generate_answer_stream(*generation_args(Model())[:-1], thinking_enabled=False):
                events.append(event)
        assert caught.value.partial_result['answer'] == 'answer'
        assert [e['type'] for e in events] == ['answer_delta']


def test_generation_error_redacts_basic_authorization_and_url_tokens():
    import json
    from aika.generation_policy import safe_error
    detail = ('HTTP 503 Authorization: Basic BASIC_SENTINEL; '
              'https://provider.invalid/chat?token=TOKEN_SENTINEL&key=KEY_SENTINEL '
              'api_key=SECRET_SENTINEL')
    payload = safe_error({'error': detail, 'nested': [{'message': detail}]})
    serialized = json.dumps(payload)
    for secret in ('BASIC_SENTINEL', 'TOKEN_SENTINEL', 'KEY_SENTINEL', 'SECRET_SENTINEL'):
        assert secret not in serialized
    assert 'HTTP 503' in serialized and 'provider.invalid' in serialized
    failure = GenerationFailure('request_failed', error=RuntimeError(detail), diagnostics=[{'error': detail}])
    serialized = json.dumps(failure.partial_result)
    assert all(secret not in serialized for secret in ('BASIC_SENTINEL', 'TOKEN_SENTINEL', 'KEY_SENTINEL', 'SECRET_SENTINEL'))


@pytest.mark.parametrize('used, latest_retry, expected', [(0, 0, None), (3, 0, 'budget_exhausted'), (0, 1, 'operation_outcome_unknown')])
def test_resume_generation_checks_current_operation_key_and_retry_budget(monkeypatch, used, latest_retry, expected):
    from types import SimpleNamespace as NS
    from aika.research_recovery import local_resume_reason
    monkeypatch.setattr('aika.research_recovery.read_graph_checkpoint', lambda *args: {})
    # A previous input exhausted its retry. A later input has a separate key.
    operations = [NS(kind='artifact', node='generate_answer', operation_key='old-input', retry_index=1, status='unknown'),
                  NS(kind='artifact', node='generate_answer', operation_key='current-input', retry_index=latest_retry, status='unknown')]
    state = NS(graph_checkpoint_ref='checkpoint', effective_config={'mode': 'research', 'graph_backend': 'csv', 'data_version': 'fixture',
               'answer_style_version': 1, 'session_context_version': 1},
               next_node='generate_answer', reason_code='generation_failed',
               budget=NS(remaining_calls=5, retries_started=used, limits=NS(max_retries=3), operations=operations))
    assert local_resume_reason(None, state) == expected


def test_historical_succeeded_generation_with_empty_body_diagnostics_is_not_reused(tmp_path):
    from aika.research_recovery import read_graph_checkpoint
    from aika.research_operations import OperationBlocked
    from tests.support.resume import setup, run_until
    store, cid, engine, runtime = setup(tmp_path / 'conversations')
    run_until(store, cid, engine, runtime, 'summarize')
    graph = read_graph_checkpoint(store, runtime.state())
    assert runtime.prepare_generation(graph) is None
    runtime.operations.succeed(runtime.active_generation, {'answer': '旧版失败提示，不是模型正文',
        'generation_diagnostics': [{'mode': 'non_stream', 'answer_chars': 0}]})
    before = store.task(cid, 'research')
    model_calls = engine.llm_client.counts.copy()
    with pytest.raises(OperationBlocked) as caught:
        runtime.prepare_generation(graph)
    assert caught.value.reason_code == 'checkpoint_invalid'
    assert store.task(cid, 'research') == before
    assert engine.llm_client.counts == model_calls


def test_stream_network_failure_before_output_is_request_failure_without_sync_retry():
    import requests
    class Model:
        calls = 0
        def stream_chat_messages(self, **kwargs):
            self.calls += 1
            raise requests.ConnectionError('provider connection refused')
            yield  # Keep the same lazy transport boundary as a real stream.
        def chat_text(self, **kwargs):
            pytest.fail('failed stream implicitly invoked sync generation')
    model = Model()
    with pytest.raises(GenerationFailure) as caught:
        list(QAEngine()._generate_answer_stream(*generation_args(model)[:-1], thinking_enabled=False))
    assert caught.value.kind == 'request_failed'
    assert caught.value.partial_result['answer'] == ''
    assert model.calls == 1


def test_failure_event_never_advertises_resume_without_budget(tmp_path):
    from tests.support.resume import setup, run_until
    store, cid, engine, runtime = setup(tmp_path / 'conversations')
    run_until(store, cid, engine, runtime, 'summarize')
    for i in range(runtime.state().budget.remaining_calls):
        runtime.operations.prepare('llm_call', 'task', 'generate_answer', 0, {'exhaust': i},
            role='answer', calls_reserved=1)
    runtime.fail(GenerationFailure('request_failed'))
    state = runtime.state()
    assert state.reason_code == 'generation_failed' and not state.can_resume
    states = [e['state'] for e in store.task(cid, 'research')['events'] if e['type'] == 'research_state']
    assert states[-1]['can_resume'] is False
