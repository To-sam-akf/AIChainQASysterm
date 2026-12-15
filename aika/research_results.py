"""Closed, typed JSON codecs for durable query and graph values.

Only explicitly listed DTO classes are accepted. Data never names an import.
A DTO may expose a classmethod ``checkpoint_optional_fields()`` returning a
mapping from field name to the value used when an earlier checkpoint omitted
that field. Declared names must be real fields of the DTO; malformed
declarations fail closed. Undeclared missing fields and unknown or extra
fields still reject the payload.
"""
from collections.abc import Mapping
from dataclasses import fields, is_dataclass
from functools import lru_cache
import math
import types
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

from pydantic import BaseModel


@lru_cache(maxsize=1)
def result_types():
    from aika.agents.centralized import AgentAssignment, AgentResult, EvidenceCandidate, ReviewReport
    from aika.agent_tools import AgentToolCall
    from aika.agent_state import AgentRetrievalState, AgentTraceStep
    from aika.agents.planner import AgentTaskPlan, AgentBudget, AgentSubtask
    from aika.agents.coverage import CoverageReport, EvidenceGap
    from aika.cypher_generator import GeneratedCypher
    from aika.graphrag import (GraphRagResult, QueryRoute, DriftSubquestion,
                               GraphRagPath, CompanyRanking)
    from aika.rag_index import RagHit
    from aika.research_claims import ResearchHit
    from aika.semantic_index import SemanticHit
    from aika.professional_qa import EvidenceCard
    from aika.question_planner import QuestionPlan
    from aika.qa_retrieval import HydeQuery
    from aika.research_state import ArtifactEntry, SourceDependency
    classes = (AgentAssignment, AgentResult, AgentToolCall, GeneratedCypher,
        GraphRagResult, QueryRoute, DriftSubquestion, GraphRagPath, CompanyRanking,
        RagHit, ResearchHit, SemanticHit, QuestionPlan, AgentTaskPlan, AgentBudget,
        AgentSubtask, AgentRetrievalState, EvidenceCard, EvidenceCandidate,
        ReviewReport, CoverageReport, EvidenceGap, AgentTraceStep, HydeQuery,
        ArtifactEntry, SourceDependency)
    return {cls.__name__: cls for cls in classes}


@lru_cache(maxsize=None)
def _hints(cls):
    return get_type_hints(cls)


def _checkpoint_optional_fields(cls, names):
    """Read and validate a DTO's checkpoint-optional field declaration."""
    if not hasattr(cls, "checkpoint_optional_fields"):
        return {}
    declaration = cls.checkpoint_optional_fields
    if not callable(declaration):
        raise ValueError(f"Invalid checkpoint optional fields declaration on {cls.__name__}")
    declared = declaration()
    if not isinstance(declared, Mapping):
        raise ValueError(f"Invalid checkpoint optional fields declaration on {cls.__name__}")
    optional = {}
    for name, default in declared.items():
        if type(name) is not str:
            raise ValueError(f"Invalid checkpoint optional field name on {cls.__name__}")
        if name not in names:
            raise ValueError(f"Unknown checkpoint optional field {name!r} on {cls.__name__}")
        optional[name] = default
    return optional


def validate_type(value, expected, location="value"):
    """Validate reconstructed values without coercing corrupted persisted fields."""
    origin, args = get_origin(expected), get_args(expected)
    if expected is Any:
        # Any still means a finite JSON/allowlisted DTO tree, never arbitrary Python.
        encode_result(value)
        return
    if origin in (Union, types.UnionType):
        for choice in args:
            try:
                validate_type(value, choice, location)
                return
            except (ValueError, TypeError):
                pass
        raise ValueError(f"Invalid type at {location}")
    if origin is Literal:
        if any(type(value) is type(choice) and value == choice for choice in args):
            return
        raise ValueError(f"Invalid literal at {location}")
    if origin is list:
        if type(value) is not list:
            raise ValueError(f"Expected list at {location}")
        for item in value:
            validate_type(item, args[0], location)
        return
    if origin is dict:
        if type(value) is not dict:
            raise ValueError(f"Expected dict at {location}")
        for key, item in value.items():
            validate_type(key, args[0], location)
            validate_type(item, args[1], location)
        return
    if origin is tuple:
        if type(value) is not tuple:
            raise ValueError(f"Expected tuple at {location}")
        if len(args) == 2 and args[1] is Ellipsis:
            for item in value:
                validate_type(item, args[0], location)
        elif len(value) != len(args):
            raise ValueError(f"Invalid tuple length at {location}")
        else:
            for item, hint in zip(value, args):
                validate_type(item, hint, location)
        return
    if expected is float:
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"Expected finite number at {location}")
        return
    if expected in (str, int, bool, type(None)):
        if type(value) is not expected:
            raise ValueError(f"Invalid scalar at {location}")
        return
    if isinstance(expected, type) and (is_dataclass(expected) or issubclass(expected, BaseModel)):
        if type(value) is not expected:
            raise ValueError(f"Invalid DTO at {location}")
        return
    raise ValueError(f"Unsupported field annotation at {location}")


def _validate_counts(values):
    # Dataclass annotations do not express numeric ranges. These persisted fields
    # are counters/durations, never signed offsets or absolute clocks.
    for name in ("max_steps", "max_llm_calls", "max_retrieval_rounds", "round_index",
                 "retrieval_round", "step", "elapsed_ms"):
        if name in values and values[name] < 0:
            raise ValueError("Negative DTO counter or duration")


def encode_result(value):
    if (is_dataclass(value) and not isinstance(value, type)) or isinstance(value, BaseModel):
        name = type(value).__name__
        if result_types().get(name) is not type(value):
            raise ValueError("Unsupported query result type")
        if isinstance(value, BaseModel):
            names = type(value).model_fields
        else:
            names = [field.name for field in fields(value)]
        for name in names:
            validate_type(getattr(value, name), _hints(type(value))[name], name)
        _validate_counts({name: getattr(value, name) for name in names})
        return {"dto": type(value).__name__, "fields": {
            name: encode_result(getattr(value, name)) for name in names}}
    if type(value) is dict:
        if not all(type(key) is str for key in value):
            raise ValueError("Only string JSON keys can be persisted")
        return {key: encode_result(item) for key, item in value.items()}
    if type(value) in (list, tuple):
        return [encode_result(item) for item in value]
    if value is None or type(value) in (str, int, bool):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("Unsupported query result value")


def decode_result(value):
    """Decode a persisted value back into allowlisted DTOs.

    A DTO's ``checkpoint_optional_fields()`` mapping may declare fields that
    earlier checkpoints could omit, together with the value to substitute when
    missing. The declaration must be callable and return a mapping of string
    keys naming real DTO fields; it is validated on every decode, even when the
    payload is complete. Missing fields are filled from the declaration and
    then pass the same type and count validation as any other field.
    """
    if type(value) is list:
        return [decode_result(item) for item in value]
    if type(value) is dict:
        if not all(type(key) is str for key in value):
            raise ValueError("Only string JSON keys can be persisted")
        if set(value) == {"dto", "fields"}:
            cls = result_types().get(value["dto"]) if type(value["dto"]) is str else None
            if cls is None or type(value["fields"]) is not dict:
                raise ValueError("Unknown query result DTO")
            names = set(cls.model_fields) if issubclass(cls, BaseModel) else {field.name for field in fields(cls)}
            optional = _checkpoint_optional_fields(cls, names)
            fields_payload = value["fields"]
            missing = names - set(fields_payload)
            extra = set(fields_payload) - names
            if extra or (missing - set(optional)):
                raise ValueError("Missing or unexpected DTO fields")
            if missing:
                fields_payload = {**fields_payload, **{name: optional[name] for name in missing}}
            decoded = {key: decode_result(item) for key, item in fields_payload.items()}
            for name, item in decoded.items():
                validate_type(item, _hints(cls)[name], f"{cls.__name__}.{name}")
            _validate_counts(decoded)
            return cls.model_validate(decoded) if issubclass(cls, BaseModel) else cls(**decoded)
        return {key: decode_result(item) for key, item in value.items()}
    if value is None or type(value) in (str, int, bool):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise ValueError("Unsupported persisted query result value")
