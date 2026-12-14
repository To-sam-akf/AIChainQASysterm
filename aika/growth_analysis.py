"""Deterministic competitive and growth analysis for a single stock.

The analysis links four stages from already selected, analysis-time eligible
evidence: demand from the deterministic industry prosperity analysis, orders
from company formal disclosure clauses, and revenue/profit from the
deterministic financial analysis. Every stage records its evidence and its
nature (fact or calculation); each link between two stages is an explicit
inference that only states the direction relation between verified facts and
never a causal proof. When industry demand rises but no company order evidence
exists the missing link is reported as a breakpoint instead of being guessed.
Competitive risks and counter-evidence are listed for company formal
disclosures and third-party leads separately. No cross-dimension score,
uncalibrated probability, target price or trade advice is produced.

Card accessors, company scoping, source classification, citation ordering and
the period/caliber helpers are reused from the existing analyses instead of
being re-implemented.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

from aika.ai_business import (RISK_TERMS, SOURCE_COMPANY,
                              _card_text, _citation, _citation_order,
                              _clause_negated, _clauses, _clean_clause,
                              _scope_cards, _sentences, _source_text,
                              classify_source)
from aika.industry_analysis import _caliber_text, _period_rank

SECTION_TITLE = "## 经营、竞争与成长"
STAGE_LABELS = {"demand": "需求", "order": "订单", "revenue": "收入", "profit": "利润"}
FINANCIAL_STAGES = (("revenue", "revenue", "收入"), ("net_profit", "profit", "利润"))
METHOD_NOTE = (
    "本节只使用分析时点前已公开的证据：需求来自机构统计的行业景气指标，订单来自公司正式披露，"
    "收入与利润来自确定性财务计算；联系（推断）只说明已核验事实之间的方向关系，不构成因果证明，"
    "也不生成跨维度评分、未经校准的概率、目标价或交易建议。")
INTRO = ("本节逐项列出需求、订单、收入和利润的证据，并区分事实、计算与推断；"
         "推断只说明已核验事实之间的方向关系，不构成因果证明。")

ORDER_TERMS = re.compile(
    r"在手订单|新签订单|订单量|订单金额|订单|中标通知书|中标|框架协议|"
    r"供货合同|销售合同|采购合同|批量供货|量产供货|批量交付|订单交付|交付订单")
COMPETITION_TERMS = re.compile(
    r"竞争|价格战|降价|市场份额|份额|客户集中|集中度|产能过剩|同质化|技术迭代|议价")
# Bare nouns such as 库存, 应收账款 and 毛利率 are not directional: a formal
# disclosure like "毛利率提升" is positive and must never be reported as
# counter-evidence. Only negative phrasings count.
COUNTER_TERMS = re.compile(
    r"下滑|下降|减少|回落|放缓|萎缩|不及预期|低于预期|承压|亏损|取消|退单|延迟|"
    r"流失|收窄|削减|减值|库存(?:积压|高企|上升|增加|过剩)|"
    r"应收账款(?:上升|增加|恶化)|毛利率(?:下降|下滑|承压|减少|收窄)")
# Model-authored claims that the deterministic chain cannot support. Each entry
# is one user-visible prohibition from the spec: uncalibrated probability, target
# price/trade advice, a cross-dimension score, and order growth rates that were
# never derived from an order series.
GROWTH_MISLEADING = (
    ("trade_advice", re.compile(
        r"建议(?:买入|卖出|持有|增持|减持|配置|加仓|减仓|建仓|清仓|关注)|"
        r"(?:买入|卖出|增持|减持)评级|目标价|止盈|止损|上涨空间|下跌空间")),
    ("probability", re.compile(
        r"(?:概率|胜率|可能性)[^。；;！？\n]{0,8}?\d+(?:\.\d+)?\s*[%％]|"
        r"\d+(?:\.\d+)?\s*[%％]\s*(?:的)?(?:概率|胜率)")),
    ("composite_score", re.compile(
        r"(?:综合|成长|竞争|总分)[^。；;！？\n]{0,10}?(?:评分|得分|总分|指数)"
        r"[^。；;！？\n]{0,8}?\d+(?:\.\d+)?\s*(?:分|点)")),
    ("order_growth", re.compile(
        r"订单[^。；;！？\n]{0,20}?(?:增长|上升|增加|提升|下降|减少)"
        r"[^。；;！？\n]{0,10}?\d+(?:\.\d+)?\s*[%％]")),
)


def _sorted_citations(values: Iterable[Any]) -> list[str]:
    return sorted({str(value or "").strip() for value in values if str(value or "").strip()},
                  key=_citation_order)


def _metric(analysis: Any, key: str) -> Mapping[str, Any] | None:
    if not isinstance(analysis, Mapping):
        return None
    for metric in analysis.get("metrics") or []:
        if str(metric.get("key") or "") == key:
            return metric
    return None


def _demand_stage(industry: Any) -> dict[str, Any]:
    stage: dict[str, Any] = {"stage": "demand", "label": STAGE_LABELS["demand"],
                             "kind": "fact", "status": "missing", "indicators": [],
                             "reason": "", "citations": []}
    if not isinstance(industry, Mapping):
        stage["reason"] = "缺少行业景气分析，无法确认需求方向。"
        return stage
    indicators: list[dict[str, Any]] = []
    directions: list[str] = []
    for indicator in industry.get("indicators") or []:
        comparison = indicator.get("comparison") or {}
        ordered = sorted(indicator.get("observations") or [],
                         key=lambda item: _period_rank(item.get("period_key") or {}))
        indicators.append({
            "name": str(indicator.get("name") or ""),
            "publisher": str(indicator.get("publisher") or ""),
            "caliber": _caliber_text(indicator.get("caliber") or {}),
            "status": str(comparison.get("status") or ""),
            "direction": str(comparison.get("direction") or ""),
            "direction_label": str(comparison.get("direction_label") or ""),
            "reason": str(comparison.get("reason") or ""),
            "observations": [{
                "period": item.get("period", ""),
                "value": item.get("value", ""),
                "citation_id": item.get("citation_id", ""),
                "source": item.get("source", ""),
            } for item in ordered],
        })
        if comparison.get("status") == "direction" and comparison.get("direction"):
            directions.append(str(comparison["direction"]))
    stage["indicators"] = indicators[:4]
    unique = set(directions)
    if len(unique) == 1:
        stage["status"] = unique.pop()
    elif len(unique) > 1:
        stage["status"] = "mixed"
        stage["reason"] = "多个行业景气指标方向不一致，无法给出单一需求方向。"
    elif indicators:
        stage["status"] = "no_direction"
        stage["reason"] = "行业景气指标只有单期或口径不可比，无法确认需求方向。"
    else:
        stage["reason"] = "缺少可核验的行业需求指标，无法确认需求方向。"
    stage["citations"] = _sorted_citations(
        row["citation_id"] for entry in stage["indicators"] for row in entry["observations"])
    return stage


def _order_clauses(text: str) -> list[str]:
    output: list[str] = []
    for sentence in _sentences(text):
        for clause in _clauses(sentence):
            if not ORDER_TERMS.search(clause) or _clause_negated(clause):
                continue
            if (RISK_TERMS.search(clause) or COUNTER_TERMS.search(clause)
                    or COMPETITION_TERMS.search(clause)):
                continue
            cleaned = _clean_clause(clause)
            if cleaned and cleaned not in output:
                output.append(cleaned)
    return output


def _append_unique(target: list[dict[str, Any]], item: dict[str, Any]) -> None:
    key = (item.get("text"), item.get("citation_id"))
    if key not in {(row.get("text"), row.get("citation_id")) for row in target}:
        target.append(item)


def _order_stage(company: str, cards: Iterable[Any], *, full_name: str = "",
                 aliases: Iterable[str] = ()) -> dict[str, Any]:
    formal: list[dict[str, Any]] = []
    leads: list[dict[str, Any]] = []
    for card in _scope_cards(cards, company, full_name, aliases):
        text = _card_text(card)
        if not text:
            continue
        source_class = classify_source(card)
        citation = _citation(card)
        source = _source_text(card)
        for clause in _order_clauses(text):
            item = {"text": clause, "citation_id": citation, "source": source,
                    "source_class": source_class}
            _append_unique(formal if source_class == SOURCE_COMPANY else leads, item)
    return {
        "stage": "order", "label": STAGE_LABELS["order"], "kind": "fact",
        "status": "evidence" if formal else "missing",
        "items": formal[:4], "third_party_leads": leads[:3],
        "citations": _sorted_citations(row["citation_id"] for row in [*formal, *leads]),
    }


def _risk_stage(company: str, cards: Iterable[Any], *, full_name: str = "",
                aliases: Iterable[str] = ()) -> dict[str, list[dict[str, Any]]]:
    competitive: list[dict[str, Any]] = []
    counter: list[dict[str, Any]] = []
    for card in _scope_cards(cards, company, full_name, aliases):
        text = _card_text(card)
        if not text:
            continue
        source_class = classify_source(card)
        citation = _citation(card)
        source = _source_text(card)
        for sentence in _sentences(text):
            for clause in _clauses(sentence):
                if _clause_negated(clause):
                    continue
                if not (RISK_TERMS.search(clause) or COUNTER_TERMS.search(clause)):
                    continue
                cleaned = _clean_clause(clause)
                if not cleaned:
                    continue
                item = {"text": cleaned, "citation_id": citation, "source": source,
                        "source_class": source_class}
                if COMPETITION_TERMS.search(clause):
                    _append_unique(competitive, item)
                else:
                    _append_unique(counter, item)
    return {"competitive_risks": competitive[:4], "counter_evidence": counter[:4]}


def _financial_stage(analysis: Any, metric_key: str, stage_key: str,
                     label: str) -> dict[str, Any]:
    stage: dict[str, Any] = {
        "stage": stage_key, "label": label, "kind": "calculation",
        "metric_key": metric_key,
        "status": "missing", "direction": "", "comparison": {}, "reason": "",
        "citations": [],
    }
    metric = _metric(analysis, metric_key)
    if metric is None:
        stage["reason"] = f"缺少可核验的{label}数据，无法计算同期变化。"
        return stage
    comparison = dict(metric.get("comparison") or {})
    stage["status"] = str(comparison.get("status") or "missing")
    stage["direction"] = str(comparison.get("direction") or "")
    stage["comparison"] = comparison
    stage["reason"] = str(comparison.get("reason") or "")
    stage["citations"] = list(comparison.get("citations") or [])
    return stage


def _add_link(links: list[dict[str, Any]], breakpoints: list[dict[str, Any]], source: str,
              target: str, status: str, statement: str = "", reason: str = "") -> None:
    links.append({"from": source, "to": target, "kind": "inference", "status": status,
                  "statement": statement, "reason": reason})
    if status == "breakpoint":
        breakpoints.append({"from": source, "to": target, "kind": "breakpoint",
                            "reason": reason or statement})


def _links(demand: Mapping[str, Any], order: Mapping[str, Any],
           revenue: Mapping[str, Any], profit: Mapping[str, Any]) -> tuple[
        list[dict[str, Any]], list[dict[str, Any]]]:
    links: list[dict[str, Any]] = []
    breakpoints: list[dict[str, Any]] = []
    demand_status = str(demand.get("status") or "missing")
    order_ok = order.get("status") == "evidence"
    revenue_status = str(revenue.get("status") or "missing")
    profit_status = str(profit.get("status") or "missing")
    revenue_direction = str(revenue.get("direction") or "")

    # 需求 → 订单：industry demand is a fact only when two comparable official
    # observations give a direction; company orders are a separate formal fact.
    if demand_status == "up" and order_ok:
        _add_link(links, breakpoints, "demand", "order", "linked",
                  statement=("行业需求指标上升，且公司正式披露存在订单证据；两个已核验事实"
                             "方向一致，但不构成需求转化为订单的因果证明。"))
    elif demand_status == "up" and not order_ok:
        _add_link(links, breakpoints, "demand", "order", "breakpoint", reason=(
            "行业需求上升但缺少公司订单证据，无法确认需求传导至订单；"
            "待验证：新签订单、在手订单、中标或供货合同。"))
    elif demand_status == "down" and order_ok:
        _add_link(links, breakpoints, "demand", "order", "breakpoint", reason=(
            "行业需求指标下降与公司订单证据方向不一致，不能确认订单增长来源。"))
    elif demand_status == "down":
        _add_link(links, breakpoints, "demand", "order", "breakpoint", reason=(
            "行业需求下降且缺少公司订单证据，无法确认需求与订单的关系。"))
    elif demand_status == "flat":
        _add_link(links, breakpoints, "demand", "order", "unconfirmed", reason=(
            "行业需求指标持平，需求未显示增量，无法确认其与公司订单的关系。"))
    else:
        _add_link(links, breakpoints, "demand", "order", "unconfirmed", reason=(
            f"需求方向未确认（{demand.get('reason') or '缺少可用指标'}），"
            "无法建立行业需求与公司订单的联系。"))

    # 订单 → 收入：a formal order fact can only be linked to a computed revenue
    # direction, never turned into a causal explanation of the revenue change.
    if revenue_status == "computed":
        if order_ok and revenue_direction == "增长":
            _add_link(links, breakpoints, "order", "revenue", "linked",
                      statement=("公司订单证据与收入同期增长同时成立；公开证据无法确认"
                                 "收入增量全部来自这些订单。"))
        elif order_ok and revenue_direction == "下降":
            _add_link(links, breakpoints, "order", "revenue", "breakpoint", reason=(
                "存在公司订单证据但收入同期下降，订单未在收入端体现，"
                "需核验收入确认口径或订单执行。"))
        elif order_ok:
            _add_link(links, breakpoints, "order", "revenue", "breakpoint", reason=(
                "存在公司订单证据但收入同期持平，收入端尚未体现订单增量。"))
        elif revenue_direction == "增长":
            _add_link(links, breakpoints, "order", "revenue", "breakpoint", reason=(
                "收入同期增长但缺少公司订单证据支撑，收入增长的来源待验证。"))
        else:
            _add_link(links, breakpoints, "order", "revenue", "unconfirmed", reason=(
                f"收入同期{revenue_direction or '方向未确认'}且缺少公司订单证据，"
                "无法确认订单与收入的关系。"))
    else:
        reason = (f"缺少可复算的收入同期变化（{revenue.get('reason') or '数据不足'}），"
                  "无法确认订单是否转化为收入。")
        status = "breakpoint" if order_ok else "unconfirmed"
        _add_link(links, breakpoints, "order", "revenue", status, reason=reason)

    # 收入 → 利润：a same-direction pair is a consistency fact, a divergence is a
    # counter-signal about growth quality; neither proves causation.
    if revenue_status == "computed" and profit_status == "computed":
        profit_direction = str(profit.get("direction") or "")
        if revenue_direction == profit_direction:
            _add_link(links, breakpoints, "revenue", "profit", "linked",
                      statement=(f"收入与利润同期均为{revenue_direction}，方向一致；"
                                 "不能仅据此确认利润变化来自收入变化。"))
        elif revenue_direction == "增长" and profit_direction == "下降":
            _add_link(links, breakpoints, "revenue", "profit", "breakpoint", reason=(
                "收入同期增长而利润同期下降，收入未同步转化为利润，利润端存在反向证据。"))
        elif revenue_direction == "下降" and profit_direction == "增长":
            _add_link(links, breakpoints, "revenue", "profit", "breakpoint", reason=(
                "收入同期下降而利润同期增长，利润变化不能由收入变化解释。"))
        else:
            _add_link(links, breakpoints, "revenue", "profit", "breakpoint", reason=(
                f"收入同期{revenue_direction or '方向未确认'}而利润同期"
                f"{profit_direction or '方向未确认'}，收入与利润方向不一致，未确认收入转化为利润。"))
    else:
        _add_link(links, breakpoints, "revenue", "profit", "breakpoint", reason=(
            f"缺少可复算的利润同期变化（{profit.get('reason') or '数据不足'}），"
            "无法确认收入是否转化为利润。"))
    return links, breakpoints


def _gaps(chain: Iterable[Mapping[str, Any]], risks: Mapping[str, Any]) -> list[str]:
    gaps: list[str] = []
    demand, order, revenue, profit = list(chain)
    if demand.get("status") not in {"up", "down", "flat"}:
        gaps.append(str(demand.get("reason") or "缺少可核验的行业需求方向。"))
    if order.get("status") != "evidence":
        if order.get("third_party_leads"):
            gaps.append("订单证据仅有第三方线索，未经公司正式披露确认。")
        else:
            gaps.append("缺少公司正式披露的订单证据，需求传导至订单的环节无法确认。")
    for stage in (revenue, profit):
        if stage.get("status") != "computed":
            gaps.append(f"缺少可复算的{stage.get('label')}同期变化"
                        f"（{stage.get('reason') or '数据不足'}）。")
    if not risks.get("competitive_risks") and not risks.get("counter_evidence"):
        gaps.append("本次可用证据中未检索到竞争或反向证据披露，不能据此认为不存在。")
    return list(dict.fromkeys(gaps))[:8]


def analyze_growth(company: str, cards: Iterable[Any], *, full_name: str = "",
                   stock_code: str = "", aliases: Iterable[str] = (),
                   industry_analysis: Any = None,
                   financial_analysis: Any = None) -> dict[str, Any] | None:
    """Link demand, orders, revenue and profit from eligible evidence."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    cards = list(cards)
    chain = [
        _demand_stage(industry_analysis),
        _order_stage(company, cards, full_name=full_name, aliases=aliases),
        *[_financial_stage(financial_analysis, *spec) for spec in FINANCIAL_STAGES],
    ]
    links, breakpoints = _links(*chain)
    risks = _risk_stage(company, cards, full_name=full_name, aliases=aliases)
    touched = (list(risks["competitive_risks"]) + list(risks["counter_evidence"])
               + list(chain[1].get("third_party_leads") or []))
    citations = _sorted_citations(
        [citation for stage in chain for citation in stage.get("citations") or []]
        + [row.get("citation_id") for row in touched])
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "section_title": SECTION_TITLE,
        "chain": chain,
        "links": links,
        "breakpoints": breakpoints,
        "competitive_risks": risks["competitive_risks"],
        "counter_evidence": risks["counter_evidence"],
        "third_party_order_leads": chain[1].get("third_party_leads") or [],
        "gaps": _gaps(chain, risks),
        "method_note": METHOD_NOTE,
        "citation_ids": citations,
    }


