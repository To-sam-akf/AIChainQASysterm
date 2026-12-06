"""Dynamic knowledge document management."""
from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel

from aika import api_deps


class KnowledgeCreateRequest(BaseModel):
    kind: str
    content: str
    title: str = ""
    filename: str = ""
    duplicate_action: str = "check"
    document_id: str | None = None


class KnowledgeUpdateRequest(BaseModel):
    title: str
    tags: list[str] = []
    topic: str = ""
    company: str = ""


router = APIRouter()


@router.get("/knowledge/documents")
def list_knowledge_documents(q: str = "", service=Depends(api_deps.knowledge_base)):
    return {"documents": service.list(q)}


@router.post("/knowledge/documents", status_code=201)
def create_knowledge_document(request: KnowledgeCreateRequest, service=Depends(api_deps.knowledge_base)):
    try:
        if request.duplicate_action not in ("check", "version"):
            raise ValueError("无效的重复处理方式")
        from aika.knowledge_base import MAX_BYTES
        if len(request.content) > (MAX_BYTES * 4 // 3 + 8 if request.kind == "pdf" else MAX_BYTES):
            raise ValueError("内容超过大小限制")
        content = base64.b64decode(request.content, validate=True) if request.kind == "pdf" else request.content
        return service.create(request.kind, content, request.title, request.filename, request.duplicate_action, request.document_id)
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc


@router.get("/knowledge/documents/{document_id}")
def get_knowledge_document(document_id: str, version: int | None = Query(None, ge=1), service=Depends(api_deps.knowledge_base)):
    try:
        return service.get(document_id, version=version)
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc


@router.patch("/knowledge/documents/{document_id}")
def update_knowledge_document(document_id: str, request: KnowledgeUpdateRequest, service=Depends(api_deps.knowledge_base)):
    try:
        if not request.title.strip():
            raise ValueError("标题不能为空")
        return service.update(document_id, request.title.strip(), request.tags, request.topic, request.company)
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc


@router.post("/knowledge/documents/{document_id}/retry")
def retry_knowledge_document(document_id: str, service=Depends(api_deps.knowledge_base)):
    try:
        return service.retry(document_id)
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc


@router.delete("/knowledge/documents/{document_id}", status_code=204)
def delete_knowledge_document(document_id: str, service=Depends(api_deps.knowledge_base)):
    try:
        service.delete(document_id)
        return Response(status_code=204)
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc
