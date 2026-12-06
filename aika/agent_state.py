"""Shared retrieval and trace DTOs; stable class names and codec fields."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aika.agent_tools import AgentToolCall
from aika.agents.coverage import CoverageReport
from aika.graphrag import GraphRagResult
from aika.rag_index import RagHit
from aika.research_claims import ResearchHit
from aika.semantic_index import SemanticHit


@dataclass
class AgentTraceStep:
    step: int
    phase: str
    thought: str
    action: str
    tool_calls: list[AgentToolCall] = field(default_factory=list)
    observation: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "step": self.step,
            "phase": self.phase,
            "thought": self.thought,
            "action": self.action,
            "tool_calls": [call.to_dict() for call in self.tool_calls],
            "observation": self.observation,
        }


@dataclass
class AgentRetrievalState:
    graph_records: list[dict[str, Any]] = field(default_factory=list)
    rag_hits: list[RagHit] = field(default_factory=list)
    research_hits: list[ResearchHit] = field(default_factory=list)
    semantic_hits: list[SemanticHit] = field(default_factory=list)
    graphrag: GraphRagResult | None = None
    reranker: dict[str, Any] = field(default_factory=dict)
    generated: Any | None = None
    coverage_report: CoverageReport | None = None
