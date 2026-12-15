"""Public behaviour of the evidence card reader module."""
from __future__ import annotations

from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest

from aika.evidence_card import (
    SOURCE_COMPANY,
    SOURCE_THIRD_PARTY,
    ResearchScope,
    belongs_to,
    card_field,
    card_text,
    citation,
    citation_order,
    clause_negated,
    clauses,
    clean_clause,
    company_names,
    scope_cards,
    sentences,
    sorted_citations,
    source_class,
    source_text,
)


def test_source_class_uses_source_type_first_and_keeps_priority_chain():
    # A declared source_type wins over every fallback signal.
    assert source_class({
        "source_type": "company_annual_report", "kind": "dossier",
        "report_id": "news_000977", "source": "2025年年度报告点评", "source_tier": "2",
    }) == SOURCE_COMPANY
    assert source_class({
        "source_type": "broker_research", "kind": "graph", "report_id": "annual_000977_2025",
        "source": "2025年年度报告", "source_tier": "1",
    }) == SOURCE_THIRD_PARTY
    # Graph-like kinds are third-party leads before report IDs and titles.
    for kind in ("dossier", "company_ranking", "graphrag", "graphrag_path"):
        assert source_class({
            "kind": kind, "report_id": "annual_000977_2025",
            "source": "2025年年度报告", "source_tier": "1",
        }) == SOURCE_THIRD_PARTY, kind
    # Report IDs are checked before titles.
    assert source_class({
        "report_id": "annual_000977_2025", "source": "深度报告", "source_tier": "2",
    }) == SOURCE_COMPANY
    assert source_class({
        "report_id": "research_AP20260101", "source": "2025年年度报告", "source_tier": "1",
    }) == SOURCE_THIRD_PARTY
    # A third-party title keyword wins over a formal title and tier 1.
    assert source_class({
        "source": "2025年年度报告点评", "source_tier": "1", "kind": "graph",
    }) == SOURCE_THIRD_PARTY
    # Tier 2 is third-party even when the title looks like a formal report.
    assert source_class({
        "source": "2025年年度报告", "source_tier": "2", "kind": "rag",
    }) == SOURCE_THIRD_PARTY
    # A formal title is company disclosure; tier 1 graph without a title is too.
    assert source_class({
        "source": "2025年年度报告", "source_tier": "1", "kind": "rag",
    }) == SOURCE_COMPANY
    assert source_class({
        "source": "公司资料", "source_tier": "1", "kind": "graph",
    }) == SOURCE_COMPANY
    # Title matching reads source, source_title and title together.
    assert source_class({"source_title": "深度研究报告"}) == SOURCE_THIRD_PARTY
    assert source_class({"title": "2025年年度报告"}) == SOURCE_COMPANY
    # Unknown or missing signals fall back to third-party.
    assert source_class({"source": "公司官网"}) == SOURCE_THIRD_PARTY
    assert source_class({}) == SOURCE_THIRD_PARTY


def test_card_field_card_text_source_text_and_citation_fallbacks():
    card = SimpleNamespace(
        evidence="  第一行\n\t第二行  ",
        text="备选正文", evidence_span="区间正文",
        source="  ", source_title="来源标题", title="标题",
        citation_id=" E7 ",
    )
    assert card_field(card, "title") == "标题"
    assert card_field(card, "missing") == ""
    assert card_field({"page": 12}, "page") == "12"
    assert card_field({"title": None}, "title") == ""
    assert card_text(card) == "第一行 第二行"
    assert card_text({"evidence": " ", "text": "文本\n正文", "evidence_span": "区间"}) == "文本 正文"
    assert card_text({"evidence": "", "text": "", "evidence_span": " 区间\n正文 "}) == "区间 正文"
    assert card_text({"evidence": "", "text": "", "evidence_span": ""}) == ""
    assert source_text(card) == "来源标题"
    assert source_text(SimpleNamespace(source="", source_title=" ", title="标题")) == "标题"
    assert source_text({"source": " 来源 ", "source_title": "标题"}) == "来源"
    assert source_text({}) == ""
    assert citation(card) == "E7"
    assert citation({"citation_id": None}) == ""
    assert citation({}) == ""


def test_citation_order_and_sorted_citations_sort_numerically_and_dedupe():
    assert citation_order("E2") == (2, "E2")
    assert citation_order("E10") == (10, "E10")
    assert citation_order("X") == (999999, "X")
    assert citation_order("") == (999999, "")
    assert sorted_citations(["E10", "E2", " E1 ", "E2", "", None, "X", "A"]) == [
        "E1", "E2", "E10", "A", "X"]
    assert sorted_citations([]) == []
    assert sorted_citations(iter(["E3", "E1", "E3"])) == ["E1", "E3"]


def test_company_names_include_directory_aliases_and_dedupe():
    assert company_names(ResearchScope(company="浪潮信息", stock_code="000977")) == [
        "浪潮信息", "浪潮电子信息产业股份有限公司", "Inspur"]
    assert company_names(ResearchScope(
        company="浪潮信息", full_name="浪潮电子信息产业股份有限公司", stock_code="000977",
    )) == ["浪潮信息", "浪潮电子信息产业股份有限公司", "Inspur"]
    assert company_names(ResearchScope(company=" 浪潮信息 ", full_name=" 浪潮信息 ")) == [
        "浪潮信息", "浪潮电子信息产业股份有限公司", "Inspur"]
    assert company_names(ResearchScope(full_name=" 某股份有限公司 ")) == ["某股份有限公司"]
    assert company_names(ResearchScope(company="未收录公司")) == ["未收录公司"]
    assert company_names(ResearchScope()) == []


