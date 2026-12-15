"""Fixed-corpus fidelity for the single-stock research ledger.

``tests/fixtures/research_ledger.json`` was captured from the pre-ledger runner
wiring and diagnostics projection (baseline ``39e5cb5``/``7a4ecc3``, before the
ledger existed) on the synthetic corpus and two frozen scopes. The ledger is
checked against that baseline rather than against itself; this module only uses
the public ledger interface and the fixture, and never rebuilds the
eight-section analyze chain. The boundary tests inspect the runner and ledger
source through the AST so the analyze DAG and the diagnostics projection stay
owned by the ledger alone.
"""
from __future__ import annotations

import ast
import copy
import json
from pathlib import Path

import aika.ai_business
import aika.financial_analysis
import aika.growth_analysis
import aika.industry_analysis
import aika.investment_framework
import aika.judgment_analysis
import aika.langgraph_runner
import aika.market_analysis
import aika.research_ledger
import aika.valuation_analysis
from aika.research_ledger import ResearchLedger, build_research_ledger

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "research_ledger.json").read_text(encoding="utf-8"))
SCENARIOS = FIXTURE["scenarios"]
SCENARIO_NAMES = ("generic", "framework")

ANALYSIS_ORDER = ("ai_business", "market", "industry", "financial", "growth",
                  "valuation", "judgment", "framework")
RESULT_ORDER = ("ai_business_association", "financial_analysis", "market_analysis",
                "industry_analysis", "growth_analysis", "valuation_analysis",
                "judgment_analysis", "framework_analysis")
RESULT_TO_ANALYSIS = {
    "ai_business_association": "ai_business",
    "financial_analysis": "financial",
    "market_analysis": "market",
    "industry_analysis": "industry",
    "growth_analysis": "growth",
    "valuation_analysis": "valuation",
    "judgment_analysis": "judgment",
    "framework_analysis": "framework",
}
FRAMEWORK_DIMENSIONS = ("industry_theme", "style_factor", "company_attribute",
                        "industry_prosperity")
ANALYZE_IMPORTS = {
    "analyze_ai_business": "aika.ai_business",
    "analyze_market": "aika.market_analysis",
    "analyze_industry": "aika.industry_analysis",
    "analyze_financials": "aika.financial_analysis",
    "analyze_growth": "aika.growth_analysis",
    "analyze_valuation": "aika.valuation_analysis",
    "analyze_judgment": "aika.judgment_analysis",
    "analyze_framework": "aika.investment_framework",
}
ANALYSIS_MODULE_PATHS = frozenset(ANALYZE_IMPORTS.values())
ANALYSIS_MODULES = {
    "aika.ai_business": aika.ai_business,
    "aika.financial_analysis": aika.financial_analysis,
    "aika.industry_analysis": aika.industry_analysis,
    "aika.market_analysis": aika.market_analysis,
    "aika.growth_analysis": aika.growth_analysis,
    "aika.valuation_analysis": aika.valuation_analysis,
    "aika.judgment_analysis": aika.judgment_analysis,
    "aika.investment_framework": aika.investment_framework,
}
# Candidate 05 moved the two shared format helpers into aika.research_rows, so
# no private cross-module imports remain among the eight sections.
REMAINING_PRIVATE_CROSS_IMPORTS: set[tuple[str, str, str]] = set()
FORBIDDEN_LEDGER_MODULES = frozenset(
    ("section_composition", "evidence_card", "period_amount", "numeric_evidence"))


def _canonical(value):
    """JSON text keeps mapping insertion order and exact scalar types."""
    return json.dumps(value, ensure_ascii=False)


def _module_tree(module):
    return ast.parse(Path(module.__file__).read_text(encoding="utf-8"))


def _absolute_module(node):
    module = node.module or ""
    if node.level:
        return ("aika." + module) if module else "aika"
    return module


