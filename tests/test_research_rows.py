"""Contract for the pure research-row vocabulary and display helpers.

The eight deterministic research sections must emit verifiable Markdown rows:
facts, calculations, inferences, gaps and method notes, with citation and
source tails, declarative period-change and valuation-range shapes, and
author-row guards. This module pins those shapes through the public
``aika.research_rows`` interface and the public ``aika.numeric_evidence``
recognisers only; it never imports another test module or a private helper.
"""
from __future__ import annotations

import ast
import copy
import re
import sys
from decimal import Decimal
from pathlib import Path

import pytest

import aika.numeric_evidence
import aika.research_rows
from aika.research_rows import (
    RISK_TRIGGER_WORDS,
    attribution,
    calculation_row,
    caliber_text,
    citation_tail,
    cited_item,
    fact_row,
    format_number,
    gap_row,
    inference_row,
    note_row,
    period_change_rows,
    source_tail,
    valuation_range_row,
)

ROW_KIND_LABELS = {
    "note_row": "说明行",
    "gap_row": "缺口行",
    "calculation_row": "计算行",
}


def _research_rows_tree() -> ast.Module:
    return ast.parse(Path(aika.research_rows.__file__).read_text(encoding="utf-8"))


def _author_row(row_name: str, label: str, text: str) -> str:
    if row_name == "note_row":
        return note_row(label, text)
    if row_name == "gap_row":
        return gap_row(text, label=label)
    if row_name == "calculation_row":
        return calculation_row(label, text)
    raise AssertionError(f"unknown author row: {row_name}")


def test_risk_trigger_words_are_the_publication_risk_vocabulary():
    assert RISK_TRIGGER_WORDS == ("风险", "不确定", "波动", "违约", "不及预期")


def test_citation_tail_preserves_order_skips_empty_values_and_controls_the_leading_space():
    assert citation_tail(["E1", "E2"]) == " [E1][E2]"
    assert citation_tail(["E1", "E2"], space_before=False) == "[E1][E2]"
    assert citation_tail(["", "E2", "E1"], space_before=False) == "[E2][E1]"
    assert citation_tail([]) == ""
    assert citation_tail(["", ""]) == ""
    assert citation_tail(iter(["E1", "E2"])) == " [E1][E2]"


def test_citation_tail_keeps_repeated_observations_in_input_order():
    assert citation_tail(["E5", "E5", "E1"], space_before=False) == "[E5][E5][E1]"


def test_source_tail_strips_skips_empty_and_deduplicates_by_first_seen_order():
    assert source_tail(["2025年年度报告"]) == "（来源：2025年年度报告）"
    assert source_tail([" 2025年年度报告 ", "2026年临时公告", "2025年年度报告",
                        "", "  "]) == "（来源：2025年年度报告、2026年临时公告）"
    assert source_tail([]) == ""
    assert source_tail(["", "  "]) == ""


def test_attribution_joins_citations_before_sources():
    assert attribution(
        ["E1", "E2"], ["2025年年度报告", "2026年临时公告"],
    ) == " [E1][E2]（来源：2025年年度报告、2026年临时公告）"
    assert attribution(["E1"], [], space_before=False) == "[E1]"
    assert attribution([], ["2025年年度报告"]) == "（来源：2025年年度报告）"
    assert attribution() == ""


def test_cited_item_supports_optional_kind_and_space_before():
    assert cited_item("2025年第三季度 1,200万台", citations=["E6"]) == (
        "2025年第三季度 1,200万台 [E6]")
    assert cited_item(
        "行业景气指标方向上升", kind="事实", citations=["E6"],
        sources=["AI服务器行业统计季报"], space_before=False,
    ) == ("行业景气指标方向上升（事实）[E6]（来源：AI服务器行业统计季报）")
    assert cited_item("营业收入同期方向增长", kind="计算", citations=["E1"]) == (
        "营业收入同期方向增长（计算） [E1]")
    assert cited_item("无引用条目") == "无引用条目"
    assert cited_item("x", kind="事实", sources=["报告"], space_before=False) == (
        "x（事实）（来源：报告）")


def test_cited_item_and_source_tail_compose_observation_rows():
    text = "；".join([
        cited_item("2025年第三季度 1,200万台", citations=["E6"]),
        cited_item("2025年第四季度 1,500万台", citations=["E6"]),
    ]) + source_tail(["AI服务器行业统计季报"])
    assert text == ("2025年第三季度 1,200万台 [E6]；2025年第四季度 1,500万台 [E6]"
                    "（来源：AI服务器行业统计季报）")


def test_fact_row_supports_labels_depths_and_empty_terminators():
    assert fact_row("主营业务", "公司主营业务为AI服务器") == (
        "- 主营业务：公司主营业务为AI服务器。")
    assert fact_row("", "缺少可核验事实") == "- 缺少可核验事实。"
    assert fact_row("期间与可比值", "2025年第三季度 1,200万台", depth=1) == (
        "  - 期间与可比值：2025年第三季度 1,200万台。")


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"citations": ["E1"]},
         "- 主营业务：公司主营业务为AI服务器 [E1]。"),
        ({"sources": ["2025年年度报告"]},
         "- 主营业务：公司主营业务为AI服务器（来源：2025年年度报告）。"),
        ({"citations": ["E1"], "sources": ["2025年年度报告"],
          "attribution_after_stop": True},
         "- 主营业务：公司主营业务为AI服务器。 [E1]（来源：2025年年度报告）"),
        ({"citations": ["E1"], "attribution_after_stop": True,
          "attribution_space": False},
         "- 主营业务：公司主营业务为AI服务器。[E1]"),
        ({"citations": ["E5"], "attribution_space": False},
         "- 主营业务：公司主营业务为AI服务器[E5]。"),
        ({"citations": ["E1"], "terminator": ""},
         "- 主营业务：公司主营业务为AI服务器 [E1]"),
        ({"terminator": ""},
         "- 主营业务：公司主营业务为AI服务器"),
        ({"attribution_after_stop": True},
         "- 主营业务：公司主营业务为AI服务器。"),
        ({"citations": ["E6", "E1"], "sources": ["A", "A", " B "]},
         "- 主营业务：公司主营业务为AI服务器 [E6][E1]（来源：A、B）。"),
    ],
)
def test_fact_row_attribution_combinations(kwargs, expected):
    assert fact_row("主营业务", "公司主营业务为AI服务器", **kwargs) == expected


@pytest.mark.parametrize("literal", ("%", "％", *RISK_TRIGGER_WORDS))
def test_fact_row_accepts_evidence_percent_and_risk_literals(literal):
    assert fact_row("竞争风险（公司正式披露）", f"证据原文含{literal}字面") == (
        f"- 竞争风险（公司正式披露）：证据原文含{literal}字面。")


def test_calculation_row_shapes_match_existing_calculation_lines():
    assert calculation_row("方向", "偏多；研究信心：中") == "- 方向：偏多；研究信心：中。"
    assert calculation_row("", "纯计算内容", depth=1) == "  - 纯计算内容。"
    assert calculation_row(
        "收入（计算）",
        "2024年度 40亿元 → 2025年度 50亿元，同期方向：增长（公式与复算见“财务与确定性计算”小节）",
        citations=["E1"], sources=["2025年年度报告"], attribution_after_stop=True,
    ) == ("- 收入（计算）：2024年度 40亿元 → 2025年度 50亿元，同期方向：增长"
          "（公式与复算见“财务与确定性计算”小节）。 [E1]（来源：2025年年度报告）")
    assert calculation_row(
        "区间变化",
        "3,150.20点 → 3,215.43点，变化 +65.23 点（上升）；仅描述区间内已发生行情",
        citations=["E5"], depth=1, attribution_after_stop=True, attribution_space=False,
    ) == ("  - 区间变化：3,150.20点 → 3,215.43点，变化 +65.23 点（上升）；"
          "仅描述区间内已发生行情。[E5]")


