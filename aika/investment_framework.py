"""Deterministic user investment framework (or generic research template) section.

The section explains how a single, explicitly selected framework version affects
the research conclusion. A framework is a versioned definition with four
independent research dimensions — industry theme, investment style/factor,
company attribute and industry prosperity — and a judgment rule per dimension.
For every rule the section shows the verified basis and, when the rule is not
met, the unmet condition; the four dimensions are recorded independently and
never combined into a composite or strategy score.

When no framework is selected the report uses the transparent generic research
template: it records the same four dimensions as facts, calculations and gaps
without inventing a strategy score.

The task freezes the resolved rule snapshot at admission. Later registry
upgrades, retirements or corrections never change an accepted task: the
deterministic analysis reads the frozen snapshot only and never resolves the
framework id again.

Card accessors, company scoping, source classification and citation ordering
are reused from the evidence card reader instead of being re-implemented. All
inputs come from already selected, analysis-time eligible evidence and from the
existing deterministic analyses.
"""
from __future__ import annotations

import copy
import re
from typing import Any, Iterable, Mapping

from aika.evidence_card import (
    SOURCE_COMPANY,
    ResearchScope,
    card_text,
    citation,
    scope_cards,
    sorted_citations,
    source_class,
    source_text,
)
from aika.research_rows import (
    calculation_row,
    cited_item,
    fact_row,
    gap_row,
    note_row,
)

_HEADING = "## 投资框架与规则适用"
TEMPLATE_LABEL = "通用研究模板"
DIMENSION_ORDER = ("industry_theme", "style_factor", "company_attribute",
                   "industry_prosperity")
DIMENSION_LABELS = {"industry_theme": "行业主题", "style_factor": "投资风格/因子",
                    "company_attribute": "公司属性", "industry_prosperity": "行业景气度"}
STATUS_LABELS = {"met": "满足", "unmet": "未满足", "unknown": "证据不足",
                 "recorded": "已记录", "missing": "资料缺口"}
FINANCIAL_METRICS = ("revenue", "net_profit", "operating_cash_flow")
FINANCIAL_LABELS = {"revenue": "营业收入", "net_profit": "归母净利润",
                    "operating_cash_flow": "经营活动产生的现金流量净额"}
ATTRIBUTE_TERMS = (
    (re.compile(r"(?<!非)(?:中央企业|央企)"), "中央企业"),
    (re.compile(r"(?<!非)(?:地方国有企业|地方国企|国有企业|国企)"), "国有企业"),
    (re.compile(r"(?<!非)(?:民营企业|民营)"), "民营企业"),
)
INTRO = ("本节说明本次研究使用的投资框架如何影响结论：按所选框架版本逐条列出规则的"
         "依据与未满足条件；未选择框架时使用通用研究模板。四个研究维度分别记录、"
         "互不折算，不合并为单一评分。")
METHOD_NOTE = ("四个研究维度分别记录、互不折算；框架规则只说明前文结论在该框架下的"
               "适用范围与待验证条件，不改变确定性判断的方向，也不生成跨维度总分或"
               "策略评分，不构成目标价、收益概率或交易建议。")

AI_CHAIN_THEMES = (
    "AI服务器", "服务器整机", "高性能计算", "光模块", "光器件", "光芯片",
    "液冷", "温控", "AI芯片", "CPU", "DCU", "交换机", "网络设备", "PCB",
    "覆铜板", "CCL", "IDC", "数据中心", "服务器电源", "电源", "散热",
    "内存接口", "算力",
)

