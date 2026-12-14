from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from aika.api import (
    app,
    get_agent_task_store,
    get_conversation_store,
    get_eval_run_store,
    get_feedback_store,
    get_knowledge_graph,
    get_qa_engine,
)
from aika.agents.store import AgentTaskStore
from aika.conversation_store import ConversationStore
from aika.eval.feedback import FeedbackStore
from aika.eval.store import EvalRunStore
from aika.frontend_data import LocalKnowledgeGraph
from aika.research_claims import ResearchMemory


from tests.support.api import FakeEngine, make_test_client


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.mark.anyio
async def test_api_conversation_lifecycle_and_multiturn_history(tmp_path: Path) -> None:
    engine = FakeEngine()
    client = make_test_client(tmp_path, engine)
    try:
        created = await client.post("/api/conversations", json={"title": ""})
        assert created.status_code == 201
        conversation_id = created.json()["id"]

        first = await client.post(
            f"/api/conversations/{conversation_id}/messages",
            json={"research_enabled": True, "question": "中际旭创和新易盛在光模块业务上的差异是什么？", "thinking_enabled": False},
        )
        assert first.status_code == 200
        assert first.json()["conversation"]["turns"][0]["answer"].startswith("回答：")
        assert first.json()["turn"]["result"]["verification"]["status"] == "warn"

        second = await client.post(
            f"/api/conversations/{conversation_id}/messages",
            json={"research_enabled": True, "question": "继续说它们的主要风险", "thinking_enabled": True, "reasoning_effort": "medium"},
        )
        assert second.status_code == 200
        assert engine.calls[1]["history"] == [
            {"role": "user", "content": "中际旭创和新易盛在光模块业务上的差异是什么？"},
            {"role": "assistant", "content": "回答：中际旭创和新易盛在光模块业务上的差异是什么？"},
        ]
        assert engine.calls[1]["thinking_enabled"] is True
        assert engine.calls[1]["reasoning_effort"] == "medium"

        fetched = await client.get(f"/api/conversations/{conversation_id}")
        assert fetched.status_code == 200
        assert len(fetched.json()["turns"]) == 2

        renamed = await client.patch(f"/api/conversations/{conversation_id}", json={"title": "光模块比较"})
        assert renamed.status_code == 200
        assert renamed.json()["title"] == "光模块比较"

        listed = await client.get("/api/conversations")
        assert listed.status_code == 200
        assert listed.json()["conversations"][0]["turn_count"] == 2

        exported = await client.get(f"/api/conversations/{conversation_id}/export?format=md")
        assert exported.status_code == 200
        assert "继续说它们的主要风险" in exported.text

        deleted = await client.delete(f"/api/conversations/{conversation_id}")
        assert deleted.status_code == 204
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_api_rejects_empty_question_and_missing_conversation(tmp_path: Path) -> None:
    engine = FakeEngine()
    client = make_test_client(tmp_path, engine)
    try:
        empty = await client.post("/api/conversations/missing/messages", json={"research_enabled": True, "question": "   "})
        missing = await client.get("/api/conversations/missing")

        assert empty.status_code == 400
        assert missing.status_code == 404
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_api_status_and_graph_endpoints(tmp_path: Path) -> None:
    engine = FakeEngine()
    client = make_test_client(tmp_path, engine)
    try:
        status_response = await client.get("/api/status")
        summary_response = await client.get("/api/graph/summary")
        subgraph_response = await client.get("/api/graph/subgraph")

        assert status_response.status_code == 200
        assert status_response.json()["stats"]["companies"] == 1
        assert status_response.json()["embedding_enabled"] is False
        assert status_response.json()["errors"]["embedding"] == ""
        assert status_response.json()["settings"]["agent_enabled"] is True
        assert status_response.json()["settings"]["agent_max_steps"] == 4
        assert summary_response.json()["relation_options"]["拥有产品"] == "HAS_PRODUCT"
        assert "<svg" in subgraph_response.json()["svg"]
        search = await client.get("/api/graph/entities", params={"q": "浪潮"})
        node = search.json()["items"][0]
        assert node["name"] == "浪潮信息"
        neighbors = await client.get(f"/api/graph/entities/{node['id']}/neighbors", params={"limit": 1})
        assert neighbors.json()["total"] == 1
        edge = neighbors.json()["items"][0]
        assert edge["evidence"] == "浪潮信息布局AI服务器。"
        reverse = await client.get(f"/api/graph/entities/{edge['target_id']}/neighbors")
        assert reverse.json()["total"] == 1
        filtered = await client.get(f"/api/graph/entities/{node['id']}/neighbors", params={"relation_type": "USES_TECHNOLOGY"})
        assert filtered.json()["total"] == 0
        invalid = await client.get("/api/graph/entities/invalid/neighbors")
        assert invalid.status_code == 400
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_api_eval_runs_and_feedback_endpoints(tmp_path: Path) -> None:
    engine = FakeEngine()
    EvalRunStore(tmp_path / "eval_runs").save(
        {
            "run_id": "eval_api_test",
            "created_at": "2026-01-01T00:00:00",
            "dataset": {"name": "qa_benchmark_v1.jsonl", "hash": "abc123"},
            "summary": {
                "cases": 1,
                "passed": 1,
                "failed": 0,
                "overall_score": 0.9,
                "metrics": {"claim_recall@k": 1.0, "evidence_precision@k": 0.8},
            },
            "category_scores": [],
            "failed_examples": [],
            "results": [{"case_id": "case_1"}],
        }
    )
    client = make_test_client(tmp_path, engine)
    try:
        listed_runs = await client.get("/api/eval/runs")
        fetched_run = await client.get("/api/eval/runs/eval_api_test")
        feedback = await client.post(
            "/api/feedback",
            json={
                "conversation_id": "conv_1",
                "turn_index": 0,
                "question": "液冷有哪些证据？",
                "answer_hash": "abcd",
                "helpful": True,
                "evidence_supported": True,
                "missing_answer": False,
                "human_score": 5,
                "note": "证据清楚",
                "citation_ids": ["E1"],
            },
        )
        listed_feedback = await client.get("/api/feedback")
        invalid_feedback = await client.post(
            "/api/feedback",
            json={"research_enabled": True, "question": "液冷有哪些证据？", "citation_ids": []},
        )

        assert listed_runs.status_code == 200
        assert listed_runs.json()["runs"][0]["run_id"] == "eval_api_test"
        assert fetched_run.status_code == 200
        assert fetched_run.json()["results"][0]["case_id"] == "case_1"
        assert feedback.status_code == 201
        assert feedback.json()["feedback"]["human_score"] == 5
        assert listed_feedback.json()["feedback"][0]["citation_ids"] == ["E1"]
        assert invalid_feedback.status_code == 400
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_api_agent_task_lifecycle_and_export(tmp_path: Path) -> None:
    engine = FakeEngine()
    client = make_test_client(tmp_path, engine)
    try:
        task_types = ["research_brief", "company_compare", "company_profile", "risk_review", "evidence_gap_audit"]
        tasks = []
        for task_type in task_types:
            created = await client.post(
                "/api/agent/tasks",
                json={"task_type": task_type, "goal": f"{task_type} 液冷产业链", "thinking_enabled": False},
            )
            assert created.status_code == 201
            task = created.json()["task"]
            tasks.append(task)
            assert task["status"] == "completed"
            assert task["task_type"] == task_type
            assert task["final_outputs"]["task_type"] == task_type
            assert task["research_outputs"]["task_outputs"]["schema_type"] == task_type
            assert task["final_outputs"]["report_title"] == "测试投研简报"
            assert task["final_outputs"]["evidence_gap_count"] == 1
            assert task["final_outputs"]["verification_status"] == "warn"
            assert task["final_outputs"]["conflict_group_count"] == 1
        task = tasks[0]
        assert "投研简报" in engine.calls[0]["question"]

        listed = await client.get("/api/agent/tasks")
        assert listed.status_code == 200
        assert listed.json()["tasks"][0]["task_id"] in {item["task_id"] for item in tasks}

        fetched = await client.get(f"/api/agent/tasks/{task['task_id']}")
        assert fetched.status_code == 200
        assert fetched.json()["task_id"] == task["task_id"]

        exported_md = await client.get(f"/api/agent/tasks/{task['task_id']}/export?format=md")
        exported_json = await client.get(f"/api/agent/tasks/{task['task_id']}/export?format=json")
        assert exported_md.status_code == 200
        assert "测试投研简报" in exported_md.text
        assert exported_json.status_code == 200
        assert exported_json.json()["task_id"] == task["task_id"]
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_api_reviews_claim_through_research_store(tmp_path: Path) -> None:
    engine = FakeEngine()
    engine.research_memory = ResearchMemory(
        claims=[
            {
                "claim_id": "c1",
                "claim_type": "company_exposure",
                "topic": "液冷",
                "claim_text": "英维克 对 液冷 的公司敞口为 direct。",
                "companies": ["英维克"],
                "evidence_span": "英维克提供液冷产品。",
                "confidence": "0.80",
                "exposure_level": "direct",
                "review_status": "auto",
            }
        ],
        dossiers=[],
    )
    client = make_test_client(tmp_path / "store", engine)
    try:
        response = await client.post(
            "/api/research/claims/c1/review",
            json={
                "claim_text": "英维克 对 液冷 的公司敞口为 core：端到端液冷产品覆盖。",
                "exposure_level": "core",
                "review_status": "revised",
                "reviewer_note": "人工确认其为核心液冷标的。",
            },
        )

        assert response.status_code == 200
        assert response.json()["claim"]["exposure_level"] == "core"
        assert response.json()["review"]["reviewer"] == "frontend"
        assert engine.research_memory.get_claim("c1")["review_status"] == "revised"
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_conversation_pin_api_preserves_title_and_order(tmp_path: Path) -> None:
    async with make_test_client(tmp_path, FakeEngine()) as client:
        first = (await client.post('/api/conversations', json={'title': '第一份'})).json()
        second = (await client.post('/api/conversations', json={'title': '第二份'})).json()
        response = await client.patch(f"/api/conversations/{first['id']}/pin", json={'pinned': True})
        assert response.status_code == 200
        assert response.json()['pinned'] is True
        assert response.json()['title'] == '第一份'
        items = (await client.get('/api/conversations')).json()['conversations']
        assert items[0]['id'] == first['id'] and items[0]['pinned'] is True
        assert (await client.patch(f"/api/conversations/{first['id']}/pin", json={'pinned': False})).json()['pinned'] is False
        assert (await client.patch('/api/conversations/missing/pin', json={'pinned': True})).status_code == 404
        assert (await client.patch(f"/api/conversations/{second['id']}/pin", json={'pinned': {'invalid': True}})).status_code == 422


