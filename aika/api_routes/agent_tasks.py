"""Independent research Agent tasks."""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel

from aika import api_deps, api_projection
from aika.agents.research_agent import ResearchAgent
from aika.agents.store import AgentTaskStore
from aika.qa_config import QAConfigurationError
from aika.qa_engine import QAEngine
from aika.qa_services import QAReadinessError


class AgentTaskCreateRequest(BaseModel):
    task_type: str = "research_brief"
    goal: str
    thinking_enabled: bool | None = None
    reasoning_effort: str | None = None


router = APIRouter()


@router.get("/agent/tasks")
async def list_agent_tasks(
    limit: int = Query(50, ge=1, le=200),
    store: AgentTaskStore = Depends(api_deps.get_agent_task_store),
) -> dict[str, Any]:
    return {"tasks": store.list(limit=limit)}


@router.post("/agent/tasks", status_code=status.HTTP_201_CREATED)
async def create_agent_task(
    request: AgentTaskCreateRequest,
    store: AgentTaskStore = Depends(api_deps.get_agent_task_store),
    engine: QAEngine = Depends(api_deps.get_qa_engine),
) -> dict[str, Any]:
    goal = request.goal.strip()
    if not goal:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Agent task goal cannot be empty")
    if request.reasoning_effort and request.reasoning_effort not in api_deps.REASONING_EFFORTS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reasoning effort")

    thinking_enabled = api_deps.default_thinking_enabled() if request.thinking_enabled is None else request.thinking_enabled
    reasoning_effort = request.reasoning_effort or (api_deps.default_reasoning_effort() if thinking_enabled else "")
    try:
        task = ResearchAgent(engine, store).run(
            task_type=request.task_type,
            goal=goal,
            thinking_enabled=thinking_enabled,
            reasoning_effort=reasoning_effort or None,
        )
    except (QAConfigurationError, QAReadinessError):
        raise
    except Exception as exc:
        raise api_deps.http_error_from_agent_store(exc) from exc
    return {"task": task}


@router.get("/agent/tasks/{task_id}")
async def get_agent_task(
    task_id: str,
    store: AgentTaskStore = Depends(api_deps.get_agent_task_store),
) -> dict[str, Any]:
    try:
        return store.get(task_id)
    except Exception as exc:
        raise api_deps.http_error_from_agent_store(exc) from exc


@router.get("/agent/tasks/{task_id}/export")
async def export_agent_task(
    task_id: str,
    format: str = Query("md", pattern="^(md|json)$"),
    store: AgentTaskStore = Depends(api_deps.get_agent_task_store),
) -> Response:
    try:
        task = store.get(task_id)
    except Exception as exc:
        raise api_deps.http_error_from_agent_store(exc) from exc
    fmt = format.casefold()
    safe_title = str(task.get("title") or task_id).strip() or task_id
    safe_title = "".join(char if char.isalnum() or char in "._-\u4e00-\u9fff" else "_" for char in safe_title).strip("_")
    safe_title = safe_title or task_id
    if fmt == "json":
        content = json.dumps(task, ensure_ascii=False, indent=2)
        filename = f"{safe_title}.json"
        media_type = "application/json; charset=utf-8"
    else:
        content = api_projection.agent_task_markdown(task)
        filename = f"{safe_title}.md"
        media_type = "text/markdown; charset=utf-8"
    ascii_fallback = "agent_task.md" if fmt == "md" else "agent_task.json"
    headers = {
        "Content-Disposition": f"attachment; filename={ascii_fallback}; filename*=UTF-8''{quote(filename)}"
    }
    return Response(content=content, media_type=media_type, headers=headers)
