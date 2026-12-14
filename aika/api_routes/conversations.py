"""Conversation lifecycle, research tasks, artifacts and SSE subscription."""
from __future__ import annotations

import asyncio
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StrictBool, model_validator

from aika import api_deps, api_knowledge, api_projection, api_streaming
from aika.conversation_store import (
    ConversationConflictError,
    ConversationNotFoundError,
    ConversationStore,
    InvalidConversationError,
    conversation_json,
    conversation_markdown,
)
from aika.investment_framework import NotApplicableFramework, UnknownFramework
from aika.qa_engine import QAEngine
from aika.research_protocol import PUBLIC_ARTIFACT_TYPES, last_seq, public_conversation, safe_json
from aika.stock_entry import StockRequest, UnknownStock, directory
from aika.research_state import Count, Identifier


class ConversationCreateRequest(BaseModel):
    title: str = ""


class ConversationTitleRequest(BaseModel):
    title: str


class ConversationPinRequest(BaseModel):
    pinned: bool


class ResearchResumeRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    request_id: Identifier
    expected_checkpoint_id: Identifier
    expected_revision: Count


class MessageCreateRequest(BaseModel):
    investment_research: StockRequest | None = None
    question: str
    research_enabled: StrictBool = False
    thinking_enabled: bool | None = None
    reasoning_effort: str | None = None
    role_id: str | None = None
    request_id: str | None = None
    source_task_id: Identifier | None = None
    artifact_ids: list[Identifier] | None = None

    @model_validator(mode="after")
    def validate_artifact_selection(self):
        if self.investment_research and (not self.research_enabled or self.artifact_ids):
            raise ValueError("investment_research 需要开启研究且不能引用历史成果")
        if (self.source_task_id is None) != (self.artifact_ids is None) or self.artifact_ids == []:
            raise ValueError("source_task_id 与非空 artifact_ids 必须同时提供")
        if self.artifact_ids and not self.research_enabled:
            raise ValueError("请打开研究流程后引用成果")
        return self


router = APIRouter()


@router.get("/investment/companies")
def stock_directory():
    return directory()


def start_conversation_task(conversation_id, request, store, engine):
    from aika.conversation_tasks import runtime, RecoveryServiceError
    from aika.research_runtime import SourceUnavailable, SourceDeleted
    from aika.research_operations import OperationBlocked
    if not request.question.strip():
        raise HTTPException(status_code=400, detail="Question cannot be empty")
    if request.reasoning_effort and request.reasoning_effort not in api_deps.REASONING_EFFORTS:
        raise HTTPException(status_code=400, detail="Invalid reasoning effort")
    thinking = api_deps.default_thinking_enabled() if request.thinking_enabled is None else request.thinking_enabled
    payload = request.model_dump(mode="json")
    payload.update(thinking_enabled=thinking, reasoning_effort=request.reasoning_effort or (api_deps.default_reasoning_effort() if thinking else ""))
    try:
        return runtime.submit(store, conversation_id, payload, engine, api_knowledge.knowledge_chat_result, api_projection.redact_deleted_sources)
    except (UnknownStock, UnknownFramework, NotApplicableFramework) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except RecoveryServiceError as exc:
        raise HTTPException(status_code=503, detail=exc.payload) from None
    except SourceDeleted:
        raise HTTPException(status_code=404, detail="所选成果来源已删除，未创建后续研究任务") from None
    except SourceUnavailable as exc:
        raise HTTPException(status_code=503, detail="来源无法核验，未创建后续研究任务") from exc
    except OperationBlocked as exc:
        raise HTTPException(status_code=409 if exc.reason_code == "config_incompatible" else 503,
            detail={"reason_code": exc.reason_code, "public_message": str(exc)}) from None
    except (ConversationNotFoundError, InvalidConversationError, ConversationConflictError) as exc:
        raise api_deps.http_error_from_store(exc) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def task_snapshot(store, conversation_id, task_id):
    conversation = public_conversation(store, store.capture(conversation_id))
    turn = next((t for t in conversation["turns"] if t.get("task_id") == task_id), None)
    if turn is None:
        raise ConversationNotFoundError(task_id)
    return turn["research_snapshot"]


