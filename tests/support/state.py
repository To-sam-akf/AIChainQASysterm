"""Shared state fixtures and helpers; no collected tests."""
from aika.conversation_store import ConversationStore
from aika.research_state import BudgetLimits, ResearchState, revised, transition
import hashlib
from aika.research_workspace import encode_json


FIXTURE_OBJECT = {"fixture": "P2证据与成果"}


HASH = hashlib.sha256(encode_json(FIXTURE_OBJECT)).hexdigest()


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
