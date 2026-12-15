"""Deterministic financial analysis for a single stock.

The analysis only uses already selected, source-checked company formal
disclosures. It keeps each original amount, unit, currency, consolidation
scope and period, checks whether two periods are comparable, and computes the
period change with an explicit formula. Amounts in different currencies,
different period lengths or different consolidation scopes are reported as not
comparable; a zero prior amount never produces a growth rate.

Third-party financial figures are listed as leads only and are never used for
the deterministic calculation. Card accessors, company scoping, citation
ordering and source classification are reused from the evidence card reader
instead of being re-implemented.
"""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Iterable, Mapping

from aika.evidence_card import (
    SOURCE_COMPANY,
    ResearchScope,
    card_text,
    citation,
    citation_order,
    scope_cards,
    source_class,
    source_text,
)
from aika.period_amount import (
    DisclosurePeriod,
    currency_label,
    financial_comparability,
    finite_decimal,
    parse_period,
    period_sort_key,
    registered_period,
    scope_label,
    scope_near,
    unit_label,
    unit_parts,
)

_HEADING = "## 财务与确定性计算"

AMOUNT = re.compile(
    r"(?P<loss>亏损)?\s*(?P<sign>[-−])?\s*"
    r"(?P<value>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>亿美元|万美元|美元|亿港元|万港元|港元|亿元|万元|元)"
)
# A range phrase such as "从1亿元增长到12,000万元" states no periods of its
# own. The old PERIOD.search guard treated any year in the gap between the two
# amounts as a period marker; keep that domain guard here while the period
# parsing itself lives in aika.period_amount.
_RANGE_PERIOD_MARK = re.compile(r"(?:19|20)\d{2}")
RANGE_CONNECTOR = re.compile(r"(?:增长|提升|增加|上升|下降|减少|变为|增至|达到|到|至|为)")
METRIC_DEFS = (
    ("revenue", "营业收入", re.compile(r"营业(?:总)?收入|主营业务收入|销售收入|营收")),
    ("net_profit", "归母净利润",
     re.compile(r"归属于(?:上市公司|母公司)股东的净利润|归母净利润|归母净利")),
    ("operating_cash_flow", "经营活动产生的现金流量净额",
     re.compile(r"经营活动(?:产生)?的?现金流量净额|经营活动现金流量净额")),
)
METRIC_LABELS = {key: label for key, label, _ in METRIC_DEFS}
METRIC_PATTERNS = {key: pattern for key, _, pattern in METRIC_DEFS}
GROWTH_CLAIM = re.compile(r"同比|增长|下降|增加|减少|提升|上升")
PERCENT = re.compile(r"[-−]?\d+(?:\.\d+)?\s*[%％]")
# Conservative list of other financial-statement subject words. An amount whose
# text after the current metric label names one of these subjects is not bound
# to the current metric; subjects outside this list keep the old binding. The
# current metric's own label is consumed before the window, so words such as
# “利润” or “现金流” inside “归属于上市公司股东的净利润”/“经营活动产生的
# 现金流量净额” never count as another subject.
OTHER_SUBJECT_KEYWORDS = (
    "成本", "费用", "利润", "毛利", "研发", "资产", "负债", "权益", "现金流",
    "应收", "应付", "存货", "股本", "分红", "市值", "订单金额", "合同金额", "税金",
)
# Non-numeric parentheticals that qualify the current metric itself, such as
# “（以下简称净利润）”“（扣除股份支付费用后）” or “（不含营业成本）”, are
# ignored before the subject check. A parenthetical is exempt only when it has
# no Arabic digits and contains one of these markers; numeric parentheticals
# (e.g. “（其中营业成本为6,000万元）”) and unmarked parentheticals keep the
# conservative check, so a real other-subject amount is still excluded.
QUALIFIER_PARENTHETICAL_MARKERS = (
    "以下简称", "简称", "下称", "即", "扣除", "剔除", "去除",
    "不含", "不包含", "含", "包括", "其中",
)
_PARENTHETICAL = re.compile(r"[（(]([^（）()]*)[）)]")
_ARABIC_DIGIT = re.compile(r"[0-9]")


def _without_qualifier_parentheticals(text: str) -> str:
    """Drop non-numeric qualifier/alias parentheticals from a window prefix."""
    def replace(match: re.Match[str]) -> str:
        content = match.group(1)
        if _ARABIC_DIGIT.search(content):
            return match.group(0)
        if any(marker in content for marker in QUALIFIER_PARENTHETICAL_MARKERS):
            return ""
        return match.group(0)
    return _PARENTHETICAL.sub(replace, text)


def _names_other_subject(between: str) -> bool:
    """Whether the text before an amount names another financial subject."""
    between = _without_qualifier_parentheticals(between)
    return any(keyword in between for keyword in OTHER_SUBJECT_KEYWORDS)


def _value_from_match(match: re.Match[str], *, text: str, card: Any,
                      period: DisclosurePeriod | None,
                      start: int, end: int, card_source_class: str) -> dict[str, Any]:
    currency, magnitude, _family = unit_parts(match.group("unit"))
    number = finite_decimal(match.group("value")) or Decimal(0)
    if match.group("sign") or match.group("loss"):
        number = -number
    return {
        "metric_period": period,
        "period": period.label if period else "",
        "year": period.year if period else 0,
        "grain": period.grain if period else "",
        "raw": re.sub(r"\s+", "", match.group(0)).lstrip("为是达约：:"),
        "value": str(number),
        "unit": match.group("unit"),
        "currency": currency,
        "magnitude": magnitude,
        "base": number * magnitude,
        "scope": scope_near(text, start, end),
        "citation_id": citation(card),
        "source": source_text(card),
        "source_class": card_source_class,
    }


def _extract_values(text: str, card: Any) -> list[dict[str, Any]]:
    """Read period-bound amounts that follow an exact financial metric label."""
    card_source_class = source_class(card)
    output: list[dict[str, Any]] = []
    for sentence in re.split(r"(?<=[。；;！？\n])", text):
        if not sentence.strip():
            continue
        occurrences = []
        for key, _label, pattern in METRIC_DEFS:
            for match in pattern.finditer(sentence):
                occurrences.append((match.start(), match.end(), key))
        occurrences.sort()
        for index, (start, end, key) in enumerate(occurrences):
            boundary = occurrences[index + 1][0] if index + 1 < len(occurrences) else len(sentence)
            prefix = sentence[:start]
            if re.search(r"占\s*$", prefix[-3:]):
                # A share sentence ("占营业收入的比例") does not disclose revenue.
                continue
            window = sentence[end:boundary]
            amounts = [match for match in AMOUNT.finditer(window)
                       if not _names_other_subject(window[:match.start()])]
            if not amounts:
                continue
            period = parse_period(prefix)
            range_gap = window[amounts[0].end():amounts[1].start()] if len(amounts) == 2 else ""
            if (len(amounts) == 2 and RANGE_CONNECTOR.search(range_gap)
                    and not _RANGE_PERIOD_MARK.search(range_gap)
                    and not re.search(r"[，,。；;]", range_gap)):
                # "从1亿元增长到12,000万元" states two amounts without periods
                # of their own; never bind the card period to both.
                for match, role in zip(amounts, ("prior", "current")):
                    item = _value_from_match(match, text=sentence, card=card, period=None,
                                             start=end + match.start(), end=end + match.end(),
                                             card_source_class=card_source_class)
                    item["metric"] = key
                    item["range_role"] = role
                    output.append(item)
                continue
            for match in amounts:
                local_period = (parse_period(sentence[:end + match.start()])
                                or parse_period(window[match.end():match.end() + 12])
                                or period)
                item = _value_from_match(
                    match, text=sentence, card=card, period=local_period,
                    start=end + match.start(), end=end + match.end(),
                    card_source_class=card_source_class)
                item["metric"] = key
                output.append(item)
    return output


