"""Versioned dynamic graph contracts, independent of database and model clients."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from aika.extraction_schema import ENTITY_TYPES, RELATION_SIGNATURES

DYNAMIC_ENTITY_TYPES=(*ENTITY_TYPES,'Institution','Person')
DYNAMIC_RELATION_SIGNATURES={**RELATION_SIGNATURES,
    'SUPPLIES':(('Company',),('Company',)),
    'CUSTOMER_OF':(('Company',),('Company',)),
    'DEVELOPS':(('Company','Institution'),('Product','Technology','Standard')),
    'PUBLISHES':(('Institution',),('Standard','Report')),
    'LEADS':(('Person',),('Company','Institution')),
    'AFFILIATED_WITH':(('Person',),('Company','Institution')),
    'HAS_METRIC':(('Company','Institution'),('Metric',)),
}


def stable_id(kind: str, *parts: object) -> str:
    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"{kind}:" + hashlib.sha256(payload.encode()).hexdigest()


def normalized_name(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


class GraphStatus(str, Enum):
    NOT_REQUESTED = "not_requested"
    QUEUED = "queued"
    EXTRACTING = "extracting"
    RESOLVING = "resolving"
    WRITING = "writing"
    READY = "ready"
    PARTIAL = "partial"
    FAILED = "failed"
    STALE = "stale"
    CANCELLED = "cancelled"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class GraphTaskIdentity(Contract):
    document_id: str = Field(min_length=1)
    document_version: int = Field(ge=1)
    extractor_version: str = Field(min_length=1)

    @property
    def task_id(self) -> str:
        return stable_id("graph-task", self.document_id, self.document_version, self.extractor_version)


class EntityCandidate(Contract):
    name: str = Field(min_length=1, max_length=500)
    entity_type: str = Field(json_schema_extra={'enum':list(DYNAMIC_ENTITY_TYPES)})
    external_id: str = ""
    aliases: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_entity(self):
        if self.entity_type not in DYNAMIC_ENTITY_TYPES:
            raise ValueError("unsupported entity type")
        if not normalized_name(self.name):
            raise ValueError("empty normalized entity name")
        return self


class EvidenceSpan(Contract):
    document_id: str = Field(min_length=1)
    document_version: int = Field(ge=1)
    chunk_id: str = Field(min_length=1)
    page: str = ""
    start: int = Field(ge=0)
    end: int = Field(gt=0)
    quote: str = Field(min_length=1)
    quote_hash: str

    def verify(self, chunk_text: str, identity: GraphTaskIdentity) -> None:
        if (self.document_id, self.document_version) != (identity.document_id, identity.document_version):
            raise ValueError("evidence belongs to another document version")
        if not self.chunk_id.startswith(f"knowledge:{self.document_id}:{self.document_version}:"):
            raise ValueError("chunk identity mismatch")
        if self.start < 0 or self.end > len(chunk_text) or self.end <= self.start or chunk_text[self.start:self.end] != self.quote:
            raise ValueError("evidence span mismatch")
        if hashlib.sha256(self.quote.encode()).hexdigest() != self.quote_hash:
            raise ValueError("evidence hash mismatch")

    @property
    def evidence_id(self) -> str:
        return stable_id("graph-evidence", self.document_id, self.document_version,
                         self.chunk_id, self.start, self.end, self.quote_hash)


class RelationCandidate(Contract):
    subject: EntityCandidate
    predicate: str = Field(json_schema_extra={'enum':list(DYNAMIC_RELATION_SIGNATURES)})
    object: EntityCandidate
    polarity: Literal["supports", "denies"] = "supports"
    valid_from: str | None = None
    valid_to: str | None = None
    disclosed_at: str | None = None
    review_status: Literal["pending_review", "accepted", "rejected"] = "pending_review"
    evidence: EvidenceSpan

    @model_validator(mode="after")
    def validate_relation(self):
        from datetime import date
        for value in (self.valid_from,self.valid_to,self.disclosed_at):
            if value is not None and date.fromisoformat(value).isoformat() != value:
                raise ValueError('relation dates require ISO YYYY-MM-DD')
        if self.valid_from and self.valid_to and self.valid_from > self.valid_to:
            raise ValueError('relation validity interval reversed')
        signature = DYNAMIC_RELATION_SIGNATURES.get(self.predicate)
        if not signature or self.subject.entity_type not in signature[0] or self.object.entity_type not in signature[1]:
            raise ValueError("unsupported relation direction or entity types")
        return self

    def assertion_id(self, subject_id: str, object_id: str) -> str:
        return stable_id("graph-assertion", "v1", subject_id, self.predicate, object_id,
                         self.polarity, self.valid_from, self.valid_to, self.disclosed_at)