def test_calculation_row_allows_time_words_and_example_multiples():
    assert calculation_row(
        "当前市盈率（计算）",
        "行情 2026年4月10日 总市值 500亿元 ÷ 财务 2025年度 归母净利润 10亿元 "
        "对应 50 倍（仅作冻结输入对照，不构成高估或低估判断）",
    ) == ("- 当前市盈率（计算）：行情 2026年4月10日 总市值 500亿元 ÷ 财务 2025年度 "
          "归母净利润 10亿元 对应 50 倍（仅作冻结输入对照，不构成高估或低估判断）。")


def test_inference_row_shapes_and_embeds_cited_evidence():
    assert inference_row(
        "需求 → 订单（推断，方向一致）",
        "行业需求指标上升，且公司正式披露存在订单证据；两个已核验事实方向一致，"
        "但不构成需求转化为订单的因果证明",
    ) == ("- 需求 → 订单（推断，方向一致）：行业需求指标上升，且公司正式披露存在订单证据；"
          "两个已核验事实方向一致，但不构成需求转化为订单的因果证明。")
    assert inference_row("", "无条件断点说明", depth=1) == "  - 无条件断点说明。"
    evidence = cited_item(
        "公司AI服务器产品已批量供货", citations=["E1"], sources=["2025年年度报告"])
    assert inference_row("偏多情景（条件性）", f"依据：{evidence}") == (
        "- 偏多情景（条件性）：依据：公司AI服务器产品已批量供货 [E1]"
        "（来源：2025年年度报告）。")
    assert inference_row(
        "偏空情景（条件性）",
        "依据：公司面临市场竞争加剧和价格战风险 [E2]；失效条件：负面事件被澄清或撤回。",
        terminator="",
    ) == ("- 偏空情景（条件性）：依据：公司面临市场竞争加剧和价格战风险 [E2]；"
          "失效条件：负面事件被澄清或撤回。")


@pytest.mark.parametrize("literal", ("%", "％", *RISK_TRIGGER_WORDS))
def test_inference_row_accepts_evidence_percent_and_risk_literals(literal):
    assert inference_row("偏空情景（条件性）", f"依据：证据原文含{literal}字面") == (
        f"- 偏空情景（条件性）：依据：证据原文含{literal}字面。")


def test_gap_row_supports_default_bare_and_custom_labels():
    assert gap_row("营业收入的合并范围未在原文标注。") == (
        "- 资料缺口：营业收入的合并范围未在原文标注。")
    assert gap_row("缺少可核验的主营业务披露。", label="") == (
        "- 缺少可核验的主营业务披露。")
    assert gap_row("只有2025年第三季度单期取值；可用单期事实已保留。",
                   label="趋势缺口", depth=1) == (
        "  - 趋势缺口：只有2025年第三季度单期取值；可用单期事实已保留。")
    assert gap_row("只有单期行情，不能计算区间变化；可用单期事实已保留。",
                   label="区间变化缺口", depth=1) == (
        "  - 区间变化缺口：只有单期行情，不能计算区间变化；可用单期事实已保留。")
    assert gap_row("缺少证据", label="") == "- 缺少证据"


def test_gap_row_allows_periods_counts_metric_names_and_counter_evidence():
    assert gap_row("只有2025年第三季度单期取值；可用单期事实已保留。") == (
        "- 资料缺口：只有2025年第三季度单期取值；可用单期事实已保留。")
    assert gap_row("已排除晚于分析时点的行情记录 1 条（未显示其取值）。") == (
        "- 资料缺口：已排除晚于分析时点的行情记录 1 条（未显示其取值）。")
    assert gap_row("AI服务器出货量缺少发布机构，仅保留事实。") == (
        "- 资料缺口：AI服务器出货量缺少发布机构，仅保留事实。")
    assert gap_row("反证不足以判断。", label="") == "- 反证不足以判断。"


