"""Shared workspace fixtures and helpers; no collected tests."""
from uuid import uuid4
from aika.conversation_store import ConversationStore
from aika.research_checkpoint import ResearchUpdates
from aika.research_state import ResearchState, transition
from tests.support.state import initial, turn_for


def make_store(directory):
    store = ConversationStore(directory)
    cid = store.create()["id"]
    start = initial(cid)
    store.begin_task(cid, turn_for(start))
    active = transition(start, "running", reason_code="running", public_message="研究进行中",
                        safe_next_action="等待研究完成")
    store.commit_research(cid, start.task_id, active, attempt_id=start.attempt_id, expected_revision=0)
    return store, cid, active


def current(store, cid):
    return ResearchState.model_validate(store.task(cid, "task")["research"])


def plan_patch(state):
    return {"plan_revision": state.plan.plan_revision + 1,
            "items": [{"id": "a", "goal": "核对公司原文", "company": "A公司", "dimension": "business",
                       "completion_criteria": [{"id": "source", "description": "有充分证据"}]}],
            "change_log": [{"revision": 1, "reason": "初始规划", "item_ids": ["a"]}]}


def stage(store, cid, state, completed, next_node, **changes):
    return store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
        updates=ResearchUpdates(base_checkpoint_id=state.checkpoint_id,
            base_plan_revision=state.plan.plan_revision,
            research={"checkpoint_id": uuid4().hex, "last_completed_node": completed,
                      "next_node": next_node, **changes}))


def query_store(directory):
    store, cid, state = make_store(directory)
    stage(store, cid, state, "plan", "dispatch", plan=plan_patch(state))
    state = current(store, cid)
    stage(store, cid, state, "dispatch", "query_wave")
    return store, cid, current(store, cid)


def artifact(key, digest):
    return {"artifact_id": key, "content_hash": digest, "type": "query_result",
            "plan_item_id": "a", "stage": "query_wave"}
