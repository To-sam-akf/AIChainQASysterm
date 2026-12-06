"""Research claim review."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from aika import api_deps
from aika.qa_engine import QAEngine
from aika.research_claims import normalize_claim_review


class ClaimReviewRequest(BaseModel):
    claim_text: str | None = None
    claim_type: str | None = None
    topic: str | None = None
    companies: list[str] | str | None = None
    mechanism: str | None = None
    direction: str | None = None
    horizon: str | None = None
    metric: str | None = None
    value: str | None = None
    unit: str | None = None
    evidence_span: str | None = None
    confidence: str | None = None
    as_of_date: str | None = None
    exposure_level: str | None = None
    review_status: str | None = None
    reviewer_note: str | None = None
    quality_flags: str | None = None
    conflict_group_id: str | None = None


router = APIRouter()


@router.post("/research/claims/{claim_id}/review")
async def review_claim(
    claim_id: str,
    request: ClaimReviewRequest,
    engine: QAEngine = Depends(api_deps.get_qa_engine),
) -> dict[str, Any]:
    updates = request.model_dump(exclude_none=True)
    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No claim updates provided")
    research_memory = getattr(engine, "research_memory", None)
    if research_memory is None or not hasattr(research_memory, "get_claim"):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Research memory is not available")
    try:
        research_memory.get_claim(claim_id)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found") from exc

    review = normalize_claim_review(claim_id, updates, reviewer="frontend")
    try:
        claim = research_memory.review_claim(claim_id, review)
    except KeyError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found") from exc
    return {"claim": claim, "review": review}
