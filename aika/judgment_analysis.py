"""Deterministic research conclusion and bull/bear scenarios for a single stock.

The conclusion synthesises the already verified deterministic analyses into two
separate conditional judgments: medium/long-term fundamentals and short-term
events. Each horizon shows a direction (bullish/neutral/bearish) and a
qualitative research confidence (high/medium/low), plus its basis,
counter-evidence, trigger conditions and invalidation conditions. The short-term
horizon additionally lists a conditional bullish and a conditional bearish
scenario. When core evidence conflicts or is missing the affected direction and
confidence are omitted as insufficient evidence while the verified facts are
kept. No uncalibrated probability, target price, trade advice, independent
market forecast or cross-dimension score is produced.

Card accessors, company scoping, source classification, citation ordering and
the deterministic financial/industry/growth/market/valuation results are reused
from the existing analyses instead of being re-implemented.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from aika.ai_business import (SOURCE_COMPANY, _card_text, _citation,
                              _citation_order, _clause_negated, _clauses,
                              _clean_clause, _scope_cards, _sentences,
                              _source_text, classify_source)
from aika.growth_analysis import _metric

SECTION_TITLE = "## 投资研究结论与多空情景"
DIRECTION_LABELS = {"bullish": "偏多", "neutral": "中性", "bearish": "偏空",
                    "insufficient": "证据不足"}
CONFIDENCE_LABELS = {"high": "高", "medium": "中", "low": "低"}
HORIZON_LABELS = {"long_term": "中长期基本面", "short_term": "短期事件"}
DIRECTION_WORDS = {"bullish": "偏多", "neutral": "中性", "bearish": "偏空"}
METHOD_NOTE = ("本节只综合前文已核验的确定性分析：判断以已披露的行业景气与财务方向"
               "在下一可比期间延续为关键假设；方向与研究信心为定性描述，"
               "不表示经历史校准的概率；不生成跨维度总分、目标价、交易建议或独立大盘预测。")
INTRO = ("本节分别给出中长期基本面与短期事件的有条件判断，逐项列出依据、反证、"
         "触发与失效条件；关键证据缺失或冲突时标为证据不足并省略受影响的方向与信心。")

# One user-visible prohibition from the spec each: uncalibrated probability,
# target price/trade advice, an independent market forecast and a
# cross-dimension score.
JUDGMENT_MISLEADING = (
    ("probability", re.compile(
        r"(?:概率|胜率|可能性)[^。；;！？\n]{0,8}?\d+(?:\.\d+)?\s*[%％]|"
        r"\d+(?:\.\d+)?\s*[%％]\s*(?:的)?(?:概率|胜率)")),
    ("target_price", re.compile(r"目标价|目标点位|合理(?:估值|价格|股价)|内在价值")),
    ("trade_advice", re.compile(
        r"建议(?:买入|卖出|持有|增持|减持|配置|加仓|减仓|建仓|清仓)|"
        r"(?:买入|卖出|增持|减持)评级|止盈|止损|上涨空间|下跌空间")),
    ("market_forecast", re.compile(
        r"(?:预计|预测|料将|有望)[^。；;！？\n]{0,12}?"
        r"(?:大盘|上证指数|上证综指|深证成指|创业板指|沪深300|中证500|两市)"
        r"[^。；;！？\n]{0,10}?(?:上涨|下跌|涨|跌|升至|降至|突破|站上|回落)")),
    ("composite_score", re.compile(
        r"(?:研究结论|投资结论|综合|总分|研究|成长|竞争)[^。；;！？\n]{0,8}?"
        r"(?:评分|得分|总分|打分)[^。；;！？\n]{0,6}?\d+(?:\.\d+)?\s*分")),
)

POSITIVE_EVENTS = re.compile(
    r"中标|新签订单|订单(?:增长|增加|充足|饱满)|签署(?:合同|协议)|框架协议|"
    r"批量供货|量产|投产|扩产|回购|增持|预增|扭亏|获批|通过(?:认证|验收|审批)|"
    r"新品发布|订单交付|交付客户")
NEGATIVE_EVENTS = re.compile(
    r"取消|退单|终止|违约|延迟|召回|停产|减产|处罚|诉讼|立案|减值|预亏|预减|"
    r"业绩下滑|下调|减持|不及预期|低于预期|价格战|降价|流失|"
    r"毛利率[^，。；;]{0,8}?(?:下降|下滑|承压)")
EVENT_SUBJECTS = (
    ("order", re.compile(r"订单|中标|合同|协议|供货|交付|在手")),
    ("revenue_profit", re.compile(r"收入|营收|利润|业绩|预增|预亏|扭亏|预减")),
    ("capital", re.compile(r"回购|增持|减持")),
    ("margin", re.compile(r"毛利率|价格|降价|涨价|提价")),
    ("operation", re.compile(r"停产|复产|投产|量产|扩产|减产|召回")),
    ("compliance", re.compile(r"处罚|诉讼|立案|违约|终止")),
)

LONG_TERM_TRIGGERS = {
    "bullish": ("后续正式披露的营业收入与归母净利润同时维持增长，"
                "且行业景气指标在下一可比期间延续上升。"),
    "bearish": ("后续正式披露的营业收入或归母净利润延续下降，"
                "或行业景气指标在下一可比期间延续下降。"),
    "neutral": ("后续正式披露的营业收入、归母净利润或行业景气指标出现明确的方向性变化。"),
}
LONG_TERM_INVALIDATIONS = {
    "bullish": ("后续正式披露的营业收入或归母净利润转为下降并延续，"
                "或行业景气指标在下一可比期间转为下降。"),
    "bearish": ("后续正式披露的营业收入与归母净利润同时转为增长，"
                "或行业景气指标在下一可比期间转为上升。"),
    "neutral": ("后续正式披露的营业收入、归母净利润与行业景气指标同向变化，"
                "使中性判断不再成立。"),
}
SHORT_TERM_TRIGGERS = {
    "bullish": ("出现新的公司正式披露订单、中标、回购或业绩预增等正面事件，"
                "且行业景气或大盘环境未转弱。"),
    "bearish": ("出现新的公司正式披露订单取消、减值、处罚或业绩预亏等负面事件，"
                "且行业景气或大盘环境未转强。"),
}
SHORT_TERM_INVALIDATIONS = {
    "bullish": "正面事件被撤回，或出现公司正式披露的订单取消、减值、处罚等负面事件。",
    "bearish": "负面事件被澄清或撤回，或出现公司正式披露的订单、中标、业绩预增等正面事件。",
}
SIGNAL_LABELS = {"demand": "行业需求方向", "revenue": "营业收入同期方向",
                 "profit": "归母净利润同期方向"}
FINANCIAL_LABELS = {"revenue": "营业收入同期方向", "net_profit": "归母净利润同期方向"}


def _sorted_citations(values: Iterable[Any]) -> list[str]:
    return sorted({str(value or "").strip() for value in values if str(value or "").strip()},
                  key=_citation_order)


def _signal(status: str, *, direction: str = "", label: str = "",
            reason: str = "", citations: Iterable[Any] = ()) -> dict[str, Any]:
    return {"status": status, "direction": direction, "label": label,
            "reason": reason, "citation_ids": _sorted_citations(citations)}


def _demand_signal(growth: Any) -> dict[str, Any]:
    if not isinstance(growth, Mapping):
        return _signal("unknown", reason="缺少行业景气分析，无法确认需求方向。")
    chain = list(growth.get("chain") or [])
    if not chain:
        return _signal("unknown", reason="缺少行业景气分析，无法确认需求方向。")
    demand = chain[0]
    status = str(demand.get("status") or "")
    mapping = {"up": ("bullish", "上升"), "down": ("bearish", "下降"),
               "flat": ("neutral", "持平")}
    citations = demand.get("citations") or []
    if status in mapping:
        return _signal(mapping[status][0], direction=status, label=mapping[status][1],
                       citations=citations)
    return _signal("unknown", reason=str(demand.get("reason") or "行业需求方向未确认。"),
                   citations=citations)


def _financial_signal(financial: Any, key: str) -> dict[str, Any]:
    metric = _metric(financial, key)
    label = FINANCIAL_LABELS.get(key, SIGNAL_LABELS.get(key, key))
    if not isinstance(metric, Mapping):
        return _signal("unknown", reason=f"缺少可核验的{label}。")
    comparison = dict(metric.get("comparison") or {})
    status = str(comparison.get("status") or "missing")
    citations = comparison.get("citations") or []
    if status == "computed":
        direction = str(comparison.get("direction") or "")
        mapping = {"增长": "bullish", "下降": "bearish", "持平": "neutral"}
        if direction in mapping:
            return _signal(mapping[direction], direction=direction, label=direction,
                           citations=citations)
    if status == "conflict":
        return _signal("conflict", reason=str(comparison.get("reason") or ""),
                       citations=citations)
    return _signal("unknown", reason=str(comparison.get("reason") or f"缺少可核验的{label}。"),
                   citations=citations)


def _ai_signal(ai: Any) -> dict[str, Any]:
    if not isinstance(ai, Mapping):
        return _signal("unknown", reason="缺少可核验的 AI 业务关联证据。")
    level = str(ai.get("level") or "unknown")
    level_label = str(ai.get("level_label") or "")
    facts = list(ai.get("company_facts") or [])
    citations = [fact.get("citation_id") for fact in facts
                 if fact.get("level") in {"disclosed_ai_revenue", "verified_product_supply"}]
    if level == "disclosed_ai_revenue":
        return _signal("bullish", direction=level, label=level_label, citations=citations)
    if level == "verified_product_supply":
        return _signal("bullish", direction=level, label=level_label, citations=citations)
    if level == "concept_mention":
        return _signal("neutral", direction=level, label=level_label, citations=citations)
    return _signal("unknown", reason="未检索到可核验的 AI 业务关联证据。")


def _financial_conflict(financial: Any) -> dict[str, Any] | None:
    for key in ("revenue", "net_profit"):
        metric = _metric(financial, key)
        if not isinstance(metric, Mapping):
            continue
        comparison = dict(metric.get("comparison") or {})
        if str(comparison.get("status") or "") != "conflict":
            continue
        label = str(metric.get("label") or FINANCIAL_LABELS.get(key, key))
        period = str(comparison.get("period") or "").strip()
        fact = f"{label}在同一期间存在不同数值，未计算同期变化"
        if period:
            fact = f"{label}在{period}存在不同数值，未计算同期变化"
        return {
            "code": "financial_conflict",
            "reason": "核心财务证据在同一期间存在不同数值，可能改变中长期基本面方向。",
            "fact": fact,
            "citation_ids": _sorted_citations(comparison.get("citations") or []),
        }
    return None


def _industry_conflict(industry: Any) -> dict[str, Any] | None:
    if not isinstance(industry, Mapping):
        return None
    for indicator in industry.get("indicators") or []:
        comparison = indicator.get("comparison") or {}
        if str(comparison.get("status") or "") != "conflict":
            continue
        name = str(indicator.get("name") or "行业景气指标")
        period = str(comparison.get("period") or "").strip()
        fact = f"{name}在同一期间存在不同数值，未给出方向"
        if period:
            fact = f"{name}在{period}存在不同数值，未给出方向"
        return {
            "code": "industry_conflict",
            "reason": "行业景气指标在同一期间存在不同数值，可能改变需求方向。",
            "fact": fact,
            "citation_ids": _sorted_citations(comparison.get("citations") or []),
        }
    return None


def _known(signal: Mapping[str, Any]) -> bool:
    return str(signal.get("status") or "") in {"bullish", "bearish", "neutral"}


def _direction_from_signals(signals: Mapping[str, Mapping[str, Any]]) -> tuple[str, str]:
    """Return (status, reason). A sign of zero only stays neutral when no gap remains."""
    core = [signals[key] for key in ("demand", "revenue", "profit")]
    known = [signal for signal in core if _known(signal)]
    unknown = [signal for signal in core if not _known(signal)]
    if not known:
        return "insufficient", ("缺少可核验的行业需求方向以及营业收入、归母净利润同期方向，"
                                "无法给出中长期基本面方向。")
    score = sum(2 if signal["status"] == "bullish" else -2 if signal["status"] == "bearish" else 0
                for signal in known)
    if score > 0:
        return "bullish", ""
    if score < 0:
        return "bearish", ""
    if unknown:
        return "insufficient", "已核验信号方向不一致，且存在可能改变方向的核心缺口。"
    return "neutral", ""


def _counter_items(direction: str, signals: Mapping[str, Mapping[str, Any]],
                   growth: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    if direction in {"bullish", "bearish"}:
        for key in ("demand", "revenue", "profit"):
            signal = signals[key]
            if signal["status"] in {"bullish", "bearish"} and signal["status"] != direction:
                items.append({
                    "kind": "fact" if key == "demand" else "calculation",
                    "text": f"{SIGNAL_LABELS[key]}{signal['label']}，与总体方向相反",
                    "citation_ids": list(signal.get("citation_ids") or []),
                })
    if isinstance(growth, Mapping):
        for row in growth.get("counter_evidence") or []:
            items.append(_evidence_item(
                row, _formal_prefix(row, "公司正式披露的反证")))
        for row in growth.get("competitive_risks") or []:
            items.append(_evidence_item(
                row, _formal_prefix(row, "公司正式披露的竞争证据")))
        for item in growth.get("breakpoints") or []:
            items.append({"kind": "inference",
                          "text": f"断点：{item.get('reason') or '需求到收入或利润的传导未确认'}",
                          "citation_ids": []})
    return _dedupe_items(items)


def _formal_prefix(row: Mapping[str, Any], formal_label: str) -> str:
    """Third-party rows are leads, never company facts."""
    source_class = str(row.get("source_class") or SOURCE_COMPANY)
    return formal_label if source_class == SOURCE_COMPANY else "第三方线索（不作为公司事实）"


def _evidence_item(row: Mapping[str, Any], prefix: str) -> dict[str, Any]:
    return {"kind": "fact", "text": f"{prefix}：{row.get('text')}",
            "citation_ids": _sorted_citations([row.get("citation_id")]),
            "source": str(row.get("source") or ""),
            "source_class": str(row.get("source_class") or "")}


def _dedupe_items(items: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        text = str(item.get("text") or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        output.append(item)
    return output


def _confidence(direction: str, signals: Mapping[str, Mapping[str, Any]],
                counter: Iterable[Mapping[str, Any]], growth: Any) -> tuple[str, str]:
    known = [key for key in ("demand", "revenue", "profit") if _known(signals[key])]
    opposing = [signals[key] for key in ("demand", "revenue", "profit")
                if direction in {"bullish", "bearish"}
                and signals[key]["status"] in {"bullish", "bearish"}
                and signals[key]["status"] != direction]
    ai_signal = signals["ai_association"]
    ai_known = _known(ai_signal)
    ai_confirmed = str(ai_signal.get("status") or "") == "bullish"
    breakpoints = list((growth or {}).get("breakpoints") or []) if isinstance(growth, Mapping) else []
    counter_count = len(list(counter))
    if len(known) == 3 and ai_confirmed and not opposing and counter_count == 0:
        level = "high"
    elif len(known) >= 2 and len(opposing) <= 1:
        level = "medium"
    else:
        level = "low"
    parts: list[str] = []
    if known:
        parts.append("已核验覆盖" + "、".join(SIGNAL_LABELS[key] for key in known))
    if ai_confirmed:
        parts.append("AI 业务关联有公司正式披露")
    elif ai_known:
        parts.append("AI 业务关联仅为概念性提及，覆盖不足")
    else:
        parts.append("AI 业务关联缺少公司正式披露，覆盖不足")
    if len(known) < 3:
        parts.append("核心方向信号覆盖不完整")
    if opposing:
        parts.append("存在与总体方向相反的已核验信号")
    if counter_count:
        parts.append("存在反证、竞争证据或传导断点")
    if breakpoints:
        parts.append("需求到收入或利润的传导存在断点")
    if level == "high":
        parts.append("证据覆盖完整且未发现反向信号，研究信心为高")
    elif level == "medium":
        parts.append("证据覆盖基本完整，但存在反向信号、传导断点或覆盖不足，研究信心为中")
    else:
        parts.append("证据覆盖或一致性不足，研究信心为低")
    return level, "；".join(parts) + "。"


def _fact_items(signals: Mapping[str, Mapping[str, Any]],
                conflict: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for key in ("demand", "revenue", "profit"):
        signal = signals[key]
        if not _known(signal):
            continue
        if key == "demand":
            text = f"行业景气指标方向{signal['label']}"
        else:
            text = f"{SIGNAL_LABELS[key]}{signal['direction']}"
        items.append({"kind": "fact" if key == "demand" else "calculation",
                      "text": text, "citation_ids": list(signal.get("citation_ids") or [])})
    ai = signals.get("ai_association")
    if isinstance(ai, Mapping) and _known(ai):
        if str(ai.get("status") or "") == "bullish":
            text = (f"AI 业务关联为{ai.get('label') or '可核实产品或供货'}"
                    "（公司正式披露）")
        else:
            text = "AI 业务关联仅为概念性提及（公司正式披露，未确认 AI 收入或供货）"
        items.append({"kind": "fact", "text": text,
                      "citation_ids": list(ai.get("citation_ids") or [])})
    if conflict:
        items.append({"kind": "fact", "text": str(conflict.get("fact") or ""),
                      "citation_ids": list(conflict.get("citation_ids") or [])})
    return _dedupe_items(items)


def _long_term_horizon(ai: Any, industry: Any, financial: Any,
                       growth: Any) -> dict[str, Any]:
    signals = {
        "demand": _demand_signal(growth),
        "revenue": _financial_signal(financial, "revenue"),
        "profit": _financial_signal(financial, "net_profit"),
        "ai_association": _ai_signal(ai),
    }
    conflict = _financial_conflict(financial) or _industry_conflict(industry)
    gaps: list[str] = []
    if not _known(signals["demand"]):
        gaps.append(str(signals["demand"].get("reason") or "缺少可核验的行业需求方向。"))
    for key in ("revenue", "profit"):
        if not _known(signals[key]):
            gaps.append(str(signals[key].get("reason") or f"缺少可核验的{SIGNAL_LABELS[key]}。"))
    if not _known(signals["ai_association"]):
        gaps.append("未检索到可核验的 AI 业务关联证据。")
    if conflict:
        gaps.append(str(conflict.get("reason") or ""))
    gaps = [gap for gap in dict.fromkeys(gaps) if gap]
    basis = _fact_items(signals, None)
    signal_values = {}
    for key in ("demand", "revenue", "profit"):
        value = signals[key]
        signal_values[key] = (value["direction"] if _known(value) else value["status"])
    signal_values["ai_association"] = (signals["ai_association"]["direction"]
                                       if _known(signals["ai_association"])
                                       else signals["ai_association"]["status"])
    horizon: dict[str, Any] = {
        "horizon": "long_term",
        "label": HORIZON_LABELS["long_term"],
        "signals": signal_values,
        "basis": basis,
        "facts": _fact_items(signals, conflict),
        "counter_evidence": [],
        "triggers": [],
        "invalidations": [],
        "conflict": dict(conflict or {}),
        "gaps": gaps[:6],
    }
    if conflict:
        horizon.update({
            "status": "insufficient_evidence", "direction": "",
            "direction_label": DIRECTION_LABELS["insufficient"], "confidence": "",
            "confidence_label": "", "confidence_basis": "",
            "reason": str(conflict.get("reason") or "核心证据存在冲突。"),
        })
        return horizon
    status, reason = _direction_from_signals(signals)
    if status == "insufficient":
        horizon.update({
            "status": "insufficient_evidence", "direction": "",
            "direction_label": DIRECTION_LABELS["insufficient"], "confidence": "",
            "confidence_label": "", "confidence_basis": "", "reason": reason,
        })
        return horizon
    counter = _counter_items(status, signals, growth)
    confidence, confidence_basis = _confidence(status, signals, counter, growth)
    horizon.update({
        "status": "judged",
        "direction": status,
        "direction_label": DIRECTION_LABELS[status],
        "confidence": confidence,
        "confidence_label": CONFIDENCE_LABELS[confidence],
        "confidence_basis": confidence_basis,
        "counter_evidence": counter,
        "triggers": [LONG_TERM_TRIGGERS[status]],
        "invalidations": [LONG_TERM_INVALIDATIONS[status]],
        "reason": "",
    })
    return horizon


def _event_subject(clause: str) -> str:
    for name, pattern in EVENT_SUBJECTS:
        if pattern.search(clause):
            return name
    return "other"


def _append_event(target: list[dict[str, Any]], row: dict[str, Any]) -> None:
    key = (row.get("text"), row.get("citation_id"))
    if key not in {(item.get("text"), item.get("citation_id")) for item in target}:
        target.append(row)


def _event_rows(company: str, cards: Iterable[Any], *, full_name: str = "",
                aliases: Iterable[str] = ()) -> dict[str, list[dict[str, Any]]]:
    rows: dict[str, list[dict[str, Any]]] = {"positive": [], "negative": [],
                                             "third_party": []}
    for card in _scope_cards(cards, company, full_name, aliases):
        text = _card_text(card)
        if not text:
            continue
        formal = classify_source(card) == SOURCE_COMPANY
        citation = _citation(card)
        source = _source_text(card)
        for sentence in _sentences(text):
            for clause in _clauses(sentence):
                if not clause or _clause_negated(clause):
                    continue
                positive = POSITIVE_EVENTS.search(clause)
                negative = NEGATIVE_EVENTS.search(clause)
                if not positive and not negative:
                    continue
                cleaned = _clean_clause(clause)
                if not cleaned:
                    continue
                kind = "negative" if negative else "positive"
                row = {"kind": kind, "subject": _event_subject(clause), "text": cleaned,
                       "citation_id": citation, "source": source,
                       "source_class": "company" if formal else "third_party"}
                if formal:
                    _append_event(rows[kind], row)
                else:
                    _append_event(rows["third_party"], row)
    return rows


def _event_conflict(events: Mapping[str, list[dict[str, Any]]]) -> dict[str, Any] | None:
    positive_subjects = {row.get("subject") for row in events.get("positive") or []}
    negative_subjects = {row.get("subject") for row in events.get("negative") or []}
    shared = sorted(positive_subjects & negative_subjects)
    if not shared:
        return None
    return {"code": "event_subject_conflict",
            "reason": ("同一事件主题同时存在正面与负面正式披露，事实相互冲突，"
                       "无法给出短期事件方向。"),
            "subjects": shared}


def _event_text(rows: Iterable[Mapping[str, Any]]) -> str:
    parts = []
    for row in rows:
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        citation = str(row.get("citation_id") or "").strip()
        part = text + (f" [{citation}]" if citation else "")
        source = str(row.get("source") or "").strip()
        if source:
            part += f"（来源：{source}）"
        parts.append(part)
    return "；".join(parts)


def _scenarios(events: Mapping[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    positive = _event_text(events.get("positive") or [])
    negative = _event_text(events.get("negative") or [])
    return {
        "bullish": {
            "basis": positive or "缺少公司正式披露的正面事件。",
            "triggers": SHORT_TERM_TRIGGERS["bullish"],
            "counter_evidence": negative or ("未检索到公司正式披露的负面事件，"
                                             "不能据此认为不存在。"),
            "invalidations": SHORT_TERM_INVALIDATIONS["bullish"],
        },
        "bearish": {
            "basis": negative or "缺少公司正式披露的负面事件。",
            "triggers": SHORT_TERM_TRIGGERS["bearish"],
            "counter_evidence": positive or ("未检索到公司正式披露的正面事件，"
                                             "不能据此认为不存在。"),
            "invalidations": SHORT_TERM_INVALIDATIONS["bearish"],
        },
    }


def _market_background(market: Any) -> dict[str, Any]:
    if not isinstance(market, Mapping):
        return {"status": "missing", "text": "缺少可核验的大盘环境。", "citation_ids": []}
    for index in market.get("indices") or []:
        change = index.get("change") or {}
        if str(change.get("status") or "") != "range":
            continue
        name = str(index.get("name") or "主要指数")
        direction = str(change.get("direction_label") or "")
        return {"status": "frozen",
                "text": f"{name}在分析时点前有已发生的区间变化，方向为{direction}（见“大盘环境”小节）。",
                "citation_ids": _sorted_citations(change.get("citations") or [])}
    return {"status": "missing",
            "text": "缺少可核验的大盘环境区间变化（见“大盘环境”小节）。",
            "citation_ids": []}


def _short_term_horizon(company: str, cards: Iterable[Any], *, full_name: str = "",
                        aliases: Iterable[str] = (), market: Any = None) -> dict[str, Any]:
    events = _event_rows(company, cards, full_name=full_name, aliases=aliases)
    conflict = _event_conflict(events)
    background = _market_background(market)
    gaps: list[str] = []
    if not events["positive"] and not events["negative"]:
        gaps.append("本次可用证据中未检索到公司正式披露的短期事件。")
    if conflict:
        gaps.append(str(conflict.get("reason") or ""))
    if background.get("status") != "frozen":
        gaps.append("缺少可核验的大盘环境区间变化。")
    horizon: dict[str, Any] = {
        "horizon": "short_term",
        "label": HORIZON_LABELS["short_term"],
        "events": events,
        "scenarios": _scenarios(events),
        "market_background": background,
        "basis": [],
        "facts": [{"kind": "fact", "text": _event_text(events[kind])}
                  for kind in ("positive", "negative") if events[kind]],
        "counter_evidence": [],
        "triggers": [],
        "invalidations": [],
        "conflict": dict(conflict or {}),
        "gaps": [gap for gap in dict.fromkeys(gaps) if gap][:6],
        "signals": {},
    }
    positive_count = len(events["positive"])
    negative_count = len(events["negative"])
    if conflict:
        combined = [*events["positive"], *events["negative"]]
        horizon["basis"] = ([{"kind": "fact", "text": _event_text(combined)}]
                            if combined else [])
        horizon.update({
            "status": "insufficient_evidence", "direction": "",
            "direction_label": DIRECTION_LABELS["insufficient"], "confidence": "",
            "confidence_label": "", "confidence_basis": "",
            "reason": str(conflict.get("reason") or "短期事件证据存在冲突。"),
        })
        return horizon
    if not positive_count and not negative_count:
        horizon.update({
            "status": "insufficient_evidence", "direction": "",
            "direction_label": DIRECTION_LABELS["insufficient"], "confidence": "",
            "confidence_label": "", "confidence_basis": "",
            "reason": "本次可用证据中未检索到公司正式披露的短期事件，无法给出事件方向。",
        })
        return horizon
    if positive_count and not negative_count:
        direction, supporting, opposing = "bullish", positive_count, 0
    elif negative_count and not positive_count:
        direction, supporting, opposing = "bearish", negative_count, 0
    else:
        direction, supporting, opposing = "neutral", max(positive_count, negative_count), 1
    if direction == "bullish":
        basis_rows = events["positive"]
    elif direction == "bearish":
        basis_rows = events["negative"]
    else:
        basis_rows = [*events["positive"], *events["negative"]]
    horizon["basis"] = ([{"kind": "fact", "text": _event_text(basis_rows)}]
                        if basis_rows else [])
    if direction == "neutral":
        confidence = "low"
        confidence_basis = ("正面与负面事件同时存在，方向相互抵消，研究信心为低。")
    elif supporting >= 2 and opposing == 0:
        confidence = "high"
        confidence_basis = "存在两项或以上同向的公司正式披露事件，研究信心为高。"
    else:
        confidence = "medium"
        confidence_basis = "仅有一项公司正式披露的同向事件，研究信心为中。"
    if direction == "bullish":
        counter_rows = events["negative"]
    elif direction == "bearish":
        counter_rows = events["positive"]
    else:
        counter_rows = []
    counter = [{"kind": "fact", "text": _event_text([row]),
                "citation_ids": _sorted_citations([row.get("citation_id")]),
                "source": str(row.get("source") or ""),
                "source_class": "company"} for row in counter_rows]
    horizon.update({
        "status": "judged",
        "direction": direction,
        "direction_label": DIRECTION_LABELS[direction],
        "confidence": confidence,
        "confidence_label": CONFIDENCE_LABELS[confidence],
        "confidence_basis": confidence_basis,
        "counter_evidence": counter,
        "triggers": [SHORT_TERM_TRIGGERS[direction]] if direction in SHORT_TERM_TRIGGERS else [],
        "invalidations": ([SHORT_TERM_INVALIDATIONS[direction]]
                          if direction in SHORT_TERM_INVALIDATIONS else []),
        "reason": "",
    })
    return horizon


def _cycle_relation(long_term: Mapping[str, Any],
                    short_term: Mapping[str, Any]) -> dict[str, Any]:
    if long_term.get("status") != "judged" or short_term.get("status") != "judged":
        return {"status": "indeterminate",
                "text": "无法比较两个周期：至少一个周期的证据不足，已保留可用事实并省略其方向与信心。"}
    long_direction = str(long_term.get("direction") or "")
    short_direction = str(short_term.get("direction") or "")
    if long_direction != short_direction:
        if long_direction == "bullish" and short_direction == "bearish":
            headline = "短期利空与长期改善并存"
        elif long_direction == "bearish" and short_direction == "bullish":
            headline = "短期改善与长期走弱并存"
        else:
            headline = "两个周期的方向不一致"
        return {"status": "coexist",
                "text": (f"{headline}：中长期基本面方向为{DIRECTION_WORDS[long_direction]}，"
                         f"短期事件方向为{DIRECTION_WORDS[short_direction]}；"
                         "两个周期分属不同维度，不互相抵消，也不合并为单一评分。")}
    return {"status": "aligned",
            "text": (f"两个周期的方向一致，均为{DIRECTION_WORDS[long_direction]}；"
                     "仍分属不同维度，不合并为单一评分。")}


def analyze_judgment(company: str, cards: Iterable[Any], *, full_name: str = "",
                     stock_code: str = "", aliases: Iterable[str] = (), as_of: str = "",
                     ai_business: Any = None, market_analysis: Any = None,
                     industry_analysis: Any = None, financial_analysis: Any = None,
                     growth_analysis: Any = None,
                     valuation_analysis: Any = None) -> dict[str, Any] | None:
    """Synthesise the verified analyses into two conditional research judgments."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    cards = list(cards)
    long_term = _long_term_horizon(ai_business, industry_analysis, financial_analysis,
                                   growth_analysis)
    short_term = _short_term_horizon(company, cards, full_name=full_name, aliases=aliases,
                                     market=market_analysis)
    relation = _cycle_relation(long_term, short_term)
    gaps: list[str] = list(long_term.get("gaps") or []) + list(short_term.get("gaps") or [])
    if isinstance(valuation_analysis, Mapping):
        method = valuation_analysis.get("method") or {}
        value_range = valuation_analysis.get("range") or {}
        if method.get("status") == "not_applicable" or value_range.get("status") == "omitted":
            gaps.append("估值依据不完整，本节不据此给出方向或区间。")
    citations = _sorted_citations(
        [citation for item in [*(long_term.get("basis") or []),
                              *(long_term.get("facts") or []),
                              *(long_term.get("counter_evidence") or []),
                              *(short_term.get("basis") or []),
                              *(short_term.get("facts") or []),
                              *(short_term.get("counter_evidence") or [])]
         for citation in item.get("citation_ids") or []]
        + list((short_term.get("market_background") or {}).get("citation_ids") or []))
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "as_of": str(as_of or ""),
        "section_title": SECTION_TITLE,
        "horizons": {"long_term": long_term, "short_term": short_term},
        "cycle_relation": relation,
        "gaps": list(dict.fromkeys(gap for gap in gaps if gap))[:8],
        "method_note": METHOD_NOTE,
        "citation_ids": citations,
    }


