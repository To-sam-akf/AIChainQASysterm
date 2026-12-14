"""Public research projections and durable event indexes. No execution or writes.

Conversation JSON remains authoritative. These projections never deserialize a
graph checkpoint or read artifact bodies into a snapshot.
"""
from __future__ import annotations

import copy
import json
import re

PUBLIC_ARTIFACT_TYPES = {"evidence", "note", "question", "gap", "query_result", "draft", "final_result"}
STATUSES = {"pending", "running", "interrupted", "blocked", "failed", "completed"}
ENVELOPE = {"type", "event_id", "seq", "task_id", "conversation_id", "attempt_id", "revision", "base_revision", "created_at"}
EVENT_FIELDS = {
    "task": {"status", "outcome", "lead_role_id", "action", "reason_code", "public_message", "safe_next_action"},
    "progress": {"stage", "message"},
    "answer_delta": {"content", "generation_id"},
    "draft_replaced": {"generation_id"},
    "error": {"message", "reason_code", "safe_next_action"},
    "role_event": {"role_id", "step_id", "stage", "assignment_id", "status", "summary", "reason", "references", "document", "evidence_gaps", "conflicts"},
    "research_state": {"state"},
    "plan_updated": {"plan_revision", "items", "removed_ids", "stop_reason", "change_log"},
    "workspace_updated": {"manifest", "citation_registry", "invalidated_ids", "report_artifact_id", "import_provenance"},
}
_PRIVATE = re.compile(r"(?i)(?:api_?key|password|secret|credential|authorization|access_token|refresh_token|client|session|callback|traceback|endpoint|base_url)")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9_.-]{1,160}$")


def safe_json(value):
    """Drop private keys and non-JSON runtime values, including legacy extras."""
    if isinstance(value, dict):
        return {k: safe_json(v) for k, v in value.items() if isinstance(k, str) and not _PRIVATE.search(k)}
    if isinstance(value, list):
        return [safe_json(item) for item in value]
    if type(value) in (str, int, float, bool, type(None)):
        if isinstance(value, str):
            value = re.sub(r"(?i)(?:sk-[a-z0-9_-]{8,}|bearer\s+\S+)", "[已脱敏]", value)
            value = re.sub(r"(?i)((?:[a-z0-9_]*(?:api_?key|password|secret|access_token|refresh_token))\s*[=:]\s*)[^\s,;\"']+", r"\1[已脱敏]", value)
            value = re.sub(r"(?i)([a-z][a-z0-9+.-]*://)[^/\s@]+@", r"\1[已脱敏]@", value)
        return value
    return None


def identifier(value):
    return value if isinstance(value, str) and _IDENTIFIER.fullmatch(value) and value not in {".", ".."} else None


def last_seq(turn):
    events = turn.get("events")
    return max((e["seq"] for e in events if isinstance(e, dict) and type(e.get("seq")) is int and e["seq"] >= 0), default=0) if isinstance(events, list) else 0


def public_manifest(raw):
    manifest = raw.get("manifest") if isinstance(raw.get("manifest"), dict) else {}
    invalidated = raw.get("invalidated_artifacts") or {}
    keys = {key for key, entry in manifest.items() if identifier(key) and isinstance(entry, dict) and entry.get("type") in PUBLIC_ARTIFACT_TYPES}
    fields = {"artifact_id", "type", "content_hash", "plan_item_id", "stage", "available", "evidence_uid", "purpose", "source_dependencies", "origin_task_id", "origin_artifact_id"}
    result = {}
    for key in sorted(keys):
        entry = {k: v for k, v in manifest[key].items() if k in fields}
        entry["artifact_dependencies"] = [ref for ref in manifest[key].get("artifact_dependencies", []) if ref in keys]
        if key in invalidated:
            entry.update(available=False, reason_code=invalidated[key])
        result[key] = safe_json(entry)
    return result


