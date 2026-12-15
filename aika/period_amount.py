"""Shared vocabulary for disclosure periods, disclosure amounts and comparability.

This module owns the single-stock deterministic vocabulary for:

- disclosure periods: parsing text periods and industry monthly periods, card
  period labels and visibility, registered fiscal years, grain kind, sort rank
  and ordering keys;
- disclosure amounts: unit/currency/magnitude/unit-family splitting, display
  labels, consolidation-scope window reading, finite decimal conversion and
  leading-number extraction;
- market dates and the frozen analysis cutoff;
- whether two amounts may be compared: the financial cross-period eligibility
  and the shared industry unit/currency/period-length dimensions.

It exposes pure functions over frozen ``DisclosurePeriod``, ``DisclosureAmount``
and ``ComparisonVerdict`` values. It reads no evidence-card prose, citations or
ownership and only reads declared card fields through
``aika.evidence_card.card_field``; it owns no heading, renders no section and
does not know ``result.*`` or diagnostics. Comparison helpers return a status
and reason code only; section modules keep their existing user-facing wording,
arithmetic, publisher/caliber checks and status mapping.

Preserved semantics:

- a bare year such as ``2024年营业收入`` or a lone ``2024年`` is not a period;
- the last explicitly marked year and grain in the text wins;
- a period year is visible only through ``evidence``/``evidence_span``/``text``
  or ``source``, never through a display title alone;
- the financial cross-period check compares grain labels (2025 Q1 vs Q3 is
  still ``period``), while the industry shared check compares grain kinds (any
  two quarters are comparable); this preserves the documented defect ①;
- no cross-currency conversion, unified wording or missing-period guessing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping

from aika.as_of import parse_cutoff
from aika.evidence_card import card_field

_PERIOD_YEAR = re.compile(r"((?:19|20)\d{2})(?!\d)")
_PERIOD = re.compile(
    r"(?P<year>(?:19|20)\d{2})\s*(?:年\s*"
    r"(?P<grain>前三季度|半年度|上半年|中期|第[一二三四]季度|[一二三四]季度|度)"
    r"|(?P<quarter>Q[1-4]))?"
)
_MONTH_PERIOD = re.compile(
    r"(?P<year>(?:19|20)\d{2})\s*年\s*(?P<month>1[0-2]|0?[1-9])\s*月")
_DATE_PATTERNS = (
    re.compile(r"(?P<year>(?:19|20)\d{2})\s*年\s*(?P<month>1[0-2]|0?[1-9])\s*月"
               r"\s*(?P<day>3[01]|[12]\d|0?[1-9])\s*日"),
    re.compile(r"(?P<year>(?:19|20)\d{2})[-/](?P<month>1[0-2]|0?[1-9])"
               r"[-/](?P<day>3[01]|[12]\d|0?[1-9])"),
)

_GRAIN_RANK = {
    "annual": 12,
    "nine_months": 9,
    "half": 6,
    "quarter_1": 3,
    "quarter_2": 6,
    "quarter_3": 9,
    "quarter_4": 12,
}
_GRAIN_RANK.update({f"month_{month}": month for month in range(1, 13)})
_GRAIN_KIND = {f"quarter_{number}": "quarter" for number in range(1, 5)}

_MONEY_UNITS = {
    "元", "万元", "亿元", "美元", "万美元", "亿美元", "港元", "万港元", "亿港元",
}
_PERCENT_UNITS = {"%", "％", "个百分点"}
_INDEX_UNITS = {"点"}
_CURRENCY_SUFFIX = {"CNY": "元", "USD": "美元", "HKD": "港元"}
_MAGNITUDE_PREFIX = {1: "", 10_000: "万", 100_000_000: "亿"}
_CURRENCY_LABELS = {"CNY": "人民币", "USD": "美元", "HKD": "港元"}
_SCOPE_LABELS = {"consolidated": "合并口径", "parent": "母公司口径", "": "未标注"}
_SCOPE_TOKEN = re.compile(r"母公司(?:报表|口径|数)?|合并(?:报表|范围|口径|数)?")
_LEADING_NUMBER = re.compile(r"\s*(\d[\d,]*(?:\.\d+)?)")


@dataclass(frozen=True)
class DisclosurePeriod:
    """One disclosure period: year, canonical grain and display label.

    ``kind`` is the grain length family (``quarter``/``half``/``nine_months``/
    ``annual``/``month`` or empty); ``rank`` is the unified month position
    (quarter 3 months, half 6, nine months 9, annual 12, month n); unknown
    grains rank 0. ``sort_key`` is ``(year, rank)``.
    """

    year: int = 0
    grain: str = ""
    label: str = ""

    @property
    def kind(self) -> str:
        return _grain_kind(str(self.grain or ""))

    @property
    def rank(self) -> int:
        return _GRAIN_RANK.get(str(self.grain or ""), 0)

    @property
    def sort_key(self) -> tuple[int, int]:
        return (int(self.year or 0), self.rank)


@dataclass(frozen=True)
class DisclosureAmount:
    """One disclosed amount with its unit, currency, magnitude, period and scope.

    ``raw`` keeps the original text and ``value`` the parsed original number;
    ``base`` is the magnitude-scaled Decimal (a missing base is treated as zero
    by the financial check, matching the preserved row behavior). ``scope`` is
    ``""``, ``"consolidated"`` or ``"parent"`` and is filled from the source
    window by the caller through :func:`scope_near`.
    """

    raw: str = ""
    value: Decimal | None = None
    unit: str = ""
    currency: str = ""
    magnitude: int = 1
    base: Decimal | None = None
    period: DisclosurePeriod | None = None
    scope: str = ""


@dataclass(frozen=True)
class ComparisonVerdict:
    """Status and reason code from a comparability check; never a user sentence."""

    status: str
    reason_code: str = ""


def _grain_kind(grain: str) -> str:
    return _GRAIN_KIND.get(grain) or ("month" if grain.startswith("month_") else grain)


def parse_period(text: str) -> DisclosurePeriod | None:
    """Parse the last explicitly marked year/grain period from financial prose.

    A year needs an explicit grain marker (``年度``/``年`` with a grain word like
    ``半年度``/``前三季度``/``第X季度`` or a ``Qn`` suffix); bare years and a lone
    ``YYYY年`` are ignored. The last valid match wins.
    """
    found = None
    for match in _PERIOD.finditer(str(text or "")):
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
    return DisclosurePeriod(year=year, grain=grain, label=label)


def parse_industry_period(text: str) -> DisclosurePeriod | None:
    """Parse an industry period: the last ``YYYY年M月`` first, else text period."""
    value = str(text or "")
    months = list(_MONTH_PERIOD.finditer(value))
    if months:
        match = months[-1]
        year, month = int(match["year"]), int(match["month"])
        return DisclosurePeriod(year=year, grain=f"month_{month}",
                                label=f"{year}年{month}月")
    return parse_period(value)


def card_period(card: Any, text: str = "") -> str:
    """Return the raw card period label using the AI-business precedence.

    A registered ``period`` field wins as the trimmed raw label; otherwise a
    unique year across ``source``/``source_title``/``title`` is used; otherwise
    the last year in the body text; otherwise an empty string.
    """
    period = card_field(card, "period").strip()
    if period:
        return period
    source = " ".join(card_field(card, name) for name in ("source", "source_title", "title"))
    years = _PERIOD_YEAR.findall(source)
    if len(set(years)) == 1:
        return years[0]
    if text:
        years = _PERIOD_YEAR.findall(str(text))
        if years:
            return years[-1]
    return ""


def registered_period(card: Any) -> DisclosurePeriod | None:
    """Return ``YYYY年度`` only when the registered period is a plain fiscal year."""
    period = card_field(card, "period").strip()
    match = re.fullmatch(r"((?:19|20)\d{2})(?:年度?)?", period)
    if not match:
        return None
    year = int(match[1])
    return DisclosurePeriod(year=year, grain="annual", label=f"{year}年度")


def period_visible(period: str | DisclosurePeriod, card: Any) -> bool:
    """Whether the period year appears in evidence/evidence_span/text/source.

    Display titles (``title``/``source_title``) are deliberately excluded so a
    year that only appears in a title cannot make otherwise supported amounts
    look sourced.
    """
    label = period.label if isinstance(period, DisclosurePeriod) else str(period or "")
    if not label:
        return False
    year = _PERIOD_YEAR.search(label)
    if not year:
        return False
    haystack = " ".join(card_field(card, name) for name in (
        "evidence", "evidence_span", "text", "source"))
    return year.group(1) in haystack


def period_sort_key(period: DisclosurePeriod | Mapping[str, Any] | None) -> tuple[int, int]:
    """Return ``(year, month-order rank)`` for a period value or ``{year, grain}`` map."""
    if period is None:
        return (0, 0)
    if isinstance(period, DisclosurePeriod):
        return period.sort_key
    if isinstance(period, Mapping):
        return (int(period.get("year") or 0),
                _GRAIN_RANK.get(str(period.get("grain") or ""), 0))
    raise TypeError("period_sort_key expects a DisclosurePeriod, mapping or None")


def unit_parts(unit: str) -> tuple[str, int, str]:
    """Split a unit into ``(currency, magnitude, family)``.

    Money units map to CNY/USD/HKD with magnitude 1/10,000/100,000,000;
    percent and index units keep their families with empty currency; anything
    else is a count. A ``万``/``亿`` prefix still sets the magnitude on counts.
    """
    value = str(unit or "")
    if value in _PERCENT_UNITS:
        family = "percent"
    elif value in _MONEY_UNITS:
        family = "money"
    elif value in _INDEX_UNITS:
        family = "index"
    else:
        family = "count"
    if family == "money":
        if "美元" in value:
            currency = "USD"
        elif "港元" in value:
            currency = "HKD"
        else:
            currency = "CNY"
    else:
        currency = ""
    if "亿" in value:
        magnitude = 100_000_000
    elif "万" in value:
        magnitude = 10_000
    else:
        magnitude = 1
    return currency, magnitude, family


def unit_label(currency: str, magnitude: int) -> str:
    """Return the display label for a currency and magnitude (``元``/``万元``/...)."""
    suffix = _CURRENCY_SUFFIX[currency]
    prefix = _MAGNITUDE_PREFIX[magnitude]
    return f"{prefix}{suffix}" if prefix else suffix


def currency_label(currency: str) -> str:
    """Return the Chinese currency label, falling back to the raw code."""
    code = str(currency or "")
    return _CURRENCY_LABELS.get(code, code)


def scope_label(scope: str) -> str:
    """Return the consolidation-scope label, falling back to the raw value."""
    value = str(scope or "")
    return _SCOPE_LABELS.get(value, value)


def scope_near(text: str, start: int, end: int) -> str:
    """Read ``parent``/``consolidated``/``""`` from 24 before to 16 after an amount.

    The earliest matching keyword in the window wins; a keyword starting with
    ``母公司`` is the parent scope and anything else is consolidated.
    """
    value = str(text or "")
    window = value[max(0, start - 24):min(len(value), end + 16)]
    match = _SCOPE_TOKEN.search(window)
    if not match:
        return ""
    return "parent" if match.group(0).startswith("母公司") else "consolidated"


def finite_decimal(value: Any) -> Decimal | None:
    """Convert to a finite Decimal after removing thousands commas; else ``None``."""
    try:
        number = Decimal(str(value).replace(",", ""))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def leading_number(value: Any) -> Decimal | None:
    """Convert the leading number of a value after optional whitespace."""
    match = _LEADING_NUMBER.match(str(value or ""))
    return finite_decimal(match[1]) if match else None


def _parse_date(match: re.Match[str]) -> date | None:
    try:
        return date(int(match["year"]), int(match["month"]), int(match["day"]))
    except ValueError:
        return None


def parse_dates(text: str) -> list[tuple[int, date]]:
    """Return valid dates in text order; invalid calendar dates are ignored."""
    output: list[tuple[int, date]] = []
    value = str(text or "")
    for pattern in _DATE_PATTERNS:
        for match in pattern.finditer(value):
            parsed = _parse_date(match)
            if parsed is not None:
                output.append((match.start(), parsed))
    output.sort(key=lambda row: row[0])
    return output


def date_label(value: date) -> str:
    """Return ``YYYY年M月D日`` without zero padding."""
    return f"{value.year}年{value.month}月{value.day}日"


def cutoff_date(as_of: str | None) -> date | None:
    """Resolve the frozen analysis cutoff date in Beijing time; invalid input is empty."""
    value = str(as_of or "").strip()
    if not value:
        return None
    try:
        parsed = parse_cutoff(value)
    except (ValueError, TypeError):
        return None
    return parsed.date if parsed else None


def not_after_cutoff(value: date | None, cutoff: date | None) -> bool:
    """Whether a date is not later than the cutoff; an empty cutoff means no limit."""
    if cutoff is None:
        return True
    return value is not None and value <= cutoff


def _text_field(item: Any, name: str) -> str:
    if isinstance(item, DisclosureAmount):
        return str(getattr(item, name) or "")
    if isinstance(item, Mapping):
        value = item.get(name)
        return "" if value is None else str(value)
    return ""


def _grain_of(item: Any) -> str:
    if isinstance(item, DisclosureAmount):
        return item.period.grain if item.period else ""
    if isinstance(item, DisclosurePeriod):
        return item.grain
    if isinstance(item, Mapping):
        period_key = item.get("period_key")
        if isinstance(period_key, DisclosurePeriod):
            return period_key.grain
        if isinstance(period_key, Mapping):
            return str(period_key.get("grain") or "")
        period = item.get("period")
        if isinstance(period, DisclosurePeriod):
            return period.grain
        if isinstance(period, Mapping):
            return str(period.get("grain") or "")
        return str(item.get("grain") or "")
    return ""


def _base_of(item: Any) -> Decimal:
    if isinstance(item, DisclosureAmount):
        raw = item.base
    elif isinstance(item, Mapping):
        raw = item.get("base")
    else:
        raw = None
    return finite_decimal(raw) or Decimal(0)


def financial_comparability(prior: DisclosureAmount | Mapping[str, Any],
                            current: DisclosureAmount | Mapping[str, Any]) -> ComparisonVerdict:
    """D-063 cross-period eligibility in the existing short-circuit order.

    Accepts frozen :class:`DisclosureAmount` values or the existing financial
    row mapping shape (``period`` label, ``grain``, ``currency``, ``scope``,
    ``base``). Reasons: ``period`` (grain labels differ), ``currency``,
    ``scope`` (both sides annotated and different), ``foreign_currency`` (prior
    not CNY), ``zero_denominator`` or ``negative_prior``. The period comparison
    intentionally uses grain labels, not grain kinds, preserving defect ①.
    """
    prior_grain, current_grain = _grain_of(prior), _grain_of(current)
    if prior_grain and current_grain and prior_grain != current_grain:
        return ComparisonVerdict("not_comparable", "period")
    prior_currency = _text_field(prior, "currency")
    current_currency = _text_field(current, "currency")
    if prior_currency != current_currency:
        return ComparisonVerdict("not_comparable", "currency")
    prior_scope, current_scope = _text_field(prior, "scope"), _text_field(current, "scope")
    if prior_scope and current_scope and prior_scope != current_scope:
        return ComparisonVerdict("not_comparable", "scope")
    if prior_currency != "CNY":
        return ComparisonVerdict("not_comparable", "foreign_currency")
    prior_base = _base_of(prior)
    if prior_base == 0:
        return ComparisonVerdict("zero_denominator", "zero_denominator")
    if prior_base < 0:
        return ComparisonVerdict("not_comparable", "negative_prior")
    return ComparisonVerdict("comparable")


def industry_shared_comparability(prior: DisclosureAmount | Mapping[str, Any],
                                  current: DisclosureAmount | Mapping[str, Any]
                                  ) -> ComparisonVerdict:
    """D-064 shared industry dimensions in the existing short-circuit order.

    Accepts frozen :class:`DisclosureAmount` values or existing industry
    observation row mappings (``unit``, ``currency``, ``period_key``). Reasons:
    ``unit`` (raw unit string differs), ``currency`` or ``period`` (grain kinds
    differ). Publisher and statistical-caliber checks stay in the industry
    section before and after this verdict; the period comparison intentionally
    uses grain kinds, not labels, so same-length quarters compare.
    """
    prior_unit, current_unit = _text_field(prior, "unit"), _text_field(current, "unit")
    if prior_unit != current_unit:
        return ComparisonVerdict("not_comparable", "unit")
    prior_currency = _text_field(prior, "currency")
    current_currency = _text_field(current, "currency")
    if prior_currency != current_currency:
        return ComparisonVerdict("not_comparable", "currency")
    if _grain_kind(_grain_of(prior)) != _grain_kind(_grain_of(current)):
        return ComparisonVerdict("not_comparable", "period")
    return ComparisonVerdict("comparable")
