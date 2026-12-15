"""Deterministic market environment analysis for a single-stock report.

The analysis only reads already selected, analysis-time eligible evidence cards.
It extracts dated index quotes for the broad A-share market, keeps the series in
the order the evidence states it, and computes a range change only between the
first and last quote of the same index inside the observation window. Quotes
dated after the frozen analysis cutoff are excluded even when the enclosing
evidence card itself is eligible. The section describes what already happened;
it never turns the series into an independent market forecast or price target.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Iterable, Mapping

from aika.evidence_card import (
    ResearchScope,
    card_text,
    citation,
    citation_order,
    source_text,
)

SECTION_TITLE = "## 大盘环境"
METHOD_NOTE = ("指数行情按证据中的明确日期冻结，只对同一指数的区间首尾做确定性比较；"
               "不生成点位预测、涨跌判断或投资建议。")
INTRO = ("本节只使用分析时点前已公开的指数行情，描述已发生的区间变化，"
         "不提供独立大盘方向或点位预测。")

# Explicit broad-market indexes only; a generic "指数" or an industry
# prosperity index must never be read as a market quote.
INDEX_NAMES = (
    "上证指数", "上证综指", "深证成指", "深证综指", "创业板指数", "创业板指",
    "沪深300", "中证500", "中证1000", "科创50", "北证50", "万得全A",
)
INDEX_PATTERN = re.compile("|".join(re.escape(name) for name in INDEX_NAMES))
# Aliases of the same index only; 深证综指 is a different index from 深证成指.
CANONICAL_INDEX = {"上证综指": "上证指数", "创业板指数": "创业板指"}
# A list such as "上证指数、深证成指分别收于…" shares one predicate after the
# names; only separators may appear between those names.
INDEX_SEPARATOR = re.compile(r"^[、,，/和与及跟\s]*$")

DATE_PATTERNS = (
    re.compile(r"(?P<year>(?:19|20)\d{2})\s*年\s*(?P<month>1[0-2]|0?[1-9])\s*月"
               r"\s*(?P<day>3[01]|[12]\d|0?[1-9])\s*日"),
    re.compile(r"(?P<year>(?:19|20)\d{2})[-/](?P<month>1[0-2]|0?[1-9])"
               r"[-/](?P<day>3[01]|[12]\d|0?[1-9])"),
)
QUOTE = re.compile(r"(?<![\d.])(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>点)")
FORECAST = re.compile(
    r"预计|预测|料将|有望|目标(?:点位|位|价)|上看|下看|看多|看空|"
    r"(?:将|会)(?:涨|跌|升|降|站上|突破|回到|上行|下行|至)|"
    r"涨至|跌至|上行至|下行至|建议(?:买入|增持|减持|配置|关注)"
)
SENTENCE_END = re.compile(r"[。；;！？\n]")
MARKET_CLAIM_TERMS = re.compile(
    r"上证指数|上证综指|深证成指|深证综指|创业板指|创业板指数|沪深300|中证500|"
    r"中证1000|科创50|北证50|万得全A|大盘|两市|A股三大指数"
)
LEVEL = re.compile(r"(?<![\d.])\d[\d,]*(?:\.\d+)?\s*点")
REASON_LABELS = {"service_unavailable": "检索服务不可用", "timeout": "检索超时"}


def _sentences(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for match in SENTENCE_END.finditer(text):
        if match.start() > start:
            spans.append((start, match.start()))
        start = match.end()
    if start < len(text):
        spans.append((start, len(text)))
    return [(begin, end) for begin, end in spans if text[begin:end].strip()]


def _parse_date(match: re.Match[str]) -> date | None:
    try:
        return date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return None


def _dates(text: str) -> list[tuple[int, date]]:
    output: list[tuple[int, date]] = []
    for pattern in DATE_PATTERNS:
        for match in pattern.finditer(text):
            parsed = _parse_date(match)
            if parsed is not None:
                output.append((match.start(), parsed))
    output.sort(key=lambda row: row[0])
    return output


def _date_label(value: date) -> str:
    return f"{value.year}年{value.month}月{value.day}日"


def _cutoff_date(as_of: str) -> date | None:
    """Resolve the frozen analysis cutoff date (Beijing time), if provided."""
    value = str(as_of or "").strip()
    if not value:
        return None
    try:
        from aika.as_of import parse_cutoff
        parsed = parse_cutoff(value)
    except (ValueError, TypeError):
        return None
    return parsed.date if parsed else None


def _decimal(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _signed(value: Decimal, suffix: str = "") -> str:
    rounded = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if rounded == 0:
        return f"0.00{suffix}"
    return f"{rounded:+.2f}{suffix}"


def _change(first: Mapping[str, Any], last: Mapping[str, Any]) -> dict[str, Any]:
    first_value = _decimal(first["value"])
    last_value = _decimal(last["value"])
    citations = sorted({str(first.get("citation_id") or ""), str(last.get("citation_id") or "")}
                       - {""}, key=citation_order)
    pair = {"from": first["raw"], "to": last["raw"], "citations": citations}
    if first_value is None or last_value is None:
        return {"status": "not_comparable", "reason": "取值无法解析，未计算区间变化", **pair}
    delta = last_value - first_value
    percent = None if first_value == 0 else delta / first_value * 100
    if delta > 0:
        direction, direction_label = "up", "上升"
    elif delta < 0:
        direction, direction_label = "down", "下降"
    else:
        direction, direction_label = "flat", "持平"
    return {
        "status": "range",
        "from": pair["from"], "to": pair["to"],
        "absolute": _signed(delta), "absolute_label": _signed(delta, " 点"),
        "percent": None if percent is None else f"{percent.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP):.2f}",
        "percent_label": None if percent is None else _signed(percent, "%"),
        "direction": direction, "direction_label": direction_label,
        "citations": pair["citations"],
    }


def _compare(observations: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    by_date: dict[str, list[str]] = {}
    for item in observations:
        by_date.setdefault(item["date"], []).append(item["raw"])
    conflicts = [key for key, values in by_date.items() if len(set(values)) > 1]
    if conflicts:
        return ({"status": "conflict",
                 "reason": "同一日期存在不同取值，未计算区间变化"},
                observations[0], observations[0])
    if len(observations) == 1:
        return ({"status": "single", "reason": "只有单期行情，不能计算区间变化"},
                observations[0], observations[0])
    return _change(observations[0], observations[-1]), observations[0], observations[-1]


def _observation_citations(rows: Iterable[Mapping[str, Any]]) -> list[str]:
    return sorted({str(row.get("citation_id") or "") for row in rows if row.get("citation_id")},
                  key=citation_order)


def _index_quote_pairs(sentence: str) -> list[tuple[re.Match[str], re.Match[str]]]:
    """Pair each index mention with its own quote, never a later index's value."""
    matches = list(INDEX_PATTERN.finditer(sentence))
    quotes = list(QUOTE.finditer(sentence))
    pairs: list[tuple[re.Match[str], re.Match[str]]] = []
    position = 0
    while position < len(matches):
        end = position + 1
        while end < len(matches) and INDEX_SEPARATOR.fullmatch(
                sentence[matches[end - 1].end():matches[end].start()]):
            end += 1
        chain = matches[position:end]
        limit = matches[end].start() if end < len(matches) else len(sentence)
        if len(chain) > 1:
            following = [quote for quote in quotes
                         if chain[-1].end() <= quote.start() < limit]
            if len(following) >= len(chain):
                pairs.extend(zip(chain, following[:len(chain)]))
            # A partially quoted list is ambiguous; attributing any value would
            # mislabel one index, so the whole list is left without a series.
            position = end
            continue
        quote = QUOTE.search(sentence, chain[0].end(), limit)
        if quote is not None:
            pairs.append((chain[0], quote))
        position = end
    return pairs


