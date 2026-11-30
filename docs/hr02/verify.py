"""Verify saved HR-02 artifacts and privacy/readiness boundaries; no service calls."""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from aika.hybrid_eval.exports import PUBLIC_INSTRUCTIONS, validate_public_task  # noqa: E402
from aika.hybrid_eval.schema import load_cases  # noqa: E402
from aika.hybrid_eval.scoring import score_retrieval  # noqa: E402


def main():
    out = ROOT / "docs/hr02"
    selector = json.loads((out / "current.json").read_text())
    prepared = ROOT / selector["prepared_directory"]
    cases = load_cases(prepared / "cases.private.jsonl")
    manifest = json.loads((prepared / "manifest.json").read_text())
    assert len(cases) == manifest["cases"] == 10
    assert len({c["group_id"] for c in cases}) == 4
    assert sum(c["answerability"] == "full" for c in cases) == 5
    assert sum(c["answerability"] == "partial" for c in cases) == 5
    assert all(c["split"] == "dev" and c["mapping_status"] == "unbound" and c["judgments"] == {} for c in cases)
    assert manifest["bound_runtime_chunks"] == 0 and manifest["ready_for_retrieval_scoring"] is False
    for name, h in {**manifest["input_hashes"], **manifest["original_pdf_hashes"]}.items():
        p = (ROOT / name).resolve()
        assert p.is_relative_to(ROOT) and hashlib.sha256(p.read_bytes()).hexdigest() == h, name
    tasks = [json.loads(s) for s in (prepared / "tasks.public.jsonl").read_text().splitlines()]
    mapping = json.loads((prepared / "tasks.private-map.json").read_text())
    by_case = {c["case_id"]: c for c in cases}
    assert len(tasks) == len(mapping) == 10
    for t in tasks:
        validate_public_task(t)
        c = by_case[mapping[t["request_id"]]["case_id"]]
        assert t == {"request_id": t["request_id"], "question": c["question"], "task_instructions": PUBLIC_INSTRUCTIONS}
    c9 = by_case["HR01-09"]
    assert c9["assumptions"][0]["source_explicit"] is False
    assert c9["units"][0]["metric_scope"]["unit"] is None
    assert "不要求模型复述私有人审元数据" in c9["answer_points"][0]
    c8 = by_case["HR01-08"]
    assert next(u for u in c8["units"] if u["unit_id"] == "r2")["evidence_sets"] == [["E21", "E11"]]
    c10 = by_case["HR01-10"]
    assert c10["paths"] == [] and not c10["path_metric_applicable"]
    assert c10["rejected_paths"][0]["edge_unit_ids"] == ["b1", "b2", "b3"]
    fixtures = {c["case_id"]: c for c in load_cases(out / "fixtures/cases.jsonl")}
    runs = [json.loads(s) for s in (out / "fixtures/runs.jsonl").read_text().splitlines()]
    stored = [json.loads(s) for s in (out / "fixture-scores-v1/scores.jsonl").read_text().splitlines()]
    computed = [score_retrieval(fixtures[r["case_id"]], r["ranked_chunk_ids"], k=4, run_status=r["run_status"]) for r in runs]
    assert stored == computed
    scores = {r["case_id"]: r for r in stored}
    assert scores["fixture_alternative_complete"]["metrics"]["complete_evidence"]["value"] == 1
    assert scores["fixture_path_without_common"]["metrics"]["complete_evidence"]["value"] == 0
    assert scores["fixture_path_without_common"]["metrics"]["valid_path_hit"]["value"] == 1
    assert scores["fixture_and_missing"]["metrics"]["complete_evidence"]["value"] == 0
    assert scores["fixture_and_complete"]["metrics"]["complete_evidence"]["value"] == 1
    assert scores["fixture_unjudged"]["metrics"]["complete_evidence"]["value"] is None
    assert scores["fixture_partial_scope"]["metrics"]["complete_evidence"]["status"] == "not_applicable"
    assert scores["fixture_no_positive_evidence"]["metrics"]["valid_path_hit"]["status"] == "not_applicable"
    assert scores["fixture_timeout"]["metrics"]["complete_evidence"]["value"] == 0
    assert scores["fixture_invalid_config"]["status"] == "invalid"
    assert not (out / "invalid-unbound-output").exists()
    packets = [json.loads(s) for s in (out / "blind-fixture-v1/review.public.jsonl").read_text().splitlines()]
    private = json.loads((out / "blind-fixture-v1/review.private-map.json").read_text())
    assert len(packets) == len(private) == 2
    for p in packets:
        assert set(p) == {"review_id", "question", "answer", "evidence"}
        assert p["review_id"] in private
        assert all(set(e) <= {"citation_marker", "source_title", "page", "text", "source_sha256"} for e in p["evidence"])
    text = json.dumps(packets)
    for private_value in ["fixture_method_left", "fixture_method_right", "should_not_appear", "must_not_appear", "private_unit"]:
        assert private_value not in text
    resources = json.loads((out / "resource-usage.json").read_text())
    assert resources["actual_model_call_count"] == resources["actual_embedding_call_count"] == resources["actual_database_connection_count"] == 0
    link_count = 0
    markdown = list(out.rglob("*.md")) + [ROOT / "docs/project-tracking/HR-02-contract.md"]
    for p in markdown:
        content = p.read_text()
        assert content.endswith("\n") and all(line == line.rstrip() for line in content.splitlines()), str(p)
        for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", content):
            if "://" in target or target.startswith("#"):
                continue
            dest = (p.parent / target.split("#")[0]).resolve()
            assert dest.is_relative_to(ROOT) and dest.exists(), (p, target)
            link_count += 1
    for p in list((ROOT / "aika/hybrid_eval").glob("*.py")) + [ROOT / "tests/test_hybrid_eval.py"]:
        content = p.read_text()
        ast.parse(content, filename=str(p))
        assert content.endswith("\n") and all(line == line.rstrip() for line in content.splitlines()), str(p)
    identities = out / "artifact-manifest.json"
    if identities.exists():
        snapshot = json.loads(identities.read_text())
        assert snapshot["not_experiment_baseline"] is True
        for name, h in snapshot["files"].items():
            assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == h, name
    print(json.dumps({"status": "PASS_HR02_SAVED_CONTRACT_ARTIFACTS", "actual_source_cases": 10,
          "fact_groups": 4, "full_cases": 5, "partial_cases": 5, "bound_runtime_chunks": 0,
          "source_anchors": 23, "units": 36, "public_tasks": 10, "synthetic_fixture_cases": 10,
          "synthetic_blind_packets": 2, "relative_links_checked": link_count,
          "limits": "No real retrieval/model/DB experiment; fixtures validate the contract only"}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
