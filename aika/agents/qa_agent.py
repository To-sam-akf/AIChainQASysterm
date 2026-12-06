"""The single QA entry to the LangGraph research runner."""
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from aika.agents.base import BaseAgent
from aika.qa_config import QAConfigurationError, validate_agent_config


class QAAgent(BaseAgent):
    def __init__(self, engine: Any, *, max_steps: int | None = None) -> None:
        self.engine = engine
        self.max_steps = max_steps

    def _runner(self, research_runtime):
        from aika.langgraph_runner import LangGraphAgentRunner
        try:
            validate_agent_config(getattr(self.engine, "enable_agent", True),
                                  getattr(self.engine, "agent_runner", "langgraph"))
        except QAConfigurationError as exc:
            if research_runtime is not None:
                from aika.research_operations import OperationBlocked
                raise OperationBlocked("config_incompatible", str(exc)) from None
            raise
        self.engine.require_ready()
        return LangGraphAgentRunner(
            self.engine, max_steps=self.max_steps if self.max_steps is not None else self.engine.agent_max_steps,
            research_runtime=research_runtime,
        )

    def run(self, question: str, *, conversation_history=None, thinking_enabled=None,
            reasoning_effort=None, research_runtime=None) -> dict[str, Any]:
        return self._runner(research_runtime).run(
            question, conversation_history=conversation_history,
            thinking_enabled=thinking_enabled, reasoning_effort=reasoning_effort,
        )

    def run_stream(self, question: str, *, conversation_history=None, thinking_enabled=None,
                   reasoning_effort=None, research_runtime=None) -> Iterator[dict[str, Any]]:
        yield from self._runner(research_runtime).run_stream(
            question, conversation_history=conversation_history,
            thinking_enabled=thinking_enabled, reasoning_effort=reasoning_effort,
        )