def test_company_names_keep_fallback_when_company_directory_is_unavailable(monkeypatch):
    import aika.domain_lexicon

    def unavailable():
        raise RuntimeError("company directory unavailable")

    monkeypatch.setattr(aika.domain_lexicon, "company_lookup", unavailable)
    assert company_names(ResearchScope(
        company="浪潮信息", full_name="浪潮电子信息产业股份有限公司", stock_code="000977",
    )) == ["浪潮信息", "浪潮电子信息产业股份有限公司"]
    assert company_names(ResearchScope(company="浪潮信息")) == ["浪潮信息"]


def test_research_scope_is_a_frozen_value():
    scope = ResearchScope(company="浪潮信息", full_name="浪潮电子信息产业股份有限公司",
                          stock_code="000977")
    assert scope.company == "浪潮信息"
    assert scope.full_name == "浪潮电子信息产业股份有限公司"
    assert scope.stock_code == "000977"
    assert ResearchScope() == ResearchScope(company="", full_name="", stock_code="")
    with pytest.raises(FrozenInstanceError):
        scope.company = "中科曙光"


def test_belongs_to_checks_company_field_body_title_and_source():
    scope = ResearchScope(company="浪潮信息", full_name="浪潮电子信息产业股份有限公司",
                          stock_code="000977")
    assert belongs_to({"company": "浪潮信息", "evidence": "正文"}, scope) is True
    assert belongs_to({"company": "浪潮电子信息产业股份有限公司", "evidence": "正文"}, scope) is True
    assert belongs_to({"company": "浪潮", "evidence": "正文"}, scope) is True
    assert belongs_to({"company": "中科曙光", "evidence": "正文"}, scope) is False
    assert belongs_to({"company": "浪潮信息", "evidence": "  "}, scope) is False
    assert belongs_to({"evidence": "浪潮信息发布公告。"}, scope) is True
    assert belongs_to({"evidence": "公告正文", "title": "浪潮电子信息产业股份有限公司公告"}, scope) is True
    assert belongs_to({"evidence": "公告正文", "source": "Inspur 2026"}, scope) is True
    assert belongs_to({"evidence": "公告正文", "source": "A股市场行情日报"}, scope) is False
    assert belongs_to({"evidence": "浪潮信息发布公告。"}, ResearchScope()) is False
    assert belongs_to(SimpleNamespace(evidence="Inspur 公告", company=""),
                      scope) is True


def test_scope_cards_filters_preserving_order_and_accepts_iterables():
    scope = ResearchScope(company="浪潮信息", full_name="浪潮电子信息产业股份有限公司",
                          stock_code="000977")
    matching = {"citation_id": "E1", "company": "浪潮信息", "evidence": "正文"}
    alias_match = {"citation_id": "E2", "company": "浪潮电子信息产业股份有限公司",
                   "evidence": "正文"}
    body_match = {"citation_id": "E3", "company": "", "evidence": "浪潮信息2026年公告"}
    other = {"citation_id": "E4", "company": "中科曙光", "evidence": "正文"}
    empty_body = {"citation_id": "E5", "company": "浪潮信息", "evidence": ""}
    cards = [matching, other, empty_body, body_match, alias_match]
    assert scope_cards(cards, scope) == [matching, body_match, alias_match]
    assert scope_cards(iter(cards), scope) == [matching, body_match, alias_match]
    assert scope_cards(cards, ResearchScope()) == []
    assert scope_cards([], scope) == []
    assert cards == [matching, other, empty_body, body_match, alias_match]


def test_sentences_split_on_terminal_punctuation_trim_and_drop_empty():
    assert sentences("第一句。第二句；第三句;第四句！第五句？\n第六句") == [
        "第一句。", "第二句；", "第三句;", "第四句！", "第五句？", "第六句"]
    assert sentences("甲，乙。丙") == ["甲，乙。", "丙"]
    assert sentences("  \n ") == []
    assert sentences("") == []


def test_clauses_split_on_chinese_and_ascii_commas_and_trim():
    assert clauses("甲公司，乙业务, 丙业务 ") == ["甲公司", "乙业务", "丙业务"]
    assert clauses("无逗号") == ["无逗号"]
    assert clauses("， , ") == []
    assert clauses("") == []


def test_clause_negated_detects_negation_phrases_without_matching_affirmatives():
    for clause in (
        "公司未披露AI收入", "公司未提及相关业务", "公司尚无相关产品",
        "公司暂未产生收入", "公司不存在该业务", "公司不涉及该领域",
        "公司不含该产品", "公司尚未形成收入",
    ):
        assert clause_negated(clause) is True, clause
    for clause in ("公司已披露AI收入", "公司已批量供货", "公司属于该行业", ""):
        assert clause_negated(clause) is False, clause


def test_clean_clause_strips_markup_numbers_years_and_trailing_connectors():
    assert clean_clause("  - | ## 2025年公司AI服务器收入为10亿元 |  ") == "公司AI服务器收入"
    assert clean_clause("2025年度公司营业收入为50亿元") == "公司营业收入"
    assert clean_clause("公司订单金额为 1,200 万元") == "公司订单金额"
    assert clean_clause("公司AI收入占比为20%") == "公司AI收入占比"
    assert clean_clause("公司客户数为12") == "公司客户数"
    assert clean_clause("公司主要产品为AI服务器。") == "公司主要产品为AI服务器"
    assert clean_clause("公司经营稳定，。") == "公司经营稳定"
    assert clean_clause("## 标题") == "标题"
    assert clean_clause("第一 | 第二") == "第一 第二"
    assert clean_clause("，,。；;：:") == ""
    assert clean_clause("   ") == ""
