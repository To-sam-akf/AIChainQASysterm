"""Explicit, capped P5 integration against configured services; never run by pytest.

Usage: PYTHONPATH=. .venv/bin/python scripts/verify_p5_integration.py --real --output-dir /tmp/aika-p5-new
Uses existing PostgreSQL data, disables embedding, and writes conversations only
to a new isolated directory. Does not migrate or populate the database.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import threading
import re


async def verify(output, max_http_requests, *, question, task_max_calls, rag_only):
    if rag_only:
        raise ValueError("--rag-only is retired; reproduce the historical P5 run using its frozen code and data in an isolated directory")
    from aika.llm_client import load_dotenv
    load_dotenv()
    os.environ.update(EMBEDDING_MODEL="", EMBEDDING_API_KEY="", QA_GRAPH_BACKEND="csv",
                      QA_DISABLE_POSTGRES="false", LLM_MAX_TOKENS="2048")
    import httpx
    import requests
    from aika import api, api_deps
    from aika.conversation_store import ConversationStore
    from aika.conversation_tasks import runtime
    from aika.knowledge_base import KnowledgeBase
    from aika.qa_engine import QAEngine
    from aika.research_context import ContextBudget

    engine = QAEngine.from_env()
    engine.require_ready()
    if engine.llm_client is None or engine.retrieval_store is None:
        engine.close()
        raise RuntimeError("Required model or PostgreSQL service is unavailable")
    engine.multi_agent_max_llm_calls = min(engine.multi_agent_max_llm_calls, task_max_calls)
    # Deliberate conservative test cap, not a claim about the provider's window.
    engine.research_context_budget = ContextBudget(65536, 4096, 1024, 4096)
    engine.llm_client.timeout = 40
    store = ConversationStore(output / "conversations")
    post = requests.post
    lock = threading.Lock()
    calls = []
    def capped_post(url, *args, **kwargs):
        with lock:
            if len(calls) >= max_http_requests:
                raise RuntimeError("Integration HTTP request cap reached")
            request_record = {"request": len(calls) + 1, "stream": bool(kwargs.get("stream"))}
            calls.append(request_record)
            print(json.dumps(request_record), flush=True)
        response = post(url, *args, **kwargs)
        payload = kwargs.get("json", {})
        content = "\n".join(str(message.get("content") or "") for message in payload.get("messages", []))
        record = {"input_utf8_bytes": len(content.encode("utf-8")),
                  "contains_chinese": bool(re.search(r"[\u4e00-\u9fff]", content)),
                  "contains_table": "|" in content, "contains_long_identifier": bool(re.search(r"[0-9a-f]{32,}", content))}
        if not kwargs.get("stream"):
            try:
                record["usage"] = response.json().get("usage", "unknown")
            except ValueError:
                record["usage"] = "unknown"
        with lock:
            request_record.update(record)
        return response
    service = KnowledgeBase(engine.retrieval_store)
    original_kb = api_deps.knowledge_base
    api_deps.knowledge_base = lambda: service
    api.app.dependency_overrides[api.get_qa_engine] = lambda: engine
    api.app.dependency_overrides[api.get_conversation_store] = lambda: store
    requests.post = capped_post
    report = {"kind": "real_model_postgres_asgi", "browser": False, "embedding": False,
              "max_http_requests": max_http_requests, "context_window_cap": 65536, "count_kind": "estimated",
              "task_max_calls": task_max_calls, "rag_only": rag_only}
    try:
        with engine.retrieval_store.pool.connection() as connection:
            report["rag_chunks"] = connection.execute("SELECT count(*) AS n FROM rag_chunks").fetchone()["n"]
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api.app), base_url="http://local") as client:
            response = await client.post("/api/conversations", json={})
            response.raise_for_status()
            cid = response.json()["id"]
            response = await asyncio.wait_for(client.post(f"/api/conversations/{cid}/messages", json={
                "research_enabled": True, "question": question,
                "thinking_enabled": False, "request_id": "p5-real-first"}), timeout=600)
            response.raise_for_status()
            parent = response.json()["turn"]
            report["first_status"] = parent["status"]
            report["first_outcome"] = parent.get("outcome")
            if parent["status"] != "completed":
                report["failure_reason"] = parent.get("research", {}).get("reason_code", "unknown")
                return report
            original = store.task(cid, parent["task_id"])
            entries = original["research"]["manifest"]
            selection = next((key for key, entry in entries.items() if entry.get("purpose") == "summary"), None)
            if selection is None:
                raise RuntimeError("No verified summary available for selected reuse")
            owner = entries[selection]["plan_item_id"]
            company = next(item["company"] for item in original["research"]["plan"]["items"] if item["id"] == owner)
            response = await asyncio.wait_for(client.post(f"/api/conversations/{cid}/messages", json={
                "research_enabled": True, "question": f"基于选中成果进一步说明{company}已获原文支持的产品业务，保留引用与原资料适用时期。",
                "source_task_id": parent["task_id"], "artifact_ids": [selection],
                "thinking_enabled": False, "request_id": "p5-real-followup"}), timeout=600)
            response.raise_for_status()
            child = response.json()["turn"]
            report["followup_status"] = child["status"]
            report["parent_unchanged"] = store.task(cid, parent["task_id"]) == original
            report["import_provenance_saved"] = bool(child.get("research", {}).get("import_provenance"))
            export = await client.get(f"/api/conversations/{cid}/export?format=json")
            export.raise_for_status()
            report["export_ok"] = True
            report["success"] = child["status"] == "completed" and report["parent_unchanged"] and report["import_provenance_saved"]
        return report
    finally:
        report["http_requests"] = len(calls)
        report["request_metrics"] = calls
        (output / "integration.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        requests.post = post
        api_deps.knowledge_base = original_kb
        api.app.dependency_overrides.clear()
        runtime.shutdown()
        engine.close()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--max-http-requests", type=int, default=24, choices=range(1,25))
    parser.add_argument("--task-max-calls", type=int, default=12, choices=range(1,13))
    parser.add_argument("--rag-only", action="store_true", help="Retired: use the frozen historical P5 version in an isolated directory.")
    parser.add_argument("--question", default="比较中际旭创、新易盛、天孚通信的光模块业务定位，分别列出有原文支持的产品业务及资料缺口。")
    args = parser.parse_args()
    if args.rag_only:
        parser.error("--rag-only is retired; use the frozen historical P5 code/data in an isolated directory")
    args.output_dir.mkdir(parents=True, exist_ok=False)
    try:
        report = asyncio.run(verify(args.output_dir, args.max_http_requests, question=args.question,
                                   task_max_calls=args.task_max_calls, rag_only=args.rag_only))
    except Exception as exc:
        result_path = args.output_dir / "integration.json"
        if not result_path.exists():
            result_path.write_text(json.dumps({"success": False, "failure_stage": "setup",
                "error_type": type(exc).__name__, "http_requests": 0}, indent=2))
        raise
    print(json.dumps(report, ensure_ascii=False), flush=True)
    if not report.get("success"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
