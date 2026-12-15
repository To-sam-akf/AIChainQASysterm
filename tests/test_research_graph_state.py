"""P7 graph checkpoint codecs: closed types, fields and node contracts."""
from dataclasses import MISSING, dataclass, fields, is_dataclass
from copy import deepcopy
from typing import Any, Union, get_args, get_origin, get_type_hints
import inspect
import json
from pathlib import Path
import threading
import types

import pytest
from pydantic import BaseModel

import aika.research_results
from aika.agent_state import AgentRetrievalState, AgentTraceStep
from aika.agent_tools import AgentToolCall
from aika.agents.centralized import AgentAssignment, AgentResult, EvidenceCandidate, ReviewReport
from aika.agents.coverage import CoverageReport, EvidenceGap
from aika.agents.planner import AgentBudget, AgentSubtask, AgentTaskPlan
from aika.professional_qa import EvidenceCard
from aika.question_planner import QuestionPlan
from aika.research_graph_state import (REQUIRED_FIELDS, decode_graph_state, encode_graph_state)
from aika.research_results import result_types, encode_result, decode_result
from aika.research_state import ArtifactEntry, SourceDependency


META = dict(task_id='task', config_fingerprint='a'*64, checkpoint_id='checkpoint',
            next_node='verify_answer', last_completed_node='generate_answer', round_index=0)


@dataclass(frozen=True)
class SyntheticOptionalDTO:
    required: str
    optional: str = "current"
    unlisted: str = "defaulted"

    @classmethod
    def checkpoint_optional_fields(cls) -> dict[str, Any]:
        return {"optional": "legacy"}


class SyntheticOptionalModel(BaseModel):
    required: str
    optional: str = "current"
    unlisted: str = "defaulted"

    @classmethod
    def checkpoint_optional_fields(cls) -> dict[str, Any]:
        return {"optional": "legacy"}


@dataclass(frozen=True)
class SyntheticMissingDeclarationDTO:
    value: str = "current"

    @classmethod
    def checkpoint_optional_fields(cls) -> dict[str, Any]:
        return {"typo": "legacy"}


@dataclass(frozen=True)
class SyntheticNonCallableDeclarationDTO:
    value: str = "current"
    checkpoint_optional_fields = {"value": "legacy"}


@dataclass(frozen=True)
class SyntheticNonMappingDeclarationDTO:
    value: str = "current"

    @classmethod
    def checkpoint_optional_fields(cls):
        return ["value"]


@dataclass(frozen=True)
class SyntheticNonStringKeyDeclarationDTO:
    value: str = "current"

    @classmethod
    def checkpoint_optional_fields(cls):
        return {1: "legacy"}


@dataclass(frozen=True)
class SyntheticBadDefaultDeclarationDTO:
    value: str = "current"

    @classmethod
    def checkpoint_optional_fields(cls):
        return {"value": 7}


def allow_synthetic(monkeypatch, *classes):
    base = result_types()
    monkeypatch.setattr(aika.research_results, "result_types",
                        lambda: {**base, **{cls.__name__: cls for cls in classes}})


def evidence_card_nodes(node, path=()):
    if type(node) is dict:
        if node.get("dto") == "EvidenceCard" and type(node.get("fields")) is dict:
            yield path, node
        for key, item in node.items():
            yield from evidence_card_nodes(item, path + (key,))
    elif type(node) is list:
        for index, item in enumerate(node):
            yield from evidence_card_nodes(item, path + (index,))


def evidence_cards(node):
    if isinstance(node, EvidenceCard):
        yield node
    elif is_dataclass(node) and not isinstance(node, type):
        for field in fields(node):
            yield from evidence_cards(getattr(node, field.name))
    elif isinstance(node, BaseModel):
        for name in type(node).model_fields:
            yield from evidence_cards(getattr(node, name))
    elif type(node) is dict:
        for item in node.values():
            yield from evidence_cards(item)
    elif type(node) in (list, tuple):
        for item in node:
            yield from evidence_cards(item)


@pytest.mark.parametrize("name,kwargs", [
    ("AgentRetrievalState", {}),
    ("AgentTraceStep", dict(step=1, phase="plan", thought="saved thought", action="saved action")),
])
def test_legacy_dto_imports_share_the_persisted_codec_identity(name, kwargs):
    from aika import agent_runner, agent_state

    old_class = getattr(agent_runner, name)
    current_class = getattr(agent_state, name)
    assert old_class is current_class is result_types()[name]
    encoded = encode_result(old_class(**kwargs))
    assert encoded["dto"] == name
    restored = decode_result(json.loads(json.dumps(encoded)))
    assert type(restored) is current_class
    assert encode_result(restored) == encoded