def test_note_row_supports_depth_terminator_and_empty_label():
    assert note_row("方法边界", "不生成跨维度评分") == "- 方法边界：不生成跨维度评分。"
    assert note_row(
        "公式",
        "股权价值下界 = 归母净利润 × 15 倍；股权价值上界 = 归母净利润 × 25 倍",
        depth=1,
    ) == ("  - 公式：股权价值下界 = 归母净利润 × 15 倍；"
          "股权价值上界 = 归母净利润 × 25 倍。")
    assert note_row(
        "研究信心依据",
        "正面与负面事件同时存在，方向相互抵消，研究信心为低。",
        terminator="",
    ) == "- 研究信心依据：正面与负面事件同时存在，方向相互抵消，研究信心为低。"
    assert note_row("", "两个周期的方向不一致：中长期基本面方向为偏多。",
                    terminator="") == "- 两个周期的方向不一致：中长期基本面方向为偏多。"


def test_note_row_allows_counter_evidence_numbers_and_time_words():
    assert note_row("方法边界", "证据中的反证不构成方向结论") == (
        "- 方法边界：证据中的反证不构成方向结论。")
    assert note_row("局限", "市盈率倍数区间 15 倍至 25 倍为固定示例参数") == (
        "- 局限：市盈率倍数区间 15 倍至 25 倍为固定示例参数。")
    for word in ("当前", "目前", "现在", "最新"):
        assert note_row("输入时点", f"{word}证据仅作参照") == (
            f"- 输入时点：{word}证据仅作参照。")


@pytest.mark.parametrize("row_name", tuple(ROW_KIND_LABELS))
@pytest.mark.parametrize("trigger", ("%", "％", *RISK_TRIGGER_WORDS))
def test_author_rows_reject_percent_and_risk_triggers_in_content(row_name, trigger):
    with pytest.raises(ValueError) as excinfo:
        _author_row(row_name, "方法边界", f"作者内容含{trigger}字面")
    message = str(excinfo.value)
    assert ROW_KIND_LABELS[row_name] in message
    assert row_name in message
    assert trigger in message


@pytest.mark.parametrize("row_name", tuple(ROW_KIND_LABELS))
@pytest.mark.parametrize("trigger", ("%", "％", *RISK_TRIGGER_WORDS))
def test_author_rows_reject_percent_and_risk_triggers_in_label(row_name, trigger):
    with pytest.raises(ValueError) as excinfo:
        _author_row(row_name, f"标签含{trigger}", "作者内容")
    message = str(excinfo.value)
    assert ROW_KIND_LABELS[row_name] in message
    assert row_name in message
    assert trigger in message


def test_period_change_rows_shape_is_supported_by_numeric_evidence():
    rows = period_change_rows(
        "营业收入", "2024年度", "40亿元", "2025年度", "50亿元",
        formula="(2025年度 50亿元 − 2024年度 40亿元) ÷ 2024年度 40亿元 = 25%",
        change_label="同期变化", direction="增长", change="25%",
        citations=["E1"], sources=["2025年年度报告"],
    )
    head, detail = rows.splitlines()
    assert head == ("- 营业收入：2024年度 40亿元 → 2025年度 50亿元。 "
                    "[E1]（来源：2025年年度报告）")
    assert detail == ("  公式：(2025年度 50亿元 − 2024年度 40亿元) ÷ 2024年度 40亿元 = 25%；"
                      "同期变化：增长 25%。 [E1]")
    observations = aika.numeric_evidence.quantities(
        "2024年度 营业收入 40亿元；2025年度 营业收入 50亿元",
        citation="E1", company="浪潮信息")
    assert aika.numeric_evidence.period_change(head, observations) == []
    outcomes = aika.numeric_evidence.period_change(detail, observations)
    assert [item["status"] for item in outcomes] == ["supported"]
    assert outcomes[0]["result_base"] == "0.25"


def test_period_change_rows_decline_direction_is_supported_by_the_same_formula():
    rows = period_change_rows(
        "经营活动产生的现金流量净额", "2024年度", "8亿元", "2025年度", "7亿元",
        formula="(2025年度 7亿元 − 2024年度 8亿元) ÷ 2024年度 8亿元 = -12.5%",
        change_label="同期变化", direction="下降", change="12.5%", citations=["E1"],
    )
    assert rows.splitlines()[1] == (
        "  公式：(2025年度 7亿元 − 2024年度 8亿元) ÷ 2024年度 8亿元 = -12.5%；"
        "同期变化：下降 12.5%。 [E1]")
    observations = aika.numeric_evidence.quantities(
        "2024年度 经营活动产生的现金流量净额 8亿元；"
        "2025年度 经营活动产生的现金流量净额 7亿元",
        citation="E1", company="浪潮信息")
    outcomes = aika.numeric_evidence.period_change(rows.splitlines()[1], observations)
    assert [item["status"] for item in outcomes] == ["supported", "supported"]
    assert outcomes[1]["kind"] == "period_change_magnitude"
    assert outcomes[1]["result_base"] == "0.125"


def test_period_change_rows_without_citations_still_keeps_formula_and_result_on_one_line():
    rows = period_change_rows(
        "营业收入", "2024年度", "40亿元", "2025年度", "50亿元",
        formula="(2025年度 50亿元 − 2024年度 40亿元) ÷ 2024年度 40亿元 = 25%",
        change_label="复算变化", direction="增长", change="25%",
    )
    assert rows == ("- 营业收入：2024年度 40亿元 → 2025年度 50亿元。\n"
                    "  公式：(2025年度 50亿元 − 2024年度 40亿元) ÷ 2024年度 40亿元 = 25%；"
                    "复算变化：增长 25%。")


def test_period_change_rows_rejects_inconsistent_result_and_non_declared_shape():
    observations = aika.numeric_evidence.quantities(
        "2024年度 营业收入 40亿元；2025年度 营业收入 50亿元",
        citation="E1", company="浪潮信息")
    inconsistent = period_change_rows(
        "营业收入", "2024年度", "40亿元", "2025年度", "50亿元",
        formula="(2025年度 50亿元 − 2024年度 40亿元) ÷ 2024年度 40亿元 = 30%",
        change_label="同期变化", direction="增长", change="30%", citations=["E1"],
    )
    outcomes = aika.numeric_evidence.period_change(
        inconsistent.splitlines()[1], observations)
    assert outcomes and outcomes[0]["status"] == "unsupported"
    assert all(item["status"] != "supported" for item in outcomes)
    non_declared = period_change_rows(
        "营业收入", "2024年度", "40亿元", "2025年度", "50亿元",
        formula="50亿元 ÷ 40亿元 - 1 = 25%",
        change_label="同期变化", direction="增长", change="25%", citations=["E1"],
    )
    assert aika.numeric_evidence.period_change(
        non_declared.splitlines()[1], observations) == []


def test_valuation_range_row_shape_is_supported_by_numeric_evidence():
    lower = {"operand": {"period": "2025年度", "raw": "10亿元"},
             "multiple": "15", "display": "150亿元"}
    upper = {"operand": {"period": "2025年度", "raw": "10亿元"},
             "multiple": "25", "display": "250亿元"}
    row = valuation_range_row(lower, upper, citations=["E1"])
    assert row == ("- 区间复算（示例方法，计算）：下界 2025年度 10亿元 × 15 倍 → 150亿元；"
                   "上界 2025年度 10亿元 × 25 倍 → 250亿元；"
                   "示例区间不构成目标价。[E1]")
    assert "%" not in row and "％" not in row
    assert valuation_range_row(lower, upper) == (
        "- 区间复算（示例方法，计算）：下界 2025年度 10亿元 × 15 倍 → 150亿元；"
        "上界 2025年度 10亿元 × 25 倍 → 250亿元；示例区间不构成目标价。")
    observations = aika.numeric_evidence.quantities(
        "2025年度 归属于上市公司股东的净利润 10亿元",
        citation="E1", company="浪潮信息")
    outcomes = aika.numeric_evidence.valuation_range(row, observations)
    assert [item["status"] for item in outcomes] == ["supported", "supported"]
    assert [item["role"] for item in outcomes] == ["下界", "上界"]