def _observation_text(observations: Iterable[Mapping[str, Any]]) -> str:
    parts, sources = [], []
    for item in observations:
        part = f"{item.get('period') or '所属期未标注'} {item.get('value') or ''}".strip()
        citation = str(item.get("citation_id") or "").strip()
        if citation:
            part += f" [{citation}]"
        parts.append(part)
        source = str(item.get("source") or "").strip()
        if source and source not in sources:
            sources.append(source)
    text = "；".join(parts)
    if sources:
        text += "（来源：" + "、".join(sources) + "）"
    return text


def _demand_lines(stage: Mapping[str, Any]) -> list[str]:
    lines = []
    for indicator in list(stage.get("indicators") or [])[:2]:
        status = str(indicator.get("status") or "")
        label = str(indicator.get("direction_label") or "")
        if status == "direction" and label:
            state = f"{label}（同指标、同发布机构、同统计口径）"
        else:
            state = f"未给出方向（{indicator.get('reason') or '单期或口径不可比'}）"
        head = (f"- 需求（事实）：行业景气指标“{indicator.get('name')}”{state}"
                f"；发布机构：{indicator.get('publisher') or '未标注'}"
                f"；统计口径：{indicator.get('caliber') or '未标注'}。")
        lines.append(head + f"期间与可比值：{_observation_text(indicator.get('observations') or [])}。")
    if not lines:
        lines.append(f"- 需求（事实）：{stage.get('reason') or '缺少可核验的行业需求指标，无法确认需求方向。'}")
    return lines


