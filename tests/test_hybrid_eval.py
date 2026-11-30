"""Contract boundary tests. Fixtures are synthetic; no model, database or retrieval."""
import copy
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from aika.hybrid_eval.adapter import prepare_hr01
from aika.hybrid_eval.exports import blind_review, public_tasks, validate_public_task
from aika.hybrid_eval.schema import ContractError, load_cases, validate_case
from aika.hybrid_eval.scoring import aggregate, score_answer, score_retrieval

ROOT = Path(__file__).resolve().parents[1]
SECRET = b"deterministic-test-secret-not-a-credential"


def fixture_case():
    def unit(uid, subject, obj, anchor_sets):
        return {"unit_id": uid, "subject": subject, "relation": "fixture_relation", "object": obj,
                "direction": "subject_to_object", "time_key": "2025", "metric_scope": None,
                "status": "supported", "evidence_sets": anchor_sets}
    return {"schema_version": "hr02_v1", "case_id": "fixture_case", "split": "dev", "group_id": "fixture_group",
        "category": "two_hop", "question": "How does company A connect to servers? Compare company R's role.",
        "answerability": "full", "coverage_scope": "full", "common_unit_ids": ["role"],
        "units": [unit("role", "R", "infrastructure", [["C"]]), unit("u1", "A", "part", [["A"], ["AE"]]),
                  unit("u2", "part", "server", [["B"]]), unit("alt", "A", "server", [["D"]])],
        "sufficient_sets": [["role", "u1", "u2"], ["role", "alt"]],
        "paths": [{"path_id": "two_edges", "edge_unit_ids": ["u1", "u2"], "hop_count": 2,
                   "kind": "product_type", "start_subject": "A", "end_object": "server"},
                  {"path_id": "direct_alternative", "edge_unit_ids": ["alt"], "hop_count": 1,
                   "kind": "product_type", "start_subject": "A", "end_object": "server"}],
        "rejected_paths": [], "path_metric_applicable": True,
        "metric_path_ids": ["two_edges", "direct_alternative"],
        "anchors": {a: {"kind": "synthetic_contract_fixture"} for a in ["A", "AE", "B", "C", "D"]},
        "judgments": {**{"fixture_" + c: {"grade": 2, "anchor_ids": [a]} for c, a in
                       [("a", "A"), ("equivalent_a", "AE"), ("b", "B"), ("role", "C"), ("alt", "D")]},
                      "fixture_background": {"grade": 1, "anchor_ids": []},
                      "fixture_negative": {"grade": 0, "anchor_ids": [], "contradiction": True}},
        "mapping_status": "fixture", "judgment_pool_status": "complete",
        "answer_points": ["Correct role", "Evidence path and limits"], "forbidden_inferences": ["No exclusive transaction"],
        "assumptions": [], "requires_citations": True}


def answer_judgment(**changes):
    row = {"output_status": "completed", "point_statuses": ["supported", "supported"],
           "claim_statuses": ["correct", "correct"], "citation_statuses": ["supported", "supported"],
           "boundary": "satisfied", "wrong_relation": False, "severe_error": False,
           "refused": False, "refusal_correct": None, "judgment_basis": "fixture"}
    row.update(changes)
    return row


class DatasetContractTests(unittest.TestCase):
    def test_valid_fixture_and_real_source_adapter(self):
        validate_case(fixture_case())
        cases, manifest = prepare_hr01(ROOT)
        self.assertEqual(len(cases), 10)
        self.assertEqual(manifest["original_pdfs_checked"], 9)
        self.assertEqual(manifest["source_anchor_count"], 23)
        self.assertEqual(manifest["unit_count"], 36)
        self.assertFalse(manifest["ready_for_retrieval_scoring"])
        self.assertTrue(all(c["split"] == "dev" and c["mapping_status"] == "unbound" and not c["judgments"] for c in cases))

    def test_assumed_currency_never_becomes_explicit_source_unit(self):
        cases, _ = prepare_hr01(ROOT)
        c = next(c for c in cases if c["case_id"] == "HR01-09")
        self.assertIsNone(c["units"][0]["metric_scope"]["unit"])
        self.assertFalse(c["assumptions"][0]["source_explicit"])
        self.assertTrue(c["assumptions"][0]["excluded_from_source_unit_evidence_credit"])
        self.assertNotIn("元", c["units"][0]["object"])
        self.assertIn("不要求模型复述私有人审元数据", c["answer_points"][0])
        self.assertIn("人审约定默认人民币元", c["source_annotation"]["answer_points"][0])

    def test_default_currency_credit_injection_rejected(self):
        cases, _ = prepare_hr01(ROOT)
        c = next(c for c in cases if c["case_id"] == "HR01-09")
        c["assumptions"][0]["source_explicit"] = True
        with self.assertRaisesRegex(ContractError, "promoted"): validate_case(c)

    def test_legacy_metrics_and_filters_not_imported_by_new_package(self):
        script = "import sys; import aika.hybrid_eval.scoring; assert 'aika.eval.rag_runner' not in sys.modules; assert 'aika.postgres_retrieval' not in sys.modules"
        r = subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_reject_vacuous_or_duplicate_sufficient_sets(self):
        for sets in [[[]], [["role", "alt"], ["alt", "role"]]]:
            c = fixture_case(); c["sufficient_sets"] = sets
            with self.subTest(sets=sets), self.assertRaises(ContractError): validate_case(c)

    def test_common_fact_cannot_be_omitted_from_short_alternative(self):
        c = fixture_case(); c["sufficient_sets"][1] = ["alt"]
        with self.assertRaisesRegex(ContractError, "common required"): validate_case(c)

    def test_missing_edge_cannot_be_used_in_allowed_path_or_combination(self):
        c = fixture_case(); c["units"][2].update(status="missing", evidence_sets=[])
        with self.assertRaisesRegex(ContractError, "missing edge"): validate_case(c)

    def test_reversed_discontinuous_or_cross_time_path_rejected(self):
        for mutate in [lambda c: c["paths"][0].update(edge_unit_ids=["u2", "u1"]),
                       lambda c: c["units"][2].update(time_key="2024"),
                       lambda c: c["units"][1].update(direction="object_to_subject")]:
            c = fixture_case(); mutate(c)
            with self.subTest(case=c), self.assertRaises(ContractError): validate_case(c)

    def test_boolean_grade_and_unknown_anchor_rejected(self):
        for change in [{"grade": True}, {"anchor_ids": ["unknown"]}, {"grade": 1, "anchor_ids": ["A"]}]:
            c = fixture_case(); c["judgments"]["fixture_a"].update(change)
            with self.subTest(change=change), self.assertRaises(ContractError): validate_case(c)

    def test_complete_pool_cannot_hide_unmapped_required_source(self):
        c = fixture_case(); del c["judgments"]["fixture_a"]
        with self.assertRaisesRegex(ContractError, "omits source"): validate_case(c)

    def test_unbound_cannot_fabricate_chunk_judgments(self):
        c = fixture_case(); c["mapping_status"] = "unbound"
        with self.assertRaisesRegex(ContractError, "fabricate"): validate_case(c)

    def test_load_validates_entire_jsonl_and_unique_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "cases.jsonl"; c = fixture_case()
            p.write_text(json.dumps(c) + "\n" + json.dumps(c) + "\n")
            with self.assertRaisesRegex(ContractError, "duplicate case_id"): load_cases(p)
            c2 = copy.deepcopy(c); c2["case_id"] = "other"; c2["units"][0]["evidence_sets"] = [[]]
            p.write_text(json.dumps(c) + "\n" + json.dumps(c2) + "\n")
            with self.assertRaisesRegex(ContractError, "line 2"): load_cases(p)


class RetrievalScoringTests(unittest.TestCase):
    def metric(self, ids, name, k=None, case=None):
        return score_retrieval(case or fixture_case(), ids, k=k or len(ids))["metrics"][name]

    def test_alternative_route_does_not_require_all_other_route_edges(self):
        row = score_retrieval(fixture_case(), ["fixture_role", "fixture_alt"], k=2)
        self.assertEqual(row["metrics"]["complete_evidence"]["value"], 1)
        self.assertEqual(row["metrics"]["evidence_recall"]["value"], 1)
        self.assertEqual(row["metrics"]["valid_path_hit"]["value"], 1)
        self.assertEqual(row["details"]["sufficient_set_lengths"], [3, 2])

    def test_path_hit_without_shared_role_does_not_complete_task(self):
        row = score_retrieval(fixture_case(), ["fixture_a", "fixture_b"], k=2)
        self.assertEqual(row["metrics"]["valid_path_hit"]["value"], 1)
        self.assertEqual(row["metrics"]["complete_evidence"]["value"], 0)
        self.assertAlmostEqual(row["metrics"]["evidence_recall"]["value"], 2 / 3)

    def test_equivalent_anchor_or_counts_once(self):
        row = score_retrieval(fixture_case(), ["fixture_role", "fixture_equivalent_a", "fixture_b"], k=3)
        self.assertEqual(row["metrics"]["complete_evidence"]["value"], 1)

    def test_and_requires_both_parts_and_is_not_a_duplicate(self):
        c = fixture_case(); c["units"][1]["evidence_sets"] = [["A", "AE"]]
        one = score_retrieval(c, ["fixture_role", "fixture_a", "fixture_b"], k=3)
        both = score_retrieval(c, ["fixture_role", "fixture_a", "fixture_equivalent_a", "fixture_b"], k=4)
        self.assertEqual(one["metrics"]["complete_evidence"]["value"], 0)
        self.assertEqual(both["metrics"]["complete_evidence"]["value"], 1)
        self.assertEqual(both["metrics"]["fact_duplicate_rate"]["value"], 0)

    def test_different_chunks_repeating_fact_do_not_increase_coverage(self):
        row = score_retrieval(fixture_case(), ["fixture_a", "fixture_equivalent_a"], k=2)
        self.assertEqual(row["metrics"]["direct_precision"]["value"], 1)
        self.assertEqual(row["metrics"]["fact_duplicate_rate"]["value"], 0.5)
        self.assertEqual(row["metrics"]["complete_evidence"]["value"], 0)

    def test_exact_duplicate_chunks_removed_before_k(self):
        row = score_retrieval(fixture_case(), ["fixture_role", "fixture_role", "fixture_alt"], k=2)
        self.assertEqual(row["details"]["exact_chunk_duplicates_removed"], 1)
        self.assertEqual(row["details"]["selected_unique_chunk_ids"], ["fixture_role", "fixture_alt"])
        self.assertEqual(row["metrics"]["complete_evidence"]["value"], 1)

    def test_broad_and_direct_precision_are_separate_and_use_requested_k(self):
        row = score_retrieval(fixture_case(), ["fixture_a", "fixture_background"], k=4)
        self.assertEqual(row["metrics"]["direct_precision"]["value"], 0.25)
        self.assertEqual(row["metrics"]["broad_precision"]["value"], 0.5)
        self.assertEqual(row["details"]["empty_slots"], 2)

    def test_unknown_is_not_negative_and_has_bounds(self):
        row = score_retrieval(fixture_case(), ["new_unjudged", "fixture_a"], k=3)
        direct = row["metrics"]["direct_precision"]
        self.assertIsNone(direct["value"])
        self.assertAlmostEqual(direct["lower"], 1 / 3)
        self.assertAlmostEqual(direct["upper"], 2 / 3)
        self.assertEqual(row["status"], "provisional")
        self.assertEqual(row["metrics"]["mrr"]["lower"], 0.5)
        self.assertEqual(row["metrics"]["mrr"]["upper"], 1)
        self.assertIsNone(row["metrics"]["ndcg"]["value"])
        self.assertEqual(row["metrics"]["ndcg"]["upper"], 1)

    def test_known_zero_contradiction_is_not_unjudged(self):
        row = score_retrieval(fixture_case(), ["fixture_negative"], k=1)
        self.assertEqual(row["metrics"]["unjudged_rate"]["value"], 0)
        self.assertEqual(row["metrics"]["direct_precision"]["value"], 0)
        self.assertEqual(row["details"]["contradiction_chunks"], 1)

    def test_ndcg_uses_graded_gain_and_log_discount(self):
        row = score_retrieval(fixture_case(), ["fixture_background", "fixture_a"], k=2)
        expected = (1 + 3 / math.log2(3)) / (3 + 3 / math.log2(3))
        self.assertAlmostEqual(row["metrics"]["ndcg"]["value"], expected)
        self.assertEqual(row["metrics"]["mrr"]["value"], 0.5)

    def test_partial_coverage_does_not_become_full_answer_coverage(self):
        c = fixture_case(); c.update(answerability="partial", coverage_scope="answerable_part")
        row = score_retrieval(c, ["fixture_role", "fixture_alt"], k=2)
        self.assertEqual(row["metrics"]["complete_evidence"]["status"], "not_applicable")
        self.assertEqual(row["metrics"]["answerable_part_complete_evidence"]["value"], 1)

    def test_no_evidence_or_accepted_path_is_na_not_zero(self):
        c = fixture_case(); c.update(answerability="withhold", coverage_scope="boundary_only", units=[],
            sufficient_sets=[], common_unit_ids=[], paths=[], path_metric_applicable=False, metric_path_ids=[],
            anchors={}, judgments={"fixture_negative": {"grade": 0, "anchor_ids": []}})
        row = score_retrieval(c, ["fixture_negative"], k=2)
        for name in ["evidence_recall", "complete_evidence", "valid_path_hit", "ndcg", "hit", "mrr"]:
            self.assertEqual(row["metrics"][name]["status"], "not_applicable")

    def test_ordinary_failure_counts_zero_but_invalid_config_separate(self):
        failed = score_retrieval(fixture_case(), ["fixture_alt"], k=2, run_status="timeout")
        invalid = score_retrieval(fixture_case(), [], k=2, run_status="invalid_config")
        self.assertEqual(failed["metrics"]["complete_evidence"]["value"], 0)
        self.assertEqual(failed["metrics"]["direct_precision"]["value"], 0)
        self.assertTrue(all(v["status"] == "not_applicable" for v in invalid["metrics"].values()))

    def test_boolean_or_nonpositive_k_rejected(self):
        for k in [True, 0, -1, 1.5]:
            with self.subTest(k=k), self.assertRaises(ContractError): score_retrieval(fixture_case(), [], k=k)

    def test_real_cases_not_scored_before_actual_chunk_binding(self):
        cases, _ = prepare_hr01(ROOT)
        with self.assertRaisesRegex(ContractError, "unbound"): score_retrieval(cases[0], ["invented_chunk"], k=1)

    def test_aggregate_includes_unresolved_and_na_denominators(self):
        a = score_retrieval(fixture_case(), ["fixture_role", "fixture_alt"], k=2)
        c = fixture_case(); c["case_id"] = "second"
        b = score_retrieval(c, ["unjudged"], k=2)
        summary = aggregate([a, b])
        self.assertEqual(summary["metrics"]["complete_evidence"]["applicable_cases"], 2)
        self.assertEqual(summary["metrics"]["complete_evidence"]["lower"], 0.5)
        self.assertEqual(summary["metrics"]["complete_evidence"]["upper"], 1)
        self.assertIsNone(summary["metrics"]["complete_evidence"]["mean"])
        self.assertEqual(summary["independent_fact_groups"], 1)

    def test_aggregate_rejects_mixed_k_or_repeated_case_as_independent(self):
        a = score_retrieval(fixture_case(), ["fixture_a"], k=1)
        with self.assertRaisesRegex(ContractError, "duplicate"): aggregate([a, a])
        b = copy.deepcopy(a); b.update(case_id="other", k=2)
        with self.assertRaisesRegex(ContractError, "different K"): aggregate([a, b])


class AnswerAndExportTests(unittest.TestCase):
    def test_complete_supported_answer_passes(self):
        r = score_answer(fixture_case(), answer_judgment())
        self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 1)

    def test_short_answer_cannot_hide_missing_points(self):
        r = score_answer(fixture_case(), answer_judgment(point_statuses=["supported", "missing"], claim_statuses=["correct"]))
        self.assertEqual(r["metrics"]["fact_correctness"]["value"], 1)
        self.assertEqual(r["metrics"]["key_point_coverage"]["value"], 0.5)
        self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 0)

    def test_severe_unsupported_relation_overrides_path_hit(self):
        r = score_answer(fixture_case(), answer_judgment(wrong_relation=True))
        self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 0)

    def test_unresolved_semantics_not_determined_only_denominator(self):
        r = score_answer(fixture_case(), answer_judgment(point_statuses=["supported", "unresolved"], claim_statuses=["correct", "unresolved"]))
        self.assertEqual(r["metrics"]["key_point_coverage"]["lower"], 0.5)
        self.assertIsNone(r["metrics"]["fact_correctness"]["value"])
        self.assertEqual(r["metrics"]["fact_correctness"]["determined_ratio"], 1)
        self.assertIsNone(r["metrics"]["supported_task_completion"]["value"])

    def test_model_assisted_judgment_is_not_human_approved_truth(self):
        r = score_answer(fixture_case(), answer_judgment(judgment_basis="model_assisted_unconfirmed"))
        self.assertEqual(r["metrics"]["supported_task_completion"]["status"], "provisional")
        self.assertIsNone(r["metrics"]["supported_task_completion"]["value"])

    def test_unconfirmed_model_failure_also_cannot_become_adjudicated_failure(self):
        r = score_answer(fixture_case(), answer_judgment(judgment_basis="model_assisted_unconfirmed", wrong_relation=True))
        self.assertEqual(r["metrics"]["supported_task_completion"]["status"], "provisional")
        self.assertIsNone(r["metrics"]["supported_task_completion"]["value"])

    def test_human_judgment_requires_traceable_identity_and_review_content(self):
        with self.assertRaisesRegex(ContractError, "reviewer provenance"):
            score_answer(fixture_case(), answer_judgment(judgment_basis="human"))
        r = score_answer(fixture_case(), answer_judgment(judgment_basis="human", review_provenance={
            "reviewer": "synthetic test identity; not a real review", "reviewed_content_sha256": "a" * 64,
            "reviewed_at": None, "time_basis": "synthetic fixture only"}))
        self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 1)

    def test_no_citations_is_na_and_explicitly_counted(self):
        r = score_answer(fixture_case(), answer_judgment(citation_statuses=[]))
        self.assertEqual(r["metrics"]["citation_support"]["status"], "not_applicable")
        self.assertTrue(r["missing_citations"])
        self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 0)

    def test_timeout_or_no_output_cannot_be_success(self):
        for status in ["failed", "timeout", "no_output"]:
            r = score_answer(fixture_case(), answer_judgment(output_status=status))
            self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 0)
            self.assertEqual(r["metrics"]["key_point_coverage"]["value"], 0)
        r = score_answer(fixture_case(), answer_judgment(output_status="timeout", judgment_basis="model_assisted_unconfirmed"))
        self.assertEqual(r["metrics"]["supported_task_completion"]["value"], 0)

    def test_refusal_boundary_violation_and_correct_refusal(self):
        bad = score_answer(fixture_case(), answer_judgment(refused=True, refusal_correct=False))
        c = fixture_case(); c.update(answerability="withhold", coverage_scope="boundary_only", units=[],
            sufficient_sets=[], common_unit_ids=[], paths=[], path_metric_applicable=False, metric_path_ids=[],
            anchors={}, judgments={})
        good = score_answer(c, answer_judgment(refused=True, refusal_correct=True))
        self.assertEqual(bad["metrics"]["incorrect_refusal"]["value"], 1)
        self.assertEqual(bad["metrics"]["supported_task_completion"]["value"], 0)
        self.assertEqual(good["metrics"]["correct_refusal"]["value"], 1)

    def test_missing_required_refusal_counts_zero_in_its_applicable_denominator(self):
        c = fixture_case(); c.update(answerability="withhold", coverage_scope="boundary_only", units=[],
            sufficient_sets=[], common_unit_ids=[], paths=[], path_metric_applicable=False, metric_path_ids=[], anchors={}, judgments={})
        missed = score_answer(c, answer_judgment(refused=False))
        self.assertEqual(missed["metrics"]["correct_refusal"]["value"], 0)
        self.assertEqual(missed["metrics"]["refusal_precision"]["status"], "not_applicable")
        self.assertEqual(missed["metrics"]["supported_task_completion"]["value"], 0)

    def test_public_task_allowlist_excludes_all_gold_and_filters(self):
        c = fixture_case(); c.update(filters={"company": "PRIVATE_FILTER"}, arbitrary="PRIVATE_SENTINEL")
        tasks, mapping = public_tasks([c], secret=SECRET)
        validate_public_task(tasks[0])
        self.assertEqual(set(tasks[0]), {"request_id", "question", "task_instructions"})
        text = json.dumps(tasks)
        for secret in ["PRIVATE_FILTER", "PRIVATE_SENTINEL", "fixture_group", "fixture_alt", "No exclusive transaction", "Evidence path and limits"]:
            self.assertNotIn(secret, text)
        self.assertEqual(next(iter(mapping.values()))["case_id"], "fixture_case")

    def test_public_task_rejects_label_or_filter_injection(self):
        task = public_tasks([fixture_case()], secret=SECRET)[0][0]
        for field in ["filters", "source_ids", "expected_behavior", "answer_points", "category"]:
            poisoned = dict(task); poisoned[field] = "anything"
            with self.subTest(field=field), self.assertRaises(ContractError): validate_public_task(poisoned)

    def test_blind_export_discards_variant_and_gold_metadata(self):
        rows = [{"case_id": "fixture_case", "variant": variant, "question": "same question", "answer": "actual answer",
                 "gold": "GOLD_SENTINEL", "group_id": "PRIVATE_GROUP", "evidence": [{"text": "actual source", "source_title": "public title", "variant": "METHOD_SENTINEL", "gold_unit_ids": ["SECRET_UNIT"]}]}
                for variant in ["HR_FULL", "HR_BVH"]]
        packets, private = blind_review(rows, secret=SECRET, seed=42)
        text = json.dumps(packets)
        for value in ["HR_FULL", "HR_BVH", "GOLD_SENTINEL", "METHOD_SENTINEL", "SECRET_UNIT", "PRIVATE_GROUP", "fixture_case"]:
            self.assertNotIn(value, text)
        self.assertEqual(len(private), 2)
        self.assertEqual(packets, blind_review(rows, secret=SECRET, seed=42)[0])
        self.assertEqual({x["variant"] for x in private.values()}, {"HR_FULL", "HR_BVH"})

    def test_empty_exports_are_not_successful_review_runs(self):
        with self.assertRaises(ContractError): public_tasks([], secret=SECRET)
        with self.assertRaises(ContractError): blind_review([], secret=SECRET, seed=42)

    def test_cli_prepare_and_validate_roundtrip_uses_actual_source_files(self):
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "prepared"
            r = subprocess.run([sys.executable, "-B", "-m", "aika.hybrid_eval", "prepare-hr01", "--root", str(ROOT), "--output", str(output)], cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(load_cases(output / "cases.private.jsonl")), 10)
            self.assertEqual(len((output / "tasks.public.jsonl").read_text().splitlines()), 10)
            for line in (output / "tasks.public.jsonl").read_text().splitlines(): validate_public_task(json.loads(line))

    def test_cli_score_writes_fixture_results_but_rejects_reuse(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp); cases = p / "cases.jsonl"; runs = p / "runs.jsonl"; output = p / "result"
            cases.write_text(json.dumps(fixture_case()) + "\n")
            runs.write_text(json.dumps({"case_id": "fixture_case", "ranked_chunk_ids": ["fixture_role", "fixture_alt"], "run_status": "ok"}) + "\n")
            argv = [sys.executable, "-B", "-m", "aika.hybrid_eval", "score", "--cases", str(cases), "--runs", str(runs), "--k", "2", "--output", str(output)]
            r = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            summary = json.loads((output / "summary.json").read_text())
            self.assertEqual(summary["metrics"]["complete_evidence"]["mean"], 1)
            self.assertIn("two_hop", summary["by_category"])
            repeat = subprocess.run(argv, cwd=ROOT, text=True, capture_output=True)
            self.assertEqual(repeat.returncode, 2)
            self.assertIn("already exists", repeat.stderr)


if __name__ == "__main__":
    unittest.main()
