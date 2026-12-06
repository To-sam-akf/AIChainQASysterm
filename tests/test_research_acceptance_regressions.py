"""Regression cases discovered in actual P12 integration, without paid calls."""
from types import SimpleNamespace

import pytest

from aika.agents.centralized import CentralLLMBudget, CentralizedCoordinator, ReviewReport
from aika.agents.coverage import CoverageReport
from aika.langgraph_runner import LangGraphAgentRunner
from aika.qa_engine import QAEngine
from aika.research_plan import ResearchPlanSession
from tests.support.plans import fixture_plan, cards
from tests.p0_harness import offline_scope


@pytest.mark.parametrize('used,expected_queries',[(7,1),(8,0)])
def test_review_uses_affordable_targeted_wave_and_prioritizes_uncovered_company(tmp_path, used, expected_queries):
    with offline_scope(tmp_path):
        plan,task=fixture_plan(max_calls=12)
        session=ResearchPlanSession(plan,task)
        available_cards=[card for card in cards() if card.company!='B公司']
        engine=QAEngine(data_version="offline-fixture-v1", rag_index=object(),llm_client=object())
        budget=CentralLLMBudget(engine.llm_client,max_calls=12)
        budget._used=used
        coordinator=CentralizedCoordinator(engine,llm_budget=budget,llm_options={})
        candidates=coordinator.build_candidates([(card,'rag') for card in available_cards],plan=plan)
        report=ReviewReport([candidate.candidate_id for candidate in candidates],[],[],
            CoverageReport('pass',task.required_coverage,task.required_coverage,[],[],'evidence_sufficient',0,3),'fixture')
        coordinator.review=lambda **kwargs:report
        state={'plan':plan,'task_plan':task,'research_session':session,'coordinator':coordinator,
            'llm_budget':budget,'candidate_entries':[(card,'rag') for card in available_cards],
            'retrieval_state':SimpleNamespace(),'round_index':0}
        result=LangGraphAgentRunner(engine)._review_node(state)
        assert len(result['planned_assignments'])==expected_queries
        assert budget.calls['total']==used
        attempted=[item for item in session.plan.items if item.kind=='supplement' and item.attempted_inputs]
        assert len(attempted)==expected_queries
        if expected_queries:
            assert result['planned_assignments'][0].filters=={'companies':['B公司']}
            assert result['review_report'].coverage.stop_reason=='needs_supplement'
        else:
            assert result['review_report'].coverage.stop_reason=='llm_budget_insufficient'


def test_unverified_report_preserves_check_results_and_safe_next_action(tmp_path, monkeypatch):
    from aika.research_runtime import ReportNotVerified
    from tests.support.resume import setup
    monkeypatch.setenv('QA_RESEARCH_RESUME_ENABLED','true')
    with offline_scope(tmp_path):
        store,cid,engine,research=setup(tmp_path/'sessions')
        error=ReportNotVerified('rejected',verification={'status':'fail','checks':{'company_coverage':{'missing':['B公司']}}})
        research.fail(error)
        turn=store.task(cid,'research')
        assert turn['status']=='blocked'
        assert turn['result']['verification']==error.verification
        assert '报告未通过核验' in turn['error']
        assert not turn['research']['can_resume']
        assert '另建任务' in turn['research']['safe_next_action']
        assert not turn.get('answer')


@pytest.mark.parametrize('limit,accept_b',[(3,True),(2,True),(3,False)])
def test_generic_comparison_keeps_available_accepted_companies_within_limit(tmp_path, monkeypatch, limit, accept_b):
    from aika.agents.centralized import EvidenceCandidate
    from aika.professional_qa import EvidenceCard
    from aika.question_planner import QuestionPlan
    from aika.agents import centralized
    with offline_scope(tmp_path):
        plan=QuestionPlan(question='比较三家公司',answer_type='company_compare',companies=['A公司','B公司','C公司'],needs_comparison=True)
        candidates=[EvidenceCandidate(key,EvidenceCard(citation_id='',kind='rag',title=key,source='fixture',
            company=company,evidence=company+'的原文业务',score=score),'rag')
            for key,company,score in [('a1','A公司',5),('a2','A公司',4),('b','B公司',3),('c','C公司',2)]]
        engine=QAEngine(data_version="offline-fixture-v1", rag_index=object(),llm_client=object(),evidence_top_n=limit)
        coordinator=CentralizedCoordinator(engine,llm_budget=CentralLLMBudget(engine.llm_client,max_calls=12),llm_options={})
        coordinator._safe_json=lambda **kwargs:{'cards':[{'candidate_ids':['a1']},{'candidate_ids':['a2']}]}
        monkeypatch.setattr(centralized,'comparison_requirements',lambda _:[])
        monkeypatch.setattr(centralized,'rd_requirements',lambda _:[])
        accepted=[c.candidate_id for c in candidates if accept_b or c.candidate_id!='b']
        _,selected,_,_=coordinator.summarize(question=plan.question,plan=plan,candidates=candidates,accepted_ids=accepted)
        assert len(selected)<=limit
        represented={card.company for card in selected}
        if limit==3 and accept_b:assert represented==set(plan.companies)
        if not accept_b:assert 'B公司' not in represented
        originals={c.candidate_id:c.card.evidence for c in candidates}
        assert all(card.evidence==originals[card.candidate_ids[0]] for card in selected)