def graph():
    card = EvidenceCard('E1', 'rag', 'title', 'original passage', source='report', score=1.0)
    coverage = CoverageReport('pass', ['business'], ['business'], [], [], 'evidence_sufficient', 0, 3)
    return dict(question='A业务', conversation_history=[], thinking_enabled=False, reasoning_effort='',
        timings_ms={'plan':1.25}, errors=[], history=[], history_memory={}, contextual_question='A业务',
        plan=QuestionPlan('A业务','company_profile'),
        task_plan=AgentTaskPlan('company_profile','A业务',['business'],[AgentSubtask('s1','business','业务')],AgentBudget()),
        planner_source='rules', generated=None, hyde_query=None,
        trace=[AgentTraceStep(1,'retrieve','thought','search')],
        retrieval_state=AgentRetrievalState(), assignments=[AgentAssignment('r0-rag','rag','A业务')],
        wave_results=[AgentResult(AgentAssignment('r0-rag','rag','A业务'),'completed',[])],
        candidate_entries=[(card,'rag')], candidates=[EvidenceCandidate('c1',card,'rag')],
        review_report=ReviewReport(['c1'],[],[],coverage,'rules'), coverage_report=coverage,
        round_index=0, all_tool_calls=[AgentToolCall('search_rag',{})],
        raw_cards=[card],evidence_cards=[card],summary_metadata={},planned_assignments=[],
        answer='complete draft [E1]',reasoning_content='',generation_diagnostics=[],
        answer_call=AgentToolCall('generate_answer',{}),refused_metric=False,generation_id='generation',
        result={'answer':'final [E1]'},runtime_metadata={'context_reads':[]}, source_recovery=False)


def decode(payload, **changes):
    expected={key:META[key] for key in ('task_id','config_fingerprint','checkpoint_id','next_node','round_index')}
    return decode_graph_state(payload,**{**expected,**changes})


def sample(annotation):
    origin,args=get_origin(annotation),get_args(annotation)
    if annotation is Any:return None
    if origin in (Union,types.UnionType):return sample(args[0])
    if origin is list:return []
    if origin is dict:return {}
    if annotation is str:return 'value'
    if annotation is bool:return False
    if annotation is int:return 0
    if annotation is float:return 0.0
    if is_dataclass(annotation):
        hints=get_type_hints(annotation)
        return annotation(**{f.name:sample(hints[f.name]) for f in fields(annotation) if f.default is MISSING and f.default_factory is MISSING})
    raise AssertionError(annotation)


@pytest.mark.parametrize('cls',[cls for cls in result_types().values() if is_dataclass(cls)])
def test_allowlisted_dataclasses_roundtrip_without_type_loss(cls):
    original=sample(cls)
    restored=decode_result(json.loads(json.dumps(encode_result(original))))
    assert type(restored) is cls and restored==original


def test_pydantic_import_entries_roundtrip():
    entry=ArtifactEntry(artifact_id='entry',content_hash='a'*64,type='evidence',plan_item_id='a',stage='review',
        source_dependencies=[SourceDependency(source_id='doc',version='1',content_hash='b'*64)])
    assert decode_result(encode_result(entry))==entry


def test_graph_roundtrip_reconstructs_tuples_and_excludes_runtime_dependencies():
    state=graph()
    state.update(tools=object(),coordinator=object(),research_session=object(),
        progress_callback=lambda _:None,total_start=123456.0,lock=threading.Lock(),entry_node='verify_answer')
    payload=encode_graph_state(state,**META)
    wire=json.loads(json.dumps(payload))
    restored=decode(wire)
    assert restored==graph()
    assert type(restored['candidate_entries'][0]) is tuple
    assert type(restored['plan']) is QuestionPlan
    assert 'total_start' not in payload['state'] and 'coordinator' not in payload['state']


@pytest.mark.parametrize('node,previous',[( 'plan',None),('dispatch','plan'),('query_wave','dispatch'),
    ('graphrag_join','query_wave'),('review','graphrag_join'),('summarize','review'),
    ('generate_answer','summarize'),('verify_answer','generate_answer'),('publish','verify_answer'),(None,'publish')])
