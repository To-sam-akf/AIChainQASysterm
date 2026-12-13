"""Versioned application-owned LangGraph checkpoint DTOs.

The graph payload contains only explicit data fields. Clients, connections,
callbacks, session objects, thread state and absolute clocks are reconstructed.
"""
from __future__ import annotations

import re
from typing import Any

from aika.research_results import decode_result, encode_result, result_types, validate_type
from aika.research_workspace import validate_json

CODEC_VERSION = 1
NODES = {"plan", "dispatch", "query_wave", "graphrag_join", "review", "summarize",
         "generate_answer", "verify_answer", "publish"}
EDGES = {None: {"plan"}, "plan": {"dispatch"}, "dispatch": {"query_wave"},
         "query_wave": {"graphrag_join"}, "graphrag_join": {"review"},
         "review": {"dispatch", "summarize"}, "summarize": {"generate_answer"},
         "generate_answer": {"verify_answer"}, "verify_answer": {"publish"},
         "publish": {None}}

PERSISTENT_FIELDS = frozenset({
    "question", "conversation_history", "thinking_enabled", "reasoning_effort",
    "timings_ms", "errors", "history", "history_memory", "contextual_question",
    "plan", "task_plan", "planner_source", "generated", "hyde_query", "trace",
    "retrieval_state", "assignments", "wave_results", "candidate_entries",
    "candidates", "review_report", "coverage_report", "round_index", "all_tool_calls",
    "raw_cards", "evidence_cards", "summary_metadata", "answer", "reasoning_content",
    "generation_diagnostics", "answer_call", "refused_metric", "generation_context",
    "retrieval_outputs", "result", "planned_assignments", "generation_id",
    "runtime_metadata", "import_bundle", "source_recovery", "session_memory", "session_catalog",
})

_PLAN = {"question", "history", "history_memory", "contextual_question", "plan",
         "task_plan", "planner_source", "generated", "hyde_query", "trace",
         "retrieval_state", "round_index", "candidate_entries", "all_tool_calls",
         "timings_ms", "errors"}
_WAVE = _PLAN | {"assignments"}
_JOIN = _WAVE | {"wave_results"}
_REVIEW = _JOIN | {"candidates", "review_report", "coverage_report", "planned_assignments"}
_SUMMARY = _REVIEW | {"raw_cards", "evidence_cards", "summary_metadata"}
_GENERATION = _SUMMARY | {"answer", "reasoning_content", "generation_diagnostics",
                         "answer_call", "refused_metric", "generation_id"}
REQUIRED_FIELDS = {
    "plan": frozenset({"question"}),
    "dispatch": frozenset(_PLAN),
    "query_wave": frozenset(_WAVE),
    "graphrag_join": frozenset(_JOIN),
    "review": frozenset(_JOIN),
    "summarize": frozenset(_REVIEW),
    "generate_answer": frozenset(_SUMMARY),
    "verify_answer": frozenset(_GENERATION),
    "publish": frozenset(_GENERATION | {"result"}),
    None: frozenset({"question", "result"}),
}

_ENVELOPE = {"codec_version", "task_id", "config_fingerprint", "checkpoint_id",
             "next_node", "last_completed_node", "round_index", "state"}


def _field_types():
    types = result_types()
    return {
        "question": str, "conversation_history": list[dict[str, str]] | None,
        "thinking_enabled": bool | None, "reasoning_effort": str | None,
        "timings_ms": dict[str, float], "errors": list[str], "history": list[dict[str, str]],
        "history_memory": dict[str, Any], "contextual_question": str,
        "plan": types["QuestionPlan"], "task_plan": types["AgentTaskPlan"],
        "planner_source": str, "generated": types["GeneratedCypher"] | None,
        "hyde_query": types["HydeQuery"] | None, "trace": list[types["AgentTraceStep"]],
        "retrieval_state": types["AgentRetrievalState"],
        "assignments": list[types["AgentAssignment"]], "wave_results": list[types["AgentResult"]],
        "candidate_entries": list[tuple[types["EvidenceCard"], str]],
        "candidates": list[types["EvidenceCandidate"]], "review_report": types["ReviewReport"],
        "coverage_report": types["CoverageReport"], "round_index": int,
        "all_tool_calls": list[types["AgentToolCall"]], "raw_cards": list[types["EvidenceCard"]],
        "evidence_cards": list[types["EvidenceCard"]], "summary_metadata": dict[str, Any],
        "answer": str, "reasoning_content": str, "generation_diagnostics": list[dict[str, Any]],
        "answer_call": types["AgentToolCall"], "refused_metric": bool,
        "generation_context": dict[str, Any], "retrieval_outputs": list[dict[str, Any]],
        "result": dict[str, Any], "planned_assignments": list[types["AgentAssignment"]],
        "generation_id": str | None, "runtime_metadata": dict[str, Any],
        "import_bundle": dict[str, Any] | None, "source_recovery": bool,
        "session_memory": dict[str, Any], "session_catalog": list[dict[str, Any]],
    }


