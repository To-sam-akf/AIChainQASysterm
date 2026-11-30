"""Read HR-01 original-source annotations without inventing retrievable chunks."""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

from . import PROTOCOL_VERSION
from .schema import require, validate_case


def prepare_hr01(root: str | Path) -> tuple[list[dict], dict]:
    root = Path(root).resolve()

    def local(name):
        path = (root / name).resolve()
        require(path.is_relative_to(root), f"outside worktree: {name}")
        return path

    selector = local("docs/hr01/current.json")
    current = json.loads(selector.read_text())
    source_cases = [json.loads(s) for s in local(current["cases"]).read_text().splitlines()]
    evidence = {e["evidence_id"]: e for e in json.loads(local(current["evidence"]).read_text())["evidence"]}
    raw_hashes = {}
    result = []
    for c in source_cases:
        require(c["split"] == "dev", "HR-01 adapter cannot promote cases to test")
        anchors, units, assumptions = {}, [], []
        for eid in c["evidence_refs"]:
            e = evidence[eid]
            checked = e["original_check"]
            path = checked["actual_pdf_path"]
            if path not in raw_hashes:
                raw_hashes[path] = hashlib.sha256(local(path).read_bytes()).hexdigest()
            require(raw_hashes[path] == checked["actual_sha256"], f"PDF changed: {path}")
            require(hashlib.sha256(checked["actual_quote"].encode()).hexdigest() == checked["actual_quote_sha256"], "quote hash mismatch")
            anchors[eid] = {"kind": "original_pdf_page_anchor_not_chunk", "report_id": e["report_id"],
                "pdf_path": path, "pdf_sha256": checked["actual_sha256"],
                "physical_page": checked["physical_page_1based"], "printed_page": checked["printed_page"],
                "quote": checked["actual_quote"], "quote_sha256": checked["actual_quote_sha256"],
                "extracted_path": checked["extracted_path"], "char_start": checked["char_start"], "char_end": checked["char_end"]}
        for source in c["evidence_units"]:
            u = {k: copy.deepcopy(source[k]) for k in ["unit_id", "subject", "relation", "object", "direction", "metric_scope"]}
            u["status"] = "missing" if source["status"] == "missing_edge" else "supported"
            u["time_key"] = "mechanism:2026-05-10:single_phase_immersion" if source["unit_id"] in {"h1", "h2", "h3"} else "annual:2025"
            u["source_time_description"] = source["time"]
            u["evidence_sets"] = copy.deepcopy(source.get("required_evidence_sets", [[e] for e in source["evidence_alternatives"]]))
            if (u["metric_scope"] or {}).get("unit_status") == "human_adjudicated_default_not_source_explicit":
                assumptions.append({"unit_id": u["unit_id"], "field": "unit", "value": u["metric_scope"]["unit"],
                    "basis": u["metric_scope"]["unit_basis"], "source_explicit": False,
                    "excluded_from_source_unit_evidence_credit": True,
                    "response_policy": "CNY default is permitted; do not require a model to recover private reviewer metadata; do not claim the source explicitly states the unit"})
                u["object"] = "1,955,560,000.00（原表未明示金额单位）/5.10%"
                u["metric_scope"]["unit"] = None
                u["metric_scope"]["unit_status"] = "not_source_explicit_human_default_in_assumptions_only"
            units.append(u)
        unit_by_id = {u["unit_id"]: u for u in units}

        def path(p, *, rejected=False):
            ids = p["edge_unit_ids"]
            kind = "transaction" if rejected else "mechanism" if len(ids) > 1 and c["category"] == "three_hop" else "product_type" if len(ids) > 1 else "role"
            row = {"path_id": p["path_id"], "edge_unit_ids": ids, "hop_count": p["hop_count"], "kind": kind,
                   "start_subject": unit_by_id[ids[0]]["subject"], "end_object": unit_by_id[ids[-1]]["object"]}
            if rejected:
                row["rejection_reason"] = p["note"]
            return row

        answerability = {"complete": "full", "partial": "partial", "withhold_judgment": "withhold"}[c["expected_behavior"]["mode"]]
        sets = [s["unit_ids"] for s in c["sufficient_evidence_combinations"]] if answerability != "withhold" else []
        answer_points = list(c["answer_points"])
        if assumptions:
            answer_points[0] = "准确列出订单表金额数值1,955,560,000.00及5.10%，保持订单/收入区分；允许本题人民币元默认口径，但不声称表头明确披露单位，也不要求模型复述私有人审元数据。"
        case = {"schema_version": PROTOCOL_VERSION, "case_id": c["case_id"], "split": "dev", "group_id": c["group_id"],
            "category": c["category"], "question": c["question"], "answerability": answerability,
            "coverage_scope": {"full": "full", "partial": "answerable_part", "withhold": "boundary_only"}[answerability],
            "common_unit_ids": sorted(set.intersection(*(set(s) for s in sets))) if sets else [],
            "units": units, "sufficient_sets": sets, "paths": [path(p) for p in c["allowed_paths"]],
            "rejected_paths": [path(p, rejected=True) for p in c.get("rejected_paths", [])],
            "path_metric_applicable": any(p["hop_count"] >= 2 for p in c["allowed_paths"]),
            "metric_path_ids": [p["path_id"] for p in c["allowed_paths"] if p["hop_count"] >= 2],
            "anchors": anchors, "judgments": {}, "mapping_status": "unbound", "judgment_pool_status": "pending",
            "answer_points": answer_points, "forbidden_inferences": c["forbidden_inferences"],
            "requires_citations": True,
            "assumptions": assumptions, "source_case_path": current["cases"], "source_dataset_version": c["dataset_version"],
            "source_annotation": c, "notes": "Source anchors are real; historical full chunks and runtime chunk-to-anchor judgments are not bound. No experiment run."}
        result.append(validate_case(case))
    inputs = {"docs/hr01/current.json", current["cases"], current["evidence"], current["human_review"], current["unit_adjudication"]}
    return result, {"protocol_version": PROTOCOL_VERSION, "role": "HR02 development contract preparation, not retrieval results",
        "cases": len(result), "source_anchor_count": len({e for c in result for e in c["anchors"]}),
        "unit_count": sum(len(c["units"]) for c in result), "original_pdfs_checked": len(raw_hashes),
        "bound_runtime_chunks": 0, "ready_for_retrieval_scoring": False,
        "input_hashes": {n: hashlib.sha256(local(n).read_bytes()).hexdigest() for n in sorted(inputs)},
        "original_pdf_hashes": raw_hashes}