def test_valuation_range_row_does_not_recognize_inconsistent_or_unaligned_bounds():
    observations = aika.numeric_evidence.quantities(
        "2025年度 归属于上市公司股东的净利润 10亿元",
        citation="E1", company="浪潮信息")
    lower = {"operand": {"period": "2025年度", "raw": "10亿元"},
             "multiple": "15", "display": "150亿元"}
    wrong_upper = {"operand": {"period": "2025年度", "raw": "10亿元"},
                   "multiple": "25", "display": "260亿元"}
    outcomes = aika.numeric_evidence.valuation_range(
        valuation_range_row(lower, wrong_upper, citations=["E1"]), observations)
    assert [item["status"] for item in outcomes] == ["supported", "unsupported"]
    unaligned_upper = {"operand": {"period": "2024年度", "raw": "10亿元"},
                       "multiple": "25", "display": "250亿元"}
    outcomes = aika.numeric_evidence.valuation_range(
        valuation_range_row(lower, unaligned_upper, citations=["E1"]), observations)
    assert [item["status"] for item in outcomes] == ["supported", "pending"]


def test_valuation_range_row_accepts_extra_fields_and_does_not_mutate_inputs():
    lower = {"operand": {"period": "2025年度", "raw": "10亿元", "value": "1000000000"},
             "multiple": "15", "display": "150亿元", "unit": "亿元"}
    upper = {"operand": {"period": "2025年度", "raw": "10亿元"},
             "multiple": "25", "display": "250亿元", "role": "upper"}
    snapshot = copy.deepcopy((lower, upper))
    assert valuation_range_row(lower, upper, citations=["E1"]) == (
        "- 区间复算（示例方法，计算）：下界 2025年度 10亿元 × 15 倍 → 150亿元；"
        "上界 2025年度 10亿元 × 25 倍 → 250亿元；示例区间不构成目标价。[E1]")
    assert (lower, upper) == snapshot


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("0"), "0"),
        (Decimal("0.00"), "0"),
        (Decimal("12"), "12"),
        (Decimal("1234"), "1,234"),
        (Decimal("1000000"), "1,000,000"),
        (Decimal("1234.5"), "1,234.5"),
        (Decimal("1234.56"), "1,234.56"),
        (Decimal("1234.560"), "1,234.56"),
        (Decimal("12.30"), "12.3"),
        (Decimal("12.00"), "12"),
        (Decimal("2.344"), "2.34"),
        (Decimal("2.345"), "2.35"),
        (Decimal("999.995"), "1,000"),
        (Decimal("-2.345"), "-2.35"),
        (Decimal("-1234.5"), "-1,234.5"),
        (Decimal("0.004"), "0"),
        (Decimal("0.005"), "0.01"),
        (Decimal("-0.004"), "-0"),
        (Decimal("-0.001"), "-0"),
        (Decimal("-0.005"), "-0.01"),
    ],
)
def test_format_number(value, expected):
    assert format_number(value) == expected


def test_format_number_preserves_the_existing_negative_zero_boundary():
    assert format_number(Decimal("-0.004")) == "-0"
    assert format_number(Decimal("-0.00")) == "-0"


@pytest.mark.parametrize(
    ("caliber", "expected"),
    [
        ({"region": "中国大陆", "definition": "规模以上"}, "中国大陆、规模以上"),
        ({"region": "中国大陆"}, "中国大陆"),
        ({"definition": "规模以上"}, "规模以上"),
        ({}, "未标注"),
        ({"region": "", "definition": ""}, "未标注"),
        ({"region": None, "definition": None}, "未标注"),
        ({"region": " 中国大陆 ", "definition": "规模以上"}, " 中国大陆 、规模以上"),
        ({"region": "中国大陆", "definition": "规模以上", "unit": "万台"},
         "中国大陆、规模以上"),
    ],
)
def test_caliber_text(caliber, expected):
    assert caliber_text(caliber) == expected