def _validate_state(state, next_node, round_index):
    if next_node is not None and (type(next_node) is not str or next_node not in NODES):
        raise ValueError("Unsupported graph resume node")
    if type(state) is not dict or set(state) - PERSISTENT_FIELDS:
        raise ValueError("Unexpected graph state fields")
    if missing := REQUIRED_FIELDS[next_node] - state.keys():
        raise ValueError("Missing graph fields for " + str(next_node) + ": " + ",".join(sorted(missing)))
    for key, value in state.items():
        validate_type(value, _field_types()[key], key)
    if not state["question"].strip():
        raise ValueError("Graph question must be nonempty")
    if "round_index" in state and state["round_index"] != round_index:
        raise ValueError("Graph execution round mismatch")
    if any(value < 0 for value in state.get("timings_ms", {}).values()):
        raise ValueError("Graph timing must be cumulative nonnegative milliseconds")


def _validate_envelope(payload):
    if type(payload) is not dict or set(payload) != _ENVELOPE:
        raise ValueError("Invalid graph checkpoint envelope")
    if type(payload["codec_version"]) is not int or payload["codec_version"] != CODEC_VERSION:
        raise ValueError("Unsupported graph checkpoint codec")
    for key in ("task_id", "checkpoint_id"):
        if type(payload[key]) is not str or not re.fullmatch(r"[A-Za-z0-9_.-]{1,160}", payload[key]):
            raise ValueError("Invalid graph checkpoint identity")
    if type(payload["config_fingerprint"]) is not str or not re.fullmatch(r"[0-9a-f]{64}", payload["config_fingerprint"]):
        raise ValueError("Invalid graph configuration fingerprint")
    node, previous = payload["next_node"], payload["last_completed_node"]
    if (previous is not None and type(previous) is not str) or (node is not None and type(node) is not str):
        raise ValueError("Invalid graph checkpoint position")
    if previous not in EDGES or node not in EDGES[previous]:
        raise ValueError("Graph checkpoint position is not an actual branch")
    if type(payload["round_index"]) is not int or payload["round_index"] < 0:
        raise ValueError("Invalid graph execution round")
    validate_json(payload)


def encode_graph_state(state, *, task_id, config_fingerprint, checkpoint_id,
                       next_node, last_completed_node, round_index):
    """Select explicit data fields; runtime dependencies never enter the codec."""
    if type(state) is not dict:
        raise ValueError("Graph state must be a mapping")
    selected = {key: value for key, value in state.items() if key in PERSISTENT_FIELDS}
    # The wire representation is JSON lists; explicitly restore tuple-valued fields.
    if "candidate_entries" in selected:
        selected["candidate_entries"] = [tuple(entry) for entry in selected["candidate_entries"]]
    _validate_state(selected, next_node, round_index)
    payload = {"codec_version": CODEC_VERSION, "task_id": task_id,
        "config_fingerprint": config_fingerprint, "checkpoint_id": checkpoint_id,
        "next_node": next_node, "last_completed_node": last_completed_node,
        "round_index": round_index, "state": encode_result(selected)}
    _validate_envelope(payload)
    return payload


def decode_graph_state(payload, *, task_id, config_fingerprint, checkpoint_id,
                       next_node, round_index):
    _validate_envelope(payload)
    expected = {"task_id": task_id, "config_fingerprint": config_fingerprint,
                "checkpoint_id": checkpoint_id, "next_node": next_node, "round_index": round_index}
    if any(payload[key] != value or type(payload[key]) is not type(value) for key, value in expected.items()):
        raise ValueError("Graph checkpoint identity/configuration/position mismatch")
    state = decode_result(payload["state"])
    if type(state) is dict and "candidate_entries" in state:
        entries = state["candidate_entries"]
        if type(entries) is not list or any(type(entry) is not list or len(entry) != 2 for entry in entries):
            raise ValueError("Invalid candidate entries")
        state["candidate_entries"] = [tuple(entry) for entry in entries]
    _validate_state(state, next_node, round_index)
    return state
