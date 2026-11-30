"""Deterministic scoring over trusted, versioned judgments; no model inference."""
from __future__ import annotations

import math
from typing import Any

from .schema import require, validate_case


def interval(lower: float, upper: float | None = None, *, pending: bool = False) -> dict[str, Any]:
    upper = lower if upper is None else upper
    return {"value": lower if lower == upper else None, "lower": lower, "upper": upper,
            "status": "provisional" if pending or lower != upper else "scored", "reason": None}


def na(reason: str) -> dict[str, Any]:
    return {"value": None, "lower": None, "upper": None, "status": "not_applicable", "reason": reason}


def covered_units(case: dict[str, Any], anchor_ids: set[str]) -> set[str]:
    return {u["unit_id"] for u in case["units"]
            if u["status"] == "supported" and any(set(s) <= anchor_ids for s in u["evidence_sets"])}


def score_retrieval(case: dict[str, Any], ranked_chunk_ids: list[str], *, k: int,
                    run_status: str = "ok") -> dict[str, Any]:
    validate_case(case)
    require(type(k) is int and k > 0, "K must be a positive integer")
    require(isinstance(ranked_chunk_ids, list) and all(isinstance(x, str) and x.strip() for x in ranked_chunk_ids), "ranked IDs must be nonempty strings")
    require(run_status in {"ok", "failed", "timeout", "invalid_config"}, "invalid run_status")
    require(case["mapping_status"] != "unbound", "actual chunk-to-anchor mapping is unbound; no retrieval score")
    # Deduplicate exact chunk IDs before selecting K; duplicate facts at distinct chunks remain slots.
    hits, seen = [], set()
    raw_duplicates = consumed = 0
    for chunk_id in ranked_chunk_ids if run_status == "ok" else []:
        if len(hits) == k:
            break
        consumed += 1
        if chunk_id in seen:
            raw_duplicates += 1
            continue
        seen.add(chunk_id)
        hits.append(chunk_id)
    unknown = []
    anchors: set[str] = set()
    direct = broad = duplicate_facts = contradictions = 0
    first_direct = 0
    gains = []
    for rank, chunk_id in enumerate(hits, 1):
        j = case["judgments"].get(chunk_id)
        if j is None:
            unknown.append(rank)
            gains.append(0)  # A placeholder only; main nDCG becomes an interval, never a zero label.
            continue
        grade = j["grade"]
        gains.append(2 ** grade - 1)
        broad += grade >= 1
        contradictions += bool(j.get("contradiction"))
        if grade != 2:
            continue
        direct += 1
        first_direct = first_direct or rank
        new_anchors = set(j["anchor_ids"])
        affected = {u["unit_id"] for u in case["units"]
                    if any(set(s) & new_anchors for s in u["evidence_sets"])}
        if new_anchors <= anchors or affected <= covered_units(case, anchors):
            duplicate_facts += 1
        anchors.update(new_anchors)
    covered = covered_units(case, anchors)
    pending = bool(unknown) or case["judgment_pool_status"] == "pending"
    q = len(unknown)
    metrics = {
        "direct_precision": interval(direct / k, (direct + q) / k, pending=pending),
        "broad_precision": interval(broad / k, (broad + q) / k, pending=pending),
        "fact_duplicate_rate": interval(duplicate_facts / k, (duplicate_facts + q) / k, pending=pending),
        "unjudged_rate": interval(q / k),
    }
    sufficient = case["sufficient_sets"]
    if sufficient:
        recall = max(len(covered & set(s)) / len(s) for s in sufficient)
        complete = float(any(set(s) <= covered for s in sufficient))
        coverage = {"evidence_recall": interval(recall, 1.0 if q else recall, pending=pending),
                    "complete_evidence": interval(complete, 1.0 if q else complete, pending=pending)}
    else:
        coverage = {n: na("no positive sufficient evidence; evaluate boundary behavior")
                    for n in ["evidence_recall", "complete_evidence"]}
    for name in ["evidence_recall", "complete_evidence"]:
        metrics[name] = coverage[name] if case["coverage_scope"] == "full" else na("not a fully answerable positive claim")
        metrics["answerable_part_" + name] = coverage[name] if case["coverage_scope"] == "answerable_part" else na("no separate partial-answer scope")
    metric_paths = [p for p in case["paths"] if p["path_id"] in case["metric_path_ids"]]
    if case["path_metric_applicable"]:
        hit = float(any(set(p["edge_unit_ids"]) <= covered for p in metric_paths))
        metrics["valid_path_hit"] = interval(hit, 1.0 if q else hit, pending=pending)
    else:
        metrics["valid_path_hit"] = na("no accepted multi-hop path task; rejected paths never count")
    if case["coverage_scope"] == "boundary_only":
        metrics["hit"] = na("no positive evidence target")
        metrics["mrr"] = na("no positive evidence target")
    else:
        hit = float(bool(first_direct))
        reciprocal = 1.0 / first_direct if first_direct else 0.0
        metrics["hit"] = interval(hit, 1.0 if q else hit, pending=pending)
        metrics["mrr"] = interval(reciprocal, max(reciprocal, 1.0 / unknown[0]) if q else reciprocal, pending=pending)
    ideal = sorted((2 ** j["grade"] - 1 for j in case["judgments"].values()), reverse=True)[:k]
    dcg = lambda values: sum(v / math.log2(i + 2) for i, v in enumerate(values))
    idcg = dcg(ideal)
    if pending:
        metrics["ndcg"] = interval(0.0, 1.0, pending=True)
        metrics["ndcg"]["reason"] = "unresolved labels/ideal ranking; conservative bounds over the declared pool"
    else:
        metrics["ndcg"] = interval(dcg(gains) / idcg) if idcg else na("declared judged pool has no positive gain")
    if run_status == "invalid_config":
        metrics = {name: na("invalid configuration: exclude from valid comparison, retain run record") for name in metrics}
    return {"case_id": case["case_id"], "group_id": case["group_id"], "category": case["category"],
            "k": k, "run_status": run_status,
            "status": "invalid" if run_status == "invalid_config" else "provisional" if pending else "scored",
            "coverage_scope": case["coverage_scope"], "mapping_status": case["mapping_status"],
            "metrics": metrics, "details": {"selected_unique_chunk_ids": hits, "raw_slots_consumed": consumed,
                "exact_chunk_duplicates_removed": raw_duplicates, "returned_unique_count": len(hits),
                "empty_slots": k - len(hits), "unjudged_chunk_ids": [hits[i - 1] for i in unknown],
                "covered_unit_ids": sorted(covered), "covered_anchor_ids": sorted(anchors),
                "sufficient_set_lengths": [len(s) for s in sufficient],
                "matched_path_ids": [p["path_id"] for p in metric_paths if set(p["edge_unit_ids"]) <= covered],
                "contradiction_chunks": contradictions}}


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """One row per case for one K/variant/replicate; no optimistic determined-only means."""
    require(bool(rows), "cannot aggregate empty results")
    require(len({r["case_id"] for r in rows}) == len(rows), "duplicate cases: split variants/replicates before aggregation")
    require(len({r.get("k") for r in rows}) == 1, "do not aggregate different K values")
    names = set(rows[0]["metrics"])
    require(all(set(r["metrics"]) == names for r in rows), "incompatible metric sets")
    summary = {}
    for name in sorted(names):
        all_values = [r["metrics"][name] for r in rows]
        values = [v for v in all_values if v["status"] != "not_applicable"]
        provisional = sum(v["status"] == "provisional" for v in values)
        determined = sum(v["value"] is not None for v in values)
        lower = sum(v["lower"] for v in values) / len(values) if values else None
        upper = sum(v["upper"] for v in values) / len(values) if values else None
        summary[name] = {"mean": lower if values and lower == upper else None,
                         "lower": lower, "upper": upper, "applicable_cases": len(values),
                         "not_applicable_cases": len(all_values) - len(values),
                         "determined_cases": determined, "provisional_cases": provisional}
    return {"cases": len(rows), "independent_fact_groups": len({r["group_id"] for r in rows}),
            "failed_cases": sum(r["run_status"] in {"failed", "timeout"} for r in rows),
            "invalid_cases": sum(r["run_status"] == "invalid_config" for r in rows),
            "provisional_cases": sum(r["status"] == "provisional" for r in rows), "metrics": summary}