def artifact_validity(raw, *, source_checks=True):
    """Check source/dependency closure independently for each immutable artifact.

    Historical invalidated objects must not poison independent current outputs.
    No bodies, graph DTOs, model calls or retrieval queries are used here.
    """
    from aika import api_deps
    from aika.research_runtime import live_source_status
    manifest = raw.get("manifest") if isinstance(raw.get("manifest"), dict) else {}
    invalidated = raw.get("invalidated_artifacts") or {}
    results, sources, visiting = {}, {}, set()
    def visit(key):
        if key in results:
            return results[key]
        entry = manifest.get(key)
        if key in visiting or not isinstance(entry, dict) or not entry.get("available", True):
            results[key] = "unavailable"
            return "unavailable"
        if key in invalidated:
            results[key] = "deleted" if invalidated[key] == "source_deleted" else "unavailable"
            return results[key]
        visiting.add(key)
        statuses = []
        for source in entry.get("source_dependencies", []):
            identity = (source.get("source_id"), source.get("version"))
            if identity not in sources:
                try:
                    sources[identity] = live_source_status(source, retrieval_store=api_deps.source_reader().store) if source_checks else "unavailable"
                except Exception:
                    sources[identity] = "unavailable"
            statuses.append(sources[identity])
        statuses.extend(visit(ref) for ref in entry.get("artifact_dependencies", []))
        visiting.remove(key)
        results[key] = next((status for status in ("deleted", "unavailable", "stale") if status in statuses), "valid")
        return results[key]
    for key in manifest:
        visit(key)
    return results


def public_plan(raw, manifest):
    plan = raw.get("plan") if isinstance(raw.get("plan"), dict) else {}
    result = safe_json({key: plan[key] for key in ("plan_revision", "items", "change_log", "max_items", "required_coverage", "success_criteria", "stop_reason") if key in plan})
    for item in result.get("items", []):
        for key in ("result_refs", "evidence_refs", "gap_refs"):
            item[key] = [ref for ref in item.get(key, []) if ref in manifest]
        for key in ("execution_keys", "attempted_inputs"):
            item.pop(key, None)
    return result


def budget_view(raw):
    budget = raw.get("budget") if isinstance(raw.get("budget"), dict) else {}
    result = safe_json({key: budget[key] for key in ("limits", "calls_reserved", "calls_used", "retrieval_rounds_started", "retries_started") if key in budget})
    limits = result.get("limits", {})
    if type(limits.get("max_calls")) is int and type(result.get("calls_reserved")) is int:
        result["remaining_calls"] = max(0, limits["max_calls"] - result["calls_reserved"])
    config = raw.get("effective_config") or {}
    result["context"] = {key: config[key] for key in ("context_window", "context_output_reserve", "context_overhead", "context_margin", "context_count_mode") if key in config}
    return result


def state_index(raw):
    fields = ("status", "outcome", "checkpoint_id", "revision", "attempt_id", "last_completed_node", "next_node", "round_index", "reason_code", "public_message", "safe_next_action", "can_resume")
    return {**{key: raw.get(key) for key in fields}, "budget": budget_view(raw)}


def transition_events(old, new):
    """Called only by the writer, within the same atomic commit as new state."""
    before, after = old.model_dump(mode="json"), new.model_dump(mode="json")
    events = [{"type": "research_state", "state": state_index(after)}]
    old_manifest, manifest = public_manifest(before), public_manifest(after)
    old_plan, plan = public_plan(before, old_manifest), public_plan(after, manifest)
    if old_plan != plan:
        old_items = {item["id"]: item for item in old_plan.get("items", [])}
        items = {item["id"]: item for item in plan.get("items", [])}
        events.append({"type": "plan_updated", "plan_revision": plan.get("plan_revision", 0),
            "items": [item for key, item in items.items() if item != old_items.get(key)],
            "removed_ids": sorted(old_items.keys() - items.keys()), "stop_reason": plan.get("stop_reason"),
            "change_log": [entry for entry in plan.get("change_log", []) if entry not in old_plan.get("change_log", [])]})
    citations = {k: v for k, v in after.get("citation_registry", {}).items() if v in {e.get("evidence_uid") for e in manifest.values()}}
    if (old_manifest != manifest or before.get("citation_registry") != after.get("citation_registry")
            or before.get("import_provenance") != after.get("import_provenance")
            or before.get("report_artifact_id") != after.get("report_artifact_id")):
        events.append({"type": "workspace_updated", "manifest": {k: v for k, v in manifest.items() if v != old_manifest.get(k)},
            "invalidated_ids": sorted(k for k, v in manifest.items() if not v.get("available", True)),
            "citation_registry": citations, "report_artifact_id": after.get("report_artifact_id"),
            "import_provenance": safe_json(after.get("import_provenance", []))})
    if old.status != new.status:
        events.append({"type": "task", "status": new.status, "outcome": new.outcome,
            "reason_code": new.reason_code, "public_message": new.public_message})
    return events