def _citation_tail(item: Mapping[str, Any]) -> str:
    tail = "".join(f"[{citation}]" for citation in item.get("citation_ids") or [])
    source = str(item.get("source") or "").strip()
    if source:
        tail += f"（来源：{source}）"
    return tail


def _items_line(items: Iterable[Mapping[str, Any]]) -> str:
    kind_labels = {"fact": "事实", "calculation": "计算", "inference": "推断"}
    parts = []
    for item in items:
        text = str(item.get("text") or "").strip()
        text = text.rstrip("。；;，,")
        if not text:
            continue
        kind = str(item.get("kind") or "")
        label = f"（{kind_labels[kind]}）" if kind in kind_labels else ""
        parts.append(text + label + _citation_tail(item))
    return "；".join(parts)


def _horizon_head(horizon: Mapping[str, Any], lines: list[str], *,
                  show_basis: bool = True, show_conditions: bool = True) -> None:
    label = str(horizon.get("label") or "")
    lines.append(f"### {label}")
    lines.append("")
    if horizon.get("status") != "judged":
        lines.append("- 方向：证据不足；省略方向与研究信心。")
        lines.append(f"- 原因：{horizon.get('reason') or '关键证据缺失或冲突。'}")
        facts = _items_line(horizon.get("facts") or [])
        lines.append(f"- 保留的已核验事实：{facts}。" if facts
                     else "- 保留的已核验事实：本次可用证据不足以保留可核验事实。")
        for gap in list(horizon.get("gaps") or [])[:3]:
            lines.append(f"- 资料缺口：{gap}")
        lines.append("")
        return
    lines.append(f"- 方向：{horizon.get('direction_label')}；"
                 f"研究信心：{horizon.get('confidence_label')}。")
    lines.append(f"- 研究信心依据：{horizon.get('confidence_basis')}")
    if show_basis:
        basis = _items_line(horizon.get("basis") or [])
        lines.append(f"- 依据（事实/计算）：{basis}。"
                     if basis else "- 依据（事实/计算）：无可核验依据。")
        counter = _items_line(horizon.get("counter_evidence") or [])
        lines.append(f"- 反证：{counter}。" if counter
                     else "- 反证：本次可用证据中未检索到反证，不能据此认为不存在。")
    if show_conditions:
        lines.append(f"- 触发条件：{'；'.join(horizon.get('triggers') or [])}")
        lines.append(f"- 失效条件：{'；'.join(horizon.get('invalidations') or [])}")
    for gap in list(horizon.get("gaps") or [])[:3]:
        lines.append(f"- 资料缺口：{gap}")
    lines.append("")