def test_generation_context_projects_duplicate_text_but_keeps_provenance_and_source_checks(tmp_path):
    from aika.research_runtime import DurableArtifacts,TaskResearchRuntime
    from aika.research_context import ContextBudget
    from aika.research_checkpoint import ResearchUpdates
    from aika.conversation_store import ConversationConflictError
    from tests.support.workspace import query_store,current
    from scripts.verify_p12_integration import tree_hashes
    with offline_scope(tmp_path):
        store,cid,state=query_store(tmp_path/'sessions')
        artifacts=DurableArtifacts()
        selected=artifacts.add('a','evidence','review',{'kind':'rag','source':'fixture','evidence':'已选原文','version':'v1'})
        unselected=artifacts.add('a','evidence','review',{'kind':'rag','source':'fixture','evidence':'冲突来源的正文',
            'semantic_ref_id':'knowledge:'+'a'*32+':1:0'})
        gap=artifacts.add('a','gap','review',{'reason':'存在未解决冲突'},[unselected])
        old_gap=artifacts.add('a','gap','review',{'reason':'已被替代的旧缺口'})
        uid=artifacts.manifest[selected].evidence_uid
        note=artifacts.add('a','note','summarize',{'statement':'已选原文 [E1]','evidence_refs':[uid],
            'source_scope':[{'evidence_uid':uid,'published_at':'2026-03-31'}],
            'unresolved':['风险仍缺证据'],'status':'verified','validation':{'kept':True}},[selected,gap])
        for payload in artifacts.objects.values():
            store.save_research_object(cid,'task',attempt_id=state.attempt_id,value=payload)
        store.merge_research_transition(cid,'task',attempt_id=state.attempt_id,updates=ResearchUpdates(
            manifest_additions=artifacts.manifest,evidence_uids=[artifacts.manifest[k].evidence_uid for k in [selected,unselected]]))
        state=current(store,cid)
        runtime=TaskResearchRuntime(store,cid,'task',state.attempt_id,budget=ContextBudget(65536,4096,1024,4096),source_status=lambda _:'valid')
        runtime.session=SimpleNamespace();runtime.scope.set(('generate_answer',('a',)))
        runtime.selected_uids={uid};runtime.inline_uids.set(frozenset({uid}))
        before=tree_hashes(store.directory);context=runtime.context();by_id={o['artifact_id']:o['content'] for o in context['artifacts']}
        assert old_gap not in by_id and gap in by_id
        assert 'statement' not in by_id[note] and by_id[note]['unresolved']==['风险仍缺证据']
        assert by_id[note]['validation']=={'kept':True}
        assert by_id[selected]['version']=='v1' and 'evidence' not in by_id[selected]
        assert by_id[unselected]['passage_location']=='unselected_provenance_only_not_for_answer_claims'
        assert 'evidence' not in by_id[unselected]
        assert by_id[selected]['provenance'].get('original_object')
        assert tree_hashes(store.directory)==before
        runtime.source_status=lambda _:'deleted'
        with pytest.raises((ConversationConflictError, ValueError),match='source_deleted|source_unavailable'):
            runtime.context()


def test_packing_reuses_only_identical_inline_metadata_and_preserves_json(tmp_path):
    import json
    from aika.research_runtime import DurableArtifacts, TaskResearchRuntime, SourceUnavailable
    from aika.research_context import ContextBudget
    from aika.research_checkpoint import ResearchUpdates
    from tests.support.workspace import query_store, current
    with offline_scope(tmp_path):
        store, cid, state = query_store(tmp_path/'sessions')
        artifacts = DurableArtifacts()
        original = {'kind': 'rag', 'source': '原文来源'*120, 'evidence': '原文'*200,
                    'version': 'original-v1', 'published_at': '2026-03-31',
                    'semantic_ref_id': 'knowledge:'+'a'*32+':1:0'}
        key = artifacts.add('a', 'evidence', 'review', original)
        for payload in artifacts.objects.values():
            store.save_research_object(cid, 'task', attempt_id=state.attempt_id, value=payload)
        store.merge_research_transition(cid, 'task', attempt_id=state.attempt_id,
            updates=ResearchUpdates(manifest_additions=artifacts.manifest,
                evidence_uids=[artifacts.manifest[key].evidence_uid]))
        state = current(store, cid)
        runtime = TaskResearchRuntime(store, cid, 'task', state.attempt_id,
            budget=ContextBudget(65536, 4096, 1024, 4096), source_status=lambda _: 'valid')
        runtime.session = SimpleNamespace()
        runtime.scope.set(('generate_answer', ('a',)))
        payload = {'evidence_cards': [original], 'question': '核对原文'}
        kwargs = {'messages': [{'role': 'user', 'content': '请求：'+json.dumps(payload, ensure_ascii=False, indent=2)}]}
        packed = runtime.prepare_call(kwargs)
        actual = json.loads(packed['messages'][-1]['content'].removeprefix('请求：'))
        assert actual['evidence_cards'] == payload['evidence_cards']
        evidence = actual['research_context']['artifacts'][0]['content']
        assert 'source' not in evidence and 'version' not in evidence
        assert {'source', 'version', 'published_at'} <= set(evidence['fields_supplied_in_current_request'])
        assert evidence['provenance']['original_object']
        assert store.read_research_artifact(cid, 'task', key, source_status=lambda _: 'valid')['version'] == 'original-v1'
        assert kwargs['messages'][-1]['content'].endswith(json.dumps(payload, ensure_ascii=False, indent=2))
        runtime.source_status = lambda _: 'unavailable'
        with pytest.raises(SourceUnavailable, match='source_unavailable|source_deleted'):
            runtime.prepare_call(kwargs)
