"""Registered source identity for original RAG evidence, never inferred dates.

The report registry records publication/download time and the original PDF hash.
Chunk IDs bind semantic hits back to that registry without changing durable DTOs.
Unknown or conflicting identities remain unknown.
"""
import csv
from functools import lru_cache
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
REPORTS_FILE = ROOT / "data/metadata/reports_manifest.csv"
CHUNKS_DIR = ROOT / "data/chunks"


@lru_cache(maxsize=1)
def reports():
    if not REPORTS_FILE.is_file():
        return {}
    with REPORTS_FILE.open(encoding="utf-8", newline="") as stream:
        result = {}
        conflicts = set()
        for row in csv.DictReader(stream):
            key = row.get("report_id", "")
            if key in result and result[key] != row:
                conflicts.add(key)
            result[key] = row
    return {k: v for k, v in result.items() if k and k not in conflicts}


@lru_cache(maxsize=1)
def chunk_reports():
    result, conflicts = {}, set()
    for path in sorted(CHUNKS_DIR.glob("*.jsonl")):
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                key, report = row.get("chunk_id", ""), row.get("report_id", "")
                if not key or report not in reports():
                    continue
                if key in result and result[key] != report:
                    conflicts.add(key)
                result[key] = report
    return {k: v for k, v in result.items() if k not in conflicts}


def source_metadata(*, report_id="", chunk_id="", company="", source_url=""):
    if not report_id and chunk_id:
        report_id = chunk_reports().get(chunk_id, "")
    row = reports().get(report_id)
    if row is None or (company and row.get("company") and row["company"] != company):
        return {}
    if source_url and row.get("source_url") and row["source_url"] != source_url:
        return {}
    published = row.get("published_at", "")
    version = row.get("sha256", "")
    year = row.get("year", "")
    return {"report_id": report_id, "source_url": row.get("source_url", ""),
        "published_at": published if re.fullmatch(r"\d{4}-\d{2}-\d{2}", published) else "",
        "period": year if row.get("kind") == "annual" and re.fullmatch(r"\d{4}", year) else "",
        "version": version if re.fullmatch(r"[0-9a-f]{64}", version) else "",
        "fetched_at": row.get("downloaded_at", ""),
        "source_type": row.get("source_type", ""), "source_tier": row.get("source_tier", "")}