def _render_short_term_extra(horizon: Mapping[str, Any], lines: list[str], *,
                             include_events: bool) -> None:
    events = horizon.get("events") or {}
    if include_events:
        for kind, label in (("positive", "正面事件"), ("negative", "负面事件")):
            rows = list(events.get(kind) or [])
            if not rows:
                continue
            lines.append(f"- 事实（公司正式披露的{label}）：{_event_text(rows)}。")
    leads = list(events.get("third_party") or [])
    if leads:
        lines.append(f"- 事件线索（第三方，不作为公司事实）：{_event_text(leads)}。")
    scenarios = horizon.get("scenarios") or {}
    for key, label in (("bullish", "偏多情景"), ("bearish", "偏空情景")):
        scenario = scenarios.get(key) or {}
        parts = [
            f"依据：{str(scenario.get('basis') or '').rstrip('。；;')}",
            f"触发条件：{str(scenario.get('triggers') or '').rstrip('。；;')}",
            f"反证：{str(scenario.get('counter_evidence') or '').rstrip('。；;')}",
            f"失效条件：{str(scenario.get('invalidations') or '').rstrip('。；;')}",
        ]
        lines.append(f"- {label}（条件性）：" + "；".join(parts) + "。")
    background = horizon.get("market_background") or {}
    lines.append(f"- 事件背景（事实）：{background.get('text')}")
    lines.append("")