def _financial_line(stage: Mapping[str, Any]) -> str:
    label = str(stage.get("label") or "")
    comparison = stage.get("comparison") or {}
    status = str(comparison.get("status") or stage.get("status") or "missing")
    citations = list(comparison.get("citations") or [])
    refs = "".join(f"[{citation}]" for citation in citations)
    if status == "computed":
        prior, current = comparison.get("prior") or {}, comparison.get("current") or {}
        prior_period = prior.get("period") or "所属期未标注"
        current_period = current.get("period") or "所属期未标注"
        prior_display = comparison.get("prior_display") or prior.get("raw", "")
        current_display = comparison.get("current_display") or current.get("raw", "")
        sources = []
        for item in (prior, current):
            source = str(item.get("source") or "").strip()
            if source and source not in sources:
                sources.append(source)
        tail = f" {refs}" if refs else ""
        if sources:
            tail += "（来源：" + "、".join(sources) + "）"
        return (f"- {label}（计算）：{prior_period} {prior_display} → {current_period} "
                f"{current_display}，同期方向：{comparison.get('direction') or '未计算'}"
                f"（公式与复算见“财务与确定性计算”小节）。{tail}")
    if status == "single":
        value = comparison.get("value") or {}
        period = value.get("period") or "所属期未标注"
        tail = f" [{value.get('citation_id')}]" if value.get("citation_id") else ""
        return (f"- {label}（计算）：{period} {value.get('raw', '')}；"
                f"缺少可比上期数据，未计算同期变化。{tail}")
    if status == "conflict":
        period = comparison.get("period") or "所属期未标注"
        values = comparison.get("values") or []
        shown = "；".join(str(item.get("raw", "")) for item in values[:2])
        return (f"- {label}（计算）：{period} {shown}；存在不同数值，未计算同期变化。")
    if status in {"not_comparable", "missing_period", "zero_denominator"}:
        return f"- {label}（计算）：{comparison.get('reason') or '缺少可比数据，未计算同期变化。'}"
    return f"- {label}（计算）：缺少可核验的{label}数据，未计算同期变化。"


def _risk_lines(analysis: Mapping[str, Any]) -> list[str]:
    lines = []
    for kind, label in (("competitive_risks", "竞争风险"), ("counter_evidence", "反向证据")):
        for item in list(analysis.get(kind) or [])[:3]:
            origin = "公司正式披露" if item.get("source_class") == SOURCE_COMPANY else "第三方线索，不作为公司事实"
            citation = str(item.get("citation_id") or "").strip()
            source = str(item.get("source") or "").strip()
            tail = f" [{citation}]" if citation else ""
            if source:
                tail += f"（来源：{source}）"
            lines.append(f"- {label}（{origin}）：{item.get('text')}{tail}。")
    if not lines:
        lines.append("- 竞争与反向证据：本次可用证据中未检索到相关披露，不能据此认为不存在。")
    return lines


def render_growth_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible section under company research."""
    if not isinstance(analysis, Mapping):
        return ""
    lines = [SECTION_TITLE, "", INTRO, ""]
    chain = list(analysis.get("chain") or [])
    if chain:
        lines.extend(_demand_lines(chain[0]))
        order = chain[1]
        if order.get("items"):
            lines.append(_order_line(list(order.get("items") or [])[:2]))
        else:
            lines.append("- 订单（事实）：缺少公司正式披露的订单证据。")
        for item in list(order.get("third_party_leads") or [])[:2]:
            citation = str(item.get("citation_id") or "").strip()
            source = str(item.get("source") or "").strip()
            tail = f" [{citation}]" if citation else ""
            if source:
                tail += f"（来源：{source}）"
            lines.append(f"- 订单（第三方线索，不作为公司事实）：{item.get('text')}{tail}。")
        lines.append(_financial_line(chain[2]))
        lines.append(_financial_line(chain[3]))
    lines.append("")
    lines.append("联系（推断）：")
    for link in list(analysis.get("links") or []):
        source = STAGE_LABELS.get(str(link.get("from")), str(link.get("from")))
        target = STAGE_LABELS.get(str(link.get("to")), str(link.get("to")))
        status = str(link.get("status") or "")
        if status == "linked":
            lines.append(f"- {source} → {target}（推断，方向一致）：{link.get('statement')}")
        elif status == "breakpoint":
            lines.append(f"- {source} → {target}（推断，断点）：详见下方“断点与增长限制”。")
        else:
            lines.append(f"- {source} → {target}（推断，未确认）：{link.get('reason')}")
    breakpoints = list(analysis.get("breakpoints") or [])
    if breakpoints:
        lines.append("")
        lines.append("断点与增长限制：")
        for item in breakpoints[:4]:
            lines.append(f"- {item.get('reason')}")
    lines.append("")
    lines.append("竞争与成长依据（事实/计算，不构成优势或方向结论）：")
    lines.append(_support_summary(analysis))
    lines.extend(_risk_lines(analysis))
    for gap in list(analysis.get("gaps") or [])[:4]:
        lines.append(f"- 资料缺口：{gap}")
    lines.append(f"- 方法边界：{analysis.get('method_note') or METHOD_NOTE}")
    return "\n".join(lines).strip()


def _support_summary(analysis: Mapping[str, Any]) -> str:
    chain = list(analysis.get("chain") or [])
    parts = []
    if len(chain) > 1 and chain[1].get("items"):
        parts.append("公司正式披露存在订单证据")
    for stage in chain[2:]:
        if stage.get("status") == "computed":
            parts.append(f"{stage.get('label')}同期{stage.get('direction')}")
    if not parts:
        return "- 本次可用证据不足以确认需求、订单、收入或利润之间的已核验联系。"
    return "- " + "；".join(parts) + "。"


def _order_line(items: Iterable[Mapping[str, Any]]) -> str:
    parts, citations, sources = [], [], []
    for item in items:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        parts.append(text)
        citation = str(item.get("citation_id") or "").strip()
        if citation and citation not in citations:
            citations.append(citation)
        source = str(item.get("source") or "").strip()
        if source and source not in sources:
            sources.append(source)
    tail = "".join(f"[{citation}]" for citation in citations)
    if sources:
        tail += "（来源：" + "、".join(sources) + "）"
    return f"- 订单（事实）：公司正式披露：{'；'.join(parts)}{(' ' + tail) if tail else ''}。"


def append_growth_section(answer: str, analysis: Mapping[str, Any] | None) -> str:
    section = render_growth_section(analysis)
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


def strip_growth_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored claims the deterministic growth chain cannot support."""
    del analysis  # The prohibitions apply whether or not evidence was found.
    value = str(answer or "")
    if not value.strip():
        return value, 0
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if any(pattern.search(piece) for _, pattern in GROWTH_MISLEADING):
                removed += 1
                continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed
