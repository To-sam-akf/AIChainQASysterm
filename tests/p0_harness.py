"""Offline P0 baseline adapters and independent scoring, never a resume engine.

Run with ``python -m tests.p0_harness --output-dir /tmp/aika-p1-new``.
The destination must not exist. Frozen inputs are copied there before execution.
"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import re
import shutil
import threading
import time
from unittest.mock import patch

from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.data_config import Company
from aika.domain_lexicon import CompanyLookup
from aika.extraction_schema import normalize_name
from aika.qa_engine import QAEngine
from aika.rag_index import RagHit


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "p0_three_company"


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def validate_fixture(directory):
    manifest = read_json(directory / "manifest.json")
    for name, expected in manifest["files"].items():
        actual = hashlib.sha256((directory / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Frozen fixture hash mismatch: {name}")
    for document in read_json(directory / "corpus.json"):
        if hashlib.sha256(document["text"].encode()).hexdigest() != document["sha256"]:
            raise ValueError(f"Source text hash mismatch: {document['source_id']}")
    return manifest


@contextmanager
def offline_scope(directory):
    """No .env clients, real stores, sockets or DNS, including in worker threads."""
    def forbidden(*args, **kwargs):
        raise AssertionError("P0 baseline must not access the network")

    with ExitStack() as stack:
        stack.enter_context(patch.dict("os.environ", {
            "TEST_DATABASE_URL": "", "DATABASE_URL": "", "LLM_API_KEY": "",
            "EMBEDDING_API_KEY": "", "EMBEDDING_MODEL": "",
            "QA_MODE": "demo", "QA_DISABLE_POSTGRES": "true", "QA_GRAPH_BACKEND": "csv",
            "AIKA_HOME": str(directory / "mcp-home"),
            "AGENT_TASK_DIR": str(directory / "agent-tasks"),
        }))
        for target in ("socket.socket.connect", "socket.socket.connect_ex",
                       "socket.create_connection", "socket.getaddrinfo"):
            stack.enter_context(patch(target, side_effect=forbidden))
        yield


@contextmanager
def synthetic_companies(config):
    companies = tuple(Company(company=row["company"], stock_code="", market="SYNTHETIC",
                              chain_segment=row["segment"], notes="虚构测试公司")
                      for row in config["companies"])
    lookup = CompanyLookup(
        companies=companies,
        canonical_by_norm={normalize_name(c.company, "Company"): c.company for c in companies},
        segment_by_company={c.company: c.chain_segment for c in companies},
        aliases_by_company={c.company: (c.company,) for c in companies},
    )
    with ExitStack() as stack:
        # Patch imported aliases too, and restore them without touching global caches.
        for module in ("domain_lexicon", "question_planner", "curated_graph", "research_claims"):
            stack.enter_context(patch(f"aika.{module}.company_lookup", return_value=lookup))
        yield


class FixtureRagIndex:
    def __init__(self, directory):
        self.config = read_json(directory / "config.json")
        self.documents = read_json(directory / "corpus.json")
        self.calls = []
        self._lock = threading.Lock()

    def search(self, question, *, top_k, filters):
        # Only a query scoped to ONE company and a metric can expose its appendix.
        names = [row["company"] for row in self.config["companies"]]
        scoped = filters.get("companies") or ([filters["company"]] if filters.get("company") else [])
        mentioned = [name for name in names if name in question]
        targeted = scoped or mentioned
        metric_query = len(targeted) == 1 and any(term in question for term in ("收入", "指标", "营收"))
        documents = [d for d in self.documents
                     if d["published_at"] <= self.config["cutoff"]
                     and d["period"] == self.config["period"]
                     and (not scoped or d["company"] in scoped)
                     and (d["visibility"] == "initial"
                          or metric_query and d["company"] == targeted[0])][:top_k]
        with self._lock:
            self.calls.append({"query": question, "filters": dict(filters),
                               "source_ids": [d["source_id"] for d in documents]})
        return [RagHit(chunk_id=d["source_id"], report_id=d["source_id"],
                       source_title=d["source_title"], source_tier=d["source_tier"],
                       source_type=d["source_type"], page=d["page"], section=d["section"],
                       content_type="text", table_id="", company=d["company"],
                       text=d["text"], snippet=d["text"], score=10.0, published_at=d["published_at"], period=d["period"])
                for d in documents]


class EmptyGraph:
    """Explicitly empty graph adapter; not a test of CSV/Neo4j retrieval quality."""
    def run_read_query(self, cypher, params, *, limit):
        return []


class EmptyResearch:
    """Explicitly empty Claim adapter; authoritative fixture originals are RAG."""
    def search(self, question, plan, *, limit):
        return []


class ScriptedLLM:
    """Input-driven echo model; has no corpus/expected-file access or sampling.

    The review intentionally supplies no oracle gaps. This exposes the current
    deterministic coverage granularity rather than compensating for it.
    """
    model_id = "p0-scripted-v1"

    def __init__(self):
        self.calls = []
        self._lock = threading.Lock()

    def _record(self, method, system_prompt, user_prompt, temperature):
        with self._lock:
            self.calls.append({"method": method, "system_prompt": system_prompt,
                               "user_prompt": user_prompt, "requested_temperature": temperature})

    def chat_json(self, *, system_prompt, user_prompt, temperature=0.0, **kwargs):
        self._record("chat_json", system_prompt, user_prompt, temperature)
        payload = json.loads(user_prompt)
        if "中心调度 Agent" in system_prompt:
            return {"assignments": [{"agent_type": agent, "query": payload["question"],
                                      "filters": {}, "coverage_goals": payload["required_coverage"]}
                                     for agent in payload["available_agents"]
                                     if agent in {"graph", "rag", "research"}]}
        if "查询 Agent" in system_prompt:
            return {"query": payload["question"], "filters": {}}
        if "证据审核 Agent" in system_prompt:
            return {"accepted_ids": [c["candidate_id"] for c in payload["candidates"]],
                    "rejected_ids": [], "missing_coverage": [], "conflicts": []}
        if "证据归纳 Agent" in system_prompt:
            return {"cards": [{"candidate_ids": [c["candidate_id"]], "title": c["title"],
                               "reason": "保留实际召回原文"} for c in payload["candidates"]]}
        raise AssertionError("Unexpected scripted model stage")

    def chat_text(self, *, system_prompt, user_prompt, temperature=0.0, **kwargs):
        self._record("chat_text", system_prompt, user_prompt, temperature)
        payload = json.loads(user_prompt[user_prompt.index("{"):])
        cards = payload["evidence_cards"]
        lines = ["基于当前证据的比较（合成资料）："]
        for company in payload["question_plan"]["companies"]:
            selected = [card for card in cards if card["company"] == company]
            lines.extend(f"{card['evidence']} [{card['citation_id']}]" for card in selected)
            text = "".join(card["evidence"] for card in selected)
            if "合并营业收入" not in text:
                lines.append(f"{company}：当前证据缺少指定时期合并营业收入，需补检。")
            if "风险披露：" not in text:
                lines.append(f"{company}：未检索到指定时期的风险披露，不据此断定风险不存在。")
        return "\n\n".join(lines)


def score_evidence(cards, directory):
    """Oracle reads expected.json only AFTER generation, outside model/retriever."""
    expected = read_json(directory / "expected.json")
    config = read_json(directory / "config.json")
    documents = read_json(directory / "corpus.json")
    selected, invalid = [], []
    for card in cards:
        document = next((d for d in documents if d["source_title"] == card["source"]
                         and d["page"] == card["page"] and d["company"] == card["company"]
                         and d["text"] == card["evidence"]), None)
        if document is None or document["published_at"] > config["cutoff"] or document["period"] != config["period"]:
            invalid.append(card["citation_id"])
        else:
            selected.append(document)
    cells = []
    for company, facts in expected["companies"].items():
        for dimension in expected["dimensions"]:
            fact = facts[dimension]
            token = f"{fact['period']}年度{fact['scope']}{fact['value']}{fact['unit']}" if isinstance(fact, dict) else fact
            sources = [d["source_id"] for d in selected
                       if d["company"] == company and dimension in d["facets"] and token and token in d["text"]]
            cells.append({"cell": f"{company}/{dimension}", "covered": bool(sources), "sources": sorted(set(sources))})
    return {"covered_cells": sum(cell["covered"] for cell in cells), "total_cells": expected["total_cells"],
            "missing": [cell["cell"] for cell in cells if not cell["covered"]],
            "invalid_citations": invalid, "cells": cells}


def score_answer(answer, cards, directory):
    """Check citation/number attribution and explicit gaps, not prose quality."""
    config = read_json(directory / "config.json")
    by_id = {card["citation_id"]: card for card in cards}
    cited = set(re.findall(r"\[(E\d+)\]", answer))
    issues = [f"unknown_citation:{cid}" for cid in sorted(cited - by_id.keys())]
    number_pattern = r"(?:20\d{2}|\d+(?:\.\d+)?(?:亿元|万元|%))"
    for paragraph in answer.split("\n\n"):
        ids = re.findall(r"\[(E\d+)\]", paragraph)
        references = [by_id[cid] for cid in ids if cid in by_id]
        if not references:
            if re.search(number_pattern, paragraph):
                issues.append("uncited_numeric_statement")
            continue
        source_text = "\n".join(card["evidence"] for card in references)
        numbers = re.findall(number_pattern, re.sub(r"\[E\d+\]", "", paragraph))
        if set(numbers) - set(re.findall(number_pattern, source_text)):
            issues.append("unsupported_number_period_or_unit")
        mentioned = {c["company"] for c in config["companies"] if c["company"] in paragraph}
        if mentioned - {card["company"] for card in references}:
            issues.append("citation_company_mismatch")
    evidence = score_evidence(cards, directory)
    labels = {"revenue": "合并营业收入", "risk": "风险披露"}
    for cell in evidence["missing"]:
        company, dimension = cell.split("/")
        if dimension not in labels:
            continue
        if not any(company in p and labels[dimension] in p
                   and any(term in p for term in ("缺少", "未检索到", "证据不足"))
                   for p in answer.split("\n\n")):
            issues.append(f"unreported_gap:{cell}")
    if any(term in answer for term in ("没有风险", "不存在风险", "无风险")):
        issues.append("absence_misrepresented_as_no_risk")
    return {"issues": sorted(set(issues)), "cited_ids": sorted(cited),
            "scope": "synthetic citation, attribution and explicit-gap checks only"}


def wait_for_task(store, cid, tid, timeout=30):
    # Durable graph commits fsync many objects; this is a completion deadline,
    # not a latency benchmark or an extension of any model/query budget.
    deadline = time.monotonic() + timeout
    turn = {}
    while time.monotonic() < deadline:
        turn = store.task(cid, tid)
        if turn["status"] not in {"pending", "running"}:
            return turn
        time.sleep(0.01)
    state = turn.get("research") or {}
    raise AssertionError(f"P0 baseline task did not terminate within {timeout}s: "
        f"status={turn.get('status')}, next_node={state.get('next_node')}, revision={state.get('revision')}")


def stop_runtime(runtime):
    # Shutdown persists interrupted and drains managed work. Finish every worker
    # before restoring process-wide fake-provider patches.
    with runtime._lock:
        workers = [worker for worker, _ in runtime._workers.values()]
    runtime.shutdown()
    for worker in workers:
        worker.join(timeout=10)
        if worker.is_alive():
            raise AssertionError("Offline baseline worker did not exit")


def run_baseline(output_dir):
    """Run through the real detached conversation runtime with isolated stores."""
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=False)
    directory = output_dir / "fixture"
    shutil.copytree(FIXTURE_DIR, directory)
    manifest = validate_fixture(directory)
    config = read_json(directory / "config.json")
    with offline_scope(output_dir), synthetic_companies(config):
        model, index = ScriptedLLM(), FixtureRagIndex(directory)
        if config["model"]["id"] != model.model_id:
            raise ValueError("Frozen model adapter version mismatch")
        engine = QAEngine(data_version="offline-fixture-v1", llm_client=model, rag_index=index, graph_client=EmptyGraph(),
                          research_memory=EmptyResearch(), **config["engine"])
        runtime, store = ConversationTaskRuntime(), ConversationStore(output_dir / "conversations")

        def forbidden_management(question):
            raise AssertionError("P0 baseline must not write knowledge")

        try:
            cid = store.create()["id"]
            turn = runtime.submit(store, cid, {
                "research_enabled": True,
                "question": config["question"], "request_id": "p0-baseline-v1",
                "thinking_enabled": config["request"]["thinking_enabled"],
                "reasoning_effort": config["request"]["reasoning_effort"],
            }, engine, forbidden_management, lambda c: c)
            saved = wait_for_task(store, cid, turn["task_id"])
        finally:
            try:
                stop_runtime(runtime)
            finally:
                engine.close()
        if saved["status"] != "completed":
            raise AssertionError(f"Baseline execution failed: {saved.get('error')}")
        result = saved["result"]
        independent = score_evidence(result["evidence_cards"], directory)
        # Explicitly a separate reachability check, never injected into the run.
        execution_queries = list(index.calls)
        supplemental = index.search(config["targeted_metric_query"], top_k=24, filters={"company": "B公司"})
        augmented = [*result["evidence_cards"], *[
            {"citation_id": f"probe-{hit.chunk_id}", "source": hit.source_title, "page": hit.page,
             "company": hit.company, "evidence": hit.text} for hit in supplemental]]
        diagnostics = result["diagnostics"]
        if diagnostics["agent_coverage"]["max_retrieval_rounds"] != config["retrieval_round_limit"]:
            raise AssertionError("Frozen retrieval-round limit drifted")
        report = {
            "fixture_version": config["fixture_version"], "fixture_hashes": manifest["files"],
            "validation_kind": "offline_scripted_baseline_not_resume_or_real_integration",
            "task_status": saved["status"], "agent_runner": diagnostics["agent_runner"],
            "execution_environment": {
                "python": platform.python_version(),
                "langgraph": importlib.metadata.version("langgraph"),
                "sha256": {name: hashlib.sha256((FIXTURE_DIR.parents[2] / name).read_bytes()).hexdigest()
                           for name in ("uv.lock", "tests/p0_harness.py", "aika/conversation_tasks.py",
                                        "aika/conversation_store.py", "aika/qa_engine.py",
                                        "aika/qa_context.py", "aika/qa_retrieval.py",
                                        "aika/qa_generation.py", "aika/qa_answer_graph.py",
                                        "aika/agents/qa_agent.py", "aika/langgraph_runner.py",
                                        "aika/agents/centralized.py", "aika/agents/planner.py",
                                        "aika/agents/coverage.py", "aika/agents/verification.py",
                                        "aika/professional_qa.py", "aika/question_planner.py")},
            },
            "production_coverage": diagnostics["agent_coverage"],
            "production_verification_status": result["verification"]["status"],
            "independent_evidence": independent,
            "independent_answer": score_answer(result["answer"], result["evidence_cards"], directory),
            "targeted_retrieval_only": score_evidence(augmented, directory),
            "targeted_retrieval_is_automatic_supplement": any(
                call["filters"].get("company") == "B公司" and "收入" in call["query"] for call in execution_queries),
            "rounds": [r["round"] for r in diagnostics["multi_agent"]["rounds"]],
            "llm_calls": diagnostics["llm_calls"],
            "model": config["model"],
            "requested_temperatures": sorted({c["requested_temperature"] for c in model.calls}),
            "model_fallback_count": diagnostics["multi_agent"]["llm"]["fallback_count"],
            "source_ids": sorted({source for call in execution_queries for source in call["source_ids"]}),
            "execution_queries": execution_queries,
            "citations": {c["citation_id"]: {"source": c["source"], "page": c["page"]} for c in result["evidence_cards"]},
            "answer_sha256": hashlib.sha256(result["answer"].encode()).hexdigest(),
            "errors": result["errors"],
        }
        write_json(output_dir / "result.json", result)
        write_json(output_dir / "model_calls.json", model.calls)
        write_json(output_dir / "baseline.json", report)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    summary = run_baseline(args.output_dir)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
