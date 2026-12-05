"""P2 state contract and isolated conversation-store integration; no services."""
from concurrent.futures import ThreadPoolExecutor
import json
import shutil

from pydantic import ValidationError
import pytest

pytestmark = pytest.mark.usefixtures("enabled_research_resume")

from aika.conversation_store import ConversationConflictError, ConversationStore, InvalidConversationError
from aika.research_state import (
    BudgetLimits, ResearchState, StateConflict, config_fingerprint, freeze_effective_config,
    resumed, revised, transition, validate_successor,
)


import hashlib
from aika.research_workspace import encode_json

FIXTURE_OBJECT = {"fixture": "P2证据与成果"}
HASH = hashlib.sha256(encode_json(FIXTURE_OBJECT)).hexdigest()


@pytest.fixture
def anyio_backend():
    return "asyncio"


def initial(cid="conversation", tid="task"):
    return ResearchState.initial(
        conversation_id=cid, task_id=tid, question="比较A、B、C公司的业务与风险", model_id="offline-model",
        companies=["A公司", "B公司", "C公司"], dimensions=["business", "risk", "comparison"],
        cutoff_date=None, effective_config={"agent_runner": "langgraph", "multi_agent_max_llm_calls": 8,
                                           "max_retrieval_rounds": 4, "max_retries": 2,
                                           "api_key": "never-persist-this"},
        budget_limits=BudgetLimits(max_calls=8, max_retrieval_rounds=4, max_retries=2))


def running(state):
    """A committed A result, C gap, query receipt and non-refundable unknown call."""
    active = transition(state, "running", reason_code="running", public_message="研究进行中", safe_next_action="等待结果")
    payload = active.model_dump(mode="json")
    payload.update(checkpoint_id="after-review", last_completed_node="review", next_node="dispatch", round_index=1)
    def item(id, company, dimension, status, **extras):
        return {"id": id, "goal": f"研究{id}", "company": company, "dimension": dimension,
                "completion_criteria": [{"id": "source", "description": "有原文与引用", "satisfied": status == "completed"}],
                "status": status, **extras}
    payload["plan"] = {"plan_revision": 1,
        "items": [item("a", "A公司", "business", "completed", execution_count=1, evidence_refs=["ev-a"]),
                  item("c-risk", "C公司", "risk", "blocked", reason="指定时期无风险披露", gap_refs=["gap-c"]),
                  item("report", None, "comparison", "pending", dependencies=["a"])],
        "change_log": [{"revision": 1, "reason": "首轮计划及成果", "item_ids": ["a", "c-risk", "report"]}]}
    payload["manifest"] = {
        "ev-a": {"artifact_id": "ev-a", "content_hash": HASH, "type": "evidence", "plan_item_id": "a", "stage": "query_wave",
                 "source_dependencies": [{"source_id": "a-annual", "version": "1", "content_hash": HASH, "as_of_date": None}]},
        "gap-c": {"artifact_id": "gap-c", "content_hash": HASH, "type": "gap", "plan_item_id": "c-risk", "stage": "review"}}
    payload["assignment_receipts"] = {"receipt-a": {"receipt_id": "receipt-a", "assignment_id": "rag-a",
        "attempt_id": state.attempt_id, "plan_item_id": "a", "round_index": 0,
        "query_hash": HASH, "status": "completed", "artifact_refs": ["ev-a"]}}
    def op(id, kind, status, reserved=0, used=0):
        return {"operation_id": id, "attempt_id": state.attempt_id, "kind": kind, "status": status,
                "input_hash": HASH, "calls_reserved": reserved, "calls_used": used}
    payload["budget"].update(calls_reserved=2, calls_used=1, retrieval_rounds_started=1, retries_started=1,
                            operations=[op("call-1", "llm_call", "succeeded", 1, 1),
                                        op("call-2", "llm_call", "unknown", 1, 0),
                                        op("round-0", "retrieval_round", "succeeded"),
                                        op("retry-0", "retry", "succeeded")])
    return ResearchState.model_validate(payload)


def partial(state):
    payload = state.model_dump(mode="json")
    payload.update(revision=state.revision + 1, status="completed", outcome="partial", next_node=None,
                   last_completed_node="publish", checkpoint_id="published", report_artifact_id="report-final")
    payload["attempts"][-1].update(status="completed", ended_revision=payload["revision"])
    payload["manifest"]["report-final"] = {"artifact_id": "report-final", "content_hash": HASH,
        "type": "final_result", "plan_item_id": "report", "stage": "publish", "artifact_dependencies": ["ev-a", "gap-c"]}
    plan = payload["plan"]
    plan["plan_revision"] += 1
    plan["change_log"].append({"revision": plan["plan_revision"], "reason": "保存有缺口的报告", "item_ids": ["report"]})
    report = plan["items"][-1]
    report.update(status="completed", execution_count=1, result_refs=["report-final"])
    report["completion_criteria"][0]["satisfied"] = True
    return ResearchState.model_validate(payload)


