"""SSE replay of committed events, with bounded synchronous reader work."""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any
from starlette.responses import StreamingResponse

from aika.research_protocol import last_seq, public_conversation, public_event, public_increment
from aika.sse_workers import SSEBusy, get_sse_pool


def sse_event(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def public_stream_payload(event: dict[str, Any]) -> dict[str, Any]:
    payload = public_event(event, research="revision" in event)
    payload.pop("type", None)
    return payload


@dataclass(frozen=True)
class ReplayBatch:
    frames: tuple[str, ...]
    cursor: int
    terminal: bool
    source_state: str | None = None


class _ReplayResponse(StreamingResponse):
    """Disconnect/send failures must close readers even without background work."""

    def __init__(self, iterator, lease, subscription=None):
        super().__init__(iterator, media_type="text/event-stream",
                         headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        self.lease = lease
        self.subscription = subscription

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                await self.body_iterator.aclose()
            finally:
                self.lease.close()
                if self.subscription is not None:
                    self.subscription.close()


def read_batch(store, conversation_id, task_id, cursor, source_state=None):
    """Entire synchronous capture/projection/encoding unit; no network send."""
    captured = store.capture(conversation_id)
    turn = next(t for t in captured["turns"] if t.get("task_id") == task_id)
    frames = []
    terminal = turn["status"] not in {"pending", "running"}
    if not terminal:
        events, observed_sources, hidden = public_increment(store, captured, task_id, cursor)
        if observed_sources == source_state and not (hidden and events):
            for event in events:
                cursor = event['seq']
                payload = public_stream_payload(event)
                frames.append(f"id: {cursor}\n" + sse_event(event['type'], payload))
            return ReplayBatch(tuple(frames), cursor, False, observed_sources)
    else:
        observed_sources = source_state
    if last_seq(turn) > cursor or terminal or observed_sources != source_state:
        conversation = public_conversation(store, captured, source_checks=turn.get("research_enabled") is not False)
        turn = next(t for t in conversation["turns"] if t.get("task_id") == task_id)
        if turn.get("source_redacted") or observed_sources != source_state:
            frames.append(sse_event("research_snapshot", {"snapshot": turn["research_snapshot"]}))
            cursor = max(cursor, turn["research_snapshot"]["last_seq"])
        for event in turn.get("events", []):
            if isinstance(event, dict) and type(event.get("seq")) is int and event["seq"] > cursor:
                cursor = event["seq"]
                frames.append(f"id: {cursor}\n" + sse_event(event["type"], public_stream_payload(event)))
        if terminal:
            frames.append(sse_event("research_snapshot", {"snapshot": turn["research_snapshot"]}))
            frames.append(sse_event("final", {"conversation": conversation, "turn": turn, "snapshot": turn["research_snapshot"]}))
    return ReplayBatch(tuple(frames), cursor, terminal, observed_sources)


def _validate_subscription(store, conversation_id, task_id, after_seq):
    from aika.conversation_store import ConversationNotFoundError
    if store.get(conversation_id).get("deletion"):
        raise ConversationNotFoundError(task_id)
    turn = store.task(conversation_id, task_id)
    if after_seq > last_seq(turn):
        from fastapi import HTTPException
        raise HTTPException(status_code=422, detail="事件游标超出范围")


async def _disconnected(request):
    return request is not None and await request.is_disconnected()


def _busy(pool):
    from fastapi import HTTPException
    return HTTPException(status_code=503, detail="事件读取繁忙，请稍后按原游标重连",
                         headers={"Retry-After": str(pool.config.retry_after_seconds)})


async def stream_response(store, conversation_id, task_id, after_seq=0, *, request=None):
    """Admit and validate before sending HTTP 200, including cursor errors."""
    from fastapi import HTTPException
    from aika import api_deps
    pool = get_sse_pool()
    lease = None
    waiting = None
    subscription = None
    try:
        lease = pool.connect()
        if pool.config.notifications_enabled:
            from aika.commit_notifications import hub
            subscription = hub.subscribe(store.directory, conversation_id, task_id)
        waiting = asyncio.wrap_future(pool.submit(
            lambda: _validate_subscription(store, conversation_id, task_id, after_seq)))
        deadline = asyncio.get_running_loop().time() + pool.config.wait_timeout_seconds
        while not waiting.done():
            if pool.closing or await _disconnected(request):
                raise SSEBusy()
            left = deadline - asyncio.get_running_loop().time()
            if left <= 0:
                raise SSEBusy()
            await asyncio.wait({waiting}, timeout=min(left, pool.config.poll_seconds))
        waiting.result()
    except BaseException as exc:
        if waiting is not None:
            waiting.cancel()
        if lease is not None:
            lease.close()
        if subscription is not None:
            subscription.close()
        if isinstance(exc, SSEBusy):
            raise _busy(pool) from None
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, Exception):
            raise api_deps.http_error_from_store(exc) from exc
        raise
    return _ReplayResponse(
        conversation_task_events(store, conversation_id, task_id, after_seq,
                                 pool=pool, lease=lease, request=request, subscription=subscription),
        lease, subscription)


async def conversation_task_events(store, conversation_id, task_id, after_seq=0, *, pool=None, lease=None, request=None, subscription=None):
    pool = pool or get_sse_pool()
    lease = lease or pool.connect()
    config = pool.config
    loop = asyncio.get_running_loop()
    heartbeat_at = loop.time() + config.heartbeat_seconds
    deadline = loop.time() + config.wait_timeout_seconds
    cursor = after_seq
    source_state = None
    waiting = None
    wake = None
    next_read_at = loop.time()
    if subscription is None and config.notifications_enabled:
        from aika.commit_notifications import hub
        subscription = hub.subscribe(store.directory, conversation_id, task_id)
    read_version = subscription.read_version() if subscription else 0
    try:
        while not pool.closing and not lease.closed:
            if await _disconnected(request):
                return
            now = loop.time()
            if now >= deadline:
                # No final/snapshot may be invented when a real read times out.
                return
            if now >= heartbeat_at:
                heartbeat_at = now + config.heartbeat_seconds
                yield ": keep-alive\n\n"
            if waiting is None:
                if now < next_read_at and not (wake is not None and wake.done()):
                    delay = min(config.poll_seconds, next_read_at - now, max(0, heartbeat_at - now))
                    if wake is not None:
                        await asyncio.wait({wake}, timeout=delay)
                    else:
                        await asyncio.sleep(delay)
                    continue
                if wake is not None:
                    wake.cancel()
                    wake = None
                read_version = subscription.read_version() if subscription else 0
                try:
                    waiting = asyncio.wrap_future(pool.submit(
                        lambda cursor=cursor, source_state=source_state:
                        read_batch(store, conversation_id, task_id, cursor, source_state)))
                except SSEBusy:
                    await asyncio.sleep(min(config.poll_seconds, max(0, heartbeat_at - loop.time())))
                    continue
            await asyncio.wait({waiting}, timeout=min(config.poll_seconds, max(0, heartbeat_at - loop.time())))
            if not waiting.done():
                continue
            try:
                batch = waiting.result()
            except (KeyError, StopIteration):
                # Deletion invalidates an established subscription; reconnect
                # performs the ordinary pre-response 404 validation.
                return
            waiting = None
            for frame in batch.frames:
                yield frame
            cursor = max(cursor, batch.cursor)
            source_state = batch.source_state
            if batch.terminal:
                return
            del batch
            # Reset only on actual completion, never on heartbeat or cancellation.
            deadline = loop.time() + config.wait_timeout_seconds
            next_read_at = loop.time() + config.catchup_seconds
            if subscription is not None:
                wake = subscription.wait_after(read_version)
    finally:
        if waiting is not None:
            waiting.cancel()
        lease.close()
        if wake is not None:
            wake.cancel()
        if subscription is not None:
            subscription.close()
