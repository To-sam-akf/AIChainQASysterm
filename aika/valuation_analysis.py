"""Deterministic valuation basis analysis for a single stock.

The analysis presents one explicitly labelled example method and recomputes its
range bounds from frozen inputs: the latest original net-profit value from the
deterministic financial analysis and a dated total-market-value quote that was
already public at the analysis time. Every number keeps its source, citation and
input time, and the section always states that the example is not automatically
used for formal research, is not a target price and is not trade advice.

When the example method does not apply (for example a negative net profit) or a
necessary market/financial input is missing, conflicting or later than the
cutoff, the range is omitted and the gap is listed instead of being guessed.
Card accessors, company scoping and citation ordering are reused from the
evidence card reader; unit, currency, Decimal and date helpers are reused from
the shared period/amount vocabulary instead of being re-implemented.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Iterable, Mapping

from aika.evidence_card import (
    ResearchScope,
    card_text,
    citation,
    scope_cards,
    sentences,
    sorted_citations,
    source_class,
    source_text,
)
from aika.period_amount import (
    cutoff_date,
    date_label,
    finite_decimal,
    not_after_cutoff,
    parse_dates,
    unit_label,
    unit_parts,
)
from aika.research_rows import (
    calculation_row,
    fact_row,
    format_number,
    gap_row,
    note_row,
    valuation_range_row,
)

_HEADING = "## 估值依据"
METHOD_NAME = "市盈率区间示例法"
METHOD_VERSION = "example-pe-range-v1"
METHOD_LABEL = "示例方法，非正式研究结论"
LOWER_MULTIPLE = Decimal("15")
UPPER_MULTIPLE = Decimal("25")
METHOD_NOTE = ("示例方法与区间仅用于演示，不自动用于正式研究结论，"
               "不构成目标价、估值结论、高估或低估判断或交易建议。")
INTRO = ("本节只使用分析时点前已公开的证据，按明确标注的示例方法与冻结输入复算估值区间；"
         "示例不自动用于正式研究。")
FORMULA = "股权价值下界 = 归母净利润 × 15 倍；股权价值上界 = 归母净利润 × 25 倍"
ASSUMPTIONS = (
    "归母净利润取最近一期公司正式披露原值，保留所属期、单位、引用与来源",
    "市盈率倍数区间 15 倍至 25 倍为固定示例参数，非市场校准值，不来自公司披露或第三方预测",
    "不调整增长率、股本、分红、少数股东权益，也不交叉使用其他估值方法",
)
APPLICABILITY = (
    "归母净利润为正、所属期明确且为人民币口径",
    "分析时点前存在带明确日期、来源与引用的总市值行情",
    "晚于分析时点的行情不进入冻结输入；缺少必需输入或输入冲突时不给出区间",
)
LIMITATIONS = (
    "示例倍数区间为非市场校准参数，不代表市场共识或历史分位",
    "只覆盖人民币口径、合并口径与正归母净利润，不覆盖亏损公司与外币报表",
    "总市值口径取决于引用证据原文，未解析收盘价乘总股本",
    "示例区间不自动用于正式研究，不构成目标价、估值结论或交易建议",
)
MARKET_CAP = re.compile(
    r"(?:总市值|公司市值|总市场价值)\s*(?:为|达到|约|是|:|：)?\s*"
    r"(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>亿元|万元|元)")
RATE_PROBABILITY = re.compile(
    r"(?:概率|胜率|可能性)[^。；;！？\n]{0,8}?\d+(?:\.\d+)?\s*[%％]|"
    r"\d+(?:\.\d+)?\s*[%％]\s*(?:的)?(?:概率|胜率)")
VALUATION_MISLEADING = (
    ("target_price", re.compile(
        r"目标价|目标市值|合理(?:估值|价格|股价)|内在价值|安全边际|估值区间|"
        r"锚定(?:价|市值)")),
    ("misvaluation", re.compile(r"(?:被)?(?:低估|高估)(?:了|的|股)")),
    ("pe_claim", re.compile(r"(?:市盈率|PE|P/E)[^。；;！？\n]{0,12}?\d+(?:\.\d+)?\s*倍")),
    ("probability", RATE_PROBABILITY),
    ("trade_advice", re.compile(
        r"建议(?:买入|卖出|持有|增持|减持|配置|加仓|减仓|建仓|清仓)|"
        r"(?:买入|卖出|增持|减持)评级|止盈|止损|上涨空间|下跌空间")),
)
REASON_MESSAGES = {
    "method_not_applicable": "缺少可适用的估值方法：{reason}，未给出区间",
    "financial_input_missing": "缺少可核验的归母净利润输入，未给出区间",
    "market_input_missing": "缺少可核验的行情（总市值）输入，未给出区间",
    "input_time_unconfirmed": "缺少可核验的行情（总市值）输入，未给出区间：行情输入缺少明确日期或来源",
    "input_conflict": "行情输入存在冲突，未给出区间",
}


def _amount(match: re.Match[str]) -> dict[str, Any]:
    unit = match.group("unit")
    _currency, magnitude, _family = unit_parts(unit)
    value = finite_decimal(match.group("value")) or Decimal(0)
    return {"raw": f"{match.group('value')}{unit}", "value": str(value),
            "unit": unit, "base": value * magnitude, "magnitude": magnitude}


def _market_observations(scope: ResearchScope, cards: Iterable[Any], *,
                         cutoff: Any = None) -> dict[str, Any]:
    observations: list[dict[str, Any]] = []
    unattributed: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for card in scope_cards(cards, scope):
        text = card_text(card)
        if not text:
            continue
        card_source_class = source_class(card)
        citation_id = citation(card)
        source = source_text(card)
        for sentence in sentences(text):
            amounts = list(MARKET_CAP.finditer(sentence))
            if not amounts:
                continue
            dated = parse_dates(sentence)
            for match in amounts:
                amount = _amount(match)
                before = [(pos, value) for pos, value in dated if pos <= match.start()]
                chosen = before[-1][1] if before else (dated[0][1] if dated else None)
                row = {"date": chosen, "date_label": date_label(chosen) if chosen else "",
                       "raw": amount["raw"], "value": amount["value"],
                       "unit": amount["unit"], "base": amount["base"],
                       "citation_id": citation_id, "source": source,
                       "source_class": card_source_class}
                if not chosen or not source:
                    row["missing"] = [name for name, present in
                                      (("日期", bool(chosen)), ("来源", bool(source)))
                                      if not present]
                    unattributed.append(row)
                elif not not_after_cutoff(chosen, cutoff):
                    row["reason"] = "晚于分析时点"
                    excluded.append(row)
                else:
                    observations.append(row)
    return {"observations": observations, "unattributed": unattributed,
            "excluded": excluded}


def _select_market(market: Mapping[str, Any]) -> tuple[dict[str, Any], bool]:
    rows = list(market.get("observations") or [])
    if not rows:
        if market.get("unattributed"):
            return {"status": "missing", "reason_code": "input_time_unconfirmed",
                    "reason": REASON_MESSAGES["input_time_unconfirmed"],
                    "unattributed": [{
                        "date_label": row.get("date_label") or "",
                        "raw": row.get("raw") or "",
                        "citation_id": row.get("citation_id") or "",
                        "source": row.get("source") or "",
                        "missing": list(row.get("missing") or []),
                    } for row in market["unattributed"]]}, False
        return {"status": "missing", "reason_code": "market_input_missing",
                "reason": REASON_MESSAGES["market_input_missing"]}, False
    latest = max(row["date"] for row in rows)
    same_date = [row for row in rows if row["date"] == latest]
    bases = {row["base"] for row in same_date}
    selected = same_date[0]
    entry = {
        "status": "frozen", "date": latest.isoformat(),
        "date_label": selected["date_label"], "raw": selected["raw"],
        "value": selected["value"], "unit": selected["unit"],
        "base": str(selected["base"]), "citation_id": selected["citation_id"],
        "source": selected["source"], "source_class": selected["source_class"],
        "reason": "",
    }
    if len(bases) > 1:
        entry["conflict"] = True
        entry["conflict_values"] = [{"raw": row["raw"], "citation_id": row["citation_id"]}
                                    for row in same_date]
        entry["reason"] = "同一日期存在不同总市值取值"
        return entry, True
    return entry, False


def _financial_entry(financial_analysis: Any) -> dict[str, Any]:
    base = {"status": "missing", "metric": "net_profit", "label": "归母净利润",
            "period": "", "raw": "", "unit": "", "currency": "", "scope": "",
            "citation_id": "", "source": "", "reason": "缺少可核验的归母净利润输入。"}
    if not isinstance(financial_analysis, Mapping):
        return base
    metric = next((row for row in financial_analysis.get("metrics") or []
                   if str(row.get("key") or "") == "net_profit"), None)
    if not isinstance(metric, Mapping):
        return base
    comparison = dict(metric.get("comparison") or {})
    status = str(comparison.get("status") or "missing")
    value: Mapping[str, Any] | None = None
    if status == "computed":
        value = comparison.get("current")
    elif status == "single":
        value = comparison.get("value")
    elif status == "zero_denominator":
        value = comparison.get("current")
    if not isinstance(value, Mapping):
        base["reason"] = str(comparison.get("reason") or base["reason"])
        return base
    unit = str(value.get("unit") or "")
    currency, magnitude, _family = unit_parts(unit)
    number = finite_decimal(value.get("value"))
    if number is None:
        base["reason"] = "归母净利润原值无法解析，未给出区间。"
        return base
    base.update({
        "status": "frozen", "period": str(value.get("period") or ""),
        "raw": str(value.get("raw") or ""), "unit": unit,
        "value": str(number), "currency": currency,
        "scope": str(value.get("scope") or ""), "base": str(number * magnitude),
        "citation_id": str(value.get("citation_id") or ""),
        "source": str(value.get("source") or ""), "reason": "",
    })
    return base


def _display_amount(base: Decimal) -> tuple[str, str, Decimal]:
    magnitude = 100_000_000 if base >= 100_000_000 else 10_000 if base >= 10_000 else 1
    value = base / magnitude
    unit = unit_label("CNY", magnitude)
    return f"{format_number(value)}{unit}", unit, value


def _bound(role: str, multiple: Decimal, period: str, raw: str, base: Decimal) -> dict[str, Any]:
    display, unit, value = _display_amount(base * multiple)
    return {"role": role, "multiple": f"{format_number(multiple)}",
            "display": display, "unit": unit, "value": format_number(value),
            "base": str(base * multiple), "operand": {"period": period, "raw": raw}}


def analyze_valuation(company: str, cards: Iterable[Any], *, full_name: str = "",
                      stock_code: str = "",
                      as_of: str = "", financial_analysis: Any = None) -> dict[str, Any] | None:
    """Recompute the labelled example range from frozen eligible inputs."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    scope = ResearchScope(company=company, full_name=str(full_name or ""),
                          stock_code=stock_code)
    cards = list(cards)
    cutoff = cutoff_date(as_of)
    market = _market_observations(scope, cards, cutoff=cutoff)
    market_entry, conflict = _select_market(market)
    financial = _financial_entry(financial_analysis)
    gaps: list[str] = []

    method_reason = ""
    if financial.get("status") == "frozen":
        base = finite_decimal(financial.get("base")) or Decimal(0)
        if base <= 0:
            method_reason = "归母净利润为负或为零，市盈率示例方法不适用"
        elif financial.get("currency") != "CNY":
            method_reason = "归母净利润为外币口径，首期示例方法仅覆盖人民币"
        elif financial.get("scope") == "parent":
            method_reason = "归母净利润为母公司口径，与示例方法的合并口径不一致"
        elif not financial.get("period"):
            method_reason = "归母净利润所属期未在原文标注，无法确认输入时点"
    method_status = "not_applicable" if method_reason else "example_defined"
    method = {
        "name": METHOD_NAME, "version": METHOD_VERSION, "label": METHOD_LABEL,
        "status": method_status, "formal_use": False,
        "multiples": {"lower": f"{format_number(LOWER_MULTIPLE)}",
                      "upper": f"{format_number(UPPER_MULTIPLE)}", "unit": "倍"},
        "formula": FORMULA, "assumptions": list(ASSUMPTIONS),
        "applicability": list(APPLICABILITY), "limitations": list(LIMITATIONS),
        "reason": method_reason,
    }

    range_entry: dict[str, Any] = {"status": "omitted", "reason_code": "",
                                   "reason": "", "lower": {}, "upper": {}}
    current_pe: dict[str, Any] = {"status": "missing", "value": "", "unit": "倍",
                                  "formula_text": ""}
    if method_status == "not_applicable":
        range_entry.update(reason_code="method_not_applicable",
                           reason=REASON_MESSAGES["method_not_applicable"].format(
                               reason=method_reason))
        gaps.append(f"缺少可适用的估值方法：{method_reason}。")
    elif financial.get("status") != "frozen":
        range_entry.update(reason_code="financial_input_missing",
                           reason=REASON_MESSAGES["financial_input_missing"])
        gaps.append("缺少可核验的归母净利润输入。")
    elif market_entry.get("status") != "frozen":
        range_entry.update(reason_code=market_entry["reason_code"],
                           reason=market_entry["reason"])
        gaps.append(market_entry["reason"] + "。")
    elif conflict:
        range_entry.update(reason_code="input_conflict",
                           reason=REASON_MESSAGES["input_conflict"])
        gaps.append("行情输入存在冲突（同一日期存在不同取值），未给出区间。")
    else:
        profit = finite_decimal(financial.get("base")) or Decimal(0)
        market_base = finite_decimal(market_entry.get("base")) or Decimal(0)
        lower = _bound("lower", LOWER_MULTIPLE, financial["period"], financial["raw"], profit)
        upper = _bound("upper", UPPER_MULTIPLE, financial["period"], financial["raw"], profit)
        pe = format_number(market_base / profit) if profit else ""
        range_entry.update(
            {"status": "computed", "lower": lower, "upper": upper,
             "reason_code": "", "reason": ""})
        current_pe = {
            "status": "computed", "value": pe, "unit": "倍",
            "formula_text": (f"总市值 {market_entry['raw']} ÷ "
                             f"归母净利润 {financial['raw']}"),
        }
    if market.get("excluded"):
        gaps.append(f"已排除晚于分析时点的行情记录 {len(market['excluded'])} 条"
                    "（未显示其取值）。")
    if market.get("unattributed"):
        gaps.append("部分总市值行情缺少明确日期或来源，未纳入冻结输入。")
    citations = sorted_citations(
        [financial.get("citation_id"), market_entry.get("citation_id")]
        + [row.get("citation_id") for row in market.get("unattributed") or []]
        + [row.get("citation_id") for row in market.get("excluded") or []])
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "as_of": str(as_of or ""),
        "section_title": _HEADING,
        "method": method,
        "inputs": {"market": market_entry, "financial": financial},
        "current_pe": current_pe,
        "range": range_entry,
        "excluded_count": len(market["excluded"]),
        "unattributed_count": len(market["unattributed"]),
        "gaps": list(dict.fromkeys(gaps))[:8],
        "method_note": METHOD_NOTE,
        "citation_ids": citations,
    }


def render_valuation_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible section; the example range is recomputed in place."""
    if not isinstance(analysis, Mapping):
        return ""
    method = analysis.get("method") or {}
    inputs = analysis.get("inputs") or {}
    market = inputs.get("market") or {}
    financial = inputs.get("financial") or {}
    lines = [_HEADING, "", INTRO, ""]
    lines.append(note_row(
        "示例方法",
        f"{method.get('name')}（{method.get('label')}，"
        f"版本 {method.get('version')}）"))
    lines.append(note_row("公式", str(method.get("formula")), depth=1))
    lines.append(note_row(
        "示例假设", "；".join(method.get("assumptions") or []), depth=1))
    lines.append(note_row(
        "区间适用条件", "；".join(method.get("applicability") or []), depth=1))
    lines.append(note_row(
        "局限", "；".join(method.get("limitations") or []), depth=1))
    if method.get("status") == "not_applicable":
        lines.append(note_row("方法适用性", str(method.get("reason"))))
    market_frozen = market.get("status") == "frozen"
    financial_frozen = financial.get("status") == "frozen"
    if market_frozen and financial_frozen:
        lines.append(note_row(
            "输入时点",
            f"行情 {market.get('date_label')}；财务 {financial.get('period')}"))
    elif financial_frozen:
        lines.append(note_row(
            "输入时点", f"财务 {financial.get('period')}；行情未确认"))
    elif market_frozen:
        lines.append(note_row(
            "输入时点", f"行情 {market.get('date_label')}；财务未确认"))
    else:
        lines.append(note_row("输入时点", "行情未确认；财务未确认"))
    if market_frozen:
        if market.get("conflict"):
            values = "、".join(str(row.get("raw") or "")
                              for row in market.get("conflict_values") or [])
            lines.append(fact_row(
                "冻结输入（行情）",
                f"{market.get('date_label')} 总市值存在不同取值 {values}，未选定"))
        else:
            citation = str(market.get("citation_id") or "")
            source = str(market.get("source") or "")
            lines.append(fact_row(
                "冻结输入（行情，事实）",
                f"{market.get('date_label')} 总市值 {market.get('raw')}",
                citations=[citation] if citation else [],
                sources=[source] if source else []))
    elif market.get("reason_code") == "input_time_unconfirmed":
        lines.append(fact_row(
            "冻结输入（行情，事实）",
            "部分总市值行情缺少明确日期或来源，无法确认输入时点"))
    else:
        lines.append(fact_row(
            "冻结输入（行情，事实）",
            "缺少带明确日期、来源与引用的总市值行情"))
    if financial_frozen:
        citation = str(financial.get("citation_id") or "")
        source = str(financial.get("source") or "")
        lines.append(fact_row(
            "冻结输入（财务，事实）",
            f"{financial.get('period')} 归属于上市公司股东的净利润 "
            f"{financial.get('raw')}",
            citations=[citation] if citation else [],
            sources=[source] if source else []))
    else:
        lines.append(fact_row(
            "冻结输入（财务，事实）", "缺少可核验的归母净利润输入"))
    if analysis.get("excluded_count"):
        lines.append(fact_row(
            "",
            f"已排除晚于分析时点的行情记录 {analysis.get('excluded_count')} 条"
            "（未显示其取值，不参与区间与回答）"))
    current_pe = analysis.get("current_pe") or {}
    if current_pe.get("status") == "computed":
        lines.append(calculation_row(
            "当前市盈率（计算）",
            f"行情 {market.get('date_label')} 总市值 "
            f"{market.get('raw')} ÷ 财务 {financial.get('period')} 归母净利润 "
            f"{financial.get('raw')} 对应 {current_pe.get('value')} 倍"
            "（仅作冻结输入对照，不构成高估或低估判断）"))
    value_range = analysis.get("range") or {}
    if value_range.get("status") == "computed":
        lower = value_range.get("lower") or {}
        upper = value_range.get("upper") or {}
        citations = [cid for cid in analysis.get("citation_ids") or []
                     if cid == financial.get("citation_id")]
        lines.append(valuation_range_row(lower, upper, citations=citations))
    else:
        lines.append(note_row(
            "估值区间（省略）",
            str(value_range.get("reason") or "缺少必需输入，未给出区间")))
    for gap in list(analysis.get("gaps") or [])[:6]:
        if (value_range.get("status") == "omitted"
                and gap.rstrip("。") in str(value_range.get("reason") or "")):
            continue
        lines.append(gap_row(str(gap)))
    lines.append(note_row(
        "方法边界", analysis.get("method_note") or METHOD_NOTE, terminator=""))
    return "\n".join(lines).strip()


def strip_valuation_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored valuation claims the deterministic section cannot support."""
    del analysis  # The prohibitions apply whether or not frozen inputs were found.
    value = str(answer or "")
    if not value.strip():
        return value, 0
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if any(pattern.search(piece) for _, pattern in VALUATION_MISLEADING):
                removed += 1
                continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed
