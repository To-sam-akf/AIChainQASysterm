"""Temporary compatibility wrapper for the former research-output module.

The implementation moved to :mod:`aika.research_outputs`, which is the single
owner of deterministic report/table/checklist/gap construction. This module
only re-exports the same objects so existing imports keep working; new code
must import from ``aika.research_outputs``. It is not a second implementation
and holds no task execution, storage or recovery logic.
"""
from __future__ import annotations

from aika.research_outputs import (
    EXPOSURE_LABELS,
    agent_coverage_score,
    build_research_outputs,
    card_lines,
    card_text_attr,
    cards_by_type,
    companies_from_dossiers,
    company_compare_table,
    covered_company_names,
    dedupe_gap_rows,
    direct_exposure_cards,
    dossier_gap_lines,
    evidence_gap_list,
    follow_up_for_risk,
    format_record_source,
    format_source,
    has_direct_exposure,
    infer_record_segments,
    merge_gap_rows,
    normalize_key,
    ordered_companies,
    report_coverage_metrics,
    research_report,
    risk_checklist,
    short_text,
    strongest_exposure,
    suggested_source_for_gap,
    summarize_company_evidence,
    unique,
    with_citation,
)


__all__ = [
    "EXPOSURE_LABELS",
    "agent_coverage_score",
    "build_research_outputs",
    "card_lines",
    "card_text_attr",
    "cards_by_type",
    "companies_from_dossiers",
    "company_compare_table",
    "covered_company_names",
    "dedupe_gap_rows",
    "direct_exposure_cards",
    "dossier_gap_lines",
    "evidence_gap_list",
    "follow_up_for_risk",
    "format_record_source",
    "format_source",
    "has_direct_exposure",
    "infer_record_segments",
    "merge_gap_rows",
    "normalize_key",
    "ordered_companies",
    "report_coverage_metrics",
    "research_report",
    "risk_checklist",
    "short_text",
    "strongest_exposure",
    "suggested_source_for_gap",
    "summarize_company_evidence",
    "unique",
    "with_citation",
]
