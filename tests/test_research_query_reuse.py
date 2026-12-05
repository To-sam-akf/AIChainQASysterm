"""P6 query receipts and complete draft reuse, isolated local state only."""
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest

from aika.agent_tools import AgentToolCall
from aika.agents.centralized import AgentAssignment, AgentResult
from aika.question_planner import heuristic_plan_question
from aika.research_context import ContextBudget
from aika.research_operations import OperationBlocked
from aika.research_results import decode_result, encode_result
from aika.research_runtime import TaskResearchRuntime
from tests.test_research_workspace import current, make_store, plan_patch, stage
from tests.test_centralized_multi_agent import SingleRagIndex


def setup_query(tmp_path):
    store, cid, state = make_store(tmp_path)
    plan = plan_patch(state)
    plan["items"].append({"id": "report", "kind": "comparison", "goal": "报告", "company": None, "dimension": None,
                          "completion_criteria": [{"id": "verified", "description": "核验"}]})
    plan["change_log"][0]["item_ids"].append("report")
    stage(store, cid, state, "plan", "dispatch", plan=plan)
    stage(store, cid, current(store, cid), "dispatch", "query_wave")
    state = current(store, cid)
    runtime = TaskResearchRuntime(store, cid, "task", state.attempt_id,
                                 budget=ContextBudget(32768, 4096, 1024, 2048))
    return runtime


def reopen(runtime):
    runtime.store.interrupt_task(runtime.cid, runtime.tid, "测试中断")
    state = runtime.state()
    runtime.store.resume_research_state(runtime.cid, runtime.tid,
        request_id="resume-" + str(state.revision), expected_checkpoint_id=state.checkpoint_id,
        expected_revision=state.revision)
    return TaskResearchRuntime(runtime.store, runtime.cid, runtime.tid,
        runtime.state().attempt_id, budget=runtime.budget)


def test_query_receipt_reuses_typed_output_across_attempts(tmp_path):
    runtime = setup_query(tmp_path)
    plan = heuristic_plan_question("A公司业务")
    assignment = AgentAssignment("r0-rag", "rag", "A公司业务", plan_item_ids=["a"])
    hit = SingleRagIndex().search("", top_k=1, filters={})[0]
    result = AgentResult(assignment, "completed", [hit], [AgentToolCall("search_rag", {})])
    runtime.operations.begin_round(0)
    op = runtime.prepare_query(assignment, plan)
    runtime.complete_query(op, assignment, result)
    before = runtime.state()
    restored = reopen(runtime)
    restored.operations.begin_round(0)
    cached = restored.prepare_query(assignment, plan)
    assert cached.operation_id == op.operation_id and cached.status == "succeeded"
    assert restored.saved_query(cached) == result
    assert type(restored.saved_query(cached).output[0]) is type(hit)
    assert len(restored.state().assignment_receipts) == 1
    assert restored.state().budget.retrieval_rounds_started == 1
    assert restored.state().budget.calls_reserved == before.budget.calls_reserved == 0


def test_empty_result_is_success_and_network_failure_has_one_retry(tmp_path):
    runtime = setup_query(tmp_path)
    plan = heuristic_plan_question("A公司业务")
    assignment = AgentAssignment("r0-rag", "rag", "A公司业务", plan_item_ids=["a"])
    op = runtime.prepare_query(assignment, plan)
    runtime.complete_query(op, assignment, AgentResult(assignment, "completed", []))
    receipt = runtime.state().assignment_receipts[op.operation_id]
    assert receipt.result_kind == "no_results" and receipt.reason_code is None
    assert runtime.prepare_query(assignment, plan).operation_id == op.operation_id
    failed_assignment = replace(assignment, assignment_id="r0-rag-b", query="另一个查询")
    first = runtime.prepare_query(failed_assignment, plan)
    runtime.complete_query(first, failed_assignment, AgentResult(failed_assignment, "error", error="network"))
    second = runtime.prepare_query(failed_assignment, plan)
    assert first.operation_key == second.operation_key and second.retry_index == 1
    runtime.complete_query(second, failed_assignment, AgentResult(failed_assignment, "error", error="network"))
    with pytest.raises(OperationBlocked):
        runtime.prepare_query(failed_assignment, plan)
    assert runtime.state().budget.retries_started == 1


