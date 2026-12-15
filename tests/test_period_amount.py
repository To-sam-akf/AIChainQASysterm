"""Public behaviour of the shared disclose-period and disclose-amount vocabulary."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from aika.period_amount import (
    ComparisonVerdict,
    DisclosureAmount,
    DisclosurePeriod,
    card_period,
    currency_label,
    cutoff_date,
    date_label,
    financial_comparability,
    finite_decimal,
    industry_shared_comparability,
    leading_number,
    not_after_cutoff,
    parse_dates,
    parse_industry_period,
    parse_period,
    period_sort_key,
    period_visible,
    registered_period,
    scope_label,
    scope_near,
    unit_label,
    unit_parts,
)


def _period(year: int, grain: str) -> DisclosurePeriod:
    return DisclosurePeriod(year=year, grain=grain, label=f"{year}-{grain}")


def _amount(*, period: DisclosurePeriod | None = None, unit: str = "元",
            currency: str = "CNY", base: str = "100", scope: str = "") -> DisclosureAmount:
    return DisclosureAmount(raw="1元", value=Decimal(base), unit=unit, currency=currency,
                            magnitude=1, base=Decimal(base), period=period, scope=scope)


def _financial_row(*, year: int = 2025, grain: str = "annual", currency: str = "CNY",
                   base: str = "100", scope: str = "") -> dict[str, object]:
    return {"period": f"{year}-{grain}", "year": year, "grain": grain,
            "currency": currency, "base": base, "scope": scope}


def _industry_row(*, year: int = 2025, grain: str = "quarter_1", unit: str = "万台",
                  currency: str = "") -> dict[str, object]:
    return {"unit": unit, "currency": currency,
            "period_key": {"year": year, "grain": grain, "label": f"{year}-{grain}"}}


def test_values_are_frozen_and_period_exposes_kind_rank_and_sort_key():
    with pytest.raises(FrozenInstanceError):
        DisclosurePeriod().year = 2025
    with pytest.raises(FrozenInstanceError):
        _amount().scope = "parent"
    with pytest.raises(FrozenInstanceError):
        ComparisonVerdict("comparable").status = "not_comparable"

    empty = DisclosurePeriod()
    assert (empty.year, empty.grain, empty.label) == (0, "", "")
    assert (empty.kind, empty.rank, empty.sort_key) == ("", 0, (0, 0))
    expected = {
        "annual": (12, "annual"),
        "nine_months": (9, "nine_months"),
        "half": (6, "half"),
        "quarter_1": (3, "quarter"),
        "quarter_2": (6, "quarter"),
        "quarter_3": (9, "quarter"),
        "quarter_4": (12, "quarter"),
        **{f"month_{month}": (month, "month") for month in range(1, 13)},
    }
    for grain, (rank, kind) in expected.items():
        period = DisclosurePeriod(year=2025, grain=grain, label="ignored")
        assert (period.kind, period.rank, period.sort_key) == (kind, rank, (2025, rank)), grain
    assert DisclosurePeriod(year=2025, grain="custom").kind == "custom"
    assert DisclosurePeriod(year=2025, grain="custom").rank == 0

    amount = DisclosureAmount(raw="1亿元", value=Decimal("1"), unit="亿元", currency="CNY",
                              magnitude=100_000_000, base=Decimal("100000000"),
                              period=DisclosurePeriod(2025, "annual", "2025年度"),
                              scope="consolidated")
    assert (amount.raw, amount.value, amount.unit, amount.currency) == (
        "1亿元", Decimal("1"), "亿元", "CNY")
    assert (amount.magnitude, amount.base, amount.scope) == (100_000_000, Decimal("100000000"),
                                                              "consolidated")
    assert amount.period == DisclosurePeriod(2025, "annual", "2025年度")
    blank = DisclosureAmount()
    assert (blank.raw, blank.value, blank.unit, blank.currency) == ("", None, "", "")
    assert (blank.magnitude, blank.base, blank.period, blank.scope) == (1, None, None, "")

    verdict = ComparisonVerdict("comparable")
    assert (verdict.status, verdict.reason_code) == ("comparable", "")
    assert (ComparisonVerdict("not_comparable", "period")
            == ComparisonVerdict(status="not_comparable", reason_code="period"))


@pytest.mark.parametrize(("text", "grain", "label"), [
    ("2025年度", "annual", "2025年度"),
    ("2025年半年度", "half", "2025年上半年"),
    ("2025年上半年", "half", "2025年上半年"),
    ("2025年中期", "half", "2025年上半年"),
    ("2025年前三季度", "nine_months", "2025年前三季度"),
    ("2025年第一季度", "quarter_1", "2025年第一季度"),
    ("2025年一季度", "quarter_1", "2025年第一季度"),
    ("2025Q1", "quarter_1", "2025年第一季度"),
    ("2025年第二季度", "quarter_2", "2025年第二季度"),
    ("2025年二季度", "quarter_2", "2025年第二季度"),
    ("2025Q2", "quarter_2", "2025年第二季度"),
    ("2025年第三季度", "quarter_3", "2025年第三季度"),
    ("2025年三季度", "quarter_3", "2025年第三季度"),
    ("2025Q3", "quarter_3", "2025年第三季度"),
    ("2025年第四季度", "quarter_4", "2025年第四季度"),
    ("2025年四季度", "quarter_4", "2025年第四季度"),
    ("2025Q4", "quarter_4", "2025年第四季度"),
])
def test_financial_text_period_parses_every_grain_and_label(text, grain, label):
    assert parse_period(text) == DisclosurePeriod(2025, grain, label)


@pytest.mark.parametrize("text", [
    "", "2024", "2024年", "2024年营业收入为1亿元", "2024年1月", "2025年Q2",
    "2025年年度", "1899年度", "2100年度",
])
def test_financial_text_period_rejects_bare_or_unmarked_years(text):
    # A bare year (including "2024年" without a grain word) is not a disclosure period.
    assert parse_period(text) is None


def test_financial_text_period_uses_the_last_marked_period():
    assert parse_period("2024年度营业收入同比增长，2025年第三季度营业收入为1亿元") == (
        DisclosurePeriod(2025, "quarter_3", "2025年第三季度"))
    assert parse_period("2025年第一季度...2025年第三季度") == (
        DisclosurePeriod(2025, "quarter_3", "2025年第三季度"))
    # A trailing bare year never replaces the last explicit grain label.
    assert parse_period("2025年度...2024年") == DisclosurePeriod(2025, "annual", "2025年度")


@pytest.mark.parametrize(("text", "expected"), [
    ("2025年3月", DisclosurePeriod(2025, "month_3", "2025年3月")),
    ("2025年03月", DisclosurePeriod(2025, "month_3", "2025年3月")),
    ("2025年12月", DisclosurePeriod(2025, "month_12", "2025年12月")),
    ("2025年3月...2025年11月", DisclosurePeriod(2025, "month_11", "2025年11月")),
    ("2025年11月...2025年第三季度", DisclosurePeriod(2025, "month_11", "2025年11月")),
    ("2025年第三季度", DisclosurePeriod(2025, "quarter_3", "2025年第三季度")),
    ("2025年度", DisclosurePeriod(2025, "annual", "2025年度")),
    ("2024年营业收入", None),
    ("2025年13月", None),
    ("2025年0月", None),
])
def test_industry_period_tries_the_last_month_then_falls_back_to_text_period(text, expected):
    assert parse_industry_period(text) == expected


def test_card_period_prefers_registered_field_then_unique_source_year_then_last_text_year():
    assert card_period(
        {"period": " 2025年度 ", "source": "2024年年度报告", "evidence": "2023年"},
        "2022年") == "2025年度"
    assert card_period({"period": "2025年第一季度", "source": "2024年"}) == "2025年第一季度"
    assert card_period({"source": "2025年年度报告", "title": "2025年报"}) == "2025"
    assert card_period({"source_title": "2025年年度报告"}) == "2025"
    assert card_period({"source": "2024年年度报告", "title": "2025年年度报告"},
                       "公司2022年...2023年") == "2023"
    assert card_period({"source": "年度报告"}, "2025年...2026年") == "2026"
    assert card_period({"source": "年度报告"}) == ""
    assert card_period({}) == ""
    assert card_period(SimpleNamespace(source="2025年年度报告")) == "2025"


@pytest.mark.parametrize("label", ["2025", "2025年", "2025年度", " 2025年度 "])
def test_registered_period_accepts_only_plain_fiscal_years(label):
    assert registered_period({"period": label}) == DisclosurePeriod(2025, "annual", "2025年度")


@pytest.mark.parametrize("label", [
    "2025年第一季度", "2025Q1", "2025年报", "2025年年度", "2025年度报告", "",
])
def test_registered_period_rejects_non_fiscal_year_labels(label):
    assert registered_period({"period": label}) is None


def test_registered_period_reads_a_declared_period_field_or_falls_back_to_empty():
    assert registered_period({}) is None
    assert registered_period(SimpleNamespace(period="2025")) == DisclosurePeriod(
        2025, "annual", "2025年度")


def test_period_visibility_reads_body_source_fields_and_ignores_title_years():
    assert period_visible("2025年度", {"evidence": "2025年度营业收入"}) is True
    assert period_visible("2025年度", {"evidence_span": "2025年度"}) is True
    assert period_visible("2025年度", {"text": "2025年度"}) is True
    assert period_visible("2025年度", {"source": "2025年年度报告"}) is True
    assert period_visible("2025", {"source": "2025年年度报告"}) is True
    assert period_visible(DisclosurePeriod(2025, "annual", "2025年度"),
                          {"evidence": "2025年度"}) is True
    assert period_visible("2025年度", SimpleNamespace(evidence="2025年度")) is True
    # A year only in a title or source_title does not make the amount visible.
    assert period_visible("2025年度", {"title": "2025年年度报告"}) is False
    assert period_visible("2025年度", {
        "title": "2025年年度报告", "source": "2024年年度报告", "evidence": "营业收入"}) is False
    assert period_visible("2025年度", {
        "source_title": "2025年年度报告", "evidence": "营业收入"}) is False
    assert period_visible("", {"evidence": "2025年度"}) is False
    assert period_visible("所属期未标注", {"evidence": "2025年度"}) is False


def test_period_sort_key_orders_by_year_and_month_rank_with_stable_ties():
    assert period_sort_key(DisclosurePeriod(2025, "quarter_3", "2025年第三季度")) == (2025, 9)
    assert period_sort_key({"year": 2025, "grain": "quarter_3",
                            "label": "2025年第三季度"}) == (2025, 9)
    assert period_sort_key({"year": "2025", "grain": "month_11"}) == (2025, 11)
    assert period_sort_key({"year": 2025, "grain": "half"}) == period_sort_key(
        {"year": 2025, "grain": "quarter_2"})
    assert period_sort_key({"year": 2025, "grain": "nine_months"}) == period_sort_key(
        {"year": 2025, "grain": "quarter_3"})
    assert period_sort_key({"year": 2025, "grain": "annual"}) == period_sort_key(
        {"year": 2025, "grain": "quarter_4"})
    assert period_sort_key({"year": 2025, "grain": "unknown"}) == (2025, 0)
    assert period_sort_key({}) == (0, 0)
    assert period_sort_key(None) == (0, 0)
    assert period_sort_key(DisclosurePeriod(2025, "half", "x")) == period_sort_key(
        {"year": 2025, "grain": "half"})

    items = [
        DisclosurePeriod(2025, "quarter_4", "2025年第四季度"),
        DisclosurePeriod(2024, "annual", "2024年度"),
        DisclosurePeriod(2025, "half", "2025年上半年"),
        DisclosurePeriod(2025, "quarter_2", "2025年第二季度"),
        DisclosurePeriod(2025, "annual", "2025年度"),
    ]
    assert [item.grain for item in sorted(items, key=period_sort_key)] == [
        "annual", "half", "quarter_2", "quarter_4", "annual"]
    # Equal-rank periods keep their input order in both ascending and descending sorts.
    assert sorted(items[2:4], key=period_sort_key) == items[2:4]
    assert sorted([items[3], items[2]], key=period_sort_key) == [items[3], items[2]]
    assert sorted(items[2:4], key=period_sort_key, reverse=True) == items[2:4]


def test_unit_parts_returns_currency_magnitude_and_family_matrix():
    money = {
        "元": ("CNY", 1), "万元": ("CNY", 10_000), "亿元": ("CNY", 100_000_000),
        "美元": ("USD", 1), "万美元": ("USD", 10_000), "亿美元": ("USD", 100_000_000),
        "港元": ("HKD", 1), "万港元": ("HKD", 10_000), "亿港元": ("HKD", 100_000_000),
    }
    for unit, (currency, magnitude) in money.items():
        assert unit_parts(unit) == (currency, magnitude, "money"), unit
    for unit in ("%", "％", "个百分点"):
        assert unit_parts(unit) == ("", 1, "percent"), unit
    assert unit_parts("点") == ("", 1, "index")
    for unit in ("台", "套", "只", "片", "吨", "GW", "GWh", "MW", "kW", ""):
        assert unit_parts(unit) == ("", 1, "count"), unit
    assert unit_parts("万台") == ("", 10_000, "count")
    assert unit_parts("亿台") == ("", 100_000_000, "count")


def test_unit_currency_and_scope_labels_match_existing_wording():
    assert unit_label("CNY", 1) == "元"
    assert unit_label("CNY", 10_000) == "万元"
    assert unit_label("CNY", 100_000_000) == "亿元"
    assert unit_label("USD", 1) == "美元"
    assert unit_label("USD", 10_000) == "万美元"
    assert unit_label("USD", 100_000_000) == "亿美元"
    assert unit_label("HKD", 1) == "港元"
    assert unit_label("HKD", 10_000) == "万港元"
    assert unit_label("HKD", 100_000_000) == "亿港元"
    assert currency_label("CNY") == "人民币"
    assert currency_label("USD") == "美元"
    assert currency_label("HKD") == "港元"
    assert currency_label("EUR") == "EUR"
    assert currency_label("") == ""
    assert scope_label("consolidated") == "合并口径"
    assert scope_label("parent") == "母公司口径"
    assert scope_label("") == "未标注"
    assert scope_label("other") == "other"


def test_scope_near_reads_a_24_before_and_16_after_window_with_earliest_keyword_priority():
    text = "2025年度合并口径营业收入为1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == "consolidated"
    text = "2025年度母公司口径营业收入为1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == "parent"
    text = "2025年度营业收入为1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == ""
    # The earliest keyword in the window wins.
    text = "合并报表中母公司口径的营业收入为1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == "consolidated"
    text = "母公司报表与合并范围营业收入为1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == "parent"
    # 24 characters before and 16 characters after the amount are included.
    text = "合并" + "x" * 22 + "1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == "consolidated"
    text = "合并" + "x" * 23 + "1亿元"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == ""
    text = "1亿元" + "x" * 14 + "合并"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == "consolidated"
    text = "1亿元" + "x" * 16 + "合并"
    amount = text.index("1亿元")
    assert scope_near(text, amount, amount + 3) == ""


def test_finite_decimal_removes_thousands_commas_and_rejects_invalid_or_non_finite():
    assert finite_decimal("1,234.50") == Decimal("1234.50")
    assert finite_decimal(" 1,234.5 ") == Decimal("1234.5")
    assert finite_decimal("-5") == Decimal("-5")
    assert finite_decimal("0") == Decimal("0")
    assert finite_decimal(0) == Decimal("0")
    assert finite_decimal(123) == Decimal("123")
    assert finite_decimal(Decimal("1.5")) == Decimal("1.5")
    assert finite_decimal("1e3") == Decimal("1E+3")
    for value in ("abc", "", "-", "12.3.4", "NaN", "sNaN", "Infinity", "-Infinity",
                  Decimal("NaN"), Decimal("Infinity"), None):
        assert finite_decimal(value) is None, value


def test_leading_number_reads_a_prefix_after_whitespace_with_finite_conversion():
    assert leading_number(" 1,234.5 万元") == Decimal("1234.5")
    assert leading_number("1,200万台") == Decimal("1200")
    assert leading_number("123abc") == Decimal("123")
    assert leading_number("12.5%") == Decimal("12.5")
    assert leading_number("  -12.5") is None
    assert leading_number("约 123") is None
    assert leading_number("abc") is None
    assert leading_number("") is None
    assert leading_number(None) is None
    assert leading_number("NaN") is None
    assert leading_number("Infinity") is None


def test_parse_dates_reads_chinese_and_iso_forms_sorted_and_ignores_invalids():
    assert parse_dates("2025年3月5日") == [(0, date(2025, 3, 5))]
    assert parse_dates("2025-03-05") == [(0, date(2025, 3, 5))]
    assert parse_dates("2025/3/5") == [(0, date(2025, 3, 5))]
    assert parse_dates("2025 年 3 月 5 日") == [(0, date(2025, 3, 5))]
    text = "2025年3月5日，2024-12-31，2025/1/2"
    assert parse_dates(text) == [
        (0, date(2025, 3, 5)),
        (text.index("2024-12-31"), date(2024, 12, 31)),
        (text.index("2025/1/2"), date(2025, 1, 2)),
    ]
    for text in ("2025年2月30日", "2025-02-30", "2025-13-01", "2025-00-10",
                 "2025-04-31", "1899-01-01", "2100年1月1日"):
        assert parse_dates(text) == [], text
    text = "2025年2月30日，2025年3月5日，2025-04-31，2024-12-31"
    assert parse_dates(text) == [
        (text.index("2025年3月5日"), date(2025, 3, 5)),
        (text.index("2024-12-31"), date(2024, 12, 31)),
    ]
    assert date_label(date(2025, 3, 5)) == "2025年3月5日"
    assert date_label(date(2024, 12, 31)) == "2024年12月31日"
    assert date_label(date(2025, 1, 1)) == "2025年1月1日"


def test_cutoff_date_uses_beijing_calendar_date_and_falls_back_to_empty():
    assert cutoff_date("") is None
    assert cutoff_date("   ") is None
    assert cutoff_date(None) is None
    assert cutoff_date("2026-06-01") == date(2026, 6, 1)
    assert cutoff_date("2026-06-01T12:00:00+08:00") == date(2026, 6, 1)
    assert cutoff_date("2026-06-01T15:59:59+00:00") == date(2026, 6, 1)
    assert cutoff_date("2026-06-01T16:00:00+00:00") == date(2026, 6, 2)
    assert cutoff_date("2026-06-01T20:00:00+00:00") == date(2026, 6, 2)
    for value in ("not-a-date", "2026-02-30", "2026-06-01T12:00:00", "2026-06"):
        assert cutoff_date(value) is None, value


def test_not_after_cutoff_treats_empty_cutoff_as_unbounded_and_includes_boundary():
    cutoff = date(2026, 6, 1)
    assert not_after_cutoff(date(2026, 6, 1), None) is True
    assert not_after_cutoff(date(2026, 6, 1), cutoff) is True
    assert not_after_cutoff(date(2026, 5, 31), cutoff) is True
    assert not_after_cutoff(date(2026, 6, 2), cutoff) is False
    assert not_after_cutoff(None, None) is True
    assert not_after_cutoff(None, cutoff) is False


def test_financial_comparability_short_circuits_in_documented_order():
    prior, current = _amount(period=_period(2024, "annual")), _amount(
        period=_period(2025, "annual"))
    assert financial_comparability(prior, current) == ComparisonVerdict("comparable")
    # Different years with the same grain are a normal prior/current pair.
    assert financial_comparability(prior, current).status == "comparable"
    # A missing grain on either side cannot trigger the period code.
    assert financial_comparability(
        _amount(period=_period(0, "")), current) == ComparisonVerdict("comparable")
    assert financial_comparability(
        _amount(period=None), current) == ComparisonVerdict("comparable")
    # Same three-month length but different quarter labels remains "period":
    # the financial side intentionally compares period labels, not lengths.
    assert financial_comparability(
        _amount(period=_period(2025, "quarter_1")),
        _amount(period=_period(2025, "quarter_3"))) == ComparisonVerdict(
        "not_comparable", "period")
    assert financial_comparability(
        _amount(period=_period(2024, "quarter_1")),
        _amount(period=_period(2025, "quarter_1"))) == ComparisonVerdict("comparable")
    # period beats currency, scope and prior zero/negative.
    assert financial_comparability(
        _amount(period=_period(2025, "quarter_1"), currency="USD", scope="parent", base="0"),
        _amount(period=_period(2025, "quarter_3"), currency="CNY", scope="consolidated")
    ) == ComparisonVerdict("not_comparable", "period")
    # currency beats scope.
    assert financial_comparability(
        _amount(period=_period(2025, "half"), currency="USD", scope="parent"),
        _amount(period=_period(2025, "half"), currency="CNY", scope="consolidated")
    ) == ComparisonVerdict("not_comparable", "currency")
    # scope needs both sides annotated and beats the foreign-currency check.
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), currency="USD", scope="parent"),
        _amount(period=_period(2025, "annual"), currency="USD", scope="consolidated")
    ) == ComparisonVerdict("not_comparable", "scope")
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), scope="parent"),
        _amount(period=_period(2025, "annual"), scope="")) == ComparisonVerdict("comparable")
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), scope=""),
        _amount(period=_period(2025, "annual"), scope="consolidated")
    ) == ComparisonVerdict("comparable")
    # foreign currency beats prior zero and negative.
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), currency="USD", base="100"),
        _amount(period=_period(2025, "annual"), currency="USD", base="120")
    ) == ComparisonVerdict("not_comparable", "foreign_currency")
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), currency="USD", base="0"),
        _amount(period=_period(2025, "annual"), currency="USD", base="120")
    ) == ComparisonVerdict("not_comparable", "foreign_currency")
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), currency="USD", base="-5"),
        _amount(period=_period(2025, "annual"), currency="USD", base="120")
    ) == ComparisonVerdict("not_comparable", "foreign_currency")
    # Only the prior base drives zero/negative handling.
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), base="0"),
        _amount(period=_period(2025, "annual"), base="120")
    ) == ComparisonVerdict("zero_denominator", "zero_denominator")
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), base="-5"),
        _amount(period=_period(2025, "annual"), base="120")
    ) == ComparisonVerdict("not_comparable", "negative_prior")
    assert financial_comparability(
        _amount(period=_period(2025, "annual"), base="100"),
        _amount(period=_period(2025, "annual"), base="0")
    ) == ComparisonVerdict("comparable")
    assert financial_comparability(
        DisclosureAmount(period=_period(2025, "annual"), currency="CNY"),
        _amount(period=_period(2025, "annual"))
    ) == ComparisonVerdict("zero_denominator", "zero_denominator")


def test_financial_comparability_accepts_the_existing_row_mapping_shape():
    assert financial_comparability(
        _financial_row(year=2024), _financial_row(year=2025)) == ComparisonVerdict("comparable")
    assert financial_comparability(
        _financial_row(grain="quarter_1"), _financial_row(grain="quarter_3")
    ) == ComparisonVerdict("not_comparable", "period")
    assert financial_comparability(
        _financial_row(currency="USD"), _financial_row(currency="CNY")
    ) == ComparisonVerdict("not_comparable", "currency")
    assert financial_comparability(
        _financial_row(scope="parent"), _financial_row(scope="consolidated")
    ) == ComparisonVerdict("not_comparable", "scope")
    assert financial_comparability(
        _financial_row(currency="USD"), _financial_row(currency="USD")
    ) == ComparisonVerdict("not_comparable", "foreign_currency")
    assert financial_comparability(
        _financial_row(base="0"), _financial_row(base="120")
    ) == ComparisonVerdict("zero_denominator", "zero_denominator")
    assert financial_comparability(
        _financial_row(base="-5"), _financial_row(base="120")
    ) == ComparisonVerdict("not_comparable", "negative_prior")
    # Rows without an explicit grain stay comparable, as in the old comparison.
    prior = {key: value for key, value in _financial_row().items() if key != "grain"}
    current = {key: value for key, value in _financial_row(year=2026).items() if key != "grain"}
    assert financial_comparability(prior, current) == ComparisonVerdict("comparable")


def test_industry_shared_comparability_short_circuits_and_uses_period_length():
    q1 = _amount(period=_period(2025, "quarter_1"), unit="万台", currency="")
    q3 = _amount(period=_period(2025, "quarter_3"), unit="万台", currency="")
    assert industry_shared_comparability(q1, q3) == ComparisonVerdict("comparable")
    # Same-length quarters compare on the industry side even when labels differ.
    assert industry_shared_comparability(
        _amount(period=_period(2025, "month_1"), unit="万台", currency=""),
        _amount(period=_period(2025, "month_12"), unit="万台", currency="")
    ) == ComparisonVerdict("comparable")
    assert industry_shared_comparability(
        _amount(period=_period(2024, "half"), unit="万台", currency=""),
        _amount(period=_period(2025, "half"), unit="万台", currency="")
    ) == ComparisonVerdict("comparable")
    # The raw unit string wins over currency and period length.
    assert industry_shared_comparability(
        _amount(period=_period(2025, "quarter_1"), unit="元", currency="CNY"),
        _amount(period=_period(2025, "half"), unit="万元", currency="USD")
    ) == ComparisonVerdict("not_comparable", "unit")
    assert industry_shared_comparability(
        _amount(period=_period(2025, "quarter_1"), unit="台", currency=""),
        _amount(period=_period(2025, "quarter_3"), unit="万台", currency="")
    ) == ComparisonVerdict("not_comparable", "unit")
    # With the same raw unit, currency wins over period length.
    assert industry_shared_comparability(
        _amount(period=_period(2025, "quarter_1"), unit="元", currency="CNY"),
        _amount(period=_period(2025, "half"), unit="元", currency="USD")
    ) == ComparisonVerdict("not_comparable", "currency")
    # Different grain kinds are not comparable even when their month count ties.
    assert industry_shared_comparability(
        _amount(period=_period(2025, "half"), unit="万台", currency=""),
        _amount(period=_period(2025, "quarter_2"), unit="万台", currency="")
    ) == ComparisonVerdict("not_comparable", "period")
    assert industry_shared_comparability(
        _amount(period=_period(2025, "annual"), unit="万台", currency=""),
        _amount(period=_period(2025, "quarter_4"), unit="万台", currency="")
    ) == ComparisonVerdict("not_comparable", "period")
    assert industry_shared_comparability(
        _amount(period=_period(2025, "quarter_2"), unit="万台", currency=""),
        _amount(period=_period(2025, "month_6"), unit="万台", currency="")
    ) == ComparisonVerdict("not_comparable", "period")
    # A missing grain only matches another missing grain.
    assert industry_shared_comparability(
        _amount(period=_period(0, ""), unit="万台", currency=""),
        _amount(period=_period(0, ""), unit="万台", currency="")
    ) == ComparisonVerdict("comparable")
    assert industry_shared_comparability(
        _amount(period=_period(0, ""), unit="万台", currency=""),
        _amount(period=_period(2025, "annual"), unit="万台", currency="")
    ) == ComparisonVerdict("not_comparable", "period")


def test_industry_shared_comparability_accepts_rows_and_ignores_publisher_and_caliber():
    assert industry_shared_comparability(
        _industry_row(grain="quarter_1"), _industry_row(grain="quarter_3")
    ) == ComparisonVerdict("comparable")
    assert industry_shared_comparability(
        _industry_row(grain="half"), _industry_row(grain="quarter_2")
    ) == ComparisonVerdict("not_comparable", "period")
    assert industry_shared_comparability(
        _industry_row(unit="台"), _industry_row(unit="万台")
    ) == ComparisonVerdict("not_comparable", "unit")
    assert industry_shared_comparability(
        _industry_row(unit="元", currency="CNY"),
        _industry_row(unit="元", currency="USD")
    ) == ComparisonVerdict("not_comparable", "currency")
    prior = {**_industry_row(grain="quarter_1"), "publisher": "国家统计局",
             "caliber": {"region": "中国大陆", "definition": "规模以上"}}
    current = {**_industry_row(grain="quarter_3"), "publisher": "工业和信息化部",
               "caliber": {"region": "全球", "definition": "重点企业"}}
    # Publisher and caliber checks stay in the industry section around this verdict.
    assert industry_shared_comparability(prior, current) == ComparisonVerdict("comparable")
