"""Building blocks for versioned research evidence and bounded context.

This module does not treat a model-generated statement as source evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
import re
from typing import Any, Callable, Mapping

from aika.research_workspace import encode_json


UNKNOWN = "unknown"


def evidence_uid(card: Mapping[str, Any]) -> str:
    """Identify a particular source passage independently of ranking and citation."""
    text = str(card.get("evidence_span") or card.get("evidence") or card.get("text") or "")
    if not text:
        raise ValueError("Evidence requires an original passage")
    locator = str(card.get("source_url") or card.get("source") or card.get("source_title") or card.get("title") or "")
    original_id = str(card.get("document_id") or card.get("report_id") or card.get("claim_id")
                      or card.get("chunk_id") or card.get("semantic_ref_id") or "")
    if not locator and not original_id:
        raise ValueError("Evidence requires a source locator or original ID")
    identity = {"kind": str(card.get("kind") or card.get("source_type") or UNKNOWN),
                "original_id": original_id or UNKNOWN,
                "original_ids": {key: str(card.get(key) or UNKNOWN) for key in
                                 ("document_id", "report_id", "claim_id", "chunk_id", "semantic_ref_id")},
                "locator": locator or UNKNOWN,
                "version": str(card.get("version") or card.get("content_hash") or UNKNOWN),
                "page": str(card.get("page") or UNKNOWN), "section": str(card.get("section") or UNKNOWN),
                "passage_hash": hashlib.sha256(text.encode("utf-8")).hexdigest()}
    return hashlib.sha256(encode_json(identity)).hexdigest()


def evidence_record(card: Mapping[str, Any], *, original_object: str) -> dict[str, Any]:
    """Return an index record; original_object names an immutable passage object."""
    if not re.fullmatch(r"[0-9a-f]{64}", original_object):
        raise ValueError("Original passage object must be a content hash")
    def field(*names: str) -> str:
        return str(next((card[n] for n in names if card.get(n)), UNKNOWN))
    source = str(card.get("source") or "")
    url = str(card.get("source_url") or (source if re.match(r"https?://", source) else ""))
    if not re.match(r"https?://[^\s]+$", url):
        url = UNKNOWN
    match = re.search(r"knowledge:([0-9a-f]{32})(?::(\d+))?(?::([^\s]+))?",
                      " ".join(str(card.get(key) or "") for key in ("semantic_ref_id", "chunk_id", "source", "source_title", "source_url", "report_id")))
    return {"evidence_uid": evidence_uid(card), "original_object": original_object,
            "source_type": field("kind", "source_type"),
            "original_id": field("document_id", "report_id", "claim_id", "chunk_id", "semantic_ref_id"),
            "document_id": field("document_id") if card.get("document_id") else match[1] if match else UNKNOWN,
            "report_id": field("report_id"),
            "claim_id": field("claim_id"), "chunk_id": field("chunk_id", "semantic_ref_id"),
            "source_title": field("source_title") if card.get("source_title") else source if source and not re.match(r"https?://|knowledge:", source) else UNKNOWN,
            "source_url": url,
            "page": field("page"), "section": field("section"),
            "version": field("version", "content_hash") if card.get("version") or card.get("content_hash") else (match[2] or UNKNOWN) if match else UNKNOWN,
            "published_at": field("published_at"),
            "period": field("period"), "as_of_date": field("as_of_date"), "fetched_at": field("fetched_at")}


@dataclass(frozen=True)
class ContextBudget:
    window: int
    output_reserve: int
    overhead: int
    safety_margin: int

    @classmethod
    def from_env(cls) -> "ContextBudget | None":
        """Enable only when a window (or deliberate conservative cap) is configured."""
        window = os.getenv("QA_RESEARCH_CONTEXT_WINDOW")
        if not window:
            return None
        result = cls(window=int(window),
                     output_reserve=int(os.getenv("QA_RESEARCH_OUTPUT_RESERVE", os.getenv("LLM_MAX_TOKENS", "4096"))),
                     overhead=int(os.getenv("QA_RESEARCH_CONTEXT_OVERHEAD", "1024")),
                     safety_margin=int(os.getenv("QA_RESEARCH_CONTEXT_MARGIN", "2048")))
        result.available  # Reject unsafe or impossible configurations at startup.
        return result

    @property
    def available(self) -> int:
        result = self.window - self.output_reserve - self.overhead - self.safety_margin
        if min(self.window, self.output_reserve, self.overhead, self.safety_margin) < 0 or result <= 0:
            raise ValueError("Invalid context budget")
        return result


class ContextBudgetExhausted(RuntimeError):
    reason_code = "context_budget_exhausted"

    def __init__(self, message, diagnostics=None):
        super().__init__(message)
        self.diagnostics = diagnostics or {}


def estimate_tokens(text: str) -> int:
    # Conservative proxy, not a tokenizer or a mathematically universal upper bound.
    return max(len(text), len(text.encode("utf-8")))


class ModelTokenCounter:
    """Inject a tokenizer only when its declared model matches the active model.

    Exact describes the supplied text, not provider-specific chat framing.
    Protocol overhead and the safety margin remain reserved separately.
    """
    def __init__(self, model_id, *, tokenizer_model_id=None, encode=None):
        self.model_id, self.tokenizer_model_id, self.raw_encode = model_id, tokenizer_model_id, encode
        self.encode = encode if tokenizer_model_id == model_id else None
        self.kind = "exact" if self.encode is not None else "estimated"

    def __call__(self, text):
        if self.encode is not None:
            try:
                return len(self.encode(text))
            except Exception:
                self.encode = None
                self.kind = "estimated"
        return estimate_tokens(text)

    def for_model(self, model_id):
        return ModelTokenCounter(model_id, tokenizer_model_id=self.tokenizer_model_id, encode=self.raw_encode)


def build_research_context(plan_item_ids: list[str], manifest: Mapping[str, Any], budget: ContextBudget,
                           *, goal: str, read: Callable[[str], Any],
                           source_status: Callable[[Any], str], history: list[dict] | None = None,
                           count: Callable[[str], int] = estimate_tokens,
                           count_kind: str = "estimated") -> dict[str, Any]:
    """Read only matching artifacts and their dependency closure; never truncate objects."""
    if count_kind not in {"estimated", "exact"}:
        raise ValueError("Invalid token counting mode")
    entries = {key: (value.model_dump(mode="json") if hasattr(value, "model_dump") else dict(value))
               for key, value in manifest.items()}
    selected = {key for key, entry in entries.items() if entry.get("plan_item_id") in plan_item_ids
                and entry.get("type") in {"evidence", "note", "gap", "question"}
                and entry.get("available", True)}
    indexed = set()
    for key in sorted(selected):
        uid = entries[key].get("evidence_uid")
        if entries[key].get("type") == "evidence" and uid:
            if uid in indexed:
                selected.remove(key)
            indexed.add(uid)
    pending = list(selected)
    while pending:
        for dep in entries[pending.pop()].get("artifact_dependencies", []):
            if dep not in entries or not entries[dep].get("available", True):
                raise ValueError("Required artifact is unavailable")
            if dep not in selected:
                selected.add(dep)
                pending.append(dep)
    objects = []
    for key in sorted(selected):
        entry = entries[key]
        for dependency in entry.get("source_dependencies", []):
            if source_status(dependency) != "valid":
                raise ValueError("source_unavailable")
        objects.append({"artifact_id": key, "type": entry["type"], "content": read(key)})
    payload = {"goal": goal, "plan_item_ids": list(plan_item_ids), "artifacts": objects,
               "history": list(history or [])}
    reductions = []
    def size() -> int:
        return count(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    while payload["history"] and size() > budget.available:
        payload["history"].pop(0)
        reductions.append("remove_history")
    # Project non-current notes structurally, preserving their statements and
    # all provenance/conditions rather than asking another model to rewrite them.
    if size() > budget.available:
        for obj in objects:
            if obj["type"] == "note" and entries[obj["artifact_id"]].get("plan_item_id") not in plan_item_ids:
                data = obj["content"]
                if isinstance(data, dict):
                    obj["content"] = {key: value for key, value in data.items() if key not in {"validation", "debug", "diagnostics"}}
                    reductions.append("project_dependency_note")
    mandatory = {dependency for key in selected if entries[key].get("type") == "note"
                 for dependency in entries[key].get("artifact_dependencies", [])}
    pending = list(mandatory)
    while pending:
        for dependency in entries[pending.pop()].get("artifact_dependencies", []):
            if dependency not in mandatory:
                mandatory.add(dependency)
                pending.append(dependency)
    omitted = []
    optional = sorted((obj for obj in objects if obj["type"] == "evidence" and obj["artifact_id"] not in mandatory),
                      key=lambda obj: float(obj["content"].get("score") or 0) if isinstance(obj["content"], dict) else 0)
    for obj in optional:
        if size() <= budget.available:
            break
        owner = entries[obj["artifact_id"]]["plan_item_id"]
        if sum(item["type"] == "evidence" and entries[item["artifact_id"]]["plan_item_id"] == owner for item in objects) <= 1:
            continue
        objects.remove(obj)
        omitted.append(obj["artifact_id"])
        reductions.append("remove_low_relevance_evidence")
        # The omission audit is part of the final serialized request. Include
        # its growing ID list while deciding whether another object must go.
        payload["omitted_artifact_ids"] = omitted
        payload["limitation"] = "部分低相关候选因上下文限制未提供，不能将省略解释为没有证据"
    if omitted:
        payload["omitted_artifact_ids"] = omitted
        payload["limitation"] = "部分低相关候选因上下文限制未提供，不能将省略解释为没有证据"
    measured = size()
    effective_count_kind = getattr(count, "kind", count_kind)
    if measured > budget.available:
        raise ContextBudgetExhausted("Relevant research context exceeds configured budget", {
            "artifact_ids": sorted(selected), "count": measured, "count_kind": effective_count_kind,
            "available": budget.available, "reductions": reductions, "omitted_artifact_ids": omitted})
    return {"context": payload, "diagnostics": {"artifact_ids": sorted(selected), "count": measured,
            "count_kind": effective_count_kind, "available": budget.available, "reductions": reductions,
            "omitted_artifact_ids": omitted}}


def check_summary_references(summary: str, registry: Mapping[str, str],
                             source_exists: Callable[[str], bool]) -> list[str]:
    """Deterministic reference gate only; semantic verification remains necessary."""
    refs = set(re.findall(r"\[(E[1-9][0-9]*)\]", summary))
    errors = [f"unresolved:{ref}" for ref in sorted(refs) if ref not in registry]
    errors.extend(f"missing_source:{ref}" for ref in sorted(refs)
                  if ref in registry and not source_exists(registry[ref]))
    if summary.strip() and not refs:
        errors.append("missing_citation")
    return errors


def check_summary(summary: str, notes: list[Mapping[str, Any]], unresolved: list[str],
                  registry: Mapping[str, str], source_exists: Callable[[str], bool]) -> list[str]:
    """Conservative deterministic gate; passing does not establish semantic support."""
    errors = check_summary_references(summary, registry, source_exists)
    by_uid = {uid: citation for citation, uid in registry.items()}
    cited = set(re.findall(r"\[(E[1-9][0-9]*)\]", summary))
    quantity = re.compile(r"(?<![\d.])\d+(?:[,.]\d+)*(?:\s*(?:亿元|万元|元|%|％|年度|年))?")
    normalize = lambda text: re.sub(r"\s+", "", text).replace(",", "").replace("％", "%")
    normalized = normalize(summary)
    summary_quantities = {normalize(value) for value in quantity.findall(summary)}
    for index, note in enumerate(notes):
        refs = note.get("evidence_refs") or []
        if not refs or any(uid not in by_uid or by_uid[uid] not in cited for uid in refs):
            errors.append(f"note_citation_missing:{index}")
        statement = str(note.get("statement") or "")
        for number in quantity.findall(statement):
            if normalize(number) not in summary_quantities:
                errors.append(f"note_quantity_missing:{index}")
                break
        as_of = str(note.get("as_of_date") or "")
        if as_of not in {"", UNKNOWN} and normalize(as_of) not in normalized:
            errors.append(f"note_date_missing:{index}")
    for index, item in enumerate(unresolved):
        if normalize(item) and normalize(item) not in normalized:
            errors.append(f"unresolved_missing:{index}")
    return errors