@pytest.mark.anyio
async def test_missing_research_services_block_sync_stream_and_independent_tasks(tmp_path):
    from aika.qa_engine import QAEngine
    engine = QAEngine(data_version="offline-fixture-v1", mode="research")
    client = make_test_client(tmp_path, engine)
    try:
        cid = (await client.post("/api/conversations", json={})).json()["id"]
        for path, body in (
            (f"/api/conversations/{cid}/messages", {"research_enabled": True, "question": "浪潮信息有哪些产品？"}),
            (f"/api/conversations/{cid}/messages/stream", {"research_enabled": True, "question": "浪潮信息有哪些产品？"}),
            ("/api/agent/tasks", {"goal": "液冷产业链", "task_type": "research_brief"}),
        ):
            response = await client.post(path, json=body)
            assert response.status_code == 503, response.text
            assert response.json()["detail"]["reason_code"] == "service_unavailable"
        assert not (await client.get(f"/api/conversations/{cid}")).json()["turns"]
        assert not (await client.get("/api/agent/tasks")).json()["tasks"]
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_neo4j_status_does_not_require_csv_or_construct_research_clients(tmp_path, monkeypatch):
    from aika import api, api_deps
    from aika.qa_config import QAConfig
    from aika.qa_engine import QAEngine
    config = QAConfig.from_env(environment={"QA_GRAPH_BACKEND": "neo4j", "KG_DATA_DIR": str(tmp_path / "missing"),
        "QA_DISABLE_POSTGRES": "true"})
    engine = QAEngine.from_env(config=config)
    async def configured():
        return engine
    app.dependency_overrides[get_qa_engine] = configured
    monkeypatch.setattr(api_deps, "_cached_knowledge_graph", lambda: pytest.fail("status requested CSV"))
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
    try:
        response = await client.get("/api/status")
        assert response.status_code == 200
        assert response.json()["graph_backend"] == "neo4j"
        assert response.json()["stats"]["graph_source"] is None
        assert response.json()["runtime"]["capabilities"]["llm"]["state"] == "not_checked"
        assert engine.llm_client is engine.graph_client is engine.retrieval_store is None
    finally:
        await client.aclose()
        app.dependency_overrides.clear()


