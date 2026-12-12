"""Deterministic, bounded final selection. No retrieval, models or persistence."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from aika.research_context import evidence_uid
from aika.research_plan import supports_cell

MAX_REPAIR_STATES = 10_000


@dataclass
class SelectionResult:
    cards: list
    trace: list[dict]
    gaps: list[dict]
    diagnostics: dict


def select_final_evidence(pool, initial, cells, plan, cutoff, limit, *,
                          measure: Callable | None = None, max_states=MAX_REPAIR_STATES):
    """Repair omissions without trading away an existing cell's sole witness.

    `pool` is already reviewed and source checked. `measure(cards)` measures the
    entire assembled request, not additive estimates of individual passages.
    Search exhaustion is never a proof of minimum card/token requirements.
    """
    if type(limit) is not int or limit < 0 or not 0 <= max_states <= MAX_REPAIR_STATES:
        raise ValueError("Invalid final selection bounds")
    # Same UID aliases cannot occupy two slots or combine their predicates.
    ordered = sorted(pool, key=lambda c: (evidence_uid(c.to_dict()), tuple(c.candidate_ids or [])))
    by_uid = {}
    for card in ordered:
        by_uid.setdefault(evidence_uid(card.to_dict()), card)
    uids = sorted(by_uid)
    masks = {uid: frozenset(c.key for c in cells if supports_cell(by_uid[uid], c, plan, cutoff))
             for uid in uids}
    wanted = frozenset(c.key for c in cells)
    attainable = frozenset().union(*masks.values()) if masks else frozenset()
    seed = list(dict.fromkeys(evidence_uid(c.to_dict()) for c in initial
                             if evidence_uid(c.to_dict()) in by_uid))[:limit]
    ranks = {evidence_uid(c.to_dict()): i for i, c in enumerate(pool)}
    observations, cache = [], {}

    def covered(keys):
        return frozenset().union(*(masks[k] for k in keys)) if keys else frozenset()

    def assess(keys):
        key = tuple(sorted(keys))
        if key not in cache:
            cards = [by_uid[k] for k in key]
            data = measure(cards) if measure else {"count": 0, "available": 0, "count_kind": "estimated"}
            cache[key] = data
            if len(key) > limit:
                observations.append({"resource": "cards", "attempted": len(key), "limit": limit})
            if data["count"] > data["available"]:
                observations.append({"resource": "tokens", "attempted": data["count"],
                                     "limit": data["available"], "count_mode": data["count_kind"]})
        return len(key) <= limit and cache[key]["count"] <= cache[key]["available"]

    seed_fits = assess(seed)
    protected = covered(seed) if seed_fits else frozenset()
    selected = list(seed) if seed_fits else []
    trace = []

    def rows(keys):
        return [{"candidate_ids": list(by_uid[k].candidate_ids or [])} for k in keys]

    def record(before, after, reason):
        trace.append({"reason": reason, "cards": rows(after)})

    # Try direct, coverage-preserving repairs first. Ties use real cost, score
    # and stable source identity, never input iteration order.
    while covered(selected) != attainable:
        before = covered(selected)
        choices = []
        for uid in uids:
            gain = len(masks[uid] - before)
            if uid in selected or not gain:
                continue
            trials = [[*selected, uid]]
            trials += [[k for k in selected if k != old] + [uid] for old in selected]
            for trial in trials:
                if not covered(trial) >= before or not assess(trial):
                    continue
                choices.append((-gain, cache[tuple(sorted(trial))]["count"],
                                -float(by_uid[uid].score or 0), uid, trial))
        if not choices:
            break
        old = selected
        selected = min(choices, key=lambda row: row[:-1])[-1]
        record(old, selected, "统一覆盖补选；保留全部已有 cell 支持")

    protected = covered(selected)

    # Search complete replacement sets, not destructive sequences of swaps.
    # The objective first preserves protected cells, then maximizes coverage.
    # Partial states may exceed tokens: verified summaries and omission metadata
    # make whole-request size non-additive, so token pruning is unsound here.
    def quality(keys):
        return (len(covered(keys)), sum(k in seed for k in keys),
                -cache[tuple(sorted(keys))]["count"], -len(keys),
                sum(float(by_uid[k].score or 0) for k in keys))

    visited, nodes = set(), 0
    exhausted = False
    best = list(selected)
    best_quality = quality(best) if assess(best) else (-1,)

    def search(keys):
        nonlocal nodes, exhausted, best, best_quality
        key = tuple(sorted(keys))
        if key in visited:
            return
        if nodes >= max_states:
            exhausted = True
            return
        visited.add(key)
        nodes += 1
        found = covered(keys)
        if assess(keys) and found >= protected:
            q = quality(keys)
            if q > best_quality or (q == best_quality and key < tuple(sorted(best))):
                best, best_quality = list(keys), q
            if found == attainable:
                return
        if len(keys) >= limit:
            return
        remaining = [k for k in uids if k not in keys and masks[k] - found]
        remaining.sort(key=lambda k: (-len(masks[k] - found), -float(by_uid[k].score or 0), k))
        for uid in remaining:
            search([*keys, uid])
            if exhausted:
                return

    if covered(selected) != attainable or not seed_fits:
        search([])
    if set(best) != set(selected):
        record(selected, best, "有界组合补选；整组替换保留已有 cell 支持")
    selected = best
    # Keep initial order for retained cards; additions have a stable identity.
    selected.sort(key=lambda k: (0, seed.index(k)) if k in seed else (1, k))
    before_fill = list(selected)
    for uid in sorted(uids, key=lambda k: (ranks[k], k)):
        if uid not in selected and len(selected) < limit and assess([*selected, uid]):
            selected.append(uid)
    if before_fill != selected:
        record(before_fill, selected, "按已有排序填充剩余容量；不替换必需支持")
    final_support = covered(selected)
    missing_attainable = attainable - final_support
    constraints = []
    # An actual attempted union is recorded for each uncovered attainable cell.
    # This is an observed resource conflict, not a global optimality claim.
    gaps = []
    for cell in cells:
        if cell.key in final_support:
            continue
        supporters = [k for k in uids if cell.key in masks[k]]
        cause = None
        if supporters and not exhausted:
            assess([*selected, supporters[0]])
            trial = cache[tuple(sorted([*selected, supporters[0]]))]
            if len(selected) + 1 > limit:
                cause = {"resource": "cards", "attempted": len(selected) + 1, "limit": limit}
            elif trial["count"] > trial["available"]:
                cause = {"resource": "tokens", "attempted": trial["count"], "limit": trial["available"],
                         "count_mode": trial["count_kind"]}
        code = ("card_budget_exceeded" if cause and cause["resource"] == "cards" else
                "context_budget_exceeded" if cause else "selection_omitted" if supporters else "no_candidate")
        gaps.append({"cell_key": cell.key, "code": code,
                     "candidate_ids": [by_uid[k].candidate_ids[0] for k in supporters if by_uid[k].candidate_ids],
                     "constraint": cause,
                     "explanation": "本地确定性搜索达到上限，未证明资源不足" if supporters and exhausted else None})
        if cause:
            constraints.append(cause)
    diagnostics = {"version": 1, "search_nodes": nodes, "search_limit": max_states,
                   "search_exhausted": exhausted, "required_cells": len(wanted),
                   "supported_cells": sorted(final_support), "unselected_cells": sorted(missing_attainable),
                   "constraints": constraints, "request": cache.get(tuple(sorted(selected)))}
    return SelectionResult([by_uid[k] for k in selected], trace, gaps, diagnostics)