def test_each_resume_node_has_explicit_required_fields(node,previous):
    state={key:value for key,value in graph().items() if key in REQUIRED_FIELDS[node]}
    meta={**META,'next_node':node,'last_completed_node':previous}
    payload=encode_graph_state(state,**meta)
    assert decode_graph_state(payload,**{key:meta[key] for key in ('task_id','config_fingerprint','checkpoint_id','next_node','round_index')})==state
    state.pop(next(iter(REQUIRED_FIELDS[node])))
    with pytest.raises(ValueError,match='Missing'):
        encode_graph_state(state,**meta)


@pytest.mark.parametrize('damage',[
    lambda p:p.update(codec_version=2),
    lambda p:p.update(next_node='guessed'),
    lambda p:p.update(last_completed_node='dispatch'),
    lambda p:p.update(round_index=True),
    lambda p:p.update(extra='field'),
    lambda p:p['state'].update(unexpected='field'),
    lambda p:p['state']['plan']['fields'].update(needs_risk='false'),
    lambda p:p['state']['plan']['fields'].pop('topics'),
    lambda p:p['state']['task_plan']['fields']['budgets']['fields'].update(max_calls=3),
    lambda p:p['state'].update(timings_ms={'plan':float('nan')}),
    lambda p:p['state'].update(candidate_entries=[[]]),
    lambda p:p['state'].update(round_index=1),
    lambda p:p['state']['task_plan']['fields']['budgets']['fields'].update(max_steps=-1),
])
def test_corrupt_graph_checkpoint_is_rejected(damage):
    payload=encode_graph_state(graph(),**META)
    damage(payload)
    with pytest.raises((ValueError,TypeError)):
        decode(payload)


def test_checkpoint_identity_and_configuration_are_bound():
    payload=encode_graph_state(graph(),**META)
    for name,new in [('task_id','other'),('checkpoint_id','other'),('config_fingerprint','b'*64),('round_index',1),('next_node','publish')]:
        with pytest.raises(ValueError,match='mismatch'):
            decode(payload,**{name:new})


def test_forbidden_runtime_values_in_data_fields_cannot_be_stringified():
    for value in (object(),threading.Lock(),lambda _:None,float('inf')):
        state=graph();state['runtime_metadata']={'invalid':value}
        with pytest.raises(ValueError):
            encode_graph_state(state,**META)
    with pytest.raises(ValueError):
        encode_result(QuestionPlan('q','company_profile',companies='invalid'))


def test_evidence_card_declares_only_source_type_as_checkpoint_optional():
    assert EvidenceCard.checkpoint_optional_fields() == {"source_type": ""}


def test_codec_has_no_evidence_card_specific_branch():
    source = Path(aika.research_results.__file__).read_text(encoding="utf-8")
    assert "source_type" not in source
    assert "EvidenceCard" not in inspect.getsource(decode_result)
    assert result_types()["EvidenceCard"] is EvidenceCard
    assert len(result_types()) == 26


def test_old_graph_checkpoint_without_source_type_still_decodes():
    payload = encode_graph_state(graph(), **META)
    nodes = list(evidence_card_nodes(payload))
    paths = [".".join(str(part) for part in path) for path, _ in nodes]
    assert len(paths) == 4 and all("source_type" in node["fields"] for _, node in nodes)
    for wanted in ("raw_cards", "evidence_cards", "candidate_entries", "candidates"):
        assert any(wanted in path for path in paths), paths
    for _, node in nodes:
        node["fields"].pop("source_type")
    restored = decode(json.loads(json.dumps(payload)))
    assert restored == graph()
    cards = list(evidence_cards(restored))
    assert len(cards) == 4 and all(card.source_type == "" for card in cards)
    reencoded = encode_graph_state(restored, **META)
    assert reencoded == encode_graph_state(graph(), **META)
    assert all(node["fields"]["source_type"] == "" for _, node in evidence_card_nodes(reencoded))


def test_old_graph_checkpoint_rejects_missing_other_evidence_card_default_fields():
    default_fields = [field.name for field in fields(EvidenceCard) if field.default is not MISSING]
    other_defaults = [name for name in default_fields if name != "source_type"]
    assert len(default_fields) == 33 and len(other_defaults) == 32
    for name in other_defaults:
        payload = encode_graph_state(graph(), **META)
        for _, node in list(evidence_card_nodes(payload)):
            node["fields"].pop(name)
        with pytest.raises(ValueError, match="Missing or unexpected DTO fields"):
            decode(payload)


