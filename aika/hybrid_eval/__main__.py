"""Local contract CLI; no retrieval, model or database imports."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import secrets

from .adapter import prepare_hr01
from .exports import blind_review, public_tasks
from .schema import ContractError, load_cases, require
from .scoring import aggregate, score_retrieval


def write_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare-hr01")
    prepare.add_argument("--root", type=Path, default=Path.cwd())
    prepare.add_argument("--output", type=Path, required=True)
    validate = sub.add_parser("validate")
    validate.add_argument("cases", type=Path)
    score = sub.add_parser("score")
    score.add_argument("--cases", type=Path, required=True)
    score.add_argument("--runs", type=Path, required=True)
    score.add_argument("--k", type=int, required=True)
    score.add_argument("--output", type=Path, required=True)
    blind = sub.add_parser("blind-review")
    blind.add_argument("--records", type=Path, required=True)
    blind.add_argument("--seed", type=int, required=True)
    blind.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "validate":
            cases = load_cases(args.cases)
            print(json.dumps({"valid_cases": len(cases), "unbound_cases": sum(c["mapping_status"] == "unbound" for c in cases)}))
            return 0
        require(not args.output.exists(), "output already exists; use a new version directory")
        if args.command == "prepare-hr01":
            cases, manifest = prepare_hr01(args.root)
            tasks, private = public_tasks(cases, secret=secrets.token_bytes(32))
            args.output.mkdir(parents=True)
            write_jsonl(args.output / "cases.private.jsonl", cases)
            write_jsonl(args.output / "tasks.public.jsonl", tasks)
            write_json(args.output / "tasks.private-map.json", private)
            write_json(args.output / "manifest.json", manifest)
            print(json.dumps(manifest, ensure_ascii=False, indent=2))
        elif args.command == "score":
            cases = {c["case_id"]: c for c in load_cases(args.cases)}
            runs = [json.loads(s) for s in args.runs.read_text().splitlines()]
            require(bool(runs), "empty runs")
            require(len({r["case_id"] for r in runs}) == len(runs), "duplicate run cases")
            require(all(r["case_id"] in cases for r in runs), "unknown run case")
            scored = [score_retrieval(cases[r["case_id"]], r["ranked_chunk_ids"], k=args.k, run_status=r["run_status"]) for r in runs]
            summary = aggregate(scored)
            summary["by_category"] = {category: aggregate([r for r in scored if r["category"] == category])
                                      for category in sorted({r["category"] for r in scored})}
            args.output.mkdir(parents=True)
            write_jsonl(args.output / "scores.jsonl", scored)
            write_json(args.output / "summary.json", summary)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        else:
            records = [json.loads(s) for s in args.records.read_text().splitlines()]
            packets, private = blind_review(records, secret=secrets.token_bytes(32), seed=args.seed)
            args.output.mkdir(parents=True)
            write_jsonl(args.output / "review.public.jsonl", packets)
            write_json(args.output / "review.private-map.json", private)
            write_json(args.output / "review.private-manifest.json", {"shuffle_seed": args.seed, "packets": len(packets)})
            print(json.dumps({"review_packets": len(packets), "variant_labels": "private crosswalk only"}))
        return 0
    except (ContractError, OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"Contract error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