def render_judgment_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible research conclusion and scenario section."""
    if not isinstance(analysis, Mapping):
        return ""
    lines = [SECTION_TITLE, "", INTRO, ""]
    horizons = analysis.get("horizons") or {}
    long_term = horizons.get("long_term") or {}
    short_term = horizons.get("short_term") or {}
    _horizon_head(long_term, lines)
    short_term_judged = short_term.get("status") == "judged"
    _horizon_head(short_term, lines, show_basis=not short_term_judged,
                  show_conditions=not short_term_judged)
    _render_short_term_extra(short_term, lines, include_events=short_term_judged)
    relation = analysis.get("cycle_relation") or {}
    lines.append("### 周期关系")
    lines.append("")
    lines.append(f"- {relation.get('text')}")
    lines.append("")
    lines.append(f"- 方法边界：{analysis.get('method_note') or METHOD_NOTE}")
    return "\n".join(lines).strip()


def append_judgment_section(answer: str, analysis: Mapping[str, Any] | None) -> str:
    section = render_judgment_section(analysis)
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


def strip_judgment_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored conclusion claims the deterministic synthesis cannot support."""
    del analysis  # The prohibitions apply whether or not the synthesis was built.
    value = str(answer or "")
    if not value.strip():
        return value, 0
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if any(pattern.search(piece) for _, pattern in JUDGMENT_MISLEADING):
                removed += 1
                continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed
