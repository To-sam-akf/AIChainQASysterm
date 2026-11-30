"""Allowlisted public inputs and blinded review packets with private crosswalks."""
from __future__ import annotations

import hashlib
import hmac
import random
from typing import Any

from .schema import require, validate_case

PUBLIC_INSTRUCTIONS = "依据可获得资料回答问题，给出来源，区分披露事实、推理和资料不足；不得把推测写成已证实关系。"


def opaque_id(secret: bytes, value: str) -> str:
    require(isinstance(secret, bytes) and len(secret) >= 16, "export secret must contain at least 16 bytes")
    return hmac.new(secret, value.encode(), hashlib.sha256).hexdigest()[:24]


def public_tasks(cases: list[dict[str, Any]], *, secret: bytes) -> tuple[list[dict], dict]:
    require(isinstance(cases, list) and bool(cases), "public export requires cases")
    tasks, private = [], {}
    for case in cases:
        validate_case(case)
        ident = "task_" + opaque_id(secret, case["case_id"])
        require(ident not in private, "duplicate public task")
        # Deliberately construct a new object. Never serialize the private case with a denylist.
        tasks.append({"request_id": ident, "question": case["question"], "task_instructions": PUBLIC_INSTRUCTIONS})
        private[ident] = {"case_id": case["case_id"]}
    return tasks, private


def validate_public_task(payload: dict) -> None:
    require(set(payload) == {"request_id", "question", "task_instructions"}, "public task contains private/unexpected fields")
    require(all(isinstance(v, str) and v.strip() for v in payload.values()), "public task values must be strings")
    require(payload["task_instructions"] == PUBLIC_INSTRUCTIONS, "task instructions must be shared, not per-case labels")


def blind_review(records: list[dict[str, Any]], *, secret: bytes, seed: int) -> tuple[list[dict], dict]:
    require(isinstance(records, list) and bool(records), "blind review requires actual records")
    require(type(seed) is int, "review shuffle seed must be integer")
    packets, private = [], {}
    for row in records:
        require(all(isinstance(row.get(k), str) and row[k] for k in ["case_id", "variant", "question", "answer"]), "review requires identity, question and actual answer")
        replicate = row.get("replicate", 0)
        require(type(replicate) is int and replicate >= 0, "invalid replicate")
        ident = "review_" + opaque_id(secret, repr((row["case_id"], row["variant"], replicate)))
        require(ident not in private, "duplicate review identity")
        require(isinstance(row.get("evidence"), list), "review evidence must be list")
        citations = []
        for e in row["evidence"]:
            require(isinstance(e, dict) and isinstance(e.get("text"), str), "review evidence requires actual text")
            # These are actual retrieved citations, not the gold source list.
            citations.append({k: e[k] for k in ["citation_marker", "source_title", "page", "text", "source_sha256"] if k in e})
        packets.append({"review_id": ident, "question": row["question"], "answer": row["answer"], "evidence": citations})
        private[ident] = {"case_id": row["case_id"], "variant": row["variant"], "replicate": replicate}
    random.Random(seed).shuffle(packets)
    return packets, private
