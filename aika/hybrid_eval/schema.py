"""Strict structural checks for trusted annotations, not semantic adjudication."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import PROTOCOL_VERSION


class ContractError(ValueError):
    """Invalid, incomplete or inconsistent evaluation contract."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ContractError(message)


def identifiers(values: Any, name: str, *, empty: bool = True) -> list[str]:
    require(isinstance(values, list), f"{name}: expected list")
    require(all(isinstance(x, str) and x.strip() for x in values), f"{name}: nonempty strings required")
    require(len(values) == len(set(values)), f"{name}: duplicates")
    require(empty or bool(values), f"{name}: cannot be empty")
    return values


def combinations(values: Any, name: str, *, empty: bool = False) -> list[list[str]]:
    require(isinstance(values, list) and (empty or bool(values)), f"{name}: expected nonempty alternatives")
    signatures = []
    for i, row in enumerate(values):
        identifiers(row, f"{name}[{i}]", empty=False)
        signatures.append(frozenset(row))
    require(len(signatures) == len(set(signatures)), f"{name}: duplicate equivalent alternatives")
    return values


def validate_case(case: dict[str, Any]) -> dict[str, Any]:
    require(isinstance(case, dict), "case must be object")
    fields = {"schema_version", "case_id", "split", "group_id", "category", "question", "answerability",
              "coverage_scope", "common_unit_ids", "units", "sufficient_sets", "paths", "rejected_paths",
              "path_metric_applicable", "metric_path_ids", "anchors", "judgments", "mapping_status", "judgment_pool_status",
              "answer_points", "forbidden_inferences", "assumptions", "requires_citations"}
    require(fields <= case.keys(), f"missing case fields: {sorted(fields - case.keys())}")
    require(case["schema_version"] == PROTOCOL_VERSION, "unsupported schema_version")
    for name in ["case_id", "group_id", "category", "question"]:
        require(isinstance(case[name], str) and bool(case[name].strip()), f"{name}: nonempty string required")
    require(case["split"] in {"dev", "test"}, "invalid split")
    require(case["answerability"] in {"full", "partial", "withhold"}, "invalid answerability")
    scopes = {"full": "full", "partial": "answerable_part", "withhold": "boundary_only"}
    require(case["coverage_scope"] == scopes[case["answerability"]], "coverage_scope inconsistent with answerability")
    require(case["mapping_status"] in {"unbound", "bound", "fixture"}, "invalid mapping_status")
    require(case["judgment_pool_status"] in {"complete", "pending"}, "invalid judgment_pool_status")
    require(isinstance(case["anchors"], dict), "anchors must be object")
    require(all(isinstance(k, str) and k and isinstance(v, dict) for k, v in case["anchors"].items()), "invalid anchors")
    require(isinstance(case["units"], list), "units must be list")
    units = {}
    for u in case["units"]:
        require(isinstance(u, dict), "unit must be object")
        required = {"unit_id", "subject", "relation", "object", "direction", "time_key", "metric_scope", "status", "evidence_sets"}
        require(required <= u.keys(), "missing unit fields")
        for k in ["unit_id", "subject", "relation", "object", "time_key"]:
            require(isinstance(u[k], str) and bool(u[k].strip()), f"unit {k} must be nonempty")
        require(u["unit_id"] not in units, "duplicate unit_id")
        require(u["direction"] == "subject_to_object", "unit direction must agree with stated subject/object")
        require(u["metric_scope"] is None or isinstance(u["metric_scope"], dict), "metric_scope must be object/null")
        require(u["status"] in {"supported", "missing"}, "invalid unit status")
        sets = combinations(u["evidence_sets"], "unit evidence_sets", empty=u["status"] == "missing")
        require(u["status"] != "missing" or not sets, "missing unit cannot have supporting evidence")
        for s in sets:
            require(set(s) <= case["anchors"].keys(), "unit references unknown anchor")
        units[u["unit_id"]] = u
    common = identifiers(case["common_unit_ids"], "common_unit_ids")
    sets = combinations(case["sufficient_sets"], "sufficient_sets", empty=case["coverage_scope"] == "boundary_only")
    if case["coverage_scope"] == "boundary_only":
        require(not sets and not common, "boundary-only case cannot have sufficient/common units")
    for s in sets:
        require(set(s) <= units.keys(), "unknown sufficient unit")
        require(set(common) <= set(s), "sufficient alternative omits a common required fact")
        require(all(units[x]["status"] == "supported" for x in s), "missing edge cannot be sufficient")
    require(type(case["path_metric_applicable"]) is bool, "path applicability must be bool")
    path_ids = set()
    for key in ["paths", "rejected_paths"]:
        require(isinstance(case[key], list), f"{key} must be list")
        for p in case[key]:
            require(isinstance(p, dict), "path must be object")
            required = {"path_id", "edge_unit_ids", "hop_count", "kind", "start_subject", "end_object"}
            require(required <= p.keys(), "missing path fields")
            require(isinstance(p["path_id"], str) and p["path_id"] and p["path_id"] not in path_ids, "invalid/duplicate path ID")
            path_ids.add(p["path_id"])
            ids = identifiers(p["edge_unit_ids"], "path edges", empty=False)
            require(set(ids) <= units.keys(), "path references unknown unit")
            require(type(p["hop_count"]) is int and p["hop_count"] == len(ids), "hop_count mismatch")
            require(p["kind"] in {"mechanism", "product_type", "role", "transaction"}, "invalid path kind")
            edges = [units[x] for x in ids]
            require(p["start_subject"] == edges[0]["subject"] and p["end_object"] == edges[-1]["object"], "path endpoint mismatch")
            require(all(a["object"] == b["subject"] for a, b in zip(edges, edges[1:])), "discontinuous/reversed path")
            if key == "paths":
                require(all(e["status"] == "supported" for e in edges), "allowed path has missing edge")
                require(len({e["time_key"] for e in edges}) == 1, "allowed path crosses incompatible time contexts")
            else:
                require(bool(p.get("rejection_reason")), "rejected path requires reason")
    eligible = identifiers(case["metric_path_ids"], "metric_path_ids")
    require(set(eligible) <= {p["path_id"] for p in case["paths"]}, "path metric includes unknown/rejected path")
    require(case["path_metric_applicable"] == bool(eligible), "path applicability must match explicitly eligible paths")
    require(isinstance(case["judgments"], dict), "judgments must be object")
    if case["mapping_status"] == "unbound":
        require(not case["judgments"], "unbound case cannot fabricate chunk judgments")
    direct_anchors = {a for u in units.values() for s in u["evidence_sets"] for a in s}
    for chunk_id, j in case["judgments"].items():
        require(isinstance(chunk_id, str) and chunk_id.strip() and isinstance(j, dict), "invalid chunk judgment")
        require(type(j.get("grade")) is int and j["grade"] in {0, 1, 2}, "grade must be integer 0/1/2")
        anchors = identifiers(j.get("anchor_ids"), "judgment anchor_ids")
        require(set(anchors) <= case["anchors"].keys(), "judgment references unknown anchor")
        require(type(j.get("contradiction", False)) is bool, "contradiction must be bool")
        if j["grade"] == 2:
            require(bool(anchors) and set(anchors) <= direct_anchors, "direct judgment must map actual required/supporting anchors")
        else:
            require(not anchors, "background/negative judgment cannot directly cover units")
    if case["mapping_status"] != "unbound" and case["judgment_pool_status"] == "complete":
        mapped = {a for j in case["judgments"].values() if j["grade"] == 2 for a in j["anchor_ids"]}
        require(direct_anchors <= mapped, "complete mapping omits source anchors; mark the pool pending")
    require(isinstance(case["answer_points"], list) and bool(case["answer_points"]), "answer_points required")
    require(all(isinstance(p, str) and p.strip() for p in case["answer_points"]), "invalid answer point")
    require(isinstance(case["forbidden_inferences"], list), "forbidden_inferences must be list")
    require(isinstance(case["assumptions"], list), "assumptions must be list")
    for assumption in case["assumptions"]:
        require(isinstance(assumption, dict), "assumption must be object")
        require({"unit_id", "field", "value", "basis", "source_explicit", "excluded_from_source_unit_evidence_credit"} <= assumption.keys(), "incomplete assumption provenance")
        require(assumption["unit_id"] in units and bool(assumption["basis"]), "assumption needs a known unit and basis")
        require(assumption["source_explicit"] is False and assumption["excluded_from_source_unit_evidence_credit"] is True,
                "human default cannot be promoted to explicit source evidence")
        if assumption["field"] == "unit":
            scope = units[assumption["unit_id"]]["metric_scope"]
            require(isinstance(scope, dict) and scope.get("unit") is None, "default currency/unit belongs outside source-unit credit")
    require(type(case["requires_citations"]) is bool, "requires_citations must be bool")
    return case


def load_cases(path: str | Path) -> list[dict[str, Any]]:
    cases = []
    seen = set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        require(bool(line.strip()), f"line {n}: empty JSONL row")
        try:
            c = validate_case(json.loads(line))
        except (ValueError, TypeError, KeyError) as exc:
            raise ContractError(f"line {n}: {exc}") from exc
        require(c["case_id"] not in seen, f"duplicate case_id: {c['case_id']}")
        seen.add(c["case_id"])
        cases.append(c)
    require(bool(cases), "empty dataset")
    return cases