def turn_for(state):
    return {"task_id": state.task_id, "request_id": "req", "request_signature": "signature",
            "question": state.original_question, "status": state.status, "events": [],
            "research": state.model_dump(mode="json")}


def seeded(tmp_path, *, next_node=None):
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    start = initial(cid)
    store.begin_task(cid, turn_for(start))
    work = running(start)
    # Seed an existing checkpoint, not an execution transition that skips graph nodes.
    if next_node == "review":
        work = revised(work, last_completed_node="graphrag_join", next_node="review")
    elif next_node == "publish":
        work = revised(work, last_completed_node="verify_answer", next_node="publish")
    assert store.workspace.put(cid, work.task_id, FIXTURE_OBJECT) == HASH
    conversation = store.get(cid)
    conversation["turns"] = [turn_for(work)]
    store._write(store._new_path(cid), conversation)
    return store, cid, work


def test_json_roundtrip_and_config_is_public_and_fingerprinted():
    state = running(initial())
    restored = ResearchState.model_validate_json(state.model_dump_json())
    assert restored == state and restored.cutoff_date is None
    assert restored.manifest["ev-a"].source_dependencies[0].as_of_date is None
    assert restored.workspace_id == restored.task_id
    assert restored.budget.remaining_calls == 6
    assert "never-persist-this" not in state.model_dump_json()
    assert "api_key" not in restored.effective_config
    assert restored.config_fingerprint == config_fingerprint(restored.effective_config)
    assert freeze_effective_config({"password": "hidden", "api_key": "hidden", "rag_top_k": 6}) == {"rag_top_k": 6}


@pytest.mark.parametrize("damage", [
    lambda p: p.update(status="mystery"),
    lambda p: p.update(revision="1"),
    lambda p: p.update(revision=True),
    lambda p: p.update(unexpected="no"),
    lambda p: p.update(next_node=None),
    lambda p: p.update(next_node="summarize", last_completed_node="dispatch"),
    lambda p: p.update(round_index=4),
    lambda p: p.update(cutoff_date="unknown"),
    lambda p: p.update(cutoff_date="2025-02-30"),
    lambda p: p["effective_config"].update(api_key="secret"),
    lambda p: p["effective_config"].update(data_version="https://user:password@host"),
    lambda p: p["effective_config"].update(temperature=float("nan")),
    lambda p: p.update(config_fingerprint="0" * 64),
    lambda p: p["budget"]["limits"].update(max_calls=99),
    lambda p: p["budget"].update(calls_reserved=0),
    lambda p: p["plan"]["items"][0].update(evidence_refs=["missing"]),
    lambda p: p["plan"]["items"][0]["completion_criteria"][0].update(satisfied=False),
    lambda p: p["plan"]["items"][1].update(reason="  "),
    lambda p: p["plan"]["items"][0].update(dependencies=["report"]),
    lambda p: p["plan"]["items"][0].update(dependencies=["missing"]),
    lambda p: p["manifest"]["ev-a"].update(artifact_dependencies=["ev-a"]),
    lambda p: p["assignment_receipts"]["receipt-a"].update(artifact_refs=[]),
    lambda p: p["assignment_receipts"]["receipt-a"].update(attempt_id="foreign"),
    lambda p: p["attempts"][-1].update(ended_revision=1),
])
def test_invalid_state_is_rejected(damage):
    payload = running(initial()).model_dump(mode="json")
    damage(payload)
    with pytest.raises((ValidationError, ValueError)):
        ResearchState.model_validate(payload)


def test_review_branch_is_explicit_and_completed_partial_is_distinct():
    state = running(initial())
    assert state.last_completed_node == "review" and state.next_node == "dispatch"
    assert revised(state, next_node="summarize").next_node == "summarize"
    done = partial(state)
    assert done.outcome == "partial" and done.status == "completed" and not done.can_resume
    assert done.plan.items[1].status == "blocked" and done.plan.items[1].gap_refs
    validate_successor(state, done)
    with pytest.raises(ValidationError):
        revised(done, report_artifact_id=None)
    with pytest.raises(ValidationError):
        revised(done, outcome="complete")
    with pytest.raises(StateConflict):
        resumed(done, request_id="must-not-run")


def test_explicit_resume_preserves_work_budget_and_failure_history():
    state = running(initial())
    error = {"attempt_id": state.attempt_id, "reason_code": "query_failed", "public_message": "查询失败", "stage": "dispatch"}
    from aika.research_state import FailureInfo
    stopped = transition(state, "failed", reason_code="query_failed", public_message="查询失败",
                         safe_next_action="检查来源", can_resume=True, error=FailureInfo(**error))
    again = resumed(stopped, request_id="resume-1")
    validate_successor(stopped, again, allow_resume=True)
    assert again.attempt_id != stopped.attempt_id
    for field in ("research_goal", "plan", "manifest", "assignment_receipts", "budget", "checkpoint_id", "next_node"):
        assert getattr(again, field) == getattr(stopped, field)
    assert again.budget.remaining_calls == 6 and again.budget.calls_reserved == 2
    assert again.attempts[0].error == again.last_error == stopped.last_error
    with pytest.raises(StateConflict):
        validate_successor(stopped, again)  # Ordinary commits cannot resume.
    with pytest.raises(ValidationError):
        transition(state, "failed", reason_code="failure", public_message="失败", safe_next_action="检查")
    reset = revised(again, revision=again.revision + 1,
                    budget={"limits": again.budget.limits.model_dump(mode="json")})
    with pytest.raises(StateConflict, match="budget cannot decrease"):
        validate_successor(again, reset)


def test_closed_attempt_reservation_cannot_be_settled_after_resume():
    state = running(initial())
    budget = state.budget.model_dump(mode="json")
    budget["operations"][1]["status"] = "prepared"
    state = revised(state, budget=budget)
    stopped = transition(state, "interrupted", reason_code="restart", public_message="进程中断",
                         safe_next_action="检查后继续", can_resume=True)
    again = resumed(stopped, request_id="resume-reserved")
    budget = again.budget.model_dump(mode="json")
    budget["operations"][1].update(status="succeeded", calls_used=1)
    budget["calls_used"] += 1
    candidate = revised(again, revision=again.revision + 1, budget=budget)
    with pytest.raises(StateConflict, match="Closed attempt|Settled/unknown"):
        validate_successor(again, candidate)


def test_event_and_result_fencing_resume_dedup_and_role_namespace(tmp_path):
    store, cid, state = seeded(tmp_path)
    event = {"type": "role_event", "role_id": "analyst", "step_id": "same-step",
             "stage": "query_wave", "assignment_id": "rag-a", "status": "running", "summary": "查询中"}
    saved = store.update_task(cid, state.task_id, event=event, attempt_id=state.attempt_id, expected_revision=state.revision)
    old_step = saved["events"][-1]["step_id"]
    old_revision = saved["research"]["revision"]
    with pytest.raises(ConversationConflictError):
        store.update_task(cid, state.task_id, answer="unguarded")
    with pytest.raises(ConversationConflictError):
        store.update_task(cid, state.task_id, answer="stale", attempt_id=state.attempt_id, expected_revision=old_revision - 1)
    store.interrupt_task(cid, state.task_id, "服务停止")
    # P2 state-only fixtures have no executable graph checkpoint for the service.
    assert not store.research_view(cid, state.task_id)["can_resume"]
    stopped = store.task(cid, state.task_id)["research"]
    kwargs = {"request_id": "resume-1", "expected_revision": stopped["revision"], "expected_checkpoint_id": stopped["checkpoint_id"]}
    with ThreadPoolExecutor(max_workers=2) as executor:
        attempts = list(executor.map(lambda _: store.resume_research_state(cid, state.task_id, **kwargs), range(2)))
    new_attempt = attempts[0]["research"]["attempt_id"]
    assert attempts[1]["research"]["attempt_id"] == new_attempt != state.attempt_id
    assert len(attempts[0]["research"]["attempts"]) == 2
    with pytest.raises(ConversationConflictError):
        store.resume_research_state(cid, state.task_id, **{**kwargs, "expected_revision": 0})
    with pytest.raises(ConversationConflictError):
        store.update_task(cid, state.task_id, event=event, attempt_id=state.attempt_id,
                          expected_revision=attempts[0]["research"]["revision"])
    after = store.update_task(cid, state.task_id, event={**event, "status": "running"}, attempt_id=new_attempt,
                              expected_revision=attempts[0]["research"]["revision"])
    assert after["events"][-1]["step_id"] != old_step
    assert after["events"][-1]["attempt_id"] == new_attempt
    assert [e["seq"] for e in after["events"]] == list(range(1, len(after["events"]) + 1))


def test_duplicate_terminal_role_event_does_not_drop_checkpoint_commit(tmp_path):
    store, cid, state = seeded(tmp_path)
    event = {"type": "role_event", "role_id": "reviewer", "step_id": "review", "stage": "review",
             "status": "completed", "summary": "审核完成"}
    turn = store.update_task(cid, state.task_id, event=event, attempt_id=state.attempt_id, expected_revision=state.revision)
    current = ResearchState.model_validate(turn["research"])
    candidate = revised(current, revision=current.revision + 1, last_completed_node="dispatch",
                        next_node="query_wave", checkpoint_id="next-query")
    saved = store.commit_research(cid, state.task_id, candidate, attempt_id=current.attempt_id,
                                  expected_revision=current.revision, event=event)
    assert saved["research"]["next_node"] == "query_wave"
    assert saved["research"]["revision"] == candidate.revision
    assert len([event for event in saved["events"] if event["type"] == "role_event"]) == 1


def test_active_answer_delta_can_coexist_with_initial_empty_result(tmp_path):
    store, cid, state = seeded(tmp_path)
    saved = store.update_task(cid, state.task_id, result={"answer": ""},
                             attempt_id=state.attempt_id, expected_revision=state.revision)
    updated = store.update_task(cid, state.task_id, event={"type": "answer_delta", "content": "草稿"},
                               attempt_id=state.attempt_id, expected_revision=saved["research"]["revision"])
    assert updated["answer"] == "草稿" and updated["result"]["answer"] == ""


@pytest.mark.parametrize("damage,code", [
    (lambda p: p.update(schema_version=99), "config_incompatible"),
    (lambda p: p.update(runner_version=99), "config_incompatible"),
    (lambda p: p.update(next_node="guessed-stage"), "checkpoint_invalid"),
    (lambda p: p.update(status="unknown"), "checkpoint_invalid"),
])
def test_future_or_corrupt_states_are_read_only_and_never_rewritten(tmp_path, damage, code):
    store, cid, state = seeded(tmp_path)
    path = next(store.directory.glob("*.json"))
    payload = json.loads(path.read_text())
    damage(payload["turns"][0]["research"])
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    before = path.read_bytes()
    assert store.get(cid)["turns"][0]["research"] == payload["turns"][0]["research"]
    assert store.research_view(cid, state.task_id)["reason_code"] == code
    assert store.recover_tasks() == 0
    for operation in (lambda: store.update_title(cid, "不覆盖"), lambda: store.update_pinned(cid, True),
                      lambda: store.delete(cid), lambda: store.update_task(cid, state.task_id, answer="late")):
        with pytest.raises(ConversationConflictError):
            operation()
    assert code in store.export(cid, "md")[0]
    exported = json.loads(store.export(cid, "json")[0])["turns"][0]
    assert exported["recovery"]["reason_code"] == code
    assert "effective_config" not in exported["research"] and "graph_checkpoint_ref" not in exported["research"]
    assert path.read_bytes() == before


def test_legacy_config_incompatibility_recovery_and_rollback_copy(tmp_path):
    store, cid, state = seeded(tmp_path)
    path = next(store.directory.glob("*.json"))
    original = path.read_bytes()
    changed_config = ConversationStore(store.directory, research_config_fingerprint="0" * 64)
    assert changed_config.research_view(cid, state.task_id)["reason_code"] == "config_incompatible"
    assert changed_config.recover_tasks() == 0
    with pytest.raises(ConversationConflictError):
        changed_config.update_title(cid, "不覆盖")
    assert "config_incompatible" in changed_config.export(cid, "md")[0]
    assert path.read_bytes() == original
    backup = tmp_path / "backup"
    shutil.copytree(store.directory, backup)
    assert store.recover_tasks() == 1
    interrupted = store.task(cid, state.task_id)
    assert interrupted["status"] == "interrupted" and interrupted["research"]["budget"] == state.budget.model_dump(mode="json")
    assert store.recover_tasks() == 0
    # Restore into ANOTHER directory; never overwrite results written after backup.
    restored_dir = tmp_path / "restored"
    shutil.copytree(backup, restored_dir)
    restored = ConversationStore(restored_dir)
    assert (restored_dir / path.name).read_bytes() == original
    assert path.read_bytes() != original
    assert restored.recover_tasks() == 1
    legacy = store.create()["id"]
    store.append_turn(legacy, {"task_id": "old", "question": "旧问题", "answer": "旧答案", "status": "completed"})
    assert store.research_view(legacy, "old")["reason_code"] == "legacy_no_checkpoint"
    assert store.research_view(legacy, "old")["can_resume"] is False
    assert "旧答案" in store.export(legacy, "md")[0]
    assert "research" not in store.task(legacy, "old")


@pytest.mark.anyio
async def test_api_reads_and_exports_show_compatibility_without_execution(tmp_path):
    from aika import api
    from tests.test_api import FakeEngine, make_test_client
    store, cid, state = seeded(tmp_path)
    engine = FakeEngine()
    client = make_test_client(store.directory, engine)
    path = next(store.directory.glob("*.json"))
    try:
        store.interrupt_task(cid, state.task_id, "服务停止")
        before = path.read_bytes()
        response = await client.get(f"/api/conversations/{cid}")
        assert response.status_code == 200
        turn = response.json()["turns"][0]
        assert turn["status"] == "interrupted" and not turn["recovery"]["can_resume"]
        assert path.read_bytes() == before
        async def incompatible_store():
            return ConversationStore(store.directory, research_config_fingerprint="0" * 64)
        api.app.dependency_overrides[api.get_conversation_store] = incompatible_store
        markdown = await client.get(f"/api/conversations/{cid}/export?format=md")
        assert markdown.status_code == 200 and "config_incompatible" in markdown.text
        async def compatible_store():
            return store
        api.app.dependency_overrides[api.get_conversation_store] = compatible_store
        payload = json.loads(path.read_text())
        payload["turns"][0]["research"]["status"] = "future-status"
        payload["turns"][0]["status"] = "future-status"
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        before = path.read_bytes()
        for url in (f"/api/conversations/{cid}", f"/api/conversations/{cid}/export?format=json"):
            response = await client.get(url)
            assert response.status_code == 200
            turn = response.json()["turns"][0]
            assert turn["status"] == "interrupted" and turn["recovery"]["stored_status"] == "invalid"
            assert turn["recovery"]["reason_code"] == "checkpoint_invalid"
            assert turn["recovery"]["read_only"] and not turn["recovery"]["can_resume"]
        assert path.read_bytes() == before and engine.calls == []
    finally:
        await client.aclose()
        api.app.dependency_overrides.clear()


def test_completed_partial_requires_real_answer_and_never_reopens(tmp_path):
    store, cid, state = seeded(tmp_path, next_node="publish")
    done = partial(state)
    with pytest.raises(InvalidConversationError):
        store.commit_research(cid, state.task_id, done, attempt_id=state.attempt_id, expected_revision=state.revision)
    for bad_answer in (True, 1, {}, [], None, "   "):
        with pytest.raises(InvalidConversationError):
            store.commit_research(cid, state.task_id, done, attempt_id=state.attempt_id,
                                  expected_revision=state.revision, answer=bad_answer)
    with pytest.raises(InvalidConversationError):
        store.commit_research(cid, state.task_id, done, attempt_id=state.attempt_id,
                              expected_revision=state.revision, answer="报告", result={"answer": "另一份"})
    assert store.task(cid, state.task_id)["status"] == "running"
    saved = store.commit_research(cid, state.task_id, done, attempt_id=state.attempt_id,
                                  expected_revision=state.revision, answer="部分研究报告：C风险披露缺失。")
    before = next(store.directory.glob("*.json")).read_bytes()
    returned = store.resume_research_state(cid, state.task_id, request_id="completed",
                                          expected_revision=done.revision, expected_checkpoint_id=done.checkpoint_id)
    assert returned == saved and not store.research_view(cid, state.task_id)["can_resume"]
    assert next(store.directory.glob("*.json")).read_bytes() == before


def test_revision_race_only_one_writer_commits_and_no_empty_budget_success(tmp_path):
    store, cid, state = seeded(tmp_path)
    def write(_):
        try:
            store.update_task(cid, state.task_id, answer="草稿", attempt_id=state.attempt_id, expected_revision=state.revision)
            return "committed"
        except ConversationConflictError:
            return "conflict"
    with ThreadPoolExecutor(max_workers=2) as executor:
        assert sorted(executor.map(write, range(2))) == ["committed", "conflict"]
    exhausted = initial().model_dump(mode="json")
    exhausted["effective_config"]["multi_agent_max_llm_calls"] = 0
    exhausted["config_fingerprint"] = config_fingerprint(exhausted["effective_config"])
    exhausted["budget"]["limits"]["max_calls"] = 0
    state = ResearchState.model_validate(exhausted)
    stopped = transition(state, "blocked", reason_code="budget_exhausted", public_message="没有可用预算与报告",
                         safe_next_action="保留成果后另建任务")
    assert stopped.status == "blocked" and stopped.outcome is None and not stopped.can_resume
    with pytest.raises(ValidationError):
        revised(stopped, can_resume=True)
    with pytest.raises(StateConflict):
        resumed(stopped, request_id="no-budget-reset")
