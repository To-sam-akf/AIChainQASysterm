"""Deterministic industry prosperity analysis for a single stock.

The analysis only reads already selected, analysis-time eligible evidence cards.
An industry indicator is accepted only when the evidence names an official
statistical publisher, a statistical caliber and a period; a value without those
attributes is kept as an unattributed fact or a third-party lead and never used
to state a direction. Direction comes only from the same indicator published by
the same institution under the same caliber, so a single period or a caliber
change keeps the usable facts but reports a trend gap instead of a trend. No
cross-indicator prosperity score is produced.

Card accessors, source classification, company scoping and period parsing are
reused from the business/AI association and financial analyses instead of being
re-implemented.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from aika.ai_business import (_card_text, _citation, _citation_order, _names,
                              _source_text, classify_source)
from aika.financial_analysis import _period_from_text

SECTION_TITLE = "## 行业景气"

PUBLISHER_OFFICIAL = "official"
PUBLISHER_THIRD_PARTY = "third_party"
PUBLISHER_MISSING = ""

OFFICIAL_INSTITUTIONS = (
    "国家统计局", "统计局", "工业和信息化部", "工信部", "海关总署", "国家能源局",
    "国家发展和改革委员会", "国家发展改革委", "国家发改委", "中国信息通信研究院",
    "中国信通院", "中国半导体行业协会", "中国电子元件行业协会",
    "中国光学光电子行业协会", "中国电子材料行业协会", "中国通信标准化协会",
    "中国物流与采购联合会", "国家工业信息安全发展研究中心",
    "中国电子信息产业发展研究院", "中国汽车工业协会", "中国机械工业联合会",
)
PUBLISHER_PATTERNS = (
    re.compile(r"(?:据|根据|援引)\s*(?P<pub>[^，。；;：:《（(“”]{2,24})"
               r"\s*(?:发布|公布|披露|统计|测算|数据|显示|报告)"),
    re.compile(r"(?P<pub>[^，。；;：:《（(“”]{2,24})\s*(?:数据|统计)\s*(?:显示|表明|发布)"),
    re.compile(r"(?:发布机构|发布单位|数据来源|资料来源)\s*[:：]\s*(?P<pub>[^，。；;]{2,24})"),
)
REGION_TERMS = (
    ("中国大陆", "中国大陆"), ("中国内地", "中国大陆"), ("我国", "中国大陆"),
    ("国内", "中国大陆"), ("全国", "中国大陆"), ("全球", "全球"), ("海外", "海外"),
    ("亚太", "亚太"), ("北美", "北美"), ("欧洲", "欧洲"), ("日本", "日本"),
)
CALIBER_TERMS = (
    "规模以上工业", "规模以上", "限额以上", "全社会", "重点企业", "样本企业",
    "上市公司口径", "按可比口径", "可比口径", "不变价", "现价", "海关口径",
)
EXPLICIT_CALIBER = re.compile(
    r"(?:统计口径|统计范围|口径)\s*(?:为|是|：|:)\s*(?P<value>[^，。；;]{2,24})")
MONTH_PERIOD = re.compile(r"(?P<year>(?:19|20)\d{2})\s*年\s*(?P<month>1[0-2]|0?[1-9])\s*月")
AMOUNT = re.compile(
    r"(?<![\d.])(?P<value>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>亿美元|万美元|美元|亿港元|万港元|港元|亿元|万元|元|"
    r"亿台|亿只|万台|万套|万只|万片|万个|万吨|GW|GWh|MW|kW|"
    r"个百分点|％|%|点|台|套|只|片|吨)")
SENTENCE_END = re.compile(r"[。；;！？\n]")
CLAUSE_END = re.compile(r"(?<!\d)[，,]")
INDICATOR_DEFS: tuple[tuple[str, str, re.Pattern[str], tuple[str, ...]], ...] = (
    ("shipment", "出货量", re.compile(r"出货量|发货量|交付量|装机量"), ("count",)),
    ("output", "产量", re.compile(r"产量"), ("count",)),
    ("sales", "销量", re.compile(r"销量"), ("count",)),
    ("output_value", "产值", re.compile(r"产值"), ("money",)),
    ("market_size", "市场规模", re.compile(r"市场规模|市场空间|市场容量"), ("money",)),
    ("capex", "资本开支", re.compile(r"资本开支|资本支出|投资规模|投资额"), ("money",)),
    ("order", "订单", re.compile(r"订单量|订单金额|新签订单|在手订单"), ("count", "money")),
    ("price", "均价", re.compile(r"均价|单价"), ("money",)),
    ("utilization", "产能利用率", re.compile(r"产能利用率|开工率"), ("percent",)),
    ("prosperity_index", "景气指数", re.compile(r"景气指数|企业景气指数|行业景气指数"), ("index",)),
    ("pmi", "PMI", re.compile(r"(?<![A-Za-z])PMI(?![A-Za-z])|采购经理指数"), ("index",)),
    ("penetration", "渗透率", re.compile(r"渗透率"), ("percent",)),
    ("trade", "进出口额", re.compile(r"进出口额|出口额|进口额"), ("money",)),
)
PERCENT_UNITS = {"%", "％", "个百分点"}
INDEX_UNITS = {"点"}
MONEY_UNITS = {"元", "万元", "亿元", "美元", "万美元", "亿美元", "港元", "万港元", "亿港元"}
GRAIN_RANK = {"annual": 12, "nine_months": 9, "half": 6,
              "quarter_1": 3, "quarter_2": 6, "quarter_3": 9, "quarter_4": 12}
GRAIN_RANK.update({f"month_{month}": month for month in range(1, 13)})
GRAIN_KIND = {"quarter_1": "quarter", "quarter_2": "quarter", "quarter_3": "quarter",
              "quarter_4": "quarter"}
METHOD_NOTE = ("不生成跨指标景气总分：不同指标口径不同，不能相加或加权；方向只来自同一指标、"
               "同一发布机构、同一统计口径的可比观察值，单期或口径不同的数据只保留事实并说明趋势缺口。")
PROSPERITY_SCORE = re.compile(
    r"(?:景气(?:指数|总分|评分|得分)|综合景气(?:指数|评分|总分))"
    r"[^。；;！？\n]{0,12}?\d"
    r"|景气度[^。；;！？\n]{0,8}?\d+(?:\.\d+)?\s*(?:分|点)")


def _segments(text: str, pattern: re.Pattern[str], offset: int = 0) -> list[tuple[int, int]]:
    spans, start = [], 0
    for match in pattern.finditer(text):
        if match.start() > start:
            spans.append((offset + start, offset + match.start()))
        start = match.end()
    if start < len(text):
        spans.append((offset + start, offset + len(text)))
    return [(begin, end) for begin, end in spans if text[begin - offset:end - offset].strip()]


def _unit_family(unit: str) -> str:
    if unit in PERCENT_UNITS:
        return "percent"
    if unit in MONEY_UNITS:
        return "money"
    if unit in INDEX_UNITS:
        return "index"
    return "count"


def _currency(unit: str) -> str:
    if unit.endswith("美元"):
        return "USD"
    if unit.endswith("港元"):
        return "HKD"
    if unit in {"元", "万元", "亿元"}:
        return "CNY"
    return ""


def _grain_kind(grain: str) -> str:
    return GRAIN_KIND.get(grain) or ("month" if grain.startswith("month_") else grain)


def _period(text: str) -> dict[str, Any] | None:
    months = list(MONTH_PERIOD.finditer(text))
    if months:
        match = months[-1]
        year, month = int(match["year"]), int(match["month"])
        return {"year": year, "grain": f"month_{month}", "label": f"{year}年{month}月"}
    return _period_from_text(text)


def _period_rank(period_key: Mapping[str, Any]) -> tuple[int, int]:
    return (int(period_key.get("year") or 0), GRAIN_RANK.get(str(period_key.get("grain") or ""), 0))


def _clean_publisher(value: str) -> str:
    text = re.sub(r"\s+", "", value or "")
    text = re.sub(r"^(?:据|根据|援引)", "", text)
    text = re.sub(r"(?:19|20)\d{2}年|\d{1,2}月|\d{1,2}日", "", text)
    text = re.sub(r"《[^》]*》|（[^）]*）|\([^)]*\)", "", text)
    text = re.sub(r"(?:发布|公布|披露|统计|测算|数据|显示|报告)$", "", text)
    text = text.strip("的：:，,、 ")
    if len(text) < 2 or re.search(r"\d", text):
        return ""
    return text


def _publisher(context: str) -> tuple[str, str]:
    for pattern in PUBLISHER_PATTERNS:
        for match in pattern.finditer(context):
            publisher = _clean_publisher(match["pub"])
            if not publisher:
                continue
            official = any(name in publisher for name in OFFICIAL_INSTITUTIONS)
            return publisher, PUBLISHER_OFFICIAL if official else PUBLISHER_THIRD_PARTY
    return "", PUBLISHER_MISSING


def _region(context: str) -> str:
    found = [(context.find(term), label) for term, label in REGION_TERMS if term in context]
    return min(found)[1] if found else ""


def _caliber_definition(context: str) -> str:
    explicit = EXPLICIT_CALIBER.search(context)
    if explicit:
        value = re.sub(r"\s+", "", explicit["value"]).strip("的：:，,、 ")
        if value and not re.search(r"\d", value):
            return value
    found = [(context.find(term), term) for term in CALIBER_TERMS if term in context]
    positions: dict[int, str] = {}
    for position, term in found:
        if position not in positions or len(term) > len(positions[position]):
            positions[position] = term
    return "、".join(dict.fromkeys(positions[position] for position in sorted(positions)))


def _caliber_text(caliber: Mapping[str, Any]) -> str:
    parts = [str(caliber.get("region") or ""), str(caliber.get("definition") or "")]
    return "、".join(part for part in parts if part) or "未标注"


def _company_names(company: str, full_name: str, aliases: Iterable[str]) -> list[str]:
    try:
        names = _names(company, full_name, aliases)
    except Exception:
        names = [company, full_name, *aliases]
    return [name for name in (str(value or "").strip() for value in names) if name]


def _is_company_metric(clause: str, names: Iterable[str]) -> bool:
    if "本公司" in clause:
        return True
    if any(name and name in clause for name in names):
        return True
    return bool(re.search(r"(?:^|[，,。；;：:])\s*公司", clause))


def _indicator_matches(clause: str) -> list[tuple[int, int, str, str, tuple[str, ...]]]:
    output: list[tuple[int, int, str, str, tuple[str, ...]]] = []
    for key, label, pattern, families in INDICATOR_DEFS:
        for match in pattern.finditer(clause):
            output.append((match.start(), match.end(), key, label, families))
    output.sort(key=lambda row: (row[0], -(row[1] - row[0])))
    # Keep one interpretation per position: the longest indicator term.
    deduped: list[tuple[int, int, str, str, tuple[str, ...]]] = []
    for row in output:
        if deduped and row[0] < deduped[-1][1]:
            continue
        deduped.append(row)
    return deduped


def _subject_token(clause: str, start: int, tokens: Iterable[str]) -> str:
    found = [(clause.rfind(token, 0, start), token) for token in tokens
             if token and clause.rfind(token, 0, start) >= 0]
    return max(found)[1] if found else ""


def _public_observation(observation: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "period": observation.get("period", ""),
        "value": observation.get("raw", ""),
        "unit": observation.get("unit", ""),
        "currency": observation.get("currency", ""),
        "source_class": observation.get("source_class", ""),
        "citation_id": observation.get("citation_id", ""),
        "source": observation.get("source", ""),
    }


def _observation_citations(observations: Iterable[Mapping[str, Any]]) -> list[str]:
    return sorted({str(item.get("citation_id") or "") for item in observations
                   if item.get("citation_id")}, key=_citation_order)


def _observation_sources(observations: Iterable[Mapping[str, Any]]) -> list[str]:
    output: list[str] = []
    for item in observations:
        source = str(item.get("source") or "").strip()
        if source and source not in output:
            output.append(source)
    return output


def _compare(observations: list[dict[str, Any]]) -> dict[str, Any]:
    """Compare one indicator's observations without manufacturing a trend."""
    periods: dict[str, list[dict[str, Any]]] = {}
    for item in observations:
        periods.setdefault(str(item["period"]), []).append(item)
    ordered = sorted(periods, key=lambda label: _period_rank(periods[label][0]["period_key"]),
                     reverse=True)
    if len(ordered) == 1:
        rows = periods[ordered[0]]
        values = {str(item["raw"]) for item in rows}
        if len(values) > 1:
            return {"status": "conflict", "period": ordered[0],
                    "values": [_public_observation(item) for item in rows],
                    "citations": _observation_citations(rows),
                    "reason": f"同一期间（{ordered[0]}）存在不同数值，未给出方向"}
        return {"status": "single", "value": _public_observation(rows[0]),
                "citations": _observation_citations(rows),
                "reason": "只有单期取值，单期数据不能推出趋势"}
    current, prior = periods[ordered[0]][0], periods[ordered[1]][0]
    pair = {"prior": _public_observation(prior), "current": _public_observation(current),
            "citations": _observation_citations([prior, current])}
    if str(current["publisher"]) != str(prior["publisher"]):
        return {**pair, "status": "not_comparable",
                "reason": (f"发布机构不同（{prior['publisher']}、{current['publisher']}），"
                           "不可直接比较，未给出方向")}
    if str(current["unit"]) != str(prior["unit"]):
        return {**pair, "status": "not_comparable",
                "reason": (f"统计单位不同（{prior['unit']}、{current['unit']}），"
                           "缺少换算依据，未给出方向")}
    if str(current["currency"]) != str(prior["currency"]):
        return {**pair, "status": "not_comparable",
                "reason": (f"币种不同（{prior['currency']}、{current['currency']}），"
                           "缺少同一币种换算依据，未给出方向")}
    if _grain_kind(str(current["period_key"]["grain"])) != _grain_kind(
            str(prior["period_key"]["grain"])):
        return {**pair, "status": "not_comparable",
                "reason": (f"期间口径不同（{prior['period']}、{current['period']}），"
                           "不可直接比较，未给出方向")}
    prior_caliber, current_caliber = dict(prior["caliber"]), dict(current["caliber"])
    if prior_caliber != current_caliber:
        return {**pair, "status": "not_comparable",
                "reason": (f"统计口径不同（{_caliber_text(prior_caliber)}、"
                           f"{_caliber_text(current_caliber)}），不可直接比较，未给出方向")}
    if not _caliber_text(current_caliber).strip() or _caliber_text(current_caliber) == "未标注":
        return {**pair, "status": "not_comparable",
                "reason": "统计口径未标注，不能确认两期同口径，未给出方向"}
    prior_value, current_value = _decimal(prior["value"]), _decimal(current["value"])
    if prior_value is None or current_value is None:
        return {**pair, "status": "not_comparable", "reason": "取值无法解析，未给出方向"}
    if current_value > prior_value:
        direction, label = "up", "上升"
    elif current_value < prior_value:
        direction, label = "down", "下降"
    else:
        direction, label = "flat", "持平"
    return {**pair, "status": "direction", "direction": direction,
            "direction_label": label,
            "reason": "同指标、同发布机构、同统计口径的可比观察值"}


def _decimal(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def _dedupe(observations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    output, seen = [], set()
    for item in observations:
        key = (item.get("name"), item.get("period"), item.get("raw"), item.get("unit"),
               item.get("publisher"), tuple(sorted((str(k), str(v)) for k, v in
                                                   (item.get("caliber") or {}).items())),
               item.get("citation_id"))
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def _observations(text: str, card: Any, *, tokens: list[str],
                  company_names: list[str]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    citation = _citation(card)
    source = _source_text(card)
    source_class = classify_source(card)
    for sentence_start, sentence_end in _segments(text, SENTENCE_END):
        sentence = text[sentence_start:sentence_end]
        for clause_start, clause_end in _segments(sentence, CLAUSE_END, offset=sentence_start):
            clause = text[clause_start:clause_end]
            matches = _indicator_matches(clause)
            if not matches:
                continue
            if _is_company_metric(clause, company_names):
                continue
            context = text[sentence_start:clause_end]
            for index, (start, end, key, label, families) in enumerate(matches):
                boundary = (matches[index + 1][0] + clause_start
                            if index + 1 < len(matches) else clause_end)
                tail = text[end + clause_start:boundary]
                amount = AMOUNT.search(tail)
                if amount is None:
                    continue
                unit = amount["unit"]
                if _unit_family(unit) not in families:
                    continue
                token = _subject_token(clause, start, tokens)
                if not token:
                    continue
                value_start = end + clause_start + amount.start()
                period = _period(text[sentence_start:value_start]) or _period(context)
                if period is None:
                    period = {"year": 0, "grain": "", "label": ""}
                publisher, publisher_class = _publisher(context)
                region = _region(context)
                definition = _caliber_definition(context)
                number = _decimal(amount["value"])
                if number is None:
                    continue
                output.append({
                    "key": key, "name": f"{token}{label}", "label": label,
                    "subject": token,
                    "period": period["label"], "period_key": period,
                    "raw": re.sub(r"\s+", "", amount.group(0)),
                    "value": str(number), "unit": unit, "currency": _currency(unit),
                    "publisher": publisher, "publisher_class": publisher_class,
                    "caliber": {"region": region, "definition": definition},
                    "citation_id": citation, "source": source,
                    "source_class": source_class,
                })
    return _dedupe(output)


def _group(observations: Iterable[dict[str, Any]]) -> list[tuple[str, list[dict[str, Any]]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in observations:
        grouped.setdefault(str(item["name"]), []).append(item)
    return list(grouped.items())


def _applicability(observation: Mapping[str, Any], segment: str) -> str:
    subject = str(observation.get("subject") or "")
    return f"指标主题“{subject}”与公司所处细分行业“{segment}”一致，用于观察该环节的行业景气。"


def analyze_industry(company: str, cards: Iterable[Any], *, full_name: str = "",
                     stock_code: str = "", segment: str = "",
                     aliases: Iterable[str] = ()) -> dict[str, Any] | None:
    """Analyse industry prosperity indicators from selected eligible evidence."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    segment_value, segment_source = _resolve_segment(company, segment)
    tokens = [part.strip() for part in re.split(r"[/、,，]", segment_value) if part.strip()]
    company_names = _company_names(company, full_name, aliases)
    observations: list[dict[str, Any]] = []
    if tokens:
        for card in cards:
            text = _card_text(card)
            if not text:
                continue
            observations.extend(_observations(text, card, tokens=tokens,
                                              company_names=company_names))
    indicators: list[dict[str, Any]] = []
    leads: list[dict[str, Any]] = []
    unattributed: list[dict[str, Any]] = []
    gaps: list[str] = []
    if not segment_value:
        gaps.append("公司目录未提供所处细分行业，无法筛选适用的行业景气指标。")
    missing_groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for name, rows in _group(observations):
        verified: list[dict[str, Any]] = []
        other: list[dict[str, Any]] = []
        for row in rows:
            if not row["period"]:
                missing_groups.setdefault((name, "统计期间"), []).append(row)
            elif row["publisher_class"] == PUBLISHER_OFFICIAL:
                verified.append(row)
            elif row["publisher_class"] == PUBLISHER_THIRD_PARTY:
                other.append(row)
            else:
                missing_groups.setdefault((name, "发布机构"), []).append(row)
        if not verified:
            if other:
                leads.append({"name": name, "observations": other,
                              "reason": "第三方线索，未经机构统计确认"})
            continue
        comparison = _compare(verified)
        indicator = {
            "key": verified[0]["key"], "name": name,
            "applicability": _applicability(verified[0], segment_value),
            "publisher": verified[0]["publisher"],
            "publisher_class": PUBLISHER_OFFICIAL,
            "caliber": dict(verified[0]["caliber"]),
            "caliber_text": _caliber_text(verified[0]["caliber"]),
            "observations": [{**_public_observation(row),
                              "period_key": row["period_key"]} for row in verified],
            "comparison": comparison,
            "citation_ids": _observation_citations(verified),
        }
        indicators.append(indicator)
        gaps.extend(_comparison_gaps(indicator))
        if other:
            leads.append({"name": name, "observations": other,
                          "reason": "存在同名第三方指标线索，未经机构统计确认"})
    for (name, reason), rows in missing_groups.items():
        unattributed.append({"name": name, "observations": rows, "missing": [reason]})
    if not indicators and not leads and not unattributed:
        gaps.append("缺少可核验的行业景气指标：需要有发布机构、统计口径与期间的机构统计。")
    elif not indicators:
        gaps.append("缺少可核验的机构统计指标，只有线索或未标注发布机构的数据，未给出方向。")
    if leads:
        gaps.append("存在第三方行业指标线索，未经机构统计确认，不用于方向判断。")
    if unattributed:
        gaps.append("部分行业指标缺少发布机构或统计期间，仅保留事实，"
                    "未纳入可核验指标与方向判断。")
    citation_ids = sorted({str(row.get("citation_id") or "") for row in observations
                           if row.get("citation_id")}, key=_citation_order)
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "segment": segment_value,
        "segment_source": segment_source,
        "section_title": SECTION_TITLE,
        "indicators": indicators,
        "third_party_leads": leads,
        "unattributed": unattributed,
        "gaps": list(dict.fromkeys(gaps))[:8],
        "composite_score": None,
        "method_note": METHOD_NOTE,
        "citation_ids": citation_ids,
    }


def _resolve_segment(company: str, segment: str) -> tuple[str, str]:
    value = str(segment or "").strip()
    if value:
        return value, "provided"
    try:
        from aika.domain_lexicon import company_segment
        value = str(company_segment(company) or "").strip()
    except Exception:
        value = ""
    return value, ("company_catalog" if value else "")


def _comparison_gaps(indicator: Mapping[str, Any]) -> list[str]:
    name = str(indicator.get("name") or "")
    comparison = indicator.get("comparison") or {}
    status = str(comparison.get("status") or "")
    gaps: list[str] = []
    if str(indicator.get("caliber_text") or "") == "未标注":
        gaps.append(f"{name}缺少统计口径标注，未确认口径一致。")
    if status == "single":
        period = (comparison.get("value") or {}).get("period") or "单期"
        gaps.append(f"{name}只有{period}单期取值，单期数据不能推出趋势。")
    elif status == "not_comparable":
        gaps.append(f"{name}{comparison.get('reason')}。")
    elif status == "conflict":
        gaps.append(f"{name}{comparison.get('reason')}。")
    return gaps


def _observation_line(observations: Iterable[Mapping[str, Any]]) -> str:
    parts, citations = [], []
    for item in observations:
        part = f"{item.get('period')} {item.get('raw') or item.get('value')}".strip()
        citation = str(item.get("citation_id") or "").strip()
        if citation:
            part += f" [{citation}]"
            if citation not in citations:
                citations.append(citation)
        parts.append(part)
    text = "；".join(parts)
    sources = _observation_sources(observations)
    if sources:
        text += "（来源：" + "、".join(sources) + "）"
    return text


def render_industry_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible section; every fact carries publisher, caliber and citation."""
    if not isinstance(analysis, Mapping):
        return ""
    lines = [SECTION_TITLE, ""]
    segment = str(analysis.get("segment") or "").strip()
    if segment:
        lines.append(f"- 细分行业：{segment}（来自公司目录的产业链环节，仅用于筛选适用指标，"
                     "不代表景气判断）。")
    else:
        lines.append("- 细分行业：公司目录未提供产业链环节，无法筛选适用指标。")
    for indicator in list(analysis.get("indicators") or [])[:4]:
        comparison = indicator.get("comparison") or {}
        ordered = sorted(indicator.get("observations") or [],
                         key=lambda item: _period_rank(item.get("period_key") or {}))
        lines.append(f"- 指标：{indicator.get('name')}")
        lines.append(f"  - 适用理由：{indicator.get('applicability')}")
        lines.append(f"  - 发布机构：{indicator.get('publisher')}（机构统计）。")
        lines.append(f"  - 统计口径：{_caliber_text(indicator.get('caliber') or {})}。")
        lines.append(f"  - 期间与可比值：{_observation_line(ordered)}。")
        if comparison.get("status") == "direction":
            lines.append(f"  - 方向：{comparison.get('direction_label')}"
                         "（同指标、同发布机构、同统计口径）。")
        elif comparison.get("status") == "single":
            lines.append(f"  - 趋势缺口：{comparison.get('reason')}；可用单期事实已保留。")
        elif comparison.get("status") == "conflict":
            shown = "、".join(str(item.get("value")) for item in comparison.get("values") or [])
            period = comparison.get("period") or "同期"
            lines.append(f"  - 趋势缺口：{period}存在不同数值（{shown}），未给出方向；"
                         "可用事实已保留。")
        else:
            lines.append(f"  - 趋势缺口：{comparison.get('reason')}；两期可用事实已保留。")
    for lead in list(analysis.get("third_party_leads") or [])[:3]:
        observations = sorted(lead.get("observations") or [],
                              key=lambda item: _period_rank(item.get("period_key") or {}))
        publisher = (observations[0] or {}).get("publisher") if observations else ""
        caliber = _caliber_text((observations[0] or {}).get("caliber") or {}) if observations else ""
        lines.append(f"- 第三方线索：{lead.get('name')}（发布机构：{publisher or '未标注'}；"
                     f"统计口径：{caliber}；{_observation_line(observations)}）"
                     "未经机构统计确认，不用于方向判断。")
    for item in list(analysis.get("unattributed") or [])[:3]:
        observations = sorted(item.get("observations") or [],
                              key=lambda row: _period_rank(row.get("period_key") or {}))
        missing = "、".join(item.get("missing") or []) or "发布机构"
        lines.append(f"- 未列入可核验指标：{item.get('name')}（{_observation_line(observations)}）"
                     f"缺少{missing}，仅保留事实。")
    gaps = list(analysis.get("gaps") or [])
    for gap in gaps[:4]:
        lines.append(f"- 资料缺口：{gap}")
    lines.append(f"- 方法边界：{analysis.get('method_note') or METHOD_NOTE}")
    return "\n".join(lines).strip()


def append_industry_section(answer: str, analysis: Mapping[str, Any] | None) -> str:
    section = render_industry_section(analysis)
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


def strip_industry_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored composite prosperity scores not supported by the analysis."""
    value = str(answer or "")
    if not value.strip():
        return value, 0
    allowed: set[str] = set()
    if isinstance(analysis, Mapping):
        for indicator in analysis.get("indicators") or []:
            for observation in indicator.get("observations") or []:
                number = _leading_number(observation.get("value"))
                if number is not None:
                    allowed.add(str(number))
                    allowed.add(str(observation.get("value") or ""))
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if PROSPERITY_SCORE.search(piece) and not _score_allowed(piece, allowed):
                removed += 1
                continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed


def _score_allowed(piece: str, allowed: set[str]) -> bool:
    numbers = re.findall(r"\d[\d,]*(?:\.\d+)?", piece)
    if not numbers:
        return False
    return all(number.replace(",", "") in {value.replace(",", "") for value in allowed}
               for number in numbers)


def _leading_number(value: Any) -> Decimal | None:
    match = re.match(r"\s*(\d[\d,]*(?:\.\d+)?)", str(value or ""))
    return _decimal(match[1]) if match else None