def _imported_names(tree):
    """Yield (absolute module, imported name) for every import statement."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                yield _absolute_module(node), alias.name
        elif isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name, ""


def _called_names(tree):
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                names.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                names.add(node.func.attr)
    return names


def _string_literals(tree):
    return {node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)}


def _ledger(scenario):
    return build_research_ledger(
        scenario["scope"], scenario["cards"], service_failures=scenario["service_failures"])


class _CountingCards:
    """Iterable that records how many times the ledger asks it for cards."""

    def __init__(self, cards):
        self.cards = list(cards)
        self.iterations = 0

    def __iter__(self):
        self.iterations += 1
        return iter(self.cards)


def test_both_scenarios_reproduce_baseline_result_entries_and_diagnostics():
    for name in SCENARIO_NAMES:
        scenario = SCENARIOS[name]
        ledger = _ledger(scenario)
        assert isinstance(ledger, ResearchLedger)

        actual_result = dict(ledger.result_entries)
        assert list(actual_result) == list(scenario["result"]) == list(RESULT_ORDER)
        assert _canonical(actual_result) == _canonical(scenario["result"]), name

        actual_diagnostics = ledger.diagnostics(scenario["claims_removed"])
        assert list(actual_diagnostics) == list(scenario["diagnostics"]) == list(RESULT_ORDER)
        assert _canonical(actual_diagnostics) == _canonical(scenario["diagnostics"]), name

        claims = scenario["claims_removed"]
        assert len(claims) == len(set(claims.values())) == 8
        assert all(claims.values())
        for result_key, section in RESULT_TO_ANALYSIS.items():
            assert (actual_diagnostics[result_key]["model_claims_removed"]
                    == claims[section])


def test_analyses_keep_dependency_order_and_refer_to_the_same_result_objects():
    for name in SCENARIO_NAMES:
        scenario = SCENARIOS[name]
        ledger = _ledger(scenario)
        analyses = dict(ledger.analyses)
        assert tuple(analyses) == ANALYSIS_ORDER, name
        assert all(analyses[section] is not None for section in ANALYSIS_ORDER)
        for result_key, section in RESULT_TO_ANALYSIS.items():
            assert analyses[section] is ledger.result_entries[result_key]
            assert _canonical(analyses[section]) == _canonical(scenario["result"][result_key])


def test_diagnostics_default_missing_counts_to_zero_and_never_mutate_analyses():
    for name in SCENARIO_NAMES:
        scenario = SCENARIOS[name]
        ledger = _ledger(scenario)
        results_before = _canonical(dict(ledger.result_entries))
        analyses_before = _canonical(dict(ledger.analyses))

        defaults = ledger.diagnostics({})
        repeated = ledger.diagnostics({})
        assert _canonical(defaults) == _canonical(repeated)
        assert defaults["market_analysis"]["service_failures"] is not repeated[
            "market_analysis"]["service_failures"]
        assert list(defaults) == list(scenario["diagnostics"])
        for result_key, expected in scenario["diagnostics"].items():
            actual = defaults[result_key]
            assert actual["model_claims_removed"] == 0
            assert _canonical({key: value for key, value in actual.items()
                               if key != "model_claims_removed"}) == _canonical({
                key: value for key, value in expected.items()
                if key != "model_claims_removed"})

        partial = ledger.diagnostics({"ai_business": 5})
        assert partial["ai_business_association"]["model_claims_removed"] == 5
        assert all(partial[key]["model_claims_removed"] == 0
                   for key in list(partial)[1:])

        # Caller mutation of a returned projection must not leak into the next call.
        first = ledger.diagnostics(scenario["claims_removed"])
        first["ai_business_association"]["gaps"].append("caller mutation")
        first["financial_analysis"]["metrics"]["revenue"]["status"] = "mutated"
        first["market_analysis"]["service_failures"].append({"tool": "injected"})
        second = ledger.diagnostics(scenario["claims_removed"])
        assert _canonical(second) == _canonical(scenario["diagnostics"])
        assert _canonical(dict(ledger.result_entries)) == results_before
        assert _canonical(dict(ledger.analyses)) == analyses_before


def test_cards_are_frozen_once_in_order_and_inputs_are_not_mutated():
    for name in SCENARIO_NAMES:
        scenario = SCENARIOS[name]
        scope = copy.deepcopy(scenario["scope"])
        scope_before = copy.deepcopy(scope)
        cards = copy.deepcopy(scenario["cards"])
        cards_before = copy.deepcopy(cards)
        failures = copy.deepcopy(scenario["service_failures"])
        counting = _CountingCards(cards)

        ledger = build_research_ledger(scope, counting, service_failures=iter(failures))

        assert counting.iterations == 1, name
        assert scope == scope_before
        assert cards == cards_before
        assert failures == scenario["service_failures"]
        assert _canonical(dict(ledger.result_entries)) == _canonical(scenario["result"])
        assert _canonical(ledger.diagnostics(scenario["claims_removed"])) == _canonical(
            scenario["diagnostics"])


def test_only_the_five_scope_fields_affect_the_ledger():
    for name in SCENARIO_NAMES:
        scenario = SCENARIOS[name]
        full = _ledger(scenario)
        five_fields = {key: scenario["scope"][key] for key in
                       ("company", "full_name", "stock_code", "as_of", "framework")}
        minimal = build_research_ledger(five_fields, scenario["cards"],
                                        service_failures=scenario["service_failures"])
        assert _canonical(dict(minimal.result_entries)) == _canonical(
            dict(full.result_entries)), name
        assert _canonical(minimal.diagnostics(scenario["claims_removed"])) == _canonical(
            full.diagnostics(scenario["claims_removed"]))

        altered = {**scenario["scope"], "fundamental_months": {"min": 1, "max": 1},
                   "event_months": {"min": 9, "max": 9}, "market": "SH",
                   "template_version": 99, "framework_id": "other",
                   "framework_version": "v9", "unrelated": ["ignored"]}
        changed = build_research_ledger(altered, scenario["cards"],
                                        service_failures=scenario["service_failures"])
        assert _canonical(dict(changed.result_entries)) == _canonical(
            dict(full.result_entries))
        assert _canonical(changed.diagnostics(scenario["claims_removed"])) == _canonical(
            full.diagnostics(scenario["claims_removed"]))


def test_missing_as_of_and_framework_default_to_empty_string_and_generic_template():
    scenario = SCENARIOS["generic"]
    base_scope = {key: scenario["scope"][key] for key in
                  ("company", "full_name", "stock_code")}
    explicit_scope = {**base_scope, "as_of": "", "framework": None}
    base = build_research_ledger(base_scope, scenario["cards"],
                                 service_failures=scenario["service_failures"])
    explicit = build_research_ledger(explicit_scope, scenario["cards"],
                                     service_failures=scenario["service_failures"])
    assert _canonical(dict(base.result_entries)) == _canonical(
        dict(explicit.result_entries))
    assert _canonical(base.diagnostics(scenario["claims_removed"])) == _canonical(
        explicit.diagnostics(scenario["claims_removed"]))

    diagnostics = base.diagnostics(scenario["claims_removed"])
    assert diagnostics["framework_analysis"]["template_mode"] == "generic"
    assert diagnostics["framework_analysis"]["framework_id"] == ""
    assert diagnostics["framework_analysis"]["framework_version"] == ""
    assert diagnostics["framework_analysis"]["frozen"] is False
    assert diagnostics["market_analysis"]["as_of"] == ""
    for section in ("market_analysis", "valuation_analysis", "judgment_analysis",
                    "framework_analysis"):
        assert base.result_entries[section]["as_of"] == "", section
    # Without as_of there is no cutoff, so the later quote is no longer excluded.
    market = base.result_entries["market_analysis"]
    assert market["excluded_count"] == 0
    assert diagnostics["market_analysis"]["excluded_observation_count"] == 0
    shanghai = next(index for index in market["indices"] if index["name"] == "上证指数")
    assert "2026-04-13" in [item["date"] for item in shanghai["observations"]]


def test_empty_identity_keeps_eight_none_analyses_and_empty_results_and_diagnostics():
    cards = SCENARIOS["generic"]["cards"]
    scopes = ({}, {"company": "", "stock_code": ""},
              {"company": "", "full_name": "示例公司", "stock_code": "",
               "as_of": "2026-04-12T18:00:00+08:00", "framework": None})
    for scope in scopes:
        ledger = build_research_ledger(scope, cards)
        assert tuple(ledger.analyses) == ANALYSIS_ORDER
        assert all(ledger.analyses[section] is None for section in ANALYSIS_ORDER)
        assert dict(ledger.result_entries) == {}
        assert ledger.diagnostics({}) == {}
        assert ledger.diagnostics({"ai_business": 3}) == {}


def test_scenario_wiring_intent_is_visible_in_results_and_diagnostics():
    generic = SCENARIOS["generic"]
    generic_ledger = _ledger(generic)
    generic_result = dict(generic_ledger.result_entries)
    generic_diagnostics = generic_ledger.diagnostics(generic["claims_removed"])

    framework_analysis = generic_diagnostics["framework_analysis"]
    assert framework_analysis["template_mode"] == "generic"
    assert framework_analysis["framework_id"] == ""
    assert framework_analysis["framework_version"] == ""
    assert framework_analysis["frozen"] is False
    assert framework_analysis["dimension_count"] == 4
    assert tuple(framework_analysis["dimensions"]) == FRAMEWORK_DIMENSIONS
    assert all(entry["rule_count"] == 0
               for entry in framework_analysis["dimensions"].values())

    market = generic_diagnostics["market_analysis"]
    assert market["service_failure_count"] == len(generic["service_failures"]) == 1
    assert market["service_failures"] == generic_result["market_analysis"]["service_failures"]
    assert [row["reason_code"] for row in market["service_failures"]] == [
        row["retrieval_outcome"] for row in generic["service_failures"]]
    assert market["excluded_observation_count"] == 1
    assert market["excluded_observation_count"] == generic_result[
        "market_analysis"]["excluded_count"]
    assert generic_result["market_analysis"]["excluded"][0]["reason"] == "行情日期晚于分析时点"
    assert market["unattributed_count"] >= 1
    assert generic_diagnostics["industry_analysis"]["third_party_lead_count"] >= 1
    assert generic_diagnostics["industry_analysis"]["unattributed_count"] >= 1
    assert generic_diagnostics["ai_business_association"]["company_fact_count"] >= 1
    assert generic_diagnostics["ai_business_association"]["third_party_lead_count"] >= 1
    assert generic_diagnostics["financial_analysis"]["third_party_lead_count"] >= 1
    growth = generic_diagnostics["growth_analysis"]
    assert tuple(growth["chain"]) == ("demand", "order", "revenue", "profit")
    assert growth["breakpoint_count"] >= 1
    assert growth["competitive_risk_count"] >= 1
    assert growth["counter_evidence_count"] >= 1
    assert growth["third_party_order_lead_count"] >= 1
    assert generic_diagnostics["valuation_analysis"]["range_status"] == "computed"
    judgment = generic_diagnostics["judgment_analysis"]
    assert judgment["long_term"]["status"] == "judged"
    assert judgment["short_term"]["status"] == "judged"
    assert judgment["cycle_relation"] in {"aligned", "coexist", "indeterminate"}

    framework = SCENARIOS["framework"]
    framework_ledger = _ledger(framework)
    framework_result = dict(framework_ledger.result_entries)
    framework_diagnostics = framework_ledger.diagnostics(framework["claims_removed"])
    selected = framework_diagnostics["framework_analysis"]
    assert selected["template_mode"] == "framework"
    assert selected["framework_id"] == "ai-chain-growth"
    assert selected["framework_version"] == "v1"
    assert selected["frozen"] is True
    assert selected["dimension_count"] == 4
    assert tuple(selected["dimensions"]) == FRAMEWORK_DIMENSIONS
    assert selected["rule_count"] == 4
    assert selected["met_rule_count"] == 4
    assert framework_result["framework_analysis"]["framework"]["id"] == "ai-chain-growth"
    assert framework_result["framework_analysis"]["framework"]["version"] == "v1"
    assert framework_result["framework_analysis"]["framework"]["frozen"] is True
    framework_market = framework_diagnostics["market_analysis"]
    assert framework_market["service_failure_count"] == len(
        framework["service_failures"]) == 2
    assert [row["reason_code"] for row in framework_market["service_failures"]] == [
        row["retrieval_outcome"] for row in framework["service_failures"]]


def test_runner_ast_has_no_analyze_calls_and_no_section_or_diagnostics_projection():
    tree = _module_tree(aika.langgraph_runner)
    imported = {name for _module, name in _imported_names(tree)}
    assert not imported & set(ANALYZE_IMPORTS), imported & set(ANALYZE_IMPORTS)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            assert node.id not in ANALYZE_IMPORTS, node.id
        elif isinstance(node, ast.Attribute):
            assert node.attr not in ANALYZE_IMPORTS, node.attr

    literals = _string_literals(tree)
    assert not literals & set(RESULT_ORDER), literals & set(RESULT_ORDER)
    assert "model_claims_removed" not in literals

    # The node reaches the eight analyses and their key ordering only through
    # the ledger.
    assert "build_research_ledger" in imported
    assert "build_research_ledger" in _called_names(tree)


def test_ledger_owns_analyze_calls_and_projection_and_imports_only_public_sections():
    tree = _module_tree(aika.research_ledger)
    imported = {}
    for module, name in _imported_names(tree):
        assert not (set(module.split(".")) & FORBIDDEN_LEDGER_MODULES), module
        imported[name] = module
        if module.startswith("aika."):
            assert not name.startswith("_"), f"{module}.{name}"

    aika_modules = {module for module in imported.values()
                    if module.startswith("aika.")}
    assert aika_modules == ANALYSIS_MODULE_PATHS
    assert all(module in imported for module in ANALYZE_IMPORTS)

    calls = _called_names(tree)
    assert set(ANALYZE_IMPORTS) <= calls, set(ANALYZE_IMPORTS) - calls

    literals = _string_literals(tree)
    assert set(RESULT_ORDER) <= literals, set(RESULT_ORDER) - literals
    assert "model_claims_removed" in literals


def test_cross_module_private_imports_are_gone():
    assert set(ANALYSIS_MODULES) == set(ANALYSIS_MODULE_PATHS)
    cross_imports = set()
    for source, module in ANALYSIS_MODULES.items():
        for target, name in _imported_names(_module_tree(module)):
            if target in ANALYSIS_MODULES and target != source and name.startswith("_"):
                cross_imports.add((source, target, name))
    assert cross_imports == REMAINING_PRIVATE_CROSS_IMPORTS
    assert not cross_imports


def test_metric_entry_is_owned_by_financial_analysis_and_called_by_growth_and_judgment():
    metric_entry = getattr(aika.financial_analysis, "metric_entry", None)
    assert callable(metric_entry)
    assert metric_entry.__module__ == "aika.financial_analysis"
    assert any(isinstance(node, ast.FunctionDef) and node.name == "metric_entry"
               for node in _module_tree(aika.financial_analysis).body)
    for source in ("aika.growth_analysis", "aika.judgment_analysis"):
        tree = _module_tree(ANALYSIS_MODULES[source])
        assert ("aika.financial_analysis", "metric_entry") in set(_imported_names(tree)), source
        assert "metric_entry" in _called_names(tree), source


def test_format_helpers_are_owned_by_research_rows_and_imported_by_consumers():
    import aika.research_rows

    for name in ("format_number", "caliber_text"):
        helper = getattr(aika.research_rows, name, None)
        assert callable(helper), name
        assert helper.__module__ == "aika.research_rows", name
        assert any(isinstance(node, ast.FunctionDef) and node.name == name
                   for node in _module_tree(aika.research_rows).body), name

    consumers = {
        "aika.financial_analysis": "format_number",
        "aika.valuation_analysis": "format_number",
        "aika.industry_analysis": "caliber_text",
        "aika.growth_analysis": "caliber_text",
    }
    for source, helper in consumers.items():
        tree = _module_tree(ANALYSIS_MODULES[source])
        assert ("aika.research_rows", helper) in set(_imported_names(tree)), source
        assert helper in _called_names(tree), source

    old_private = {"_format_number", "_caliber_text"}
    for source, module in ANALYSIS_MODULES.items():
        tree = _module_tree(module)
        assert not old_private & {name for _target, name in _imported_names(tree)}, source
        assert not old_private & {
            node.name for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef)}, source
        assert not any(hasattr(module, name) for name in old_private), source


def test_former_format_owners_are_no_longer_imported_by_valuation_and_growth():
    valuation_imports = list(_imported_names(_module_tree(aika.valuation_analysis)))
    assert not [item for item in valuation_imports if item[0] == "aika.financial_analysis"]
    growth_imports = list(_imported_names(_module_tree(aika.growth_analysis)))
    assert not [item for item in growth_imports if item[0] == "aika.industry_analysis"]


def test_judgment_stops_importing_growth_and_metric_is_removed_without_reexport():
    judgment_imports = list(_imported_names(_module_tree(aika.judgment_analysis)))
    assert not [item for item in judgment_imports if item[0] == "aika.growth_analysis"]
    assert not hasattr(aika.growth_analysis, "_metric")
    assert not hasattr(aika.judgment_analysis, "_metric")
