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
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from aika.evidence_card import (
    SOURCE_COMPANY,
    ResearchScope,
    card_field,
    card_text,
    citation,
    citation_order,
    scope_cards,
    source_class,
    source_text,
)

SECTION_TITLE = "## 财务与确定性计算"

CURRENCY_LABELS = {"CNY": "人民币", "USD": "美元", "HKD": "港元"}
CURRENCY_PREFIX = (("美元", "USD"), ("港元", "HKD"), ("人民币", "CNY"))
MAGNITUDE_LABELS = {1: "", 10_000: "万", 100_000_000: "亿"}

AMOUNT = re.compile(
    r"(?P<loss>亏损)?\s*(?P<sign>[-−])?\s*"
    r"(?P<value>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>亿美元|万美元|美元|亿港元|万港元|港元|亿元|万元|元)"
)
PERIOD = re.compile(
    r"(?P<year>(?:19|20)\d{2})\s*(?:年\s*"
    r"(?P<grain>前三季度|半年度|上半年|中期|第[一二三四]季度|[一二三四]季度|度)"
    r"|(?P<quarter>Q[1-4]))?"
)
GRAIN_RANK = {"quarter_1": 1, "quarter_2": 2, "quarter_3": 3, "quarter_4": 4,
              "half": 2, "nine_months": 3, "annual": 4}
SCOPE_TOKEN = re.compile(r"母公司(?:报表|口径|数)?|合并(?:报表|范围|口径|数)?")
SCOPE_LABELS = {"consolidated": "合并口径", "parent": "母公司口径", "": "未标注"}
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


def _card_period(card: Any) -> str:
    """Registered period label, only when it is a plain fiscal year."""
    period = card_field(card, "period").strip()
    match = re.fullmatch(r"((?:19|20)\d{2})(?:年度?)?", period)
    return f"{match[1]}年度" if match else ""


def _period_from_text(prefix: str) -> dict[str, Any] | None:
    found = None
    for match in PERIOD.finditer(prefix):
        if not match.group("year"):
            continue
        if not re.search(r"年|Q[1-4]", match.group(0)):
            continue
        found = match
    if found is None:
        return None
    year = int(found.group("year"))
    quarter = found.group("quarter")
    grain_token = found.group("grain") or ""
    if quarter:
        number = int(quarter[1])
        grain = f"quarter_{number}"
        label = f"{year}年第{'一二三四'[number - 1]}季度"
    elif grain_token in {"上半年", "半年度", "中期"}:
        grain, label = "half", f"{year}年上半年"
    elif grain_token == "前三季度":
        grain, label = "nine_months", f"{year}年前三季度"
    elif grain_token in {"第一季度", "一季度"}:
        grain, label = "quarter_1", f"{year}年第一季度"
    elif grain_token in {"第二季度", "二季度"}:
        grain, label = "quarter_2", f"{year}年第二季度"
    elif grain_token in {"第三季度", "三季度"}:
        grain, label = "quarter_3", f"{year}年第三季度"
    elif grain_token in {"第四季度", "四季度"}:
        grain, label = "quarter_4", f"{year}年第四季度"
    else:
        grain, label = "annual", f"{year}年度"
    return {"year": year, "grain": grain, "label": label}


def _unit_parts(unit: str) -> tuple[str, int]:
    currency = "CNY"
    for prefix, code in CURRENCY_PREFIX:
        if prefix in unit:
            currency = code
            break
    if unit.startswith("亿") or f"亿{currency}" in unit or "亿" in unit:
        magnitude = 100_000_000
    elif unit.startswith("万") or "万" in unit:
        magnitude = 10_000
    else:
        magnitude = 1
    return currency, magnitude


def _unit_label(currency: str, magnitude: int) -> str:
    suffix = {"CNY": "元", "USD": "美元", "HKD": "港元"}[currency]
    return f"{MAGNITUDE_LABELS[magnitude]}{suffix}" if MAGNITUDE_LABELS[magnitude] else suffix


def _scope_near(text: str, start: int, end: int) -> str:
    window = text[max(0, start - 24):min(len(text), end + 16)]
    match = SCOPE_TOKEN.search(window)
    if not match:
        return ""
    return "parent" if match.group(0).startswith("母公司") else "consolidated"


