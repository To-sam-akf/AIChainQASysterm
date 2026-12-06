"""Development evaluation runs and answer feedback."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel

from aika import api_deps
from aika.eval.feedback import FeedbackStore
from aika.eval.store import EvalRunStore


class FeedbackCreateRequest(BaseModel):
    conversation_id: str = ""
    turn_index: int = 0
    question: str
    answer_hash: str = ""
    helpful: bool | None = None
    evidence_supported: bool | None = None
    missing_answer: bool | None = None
    human_score: int | None = None
    note: str = ""
    citation_ids: list[str] = []


router = APIRouter()


@router.get("/eval/runs")
async def list_eval_runs(
    limit: int = Query(20, ge=1, le=200),
    store: EvalRunStore = Depends(api_deps.get_eval_run_store),
) -> dict[str, Any]:
    return {"runs": store.list(limit=limit)}


@router.get("/eval/runs/{run_id}")
async def get_eval_run(
    run_id: str,
    store: EvalRunStore = Depends(api_deps.get_eval_run_store),
) -> dict[str, Any]:
    try:
        return store.get(run_id)
    except Exception as exc:
        raise api_deps.http_error_from_eval_store(exc) from exc


@router.get("/feedback")
async def list_feedback(
    limit: int = Query(100, ge=1, le=500),
    store: FeedbackStore = Depends(api_deps.get_feedback_store),
) -> dict[str, Any]:
    return {"feedback": store.list(limit=limit)}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
async def create_feedback(
    request: FeedbackCreateRequest,
    store: FeedbackStore = Depends(api_deps.get_feedback_store),
) -> dict[str, Any]:
    try:
        feedback = store.save(request.model_dump())
    except Exception as exc:
        raise api_deps.http_error_from_feedback_store(exc) from exc
    return {"feedback": feedback}