def test_api_route_table_and_domain_modules_are_stable():
    from aika import api
    expected = {
        ("GET", "/api/status"),
        ("GET", "/api/examples"),
        ("GET", "/api/investment/companies"),
        ("GET", "/api/eval/runs"),
        ("GET", "/api/eval/runs/{run_id}"),
        ("GET", "/api/feedback"),
        ("POST", "/api/feedback"),
        ("GET", "/api/agent/tasks"),
        ("POST", "/api/agent/tasks"),
        ("GET", "/api/agent/tasks/{task_id}"),
        ("GET", "/api/agent/tasks/{task_id}/export"),
        ("GET", "/api/conversations"),
        ("POST", "/api/conversations"),
        ("GET", "/api/conversations/{conversation_id}"),
        ("PATCH", "/api/conversations/{conversation_id}"),
        ("DELETE", "/api/conversations/{conversation_id}"),
        ("PATCH", "/api/conversations/{conversation_id}/pin"),
        ("GET", "/api/agent/roles"),
        ("POST", "/api/conversations/{conversation_id}/messages"),
        ("POST", "/api/conversations/{conversation_id}/messages/stream"),
        ("GET", "/api/conversations/{conversation_id}/tasks/{task_id}/events"),
        ("GET", "/api/conversations/{conversation_id}/tasks/{task_id}/research"),
        ("GET", "/api/conversations/{conversation_id}/tasks/{task_id}/artifacts/{artifact_id}"),
        ("POST", "/api/conversations/{conversation_id}/tasks/{task_id}/resume"),
        ("POST", "/api/conversations/{conversation_id}/tasks/{task_id}/cancel"),
        ("GET", "/api/conversations/{conversation_id}/export"),
        ("GET", "/api/knowledge/documents"),
        ("POST", "/api/knowledge/documents"),
        ("GET", "/api/knowledge/documents/{document_id}"),
        ("PATCH", "/api/knowledge/documents/{document_id}"),
        ("POST", "/api/knowledge/documents/{document_id}/retry"),
        ("GET", "/api/knowledge/documents/{document_id}/graph"),
        ("POST", "/api/knowledge/documents/{document_id}/graph"),
        ("GET", "/api/knowledge/documents/{document_id}/graph/candidates"),
        ("POST", "/api/knowledge/documents/{document_id}/graph/review"),
        ("DELETE", "/api/knowledge/documents/{document_id}"),
        ("GET", "/api/graph/summary"),
        ("GET", "/api/graph/subgraph"),
        ("GET", "/api/graph/entities"),
        ("GET", "/api/graph/entities/{node_id}/neighbors"),
        ("POST", "/api/research/claims/{claim_id}/review"),
    }
    pairs = [
        (method, route.path)
        for route in app.routes
        if getattr(route, "path", "").startswith("/api")
        for method in getattr(route, "methods", set()) or set()
    ]
    assert len(pairs) == len(expected) == 41
    assert set(pairs) == expected
    assert api.api_status.__module__ == "aika.api_routes.system"
    assert api.append_message.__module__ == "aika.api_routes.conversations"
    assert api.list_knowledge_documents.__module__ == "aika.api_routes.knowledge"
    assert api.graph_summary.__module__ == "aika.api_routes.graph"
    assert api.create_agent_task.__module__ == "aika.api_routes.agent_tasks"
    assert api.list_eval_runs.__module__ == "aika.api_routes.evaluation"
    assert api.review_claim.__module__ == "aika.api_routes.research"