def test_completed_generation_reused_and_partial_generation_replaced(tmp_path):
    runtime = setup_query(tmp_path)
    graph_state = {"question": "A公司业务", "plan": heuristic_plan_question("A公司业务"), "evidence_cards": []}
    assert runtime.prepare_generation(graph_state) is None
    old = runtime.active_generation
    runtime = reopen(runtime)
    assert runtime.prepare_generation(graph_state) is None
    assert runtime.active_generation.operation_id != old.operation_id
    payload = {"answer": "完整草稿", "reasoning_content": "", "generation_diagnostics": [],
               "refused_metric": False, "answer_call": AgentToolCall("generate_answer", {}).to_dict(),
               "generation_id": runtime.active_generation.operation_id}
    runtime.operations.succeed(runtime.active_generation, payload)
    restored = reopen(runtime)
    cached = restored.prepare_generation(graph_state)
    assert cached["answer"] == "完整草稿" and isinstance(cached["answer_call"], AgentToolCall)
    assert cached["generation_id"] == payload["generation_id"]
    assert restored.state().budget.calls_reserved == 0


def test_query_result_codec_rejects_dynamic_types():
    with pytest.raises(ValueError, match="Unknown"):
        decode_result({"dto": "arbitrary.module", "fields": {}})
    result = AgentResult(AgentAssignment("id", "graph", "q"), "completed", {"records": []})
    assert decode_result(encode_result(result)) == result


def coordinator_for(runtime):
    from aika.agents.centralized import CentralizedCoordinator, CentralLLMBudget
    from types import SimpleNamespace
    return CentralizedCoordinator(SimpleNamespace(), llm_options={},
        llm_budget=CentralLLMBudget(None, max_calls=8, research_runtime=runtime))


def test_each_query_commits_before_other_workers_finish_and_replay_skips_read(tmp_path):
    runtime = setup_query(tmp_path)
    coordinator = coordinator_for(runtime)
    entered, released = threading.Event(), threading.Event()
    a = AgentAssignment("r0-rag", "rag", "A", plan_item_ids=["a"])
    b = replace(a, assignment_id="r0-research", agent_type="research", query="B")
    plan = heuristic_plan_question("A公司业务")
    calls = []
    def query(assignment, *_):
        calls.append(assignment.assignment_id)
        if assignment == b:
            entered.set()
            assert released.wait(3)
        return AgentResult(assignment, "completed", [])
    coordinator._run_assignment = query
    with ThreadPoolExecutor(max_workers=1) as pool:
        result = pool.submit(coordinator.execute_wave, [a, b], plan=plan)
        try:
            assert entered.wait(2)
            deadline = time.monotonic() + 2
            while not runtime.state().assignment_receipts and time.monotonic() < deadline:
                time.sleep(.01)
            receipts = runtime.state().assignment_receipts
            assert [r.assignment_id for r in receipts.values()] == [a.assignment_id]
        finally:
            released.set()
        assert len(result.result(timeout=3)) == 2
    replay = coordinator_for(reopen(runtime))
    replay._run_assignment = lambda *_: pytest.fail("successful query was read again")
    assert replay.execute_wave([a], plan=plan)[0].status == "completed"
    assert calls == [a.assignment_id, b.assignment_id]


def test_timed_out_query_late_result_cannot_commit(tmp_path):
    runtime = setup_query(tmp_path)
    coordinator = coordinator_for(runtime)
    coordinator.timeout_seconds = .05
    released, finished = threading.Event(), threading.Event()
    assignment = AgentAssignment("r0-rag", "rag", "A", plan_item_ids=["a"])
    def query(assignment, *_):
        try:
            released.wait(2)
            return AgentResult(assignment, "completed", [])
        finally:
            finished.set()
    coordinator._run_assignment = query
    result = coordinator.execute_wave([assignment], plan=heuristic_plan_question("A公司业务"))
    assert result[0].timed_out
    before = runtime.state()
    assert next(iter(before.assignment_receipts.values())).status == "failed"
    released.set()
    assert finished.wait(2)
    deadline = time.monotonic() + 2
    while coordinator._active_workers and time.monotonic() < deadline:
        time.sleep(.01)
    assert runtime.state() == before
