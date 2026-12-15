"""Application-layer ledger for one single-stock research run.

The ledger owns the fixed single-stock research pipeline: it reads the five
frozen scope fields (``company``, ``full_name``, ``stock_code``, ``as_of``,
``framework``), freezes the analysis-time eligible evidence cards once, calls
the eight public deterministic ``analyze_*`` functions in dependency order, and
exposes the ordered section analyses, the ordered ``result.<section>`` entries
and the ordered compact diagnostics projection.

It does not render sections, compose answers, read card prose or ownership, or
decide gaps, coverage, verification or publication; those stay with their
owning modules. The result entries keep the pre-existing ``result`` write
order, which differs from the analyze dependency order (financial before
market).
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Iterable, Mapping

from aika.ai_business import analyze_ai_business
from aika.financial_analysis import analyze_financials
from aika.growth_analysis import analyze_growth
from aika.industry_analysis import analyze_industry
from aika.investment_framework import analyze_framework
from aika.judgment_analysis import analyze_judgment
from aika.market_analysis import analyze_market
from aika.valuation_analysis import analyze_valuation


def _ai_business_diagnostics(analysis: Mapping[str, Any],
                             claims_removed: int) -> dict[str, Any]:
    return {
        "level": analysis.get("level"),
        "level_label": analysis.get("level_label"),
        "basis": analysis.get("basis"),
        "basis_label": analysis.get("basis_label"),
        "disclosed_ai_revenue": analysis.get("disclosed_ai_revenue"),
        "disclosed_ai_share": analysis.get("disclosed_ai_share"),
        "company_fact_count": len(analysis.get("company_facts") or []),
        "third_party_lead_count": len(analysis.get("third_party_leads") or []),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _financial_diagnostics(analysis: Mapping[str, Any],
                           claims_removed: int) -> dict[str, Any]:
    return {
        "version": analysis.get("version"),
        "metrics": {str(metric.get("key")): {
            "status": (metric.get("comparison") or {}).get("status"),
            "change": (metric.get("comparison") or {}).get("change"),
            "reason": (metric.get("comparison") or {}).get("reason"),
        } for metric in analysis.get("metrics") or []},
        "third_party_lead_count": len(analysis.get("third_party_leads") or []),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _market_diagnostics(analysis: Mapping[str, Any],
                        claims_removed: int) -> dict[str, Any]:
    return {
        "version": analysis.get("version"),
        "as_of": analysis.get("as_of"),
        "frozen": analysis.get("frozen"),
        "index_count": len(analysis.get("indices") or []),
        "indices": {str(index.get("name")): {
            "observation_count": len(index.get("observations") or []),
            "change_status": (index.get("change") or {}).get("status"),
            "direction": (index.get("change") or {}).get("direction"),
        } for index in analysis.get("indices") or []},
        "excluded_observation_count": analysis.get("excluded_count"),
        "service_failure_count": len(analysis.get("service_failures") or []),
        "service_failures": list(analysis.get("service_failures") or []),
        "unattributed_count": len(analysis.get("unattributed") or []),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _industry_diagnostics(analysis: Mapping[str, Any],
                          claims_removed: int) -> dict[str, Any]:
    return {
        "version": analysis.get("version"),
        "segment": analysis.get("segment"),
        "indicator_count": len(analysis.get("indicators") or []),
        "directions": {str(indicator.get("name")): {
            "status": (indicator.get("comparison") or {}).get("status"),
            "direction": (indicator.get("comparison") or {}).get("direction"),
        } for indicator in analysis.get("indicators") or []},
        "third_party_lead_count": len(analysis.get("third_party_leads") or []),
        "unattributed_count": len(analysis.get("unattributed") or []),
        "composite_score": analysis.get("composite_score"),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _growth_diagnostics(analysis: Mapping[str, Any],
                        claims_removed: int) -> dict[str, Any]:
    return {
        "version": analysis.get("version"),
        "chain": {str(stage.get("stage")): {
            "status": stage.get("status"),
            "direction": stage.get("direction"),
        } for stage in analysis.get("chain") or []},
        "link_statuses": [{"from": link.get("from"), "to": link.get("to"),
                           "status": link.get("status")}
                          for link in analysis.get("links") or []],
        "breakpoint_count": len(analysis.get("breakpoints") or []),
        "competitive_risk_count": len(analysis.get("competitive_risks") or []),
        "counter_evidence_count": len(analysis.get("counter_evidence") or []),
        "third_party_order_lead_count": len(
            analysis.get("third_party_order_leads") or []),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _valuation_diagnostics(analysis: Mapping[str, Any],
                           claims_removed: int) -> dict[str, Any]:
    return {
        "version": analysis.get("version"),
        "method": {
            "name": (analysis.get("method") or {}).get("name"),
            "status": (analysis.get("method") or {}).get("status"),
            "formal_use": (analysis.get("method") or {}).get("formal_use"),
        },
        "market_input_status": (analysis.get("inputs") or {}
                                ).get("market", {}).get("status"),
        "financial_input_status": (analysis.get("inputs") or {}
                                   ).get("financial", {}).get("status"),
        "current_pe": (analysis.get("current_pe") or {}).get("value"),
        "range_status": (analysis.get("range") or {}).get("status"),
        "range_reason_code": (analysis.get("range") or {}).get("reason_code"),
        "lower": (analysis.get("range") or {}).get("lower", {}).get("display"),
        "upper": (analysis.get("range") or {}).get("upper", {}).get("display"),
        "excluded_count": analysis.get("excluded_count"),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _judgment_diagnostics(analysis: Mapping[str, Any],
                          claims_removed: int) -> dict[str, Any]:
    horizons = analysis.get("horizons") or {}
    long_term = horizons.get("long_term") or {}
    short_term = horizons.get("short_term") or {}
    return {
        "version": analysis.get("version"),
        "long_term": {
            "status": long_term.get("status"),
            "direction": long_term.get("direction"),
            "confidence": long_term.get("confidence"),
            "conflict": (long_term.get("conflict") or {}).get("code", ""),
            "fact_count": len(long_term.get("facts") or []),
            "counter_evidence_count": len(long_term.get("counter_evidence") or []),
            "gap_count": len(long_term.get("gaps") or []),
        },
        "short_term": {
            "status": short_term.get("status"),
            "direction": short_term.get("direction"),
            "confidence": short_term.get("confidence"),
            "conflict": (short_term.get("conflict") or {}).get("code", ""),
            "positive_event_count": len(
                (short_term.get("events") or {}).get("positive") or []),
            "negative_event_count": len(
                (short_term.get("events") or {}).get("negative") or []),
            "third_party_event_count": len(
                (short_term.get("events") or {}).get("third_party") or []),
            "gap_count": len(short_term.get("gaps") or []),
        },
        "cycle_relation": (analysis.get("cycle_relation") or {}).get("status"),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


def _framework_diagnostics(analysis: Mapping[str, Any],
                           claims_removed: int) -> dict[str, Any]:
    framework_summary = analysis.get("framework") or {}
    return {
        "version": analysis.get("version"),
        "template_mode": analysis.get("template_mode"),
        "framework_id": framework_summary.get("id", ""),
        "framework_version": framework_summary.get("version", ""),
        "frozen": bool(framework_summary.get("frozen")),
        "dimension_count": len(analysis.get("dimensions") or []),
        "dimensions": {str(dimension.get("key")): {
            "status": dimension.get("status"),
            "rule_count": len(dimension.get("rules") or []),
            "record_count": len(dimension.get("records") or []),
            "gap_count": len(dimension.get("gaps") or []),
        } for dimension in analysis.get("dimensions") or []},
        "rule_count": analysis.get("rule_count"),
        "met_rule_count": analysis.get("met_rule_count"),
        "unmet_rule_count": analysis.get("unmet_rule_count"),
        "unknown_rule_count": analysis.get("unknown_rule_count"),
        "composite_score": analysis.get("composite_score"),
        "gaps": list(analysis.get("gaps") or []),
        "model_claims_removed": claims_removed,
    }


# One table owns the result key order, the analysis key it mirrors and the
# compact diagnostics projection; the analyze dependency order is separate.
_RESULT_DEFINITIONS = (
    ("ai_business_association", "ai_business", _ai_business_diagnostics),
    ("financial_analysis", "financial", _financial_diagnostics),
    ("market_analysis", "market", _market_diagnostics),
    ("industry_analysis", "industry", _industry_diagnostics),
    ("growth_analysis", "growth", _growth_diagnostics),
    ("valuation_analysis", "valuation", _valuation_diagnostics),
    ("judgment_analysis", "judgment", _judgment_diagnostics),
    ("framework_analysis", "framework", _framework_diagnostics),
)
_PROJECTIONS = {result_key: (analysis_key, projection) for
                result_key, analysis_key, projection in _RESULT_DEFINITIONS}


@dataclass(frozen=True)
class ResearchLedger:
    """Frozen ordered result of one single-stock research ledger build."""

    analyses: Mapping[str, Any]
    result_entries: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "analyses", MappingProxyType(dict(self.analyses)))
        object.__setattr__(self, "result_entries",
                           MappingProxyType(dict(self.result_entries)))

    def diagnostics(self, claims_removed: Mapping[str, int] | None = None
                    ) -> dict[str, dict[str, Any]]:
        """Project compact diagnostics in result order without mutating analyses."""
        counts = claims_removed or {}
        diagnostics: dict[str, dict[str, Any]] = {}
        for result_key, analysis in self.result_entries.items():
            if analysis is None:
                continue
            analysis_key, projection = _PROJECTIONS[result_key]
            diagnostics[result_key] = projection(analysis, counts.get(analysis_key, 0))
        return diagnostics


def build_research_ledger(scope: Mapping[str, Any], cards: Iterable[Any], *,
                          service_failures: Iterable[Mapping[str, Any]] = ()
                          ) -> ResearchLedger:
    """Run the eight public analyses for one frozen single-stock research scope."""
    scope = scope or {}
    company = str(scope.get("company") or "")
    full_name = str(scope.get("full_name") or "")
    stock_code = str(scope.get("stock_code") or "")
    as_of = str(scope.get("as_of") or "")
    framework = scope.get("framework")
    frozen_cards = list(cards)
    frozen_failures = list(service_failures)

    ai_business = analyze_ai_business(
        company, frozen_cards, full_name=full_name, stock_code=stock_code)
    market = analyze_market(
        company, frozen_cards, full_name=full_name, stock_code=stock_code,
        as_of=as_of, service_failures=frozen_failures)
    industry = analyze_industry(
        company, frozen_cards, full_name=full_name, stock_code=stock_code)
    financial = analyze_financials(
        company, frozen_cards, full_name=full_name, stock_code=stock_code)
    growth = analyze_growth(
        company, frozen_cards, full_name=full_name, stock_code=stock_code,
        industry_analysis=industry, financial_analysis=financial)
    valuation = analyze_valuation(
        company, frozen_cards, full_name=full_name, stock_code=stock_code,
        as_of=as_of, financial_analysis=financial)
    judgment = analyze_judgment(
        company, frozen_cards, full_name=full_name, stock_code=stock_code,
        as_of=as_of, ai_business=ai_business, market_analysis=market,
        industry_analysis=industry, financial_analysis=financial,
        growth_analysis=growth, valuation_analysis=valuation)
    framework_analysis = analyze_framework(
        company, frozen_cards, framework=framework, full_name=full_name,
        stock_code=stock_code, as_of=as_of, industry_analysis=industry,
        financial_analysis=financial)

    analyses = {
        "ai_business": ai_business,
        "market": market,
        "industry": industry,
        "financial": financial,
        "growth": growth,
        "valuation": valuation,
        "judgment": judgment,
        "framework": framework_analysis,
    }
    result_entries = {}
    for result_key, analysis_key, _projection in _RESULT_DEFINITIONS:
        analysis = analyses[analysis_key]
        if analysis is not None:
            result_entries[result_key] = analysis
    return ResearchLedger(analyses, result_entries)
