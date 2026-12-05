"""P7 source-loss projections: no services, no writes, no historical mutation."""
from dataclasses import replace

import pytest

from aika.agent_runner import AgentRetrievalState
from aika.agents.centralized import EvidenceCandidate, ReviewReport
from aika.agents.coverage import CoverageReport
from aika.professional_qa import EvidenceCard
from aika.research_invalidation import source_invalidation
from aika.research_operations import OperationBlocked
from aika.research_state import ResearchState
from tests.test_research_state import initial, running, partial, HASH

DOC = 'a' * 32


def state_with_source():
    payload = running(initial()).model_dump(mode='json')
    payload['manifest']['ev-a']['source_dependencies'][0]['source_id'] = DOC
    payload['manifest']['derived'] = {'artifact_id':'derived','content_hash':HASH,'type':'note',
        'plan_item_id':'a','stage':'review','artifact_dependencies':['ev-a']}
    payload['plan']['items'][0]['result_refs'] = ['derived']
    return ResearchState.model_validate(payload)


def graph():
    deleted = EvidenceCard('', 'rag', 'deleted', 'SECRET_DELETED_TEXT', source='knowledge:'+DOC+':1:0',company='A公司')
    valid = EvidenceCard('', 'rag', 'remaining', 'valid original evidence', source='static-original',company='C公司')
    candidates = [EvidenceCandidate('gone',deleted,'rag'),EvidenceCandidate('kept',valid,'rag')]
    coverage = CoverageReport('pass',['business'],['business'],[],[],'evidence_sufficient',1,3)
    return {'candidate_entries':[(deleted,'rag'),(valid,'rag')], 'candidates':candidates,
        'raw_cards':[deleted,valid], 'evidence_cards':[deleted,valid],
        'retrieval_state':AgentRetrievalState(graph_records=[{'source':'knowledge:'+DOC+':1:0','evidence':'SECRET_DELETED_TEXT'},
            {'source':'static-original','evidence':'valid original evidence'}]),
        'coverage_report':coverage,'review_report':ReviewReport(['gone','kept'],[],[],coverage,'llm'),
        'answer':'SECRET_DELETED_TEXT','result':{'answer':'old'},'planned_assignments':['old']}


def test_deleted_source_invalidates_dependents_and_retracts_completion_without_history_mutation():
    state = state_with_source()
    before = state.model_dump(mode='json')
    original = graph()
    result = source_invalidation(state,original,lambda _: 'deleted')
    assert set(result['invalidated_artifacts']) == {'ev-a','derived'}
    assert result['invalidation_details']['derived']['dependencies'] == ['ev-a']
    assert result['reason_code'] == 'source_deleted'
    assert result['affected_item_ids'] == ['a','report']
    plan = result['plan']
    assert plan.plan_revision == state.plan.plan_revision + 1
    by_id = {item.id:item for item in plan.items}
    assert by_id['a'].status == by_id['report'].status == 'blocked'
    assert not by_id['a'].completion_criteria[0].satisfied
    assert not by_id['a'].evidence_refs
    assert by_id['a'].gap_refs and by_id['a'].result_refs
    assert state.model_dump(mode='json') == before
    assert result['graph_state']['planned_assignments'] == []
    assert result['graph_state']['review_report'].accepted_ids == ['kept']
    assert len(result['graph_state']['retrieval_state'].graph_records) == 1
    assert 'answer' not in result['graph_state'] and 'result' not in result['graph_state']
    assert not result['graph_state']['coverage_report'].should_continue
    assert original['answer'] == 'SECRET_DELETED_TEXT'
    assert all('SECRET_DELETED_TEXT' not in str(payload) for payload in result['objects'].values())


def test_unavailable_source_does_not_revoke_or_misclassify_deleted():
    state = state_with_source()
    before = state.model_dump(mode='json')
    with pytest.raises(OperationBlocked) as error:
        source_invalidation(state,graph(),lambda _: 'unavailable')
    assert error.value.reason_code == 'source_unavailable'
    assert state.model_dump(mode='json') == before


def test_stale_source_uses_unavailable_reason_and_valid_source_is_noop():
    state = state_with_source()
    assert source_invalidation(state,graph(),lambda _: 'valid') is None
    result = source_invalidation(state,graph(),lambda _: 'stale')
    assert result['reason_code'] == 'source_unavailable'
    assert result['invalidation_details']['ev-a']['sources'][0]['state'] == 'stale'


def test_completed_task_is_never_reopened_or_queried():
    state = partial(state_with_source())
    def no_query(_):
        pytest.fail('completed task must use the readonly result path')
    assert source_invalidation(state,graph(),no_query) is None


def test_inline_query_source_is_filtered_even_without_registered_evidence():
    state = initial()
    result = source_invalidation(state,graph(),lambda _: 'deleted')
    assert result is not None and not result['invalidated_artifacts']
    assert result['graph_state']['review_report'].accepted_ids == ['kept']
    assert result['plan'].plan_revision == 1
    assert result['graph_state']['coverage_report'].missing == ['source_evidence']


def test_missing_cells_keep_surviving_evidence_and_remove_invalid_refs():
    state = state_with_source()
    payload = state.model_dump(mode='json')
    payload['manifest']['valid'] = {'artifact_id':'valid','content_hash':HASH,'type':'evidence','plan_item_id':'a','stage':'review'}
    item = payload['plan']['items'][0]
    item['coverage_cells'] = [{'key':'cell','company':'A公司','period':None,'dimension':'business',
        'coverage':'company_coverage','condition':'业务原文','status':'satisfied','evidence_refs':['ev-a','valid']}]
    item['evidence_refs'] = ['ev-a','valid']
    state = ResearchState.model_validate(payload)
    result = source_invalidation(state,graph(),lambda _: 'deleted')
    company = next(item for item in result['plan'].items if item.id == 'a')
    assert company.coverage_cells[0].evidence_refs == ['valid']
    assert company.coverage_cells[0].status == 'satisfied'
    assert company.status == 'blocked'
    assert company.evidence_refs == ['valid']
