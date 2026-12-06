"""Aggregate ``/api`` router composed from the domain route modules."""
from __future__ import annotations

from fastapi import APIRouter

from aika.api_routes.agent_tasks import router as agent_tasks_router
from aika.api_routes.conversations import router as conversations_router
from aika.api_routes.evaluation import router as evaluation_router
from aika.api_routes.graph import router as graph_router
from aika.api_routes.knowledge import router as knowledge_router
from aika.api_routes.research import router as research_router
from aika.api_routes.system import router as system_router


router = APIRouter(prefix="/api")
for _domain_router in (system_router, evaluation_router, agent_tasks_router, conversations_router,
                       knowledge_router, research_router, graph_router):
    router.include_router(_domain_router)
del _domain_router
