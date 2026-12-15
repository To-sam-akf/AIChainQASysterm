"""Pure presentation vocabulary for deterministic research rows.

This module owns the verifiable row shapes emitted by the eight deterministic
sections: fact, calculation, inference, gap and note rows, citation/source/
attribution tails and inline cited items, the declarative period-change and
valuation-range rows, the author-row guards, and the display helpers shared by
the financial, industry, valuation and growth analyses.

It imports only the standard library. It does not read evidence cards, run
analysis, hold section headings/preambles/grouping, or own composition,
verification, publication, result/diagnostic projection or model-claim
stripping.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping

RISK_TRIGGER_WORDS = ("风险", "不确定", "波动", "违约", "不及预期")

__all__ = (
    "RISK_TRIGGER_WORDS",
    "format_number",
    "caliber_text",
    "citation_tail",
    "source_tail",
    "attribution",
    "cited_item",
    "fact_row",
    "calculation_row",
    "inference_row",
    "gap_row",
    "note_row",
    "period_change_rows",
    "valuation_range_row",
)

_ROW_KINDS = {
    "note_row": "说明行",
    "gap_row": "缺口行",
    "calculation_row": "计算行",
}


def format_number(value: Decimal) -> str:
    """Format a decimal with thousands separators and at most two decimals.

    Migrated verbatim from the financial section's former private display
    formatter: trailing zeros and a trailing decimal point are removed, and
    empty or ``"-"`` results become ``"0"``. Existing edge behaviour (for
    example ``Decimal("-0.004")`` -> ``"-0"``) is intentionally preserved.
    """
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{quantized:,.2f}".rstrip("0").rstrip(".")
    return text if text not in {"", "-"} else "0"


def caliber_text(caliber: Mapping[str, Any]) -> str:
    """Join the non-empty region and definition of a statistical caliber.

    Migrated verbatim from the industry section's former private caliber
    helper: both fields are joined with ``、``, an empty caliber becomes
    ``"未标注"``, and no extra stripping or normalisation is applied.
    """
    parts = [str(caliber.get("region") or ""), str(caliber.get("definition") or "")]
    return "、".join(part for part in parts if part) or "未标注"


def citation_tail(citations: Iterable[str], *, space_before: bool = True) -> str:
    """Join citations as ``[E1][E2]`` in input order, skipping empty values.

    Callers own ordering and deduplication: repeated observations that cite the
    same card keep their repeated citation.
    """
    parts = [f"[{citation}]" for citation in citations if citation]
    if not parts:
        return ""
    text = "".join(parts)
    return f" {text}" if space_before else text


def source_tail(sources: Iterable[str]) -> str:
    """Return ``（来源：A、B）`` from stripped, non-empty, first-seen sources."""
    cleaned: list[str] = []
    for source in sources:
        text = str(source or "").strip()
        if text and text not in cleaned:
            cleaned.append(text)
    if not cleaned:
        return ""
    return f"（来源：{'、'.join(cleaned)}）"


def attribution(citations: Iterable[str] = (), sources: Iterable[str] = (), *,
                space_before: bool = True) -> str:
    """Join citations first and sources second, without space between them."""
    return (citation_tail(citations, space_before=space_before)
            + source_tail(sources))


def cited_item(text: str, *, kind: str = "", citations: Iterable[str] = (),
               sources: Iterable[str] = (), space_before: bool = True) -> str:
    """Append an optional ``（kind）`` label and the attribution to inline text."""
    body = f"{text}（{kind}）" if kind else f"{text}"
    return body + attribution(
        citations=citations, sources=sources, space_before=space_before)


def _row_prefix(label: str, depth: int) -> str:
    return f"{'  ' * depth}- " + (f"{label}：" if label else "")


def _guard_author_row(row_name: str, label: str, content: str) -> None:
    kind = f"{_ROW_KINDS[row_name]}（{row_name}）"
    for part in (label, content):
        text = str(part or "")
        for trigger in ("%", "％", *RISK_TRIGGER_WORDS):
            if trigger in text:
                raise ValueError(
                    f"{kind}不允许包含作者手写百分比或风险触发词：{trigger}")


def _attributed_row(label: str, text: str, *, citations: Iterable[str],
                    sources: Iterable[str], depth: int,
                    attribution_after_stop: bool,
                    attribution_space: bool, terminator: str) -> str:
    body = _row_prefix(label, depth) + text
    tail = attribution(
        citations=citations, sources=sources, space_before=attribution_space)
    if attribution_after_stop:
        return body + terminator + tail
    return body + tail + terminator


def fact_row(label: str, text: str, *, citations: Iterable[str] = (),
             sources: Iterable[str] = (), depth: int = 0,
             attribution_after_stop: bool = False,
             attribution_space: bool = True, terminator: str = "。") -> str:
    """Build a fact row: an optionally labelled bullet with citations/sources.

    Evidence facts may legitimately contain percentages and risk words, so this
    row applies no author-row guard.
    """
    return _attributed_row(
        label, text, citations=citations, sources=sources, depth=depth,
        attribution_after_stop=attribution_after_stop,
        attribution_space=attribution_space, terminator=terminator)


def calculation_row(label: str, text: str, *, citations: Iterable[str] = (),
                    sources: Iterable[str] = (), depth: int = 0,
                    attribution_after_stop: bool = False,
                    attribution_space: bool = True,
                    terminator: str = "。") -> str:
    """Build a calculated/derived row; author-written percentages and risk words fail."""
    _guard_author_row("calculation_row", label, text)
    return _attributed_row(
        label, text, citations=citations, sources=sources, depth=depth,
        attribution_after_stop=attribution_after_stop,
        attribution_space=attribution_space, terminator=terminator)


def inference_row(label: str, text: str, *, depth: int = 0,
                  terminator: str = "。") -> str:
    """Build an inference/conditional row; embedded evidence may carry risk words."""
    return _row_prefix(label, depth) + text + terminator


def gap_row(reason: str, *, label: str = "资料缺口", depth: int = 0) -> str:
    """Build a gap row without appending a terminator; percentages/risk words fail."""
    _guard_author_row("gap_row", label, reason)
    return _row_prefix(label, depth) + reason


def note_row(label: str, text: str, *, depth: int = 0,
             terminator: str = "。") -> str:
    """Build an author method/boundary note; percentages/risk words fail."""
    _guard_author_row("note_row", label, text)
    return _row_prefix(label, depth) + text + terminator


def period_change_rows(label: str, prior_period: str, prior_display: str,
                       current_period: str, current_display: str, *,
                       formula: str, change_label: str, direction: str,
                       change: str, citations: Iterable[str] = (),
                       sources: Iterable[str] = ()) -> str:
    """Build the two-line declarative period-change row.

    The first line is a fact row with the citation/source tail after the stop;
    the second line puts the formula, change label, direction, percentage and
    citations on one line so ``numeric_evidence.period_change`` can support the
    stated direction. Sources are not repeated on the formula line.
    """
    refs = list(citations)
    head = fact_row(
        label,
        f"{prior_period} {prior_display} → {current_period} {current_display}",
        citations=refs, sources=sources, attribution_after_stop=True,
    )
    detail = (f"  公式：{formula}；{change_label}：{direction} {change}。"
              + citation_tail(refs))
    return head + "\n" + detail


def _bound_text(bound: Mapping[str, Any]) -> str:
    operand = bound.get("operand") or {}
    return (f"{operand.get('period')} {operand.get('raw')} × "
            f"{bound.get('multiple')} 倍 → {bound.get('display')}")


def valuation_range_row(lower: Mapping[str, Any], upper: Mapping[str, Any], *,
                        citations: Iterable[str] = ()) -> str:
    """Build the declarative example-valuation range row.

    The row reads ``operand.period``, ``operand.raw``, ``multiple`` and
    ``display`` from both bounds without mutating them, and keeps citations
    immediately after the stop so ``numeric_evidence.valuation_range`` can
    support both bounds.
    """
    text = (f"下界 {_bound_text(lower)}；上界 {_bound_text(upper)}；"
            "示例区间不构成目标价")
    return calculation_row(
        "区间复算（示例方法，计算）", text, citations=citations,
        attribution_after_stop=True, attribution_space=False,
    )
