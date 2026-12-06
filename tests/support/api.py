"""Shared api fixtures and helpers; no collected tests."""
from pathlib import Path
from types import SimpleNamespace
import httpx
from aika.api import app, get_agent_task_store, get_conversation_store, get_eval_run_store, get_feedback_store, get_knowledge_graph, get_qa_engine
from aika.agents.store import AgentTaskStore
from aika.conversation_store import ConversationStore
from aika.eval.feedback import FeedbackStore
from aika.eval.store import EvalRunStore
from aika.frontend_data import LocalKnowledgeGraph


class FakeEngine:
    def __init__(self) -> None:
        self.calls = []
        self.status = SimpleNamespace(
            graph_backend="csv",
            neo4j_enabled=False,
            rag_enabled=False,
            embedding_enabled=False,
            llm_enabled=False,
            csv_graph_enabled=True,
            graph_data_dir="",
            graph_error="",
            rag_error="",
            embedding_error="",
            llm_error="",
        )
        self.enable_agent = True
        self.agent_max_steps = 4

    def answer_question(
        self,
        question: str,
        conversation_history: list[dict[str, str]] | None = None,
        *,
        thinking_enabled: bool | None = None,
        reasoning_effort: str | None = None,
    ) -> dict:
        self.calls.append(
            {
                "question": question,
                "history": conversation_history or [],
                "thinking_enabled": thinking_enabled,
                "reasoning_effort": reasoning_effort,
            }
        )
        return {
            "question": question,
            "contextual_question": question,
            "answer": f"回答：{question}",
            "reasoning_content": "",
            "answer_type": "test",
            "plan": {},
            "cypher": "",
            "cypher_params": {},
            "cypher_source": "test",
            "graph_records": [],
            "rag_hits": [],
            "evidence_cards": [],
            "evidence": [],
            "research_outputs": {
                "report": {
                    "title": "测试投研简报",
                    "markdown": "## 核心判断\n测试回答。",
                    "sections": [{"title": "核心判断", "content": "测试回答。"}],
                },
                "evidence_gaps": [{"gap": "缺少真实证据", "priority": "中"}],
                "verification": {
                    "status": "warn",
                    "checks": {},
                    "evidence_gaps": [{"gap": "缺少真实证据", "priority": "中"}],
                    "conflict_groups": [{"conflict_group_id": "conflict_1"}],
                },
            },
            "verification": {
                "status": "warn",
                "checks": {},
                "evidence_gaps": [{"gap": "缺少真实证据", "priority": "中"}],
                "conflict_groups": [{"conflict_group_id": "conflict_1"}],
            },
            "subgraph": [],
            "diagnostics": {"agent_trace": []},
            "errors": [],
        }


def make_test_client(tmp_path: Path, engine: FakeEngine) -> httpx.AsyncClient:
    graph = LocalKnowledgeGraph(
        entities=[
            {"type": "Company", "name": "浪潮信息", "normalized_name": "浪潮信息"},
            {"type": "Report", "name": "报告", "normalized_name": "report"},
        ],
        relations=[
            {
                "head_type": "Company",
                "head_name": "浪潮信息",
                "relation": "HAS_PRODUCT",
                "tail_type": "Product",
                "tail_name": "AI服务器",
                "evidence": "浪潮信息布局AI服务器。",
            }
        ],
    )
    async def override_store() -> ConversationStore:
        return ConversationStore(tmp_path)

    async def override_agent_store() -> AgentTaskStore:
        return AgentTaskStore(tmp_path / "agent_tasks")

    async def override_eval_run_store() -> EvalRunStore:
        return EvalRunStore(tmp_path / "eval_runs")

    async def override_feedback_store() -> FeedbackStore:
        return FeedbackStore(tmp_path / "feedback")

    async def override_engine() -> FakeEngine:
        return engine

    engine.csv_graph = graph

    async def override_graph() -> LocalKnowledgeGraph:
        return graph

    app.dependency_overrides[get_conversation_store] = override_store
    app.dependency_overrides[get_agent_task_store] = override_agent_store
    app.dependency_overrides[get_eval_run_store] = override_eval_run_store
    app.dependency_overrides[get_feedback_store] = override_feedback_store
    app.dependency_overrides[get_qa_engine] = override_engine
    app.dependency_overrides[get_knowledge_graph] = override_graph
    transport = httpx.ASGITransport(app=app)
    return httpx.AsyncClient(transport=transport, base_url="http://testserver")
