"""Deterministic business and AI association analysis for a single stock.

The analysis is built only from already selected, source-checked evidence cards.
It separates company formal disclosures from third-party leads, grades the AI
business association by evidence strength, and only reports an AI revenue share
when a formal company disclosure states the share and its denominator. Segment
or product revenue totals are never treated as AI revenue.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Mapping

GRADE_LABELS = {
    "disclosed_ai_revenue": "披露的 AI 收入",
    "verified_product_supply": "可核实的产品或供货",
    "concept_mention": "概念性提及",
    "unknown": "未知",
}
SOURCE_COMPANY = "company_disclosure"
SOURCE_THIRD_PARTY = "third_party"

FORMAL_SOURCE_TYPES = {
    "annual", "annual_report", "company_annual_report", "company_report",
    "half_year_report", "halfyear_report", "semiannual_report", "company_half_year_report",
    "quarterly_report", "company_quarterly_report", "annual_report_full",
    "announcement", "company_announcement", "company_disclosure",
    "prospectus", "listing_prospectus", "company_prospectus",
}
THIRD_PARTY_SOURCE_TYPES = {
    "broker_research", "broker_research_seed", "broker_report", "research_report",
    "research", "industry_report", "authority_whitepaper", "open_specification",
    "manual_open_specification", "benchmark_methodology", "technical_paper",
    "technical_roadmap", "model_technical_report", "news", "media", "article",
    "press_release", "web_page",
}
THIRD_PARTY_TITLE = re.compile(
    r"研报|研究报告|专题报告|深度报告|点评|白皮书|论文|技术报告|规格书|路线图|基准|"
    r"新闻|快讯|资讯|财经|证券研究报告|行业报告|策略报告|专家|纪要|调研纪要|公众号"
)
FORMAL_TITLE = re.compile(
    r"年度报告全文|年度报告|年报|半年度报告|季度报告|招股说明书|募集说明书|"
    r"上市公告书|公告|投资者关系|业绩说明|公司债券|债券募集|定期报告"
)
COMPANY_REPORT_IDS = ("annual_", "annual-", "halfyear_", "half_year_", "half-year_",
                      "quarter_", "quarterly_", "semiannual_", "prospectus_",
                      "announcement_")
THIRD_PARTY_REPORT_IDS = ("research_", "research-", "industry_", "industry-", "tech_",
                          "news_", "media_", "article_")

AI_TERMS = re.compile(
    r"(?<![A-Za-z])AI(?![A-Za-z])|人工智能|生成式|AIGC|大模型|智算|智能算力|算力|"
    r"GPU|NPU|TPU|深度学习|机器学习|LLM|"
    r"AI服务器|人工智能服务器|AI芯片|AI算力|训练芯片|推理芯片|"
    r"数据中心|AIDC|IDC|液冷|冷板|光模块|高速光模块|光器件|交换机|"
    r"服务器|PCB|覆铜板|封装基板",
    re.I,
)
MAIN_BUSINESS_TERMS = re.compile(
    r"主营业务|主要业务|主要产品|主营产品|主要经营|经营范围|公司业务|业务包括|"
    r"产品包括|产品主要|主要从事|主要提供|公司致力于|主营"
)
CHAIN_POSITION_TERMS = re.compile(
    r"产业链|环节|上游|中游|下游|位于|处于|属于.{0,10}(?:产业|行业|链)|"
    r"服务器整机|整机|芯片设计|光模块制造|液冷温控|算力基础设施"
)
PRODUCT_TERMS = re.compile(
    r"产品|服务器|设备|芯片|光模块|光器件|交换机|液冷|冷板|电源|PCB|覆铜板|"
    r"封装基板|整机|加速卡|模组|部件|系统|解决方案|服务"
)
SUPPLY_FACT_TERMS = re.compile(
    r"供货|供应|供应给|为客户|客户包括|主要客户|订单|中标|交付|批量|量产|配套|"
    r"应用于|用于|服务于|销售|出货|采购|签订|合同|客户导入|客户验证|送样|验证"
)
CONCEPT_TERMS = re.compile(
    r"布局|战略|概念|概念股|生态|发布|亮相|展会|宣传|品牌|合作|意向|探索|关注|受益|"
    r"龙头|标的|推荐|覆盖|涉及|涵盖|提供|厂商|供应商|重视|趋势|报道|传闻|消息|"
    r"AI\+|人工智能\+|智能化|转型"
)
RISK_TERMS = re.compile(
    r"风险|不确定|波动|不及预期|反证|替代|压力|集中度|受限|约束|违约|减值"
)
EXPOSURE_TERMS = re.compile(r"核心敞口|直接敞口|间接敞口|仅提及")

PERIOD_YEAR = re.compile(r"((?:19|20)\d{2})(?!\d)")
YEAR_TOKEN = re.compile(r"(?:19|20)\d{2}(?:年度?|年)?")
NUMBER_TOKEN = re.compile(
    r"(?<![\d.])[-+]?\d[\d,]*(?:\.\d+)?\s*"
    r"(?:个百分点|亿元|万元|元|%|％|万台|万套|万只|台|套|只|个|GB/s|Tb/s|GT/s|"
    r"Gbps|Tbps|MW|GW|kW|PUE|ms|us|ns|tokens|parameters|家|条|项|名|项)"
)
BARE_NUMBER = re.compile(r"(?<![\d.])[-+]?\d[\d,]*(?:\.\d+)?(?![\d.])")
AMOUNT = re.compile(
    r"(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>亿元|万元|元)"
)
RATIO = re.compile(r"(?P<value>\d+(?:\.\d+)?)\s*(?P<unit>[%％])")
AI_REVENUE_CLAIM = re.compile(
    r"(?P<label>(?:AI|人工智能|算力|智算|智能算力|大模型|生成式AI)"
    r"(?:[A-Za-z0-9\u4e00-\u9fff]{0,12}?(?:业务|产品|相关|服务|服务器|芯片|算力|领域|板块|分部))?)"
    r"(?:实现|贡献|带来)?(?:的)?(?:收入|营业收入|销售收入|营收)",
    re.I,
)
REVENUE_WORD = re.compile(r"收入|营业收入|销售收入|营收")
SEGMENT_WORD = re.compile(r"分部|板块|分产品|分行业|分地区|地区|产品线|业务线|所在分部")
SEGMENT_TOTAL = re.compile(
    r"(?:分部|板块|分产品|分行业|分地区|产品线|业务线)[^。；;]{0,20}?(?:收入|营业收入|营收|销售收入)"
    r"|(?:收入|营业收入|营收|销售收入)[^。；;]{0,8}?(?:分部|板块)"
)
SHARE_PATTERNS = (
    re.compile(
        r"占(?P<denom>(?:公司|本公司|报告期内|本年度|当期|合并)?[^，。；;\d%％]{1,18}?)"
        r"(?:\s*\d[\d,]*(?:\.\d+)?\s*(?:亿元|万元|元))?"
        r"(?:的)?(?:比例|比重|占比)?(?:为|达|是|约|：|:)?\s*(?P<ratio>\d+(?:\.\d+)?\s*[%％])"
    ),
    re.compile(
        r"占(?P<denom>(?:公司|本公司|报告期内|本年度|当期|合并)?[^，。；;\d%％]{1,18}?)"
        r"(?:的)?\s*(?P<ratio>\d+(?:\.\d+)?\s*[%％])"
    ),
    re.compile(
        r"(?P<denom>营业收入|主营业务收入|营业总收入|销售收入|营收)"
        r"(?:中)?[^，。；;]{0,12}?(?:占比|比例|比重)[^，。；;\d]{0,6}?"
        r"(?P<ratio>\d+(?:\.\d+)?\s*[%％])"
    ),
)
GENERIC_SHARE = re.compile(
    r"(?:占比|比例|比重)(?:为|达|是|约|：|:)?\s*(?P<ratio>\d+(?:\.\d+)?\s*[%％])"
)
DENOMINATOR_FALLBACK = re.compile(
    r"(?:分母|基数)(?:为|是|：|:)?\s*(?P<denom>[^，。；;]{1,24})"
)
DENOMINATOR_VALUE = re.compile(
    r"(?P<denom>营业收入|主营业务收入|营业总收入|销售收入|营收)"
    r"\s*(?:为|达|是|约|：|:)?\s*(?P<value>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>亿元|万元|元)"
)
SHARE_CONNECTOR = re.compile(r"^\s*(?:其中|占|占比|比例|比重|分母|基数)")
REVENUE_DENOMINATOR = re.compile(r"营业(?:总)?收入|主营业务收入|销售收入|营收")
OTHER_SUBJECT = re.compile(r"研发|投入|总资产|净资产|利润|毛利|费用|订单|产能|客户|员工|市值")


def _attr(card: Any, name: str) -> str:
    if isinstance(card, Mapping):
        value = card.get(name)
    else:
        value = getattr(card, name, None)
    if value is None:
        return ""
    return str(value)


def _citation(card: Any) -> str:
    return _attr(card, "citation_id").strip()


def _card_text(card: Any) -> str:
    for name in ("evidence", "text", "evidence_span"):
        value = _attr(card, name).strip()
        if value:
            return re.sub(r"\s+", " ", value).strip()
    return ""


def _source_text(card: Any) -> str:
    for name in ("source", "source_title", "title"):
        value = _attr(card, name).strip()
        if value:
            return value
    return ""


def _period_from_card(card: Any, text: str = "") -> str:
    period = _attr(card, "period").strip()
    if period:
        return period
    source = " ".join(_attr(card, name) for name in ("source", "source_title", "title"))
    years = PERIOD_YEAR.findall(source)
    if len(set(years)) == 1:
        return years[0]
    if text:
        years = PERIOD_YEAR.findall(text)
        if years:
            return years[-1]
    return ""


def classify_source(card: Any) -> str:
    """Classify a card as a company formal disclosure or a third-party lead."""
    source_type = _attr(card, "source_type").strip().casefold()
    if source_type in FORMAL_SOURCE_TYPES:
        return SOURCE_COMPANY
    if source_type in THIRD_PARTY_SOURCE_TYPES:
        return SOURCE_THIRD_PARTY
    kind = _attr(card, "kind").strip().casefold()
    if kind in {"dossier", "company_ranking", "graphrag_path"} or kind.startswith("graphrag"):
        return SOURCE_THIRD_PARTY
    report_id = _attr(card, "report_id").strip().casefold()
    if report_id.startswith(COMPANY_REPORT_IDS):
        return SOURCE_COMPANY
    if report_id.startswith(THIRD_PARTY_REPORT_IDS):
        return SOURCE_THIRD_PARTY
    title = " ".join(_attr(card, name) for name in ("source", "source_title", "title"))
    if THIRD_PARTY_TITLE.search(title):
        return SOURCE_THIRD_PARTY
    tier = _attr(card, "source_tier").strip()
    if tier == "2":
        return SOURCE_THIRD_PARTY
    if FORMAL_TITLE.search(title):
        return SOURCE_COMPANY
    if tier == "1" and kind == "graph":
        return SOURCE_COMPANY
    return SOURCE_THIRD_PARTY


def _names(company: str, full_name: str = "", aliases: Iterable[str] = ()) -> list[str]:
    values = [company, full_name, *aliases]
    if company:
        try:
            from aika.domain_lexicon import company_lookup
            values.extend(company_lookup().aliases_by_company.get(company, ()))
        except Exception:
            pass
    output: list[str] = []
    for value in values:
        value = str(value or "").strip()
        if value and value not in output:
            output.append(value)
    return output


def _scope_cards(cards: Iterable[Any], company: str, full_name: str = "",
                 aliases: Iterable[str] = ()) -> list[Any]:
    names = _names(company, full_name, aliases)
    if not names:
        return []
    output = []
    for card in cards:
        text = _card_text(card)
        if not text:
            continue
        card_company = _attr(card, "company").strip()
        if card_company:
            if not any(name == card_company or name in card_company or card_company in name
                       for name in names):
                continue
        else:
            haystack = " ".join([text, _attr(card, "title"), _source_text(card)])
            if not any(name in haystack for name in names):
                continue
        output.append(card)
    return output


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[。；;！？\n])", text) if part.strip()]


def _clauses(sentence: str) -> list[str]:
    return [part.strip() for part in re.split(r"[，,]", sentence) if part.strip()]


def _negated_before(text: str, start: int) -> bool:
    prefix = text[max(0, start - 16):start]
    return bool(re.search(r"(?:未|无|没有|尚无|暂无|暂未|不|并未|未曾|不存在)[^，。；;]{0,8}$", prefix))


def _clause_negated(clause: str) -> bool:
    return bool(re.search(r"(?:未披露|未提及|未提供|未形成|未产生|未取得|未实现|未确认|"
                          r"尚无|暂无|暂未|并未|未曾|没有|不存在|不涉及|不属于|不含)", clause))


def _clean_clause(clause: str) -> str:
    text = re.sub(r"\s+", " ", clause).strip(" -|")
    text = text.replace("|", " ")
    text = re.sub(r"^#+\s*", "", text)
    # Generic prose must not assert unsupported numeric or risk facts.
    text = NUMBER_TOKEN.sub("", text)
    text = YEAR_TOKEN.sub("", text)
    text = BARE_NUMBER.sub("", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[，,]\s*([。；;])", r"\1", text)
    text = re.sub(r"(?:为|达|是|约|：|:)\s*$", "", text)
    text = text.strip(" ，,。；;：:")
    return text


def _snippet(text: str, pattern: re.Pattern[str], limit: int = 150,
             require: re.Pattern[str] | None = None) -> str:
    selected = []
    for sentence in _sentences(text):
        for clause in _clauses(sentence):
            if (pattern.search(clause) and (require is None or require.search(clause))
                    and not _clause_negated(clause) and not RISK_TERMS.search(clause)
                    and not EXPOSURE_TERMS.search(clause)):
                cleaned = _clean_clause(clause)
                if cleaned and cleaned not in selected:
                    selected.append(cleaned)
            if len("；".join(selected)) >= limit:
                break
        if len("；".join(selected)) >= limit:
            break
    if not selected:
        return ""
    result = "；".join(selected[:2])
    return result if len(result) <= limit else result[: limit - 1] + "…"


def _position_snippet(text: str, limit: int = 140) -> str:
    explicit = re.compile(r"位于|处于|产业链|上游|中游|下游|环节")
    result = _snippet(text, explicit, limit=limit)
    return result or _snippet(text, CHAIN_POSITION_TERMS, limit=limit)


def _concept_snippet(text: str, limit: int = 140) -> str:
    return _snippet(text, CONCEPT_TERMS, limit=limit, require=AI_TERMS)


def _share_window(clauses: list[str], index: int) -> str:
    parts = [clauses[index]]
    for clause in clauses[index + 1:]:
        if SHARE_CONNECTOR.match(clause):
            parts.append(clause)
            continue
        if (re.search(r"(?:营业收入|主营业务收入|营业总收入|销售收入|营收)"
                      r"\s*(?:为|达|是|约|：|:)?\s*\d", clause)
                and not OTHER_SUBJECT.search(clause)):
            parts.append(clause)
            continue
        break
    return "，".join(parts)


def _format_ratio(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "").strip())


def _extract_ai_revenue(text: str, card: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    disclosures, segment_notes = [], []
    period = _period_from_card(card, text)
    citation = _citation(card)
    source = _source_text(card)
    source_class = classify_source(card)
    for sentence in _sentences(text):
        clauses = _clauses(sentence)
        accepted_for_sentence = False
        for index, clause in enumerate(clauses):
            for match in AI_REVENUE_CLAIM.finditer(clause):
                if _negated_before(clause, match.start()):
                    continue
                label = match.group("label").strip()
                if SEGMENT_WORD.search(label):
                    segment_notes.append({"reason": "披露了分部或产品收入总额，但未明确归属于AI业务，未作为 AI 收入或占比。",
                        "citation_id": citation, "source": source, "source_class": source_class})
                    continue
                # The amount and share belong to the AI-attributed revenue
                # clause plus immediately following share/denominator clauses.
                tail = clause[match.end():]
                amount_match = AMOUNT.search(tail)
                amount = amount_match.group(0).strip() if amount_match else ""
                ratio_value, denom_label, denom_value = _extract_share(_share_window(clauses, index))
                if not amount and not ratio_value:
                    continue
                accepted_for_sentence = True
                disclosures.append({
                    "label": label,
                    "amount": amount,
                    "ratio": ratio_value,
                    "denominator": ({"label": denom_label, "value": denom_value, "period": period}
                                    if denom_label or denom_value or ratio_value else None),
                    "period": period,
                    "citation_id": citation,
                    "source": source,
                    "source_class": source_class,
                    "period_visible": _period_visible(period, card),
                })
        if accepted_for_sentence:
            continue
        if AI_TERMS.search(sentence) and REVENUE_WORD.search(sentence) and AMOUNT.search(sentence):
            # An AI-related sentence mentions a revenue amount without an AI
            # attribution; never reinterpret segment/product totals as AI revenue.
            product_revenue = re.search(
                r"(?:服务器|光模块|液冷|芯片|设备|产品|业务)[^，。；;]{0,8}?(?:分部|板块)?"
                r"[^，。；;]{0,6}?(?:收入|营业收入|销售收入|营收)", sentence)
            if not (SEGMENT_TOTAL.search(sentence) or product_revenue):
                continue
            segment_notes.append({"reason": "披露了分部或产品收入总额，但未明确归属于AI业务，未作为 AI 收入或占比。",
                "citation_id": citation, "source": source, "source_class": source_class,
                "period": period})
    # De-duplicate notes; identical cards repeat the same passage in some indexes.
    deduped: list[dict[str, Any]] = []
    seen = set()
    for row in [*disclosures, *segment_notes]:
        denominator = row.get("denominator") or {}
        key = (row.get("citation_id"), row.get("label"), row.get("amount"), row.get("ratio"),
               tuple(sorted((str(k), str(v)) for k, v in denominator.items())), row.get("reason"))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(row)
    notes = [row for row in deduped if row.get("reason")]
    return disclosures, notes


def _extract_share(sentence: str) -> tuple[str, str, str]:
    ratio_value, denom_label = "", ""
    for pattern in SHARE_PATTERNS:
        match = pattern.search(sentence)
        if not match:
            continue
        ratio_value = match.group("ratio").strip()
        denom_label = match.group("denom").strip(" 的：:")
        break
    if not ratio_value:
        generic = GENERIC_SHARE.search(sentence)
        if generic:
            ratio_value = generic.group("ratio").strip()
            fallback = DENOMINATOR_FALLBACK.search(sentence)
            if fallback:
                denom_label = fallback.group("denom").strip(" 的：:")
    if not ratio_value:
        return "", "", ""
    if denom_label:
        denom_label = re.sub(r"^(?:公司|本公司|报告期内|本年度|当期|合并)", "", denom_label).strip(" 的：:")
        denom_label = re.sub(r"(?:方面|情况|中)$", "", denom_label).strip(" 的：:")
        if denom_label in {"", "比", "比重", "比例"}:
            denom_label = ""
        elif not REVENUE_DENOMINATOR.search(denom_label):
            return "", "", ""
    if not denom_label:
        for label in ("营业收入", "主营业务收入", "营业总收入", "销售收入", "营收"):
            if label in sentence:
                denom_label = label
                break
    denom_value = ""
    value_match = DENOMINATOR_VALUE.search(sentence)
    if value_match:
        denom_value = value_match.group("value").strip() + value_match.group("unit").strip()
        if not denom_label:
            denom_label = value_match.group("denom").strip()
    if denom_label and not REVENUE_DENOMINATOR.search(denom_label):
        return "", "", ""
    return _format_ratio(ratio_value), denom_label, denom_value


def _ai_supply_clauses(text: str, *, formal: bool) -> list[str]:
    output = []
    for sentence in _sentences(text):
        for clause in _clauses(sentence):
            if not AI_TERMS.search(clause) or _clause_negated(clause):
                continue
            if re.search(r"位于|处于|产业链|上游|中游|下游|环节", clause):
                continue
            if SEGMENT_TOTAL.search(clause):
                continue
            if formal and REVENUE_WORD.search(clause) and AI_REVENUE_CLAIM.search(clause):
                # The revenue disclosure has its own audited number/denominator
                # line; do not repeat a number-stripped fragment as supply.
                continue
            if formal and REVENUE_WORD.search(clause) and AMOUNT.search(clause):
                continue
            if formal:
                matches = PRODUCT_TERMS.search(clause) or MAIN_BUSINESS_TERMS.search(clause)
            else:
                matches = SUPPLY_FACT_TERMS.search(clause)
            if matches and not RISK_TERMS.search(clause) and not EXPOSURE_TERMS.search(clause):
                cleaned = _clean_clause(clause)
                if cleaned and cleaned not in output:
                    output.append(cleaned)
    return output


def _revenue_prose(item: Mapping[str, Any], card_period_in_answer: bool) -> str:
    period = str(item.get("period") or "").strip()
    label = str(item.get("label") or "AI").strip()
    amount = str(item.get("amount") or "").strip()
    ratio = str(item.get("ratio") or "").strip()
    denominator = item.get("denominator") or {}
    denom_label = str(denominator.get("label") or "").strip()
    denom_value = str(denominator.get("value") or "").strip()
    if label.endswith(("业务", "产品", "相关", "服务", "收入")):
        headline = f"{label}收入"
    else:
        headline = f"{label}业务收入"
    if not amount and not (ratio and denom_label):
        return ""
    prefix = ""
    if period and card_period_in_answer:
        prefix = (period if period.endswith(("年", "年度")) else period + "年度") + " "
    text = f"{prefix}{headline}{amount}"
    if ratio and denom_label:
        value_part = f"，金额{denom_value}" if denom_value else ""
        text += f"，AI 收入占比 {ratio}（分母：{denom_label}{value_part}）"
    return text


def _period_visible(period: str, card: Any) -> bool:
    if not period:
        return False
    year = PERIOD_YEAR.search(period)
    if not year:
        return False
    # Numeric verification binds years either from evidence text or from the
    # card's registered `source` field. A year only in a display title can
    # make otherwise supported amounts look unsourced.
    haystack = " ".join(_attr(card, name) for name in (
        "evidence", "evidence_span", "text", "source"
    ))
    return year.group(1) in haystack


def analyze_ai_business(company: str, cards: Iterable[Any], *, full_name: str = "",
                        stock_code: str = "", aliases: Iterable[str] = ()) -> dict[str, Any] | None:
    """Grade a company's AI business association from selected evidence cards."""
    company = str(company or "").strip()
    stock_code = str(stock_code or "").strip()
    if not company and not stock_code:
        return None
    scoped = _scope_cards(cards, company, full_name, aliases)
    main_business, chain_position = [], []
    company_facts, leads = [], []
    disclosures: list[dict[str, Any]] = []
    segment_notes: list[dict[str, Any]] = []
    seen_facts: set[tuple[str, str]] = set()
    for card in scoped:
        text = _card_text(card)
        source_class = classify_source(card)
        citation = _citation(card)
        source = _source_text(card)
        period = _period_from_card(card, text)
        formal = source_class == SOURCE_COMPANY
        if formal:
            business = _snippet(text, MAIN_BUSINESS_TERMS, limit=140)
            card_business = []
            if business:
                item = {"text": business, "citation_id": citation,
                        "source": source, "period": period, "source_class": source_class}
                main_business.append(item)
                card_business.append(item)
            position = _position_snippet(text, limit=140)
            if position:
                chain_position.append({"text": position, "citation_id": citation,
                    "source": source, "period": period, "source_class": source_class})
        else:
            card_business = []
        revenue_disclosures, notes = _extract_ai_revenue(text, card)
        # Revenue share is only accepted from a formal company disclosure.
        accepted_revenue = []
        for item in revenue_disclosures:
            if formal:
                item = {**item, "source_class": SOURCE_COMPANY}
                accepted_revenue.append(item)
            else:
                leads.append({
                    "kind": "ai_revenue_claim",
                    "level": "concept_mention",
                    "text": "提及 AI 收入或占比线索（未经公司正式披露确认，不列入正式 AI 占比）",
                    "amount": item.get("amount", ""),
                    "ratio": item.get("ratio", ""),
                    "denominator": item.get("denominator"),
                    "citation_id": item.get("citation_id", ""),
                    "source": item.get("source", ""),
                    "period": item.get("period", ""),
                    "source_class": SOURCE_THIRD_PARTY,
                    "reason": "第三方线索提及 AI 收入或占比，未经公司正式披露确认",
                })
        disclosures.extend(accepted_revenue)
        segment_notes.extend(notes)
        supply_clauses = _ai_supply_clauses(text, formal=formal)
        business_texts = {item["text"] for item in card_business}
        supply_clauses = [clause for clause in supply_clauses
                          if clause not in business_texts
                          and not any(clause in business for business in business_texts)]
        if not supply_clauses and formal and not accepted_revenue:
            for item in card_business:
                text_item = item["text"]
                if AI_TERMS.search(text_item) and (PRODUCT_TERMS.search(text_item) or MAIN_BUSINESS_TERMS.search(text_item)):
                    supply_clauses.append(text_item)
                    break
        has_ai = bool(AI_TERMS.search(text))
        card_facts = []
        effective_revenue = [
            item for item in accepted_revenue
            if item.get("amount") or (item.get("ratio") and (item.get("denominator") or {}).get("label"))
        ]
        if effective_revenue:
            prose = _revenue_prose(effective_revenue[0], _period_visible(period, card))
            if not prose:
                prose = _revenue_prose(effective_revenue[0], False)
            card_facts.append({"level": "disclosed_ai_revenue",
                "text": prose,
                "citation_id": citation, "source": source, "period": period,
                "source_class": SOURCE_COMPANY})
        if supply_clauses:
            level = "verified_product_supply"
            if formal:
                card_facts.append({"level": level, "text": "；".join(supply_clauses[:2]),
                    "citation_id": citation, "source": source, "period": period,
                    "source_class": SOURCE_COMPANY})
            else:
                leads.append({"kind": "product_supply", "level": level,
                    "text": "；".join(supply_clauses[:2]), "citation_id": citation,
                    "source": source, "period": period, "source_class": SOURCE_THIRD_PARTY,
                    "reason": "第三方线索提及产品或供货关系，未经公司正式披露确认"})
        elif formal and has_ai and not accepted_revenue:
            concept = _concept_snippet(text, limit=140)
            if concept:
                card_facts.append({"level": "concept_mention", "text": concept,
                    "citation_id": citation, "source": source, "period": period,
                    "source_class": SOURCE_COMPANY})
        if not formal and not supply_clauses and not any(lead.get("citation_id") == citation for lead in leads) and has_ai:
            concept = _concept_snippet(text, limit=140)
            if concept:
                leads.append({"kind": "concept_mention", "level": "concept_mention",
                    "text": concept, "citation_id": citation, "source": source,
                    "period": period, "source_class": SOURCE_THIRD_PARTY,
                    "reason": "第三方概念性提及，未经公司正式披露确认"})
        for fact in card_facts:
            key = (fact["level"], fact["text"])
            if key not in seen_facts:
                seen_facts.add(key)
                company_facts.append(fact)
    # A third-party revenue claim is a lead, not a formal revenue disclosure.
    deduped_leads = []
    seen_leads_keys = set()
    for lead in leads:
        key = (lead.get("kind"), lead.get("text"), lead.get("citation_id"))
        if key in seen_leads_keys:
            continue
        seen_leads_keys.add(key)
        deduped_leads.append(lead)
    # Choose the company-level grade from company disclosures first.
    fact_levels = {item["level"] for item in company_facts}
    if "disclosed_ai_revenue" in fact_levels:
        level, basis = "disclosed_ai_revenue", SOURCE_COMPANY
    elif "verified_product_supply" in fact_levels:
        level, basis = "verified_product_supply", SOURCE_COMPANY
    elif "concept_mention" in fact_levels:
        level, basis = "concept_mention", SOURCE_COMPANY
    else:
        if deduped_leads:
            level, basis = "concept_mention", SOURCE_THIRD_PARTY
        else:
            level, basis = "unknown", ""
    primary_disclosure = disclosures[0] if disclosures else None
    share = None
    if (primary_disclosure and primary_disclosure.get("ratio")
            and (primary_disclosure.get("denominator") or {}).get("label")):
        denom = primary_disclosure.get("denominator") or {}
        share = {
            "ratio": primary_disclosure["ratio"],
            "denominator": denom,
            "numerator": {"label": primary_disclosure.get("label", ""),
                          "value": primary_disclosure.get("amount", "")},
            "period": primary_disclosure.get("period", ""),
            "citation_id": primary_disclosure.get("citation_id", ""),
            "source": primary_disclosure.get("source", ""),
        }
    gaps = _gaps(level, basis, deduped_leads, disclosures, main_business, chain_position, segment_notes)
    return {
        "version": 1,
        "company": company,
        "full_name": str(full_name or ""),
        "stock_code": stock_code,
        "level": level,
        "level_label": GRADE_LABELS.get(level, level),
        "basis": basis,
        "basis_label": {SOURCE_COMPANY: "依据公司正式披露", SOURCE_THIRD_PARTY: "仅有第三方线索，未经公司正式披露确认"}.get(basis, "未检索到可核验的 AI 关联证据"),
        "main_business": main_business[:4],
        "chain_position": chain_position[:4],
        "company_facts": company_facts[:8],
        "third_party_leads": deduped_leads[:8],
        "ai_revenue_disclosures": disclosures[:4],
        "disclosed_ai_revenue": primary_disclosure,
        "disclosed_ai_share": share,
        "segment_total_notes": segment_notes[:6],
        "gaps": gaps,
        "citation_ids": sorted({item.get("citation_id", "") for item in [*main_business, *chain_position, *company_facts, *deduped_leads, *disclosures] if item.get("citation_id")}, key=_citation_order),
    }


