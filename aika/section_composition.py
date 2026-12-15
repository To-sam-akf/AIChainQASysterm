"""Compose the model draft with the eight ordered deterministic research sections.

The composition protocol owns three things: removing model-authored claims that
the deterministic sections cannot support, appending the rendered sections in
the existing interleaved order, and adding back only the missing sections after
a failed verification. It is pure functions over caller-provided analyses: it
reads no evidence cards, runs no analysis, owns no section wording or heading
text, and delegates rendering and claim stripping to the section modules.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from aika.ai_business import render_ai_business_section, strip_ai_revenue_claims
from aika.financial_analysis import render_financial_section, strip_financial_claims
from aika.growth_analysis import render_growth_section, strip_growth_claims
from aika.industry_analysis import render_industry_section, strip_industry_claims
from aika.investment_framework import render_framework_section, strip_framework_claims
from aika.judgment_analysis import render_judgment_section, strip_judgment_claims
from aika.market_analysis import render_market_section, strip_market_claims
from aika.valuation_analysis import render_valuation_section, strip_valuation_claims

_RenderSection = Callable[[Any], str]
_StripClaims = Callable[[str, Any], tuple[str, int]]

# (section key, renderer, claim stripper, append immediately after stripping).
# The first four sections are appended as they are processed; the last four are
# appended only after every strip has finished. That interleaving is existing
# user-visible behavior: later strips compress blank lines in the first four
# sections, while the last four keep their boundary wording intact.
_SECTIONS: tuple[tuple[str, _RenderSection, _StripClaims, bool], ...] = (
    ("ai_business", render_ai_business_section, strip_ai_revenue_claims, True),
    ("market", render_market_section, strip_market_claims, True),
    ("industry", render_industry_section, strip_industry_claims, True),
    ("financial", render_financial_section, strip_financial_claims, True),
    ("growth", render_growth_section, strip_growth_claims, False),
    ("valuation", render_valuation_section, strip_valuation_claims, False),
    ("judgment", render_judgment_section, strip_judgment_claims, False),
    ("framework", render_framework_section, strip_framework_claims, False),
)


def _append(answer: str, section: str) -> str:
    """Append one rendered section with the existing separator contract."""
    if not section:
        return answer
    base = str(answer or "").rstrip()
    return (base + "\n\n" + section) if base else section


def compose_research_answer(
    answer: str, analyses: Mapping[str, Any],
) -> tuple[str, dict[str, int]]:
    """Strip and append the eight deterministic sections in the existing order.

    Missing or ``None`` sections are skipped entirely. Each processed section
    contributes its ``model_claims_removed`` count. The returned mapping holds
    only the sections processed in this call, in section-table order.
    """
    removed: dict[str, int] = {}
    deferred: list[tuple[_RenderSection, Any]] = []
    for key, render, strip, append_now in _SECTIONS:
        if key not in analyses:
            continue
        analysis = analyses[key]
        if analysis is None:
            continue
        answer, count = strip(answer, analysis)
        removed[key] = count
        if append_now:
            answer = _append(answer, render(analysis))
        else:
            deferred.append((render, analysis))
    for render, analysis in deferred:
        answer = _append(answer, render(analysis))
    return answer, removed


def ensure_research_sections(answer: str, analyses: Mapping[str, Any]) -> str:
    """Append only missing deterministic sections after verification rebuilds.

    A section is considered present when its rendered first line (the heading)
    occurs anywhere in the current answer. Present sections are skipped, so a
    second pass changes nothing; missing sections are appended in section-table
    order without stripping model claims again.
    """
    for key, render, _strip, _append_now in _SECTIONS:
        if key not in analyses:
            continue
        analysis = analyses[key]
        if analysis is None:
            continue
        rendered = render(analysis)
        if not rendered:
            continue
        heading = rendered.splitlines()[0]
        if heading in answer:
            continue
        answer = _append(answer, rendered)
    return answer