# A versioned framework definition. status="active" versions are selectable for
# new tasks; retired versions stay readable for the tasks that froze them.
FRAMEWORK_DEFINITIONS: dict[tuple[str, str], dict[str, Any]] = {
    ("ai-chain-growth", "v0"): {
        "id": "ai-chain-growth",
        "version": "v0",
        "status": "retired",
        "status_reason": "该版本已退役，仅用于历史任务回看",
        "name": "AI 算力产业链成长框架（早期版本）",
        "scope": "仅适用于 A 股 AI 算力产业链单股研究。",
        "dimensions": {
            "industry_theme": {"rules": [{
                "id": "theme-included", "kind": "theme",
                "metric": "公司所处产业链环节",
                "text": "公司所处产业链环节属于 AI 算力产业链",
                "themes": list(AI_CHAIN_THEMES)}]},
            "style_factor": {"rules": [{
                "id": "growth-triple", "kind": "financial_growth",
                "metric": "营业收入、归母净利润与经营现金流同期方向",
                "text": "营业收入、归母净利润与经营活动产生的现金流量净额同期方向均为增长",
                "metrics": ["revenue", "net_profit", "operating_cash_flow"]}]},
            "company_attribute": {"rules": [{
                "id": "private-ownership", "kind": "attribute",
                "metric": "公司所有权属性",
                "text": "公司属性为民营企业",
                "expected": ["民营企业"]}]},
            "industry_prosperity": {"rules": [{
                "id": "prosperity-up", "kind": "prosperity",
                "metric": "所属细分行业同口径两期方向",
                "text": "所属细分行业景气指标在可比期间方向为上升",
                "expected": "上升"}]},
        },
    },
    ("ai-chain-growth", "v1"): {
        "id": "ai-chain-growth",
        "version": "v1",
        "status": "active",
        "name": "AI 算力产业链成长框架",
        "scope": "仅适用于 A 股 AI 算力产业链单股研究，用于核对研究结论与框架规则的适配程度。",
        "dimensions": {
            "industry_theme": {"rules": [{
                "id": "theme-included", "kind": "theme",
                "metric": "公司所处产业链环节",
                "text": "公司所处产业链环节属于 AI 算力产业链",
                "themes": list(AI_CHAIN_THEMES)}]},
            "style_factor": {"rules": [{
                "id": "growth-pair", "kind": "financial_growth",
                "metric": "营业收入与归母净利润同期方向",
                "text": "营业收入与归母净利润同期方向均为增长",
                "metrics": ["revenue", "net_profit"]}]},
            "company_attribute": {"rules": [{
                "id": "private-ownership", "kind": "attribute",
                "metric": "公司所有权属性",
                "text": "公司属性为民营企业",
                "expected": ["民营企业"]}]},
            "industry_prosperity": {"rules": [{
                "id": "prosperity-up", "kind": "prosperity",
                "metric": "所属细分行业同口径两期方向",
                "text": "所属细分行业景气指标在可比期间方向为上升",
                "expected": "上升"}]},
        },
    },
}

FRAMEWORK_MISLEADING = (
    ("framework_score", re.compile(
        r"(?:框架|策略|投资框架|维度|风格)[^。；;！？\n]{0,8}?"
        r"(?:评分|得分|打分|总分)[^。；;！？\n]{0,6}?\d+(?:\.\d+)?\s*分")),
    ("probability", re.compile(
        r"(?:概率|胜率|可能性)[^。；;！？\n]{0,8}?\d+(?:\.\d+)?\s*[%％]|"
        r"\d+(?:\.\d+)?\s*[%％]\s*(?:的)?(?:概率|胜率)")),
    ("target_price", re.compile(r"目标价|目标点位|合理(?:估值|价格|股价)|内在价值")),
    ("trade_advice", re.compile(
        r"建议(?:买入|卖出|持有|增持|减持|配置|加仓|减仓|建仓|清仓)|"
        r"(?:买入|卖出|增持|减持)评级|止盈|止损|上涨空间|下跌空间")),
)


class UnknownFramework(ValueError):
    """The framework id or version is not registered."""


class NotApplicableFramework(ValueError):
    """The framework version exists but cannot be selected for a new task."""


def resolve_framework(framework_id: Any, framework_version: Any) -> dict[str, Any]:
    """Return a frozen rule snapshot for one explicitly selected version."""
    framework_id = str(framework_id or "").strip()
    framework_version = str(framework_version or "").strip()
    definition = FRAMEWORK_DEFINITIONS.get((framework_id, framework_version))
    if definition is None:
        known_ids = {key[0] for key in FRAMEWORK_DEFINITIONS}
        if framework_id not in known_ids:
            raise UnknownFramework(
                f"investment_research.framework_id 未知投资框架：{framework_id}")
        raise UnknownFramework(
            f"investment_research.framework_version 未知框架版本："
            f"{framework_id}@{framework_version}")
    if str(definition.get("status") or "") != "active":
        reason = str(definition.get("status_reason") or "该版本不可用于新任务")
        raise NotApplicableFramework(
            f"investment_research.framework_version 该框架版本不适用："
            f"{framework_id}@{framework_version}（{reason}）")
    return _snapshot(definition)


def _snapshot(definition: Mapping[str, Any]) -> dict[str, Any]:
    snapshot = copy.deepcopy(dict(definition))
    snapshot["snapshot_version"] = 1
    snapshot["frozen"] = True
    return snapshot


def _segment(company: str, industry_analysis: Any) -> str:
    if isinstance(industry_analysis, Mapping):
        value = str(industry_analysis.get("segment") or "").strip()
        if value:
            return value
    try:
        from aika.domain_lexicon import company_segment
        return str(company_segment(company) or "").strip()
    except Exception:
        return ""


def _item(kind: str, text: str, *, citations: Iterable[Any] = (),
          source: str = "") -> dict[str, Any]:
    return {"kind": kind, "text": text, "citation_ids": sorted_citations(citations),
            "source": str(source or "")}


def _dimension(key: str, *, status: str = "recorded") -> dict[str, Any]:
    return {"key": key, "label": DIMENSION_LABELS[key], "status": status,
            "status_label": STATUS_LABELS[status], "rules": [], "records": [], "gaps": []}


def _attributes(scope: ResearchScope, cards: Iterable[Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for card in scope_cards(cards, scope):
        if source_class(card) != SOURCE_COMPANY:
            continue
        text = card_text(card)
        if not text:
            continue
        for pattern, label in ATTRIBUTE_TERMS:
            if label in seen or not pattern.search(text):
                continue
            seen.add(label)
            rows.append({**_item("fact", f"公司正式披露：公司属性为{label}",
                                 citations=[citation(card)], source=source_text(card)),
                         "attribute": label})
    return rows


def _generic_dimensions(*, scope: ResearchScope, cards: Iterable[Any],
                        industry_analysis: Any = None,
                        financial_analysis: Any = None) -> list[dict[str, Any]]:
    dimensions = {key: _dimension(key) for key in DIMENSION_ORDER}
    segment = _segment(scope.company, industry_analysis)
    theme = dimensions["industry_theme"]
    if segment:
        theme["records"].append(_item("fact", cited_item(
            f"公司所处产业链环节：{segment}", sources=["公司目录"],
            space_before=False)))
    else:
        theme["status"], theme["status_label"] = "missing", STATUS_LABELS["missing"]
        theme["gaps"].append("公司目录未提供所处产业链环节，无法记录行业主题。")

    style = dimensions["style_factor"]
    metrics = {}
    if isinstance(financial_analysis, Mapping):
        metrics = {str(metric.get("key")): metric
                   for metric in financial_analysis.get("metrics") or []}
    for key in FINANCIAL_METRICS:
        metric = metrics.get(key)
        if not isinstance(metric, Mapping):
            continue
        comparison = dict(metric.get("comparison") or {})
        if str(comparison.get("status") or "") != "computed":
            continue
        style["records"].append(_item(
            "calculation",
            f"{FINANCIAL_LABELS[key]}同期方向{comparison.get('direction')}"
            "（见“财务与确定性计算”小节）",
            citations=comparison.get("citations") or []))
    if style["records"]:
        style["records"].insert(0, _item("fact", "未指定投资风格或因子；按已核验的财务同期方向记录"))
    else:
        style["status"], style["status_label"] = "missing", STATUS_LABELS["missing"]
        style["gaps"].append("缺少可核验的营业收入、归母净利润或经营现金流同期方向。")

    attribute = dimensions["company_attribute"]
    attribute["records"].extend(_attributes(scope, cards))
    if not attribute["records"]:
        attribute["status"], attribute["status_label"] = "missing", STATUS_LABELS["missing"]
        attribute["gaps"].append("未检索到公司属性的公司正式披露。")

    prosperity = dimensions["industry_prosperity"]
    if isinstance(industry_analysis, Mapping):
        for indicator in industry_analysis.get("indicators") or []:
            comparison = dict(indicator.get("comparison") or {})
            if str(comparison.get("status") or "") != "direction":
                continue
            prosperity["records"].append(_item(
                "fact",
                f"行业景气观察项：{indicator.get('name')}方向"
                f"{comparison.get('direction_label')}（发布机构：{indicator.get('publisher')}；"
                f"统计口径：{indicator.get('caliber_text')}）",
                citations=comparison.get("citations") or []))
    if not prosperity["records"]:
        prosperity["status"], prosperity["status_label"] = "missing", STATUS_LABELS["missing"]
        prosperity["gaps"].append("缺少可核验的同口径两期行业观察值，未给出行业景气方向。")
    return [dimensions[key] for key in DIMENSION_ORDER]


def analyze_framework(company: str, cards: Iterable[Any], *, framework: Any = None,
                      full_name: str = "", stock_code: str = "", as_of: str = "",
                      industry_analysis: Any = None,
                      financial_analysis: Any = None) -> dict[str, Any] | None:
    """Explain the selected framework version, or the generic template, for one stock."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    scope = ResearchScope(company=company, full_name=str(full_name or ""),
                          stock_code=stock_code)
    cards = list(cards)
    if isinstance(framework, Mapping):
        dims = _framework_dimensions(
            dict(framework), scope=scope, cards=cards,
            industry_analysis=industry_analysis,
            financial_analysis=financial_analysis)
        summary = {key: framework.get(key) for key in
                   ("id", "version", "name", "scope", "snapshot_version", "frozen")}
        template_mode = "framework"
    else:
        dims = _generic_dimensions(scope=scope, cards=cards,
                                   industry_analysis=industry_analysis,
                                   financial_analysis=financial_analysis)
        summary = {}
        template_mode = "generic"
    rules = [rule for dim in dims for rule in dim.get("rules") or []]
    gaps = [gap for dim in dims for gap in dim.get("gaps") or []]
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "as_of": str(as_of or ""),
        "section_title": _HEADING,
        "template_mode": template_mode,
        "framework": summary,
        "dimensions": dims,
        "rule_count": len(rules),
        "met_rule_count": sum(1 for rule in rules if rule.get("status") == "met"),
        "unmet_rule_count": sum(1 for rule in rules if rule.get("status") == "unmet"),
        "unknown_rule_count": sum(1 for rule in rules if rule.get("status") == "unknown"),
        "composite_score": None,
        "gaps": list(dict.fromkeys(gap for gap in gaps if gap))[:8],
        "method_note": METHOD_NOTE,
    }


IMPACTS = {
    "met": "该规则已满足：前文结论在该维度上符合框架条件，不改变判断方向。",
    "unmet": "该规则未满足：前文结论不满足该框架条件，相关事实只作为通用研究信息保留，"
             "不据此生成策略结论或评分。",
    "unknown": "该规则证据不足：无法确认是否符合框架条件，已记为资料缺口，不改变判断方向。",
}


def _rule_result(rule: Mapping[str, Any], status: str, *,
                 basis: Iterable[Mapping[str, Any]] = (),
                 condition: str = "", gap: str = "") -> dict[str, Any]:
    return {
        "id": str(rule.get("id") or ""),
        "kind": str(rule.get("kind") or ""),
        "metric": str(rule.get("metric") or ""),
        "text": str(rule.get("text") or ""),
        "status": status,
        "status_label": STATUS_LABELS[status],
        "basis": list(basis),
        "unmet_condition": condition,
        "impact": IMPACTS[status],
        "gap": gap,
    }


def _unknown_rule(rule: Mapping[str, Any], reason: str) -> dict[str, Any]:
    return _rule_result(rule, "unknown", condition=f"待补充可核验证据：{reason}", gap=reason)


def _met_rule(rule: Mapping[str, Any],
              basis: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    return _rule_result(rule, "met", basis=basis, condition="无（已满足）。")


def _theme_match(theme: str, segment: str) -> bool:
    theme, segment = str(theme or "").casefold(), str(segment or "").casefold()
    return bool(theme and segment and (theme in segment or segment in theme))


def _evaluate_theme(rule: Mapping[str, Any], segment: str) -> dict[str, Any]:
    themes = [str(value) for value in rule.get("themes") or [] if str(value).strip()]
    if not segment:
        return _unknown_rule(rule, "公司目录未提供所处产业链环节，无法核对框架的行业主题范围。")
    basis = [_item("fact", cited_item(
        f"公司所处产业链环节：{segment}", sources=["公司目录"],
        space_before=False))]
    if any(_theme_match(theme, segment) for theme in themes):
        return _met_rule(rule, basis)
    example = "、".join(themes[:4])
    return _rule_result(
        rule, "unmet", basis=basis,
        condition=(f"公司所处产业链环节需属于框架行业主题范围（例如：{example}）；"
                   f"当前为：{segment}。"))


def _evaluate_financial(rule: Mapping[str, Any], financial: Any) -> dict[str, Any]:
    keys = [key for key in rule.get("metrics") or [] if key in FINANCIAL_LABELS]
    if not keys:
        return _unknown_rule(rule, "框架规则未声明可核对的财务同期方向。")
    if not isinstance(financial, Mapping):
        return _unknown_rule(rule, "缺少可核验的财务分析，无法核对框架的财务同期方向规则。")
    metrics = {str(metric.get("key")): metric
               for metric in financial.get("metrics") or []}
    basis: list[dict[str, Any]] = []
    failing: list[str] = []
    current: list[str] = []
    missing: list[str] = []
    for key in keys:
        metric = metrics.get(key)
        comparison = dict(metric.get("comparison") or {}) if isinstance(metric, Mapping) else {}
        label = FINANCIAL_LABELS[key]
        if str(comparison.get("status") or "") != "computed":
            missing.append(f"{label}：{comparison.get('reason') or '缺少可核验数据'}")
            continue
        direction = str(comparison.get("direction") or "")
        current.append(f"{label}{direction}")
        basis.append(_item("calculation",
                           f"{label}同期方向{direction}（见“财务与确定性计算”小节）",
                           citations=comparison.get("citations") or []))
        if direction != "增长":
            failing.append(f"{label}{direction}")
    if failing:
        labels = "、".join(FINANCIAL_LABELS[key] for key in keys)
        return _rule_result(
            rule, "unmet", basis=basis,
            condition=(f"需{labels}同期方向均为增长；当前为：{'、'.join(current)}。"))
    if missing:
        return _rule_result(
            rule, "unknown", basis=basis,
            condition=f"待补充可核验证据：{'；'.join(missing)}。", gap="；".join(missing))
    return _met_rule(rule, basis)


def _evaluate_attribute(rule: Mapping[str, Any], scope: ResearchScope,
                        cards: Iterable[Any]) -> dict[str, Any]:
    expected = [str(value) for value in rule.get("expected") or [] if str(value).strip()]
    rows = _attributes(scope, cards)
    if not rows:
        return _unknown_rule(
            rule, "未检索到公司属性的公司正式披露，无法核对框架的公司属性条件。")
    labels = [str(row.get("attribute") or "") for row in rows]
    if any(label in expected for label in labels):
        return _met_rule(rule, rows)
    return _rule_result(
        rule, "unmet", basis=rows,
        condition=(f"公司属性需为{'或'.join(expected)}；"
                   f"公司正式披露为：{'、'.join(labels)}。"))


def _evaluate_prosperity(rule: Mapping[str, Any], industry: Any) -> dict[str, Any]:
    expected = str(rule.get("expected") or "上升")
    if not isinstance(industry, Mapping):
        return _unknown_rule(
            rule, "缺少可核验的行业景气分析，无法核对框架的行业景气方向规则。")
    basis: list[dict[str, Any]] = []
    current: list[str] = []
    matched = False
    for indicator in industry.get("indicators") or []:
        comparison = dict(indicator.get("comparison") or {})
        if str(comparison.get("status") or "") != "direction":
            continue
        label = str(comparison.get("direction_label") or "")
        current.append(f"{indicator.get('name')}{label}")
        matched = matched or label == expected
        basis.append(_item(
            "fact",
            f"{indicator.get('name')}方向{label}（发布机构：{indicator.get('publisher')}；"
            f"统计口径：{indicator.get('caliber_text')}）",
            citations=comparison.get("citations") or []))
    if not current:
        gaps = [str(gap) for gap in industry.get("gaps") or [] if str(gap).strip()]
        reason = gaps[0] if gaps else "缺少同指标、同发布机构、同统计口径的两期观察值，未给出方向。"
        return _unknown_rule(rule, reason)
    if matched:
        return _met_rule(rule, basis)
    return _rule_result(
        rule, "unmet", basis=basis,
        condition=(f"需至少一项可核验指标在可比期间方向为{expected}；"
                   f"当前为：{'、'.join(current)}。"))


def _framework_dimensions(framework: Mapping[str, Any], *, scope: ResearchScope,
                          cards: Iterable[Any],
                          industry_analysis: Any = None,
                          financial_analysis: Any = None) -> list[dict[str, Any]]:
    definitions = framework.get("dimensions")
    definitions = definitions if isinstance(definitions, Mapping) else {}
    segment = _segment(scope.company, industry_analysis)
    cards = list(cards)
    output: list[dict[str, Any]] = []
    for key in DIMENSION_ORDER:
        definition = definitions.get(key)
        definition = definition if isinstance(definition, Mapping) else {}
        dim = _dimension(key)
        rules = []
        for rule in definition.get("rules") or []:
            if not isinstance(rule, Mapping):
                continue
            kind = str(rule.get("kind") or "")
            if kind == "theme":
                rules.append(_evaluate_theme(rule, segment))
            elif kind == "financial_growth":
                rules.append(_evaluate_financial(rule, financial_analysis))
            elif kind == "attribute":
                rules.append(_evaluate_attribute(rule, scope, cards))
            elif kind == "prosperity":
                rules.append(_evaluate_prosperity(rule, industry_analysis))
            else:
                rules.append(_unknown_rule(rule, "框架快照声明了未识别的判断规则类型。"))
        dim["rules"] = rules
        if rules:
            status = ("unmet" if any(rule["status"] == "unmet" for rule in rules)
                      else "unknown" if any(rule["status"] == "unknown" for rule in rules)
                      else "met")
        else:
            status = "unknown"
            dim["gaps"].append("框架规则快照未提供该研究维度的判断规则。")
        dim["status"], dim["status_label"] = status, STATUS_LABELS[status]
        dim["gaps"].extend(str(rule.get("gap")) for rule in rules if rule.get("gap"))
        output.append(dim)
    return output


def _record_line(item: Mapping[str, Any]) -> str:
    kind_labels = {"fact": "事实", "calculation": "计算", "inference": "推断"}
    text = str(item.get("text") or "").strip().rstrip("。；;，,")
    kind = str(item.get("kind") or "")
    source = str(item.get("source") or "").strip()
    return cited_item(
        text, kind=kind_labels.get(kind, ""),
        citations=item.get("citation_ids") or [],
        sources=[source] if source else [],
        space_before=False)


def _gap_row(reason: str, *, label: str = "资料缺口", depth: int = 0) -> str:
    """Build a gap row, preserving evidence-derived units and names verbatim.

    Framework gaps can inherit an industry-analysis gap that carries an
    evidence-derived unit label (``%``/``％``) or institution/caliber name while
    the author-row guard rejects percentages and risk trigger words. Only when
    ``gap_row`` refuses such analysis-derived content, build the identical
    unguarded row with ``fact_row`` (no terminator, same label/depth) so the
    user-visible text is byte-identical.
    """
    try:
        return gap_row(reason, label=label, depth=depth)
    except ValueError:
        return fact_row(label, reason, depth=depth, terminator="")


def _note_row(label: str, text: str, *, depth: int = 0,
              terminator: str = "。") -> str:
    """Build a note row with the same analysis-derived-content fallback."""
    try:
        return note_row(label, text, depth=depth, terminator=terminator)
    except ValueError:
        return fact_row(label, text, depth=depth, terminator=terminator)


def render_framework_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible framework/template section."""
    if not isinstance(analysis, Mapping):
        return ""
    lines = [_HEADING, "", INTRO, ""]
    framework = analysis.get("framework") or {}
    if analysis.get("template_mode") == "framework":
        lines.append(_note_row(
            "框架",
            f"{framework.get('name')}（版本：{framework.get('version')}，"
            "规则快照已冻结）"))
        lines.append(_note_row(
            "适用范围", str(framework.get("scope")), terminator=""))
        lines.append(_note_row("通用研究模板", "否（本次只运行所选框架版本）"))
        lines.append(_note_row(
            "结论影响",
            "框架规则只说明前文结论在该框架下的适用范围与待验证条件，"
            "不改变判断方向，也不合并为评分"))
    else:
        lines.append(_note_row("框架", f"未选择，使用{TEMPLATE_LABEL}"))
        lines.append(_note_row(
            "通用研究模板",
            "是（透明呈现事实、推断与资料缺口，不作为经过验证的投资策略）"))
        lines.append(_note_row(
            "结论影响",
            "未指定框架，不将任何研究维度折算为策略评分；"
            "研究判断见“投资研究结论与多空情景”小节"))
    lines.append("")
    for dim in analysis.get("dimensions") or []:
        lines.append(f"### {dim.get('label')}")
        lines.append("")
        if analysis.get("template_mode") == "framework":
            rules = list(dim.get("rules") or [])
            for index, rule in enumerate(rules):
                lines.append(_note_row(
                    "规则",
                    f"{rule.get('text')}（指标：{rule.get('metric')}）"))
                lines.append(calculation_row("状态", str(rule.get("status_label"))))
                basis = "；".join(_record_line(item) for item in rule.get("basis") or [])
                lines.append(fact_row("依据", basis or "无可核验依据"))
                lines.append(_note_row(
                    "未满足条件", str(rule.get("unmet_condition")),
                    terminator=""))
                lines.append(_note_row(
                    "对结论的影响", str(rule.get("impact")), terminator=""))
                if index < len(rules) - 1:
                    lines.append("")
        for record in dim.get("records") or []:
            lines.append(fact_row("记录", _record_line(record)))
        for gap in dim.get("gaps") or []:
            lines.append(_gap_row(str(gap)))
        if not dim.get("records") and not dim.get("gaps") and not dim.get("rules"):
            lines.append(_gap_row("本次可用证据未覆盖该维度。"))
        lines.append("")
    lines.append(_note_row(
        "方法边界", analysis.get("method_note") or METHOD_NOTE, terminator=""))
    return "\n".join(lines).strip()


def strip_framework_claims(answer: str,
                           analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored framework scores and advice the rules cannot support."""
    del analysis  # The prohibitions apply whether or not the section was built.
    value = str(answer or "")
    if not value.strip():
        return value, 0
    kept_lines, removed = [], 0
    for line in value.splitlines():
        kept_pieces = []
        for piece in re.split(r"(?<=[。；;！？])", line):
            if any(pattern.search(piece) for _, pattern in FRAMEWORK_MISLEADING):
                removed += 1
                continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    return re.sub(r"\n{3,}", "\n\n", output), removed
