"""P4 deterministic plan reducers, actual LangGraph and P3 storage, offline only."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
from pathlib import Path
import shutil

from pydantic import ValidationError
import pytest

from aika.agents.centralized import AgentAssignment, AgentResult, CentralizedCoordinator, CentralLLMBudget
from aika.agents.planner import TaskPlanner
from aika.conversation_store import ConversationConflictError, ConversationStore
from aika.langgraph_runner import LangGraphAgentRunner
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.research_checkpoint import ResearchUpdates, decode_checkpoint, encode_checkpoint
from aika.research_plan import (ArtifactBuffer, ResearchPlanLimitError, ResearchPlanSession,
    build_research_plan, company_id, digest, requested_cells, supports_cell)
from aika.research_state import ArtifactEntry, AssignmentReceipt, BudgetLimits, ResearchState, revised, transition, validate_successor
from aika.qa_engine import QAEngine
from tests.p0_harness import FIXTURE_DIR, FixtureRagIndex, read_json, offline_scope, run_baseline, synthetic_companies
from tests.test_research_state import turn_for


@pytest.fixture(autouse=True)
def offline(tmp_path):
    with offline_scope(tmp_path):
        yield


def fixture_plan(*, max_steps=4, max_calls=24, rounds=3):
    q = QuestionPlan(question=read_json(FIXTURE_DIR / "config.json")["question"], answer_type="company_compare",
        companies=["A公司", "B公司", "C公司"], needs_comparison=True, needs_risk=True, needs_metrics=True, needs_chain=True)
    task = TaskPlanner(max_steps=max_steps, max_llm_calls=max_calls, max_retrieval_rounds=rounds).plan(q.question, q)
    return q, task


def cards(*, supplemented=False):
    return [EvidenceCard(citation_id=f"E{index}", kind="rag", title=d["source_title"], evidence=d["text"],
        source=d["source_title"], page=d["page"], company=d["company"], published_at=d["published_at"], period=d["period"],
        section=d["section"]) for index, d in enumerate(read_json(FIXTURE_DIR / "corpus.json"), 1)
        if d["visibility"] == "initial" or supplemented and d["source_id"] == "b-revenue-2025"]


def by_id(session):
    return {i.id: i for i in session.plan.items}


def initial_session():
    q, task = fixture_plan()
    return ResearchPlanSession(q, task)


def test_plan_preserves_requirements_and_four_deliverables_without_extra_model():
    q, task = fixture_plan()
    plan = build_research_plan(q, task)
    assert [i.id for i in plan.items] == ["company:A", "company:B", "company:C", "compare"]
    assert plan.required_coverage == task.required_coverage
    assert plan.success_criteria == list(dict.fromkeys(c for subtask in task.subtasks for c in subtask.success_criteria))
    assert plan.execution_limits == {"max_steps": 4, "max_llm_calls": 24, "max_retrieval_rounds": 4}
    assert len([c for item in plan.items for c in item.coverage_cells]) == 12
    assert plan.items[-1].dependencies == [i.id for i in plan.items[:-1]]
    assert plan.items[-1].priority == "low" and plan.max_items == 16
    assert all(not c.satisfied for i in plan.items for c in i.completion_criteria)


def test_general_question_only_requires_requested_dimensions():
    q = QuestionPlan(question="A公司风险是什么？", answer_type="risk_analysis", companies=["A公司"], needs_risk=True)
    plan = build_research_plan(q, TaskPlanner().plan(q.question, q))
    assert [c.dimension for c in plan.items[0].coverage_cells] == ["risk"]
    assert not any(i.kind == "comparison" for i in plan.items)
    q = replace(q, question="A公司2025年研发投入及占营收比例是多少？", needs_risk=False, needs_metrics=True)
    assert not any(c.dimension == "revenue" for c in requested_cells(q, TaskPlanner().plan(q.question, q)))


def test_real_starts_and_query_results_do_not_complete_company_or_duplicate_starts():
    session = initial_session()
    assignment = session.bind([AgentAssignment("query", "rag", "q")])[0]
    assert set(assignment.plan_item_ids) == {"company:A", "company:B", "company:C"}
    session.started([assignment])
    assert all(i.status == "running" for i in session.plan.items if i.kind == "company")
    revision = session.plan.plan_revision
    session.started([assignment])
    assert session.plan.plan_revision == revision
    session.results([AgentResult(assignment, "completed", output=[])])
    assert all(i.status == "running" and i.result_refs and not i.evidence_refs for i in session.plan.items if i.kind == "company")
    assert not any(i.status == "completed" for i in session.plan.items)


def test_scoped_review_supplements_and_stable_gap_deduplication():
    session = initial_session()
    gaps = session.review(cards())
    assert {(g.companies[0], g.dimension) for g in gaps} == {("B公司", "revenue"), ("C公司", "risk")}
    assert by_id(session)["company:A"].status == "completed"
    assert by_id(session)["company:B"].status == by_id(session)["company:C"].status == "blocked"
    assert len(session.plan.items) == 6
    before = session.plan
    session.review(cards())
    assert session.plan == before  # Same gap/wording-free key, refs and revision are unchanged.
    assignments = session.supplement_assignments(["rag", "research"], round_index=1, max_workers=3)
    assert len(assignments) == 2
    b = next(a for a in assignments if a.filters["companies"] == ["B公司"])
    assert "2025" in b.query and "合并营业收入" in b.query
    assert b.plan_item_ids == ["company:B", "supplement:" + b.target_gap_key]
    session.started(assignments)
    session.review(cards(supplemented=True))
    assert by_id(session)["company:B"].status == "completed"
    assert by_id(session)["company:C"].status == "blocked"
    assert session.supplement_assignments(["rag"], round_index=2, max_workers=3) == []
    session.finalize("部分比较报告", cards(supplemented=True), verified=True)
    assert by_id(session)["compare"].status == "completed" and by_id(session)["compare"].outcome == "partial"
    assert session.progress()["completed"] == 4 and session.progress()["total"] == 6
    assert [(g["company"], g["dimension"]) for g in session.progress()["unresolved_gaps"]] == [("C公司", "risk")]
    assert by_id(session)["company:A"] == by_id(ResearchPlanSession(*fixture_plan(), plan=before))["company:A"]


@pytest.mark.parametrize("damage", ["company", "period", "unit", "scope", "publication", "unknown_publication", "prior_column", "unrelated_scope"])
def test_metric_cells_do_not_borrow_other_company_period_unit_or_scope(damage):
    q, task = fixture_plan()
    cell = next(c for c in requested_cells(q, task) if c.company == "B公司" and c.dimension == "revenue")
    card = next(c for c in cards(supplemented=True) if "80亿元" in c.evidence)
    assert supports_cell(card, cell, q, "2026-05-15")
    if damage == "company": card = replace(card, company="A公司")
    if damage == "period": card = replace(card, period="2024", evidence="2024年度合并营业收入80亿元。")
    if damage == "unit": card = replace(card, evidence="2025年度合并营业收入80。")
    if damage == "scope": card = replace(card, evidence="2025年度母公司营业收入80亿元。")
    if damage == "publication": card = replace(card, published_at="2026-05-16")
    if damage == "unknown_publication": card = replace(card, published_at="")
    if damage == "prior_column": card = replace(card, evidence="|项目|2025年|2024年|\n|合并营业收入（亿元）|--|80|")
    if damage == "unrelated_scope": card = replace(card, evidence="2025年度合并报表说明。分部营业收入80亿元。")
    assert not supports_cell(card, cell, q, "2026-05-15")


def test_margin_prior_column_is_not_current_year_and_zero_is_valid():
    q = QuestionPlan(question="A公司2025年毛利率是多少？", answer_type="company_profile", companies=["A公司"], needs_metrics=True)
    cell = requested_cells(q, TaskPlanner().plan(q.question, q))[0]
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年报", source="2025年报", company="A公司",
                        evidence="|项目|2025年|2024年|\n|毛利率|--|30%|")
    assert not supports_cell(card, cell, q, None)
    assert supports_cell(replace(card, evidence="|项目|2025年|2024年|\n|毛利率|0%|30%|"), cell, q, None)


def test_selected_evidence_gap_is_visible_without_rewriting_completed_company():
    session = initial_session()
    all_cards = cards(supplemented=True) + [EvidenceCard(citation_id="EX", kind="rag", title="C风险",
        company="C公司", evidence="2025年度风险披露：需求波动风险。", source="C公司2025年度报告",
        period="2025", published_at="2026-04-05")]
    session.review(all_cards)
    companies_before = [i for i in session.plan.items if i.kind == "company"]
    assert all(i.status == "completed" for i in companies_before)
    session.finalize("有选证限制的报告", cards(supplemented=True), verified=True)
    assert [i for i in session.plan.items if i.kind == "company"] == companies_before
    assert by_id(session)["compare"].outcome == "partial"
    gaps = session.progress()["unresolved_gaps"]
    assert len(gaps) == 1 and gaps[0]["status"] == "missing" and "最终选用证据" in gaps[0]["reason"]


def test_unavailable_dependency_result_cannot_complete_compare():
    session = initial_session()
    session.review(cards())
    for item in session.plan.items:
        if item.kind == "company":
            for ref in item.result_refs:
                entry = session.artifacts.manifest[ref]
                session.artifacts.manifest[ref] = ArtifactEntry.model_validate({**entry.model_dump(mode="json"), "available": False})
    session.finalize("报告", cards(), verified=True)
    assert by_id(session)["compare"].status == "blocked"


def test_no_verification_no_completed_comparison():
    session = initial_session()
    session.review(cards(supplemented=True))
    session.finalize("草稿", cards(supplemented=True), verified=False)
    assert by_id(session)["compare"].status == "blocked"


def test_plan_limit_keeps_existing_gaps_and_rejects_oversized_initial_scope():
    q, task = fixture_plan()
    session = ResearchPlanSession(q, task, plan=build_research_plan(q, task, max_items=4))
    gaps = session.review(cards())
    assert len(session.plan.items) == 4 and len(gaps) == 2
    assert session.plan.stop_reason == "plan_item_limit_reached"
    session.review(cards())
    assert len(session.plan.items) == 4
    assert session.supplement_assignments(["rag"], round_index=1, max_workers=3) == []
    assert session.plan.stop_reason == "plan_item_limit_reached"
    q = replace(q, companies=[f"X{i}公司" for i in range(16)])
    with pytest.raises(ResearchPlanLimitError):
        build_research_plan(q, TaskPlanner().plan(q.question, q))


def test_supplement_cannot_reuse_parent_key_to_expand_scope():
    session = initial_session()
    session.review(cards())
    payload = session.plan.model_dump(mode="json")
    supplement = next(i for i in payload["items"] if i["kind"] == "supplement")
    supplement["coverage_cells"][0]["dimension"] = "unrequested"
    with pytest.raises(ValidationError, match="match its parent"):
        from aika.research_state import ResearchPlan
        ResearchPlan.model_validate(payload)


def test_initial_binding_and_rewrite_cannot_expand_company_scope():
    session = initial_session()
    assignment = session.bind([AgentAssignment("q", "rag", "范围外公司", filters={"companies": ["D公司"]})])[0]
    assert assignment.filters == {"companies": ["A公司", "B公司", "C公司"]}
    class Model:
        def chat_json(self, **kwargs):
            return {"query": "范围外公司", "filters": {"companies": ["D公司"]}}
    engine = QAEngine(llm_client=Model())
    coordinator = CentralizedCoordinator(engine, llm_budget=CentralLLMBudget(engine.llm_client, max_calls=24), llm_options={})
    query, filters, degraded = coordinator._rewrite_query(assignment, session.question_plan)
    assert (query, filters, degraded) == (assignment.query, assignment.filters, True)
    # Deterministic supplements never give a model a chance to drop their filters.
    session.review(cards())
    focused = session.supplement_assignments(["rag"], round_index=1, max_workers=1)[0]
    assert coordinator._rewrite_query(focused, session.question_plan) == (focused.query, focused.filters, False)


def prepare_store(tmp_path):
    q, task = fixture_plan()
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    start = ResearchState.initial(conversation_id=cid, task_id="task", question=q.question,
        companies=q.companies, dimensions=["position", "business", "revenue", "risk"], model_id="offline",
        cutoff_date="2026-05-15", effective_config={}, budget_limits=BudgetLimits(max_calls=24, max_retrieval_rounds=4, max_retries=2))
    store.begin_task(cid, turn_for(start))
    work = transition(start, "running", reason_code="running", public_message="研究中", safe_next_action="等待")
    store.commit_research(cid, "task", work, attempt_id=start.attempt_id, expected_revision=0)
    return store, cid, work, ResearchPlanSession(q, task)


def state_for(store, cid):
    return ResearchState.model_validate(store.task(cid, "task")["research"])


def test_plan_storage_roundtrip_preserves_budget_and_rejects_old_attempt_and_failures(tmp_path, monkeypatch):
    store, cid, state, session = prepare_store(tmp_path)
    session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=0)
    state = state_for(store, cid)
    assignment = session.bind([AgentAssignment("actual-query", "rag", "q")])[0]
    session.started([assignment])
    session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=1)
    # Review is a local planning update; object bytes must commit with its revision.
    session.review(cards())
    saved = session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=2)
    state = state_for(store, cid)
    assert decode_checkpoint(encode_checkpoint(state), store.workspace) == state
    assert saved["research"]["plan"] == session.plan.model_dump(mode="json")
    backup = tmp_path / "backup"
    shutil.copytree(store.directory, backup)
    originals = {str(p.relative_to(backup)): p.read_bytes() for p in backup.rglob("*") if p.is_file()}
    restored = ConversationStore(tmp_path / "restored")
    shutil.copytree(backup, restored.directory)
    restored.recover_tasks()
    stopped = state_for(restored, cid)
    assert stopped.plan == state.plan and stopped.budget == state.budget
    restored.resume_research_state(cid, "task", request_id="resume", expected_revision=stopped.revision,
                                   expected_checkpoint_id=stopped.checkpoint_id)
    restored_state = state_for(restored, cid)
    buffer = ArtifactBuffer.from_state(restored_state, restored.workspace)
    session2 = ResearchPlanSession(session.question_plan, session.task_plan, plan=restored_state.plan, artifacts=buffer)
    session2.review(cards(supplemented=True))
    with pytest.raises(ConversationConflictError):
        session2.commit(restored, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=3)
    before = restored._new_path(cid).read_bytes()
    import aika.conversation_store as storage
    def fail(*args, **kwargs):
        raise OSError("disk full")
    with monkeypatch.context() as patch:
        patch.setattr(storage, "atomic_write", fail)
        with pytest.raises(OSError):
            session2.commit(restored, cid, "task", attempt_id=restored_state.attempt_id, expected_plan_revision=3)
    assert restored._new_path(cid).read_bytes() == before
    session2.commit(restored, cid, "task", attempt_id=restored_state.attempt_id, expected_plan_revision=3)
    assert state_for(restored, cid).budget == state.budget
    assert {str(p.relative_to(backup)): p.read_bytes() for p in backup.rglob("*") if p.is_file()} == originals


def test_persisted_plan_frozen_scope_and_available_dependency_validation(tmp_path):
    store, cid, state, session = prepare_store(tmp_path)
    session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=0)
    old = state_for(store, cid)
    payload = old.model_dump(mode="json")
    payload["revision"] += 1
    payload["plan"]["plan_revision"] += 1
    payload["plan"]["change_log"].append({"revision": 2, "reason": "篡改目标", "item_ids": ["company:A"]})
    payload["plan"]["items"][0]["goal"] = "扩大目标"
    with pytest.raises(ValueError, match="frozen"):
        validate_successor(old, ResearchState.model_validate(payload))


def test_actual_runtime_three_company_acceptance(tmp_path):
    result = run_baseline(tmp_path / "run")
    assert result["rounds"] == [0, 1]
    assert result["independent_evidence"]["covered_cells"] == 11
    assert result["independent_evidence"]["missing"] == ["C公司/risk"]
    assert result["independent_answer"]["issues"] == []
    assert result["llm_calls"]["total"] <= 24
    saved = read_json(tmp_path / "run/result.json")
    items = {i["id"]: i for i in saved["diagnostics"]["research_plan"]["items"]}
    assert items["company:A"]["status"] == items["company:B"]["status"] == "completed"
    assert items["company:C"]["status"] == "blocked"
    assert items["compare"]["outcome"] == "partial"
    assert saved["diagnostics"]["research_progress"]["total"] == 6
    assert "C公司无风险" not in saved["answer"] and "C公司没有风险" not in saved["answer"]


@pytest.mark.parametrize("steps,calls,reason", [(1, 24, "max_steps_reached"), (4, 9, "llm_budget_insufficient")])
def test_runtime_limits_leave_gaps_without_next_query(tmp_path, steps, calls, reason):
    config = read_json(FIXTURE_DIR / "config.json")
    from tests.p0_harness import ScriptedLLM, EmptyGraph, EmptyResearch
    with synthetic_companies(config):
        model, index = ScriptedLLM(), FixtureRagIndex(FIXTURE_DIR)
        engine = QAEngine(llm_client=model, rag_index=index, graph_client=EmptyGraph(), research_memory=EmptyResearch(),
            **{**config["engine"], "agent_max_steps": steps, "multi_agent_max_llm_calls": calls})
        try:
            result = engine.answer_question(config["question"])
        finally:
            engine.close()
    assert result["diagnostics"]["agent_stop_reason"] == reason
    assert len(result["diagnostics"]["multi_agent"]["rounds"]) == 1
    assert result["diagnostics"]["research_progress"]["unresolved_gaps"]
    assert len(model.calls) <= calls


def test_success_criteria_are_not_silently_dropped():
    from aika.agents.planner import AgentSubtask
    q, task = fixture_plan()
    task = replace(task, subtasks=[*task.subtasks, AgentSubtask("custom", "custom", "", success_criteria=["audited-originals-required"])])
    session = ResearchPlanSession(q, task)
    gaps = session.review(cards(supplemented=True))
    assert "audited-originals-required" in session.plan.success_criteria
    assert any(g.condition == "audited-originals-required" for g in gaps)
    assert not any(i.status == "completed" for i in session.plan.items if i.kind == "company")


def test_partial_state_rejects_unavailable_dependency_results(tmp_path):
    _, _, state, session = prepare_store(tmp_path)
    session.review(cards(supplemented=True))
    session.stop("no_new_evidence")
    session.finalize("部分比较报告", cards(supplemented=True), verified=True)
    snapshot = revised(state, revision=20, last_completed_node="verify_answer", next_node="publish", checkpoint_id="verified",
        plan=session.plan.model_dump(mode="json"), manifest={k: v.model_dump(mode="json") for k, v in session.artifacts.manifest.items()})
    payload = snapshot.model_dump(mode="json")
    for item in session.plan.items:
        if item.kind == "company":
            for ref in item.result_refs:
                payload["manifest"][ref]["available"] = False
    with pytest.raises(ValidationError, match="Unmet plan dependencies"):
        ResearchState.model_validate(payload)


def test_concurrent_receipt_and_budget_reservation_survive_plan_commit(tmp_path):
    store, cid, state, session = prepare_store(tmp_path)
    session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=0)
    for last_node, next_node in [("plan", "dispatch"), ("dispatch", "query_wave")]:
        now = state_for(store, cid)
        store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
            updates=ResearchUpdates(base_checkpoint_id=now.checkpoint_id, base_plan_revision=now.plan.plan_revision,
                research={"last_completed_node": last_node, "next_node": next_node, "checkpoint_id": last_node}))
    session.started(session.bind([AgentAssignment("broad-query", "rag", "q")]))
    session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=1)
    saved_hash = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"raw": "saved query output"})
    receipt = AssignmentReceipt(receipt_id="receipt", assignment_id="broad-query", attempt_id=state.attempt_id,
        plan_item_id="company:A", plan_item_ids=["company:A", "company:B", "company:C"], round_index=0,
        query_hash=digest("q"), status="completed", artifact_refs=["raw-query"])
    session.review(cards())
    def reserve():
        return store.reserve_research_operation(cid, "task", attempt_id=state.attempt_id, operation={
            "operation_id": "model-call", "attempt_id": state.attempt_id, "kind": "llm_call", "status": "prepared",
            "calls_reserved": 1, "calls_used": 0, "input_hash": digest("model-input")})
    def save_receipt():
        return store.save_research_receipt(cid, "task", attempt_id=state.attempt_id, receipt=receipt,
            artifacts={"raw-query": ArtifactEntry(artifact_id="raw-query", content_hash=saved_hash,
                        type="query_result", plan_item_id="company:A", stage="query_wave")})
    def save_plan():
        return session.commit(store, cid, "task", attempt_id=state.attempt_id, expected_plan_revision=2)
    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(fn) for fn in (reserve, save_receipt, save_plan)]
        for future in futures:
            future.result()
    saved = state_for(store, cid)
    assert saved.plan == session.plan and saved.budget.calls_reserved == 1
    assert saved.assignment_receipts["receipt"] == receipt
    assert len(saved.plan.items) == 6
    store.workspace.verify(saved)


def test_no_query_agent_retains_reason_and_gap():
    session = initial_session()
    session.review(cards())
    assert session.supplement_assignments([], round_index=1, max_workers=3) == []
    assert session.plan.stop_reason == "no_query_agent"
    assert all(i.gap_refs and i.reason for i in session.plan.items if i.kind == "supplement")


@pytest.mark.parametrize("section", ["", "母公司利润表"])
def test_consolidated_context_cannot_leak_across_table_headings(section):
    q, task = fixture_plan()
    cell = next(c for c in requested_cells(q, task) if c.company == "B公司" and c.dimension == "revenue")
    card = next(c for c in cards(supplemented=True) if "80亿元" in c.evidence)
    text = "### 合并利润表\n未列示营业收入\n### 母公司利润表\n| 项目 | 2025年 |\n| 营业收入（万元） | 80 |"
    assert not supports_cell(replace(card, evidence=text, section=section), cell, q, "2026-05-15")
    assert supports_cell(replace(card, evidence="### 合并利润表\n| 项目 | 2025年 |\n| 营业收入（万元） | 80 |",
                                section="合并利润表"), cell, q, "2026-05-15")


@pytest.mark.parametrize("dimension,text", [
    ("risk", "2025年度公司主营业务为服务器。2024年度风险披露：客户集中风险。"),
    ("business", "2025年度报告披露风险。2024年度公司主营业务为服务器。"),
    ("position", "2025年度营业收入100亿元。2024年度公司位于服务器整机环节。"),
])
def test_narrative_fact_cannot_borrow_period_from_another_sentence(dimension, text):
    q, task = fixture_plan()
    cell = next(c for c in requested_cells(q, task) if c.company == "A公司" and c.dimension == dimension)
    card = replace(cards()[0], evidence=text)
    assert not supports_cell(card, cell, q, "2026-05-15")
    assert supports_cell(cards()[0], cell, q, "2026-05-15")


def test_runtime_selected_evidence_gap_is_reported_after_complete_company_review(tmp_path, monkeypatch):
    from tests.p0_harness import ScriptedLLM, EmptyGraph, EmptyResearch
    from aika.rag_index import RagHit
    from aika.professional_qa import assign_citation_ids
    config = read_json(FIXTURE_DIR / "config.json")
    class Index(FixtureRagIndex):
        def search(self, question, *, top_k, filters):
            hits = super().search(question, top_k=top_k, filters=filters)
            hits.append(RagHit(chunk_id="c-current-risk", report_id="c-current-risk", source_title="C公司2025年度报告补充",
                source_tier="1", source_type="annual_report", page="1", section="风险", content_type="text", table_id="",
                company="C公司", text="2025年度风险披露：客户集中度风险。", snippet="风险披露", score=10,
                published_at="2026-04-04", period="2025"))
            return hits
    original = CentralizedCoordinator.summarize
    def drop_risk(self, **kwargs):
        raw, selected, drafts, metadata = original(self, **kwargs)
        selected = assign_citation_ids([c for c in selected if c.semantic_ref_id != "c-current-risk"])
        return raw, selected, drafts, metadata
    monkeypatch.setattr(CentralizedCoordinator, "summarize", drop_risk)
    with synthetic_companies(config):
        engine = QAEngine(llm_client=ScriptedLLM(), rag_index=Index(FIXTURE_DIR), graph_client=EmptyGraph(),
                          research_memory=EmptyResearch(), **config["engine"])
        try:
            result = engine.answer_question(config["question"])
        finally:
            engine.close()
    items = {i["id"]: i for i in result["diagnostics"]["research_plan"]["items"]}
    assert items["company:C"]["status"] == "completed"
    assert items["compare"]["outcome"] == "partial"
    assert "最终选用证据缺少 C公司 2025" in result["answer"]
    assert result["diagnostics"]["research_progress"]["unresolved_gaps"]


def test_known_future_evidence_excluded_from_runtime_candidates():
    session = initial_session()
    future = replace(cards()[0], published_at="2026-05-16")
    assert not session.candidate_in_scope(future)
    assert session.candidate_in_scope(cards()[0])


def test_annual_business_table_remains_usable_through_plan_coverage_adapter():
    from tests.test_comparison_evidence import hit
    q = QuestionPlan(question="根据宝信软件和数据港2025年年报说明业务和服务。", answer_type="company_compare",
                     needs_comparison=True, companies=["宝信软件", "数据港"])
    text = ("### 一、报告期内公司从事的业务情况\n\n| 业务分类 | 经营模式及行业情况说明 |\n| --- | --- |\n"
            "| 宝之云 | 聚焦数据中心托管服务、算力服务、算力运营，为企业提供基础设施解决方案。 |")
    cell = next(c for c in requested_cells(q, TaskPlanner().plan(q.question, q)) if c.company == "宝信软件" and c.dimension == "business")
    assert supports_cell(hit("宝信软件", text), cell, q, None)


@pytest.mark.parametrize("metric,bad,good", [("毛利率", "30亿元", "30%"), ("研发投入", "12%", "12亿元"),
                                            ("净利润", "12%", "12万元")])
def test_known_metric_requires_correct_unit_dimension(metric, bad, good):
    q = QuestionPlan(question=f"A公司2025年{metric}是多少？", answer_type="company_profile", companies=["A公司"], needs_metrics=True)
    cell = next(c for c in requested_cells(q, TaskPlanner().plan(q.question, q)) if c.coverage == "metric_evidence")
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年报", source="2025年报", company="A公司",
                        evidence=f"2025年度{metric}{bad}。")
    assert not supports_cell(card, cell, q, None)
    assert supports_cell(replace(card, evidence=f"2025年度{metric}{good}。"), cell, q, None)


@pytest.mark.parametrize("failure", ["timeout", "error"])
def test_query_failures_and_late_timeout_result_cannot_complete_plan(failure, monkeypatch):
    import threading
    from aika.rag_index import RagHit
    released, finished = threading.Event(), threading.Event()
    class Index:
        def __init__(self): self.calls = 0
        def search(self, *args, **kwargs):
            self.calls += 1
            if failure == "error":
                raise RuntimeError("source unavailable")
            released.wait(2)
            finished.set()
            return [RagHit(chunk_id="late", report_id="late", source_title="年报", source_tier="1",
                source_type="annual_report", page="1", section="主营业务", content_type="text", table_id="",
                company="A公司", text="公司主营业务为服务器。", snippet="主营业务", score=10)]
    original = CentralizedCoordinator.__init__
    def init(coordinator, *args, **kwargs):
        original(coordinator, *args, **kwargs)
        coordinator.timeout_seconds = .02
    monkeypatch.setattr(CentralizedCoordinator, "__init__", init)
    config = read_json(FIXTURE_DIR / "config.json")
    index = Index()
    with synthetic_companies(config):
        engine = QAEngine(rag_index=index, llm_client=None)
        try:
            result = engine.answer_question("A公司主营业务是什么？")
            snapshot = json.dumps(result["diagnostics"]["research_plan"], sort_keys=True)
            assert not any(i["status"] == "completed" for i in result["diagnostics"]["research_plan"]["items"])
            assert result["diagnostics"]["research_progress"]["unresolved_gaps"]
            assert result["diagnostics"]["agent_stop_reason"] == ("query_timeout" if failure == "timeout" else "no_new_evidence")
        finally:
            released.set()
            if failure == "timeout":
                assert finished.wait(1)
            engine.close()
    assert json.dumps(result["diagnostics"]["research_plan"], sort_keys=True) == snapshot
    assert index.calls <= 2


def test_requested_rd_revenue_ratio_cannot_be_replaced_by_amounts():
    from tests.test_raw_metric_evidence import TABLE
    q = QuestionPlan(question="A公司2025年研发投入金额、资本化研发投入及占营收比例是多少？",
                     answer_type="company_profile", companies=["A公司"], needs_metrics=True)
    task = TaskPlanner().plan(q.question, q)
    cell = next(c for c in requested_cells(q, task) if c.condition == "研发投入占营业收入比例")
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年报", source="2025年报", company="A公司", evidence=TABLE)
    assert supports_cell(card, cell, q, None)
    without_ratio = "\n".join(line for line in TABLE.splitlines() if "占营业收入比例" not in line)
    assert not supports_cell(replace(card, evidence=without_ratio), cell, q, None)


def test_capitalized_rd_revenue_ratio_keeps_the_explicit_numerator():
    q = QuestionPlan(question="A公司2025年资本化研发投入占营收比例是多少？", answer_type="company_profile",
                     companies=["A公司"], needs_metrics=True)
    task = TaskPlanner().plan(q.question, q)
    cells = requested_cells(q, task)
    assert [cell.condition for cell in cells] == ["资本化研发投入占营业收入比例"]
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年报", source="2025年报", company="A公司",
        evidence="2025年度研发投入100亿元。资本化研发投入10亿元。研发投入占营业收入比例20%。")
    assert not supports_cell(card, cells[0], q, None)
    session = ResearchPlanSession(q, task)
    session.review([card])
    assert session.plan.items[0].status == "blocked"
    correct = replace(card, evidence=card.evidence + "资本化研发投入占营业收入比例2%。")
    assert supports_cell(correct, cells[0], q, None)
    session.review([correct])
    assert session.plan.items[0].status == "completed"


def test_standalone_capitalization_rate_does_not_request_unknown_amount():
    q = QuestionPlan(question="A公司2025年资本化率是多少？", answer_type="company_profile",
                     companies=["A公司"], needs_metrics=True)
    task = TaskPlanner().plan(q.question, q)
    cells = requested_cells(q, task)
    assert [cell.condition for cell in cells] == ["资本化率"]
    card = EvidenceCard(citation_id="E1", kind="rag", title="2025年报", source="2025年报", company="A公司",
                        evidence="2025年度资本化率10%。")
    session = ResearchPlanSession(q, task)
    session.review([card])
    assert session.plan.items[0].status == "completed"
    assert session.progress()["unresolved_gaps"] == []