def public_event(event, *, research=False):
    kind = event.get("type")
    fields = ENVELOPE | EVENT_FIELDS.get(kind, set())
    result = safe_json({k: v for k, v in event.items() if k in fields})
    if kind == "research_state":
        result.setdefault("state", {})
    elif kind == "plan_updated":
        for key, default in (("items", []), ("removed_ids", []), ("change_log", []), ("plan_revision", 0)):
            result.setdefault(key, default)
    elif kind == "workspace_updated":
        for key, default in (("manifest", {}), ("citation_registry", {}), ("invalidated_ids", [])):
            result.setdefault(key, default)
    if research and kind == "role_event":
        # Real role summaries remain visible; raw evidence is loaded by citation.
        result["references"] = [{k: v for k, v in ref.items() if k in {"citation_id", "artifact_id", "source", "page", "period", "published_at", "source_deleted"}}
                                for ref in result.get("references", []) if isinstance(ref, dict)]
    return result


def snapshot(turn, conversation_id):
    raw = turn.get("research") if isinstance(turn.get("research"), dict) else {}
    from aika.research_state import readable_research
    if raw:
        try:
            raw = readable_research(raw).model_dump(mode="json")
        except (ValueError, TypeError):
            raw = {key: identifier(raw.get(key)) for key in ("attempt_id", "checkpoint_id")}
    recovery = safe_json(turn.get("recovery") or {})
    manifest = public_manifest(raw)
    generation = next((e.get("generation_id") for e in reversed(turn.get("events", [])) if isinstance(e, dict) and e.get("type") == "draft_replaced"), None)
    return {"conversation_id": conversation_id, "task_id": identifier(turn.get("task_id")),
        **state_index(raw), "status": turn.get("status", "completed"), "outcome": turn.get("outcome", raw.get("outcome")),
        "last_seq": last_seq(turn), "generation_id": generation,
        "answer": turn.get("answer", ""), "plan": public_plan(raw, manifest), "manifest": manifest,
        "citation_registry": {k: v for k, v in raw.get("citation_registry", {}).items() if v in {e.get("evidence_uid") for e in manifest.values()}},
        "report_artifact_id": raw.get("report_artifact_id"), "recovery": recovery,
        "can_resume": bool(recovery.get("can_resume", False)),
        "attempts": safe_json(raw.get("attempts", [])), "resume_operations": safe_json(turn.get("resume_operations", [])),
        "import_provenance": safe_json(raw.get("import_provenance", [])),
        "import_selection": safe_json(turn.get("import_selection")),
        "source_redacted": bool(turn.get("source_redacted")), "source_stale": bool(turn.get("source_stale")),
        "source_unavailable": bool(turn.get("source_unavailable"))}


def _turn_policy(source, visible, *, source_checks=True):
    if source.get("research_enabled") is False:
        return visible, {}, {}, False, False, False
    hidden = bool(visible.get("source_redacted"))
    raw = source.get("research") if isinstance(source.get("research"), dict) else {}
    try:
        from aika.research_state import readable_research
        raw = readable_research(raw).model_dump(mode="json") if raw else {}
    except (ValueError, TypeError):
        raw = {}
    validity = artifact_validity(raw, source_checks=source_checks)
    bad_sources = any(status != "valid" for status in validity.values())
    mask_events = hidden or bad_sources
    report_valid = raw.get("report_artifact_id") and validity.get(raw["report_artifact_id"]) == "valid"
    if report_valid and hidden:
        # The new report was generated from valid evidence after invalidation.
        # Old event bodies and legacy result diagnostics may still refer to A.
        visible = {**source, "source_redacted": False, "source_unavailable": False}
        hidden = False
    elif any(status in {"deleted", "unavailable"} for status in validity.values()) and not report_valid:
        hidden = True
        visible = {**visible, "source_redacted": True, "source_unavailable": "unavailable" in validity.values()}
    return visible, raw, validity, hidden, mask_events, report_valid


def _source_state(visible, validity, hidden, mask_events):
    """Small per-connection policy identity, never a progress/source cache."""
    import hashlib
    bad = sorted((key, value) for key, value in validity.items() if value != 'valid')
    flags = (hidden, mask_events, bool(visible.get('source_unavailable')),
             bool(visible.get('source_stale')))
    if not bad and not any(flags):
        return None
    return hashlib.sha256(json.dumps((flags, bad, visible.get('source_versions', [])),
                                    sort_keys=True).encode()).hexdigest()


