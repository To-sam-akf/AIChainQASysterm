"""P1 current-behavior probes. Passing these does NOT certify P0 recovery."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import shutil

import pytest

from aika import api
from aika.conversation_store import ConversationStore
from aika.conversation_tasks import ConversationTaskRuntime
from aika.langgraph_runner import LangGraphAgentRunner
from aika.professional_qa import EvidenceCard, assign_citation_ids
from aika.qa_engine import QAEngine
from tests.p0_harness import (
    FIXTURE_DIR, FixtureRagIndex, offline_scope, read_json, run_baseline,
    score_answer, score_evidence, stop_runtime, validate_fixture, wait_for_task,
)
from tests.support.conversations import GatedEngine, request


@pytest.fixture(autouse=True)
def isolated_offline(tmp_path):
    with offline_scope(tmp_path):
        yield


@pytest.fixture
def fixture_dir(tmp_path):
    directory = tmp_path / "fixture"
    shutil.copytree(FIXTURE_DIR, directory)
    validate_fixture(directory)
    return directory


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_closing_sse_subscription_does_not_stop_worker(tmp_path):
    runtime, engine = ConversationTaskRuntime(), GatedEngine()
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    try:
        turn = runtime.submit(store, cid, request(), engine, lambda q: None, lambda c: c)
        assert engine.entered.wait(1)
        events = api.conversation_task_events(store, cid, turn["task_id"])
        assert "event: task" in await anext(events)
        await events.aclose()  # Actual subscription close, not an unconsumed generator.
        assert store.task(cid, turn["task_id"])["status"] == "running"
        engine.release.set()
        saved = wait_for_task(store, cid, turn["task_id"])
        assert saved["status"] == "completed"
        assert len(engine.calls) == 1
        # Replaying the saved stream twice is read-only and does not execute QA.
        for _ in range(2):
            replay = [event async for event in api.conversation_task_events(store, cid, turn["task_id"])]
            assert "event: final" in replay[-1]
        assert len(engine.calls) == 1
        assert store.task(cid, turn["task_id"]) == saved
    finally:
        engine.release.set()
        stop_runtime(runtime)


@pytest.mark.parametrize("status", ["pending", "running"])
def test_startup_scan_fails_orphans_and_rejects_late_results(tmp_path, status):
    # Method-level restart simulation; no real process is killed or restarted.
    store = ConversationStore(tmp_path / "conversations")
    cid = store.create()["id"]
    store.begin_task(cid, {"task_id": "orphan", "request_id": "req", "request_signature": "same",
                           "question": "q", "status": status, "events": []})
    store.update_task(cid, "orphan", event={"type": "role_event", "role_id": "chief",
                                           "step_id": "work", "status": "running", "summary": "work"})
    fresh = ConversationStore(store.directory)
    assert fresh.recover_tasks() == 1
    failed = fresh.task(cid, "orphan")
    assert failed["status"] == "failed" and "重启" in failed["error"]
    assert failed["events"][-2]["status"] == "failed"
    assert fresh.recover_tasks() == 0
    fresh.update_task(cid, "orphan", event={"type": "answer_delta", "content": "late"},
                      status="completed", answer="late result")
    assert fresh.task(cid, "orphan") == failed


def test_actual_initial_state_cannot_be_dumped_whole():
    engine = QAEngine(data_version="offline-fixture-v1", mode="demo", llm_client=None)
    try:
        runner = LangGraphAgentRunner(engine)
        assert runner._graph.checkpointer is None

        class CaptureGraph:
            def invoke(self, state):
                return state

        runner._graph = CaptureGraph()
        state = runner._invoke("q", None, thinking_enabled=False, reasoning_effort=None,
                               streaming=True, progress_callback=lambda event: None)
        assert {key: type(state[key]).__name__ for key in ("tools", "coordinator", "llm_budget", "progress_callback")} == {
            "tools": "AgentTools", "coordinator": "CentralizedCoordinator",
            "llm_budget": "CentralLLMBudget", "progress_callback": "function"}
        for key in ("tools", "coordinator", "llm_budget", "progress_callback"):
            with pytest.raises(TypeError):
                json.dumps(state[key])
        with pytest.raises(TypeError):
            json.dumps(state)
    finally:
        engine.close()


def test_citation_reordering_changes_display_ids_not_source_identity():
    a = EvidenceCard(citation_id="", kind="rag", title="A", evidence="a", source="source-a")
    b = replace(a, title="B", evidence="b", source="source-b")
    original, reordered = assign_citation_ids([a, b]), assign_citation_ids([b, a])
    assert original[0].source == reordered[1].source == "source-a"
    assert original[0].citation_id == "E1" and reordered[1].citation_id == "E2"
    assert original[0].evidence == reordered[1].evidence


def test_frozen_fixture_detects_changes_and_describes_all_twelve_cells(fixture_dir):
    config, expected = read_json(fixture_dir / "config.json"), read_json(fixture_dir / "expected.json")
    assert config["synthetic"] and config["period"] == "2025" and config["cutoff"] == "2026-05-15"
    assert expected["total_cells"] == len(expected["companies"]) * len(expected["dimensions"]) == 12
    path = fixture_dir / "corpus.json"
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="hash mismatch: corpus.json"):
        validate_fixture(fixture_dir)


def test_targeted_metric_is_query_scoped_and_never_unlocked_by_call_order(fixture_dir):
    index = FixtureRagIndex(fixture_dir)
    config = read_json(fixture_dir / "config.json")

    def initial(_):
        return [hit.chunk_id for hit in index.search(config["question"], top_k=24, filters={})]

    with ThreadPoolExecutor(max_workers=3) as executor:
        batches = list(executor.map(initial, range(6)))
    assert all(ids == ["a-annual-2025", "b-business-2025", "c-annual-2025"] for ids in batches)
    hits = index.search(config["targeted_metric_query"], top_k=24, filters={"company": "B公司"})
    assert [hit.chunk_id for hit in hits] == ["b-business-2025", "b-revenue-2025"]
    assert "80亿元" in hits[-1].text
    assert initial(None) == batches[0]
    # C's old-period risk and the post-cutoff B amount remain inaccessible.
    c_hits = index.search("C公司 风险", top_k=24, filters={"company": "C公司"})
    assert [hit.chunk_id for hit in c_hits] == ["c-annual-2025"]


def test_conversation_baseline_is_repeatable_and_exposes_coverage_gap(tmp_path):
    first = run_baseline(tmp_path / "first")
    second = run_baseline(tmp_path / "second")
    assert first == second  # Report intentionally excludes IDs, time and thread ordering.
    assert first["task_status"] == "completed" and first["agent_runner"] == "langgraph"
    assert first["rounds"] == [0, 1]
    assert first["production_coverage"]["missing"] == ["risk_evidence"]
    assert first["production_coverage"]["stop_reason"] == "no_new_evidence"
    assert first["production_verification_status"] == "pass"
    expected = read_json(FIXTURE_DIR / "expected.json")
    assert first["independent_evidence"]["covered_cells"] == expected["retrievable_cells"] == 11
    assert first["independent_evidence"]["missing"] == expected["retrievable_missing"]
    assert first["targeted_retrieval_only"]["covered_cells"] == expected["retrievable_cells"] == 11
    assert first["targeted_retrieval_only"]["missing"] == expected["retrievable_missing"]
    assert first["targeted_retrieval_is_automatic_supplement"] is True
    assert first["independent_answer"]["issues"] == []
    assert first["independent_evidence"]["invalid_citations"] == []
    assert not set(expected["excluded_sources"]).intersection(first["source_ids"])
    calls = read_json(tmp_path / "first" / "model_calls.json")
    assert first["llm_calls"]["total"] == len(calls) <= 24
    assert first["model_fallback_count"] == 0 and first["errors"] == []
    # No oracle cells or expected answer fields are sent to any model stage.
    assert not any(marker in call["user_prompt"] for call in calls
                   for marker in ("initial_missing", "retrievable_missing", "covered_cells", "900亿元"))
    result = read_json(tmp_path / "first" / "result.json")
    with pytest.raises(FileExistsError):
        run_baseline(tmp_path / "first")  # Do not overwrite a prior run.
    cards, answer = result["evidence_cards"], result["answer"]
    bad_number = answer.replace("100亿元", "100万元")
    assert "unsupported_number_period_or_unit" in score_answer(bad_number, cards, FIXTURE_DIR)["issues"]
    bad_period = answer.replace("2025年度", "2024年度")
    assert "unsupported_number_period_or_unit" in score_answer(bad_period, cards, FIXTURE_DIR)["issues"]
    bad_company = answer.replace("A公司", "B公司")
    assert "citation_company_mismatch" in score_answer(bad_company, cards, FIXTURE_DIR)["issues"]
    assert "unknown_citation:E999" in score_answer(answer + " [E999]", cards, FIXTURE_DIR)["issues"]
    assert "absence_misrepresented_as_no_risk" in score_answer(answer + " C公司无风险。", cards, FIXTURE_DIR)["issues"]
    damaged = [{**cards[0], "evidence": "伪造收入80亿元"}]
    assert score_evidence(damaged, FIXTURE_DIR)["invalid_citations"] == [cards[0]["citation_id"]]
