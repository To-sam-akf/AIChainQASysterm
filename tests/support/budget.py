"""Shared budget fixtures and helpers; no collected tests."""
from aika.research_context import ContextBudget
from aika.research_runtime import TaskResearchRuntime
from tests.support.workspace import current


def runtime(store, cid):
    state = current(store, cid)
    return TaskResearchRuntime(store, cid, 'task', state.attempt_id,
        budget=ContextBudget(32768, 4096, 1024, 2048), source_status=lambda _: 'valid')