def _value_from_match(match: re.Match[str], *, text: str, card: Any, period: dict | None,
                      start: int, end: int, card_source_class: str) -> dict[str, Any]:
    currency, magnitude = _unit_parts(match.group("unit"))
    number = Decimal(match.group("value").replace(",", ""))
    if match.group("sign") or match.group("loss"):
        number = -number
    return {
        "metric_period": period,
        "period": period["label"] if period else "",
        "year": period["year"] if period else 0,
        "grain": period["grain"] if period else "",
        "raw": re.sub(r"\s+", "", match.group(0)).lstrip("为是达约：:"),
        "value": str(number),
        "unit": match.group("unit"),
        "currency": currency,
        "magnitude": magnitude,
        "base": number * magnitude,
        "scope": _scope_near(text, start, end),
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
            amounts = list(AMOUNT.finditer(window))
            if not amounts:
                continue
            period = _period_from_text(prefix)
            range_gap = window[amounts[0].end():amounts[1].start()] if len(amounts) == 2 else ""
            if (len(amounts) == 2 and RANGE_CONNECTOR.search(range_gap)
                    and not PERIOD.search(range_gap)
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
                local_period = (_period_from_text(sentence[:end + match.start()])
                                or _period_from_text(window[match.end():match.end() + 12])
                                or period)
                item = _value_from_match(
                    match, text=sentence, card=card, period=local_period,
                    start=end + match.start(), end=end + match.end(),
                    card_source_class=card_source_class)
                item["metric"] = key
                output.append(item)
    return output


def _finite_decimal(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _format_number(value: Decimal) -> str:
    quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{quantized:,.2f}".rstrip("0").rstrip(".")
    return text if text not in {"", "-"} else "0"


def _format_percent(value: Decimal) -> str:
    quantized = (value * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    text = f"{quantized:.2f}".rstrip("0").rstrip(".")
    return f"{text}%"


def _display_value(item: Mapping[str, Any], magnitude: int) -> str:
    base = _finite_decimal(item.get("base")) or Decimal(0)
    raw = str(item.get("raw") or "")
    if int(item.get("magnitude") or 1) == magnitude:
        return raw
    unit = _unit_label(str(item.get("currency") or "CNY"), magnitude)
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
    return f"合并范围不同（{SCOPE_LABELS.get(before, before)}、{SCOPE_LABELS.get(after, after)}），不可比，未计算增速"


def _compare(prior: Mapping[str, Any], current: Mapping[str, Any]) -> dict[str, Any]:
    prior_period = prior.get("period") or ""
    current_period = current.get("period") or ""
    if prior.get("grain") and current.get("grain") and prior.get("grain") != current.get("grain"):
        return {"status": "not_comparable",
                "reason": f"期间不同（{prior_period}、{current_period}），不可比，未计算增速",
                "prior": _public_value(prior), "current": _public_value(current)}
    if prior.get("currency") != current.get("currency"):
        return {"status": "not_comparable",
                "reason": (f"币种不同（{CURRENCY_LABELS.get(prior.get('currency'), prior.get('currency'))}、"
                           f"{CURRENCY_LABELS.get(current.get('currency'), current.get('currency'))}），"
                           "缺少同一币种的换算依据，不可比，未计算增速"),
                "prior": _public_value(prior), "current": _public_value(current)}
    if prior.get("scope") and current.get("scope") and prior.get("scope") != current.get("scope"):
        return {"status": "not_comparable", "reason": _scope_reason(prior, current),
                "prior": _public_value(prior), "current": _public_value(current)}
    if prior.get("currency") != "CNY":
        return {"status": "not_comparable",
                "reason": "首期确定性计算仅覆盖人民币口径，外币数据未计算增速",
                "prior": _public_value(prior), "current": _public_value(current)}
    prior_base = _finite_decimal(prior.get("base")) or Decimal(0)
    current_base = _finite_decimal(current.get("base")) or Decimal(0)
    magnitude = min(int(prior.get("magnitude") or 1), int(current.get("magnitude") or 1))
    unit = _unit_label(str(current.get("currency") or "CNY"), magnitude)
    prior_display = _display_value(prior, magnitude)
    current_display = _display_value(current, magnitude)
    if prior_base == 0:
        return {"status": "zero_denominator",
                "reason": "上期值为零，分母为零，未计算增速",
                "prior": _public_value(prior), "current": _public_value(current)}
    if prior_base < 0:
        return {"status": "not_comparable",
                "reason": "上期为负值，增速方向易误读，不可比，未计算增速",
                "prior": _public_value(prior), "current": _public_value(current)}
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
        ordered = sorted(grouped, key=lambda label: (
            next(item["year"] for item in grouped[label]),
            GRAIN_RANK.get(next(item["grain"] for item in grouped[label]), 0)), reverse=True)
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
                    item["period"] = _card_period(card)
                    item["grain"] = "annual" if item["period"] else ""
                    if item["period"]:
                        item["year"] = int(item["period"][:4])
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
        "section_title": SECTION_TITLE,
        "metrics": metrics,
        "third_party_leads": [_public_lead(item) for item in _dedupe_leads(third_party)[:4]],
        "gaps": list(dict.fromkeys(gaps))[:8],
        "citation_ids": citations,
    }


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
    lines = [SECTION_TITLE, ""]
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


def append_financial_section(answer: str, analysis: Mapping[str, Any] | None) -> str:
    section = render_financial_section(analysis)
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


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
