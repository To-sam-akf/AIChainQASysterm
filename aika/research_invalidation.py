"""Pure source-loss projection for research execution checkpoints.

Original artifacts, receipts and model reservations are never edited here. The
caller writes returned objects and commits the projection through the dedicated
source-invalidation transition before executing another graph node.
"""
from __future__ import annotations

from dataclasses import is_dataclass, replace
from typing import Any

from aika.agents.centralized import EvidenceCandidate, ReviewReport, candidate_id
from aika.agents.coverage import CoverageReport, EvidenceGap
from aika.research_operations import OperationBlocked
from aika.research_plan import digest, plain
from aika.research_state import ArtifactEntry, PlanItem, ResearchPlan


def source_invalidation(state, graph_state: dict[str, Any], source_status):
    """Return an immutable recovery projection, or None when nothing changed.

    The checker returns valid/deleted/stale/unavailable. Availability errors are
    not deletion evidence, so they stop recovery without revoking completed work.
    """
    if state.status == "completed":
        return None
    from aika.research_runtime import source_dependencies

    checked = {}
    def status(source):
        data = source.model_dump(mode="json") if hasattr(source, "model_dump") else dict(source)
        key = (data["source_id"], data["version"], data["content_hash"])
        if key not in checked:
            try:
                result = source_status(source)
            except Exception:
                result = "unavailable"
            if result not in {"valid", "deleted", "stale"}:
                raise OperationBlocked("source_unavailable", "来源状态暂时无法核验，已保留完成历史",
                                       "检查资料服务后再次核对原版本，不要重新收录资料")
            checked[key] = result
        return checked[key]

    def dependencies(value):
        return source_dependencies(plain(value))

    previous = dict(getattr(state, "invalidated_artifacts", {}))
    invalidated = {key: {"reason_code": value, "sources": [], "dependencies": []} if isinstance(value, str) else dict(value)
                   for key, value in previous.items()}
    for key, entry in state.manifest.items():
        if key in previous:
            continue
        invalid = []
        for source in entry.source_dependencies:
            result = status(source)
            if result != "valid":
                invalid.append({**source.model_dump(mode="json"), "state": result})
        if invalid:
            invalidated[key] = {"reason_code": "source_deleted" if any(s["state"] == "deleted" for s in invalid) else "source_unavailable",
                                "sources": invalid, "dependencies": []}
    changed = True
    while changed:
        changed = False
        for key, entry in state.manifest.items():
            if key in invalidated:
                continue
            parents = sorted(set(entry.artifact_dependencies) & invalidated.keys())
            if parents:
                invalidated[key] = {"reason_code": "source_deleted" if any(invalidated[p]["reason_code"] == "source_deleted" for p in parents) else "source_unavailable",
                                    "sources": [], "dependencies": parents}
                changed = True

    # DTO fields may contain new query output that has not yet been registered as
    # evidence. Check it too; filtering must not depend on an evidence-only index.
    inline_invalid = False
    def valid(value):
        nonlocal inline_invalid
        results = [status(source) for source in dependencies(value)]
        if any(result != "valid" for result in results):
            inline_invalid = True
            return False
        return True

    graph = dict(graph_state)
    entries = [entry for entry in graph.get("candidate_entries", []) if valid(entry[0])]
    candidates = [candidate for candidate in graph.get("candidates", []) if valid(candidate.card)]
    for name in ("raw_cards", "evidence_cards"):
        graph[name] = [card for card in graph.get(name, []) if valid(card)]
    if "wave_results" in graph:
        graph["wave_results"] = [result for result in graph["wave_results"] if valid(result.output)]
    if "retrieval_outputs" in graph:
        graph["retrieval_outputs"] = [output for output in graph["retrieval_outputs"] if valid(output)]
    for name in ("all_tool_calls", "trace"):
        if name in graph:
            graph[name] = [value for value in graph[name] if valid(value)]
    retrieval = graph.get("retrieval_state")
    if retrieval is not None:
        changes = {"reranker": {}}
        for name in ("graph_records", "rag_hits", "research_hits", "semantic_hits"):
            changes[name] = [value for value in getattr(retrieval, name, []) if valid(value)]
        if getattr(retrieval, "graphrag", None) is not None and not valid(retrieval.graphrag):
            changes["graphrag"] = None
        if is_dataclass(retrieval):
            graph["retrieval_state"] = replace(retrieval, **changes)
    if not (set(invalidated) - set(previous)) and not inline_invalid:
        return None

    affected = set()
    for item in state.plan.items:
        refs = set([*item.result_refs, *item.evidence_refs, *item.gap_refs])
        refs.update(ref for cell in item.coverage_cells for ref in cell.evidence_refs)
        if refs & invalidated.keys():
            affected.add(item.id)
    for receipt in state.assignment_receipts.values():
        if set(receipt.artifact_refs) & invalidated.keys():
            affected.update(receipt.plan_item_ids or [receipt.plan_item_id])
    changed = True
    while changed:
        changed = False
        for item in state.plan.items:
            if item.id not in affected and set(item.dependencies) & affected:
                affected.add(item.id)
                changed = True

    # If only an unreviewed query/candidate changed, do not revoke unrelated
    # completed company items. Its removed candidate still creates coverage gaps.
    additions, objects = {}, {}
    def artifact(owner, kind, payload, deps=()):
        content_hash = digest(payload)
        key = "artifact-" + digest([owner, kind, "review", content_hash, list(deps)])
        additions[key] = ArtifactEntry(artifact_id=key, content_hash=content_hash, type=kind,
            plan_item_id=owner, stage="review", artifact_dependencies=list(deps))
        objects[content_hash] = payload
        return key

    items, gaps = [], []
    for item in state.plan.items:
        if item.id not in affected:
            items.append(item)
            continue
        cells = []
        for cell in item.coverage_cells:
            refs = [ref for ref in cell.evidence_refs if ref not in invalidated]
            lost = len(refs) != len(cell.evidence_refs)
            data = cell.model_dump(mode="json")
            if lost:
                data.update(evidence_refs=refs, status="satisfied" if refs else "missing",
                            reason=None if refs else "原来源已删除或版本失效，当前结论缺少有效原文")
            cells.append(data)
            if data["status"] != "satisfied":
                gaps.append(EvidenceGap(coverage=cell.coverage, reason=data.get("reason") or "来源失效后覆盖不足",
                    query_suffix="", companies=[item.company] if item.company else [], period=cell.period,
                    dimension=cell.dimension, condition=cell.condition, gap_key=cell.key, plan_item_ids=[item.id]))
        reason = "原来源已删除或版本失效，已撤销完成状态；本次仅使用有效证据生成缺口报告"
        gap = artifact(item.id, "gap", {"reason": reason, "reason_code": "source_deleted" if any(
            record["reason_code"] == "source_deleted" for record in invalidated.values()) else "source_unavailable",
            "invalidated_artifact_ids": sorted(set([*item.result_refs, *item.evidence_refs]) & invalidated.keys())})
        evidence = [ref for ref in item.evidence_refs if ref not in invalidated]
        note = artifact(item.id, "note", {"statement": reason, "status": "unverified",
            "coverage": cells, "evidence_refs": evidence, "unresolved": [reason]}, [*evidence, gap])
        values = item.model_dump(mode="json")
        values.update(status="blocked", outcome=None, reason=reason, coverage_cells=cells,
            evidence_refs=evidence, result_refs=[*[ref for ref in item.result_refs if ref not in invalidated], note],
            gap_refs=list(dict.fromkeys([*[ref for ref in item.gap_refs if ref not in invalidated], gap])),
            completion_criteria=[{**criterion.model_dump(mode="json"), "satisfied": False} for criterion in item.completion_criteria])
        items.append(PlanItem.model_validate(values))
        if not item.coverage_cells and item.kind != "comparison":
            gaps.append(EvidenceGap(coverage="source_evidence", reason=reason, query_suffix="",
                companies=[item.company] if item.company else [], gap_key=digest(["source_invalidated", item.id]),
                plan_item_ids=[item.id]))

    plan_data = state.plan.model_dump(mode="json")
    if affected:
        revision = state.plan.plan_revision + 1
        def refs(item):
            return list(dict.fromkeys([*item.result_refs, *item.evidence_refs, *item.gap_refs]))
        plan_data.update(plan_revision=revision, items=[item.model_dump(mode="json") for item in items],
            change_log=[*plan_data["change_log"], {"revision": revision, "reason": "来源失效：撤销受影响完成状态并保留历史成果",
                "item_ids": sorted(affected), "before_refs": {item.id: refs(item) for item in state.plan.items if item.id in affected},
                "after_refs": {item.id: refs(item) for item in items if item.id in affected}}])
    plan_data["stop_reason"] = "source_invalidated"
    # A plan-level reason is itself a plan update and must have a logged revision.
    if not affected and plan_data["stop_reason"] != state.plan.stop_reason:
        revision = state.plan.plan_revision + 1
        plan_data.update(plan_revision=revision, change_log=[*plan_data["change_log"],
            {"revision": revision, "reason": "来源失效：过滤尚未采用的候选证据", "item_ids": []}])
    plan = ResearchPlan.model_validate(plan_data)

    if not candidates and entries:
        by_key = {}
        for card, agent in entries:
            key = candidate_id(card)
            by_key.setdefault(key, EvidenceCandidate(key, card, agent))
        candidates = [by_key[key] for key in sorted(by_key)]
    graph["candidate_entries"], graph["candidates"] = entries, candidates
    existing = graph.get("coverage_report")
    if existing is None and graph.get("review_report") is not None:
        existing = graph["review_report"].coverage
    old_gaps = [gap for gap in getattr(existing, "gaps", []) if not (set(gap.plan_item_ids) & affected)]
    all_gaps = [*old_gaps, *gaps]
    missing = list(dict.fromkeys([*getattr(existing, "missing", []), *(gap.coverage for gap in all_gaps)]))
    if inline_invalid and not missing:
        missing.append("source_evidence")
        all_gaps.append(EvidenceGap(coverage="source_evidence", reason="部分查询来源已删除或版本失效，结果仅覆盖剩余有效资料", query_suffix=""))
    coverage = CoverageReport(status="warn", required=list(getattr(existing, "required", state.plan.required_coverage)),
        satisfied=[value for value in getattr(existing, "satisfied", []) if value not in missing], missing=missing,
        gaps=all_gaps, stop_reason="no_new_evidence", retrieval_round=state.round_index,
        max_retrieval_rounds=getattr(existing, "max_retrieval_rounds", max(0, state.budget.limits.max_retrieval_rounds - 1)))
    accepted = set(getattr(graph.get("review_report"), "accepted_ids", []))
    if graph.get("review_report") is None:
        accepted = {candidate.candidate_id for candidate in candidates}
    graph["coverage_report"] = coverage
    graph["review_report"] = ReviewReport(accepted_ids=[candidate.candidate_id for candidate in candidates if candidate.candidate_id in accepted],
        rejected_ids=[], conflicts=[], coverage=coverage, source="source_recovery", degraded=True,
        error="来源失效后使用有效证据生成受限报告")
    if graph.get("retrieval_state") is not None:
        graph["retrieval_state"] = replace(graph["retrieval_state"], coverage_report=coverage)
    graph.setdefault('assignments', [])
    graph.setdefault('wave_results', [])
    graph.update(planned_assignments=[], source_recovery=True)
    for key in ("answer", "reasoning_content", "answer_call", "result", "generation_id", "generation_diagnostics", "refused_metric", "generation_context", "summary_metadata"):
        graph.pop(key, None)
    return {"invalidated_artifacts": {key: record["reason_code"] for key, record in invalidated.items()},
            "invalidation_details": invalidated, "plan": plan, "manifest_additions": additions,
            "objects": objects, "graph_state": graph, "affected_item_ids": sorted(affected),
            "reason_code": "source_deleted" if any(value["reason_code"] == "source_deleted" for value in invalidated.values()) else "source_unavailable"}


invalidate_sources = source_invalidation
