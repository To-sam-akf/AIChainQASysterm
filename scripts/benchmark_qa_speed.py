#!/usr/bin/env python3
"""Benchmark PostgreSQL QA retrieval speed without remote LLM latency."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR))

from aika.curated_graph import DEFAULT_CURATED_DIR
from aika.frontend_data import LocalKnowledgeGraph
from aika.llm_client import load_dotenv
from aika.postgres_retrieval import PostgresRagIndex, PostgresResearchMemory, PostgresRetrievalStore
from aika.qa_engine import QAEngine
from aika.question_planner import heuristic_plan_question


QUESTIONS = [
    "液冷产业链有哪些上市公司，各自处于什么环节？",
    "中际旭创和新易盛在光模块业务上的差异是什么？",
    "AI算力产业链当前最大的瓶颈是什么？",
]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Benchmark CSV graph + PostgreSQL retrieval speed.")
    parser.add_argument("--kg-dir", type=Path, default=DEFAULT_CURATED_DIR)
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--json", action="store_true", help="Print JSON lines instead of a compact table.")
    return parser


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()
    graph = LocalKnowledgeGraph.from_dir(args.kg_dir)
    retrieval_store = PostgresRetrievalStore.from_env(require_semantic=False)
    retrieval_store.ensure_ready(require_semantic=False)
    engine = QAEngine(
        csv_graph=graph,
        rag_index=PostgresRagIndex(retrieval_store),
        research_memory=PostgresResearchMemory(retrieval_store),
        retrieval_store=retrieval_store,
        llm_client=None,
        enable_llm_cypher=False,
        enable_llm_planner=False,
    )

    rows = []
    try:
        for question in QUESTIONS:
            for run in range(1, max(args.repeat, 1) + 1):
                started_at = time.perf_counter()
                # Explicit retrieval-only diagnostic; no research report/model generation.
                timings = {}
                plan = heuristic_plan_question(question)
                errors = []
                began = time.perf_counter()
                generated = engine.generate_display_cypher(question, plan, errors, {}, None)
                graph_rows = engine.query_graph(generated, plan, errors)
                timings["graph"] = round((time.perf_counter() - began) * 1000, 2)
                began = time.perf_counter()
                rag_hits = engine.search_rag(question, plan, errors)
                timings["rag"] = round((time.perf_counter() - began) * 1000, 2)
                research_hits = engine.search_research(question, plan, errors)
                elapsed_ms = round((time.perf_counter() - started_at) * 1000, 2)
                rows.append(
                    {
                        "run": run,
                        "benchmark_mode": "retrieval_only_v1",
                        "question": question,
                        "elapsed_ms": elapsed_ms,
                        "graph_ms": timings.get("graph", 0),
                        "rag_ms": timings.get("rag", 0),
                        "total_ms": elapsed_ms,
                        "graph_records": len(graph_rows),
                        "rag_hits": len(rag_hits),
                        "llm_calls": 0,
                    }
                )
    finally:
        engine.close()

    if args.json:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False))
        return 0

    for row in rows:
        print(
            f"run={row['run']} total={row['total_ms']:>7}ms graph={row['graph_ms']:>6}ms "
            f"rag={row['rag_ms']:>6}ms llm={row['llm_calls']} q={row['question']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