def _read_observations(text: str, card: Any, cutoff: date | None) -> dict[str, list[dict[str, Any]]]:
    citation_id = citation(card)
    source = source_text(card)
    observations: list[dict[str, Any]] = []
    unattributed: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    forecasts: list[dict[str, Any]] = []
    for begin, end in _sentences(text):
        sentence = text[begin:end]
        if not INDEX_PATTERN.search(sentence):
            continue
        forecast = FORECAST.search(sentence)
        forecast_noted = False

        def note_forecast() -> None:
            nonlocal forecast_noted
            if forecast_noted:
                return
            # A predicted level is not an observed quote and is never displayed.
            forecast_noted = True
            forecasts.append({"reason": "证据中出现对大盘的预测，未作为已发生行情",
                              "citation_id": citation_id})

        dates = _dates(sentence)
        for index_match, quote in _index_quote_pairs(sentence):
            if forecast is not None and (index_match.start() > forecast.start()
                                         or quote.start() > forecast.start()):
                note_forecast()
                continue
            name = CANONICAL_INDEX.get(index_match.group(0), index_match.group(0))
            quote_position = quote.start()
            before = [row for row in dates if row[0] < quote_position]
            parsed_date = (before[-1][1] if before else dates[0][1] if dates else None)
            value = re.sub(r"\s+", "", quote["value"])
            raw = f"{value}点"
            if parsed_date is None:
                unattributed.append({"name": name, "value": value, "raw": raw,
                                     "citation_id": citation_id, "source": source,
                                     "missing": ["日期"]})
                continue
            if cutoff is not None and parsed_date > cutoff:
                excluded.append({"reason": "行情日期晚于分析时点",
                                 "citation_id": citation_id})
                continue
            row = {"name": name, "date": parsed_date.isoformat(),
                   "date_label": _date_label(parsed_date), "value": value, "raw": raw,
                   "unit": "点", "citation_id": citation_id, "source": source}
            if not source:
                unattributed.append({**row, "missing": ["来源"]})
            else:
                observations.append(row)
    return {"observations": observations, "unattributed": unattributed,
            "excluded": excluded, "forecasts": forecasts}