@router.get("/conversations")
async def list_conversations(
    limit: int = Query(50, ge=1, le=200),
    store: ConversationStore = Depends(api_deps.get_conversation_store),
) -> dict[str, Any]:
    items = store.list(limit=limit)
    return {"conversations": items, "recovery_diagnostics": list(store.recovery_diagnostics)}


@router.post("/conversations", status_code=status.HTTP_201_CREATED)
async def create_conversation(
    request: ConversationCreateRequest,
    store: ConversationStore = Depends(api_deps.get_conversation_store),
) -> dict[str, Any]:
    return store.create(title=request.title)


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str,
    store: ConversationStore = Depends(api_deps.get_conversation_store),
) -> dict[str, Any]:
    try:
        return public_conversation(store, store.capture(conversation_id))
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from exc


@router.patch("/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: str,
    request: ConversationTitleRequest,
    store: ConversationStore = Depends(api_deps.get_conversation_store),
) -> dict[str, Any]:
    try:
        return public_conversation(store, store.update_title(conversation_id, request.title))
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from exc


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    store: ConversationStore = Depends(api_deps.get_conversation_store),
) -> Response:
    try:
        store.delete(conversation_id)
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/conversations/{conversation_id}/pin")
async def pin_conversation(conversation_id: str, request: ConversationPinRequest,
                           store: ConversationStore = Depends(api_deps.get_conversation_store)) -> dict[str, Any]:
    try:
        return public_conversation(store, store.update_pinned(conversation_id, request.pinned))
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from exc


@router.get("/agent/roles")
async def list_conversation_roles():
    from aika.agents.roles import ROLES
    return {"roles": ROLES}


@router.post("/conversations/{conversation_id}/messages")
async def append_message(conversation_id: str, request: MessageCreateRequest,
                         store: ConversationStore = Depends(api_deps.get_conversation_store),
                         engine: QAEngine = Depends(api_deps.get_qa_engine)) -> dict[str, Any]:
    turn = start_conversation_task(conversation_id, request, store, engine)
    while store.task_status(conversation_id, store.task(conversation_id, turn["task_id"])) in {"pending", "running"}:
        await asyncio.sleep(0.05)
    conversation = public_conversation(store, store.capture(conversation_id), source_checks=request.research_enabled)
    turn = next(t for t in conversation["turns"] if t.get("task_id") == turn["task_id"])
    return {"conversation": conversation, "turn": turn}


@router.post("/conversations/{conversation_id}/messages/stream")
async def append_message_stream(conversation_id: str, request: MessageCreateRequest, http_request: Request,
                                store: ConversationStore = Depends(api_deps.get_conversation_store),
                                engine: QAEngine = Depends(api_deps.get_qa_engine)) -> StreamingResponse:
    turn = start_conversation_task(conversation_id, request, store, engine)
    return await api_streaming.stream_response(store, conversation_id, turn["task_id"], request=http_request)


@router.get("/conversations/{conversation_id}/tasks/{task_id}/events")
async def subscribe_conversation_task_events(conversation_id: Identifier, task_id: Identifier, request: Request, after_seq: int = Query(0, ge=0),
                                   store: ConversationStore = Depends(api_deps.get_conversation_store)):
    return await api_streaming.stream_response(store, conversation_id, task_id, after_seq, request=request)


@router.post("/conversations/{conversation_id}/tasks/{task_id}/cancel")
async def cancel_ordinary_task(conversation_id: Identifier, task_id: Identifier,
                               store: ConversationStore = Depends(api_deps.get_conversation_store)):
    from aika.conversation_tasks import runtime
    try:
        turn = runtime.cancel_ordinary(store, conversation_id, task_id)
        return {"task_id": turn["task_id"], "status": turn["status"]}
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from None


@router.get("/conversations/{conversation_id}/tasks/{task_id}/research")
def get_task_research(conversation_id: Identifier, task_id: Identifier,
                      store: ConversationStore = Depends(api_deps.get_conversation_store)):
    try:
        return task_snapshot(store, conversation_id, task_id)
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from None


