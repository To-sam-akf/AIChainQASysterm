"""Shared recovery fixtures and helpers; no collected tests."""
import time
from tests.support.resume import setup, run_until


def stopped(root, boundary="initial"):
    store, cid, engine, research = setup(root)
    run_until(store, cid, engine, research, boundary)
    store.recover_tasks()
    engine.research_source_status = lambda _: "valid"
    return store, cid, engine


def params(store, cid, request_id="resume"):
    state = store.task(cid, "research")["research"]
    return dict(request_id=request_id, expected_checkpoint_id=state["checkpoint_id"], expected_revision=state["revision"])


def eventually(predicate):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(.01)
    raise AssertionError("condition was not reached")