def _format_number(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{quantized:,.2f}".rstrip("0").rstrip(".")
    return text if text not in {"", "-"} else "0"


def _format_percent(value: Decimal) -> str:
    quantized = (value * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{quantized:.2f}".rstrip("0").rstrip(".")
    return f"{text}%"


def _display_value(item: Mapping[str, Any], magnitude: int) -> str:
    base = finite_decimal(item.get("base")) or Decimal(0)
    raw = str(item.get("raw") or "")
    if int(item.get("magnitude") or 1) == magnitude:
        return raw
    unit = unit_label(str(item.get("currency") or "CNY"), magnitude)
    return f"{raw}（{_format_number(base / magnitude)}{unit}）"


def _public_value(item: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "raw": item.get("raw", ""),
        "value": item.get("value", ""),
        "unit": item.get("unit", ""),
        "currency": item.get("currency", "CNY"),
        "scope": item.get("scope", ""),
        "period": item.get("period", ""),
        "citation_id": item.get("citation_id", ""),
        "source": item.get("source", ""),
    }


def _citations(items: Iterable[Mapping[str, Any]]) -> list[str]:
    return sorted({str(item.get("citation_id") or "") for item in items
                   if item.get("citation_id")}, key=citation_order)


def _sources(items: Iterable[Mapping[str, Any]]) -> list[str]:
    output: list[str] = []
    for item in items:
        source = str(item.get("source") or "").strip()
        if source and source not in output:
            output.append(source)
    return output


def _scope_reason(prior: Mapping[str, Any], current: Mapping[str, Any]) -> str:
    before, after = str(prior.get("scope") or ""), str(current.get("scope") or "")
    return (f"合并范围不同（{scope_label(before)}、{scope_label(after)}），"
            "不可比，未计算增速")


def _compare(prior: Mapping[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
    prior_period = prior.get("period") or ""
    current_period = current.get("period") or ""
    verdict = financial_comparability(prior, current)
    if verdict.status == "not_comparable":
        reason = {
            "period": (f"期间不同（{prior_period}、{current_period}），"
                       "不可比，未计算增速"),
            "currency": (
                f"币种不同（{currency_label(str(prior.get('currency') or ''))}、"
                f"{currency_label(str(current.get('currency') or ''))}），"
                "缺少同一币种的换算依据，不可比，未计算增速"),
            "scope": _scope_reason(prior, current),
            "foreign_currency": "首期确定性计算仅覆盖人民币口径，外币数据未计算增速",
            "negative_prior": "上期为负值，增速方向易误读，不可比，未计算增速",
        }[verdict.reason_code]
        return {"status": "not_comparable", "reason": reason,
                "prior": _public_value(prior), "current": _public_value(current)}
    if verdict.status == "zero_denominator":
        return {"status": "zero_denominator",
                "reason": "上期值为零，分母为零，未计算增速",
                "prior": _public_value(prior), "current": _public_value(current)}
    prior_base = finite_decimal(prior.get("base")) or Decimal(0)
    current_base = finite_decimal(current.get("base")) or Decimal(0)
    magnitude = min(int(prior.get("magnitude") or 1), int(current.get("magnitude") or 1))
    unit = unit_label(str(current.get("currency") or "CNY"), magnitude)
    prior_display = _display_value(prior, magnitude)
    current_display = _display_value(current, magnitude)
    change = current_base - prior_base
    ratio = change / prior_base
    magnitude_decimal = Decimal(magnitude)
    current_operand = _formula_operand(current)
    prior_operand = _formula_operand(prior)
    formula = (f"({current_operand} − {prior_operand}) ÷ {prior_operand} = "
               f"{_format_percent(ratio)}")
    direction = "增长" if change > 0 else "下降" if change < 0 else "持平"
    comparison = {
        "status": "computed",
        "direction": direction,
        "change": _format_percent(abs(ratio)),
        "absolute_change": f"{_format_number(change / magnitude_decimal)}{unit}",
        "formula": formula,
        "prior": _public_value(prior),
        "current": _public_value(current),
        "prior_display": prior_display,
        "current_display": current_display,
    }
    if not prior.get("period") or not current.get("period"):
        comparison["period_unknown"] = True
    if prior.get("scope") != current.get("scope"):
        comparison["scope_note"] = "合并范围仅一侧标注，未确认口径一致"
    return comparison


def _formula_operand(item: Mapping[str, Any]) -> str:
    period = str(item.get("period") or "").strip()
    raw = str(item.get("raw") or "").strip()
    return f"{period} {raw}" if period else raw


def _select_pair(values: list[dict[str, Any]]) -> tuple[str, Any]:
    """Choose a comparable pair or explain why the values cannot form one."""
    if not values:
        return "missing", None
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in values:
        if item.get("period"):
            grouped.setdefault(str(item["period"]), []).append(item)
    if len(grouped) >= 2:
        ordered = sorted(grouped, key=lambda label: period_sort_key({
            "year": next(item["year"] for item in grouped[label]),
            "grain": next(item["grain"] for item in grouped[label]),
        }), reverse=True)
        current_period, prior_period = ordered[0], ordered[1]
        current_values, prior_values = grouped[current_period], grouped[prior_period]
        if len({str(item["base"]) for item in current_values}) > 1:
            return "conflict", {"period": current_period, "values": [dict(item) for item in current_values]}
        if len({str(item["base"]) for item in prior_values}) > 1:
            return "conflict", {"period": prior_period, "values": [dict(item) for item in prior_values]}
        return "pair", (prior_values[0], current_values[0])
    if len(grouped) == 1:
        period, period_values = next(iter(grouped.items()))
        if len({str(item["base"]) for item in period_values}) > 1:
            return "conflict", {"period": period, "values": [dict(item) for item in period_values]}
        return "single", period_values[0]
    # No explicit period anywhere. Without two declared periods the change
    # cannot be confirmed as a same-period comparison, so no growth is output.
    if len({str(item["base"]) for item in values}) >= 2:
        return "missing_period", {"values": [dict(item) for item in values]}
    return "single", values[0]


def analyze_financials(company: str, cards: Iterable[Any], *, full_name: str = "",
                       stock_code: str = "") -> dict[str, Any] | None:
    """Analyse revenue, net profit and operating cash flow from formal disclosures."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    scope = ResearchScope(company=company, full_name=str(full_name or ""),
                          stock_code=stock_code)
    scoped = scope_cards(cards, scope)
    formal: dict[str, list[dict[str, Any]]] = {key: [] for key in METRIC_PATTERNS}
    third_party: list[dict[str, Any]] = []
    for card in scoped:
        text = card_text(card)
        if not text:
            continue
        values = _extract_values(text, card)
        # A card period is only safe as a fallback when the card states one
        # amount for that metric; two undated amounts stay undated.
        for key in METRIC_PATTERNS:
            card_values = [item for item in values if item.get("metric") == key]
            for item in card_values:
                item["metric"] = key
                if not item.get("period") and len(card_values) == 1:
                    fallback = registered_period(card)
                    item["metric_period"] = fallback
                    item["period"] = fallback.label if fallback else ""
                    item["grain"] = fallback.grain if fallback else ""
                    if fallback:
                        item["year"] = fallback.year
            if card_values:
                target = formal[key] if card_values[0].get("source_class") == SOURCE_COMPANY else None
                if target is not None:
                    target.extend(card_values)
                else:
                    third_party.extend(card_values)
    metrics: list[dict[str, Any]] = []
    gaps: list[str] = []
    for key, label, _pattern in METRIC_DEFS:
        values = _dedupe(formal[key])
        kind, payload = _select_pair(values)
        if kind == "missing":
            metrics.append({"key": key, "label": label,
                            "comparison": {"status": "missing",
                                           "reason": "缺少可核验的财务数据，未计算同期变化"}})
            gaps.append(f"缺少可核验的{label}数据。")
            continue
        if kind == "single":
            item = payload
            metrics.append({"key": key, "label": label, "comparison": {
                "status": "single", "value": _public_value(item),
                "reason": "缺少可比上期数据，未计算同期变化"}})
            gaps.append(f"{label}缺少可比上期数据。")
            continue
        if kind == "conflict":
            metrics.append({"key": key, "label": label, "comparison": {
                "status": "conflict", "period": payload.get("period", ""),
                "values": [_public_value(item) for item in payload.get("values") or []],
                "citations": _citations(payload.get("values") or []),
                "reason": (f"同一期间（{payload.get('period')}）存在不同数值，未计算增速"
                           if payload.get("period") else "两期数值口径未对齐，未计算增速")}})
            gaps.append(f"{label}存在口径冲突或不可排序的数值，未输出增速。")
            continue
        if kind == "missing_period":
            rows = payload.get("values") or []
            metrics.append({"key": key, "label": label, "comparison": {
                "status": "missing_period",
                "values": [_public_value(item) for item in rows],
                "citations": _citations(rows),
                "reason": "可比两期的所属期未在原文标注，未计算同期变化"}})
            gaps.append(f"{label}可比两期的所属期未在原文标注，未计算同期变化。")
            continue
        prior, current = payload
        comparison = _compare(prior, current)
        citations = _citations([prior, current])
        comparison["citations"] = citations
        if comparison["status"] == "computed":
            if comparison.get("period_unknown"):
                gaps.append(f"{label}可比两期的所属期未在原文同时标注。")
            if comparison.get("scope_note"):
                gaps.append(f"{label}的合并范围仅一侧标注，未确认口径一致。")
            if not prior.get("scope") and not current.get("scope"):
                gaps.append(f"{label}的合并范围未在原文标注。")
        elif comparison["status"] == "not_comparable":
            gaps.append(f"{label}{comparison['reason']}。")
        elif comparison["status"] == "zero_denominator":
            gaps.append(f"{label}上期为零，未输出增速。")
        metrics.append({"key": key, "label": label, "comparison": comparison})
    if third_party:
        gaps.append("第三方线索中的财务数值未用于确定性计算。")
    citations = sorted({citation for metric in metrics
                        for citation in (metric["comparison"].get("citations") or [])}, key=citation_order)
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "section_title": _HEADING,
        "metrics": metrics,
        "third_party_leads": [_public_lead(item) for item in _dedupe_leads(third_party)[:4]],
        "gaps": list(dict.fromkeys(gaps))[:8],
        "citation_ids": citations,
    }


def metric_entry(analysis: Any, key: str) -> Mapping[str, Any] | None:
    """Return the first metric mapping with ``key`` from a financial analysis."""
    if not isinstance(analysis, Mapping):
        return None
    for metric in analysis.get("metrics") or []:
        if str(metric.get("key") or "") == key:
            return metric
    return None


def _dedupe(values: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output, seen = [], set()
    for item in values:
        key = (item.get("period"), str(item.get("base")), item.get("currency"),
               item.get("scope"), item.get("citation_id"), item.get("raw"))
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def _dedupe_leads(values: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output, seen = [], set()
    for item in values:
        key = (str(item.get("base")), item.get("period"), item.get("citation_id"))
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def _public_lead(item: Mapping[str, Any]) -> dict[str, Any]:
    value = _public_value(item)
    value["metric"] = item.get("metric", "")
    return value


def _metric_line(label: str, comparison: Mapping[str, Any]) -> str:
    status = comparison.get("status")
    citations = list(comparison.get("citations") or [])
    if status == "missing":
        return f"- {label}：缺少可核验的财务数据，未计算同期变化。"
    if status == "missing_period":
        return f"- {label}：可比两期的所属期未在原文标注，未计算同期变化。"
    if status == "single":
        value = comparison.get("value") or {}
        tail = _tail([value])
        period = value.get("period") or "所属期未标注"
        return f"- {label}：{period} {value.get('raw', '')}；缺少可比上期数据，未计算同期变化。{tail}"
    if status == "conflict":
        period = comparison.get("period") or "所属期未标注"
        values = comparison.get("values") or []
        shown = "；".join(f"{item.get('raw', '')}" for item in values[:2])
        tail = _tail(values, comparison.get("citations") or [])
        return f"- {label}：{period} {shown}；存在不同数值，未计算增速。{tail}"
    prior, current = comparison.get("prior") or {}, comparison.get("current") or {}
    prior_period = prior.get("period") or "所属期未标注"
    current_period = current.get("period") or "所属期未标注"
    prior_display = comparison.get("prior_display") or prior.get("raw", "")
    current_display = comparison.get("current_display") or current.get("raw", "")
    tail = _tail([prior, current], citations)
    if status == "computed":
        # The formula line keeps no year token: it repeats normalised operands
        # whose source years differ, and a repeated amount must not be rebound
        # to the wrong period by the numeric verifier.
        head = (f"- {label}：{prior_period} {prior_display} → {current_period} "
                f"{current_display}。{tail}")
        change_label = "复算变化" if comparison.get("period_unknown") else "同期变化"
        refs = "".join(f"[{citation}]" for citation in citations)
        detail = (f"  公式：{comparison.get('formula')}；{change_label}："
                  f"{comparison.get('direction')} {comparison.get('change')}。"
                  + (f" {refs}" if refs else ""))
        return head + "\n" + detail
    if status == "zero_denominator":
        return (f"- {label}：{prior_period} {prior_display} → {current_period} {current_display}；"
                f"{comparison.get('reason')}。{tail}")
    return (f"- {label}：{prior_period} {prior_display}；{current_period} {current_display}；"
            f"{comparison.get('reason')}。{tail}")


def _tail(items: Iterable[Mapping[str, Any]], citations: Iterable[str] = ()) -> str:
    refs = list(citations) or _citations(items)
    sources = _sources(items)
    text = ""
    if refs:
        text += " " + "".join(f"[{ref}]" for ref in refs)
    if sources:
        text += "（来源：" + "、".join(sources) + "）"
    return text


def render_financial_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible section; every number carries value, unit and citation."""
    if not isinstance(analysis, Mapping):
        return ""
    lines = [_HEADING, ""]
    lines.append("本节只使用分析时点前已公开的公司正式披露，保留原值、单位、公式与引用；"
                 "不可比或分母为零时不输出增速。")
    lines.append("")
    for metric in analysis.get("metrics") or []:
        lines.append(_metric_line(str(metric.get("label") or ""), metric.get("comparison") or {}))
    leads = list(analysis.get("third_party_leads") or [])
    for lead in leads[:3]:
        period = lead.get("period") or "所属期未标注"
        source = lead.get("source") or "第三方资料"
        label = METRIC_LABELS.get(str(lead.get("metric") or ""), "")
        citation = str(lead.get("citation_id") or "").strip()
        tail = f" [{citation}]" if citation else ""
        tail += f"（来源：{source}）"
        lines.append(f"- 第三方线索：{source}提及{period} {label} {lead.get('raw', '')}"
                     f"（未经公司正式披露确认，未用于确定性计算）{tail}。")
    gaps = list(analysis.get("gaps") or [])
    for gap in gaps[:4]:
        lines.append(f"- 资料缺口：{gap}")
    return "\n".join(lines).strip()


def strip_financial_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored growth claims that the deterministic analysis cannot reproduce."""
    if not isinstance(analysis, Mapping):
        return answer, 0
    allowed: dict[str, set[str]] = {}
    for metric in analysis.get("metrics") or []:
        comparison = metric.get("comparison") or {}
        if comparison.get("status") == "computed" and comparison.get("change"):
            allowed.setdefault(str(metric.get("key")), set()).add(str(comparison["change"]))
    value = str(answer or "")
    if not value.strip():
        return value, 0
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if _financial_growth_claim(piece):
                if not _claim_allowed(piece, allowed):
                    removed += 1
                    continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed


def _financial_growth_claim(piece: str) -> bool:
    if not GROWTH_CLAIM.search(piece) or not PERCENT.search(piece):
        return False
    return any(pattern.search(piece) for pattern in METRIC_PATTERNS.values())


def _claim_allowed(piece: str, allowed: Mapping[str, set[str]]) -> bool:
    ratios = {re.sub(r"\s+", "", match.group(0)).replace("％", "%") for match in PERCENT.finditer(piece)}
    for key, pattern in METRIC_PATTERNS.items():
        if not pattern.search(piece):
            continue
        expected = allowed.get(key)
        if not expected:
            return False
        if not ratios or any(ratio not in expected for ratio in ratios):
            return False
    return True