def test_real_evidence_card_missing_source_is_rejected():
    card = EvidenceCard('E1', 'rag', 'title', 'original passage', source='report', score=1.0)
    payload = json.loads(json.dumps(encode_result(card)))
    assert payload["fields"]["source_type"] == ""
    payload["fields"].pop("source")
    with pytest.raises(ValueError, match="Missing or unexpected DTO fields"):
        decode_result(payload)


def test_synthetic_dataclass_declared_field_decodes_with_declaration_default(monkeypatch):
    allow_synthetic(monkeypatch, SyntheticOptionalDTO)
    original = SyntheticOptionalDTO(required="r", optional="current", unlisted="u")
    present = json.loads(json.dumps(encode_result(original)))
    assert present["fields"]["optional"] == "current"
    assert decode_result(present).optional == "current"
    present["fields"].pop("optional")
    restored = decode_result(present)
    assert type(restored) is SyntheticOptionalDTO
    assert (restored.required, restored.unlisted, restored.optional) == ("r", "u", "legacy")
    assert type(restored.optional) is str
    reencoded = encode_result(restored)
    assert reencoded["dto"] == "SyntheticOptionalDTO"
    assert reencoded["fields"]["optional"] == "legacy"
    assert decode_result(reencoded) == restored


def test_synthetic_dataclass_undeclared_missing_and_extra_fields_are_rejected(monkeypatch):
    allow_synthetic(monkeypatch, SyntheticOptionalDTO)
    base = json.loads(json.dumps(
        encode_result(SyntheticOptionalDTO(required="r", optional="current", unlisted="u"))))
    for name in ("unlisted", "required"):
        payload = deepcopy(base)
        payload["fields"].pop(name)
        with pytest.raises(ValueError, match="Missing or unexpected DTO fields"):
            decode_result(payload)
    extra = deepcopy(base)
    extra["fields"]["extra"] = "x"
    with pytest.raises(ValueError, match="Missing or unexpected DTO fields"):
        decode_result(extra)


@pytest.mark.parametrize("cls", [
    SyntheticMissingDeclarationDTO,
    SyntheticNonCallableDeclarationDTO,
    SyntheticNonMappingDeclarationDTO,
    SyntheticNonStringKeyDeclarationDTO,
])
def test_invalid_checkpoint_optional_declarations_are_rejected_even_with_complete_payload(monkeypatch, cls):
    allow_synthetic(monkeypatch, cls)
    payload = json.loads(json.dumps(encode_result(cls(value="current"))))
    with pytest.raises(ValueError):
        decode_result(payload)
    payload["fields"]["value"] = "other"
    with pytest.raises(ValueError):
        decode_result(payload)


def test_declared_default_type_is_validated_when_missing_field_is_filled(monkeypatch):
    allow_synthetic(monkeypatch, SyntheticBadDefaultDeclarationDTO)
    complete = json.loads(json.dumps(encode_result(SyntheticBadDefaultDeclarationDTO(value="current"))))
    assert decode_result(complete).value == "current"
    missing = deepcopy(complete)
    missing["fields"].pop("value")
    with pytest.raises(ValueError, match="Invalid scalar"):
        decode_result(missing)


def test_synthetic_basemodel_declared_field_decodes_with_declaration_default(monkeypatch):
    allow_synthetic(monkeypatch, SyntheticOptionalModel)
    original = SyntheticOptionalModel(required="r", optional="current", unlisted="u")
    present = json.loads(json.dumps(encode_result(original)))
    assert decode_result(present).optional == "current"
    present["fields"].pop("optional")
    restored = decode_result(present)
    assert type(restored) is SyntheticOptionalModel
    assert (restored.required, restored.unlisted, restored.optional) == ("r", "u", "legacy")
    assert encode_result(restored)["fields"]["optional"] == "legacy"


def test_synthetic_basemodel_undeclared_missing_and_extra_fields_are_rejected(monkeypatch):
    allow_synthetic(monkeypatch, SyntheticOptionalModel)
    base = json.loads(json.dumps(
        encode_result(SyntheticOptionalModel(required="r", optional="current", unlisted="u"))))
    for name in ("unlisted", "required"):
        payload = deepcopy(base)
        payload["fields"].pop(name)
        with pytest.raises(ValueError, match="Missing or unexpected DTO fields"):
            decode_result(payload)
    extra = deepcopy(base)
    extra["fields"]["extra"] = "x"
    with pytest.raises(ValueError, match="Missing or unexpected DTO fields"):
        decode_result(extra)
