"""Dynamic knowledge document management."""
from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, Field

from aika import api_deps


class KnowledgeCreateRequest(BaseModel):
    kind: str
    content: str
    title: str = ""
    filename: str = ""
    duplicate_action: str = "check"
    document_id: str | None = None
    graph_requested: bool = False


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
        options = {'graph_requested': True} if request.graph_requested else {}
        return service.create(request.kind, content, request.title, request.filename, request.duplicate_action, request.document_id, **options)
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


class KnowledgeGraphRequest(BaseModel):
    version: int = Field(ge=1)


def _graph_service(service):
    from fastapi import HTTPException
    graph = getattr(service, 'graph_service', None)
    if graph is None or getattr(service, "graph_recovery_error", False) is True:
        raise HTTPException(status_code=503, detail={'code': 'graph_not_configured',
                                                   'message': '图谱处理未配置，原文检索状态不受影响'})
    return graph


@router.get('/knowledge/documents/{document_id}/graph')
def get_knowledge_graph(document_id: str, version: int = Query(..., ge=1),
                        service=Depends(api_deps.knowledge_base)):
    try:
        service.get(document_id, version=version)
        return _graph_service(service).status(document_id, version)
    except Exception as exc:
        from fastapi import HTTPException
        if isinstance(exc, HTTPException):
            raise
        raise api_deps.knowledge_error(exc) from exc


@router.post('/knowledge/documents/{document_id}/graph', status_code=202)
def request_knowledge_graph(document_id: str, request: KnowledgeGraphRequest,
                            service=Depends(api_deps.knowledge_base)):
    from aika.dynamic_graph_service import GraphServiceUnavailable
    from fastapi import HTTPException
    try:
        service.get(document_id, version=request.version)
        return _graph_service(service).request(document_id, request.version)
    except GraphServiceUnavailable:
        raise HTTPException(status_code=503, detail={'code': 'graph_worker_unavailable'},
                            headers={'Retry-After': '5'}) from None
    except Exception as exc:
        if isinstance(exc, HTTPException):
            raise
        raise api_deps.knowledge_error(exc) from exc


class KnowledgeGraphReviewRequest(BaseModel):
    version: int = Field(ge=1)
    evidence_id: str = Field(min_length=1)
    assertion_id: str = Field(min_length=1)
    expected_status: str
    status: str
    actor: str = Field(min_length=1, max_length=100)
    reason: str = Field(min_length=1, max_length=1000)


@router.get('/knowledge/documents/{document_id}/graph/candidates')
def get_graph_candidates(document_id: str, version: int = Query(..., ge=1),
                          service=Depends(api_deps.knowledge_base)):
    try:
        service.get(document_id, version=version)
        return {'candidates': _graph_service(service).candidates(document_id, version)}
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc


@router.post('/knowledge/documents/{document_id}/graph/review')
def review_graph_candidate(document_id: str, request: KnowledgeGraphReviewRequest,
                            service=Depends(api_deps.knowledge_base)):
    from aika.dynamic_graph_service import GraphServiceUnavailable
    from aika.dynamic_graph_store import GraphTaskConflict
    from fastapi import HTTPException
    try:
        service.get(document_id, version=request.version)
        values = request.model_dump()
        version = values.pop('version')
        return _graph_service(service).review(document_id, version, **values)
    except (GraphTaskConflict, GraphServiceUnavailable):
        raise HTTPException(status_code=409, detail='图谱状态已变化，请刷新后重试') from None
    except Exception as exc:
        raise api_deps.knowledge_error(exc) from exc