def _citation_order(value: str) -> tuple[int, str]:
    match = re.fullmatch(r"E(\d+)", value or "")
    return (int(match[1]) if match else 999999, value)


def _gaps(level, basis, leads, disclosures, main_business, chain_position, segment_notes) -> list[str]:
    gaps = []
    if level == "unknown":
        gaps.append("缺少可核验的与 AI 产业链相关的业务、产品或披露证据。")
    if not disclosures:
        gaps.append("缺少可核验的 AI 业务金额及占比披露。")
    else:
        for item in disclosures[:2]:
            if not item.get("period_visible"):
                gaps.append("缺少可核验的披露期间。")
            if item.get("ratio") and not (item.get("denominator") or {}).get("label"):
                gaps.append("缺少可核验的 AI 业务分母口径，未作为正式占比列示。")
            elif item.get("amount") and not item.get("ratio"):
                gaps.append("缺少可核验的 AI 业务占比及分母披露。")
    if leads and basis != SOURCE_COMPANY:
        gaps.append("AI 业务关联仅有第三方线索，缺少公司正式披露确认。")
    elif leads:
        gaps.append("存在第三方线索，已与公司正式披露事实分列，不作为公司事实。")
    if not main_business:
        gaps.append("缺少可核验的主营业务披露。")
    if not chain_position:
        gaps.append("缺少可核验的产业链位置披露。")
    if segment_notes:
        gaps.append("披露的分部或产品总额未作为 AI 业务金额或占比。")
    return list(dict.fromkeys(gaps))[:8]


def render_ai_business_section(analysis: Mapping[str, Any] | None) -> str:
    """Render the user-visible section; every factual item carries its citation."""
    if not isinstance(analysis, Mapping):
        return ""
    company = str(analysis.get("company") or "").strip() or "该公司"
    lines = ["## 业务与 AI 业务关联", ""]
    level_label = str(analysis.get("level_label") or GRADE_LABELS.get(str(analysis.get("level")), "未知"))
    basis_label = str(analysis.get("basis_label") or "")
    first = f"- {company} AI 业务关联分级：**{level_label}**"
    if basis_label:
        first += f"（{basis_label}）"
    lines.append(first + "。")
    def add_item(prefix: str, item: Mapping[str, Any]) -> None:
        text = str(item.get("text") or "").strip()
        citation = str(item.get("citation_id") or "").strip()
        source = str(item.get("source") or "").strip()
        if not text:
            return
        tail = ""
        if citation:
            tail += f" [{citation}]"
        if source:
            tail += f"（来源：{source}）"
        lines.append(f"- {prefix}：{text}{tail}。")
    for item in list(analysis.get("main_business") or [])[:2]:
        add_item("主营业务", item)
    for item in list(analysis.get("chain_position") or [])[:2]:
        add_item("产业链位置", item)
    for item in list(analysis.get("company_facts") or [])[:4]:
        level = str(item.get("level") or "")
        if level == "disclosed_ai_revenue":
            continue
        if level == "verified_product_supply":
            add_item("公司正式披露的产品或供货", item)
        elif level == "concept_mention":
            add_item("公司正式披露的概念提及", item)
    disclosures = list(analysis.get("ai_revenue_disclosures") or [])
    for item in disclosures[:2]:
        text = _revenue_prose(item, bool(item.get("period_visible")))
        if not text:
            continue
        citation = str(item.get("citation_id") or "").strip()
        source = str(item.get("source") or "").strip()
        tail = f" [{citation}]" if citation else ""
        if source:
            tail += f"（来源：{source}）"
        lines.append(f"- 正式披露的 AI 收入与占比：{text}{tail}。")
    for lead in list(analysis.get("third_party_leads") or [])[:3]:
        text = str(lead.get("text") or "").strip()
        if not text:
            continue
        citation = str(lead.get("citation_id") or "").strip()
        source = str(lead.get("source") or "").strip()
        kind = str(lead.get("kind") or "")
        if kind == "ai_revenue_claim":
            text = "提及 AI 业务金额或占比线索（未经公司正式披露确认，不列入正式 AI 占比）"
        elif kind == "product_supply":
            text = "提及产品或供货关系（未经公司正式披露确认）" + (f"：{text}" if text else "")
        else:
            text = "概念性提及（不作为公司事实）" + (f"：{text}" if text else "")
        tail = f" [{citation}]" if citation else ""
        if source:
            tail += f"（来源：{source}）"
        lines.append(f"- 第三方线索：{text}{tail}。")
    for note in list(analysis.get("segment_total_notes") or [])[:2]:
        citation = str(note.get("citation_id") or "").strip()
        tail = f" [{citation}]" if citation else ""
        lines.append(f"- 口径边界：披露的分部或产品总额未作为 AI 业务金额或占比{tail}。")
    gaps = list(analysis.get("gaps") or [])
    if analysis.get("segment_total_notes"):
        gaps = [gap for gap in gaps if "分部或产品" not in str(gap)]
    for gap in gaps[:4]:
        lines.append(f"- {gap}")
    return "\n".join(lines).strip()


def append_ai_business_section(answer: str, analysis: Mapping[str, Any] | None) -> str:
    section = render_ai_business_section(analysis)
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


def strip_ai_revenue_claims(answer: str, analysis: Mapping[str, Any] | None) -> tuple[str, int]:
    """Remove model-authored AI revenue/share figures for single-stock research.

    The deterministic section is the only place formal AI revenue/share figures
    may appear. A model paragraph that turns a segment total or a third-party
    lead into an AI revenue number is removed instead of being trusted.
    """
    if not isinstance(analysis, Mapping):
        return answer, 0
    value = str(answer or "")
    if not value.strip():
        return value, 0
    removed = 0
    formal = list(analysis.get("ai_revenue_disclosures") or [])
    formal_amounts = set()
    formal_ratios = set()
    for item in formal:
        if item.get("amount"):
            formal_amounts.add(re.sub(r"\s+", "", str(item["amount"])))
        denom_value = (item.get("denominator") or {}).get("value") if isinstance(item.get("denominator"), dict) else ""
        if denom_value:
            formal_amounts.add(re.sub(r"\s+", "", str(denom_value)))
        if item.get("ratio"):
            formal_ratios.add(_format_ratio(str(item["ratio"])))
    def supported(piece: str) -> bool:
        if not formal:
            return False
        amounts = [re.sub(r"\s+", "", match.group(0)) for match in AMOUNT.finditer(piece)]
        ratios = []
        for match in RATIO.finditer(piece):
            prefix = piece[max(0, match.start() - 16):match.start()]
            if re.search(r"占|占比|比例|比重|分母", prefix):
                ratios.append(_format_ratio(match.group(0)))
        if not amounts and not ratios:
            return False
        if amounts and not any(value in formal_amounts for value in amounts):
            return False
        return all(value in formal_ratios for value in ratios)
    kept_lines = []
    for line in value.splitlines():
        pieces = re.split(r"(?<=[。；;！？])", line)
        kept_pieces = []
        for piece in pieces:
            if (AI_TERMS.search(piece)
                    and (REVENUE_WORD.search(piece) or re.search(r"占比|比例|比重", piece))
                    and (re.search(r"\d", piece) or re.search(r"[%％]", piece))):
                if not supported(piece):
                    removed += 1
                    continue
            if re.fullmatch(r"\s*(?:\[E[1-9][0-9]*\]\s*)+", piece):
                continue
            kept_pieces.append(piece)
        kept = "".join(kept_pieces).strip()
        if kept:
            kept_lines.append(kept)
    output = "\n".join(kept_lines).strip()
    # Collapse runs of blank lines left by removed paragraphs.
    output = re.sub(r"\n{3,}", "\n\n", output)
    return output, removed
