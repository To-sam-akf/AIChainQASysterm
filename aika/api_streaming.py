"""SSE serializers and the durable conversation-task event stream.

The stream only replays already-committed task events; it never starts work.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

from aika.research_protocol import last_seq, public_conversation, public_event


def sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def public_stream_payload(event: dict[str, Any]) -> dict[str, Any]:
    payload = public_event(event, research="revision" in event)
    payload.pop("type", None)
    return payload


async def conversation_task_events(store, conversation_id, task_id, after_seq=0):
    cursor = after_seq
    heartbeat = 0
    while True:
        captured = store.capture(conversation_id)
        turn = next(t for t in captured["turns"] if t.get("task_id") == task_id)
        events = turn.get("events", [])
        events = events if isinstance(events, list) else []
        if last_seq(turn) > cursor or turn["status"] not in {"pending", "running"}:
            conversation = public_conversation(store, captured)
            turn = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
            if turn.get("source_redacted"):
                yield sse_event("research_snapshot", {"snapshot": turn["research_snapshot"]})
                cursor = max(cursor, turn["research_snapshot"]["last_seq"])
            events = turn.get("events", [])
            for event in events if isinstance(events, list) else []:
                if isinstance(event, dict) and type(event.get("seq")) is int and event["seq"] > cursor:
                    cursor = event["seq"]
                    yield f"id: {cursor}\n" + sse_event(event["type"], public_stream_payload(event))
            if turn["status"] not in {"pending", "running"}:
                yield sse_event("research_snapshot", {"snapshot": turn["research_snapshot"]})
                yield sse_event("final", {"conversation": conversation, "turn": turn, "snapshot": turn["research_snapshot"]})
                return
        heartbeat += 1
        if heartbeat % 100 == 0:
            yield ": keep-alive\n\n"
        await asyncio.sleep(0.1)
