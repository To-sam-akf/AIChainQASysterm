"""Shared conversations fixtures and helpers; no collected tests."""
from __future__ import annotations
import threading
import time
import pytest
from tests.support.api import FakeEngine


def wait_for(store, conversation_id, task_id, predicate=lambda t: t['status'] not in {'pending', 'running'}, *, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        turn = store.task(conversation_id, task_id)
        if predicate(turn):
            return turn
        time.sleep(0.01)
    research = turn.get('research') or {}
    pytest.fail(f"task did not reach the expected durable state: status={turn.get('status')}, "
                f"next_node={research.get('next_node')}, reason={research.get('reason_code')}")


def request(question="液冷是什么", **kwargs):
    return {"question": question, "research_enabled": True, "thinking_enabled": False, "reasoning_effort": "", **kwargs}


class GatedEngine(FakeEngine):
    def __init__(self):
        super().__init__()
        self.entered, self.release = threading.Event(), threading.Event()
    def answer_question_stream(self, question, **kwargs):
        self.entered.set()
        assert self.release.wait(3)
        yield {'type': 'answer_delta', 'content': 'draft'}
        yield {'type': 'final', 'result': self.answer_question(question, **kwargs)}