def test_research_rows_imports_only_the_standard_library():
    tree = _research_rows_tree()
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "research_rows must not use relative imports"
            assert node.module
            imported.add(node.module.split(".")[0])
    assert "aika" not in imported
    assert imported <= set(sys.stdlib_module_names)
    assert imported


def test_research_rows_owns_no_section_headings():
    tree = _research_rows_tree()
    literals = [node.value for node in ast.walk(tree)
                if isinstance(node, ast.Constant) and isinstance(node.value, str)]
    assert not [literal for literal in literals if "## " in literal]
    assert not [node for node in ast.walk(tree)
                if isinstance(node, ast.Name) and node.id == "_HEADING"]


SECTION_MODULES = (
    "ai_business.py",
    "financial_analysis.py",
    "industry_analysis.py",
    "market_analysis.py",
    "growth_analysis.py",
    "valuation_analysis.py",
    "judgment_analysis.py",
    "investment_framework.py",
)
ROW_BUILDERS = frozenset({
    "fact_row",
    "calculation_row",
    "inference_row",
    "gap_row",
    "note_row",
    "period_change_rows",
    "valuation_range_row",
})
_ATTRIBUTION_LITERAL = re.compile(r"（来源：|来源：")
# An unescaped "[E" is a hand-written citation token; the escaped "\[E" in the
# strip_*_claims recognition regexes is deliberately not matched.
_CITATION_LITERAL = re.compile(r"(?<!\\)\[E")
_CITATION_FSTRING = re.compile(r"\[\{\}\]")
_DECLARED_SHAPES = ("公式：", "区间复算")


def _section_tree(name: str) -> ast.Module:
    path = Path(aika.research_rows.__file__).parent / name
    return ast.parse(path.read_text(encoding="utf-8"))


def _docstring_nodes(tree: ast.Module) -> set[int]:
    nodes: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                 ast.AsyncFunctionDef)):
            continue
        body = getattr(node, "body", [])
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            nodes.add(id(body[0].value))
    return nodes


def _hand_written_row_literals(tree: ast.Module) -> list[tuple[int, str, str]]:
    docstrings = _docstring_nodes(tree)
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue
            value = node.value
            if _ATTRIBUTION_LITERAL.search(value):
                findings.append((node.lineno, "attribution", value))
            if _CITATION_LITERAL.search(value):
                findings.append((node.lineno, "citation", value))
            if any(shape in value for shape in _DECLARED_SHAPES):
                findings.append((node.lineno, "declared shape", value))
        elif isinstance(node, ast.JoinedStr):
            template = "".join(
                "{}" if isinstance(part, ast.FormattedValue)
                else part.value if isinstance(part, ast.Constant)
                and isinstance(part.value, str) else ""
                for part in node.values)
            if _CITATION_FSTRING.search(template) or _CITATION_LITERAL.search(template):
                findings.append((node.lineno, "citation f-string", template))
    return findings


def test_eight_sections_delegate_attribution_and_declared_shapes_to_research_rows():
    for name in SECTION_MODULES:
        findings = _hand_written_row_literals(_section_tree(name))
        assert not findings, (name, findings)


def test_eight_sections_import_and_call_research_rows_row_builders():
    for name in SECTION_MODULES:
        tree = _section_tree(name)
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "aika.research_rows":
                imported.update(alias.name for alias in node.names)
        called = {node.func.id for node in ast.walk(tree)
                  if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)}
        assert "aika.research_rows" in {node.module for node in ast.walk(tree)
                                        if isinstance(node, ast.ImportFrom)}, name
        assert imported & ROW_BUILDERS, (name, sorted(imported))
        assert called & ROW_BUILDERS, (name, sorted(called))
        assert called & ROW_BUILDERS <= imported, (name, sorted(called & ROW_BUILDERS))


def test_research_rows_owns_the_declared_attribution_and_shape_literals():
    source = Path(aika.research_rows.__file__).read_text(encoding="utf-8")
    for literal in ("（来源：", "公式：", "区间复算"):
        assert literal in source, literal