@router.get("/conversations/{conversation_id}/tasks/{task_id}/artifacts/{artifact_id}")
def get_task_artifact(conversation_id: Identifier, task_id: Identifier, artifact_id: str,
                      store: ConversationStore = Depends(api_deps.get_conversation_store)):
    from aika.research_runtime import live_source_status
    from aika.research_workspace import WorkspaceError
    source_results = []
    try:
        if store.get(conversation_id).get("deletion"):
            raise ConversationNotFoundError(artifact_id)
        turn = store.task(conversation_id, task_id)
        raw = turn.get("research") if isinstance(turn.get("research"), dict) else {}
        entry = raw.get("manifest", {}).get(artifact_id)
        if not isinstance(entry, dict) or entry.get("type") not in PUBLIC_ARTIFACT_TYPES:
            raise ConversationNotFoundError(artifact_id)
        def checker(source):
            result = live_source_status(source, retrieval_store=api_deps.source_reader().store)
            source_results.append(result)
            return result
        content = store.read_research_artifact(conversation_id, task_id, artifact_id, source_status=checker)
        return {"task_id": task_id, "artifact_id": artifact_id, "content_hash": entry["content_hash"],
                "type": entry["type"], "content": safe_json(content)}
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail={"reason_code": "artifact_not_found", "public_message": "成果不存在或不可访问"}) from None
    except ConversationConflictError as exc:
        reason = next((code for code in ("source_deleted", "source_stale", "source_unavailable") if code in str(exc)), "checkpoint_invalid")
        if reason == "source_unavailable" and "stale" in source_results:
            reason = "source_stale"
        raise HTTPException(status_code=404 if reason == "source_deleted" else 503 if reason == "source_unavailable" else 409,
            detail={"reason_code": reason, "public_message": "成果来源已失效或暂时无法核验，请刷新研究状态"}) from None
    except WorkspaceError:
        raise HTTPException(status_code=409, detail={"reason_code": "checkpoint_invalid", "public_message": "成果文件损坏或不可读取，原文件已保留"}) from None


@router.post("/conversations/{conversation_id}/tasks/{task_id}/resume")
def continue_research_task(conversation_id: Identifier, task_id: Identifier, request: ResearchResumeRequest,
                           response: Response, store: ConversationStore = Depends(api_deps.get_conversation_store),
                           engine_factory=Depends(api_deps.get_qa_engine_factory)):
    from aika.conversation_tasks import runtime, RecoveryServiceError
    from aika.conversation_store import RecoveryConflict
    try:
        payload, response.status_code = runtime.resume(store, conversation_id, task_id,
            engine_factory=engine_factory, **request.model_dump())
        return {**payload, "snapshot": task_snapshot(store, conversation_id, task_id)}
    except RecoveryConflict as exc:
        raise HTTPException(status_code=409, detail={"public_message": str(exc), "current": exc.current,
            "snapshot": task_snapshot(store, conversation_id, task_id)}) from None
    except RecoveryServiceError as exc:
        if exc.payload.get("failure", {}).get("reason_code") == "resume_disabled":
            # No source_reader/client construction on a closed admission path.
            # A normal GET can later obtain a source-checked snapshot; never
            # return unchecked dynamic evidence in this error response.
            raise HTTPException(status_code=503, detail=exc.payload) from None
        raise HTTPException(status_code=503, detail={**exc.payload, "snapshot": task_snapshot(store, conversation_id, task_id)}) from None
    except (ConversationNotFoundError, ConversationConflictError, InvalidConversationError) as exc:
        raise api_deps.http_error_from_store(exc) from None


@router.get("/conversations/{conversation_id}/export")
async def export_conversation(
    conversation_id: str,
    format: str = Query("md", pattern="^(md|json)$"),
    store: ConversationStore = Depends(api_deps.get_conversation_store),
) -> Response:
    try:
        conversation = public_conversation(store, store.capture(conversation_id))
        filename = f"conversation.{format}"
        content = (conversation_markdown(conversation, research_config_fingerprint=store.research_config_fingerprint)
                   if format == "md" else conversation_json(conversation))
        media_type = "text/markdown; charset=utf-8" if format == "md" else "application/json; charset=utf-8"
    except Exception as exc:
        raise api_deps.http_error_from_store(exc) from exc
    ascii_fallback = "conversation.md" if format == "md" else "conversation.json"
    headers = {
        "Content-Disposition": f"attachment; filename={ascii_fallback}; filename*=UTF-8''{quote(filename)}"
    }
    return Response(content=content, media_type=media_type, headers=headers)