def _dedupe(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    output, seen = [], set()
    for row in rows:
        key = (row.get("name"), row.get("date"), row.get("raw"))
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output


def _index_entry(name: str, rows: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(rows, key=lambda item: item["date"])
    change, first, last = _compare(ordered)
    sources: list[str] = []
    for item in ordered:
        source = str(item.get("source") or "").strip()
        if source and source not in sources:
            sources.append(source)
    return {
        "name": name,
        "window": {"start": first["date"], "end": last["date"],
                   "start_label": first["date_label"], "end_label": last["date_label"]},
        "observations": [{key: item[key] for key in
                          ("date", "date_label", "value", "raw", "unit", "citation_id", "source")}
                         for item in ordered],
        "change": change,
        "sources": sources,
        "citation_ids": _observation_citations(ordered),
    }


def analyze_market(company: str, cards: Iterable[Any], *, full_name: str = "",
                   stock_code: str = "", as_of: str = "",
                   service_failures: Iterable[Mapping[str, Any]] = ()) -> dict[str, Any] | None:
    """Build the deterministic market environment view from eligible evidence."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    scope = ResearchScope(company=company, full_name=str(full_name or ""),
                          stock_code=stock_code)
    cutoff = _cutoff_date(as_of)
    observations: list[dict[str, Any]] = []
    unattributed: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    forecasts: list[dict[str, Any]] = []
    for card in cards:
        text = card_text(card)
        if not text:
            continue
        found = _read_observations(text, card, cutoff)
        observations.extend(found["observations"])
        unattributed.extend(found["unattributed"])
        excluded.extend(found["excluded"])
        forecasts.extend(found["forecasts"])
    observations = _dedupe(observations)
    unattributed = _dedupe(unattributed)
    excluded = _dedupe(excluded)
    forecasts = _dedupe(forecasts)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in observations:
        grouped.setdefault(str(row["name"]), []).append(row)
    indices = [_index_entry(name, rows) for name, rows in grouped.items()]
    failures: list[dict[str, Any]] = []
    seen_failures: set[tuple[str, str, str]] = set()
    for failure in service_failures:
        if str(failure.get("retrieval_outcome") or "") not in REASON_LABELS:
            continue
        reason_code = str(failure.get("retrieval_outcome"))
        entry = {"backend": str(failure.get("backend") or failure.get("tool") or ""),
                 "reason_code": reason_code,
                 "tool": str(failure.get("tool") or ""),
                 "reason": REASON_LABELS[reason_code]}
        key = (entry["backend"], entry["reason_code"], entry["tool"])
        if key in seen_failures:
            continue
        seen_failures.add(key)
        failures.append(entry)
    gaps: list[str] = []
    for index in indices:
        status = index["change"].get("status")
        if status == "single":
            gaps.append(f"{index['name']}只有单期行情，不能计算区间变化。")
        elif status == "conflict":
            gaps.append(f"{index['name']}同一日期存在不同取值，未计算区间变化。")
        elif status == "not_comparable":
            gaps.append(f"{index['name']}{index['change'].get('reason', '')}。")
    if forecasts:
        gaps.append("证据中出现对大盘的预测，未作为已发生行情。")
    if unattributed:
        gaps.append("部分指数行情缺少来源或日期，仅保留事实，未纳入区间变化。")
    if not indices:
        gaps.append("缺少可核验的大盘指数行情。")
    if excluded:
        gaps.append(f"已排除晚于分析时点的行情记录 {len(excluded)} 条（未显示其取值）。")
    citations = _observation_citations([*observations, *unattributed])
    return {
        "version": 1,
        "company": scope.company,
        "full_name": scope.full_name,
        "stock_code": scope.stock_code,
        "as_of": str(as_of or ""),
        "section_title": SECTION_TITLE,
        "frozen": True,
        "indices": indices,
        "unattributed": unattributed,
        "excluded_count": len(excluded),
        "excluded": excluded,
        "forecast_notes": forecasts,
        "service_failures": failures,
        "gaps": list(dict.fromkeys(gaps))[:8],
        "method_note": METHOD_NOTE,
        "citation_ids": citations,
    }


def _series_line(observations: Iterable[Mapping[str, Any]]) -> str:
    parts = []
    for item in observations:
        part = f"{item.get('date_label')} {item.get('raw')}".strip()
        citation = str(item.get("citation_id") or "").strip()
        if citation:
            part += f" [{citation}]"
        parts.append(part)
    return "；".join(parts)


def _change_line(change: Mapping[str, Any]) -> str:
    status = change.get("status")
    if status == "range":
        citations = "".join(f"[{cid}]" for cid in change.get("citations") or [])
        return (f"区间变化：{change.get('from')} → {change.get('to')}，"
                f"变化 {change.get('absolute_label')}（{change.get('direction_label')}）；"
                f"仅描述区间内已发生行情。{citations}".strip())
    if status == "single":
        return f"区间变化缺口：{change.get('reason')}；可用单期事实已保留。"
    if status == "conflict":
        return f"区间变化缺口：{change.get('reason')}；可用事实已保留。"
    return f"区间变化缺口：{change.get('reason', '未计算区间变化')}。"


def render_market_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible section; every quote carries a date, source and citation."""
    if not isinstance(analysis, Mapping):
        return ""
    lines = [SECTION_TITLE, "", INTRO]
    for index in list(analysis.get("indices") or [])[:4]:
        lines.append(f"- 指数：{index.get('name')}")
        window = index.get("window") or {}
        lines.append(f"  - 观察区间：{window.get('start_label')} 至 {window.get('end_label')}")
        lines.append(f"  - 指数序列：{_series_line(index.get('observations') or [])}")
        lines.append(f"  - {_change_line(index.get('change') or {})}")
        sources = "、".join(index.get("sources") or [])
        if sources:
            lines.append(f"  - 来源：{sources}")
    for item in list(analysis.get("unattributed") or [])[:3]:
        citation = str(item.get("citation_id") or "").strip()
        tail = f" [{citation}]" if citation else ""
        missing = "、".join(item.get("missing") or []) or "来源或日期"
        lines.append(f"- 未列入可核验序列：{item.get('date_label') or ''} {item.get('raw')}"
                     f"{tail} 缺少{missing}，仅保留事实。".replace("  ", " "))
    if analysis.get("excluded_count"):
        lines.append(f"- 已排除晚于分析时点的行情记录 {analysis.get('excluded_count')} 条"
                     "（未显示其取值，不参与区间变化与回答）。")
    if not analysis.get("indices"):
        lines.append("- 影响：无法说明分析时点的大盘背景，其他分析内容仍予保留。")
    covered = {str(index.get("name")) for index in analysis.get("indices") or []}
    for gap in list(analysis.get("gaps") or [])[:6]:
        if any(gap.startswith(name) for name in covered):
            continue
        if gap.startswith("已排除晚于分析时点"):
            continue
        lines.append(f"- 资料缺口：{gap}")
    for failure in list(analysis.get("service_failures") or [])[:3]:
        lines.append(f"- 服务故障：{failure.get('backend')} {failure.get('reason')}"
                     f"（{failure.get('reason_code')}）；影响：本次行情证据可能不完整，"
                     "未以推测指数或行情数字填充，其他有效内容保留。")
    lines.append(f"- 方法边界：{analysis.get('method_note') or METHOD_NOTE}")
    return "\n".join(lines).strip()


def append_market_section(answer: str, analysis: Mapping[str, Any] | None) -> str:
    section = render_market_section(analysis)
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


def _normalize_level(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "")).replace(",", "")


def strip_market_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored market forecasts and levels absent from the frozen series."""
    value = str(answer or "")
    if not value.strip():
        return value, 0
    allowed: set[str] = set()
    if isinstance(analysis, Mapping):
        for index in analysis.get("indices") or []:
            for observation in index.get("observations") or []:
                allowed.add(_normalize_level(str(observation.get("raw") or "")))
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if MARKET_CLAIM_TERMS.search(piece):
                if FORECAST.search(piece):
                    removed += 1
                    continue
                levels = {_normalize_level(match.group(0)) for match in LEVEL.finditer(piece)}
                if levels and not levels <= allowed:
                    removed += 1
                    continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed
