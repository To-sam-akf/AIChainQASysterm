"""Evidence card identity, source, ownership, citation and text reading.

Single-stock deterministic analyses share one definition of what an evidence
card says, where it comes from, whether it belongs to the research company and
how its citations are ordered, along with the sentence/clause primitives used to
read card prose. The module exposes pure functions plus one frozen research
scope value; no reader class or cached value object is added.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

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

YEAR_TOKEN = re.compile(r"(?:19|20)\d{2}(?:年度?|年)?")
NUMBER_TOKEN = re.compile(
    r"(?<![\d.])[-+]?\d[\d,]*(?:\.\d+)?\s*"
    r"(?:个百分点|亿元|万元|元|%|％|万台|万套|万只|台|套|只|个|GB/s|Tb/s|GT/s|"
    r"Gbps|Tbps|MW|GW|kW|PUE|ms|us|ns|tokens|parameters|家|条|项|名|项)"
)
BARE_NUMBER = re.compile(r"(?<![\d.])[-+]?\d[\d,]*(?:\.\d+)?(?![\d.])")


@dataclass(frozen=True)
class ResearchScope:
    """Frozen company identity and research scope for one single-stock analysis."""

    company: str = ""
    full_name: str = ""
    stock_code: str = ""


def card_field(card: Any, name: str) -> str:
    """Read one declared card field from a mapping or an attribute object."""
    if isinstance(card, Mapping):
        value = card.get(name)
    else:
        value = getattr(card, name, None)
    if value is None:
        return ""
    return str(value)


def citation(card: Any) -> str:
    """Return the card's citation id, stripped; missing ids become empty."""
    return card_field(card, "citation_id").strip()


def citation_order(value: str) -> tuple[int, str]:
    """Order citation ids numerically by their ``E<n>`` number, not lexically."""
    match = re.fullmatch(r"E(\d+)", value or "")
    return (int(match[1]) if match else 999999, value)


def sorted_citations(values: Iterable[Any]) -> list[str]:
    """Return non-empty citation ids, stripped, de-duplicated and ordered."""
    return sorted({str(value or "").strip() for value in values if str(value or "").strip()},
                  key=citation_order)


def card_text(card: Any) -> str:
    """Return the card body, falling back through evidence, text and evidence_span."""
    for name in ("evidence", "text", "evidence_span"):
        value = card_field(card, name).strip()
        if value:
            return re.sub(r"\s+", " ", value).strip()
    return ""


def source_text(card: Any) -> str:
    """Return the card source label, falling back through source, source_title, title."""
    for name in ("source", "source_title", "title"):
        value = card_field(card, name).strip()
        if value:
            return value
    return ""


def source_class(card: Any) -> str:
    """Classify a card as a company formal disclosure or a third-party lead."""
    source_type = card_field(card, "source_type").strip().casefold()
    if source_type in FORMAL_SOURCE_TYPES:
        return SOURCE_COMPANY
    if source_type in THIRD_PARTY_SOURCE_TYPES:
        return SOURCE_THIRD_PARTY
    kind = card_field(card, "kind").strip().casefold()
    if kind in {"dossier", "company_ranking", "graphrag_path"} or kind.startswith("graphrag"):
        return SOURCE_THIRD_PARTY
    report_id = card_field(card, "report_id").strip().casefold()
    if report_id.startswith(COMPANY_REPORT_IDS):
        return SOURCE_COMPANY
    if report_id.startswith(THIRD_PARTY_REPORT_IDS):
        return SOURCE_THIRD_PARTY
    title = " ".join(card_field(card, name) for name in ("source", "source_title", "title"))
    if THIRD_PARTY_TITLE.search(title):
        return SOURCE_THIRD_PARTY
    tier = card_field(card, "source_tier").strip()
    if tier == "2":
        return SOURCE_THIRD_PARTY
    if FORMAL_TITLE.search(title):
        return SOURCE_COMPANY
    if tier == "1" and kind == "graph":
        return SOURCE_COMPANY
    return SOURCE_THIRD_PARTY


def company_names(scope: ResearchScope) -> list[str]:
    """Return company name, full name and company-directory aliases for a scope."""
    company = str(scope.company or "").strip()
    values: list[str] = [company, str(scope.full_name or "").strip()]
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


def _matches_scope(card: Any, names: list[str]) -> bool:
    text = card_text(card)
    if not text:
        return False
    card_company = card_field(card, "company").strip()
    if card_company:
        return any(name == card_company or name in card_company or card_company in name
                   for name in names)
    haystack = " ".join([text, card_field(card, "title"), source_text(card)])
    return any(name in haystack for name in names)


def belongs_to(card: Any, scope: ResearchScope) -> bool:
    """Return whether one evidence card belongs to the research company."""
    names = company_names(scope)
    if not names:
        return False
    return _matches_scope(card, names)


def scope_cards(cards: Iterable[Any], scope: ResearchScope) -> list[Any]:
    """Filter evidence cards to the research company, preserving input order."""
    names = company_names(scope)
    if not names:
        return []
    return [card for card in cards if _matches_scope(card, names)]


def sentences(text: str) -> list[str]:
    """Split card prose into trimmed sentences on terminal punctuation or newline."""
    return [part.strip() for part in re.split(r"(?<=[。；;！？\n])", text) if part.strip()]


def clauses(sentence: str) -> list[str]:
    """Split one sentence into trimmed clauses on Chinese and ASCII commas."""
    return [part.strip() for part in re.split(r"[，,]", sentence) if part.strip()]


def clause_negated(clause: str) -> bool:
    """Return whether a clause contains a negation phrase that withholds the fact."""
    return bool(re.search(r"(?:未披露|未提及|未提供|未形成|未产生|未取得|未实现|未确认|"
                          r"尚无|暂无|暂未|并未|未曾|没有|不存在|不涉及|不属于|不含)", clause))


def clean_clause(clause: str) -> str:
    """Return a clause stripped of markup, numbers, years and trailing connectors."""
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