def public_increment(store, conversation, task_id, after_seq):
    """Check all sources, but publicly project only the newly committed events."""
    from aika import api_projection
    source = next(turn for turn in conversation['turns'] if turn.get('task_id') == task_id)
    if source.get("research_enabled") is False:
        return [public_event(event, research=False) for event in source.get("events", [])
                if isinstance(event, dict) and type(event.get("seq")) is int and event["seq"] > after_seq], None, False
    visible = dict(source)
    try:
        deleted, active = api_projection.source_policy_inputs(conversation)
        affected, stale = api_projection.legacy_turn_policy(source, deleted, active)
        if affected:
            visible['source_redacted'] = True
        elif stale:
            visible.update(source_stale=True, source_versions=stale)
    except Exception:
        if api_projection.has_dynamic_source(source):
            visible.update(source_unavailable=True, source_redacted=True)
    visible, raw, validity, hidden, mask_events, report_valid = _turn_policy(source, visible)
    events = []
    for event in source.get('events', []):
        if not isinstance(event, dict) or type(event.get('seq')) is not int or event['seq'] <= after_seq:
            continue
        if mask_events:
            event = {k: v for k, v in event.items() if k in ENVELOPE | {'status', 'role_id', 'step_id', 'generation_id', 'stage'}}
        events.append(public_event(event, research='research' in source))
    return events, _source_state(visible, validity, hidden, mask_events), hidden


def public_conversation(store, conversation, *, source_checks=True):
    """Use one captured JSON document; online checks never reread task progress."""
    from aika import api_projection
    original = conversation if all("recovery" in turn for turn in conversation["turns"]) else store.with_research_views(conversation)
    try:
        if source_checks:
            redacted = api_projection.redact_deleted_sources(copy.deepcopy(original))
        else:
            redacted = copy.deepcopy(original)
            for turn in redacted["turns"]:
                if turn.get("research_enabled") is not False and api_projection.has_dynamic_source(turn):
                    turn.update(source_unavailable=True, source_redacted=True)
    except Exception:
        # Still expose readable recovery metadata, but never unchecked content.
        redacted = copy.deepcopy(original)
        for turn in redacted["turns"]:
            if turn.get("research_enabled") is not False and api_projection.has_dynamic_source(turn):
                turn.update(source_unavailable=True, source_redacted=True)
    result = {key: safe_json(original[key]) for key in ("id", "title", "created_at", "updated_at", "pinned", "deletion") if key in original}
    result["turns"] = []
    turn_fields = {"investment_research", "task_id", "request_id", "created_at", "question", "answer", "status", "outcome", "error", "lead_role_id", "thinking_enabled", "reasoning_effort", "research_enabled", "result", "recovery", "import_selection", "source_redacted", "source_unavailable", "source_stale", "source_versions"}
    for source, visible in zip(original["turns"], redacted["turns"]):
        visible, raw, validity, hidden, mask_events, report_valid = _turn_policy(source, visible, source_checks=source_checks)
        turn = safe_json({k: v for k, v in visible.items() if k in turn_fields})
        if hidden or (report_valid and mask_events):
            # Retain the legacy result interface without its derived content.
            turn["result"] = {key: ([] if isinstance(value, list) else {} if isinstance(value, dict) else "") for key, value in (source.get("result") or {}).items()}
            if hidden:
                turn.update(answer="[来源无法使用，相关研究成果已隐藏]", error="来源无法使用，相关研究成果已隐藏")
            else:
                turn["result"]["answer"] = turn.get("answer", "")
        events = []
        for event in source.get("events", []) if isinstance(source.get("events"), list) else []:
            if not isinstance(event, dict):
                continue
            if mask_events:
                event = {k: v for k, v in event.items() if k in ENVELOPE | {"status", "role_id", "step_id", "generation_id", "stage"}}
            events.append(public_event(event, research="research" in source))
        turn["events"] = events
        if source.get("task_id"):
            projected_source = {**source, **turn}
            snap = snapshot(projected_source, original["id"])
            if hidden:
                snap["plan"] = {"plan_revision": snap["plan"].get("plan_revision", 0), "items": [
                    {**{k: item.get(k) for k in ("id", "kind", "status", "dependencies", "result_refs", "evidence_refs", "gap_refs")}, "goal": "来源无法使用，内容已隐藏"}
                    for item in snap["plan"].get("items", [])]}
                snap["import_provenance"] = []
            for key, entry in snap["manifest"].items():
                status = validity.get(key, "unavailable")
                if status != "valid":
                    entry.update(available=False, reason_code={"deleted": "source_deleted", "stale": "source_stale"}.get(status, "source_unavailable"))
            turn["research_snapshot"] = snap
            # Compatibility public research shape, without runtime configuration.
            if "research" in source:
                turn["research"] = {key: snap[key] for key in ("task_id", "attempt_id", "revision", "checkpoint_id", "status", "outcome", "plan", "manifest", "budget", "citation_registry", "attempts", "import_provenance")}
        result["turns"].append(turn)
    return result
