"""Analysis-time cutoff and source publication eligibility.

The cutoff is a single frozen instant (or a legacy date-only cutoff parsed from
a question). Evidence may enter model context only when its publication time is
proven to be at or before that cutoff. Date-only publication metadata on an
instant cutoff is ambiguous for the same calendar day and is excluded. A
correction/version never replaces an older immutable evidence object: identity
and provenance carry source version and locator fields.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from typing import Any, Iterable, Mapping

BEIJING = timezone(timedelta(hours=8))
DATE_ONLY = re.compile(r"\d{4}-\d{2}-\d{2}")
MONTH_ONLY = re.compile(r"\d{4}-\d{2}")
YEAR_ONLY = re.compile(r"\d{4}")

ELIGIBLE = "eligible"
AFTER = "after_cutoff"
AMBIGUOUS = "publication_order_unknown"
UNKNOWN = "publication_time_unknown"


@dataclass(frozen=True)
class Cutoff:
    value: str
    date: date
    instant: datetime | None
    precise: bool


def parse_cutoff(value: str | None) -> Cutoff | None:
    """Parse a legacy YYYY-MM-DD cutoff or a timezone-aware ISO timestamp."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("Cutoff must be a string")
    text = value.strip()
    if not text:
        return None
    if DATE_ONLY.fullmatch(text):
        parsed = date.fromisoformat(text)
        if parsed.isoformat() != text:
            raise ValueError("Cutoff date must be a real calendar date")
        return Cutoff(text, parsed, None, False)
    if "T" not in text and " " not in text:
        raise ValueError("Cutoff must be a date or timezone-aware timestamp")
    try:
        instant = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("Invalid cutoff timestamp") from exc
    if instant.tzinfo is None:
        raise ValueError("Cutoff timestamp requires a timezone")
    return Cutoff(text, instant.astimezone(BEIJING).date(), instant, True)


def validate_cutoff(value: str | None) -> str | None:
    parse_cutoff(value)
    return value


def cutoff_date(cutoff: str | None) -> str | None:
    parsed = parse_cutoff(cutoff)
    return parsed.date.isoformat() if parsed else None


def _period_bounds(text: str) -> tuple[date, date] | None:
    if DATE_ONLY.fullmatch(text):
        day = date.fromisoformat(text)
        return day, day
    if MONTH_ONLY.fullmatch(text):
        year, month = map(int, text.split("-"))
        if not 1 <= month <= 12:
            return None
        start = date(year, month, 1)
        return start, date(year, month, calendar.monthrange(year, month)[1])
    if YEAR_ONLY.fullmatch(text):
        year = int(text)
        return date(year, 1, 1), date(year, 12, 31)
    return None


def publication_eligibility(published_at: Any, cutoff: str | None) -> tuple[bool, str]:
    """Return (allowed, reason_code) for one publication timestamp."""
    parsed_cutoff = parse_cutoff(cutoff)
    if parsed_cutoff is None:
        return True, ELIGIBLE
    text = "" if published_at is None else str(published_at).strip()
    if not text or text.casefold() == "unknown":
        return False, UNKNOWN
    if DATE_ONLY.fullmatch(text) or MONTH_ONLY.fullmatch(text) or YEAR_ONLY.fullmatch(text):
        try:
            bounds = _period_bounds(text)
        except ValueError:
            bounds = None
        if bounds is None:
            return False, UNKNOWN
        start, end = bounds
        if end < parsed_cutoff.date:
            return True, ELIGIBLE
        if start > parsed_cutoff.date:
            return False, AFTER
        if text == parsed_cutoff.date.isoformat() or end == parsed_cutoff.date:
            if parsed_cutoff.precise:
                return False, AMBIGUOUS
            return True, ELIGIBLE
        # A coarser period overlaps the cutoff day: the exact day is unknown.
        return False, AMBIGUOUS
    if "T" not in text and " " not in text:
        return False, UNKNOWN
    try:
        instant = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False, UNKNOWN
    if instant.tzinfo is None:
        return False, UNKNOWN
    if parsed_cutoff.precise:
        if instant <= parsed_cutoff.instant:
            return True, ELIGIBLE
        return False, AFTER
    if instant.astimezone(BEIJING).date() <= parsed_cutoff.date:
        return True, ELIGIBLE
    return False, AFTER


def cutoff_within(old_cutoff: Any, new_cutoff: str | None) -> bool:
    """Whether an old result's frozen information cutoff is safe for a new one."""
    if new_cutoff is None:
        return True
    if old_cutoff is None or str(old_cutoff).strip() == "":
        return False
    return publication_eligibility(str(old_cutoff), new_cutoff)[0]


def _mapping(item: Any) -> dict[str, Any]:
    if isinstance(item, Mapping):
        return dict(item)
    if hasattr(item, "to_dict"):
        try:
            value = item.to_dict()
            if isinstance(value, dict):
                return value
        except Exception:
            pass
    fields = {}
    for name in ("published_at", "period", "version", "report_id", "source_report_id",
                 "document_id", "chunk_id", "semantic_ref_id", "source_url", "source",
                 "source_title", "company", "page", "section", "kind", "title", "as_of_date",
                 "claim_id", "ref_id", "doc_id"):
        value = getattr(item, name, None)
        if value not in (None, ""):
            fields[name] = value
    return fields


def publication_fields(item: Any, *, metadata: bool = False) -> dict[str, str]:
    """Extract publication/provenance locator fields, resolving registered metadata."""
    row = _mapping(item)
    def text(name: str) -> str:
        value = row.get(name)
        return "" if value is None else str(value)
    result = {
        "published_at": text("published_at"), "period": text("period"),
        "version": text("version"), "report_id": text("report_id") or text("source_report_id"),
        "document_id": text("document_id"), "chunk_id": text("chunk_id") or text("semantic_ref_id"),
        "source_url": text("source_url"), "source": text("source"), "source_title": text("source_title"),
        "company": text("company"), "page": text("page"), "section": text("section"),
        "kind": text("kind") or text("source_type"), "title": text("title"),
        "as_of_date": text("as_of_date"), "claim_id": text("claim_id"),
    }
    if not metadata:
        return result
    if not (result["published_at"] and result["period"] and result["version"]):
        try:
            from aika.source_metadata import source_metadata
            found = {}
            if result["report_id"]:
                found = source_metadata(report_id=result["report_id"], company=result["company"],
                                        source_url=result["source_url"])
            elif result["chunk_id"] and not result["chunk_id"].startswith("knowledge:"):
                found = source_metadata(chunk_id=result["chunk_id"], company=result["company"])
            if found:
                result["published_at"] = result["published_at"] or found.get("published_at", "")
                result["period"] = result["period"] or found.get("period", "")
                result["version"] = result["version"] or found.get("version", "")
                result["report_id"] = result["report_id"] or found.get("report_id", "")
                result["source_url"] = result["source_url"] or found.get("source_url", "")
        except Exception:
            pass
    return result


def exclusion(item: Any, reason: str, *, stage: str, agent: str = "", metadata: bool = False) -> dict[str, Any]:
    """Metadata-only audit record; future source text never enters it."""
    fields = publication_fields(item, metadata=metadata)
    record = {"stage": stage, "reason_code": reason, "published_at": fields["published_at"] or "unknown",
              "period": fields["period"] or "unknown", "kind": fields["kind"] or "unknown"}
    for key in ("source", "source_title", "page", "section", "version", "report_id",
                "document_id", "chunk_id", "source_url", "company"):
        if fields[key]:
            record[key] = fields[key]
    if agent:
        record["agent"] = agent
    return record


def unknown_allowed(cutoff: str | None) -> bool:
    """Legacy date-only cutoffs keep their historical unknown-date candidate handling."""
    parsed = parse_cutoff(cutoff)
    return parsed is not None and not parsed.precise


def precise_cutoff(cutoff: str | None) -> bool:
    parsed = parse_cutoff(cutoff)
    return bool(parsed and parsed.precise)


def item_eligible(item: Any, cutoff: str | None, *, metadata: bool = False,
                  allow_unknown: bool = False) -> tuple[bool, str]:
    if cutoff is None:
        return True, ELIGIBLE
    fields = publication_fields(item, metadata=metadata)
    allowed, reason = publication_eligibility(fields["published_at"], cutoff)
    if not allowed and allow_unknown and not fields["published_at"] and reason == UNKNOWN:
        return True, ELIGIBLE
    return allowed, reason


def filter_items(items: Iterable[Any], cutoff: str | None, *, stage: str, agent: str = "",
                 metadata: bool = False, allow_unknown: bool | None = None) -> tuple[list[Any], list[dict[str, Any]]]:
    if allow_unknown is None:
        allow_unknown = unknown_allowed(cutoff)
    kept, excluded = [], []
    for item in items:
        allowed, reason = item_eligible(item, cutoff, metadata=metadata, allow_unknown=allow_unknown)
        if allowed:
            kept.append(item)
        else:
            excluded.append(exclusion(item, reason, stage=stage, agent=agent, metadata=metadata))
    return kept, excluded


def filter_entries(entries: Iterable[tuple[Any, str]], cutoff: str | None, *, stage: str) -> tuple[list[tuple[Any, str]], list[dict[str, Any]]]:
    allow_unknown = unknown_allowed(cutoff)
    kept, excluded = [], []
    for card, agent in entries:
        allowed, reason = item_eligible(card, cutoff, allow_unknown=allow_unknown)
        if allowed:
            kept.append((card, agent))
        else:
            excluded.append(exclusion(card, reason, stage=stage, agent=agent))
    return kept, excluded


def filter_records(records: Iterable[Any], cutoff: str | None, *, stage: str) -> tuple[list[Any], list[dict[str, Any]]]:
    return filter_items(records, cutoff, stage=stage, agent="graph", metadata=True)


def filter_hits(hits: Iterable[Any], cutoff: str | None, *, stage: str, agent: str = "") -> tuple[list[Any], list[dict[str, Any]]]:
    if cutoff is None:
        return list(hits), []
    allow_unknown = unknown_allowed(cutoff)
    kept, excluded = [], []
    for hit in hits:
        allowed, reason = item_eligible(hit, cutoff, metadata=True, allow_unknown=allow_unknown)
        # Derived dossiers/claims without a resolvable publication time are not
        # proven public by the cutoff, so they are excluded too.
        if allowed:
            kept.append(hit)
        else:
            excluded.append(exclusion(hit, reason, stage=stage, agent=agent, metadata=True))
    return kept, excluded


def filter_agent_output(agent_type: str, output: Any, cutoff: str | None, *, stage: str = "query_wave"):
    """Filter one physical retrieval result before it is stored or exposed."""
    if cutoff is None or output is None:
        return output, []
    if agent_type == "graph":
        if isinstance(output, dict):
            records, excluded = filter_records(output.get("records") or [], cutoff, stage=stage)
            result = dict(output)
            result["records"] = records
            return result, excluded
        return output, []
    if agent_type in {"rag", "research", "semantic"}:
        if isinstance(output, (list, tuple)):
            return filter_hits(output, cutoff, stage=stage, agent=agent_type)
        return output, []
    if agent_type == "graphrag" and hasattr(output, "global_hits") and hasattr(output, "local_hits"):
        from dataclasses import replace
        global_hits, left = filter_hits(output.global_hits, cutoff, stage=stage, agent=agent_type)
        local_hits, right = filter_hits(output.local_hits, cutoff, stage=stage, agent=agent_type)
        # Derived paths/rankings must be rebuilt only from eligible hits.
        filtered = replace(output, global_hits=global_hits, local_hits=local_hits,
                           paths=[], company_rankings=[], edges=[])
        return filtered, [*left, *right]
    return output, []


def unique_exclusions(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    seen, output = set(), []
    for record in records:
        if not isinstance(record, Mapping):
            continue
        import json
        key = json.dumps(record, ensure_ascii=False, sort_keys=True, default=str)
        if key in seen:
            continue
        seen.add(key)
        output.append(dict(record))
    return output