def score_answer(case: dict[str, Any], judgment: dict[str, Any]) -> dict[str, Any]:
    """Consume explicit external semantic judgments; never infer them from model prose."""
    validate_case(case)
    require(isinstance(judgment, dict), "answer judgment must be object")
    required = {"output_status", "point_statuses", "claim_statuses", "citation_statuses", "boundary",
                "wrong_relation", "severe_error", "refused", "refusal_correct", "judgment_basis"}
    require(required <= judgment.keys(), "missing answer judgment fields")
    require(judgment["judgment_basis"] in {"human", "fixture", "model_assisted_unconfirmed"}, "judgment basis must be explicit")
    if judgment["judgment_basis"] == "human":
        provenance = judgment.get("review_provenance", {})
        require(isinstance(provenance, dict) and bool(provenance.get("reviewer")), "human judgment needs actual reviewer provenance")
        content_hash = provenance.get("reviewed_content_sha256", "")
        require(isinstance(content_hash, str) and len(content_hash) == 64 and all(c in "0123456789abcdef" for c in content_hash), "human review must bind content SHA-256")
        require(bool(provenance.get("time_basis")), "human review needs actual time basis; unknown time may remain null")
    status = judgment["output_status"]
    require(status in {"completed", "failed", "timeout", "no_output", "invalid_config"}, "invalid output status")
    points = judgment["point_statuses"]
    require(isinstance(points, list) and len(points) == len(case["answer_points"]), "all required answer points need a slot")
    require(all(p in {"supported", "incorrect", "missing", "unresolved"} for p in points), "invalid point status")
    for field, allowed in [("claim_statuses", {"correct", "incorrect", "unresolved"}),
                           ("citation_statuses", {"supported", "unsupported", "unresolved"})]:
        require(isinstance(judgment[field], list) and all(x in allowed for x in judgment[field]), f"invalid {field}")
    require(judgment["boundary"] in {"satisfied", "violated", "unresolved"}, "invalid answer boundary")
    for field in ["wrong_relation", "severe_error", "refused", "refusal_correct"]:
        require(judgment[field] is None or type(judgment[field]) is bool, f"{field} must be bool/null")
    metrics = {}
    basis_pending = judgment["judgment_basis"] == "model_assisted_unconfirmed"
    n = len(points)
    metrics["key_point_coverage"] = interval(points.count("supported") / n,
         (points.count("supported") + points.count("unresolved")) / n,
         pending="unresolved" in points or basis_pending)
    for field, positive, name in [("claim_statuses", "correct", "fact_correctness"),
                                   ("citation_statuses", "supported", "citation_support")]:
        labels = judgment[field]
        known = [x for x in labels if x != "unresolved"]
        metrics[name] = interval(labels.count(positive) / len(labels),
            (labels.count(positive) + labels.count("unresolved")) / len(labels),
            pending="unresolved" in labels or basis_pending) if labels else na("no claims/citation pairs; missing citations reported separately")
        metrics[name]["determined_ratio"] = known.count(positive) / len(known) if known else None
        metrics[name]["determined_items"] = len(known)
        metrics[name]["unresolved_items"] = labels.count("unresolved")
    definitely_failed = (status in {"failed", "timeout", "no_output"} or
        any(x in {"incorrect", "missing"} for x in points) or judgment["boundary"] == "violated" or
        judgment["wrong_relation"] is True or judgment["severe_error"] is True or
        (case["requires_citations"] and not judgment["citation_statuses"]) or
        (case["answerability"] == "withhold" and judgment["refused"] is False) or
        (judgment["refused"] is True and (judgment["refusal_correct"] is False or case["answerability"] != "withhold")))
    pending = ("unresolved" in points or judgment["boundary"] == "unresolved" or
               judgment["wrong_relation"] is None or judgment["severe_error"] is None or
               judgment["refused"] is None or (judgment["refused"] and judgment["refusal_correct"] is None) or basis_pending)
    metrics["supported_task_completion"] = interval(0) if definitely_failed else interval(0, 1, pending=True) if pending else interval(1)
    for field in ["wrong_relation", "severe_error"]:
        v = judgment[field]
        metrics[field + "_rate"] = interval(float(v), pending=basis_pending) if v is not None else interval(0, 1, pending=True)
    refused = judgment["refused"]
    if refused is False:
        metrics["refusal_precision"] = na("no refusal output")
        metrics["incorrect_refusal"] = interval(0, pending=basis_pending)
    elif refused is True:
        correct = judgment["refusal_correct"]
        metrics["refusal_precision"] = interval(float(correct), pending=basis_pending) if correct is not None else interval(0, 1, pending=True)
        metrics["incorrect_refusal"] = interval(float(not correct), pending=basis_pending) if correct is not None else interval(0, 1, pending=True)
    else:
        metrics["refusal_precision"] = interval(0, 1, pending=True)
        metrics["incorrect_refusal"] = interval(0, 1, pending=True)
    if case["answerability"] == "withhold":
        correct = judgment["refusal_correct"]
        metrics["correct_refusal"] = interval(0) if refused is False else interval(float(correct)) if refused is True and correct is not None else interval(0, 1, pending=True)
    else:
        metrics["correct_refusal"] = na("denominator is cases requiring full refusal/boundary withholding")
    if basis_pending:
        # Model labels are not adjudicated truth, whether they recommend pass or fail.
        metrics = {name: interval(0, 1, pending=True) if value["status"] != "not_applicable" else value
                   for name, value in metrics.items()}
    if status in {"failed", "timeout", "no_output"}:
        metrics["key_point_coverage"] = interval(0)
        metrics["supported_task_completion"] = interval(0)
    if status == "invalid_config":
        metrics = {name: na("invalid configuration, retain separately") for name in metrics}
    return {"case_id": case["case_id"], "output_status": status, "judgment_basis": judgment["judgment_basis"],
            "metrics": metrics, "missing_citations": not judgment["citation_statuses"],
            "claim_count": len(judgment["claim_statuses"]), "omitted_points": points.count("missing")}
