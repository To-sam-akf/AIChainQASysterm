"""Publication contract v1: pure coverage/safety decisions and structural gates.

No store, model, network or research-state import: the same contract can be used
by reducers, ResearchState validation, and the object-resolving Store boundary.
"""
from __future__ import annotations

import re

FACT_CHECKS = ("citation_validity", "numeric_support", "accounting_consistency", "semantic_support",
               "temporal_consistency", "exposure_support")
REF = re.compile(r"\[(E[1-9][0-9]*)\]")
YEAR = re.compile(r"(?:19|20)\d{2}")


def assertion_clauses(text):
    text = re.sub(r"([。！？；;])(\s*(?:\[E[1-9][0-9]*\]\s*)+)", r"\2\1", text)
    return re.split(r"(?:[。！？；;，\n]|(?<!\d),(?!\d)|但是|然而|不过|但)", text)


def epistemic_clause(line, companies):
    text = REF.sub("", line).strip(" -*\n\t。")
    if re.match(r"^(?:答案尚未实质回答|最终请求材料未覆盖|最终选用证据缺少)\s", text):
        return True
    for company in companies:
        if text.startswith(company):
            text = text[len(company):].lstrip(" ：:")
            break
    text = re.sub(r"^(?:\d{4}年度?|请求适用期)\s*", "", text)
    text = re.sub(r"\s+", "", text).strip("：:")
    dimension = r"(?:风险(?:披露|维度|证据)?|研发费用|研发投入|资本化研发投入|营业收入|毛利率|指标|数据)?"
    qualifier = r"(?:方面|情况|当前|目前|现有|本次|相关|指定时期|对应年度|的|：)*"
    epistemic = (r"(?:资料不足|证据不足|缺少可核验的?.+|缺少(?:证据|资料|材料|数据)"
                 r"|未检索到(?:指定时期|对应年度|可核验)?的?(?:风险披露|风险证据|证据|资料|数据|材料)"
                 r"|无法(?:确认|判断|核验).+|尚未(?:回答|实质回答|核验).*)")
    return re.fullmatch(dimension + qualifier + epistemic, text) is not None


def answer_cell_coverage(answer, cells, plan, cards, cutoff):
    """Conservative content check, independent from evidence-pack coverage.

    Local prose subjects, section subjects, and both table orientations are
    supported. Scope ambiguity remains unknown. Source metadata can qualify a
    cited witness, but its relation/claim_type cannot supply the answer's fact.
    """
    from aika.research_plan import plain, supports_cell
    by_ref = {card.citation_id: card for card in cards if card.citation_id}
    companies = list(plan.companies)
    parts, heading, table, appendix = [], "", None, False
    quoted_only = bool(re.match(r"\s*回答边界：[^\n]*(?:以下提供原始证据摘录|不能替代完整作答)", answer))

    def add(text, context="", subject=None):
        clauses = assertion_clauses(text)
        if len([c for c in clauses if c.strip()]) > 1:
            local = context
            shared_refs = REF.findall(text)
            for clause in clauses:
                named = [c for c in companies if c in clause]
                if len(named) == 1:
                    local = context + " " + named[0]
                if not REF.search(clause) and shared_refs:
                    clause += " " + " ".join(f"[{ref}]" for ref in shared_refs)
                add(clause, local, subject)
            return
        if not text.strip() or epistemic_clause(text, companies) or quoted_only:
            return
        refs = REF.findall(text)
        if not refs:
            return
        substance = REF.sub("", text)
        for company in companies:
            substance = substance.replace(company, "")
        substance = YEAR.sub("", substance)
        substance = re.sub(r"核心判断|主营业务|产业链位置|业务|产品|服务(?=[：:\s。]|$)|风险|技术|布局|年度|公司|[\W_]", "", substance)
        if len(substance.strip()) < 2:
            return
        named = [c for c in companies if c in text]
        inherited = [c for c in companies if c in context]
        if subject:
            subjects = [subject]
        elif named:
            subjects = named
        elif len(inherited) == 1:
            subjects = inherited
        elif len(companies) == 1:
            subjects = companies
        else:
            subjects = list({by_ref[r].company for r in refs if r in by_ref and by_ref[r].company})
            if len(subjects) != 1:
                subjects = []
        # Split explicit multi-company prose before checking facets so A's risk
        # cannot make B's business-only statement answer B's risk requirement.
        if len(named) > 1 and not subject:
            positions = sorted((text.index(c), c) for c in named)
            for index, (start, company) in enumerate(positions):
                end = positions[index + 1][0] if index + 1 < len(positions) else len(text)
                piece = text[start:end]
                piece_refs = REF.findall(piece) or refs
                parts.append((piece, context, [company], piece_refs))
        else:
            parts.append((text, context, subjects, refs))

    for line in answer.splitlines():
        stripped = line.strip()
        if re.match(r"^(?:#{1,6}\s*)?(?:证据(?:来源|引用)?|参考资料|引用来源|原文摘录|研究资料缺口|最终覆盖限制)[：:\s]*$", stripped):
            appendix = True
            continue
        if stripped.startswith("#"):
            heading = stripped.lstrip("# ")
            appendix = bool(re.search(r"原文|摘录|证据来源|参考资料|缺口|覆盖限制", heading))
            table = None
            continue
        if appendix:
            continue
        if stripped.startswith("|"):
            columns = [value.strip() for value in stripped.strip("|").split("|")]
            if all(re.fullmatch(r"[-: ]*", value) for value in columns):
                continue
            if table is None:
                table = columns
                continue
            column_companies = [[c for c in companies if c in value] for value in table]
            row_companies = [c for c in companies if columns and c in columns[0]]
            if sum(len(items) for items in column_companies) > 1:
                for index, values in enumerate(column_companies):
                    if len(values) == 1 and index < len(columns):
                        add(columns[0] + "：" + columns[index], heading + " " + table[index], values[0])
            elif len(row_companies) == 1:
                for index, value in enumerate(columns[1:], 1):
                    label = table[index] if index < len(table) else ""
                    if value and not re.fullmatch(r"[-—/无\s]*", value):
                        add(label + "：" + value, heading + " " + columns[0], row_companies[0])
            else:
                add("|" + "|".join(table) + "|\n" + stripped, heading)
            continue
        table = None
        add(stripped, heading)
    verdicts = []
    for cell in sorted(cells, key=lambda c: c.key):
        matches = []
        for text, context, subjects, refs in parts:
            if cell.company and cell.company not in subjects:
                continue
            years = set(YEAR.findall(text + " " + context))
            if cell.period and years and cell.period not in years:
                continue
            for ref in refs:
                card = by_ref.get(ref)
                if card is None or not supports_cell(card, cell, plan, cutoff):
                    continue
                projection = {**plain(card), "company": cell.company or card.company,
                    "evidence": text, "text": text, "relation": "", "claim_type": ""}
                answered = supports_cell(projection, cell, plan, cutoff)
                if cell.dimension == "rd-expense":
                    from aika.numeric_evidence import quantities
                    # A precise prose answer need not reproduce the source's
                    # table layout; the cited source already passed that gate.
                    answered = any(q.label == "rd_expense" and q.unit in {"元", "万元"}
                        and not q.approximate and (not cell.period or q.year == cell.period)
                        and (not cell.company or q.company == cell.company)
                        for q in quantities(text, company=cell.company or "", source_year=cell.period or ""))
                if answered:
                    matches.append(ref)
        verdicts.append({"cell_key": cell.key, "status": "answered" if matches else "missing",
                         "citation_ids": sorted(set(matches))})
    return {"version": 1, "cells": verdicts,
            "answered_cell_keys": [v["cell_key"] for v in verdicts if v["status"] == "answered"],
            "missing_cell_keys": [v["cell_key"] for v in verdicts if v["status"] != "answered"]}


def claims_safe(verification, answer=""):
    checks = verification.get("checks") or {}
    if any(checks.get(key, {}).get("status") != "pass" for key in FACT_CHECKS):
        return False
    if verification.get("conflict_groups"):
        return False
    body = []
    companies = checks.get("company_coverage", {}).get("required") or []
    for line in assertion_clauses(answer):
        if (re.search(r"(?:公司|发行人).{0,12}未披露|未披露(?:任何|相关|风险)", line)
                and not re.search(r"不能|不代表|不等于|不将|不据此", line)):
            return False
        text = REF.sub("", line).strip(" -*\n\t。")
        if re.fullmatch(r"(?:#{1,6}\s*)?(?:风险|风险与边界|反证/边界|证据|研究资料缺口|最终覆盖限制)[：:]?", text):
            continue
        # Only a complete, narrowly recognized epistemic clause is harmless.
        # An assertion followed by '(其他资料不足)' remains an assertion.
        if epistemic_clause(line, companies):
            continue
        line = re.sub(r"风险与边界[：:]|反证/边界[：:]", "", line)
        body.append(REF.sub("", line))
    assertions = "\n".join(body)
    from aika.question_planner import extract_companies
    mentioned_companies = set(extract_companies(assertions))
    missing_companies = checks.get("company_coverage", {}).get("missing", [])
    if any(company in assertions or company in mentioned_companies for company in missing_companies):
        return False
    if any(term not in missing_companies or term in assertions or term in mentioned_companies
           for term in checks.get("unsupported_terms", [])):
        return False
    # These legacy checks conflate absence of requested material and unsafe
    # assertions. Absence is coverage-only only when the answer makes no claim
    # in the unsupported dimension. Never turn every legacy fail into partial.
    if checks.get("risk_support", {}).get("status") != "pass" and re.search(r"风险|不确定|波动|违约|不及预期", assertions):
        return False
    if checks.get("metric_support", {}).get("status") != "pass" and re.search(
            r"营收|收入|利润|费用|资本化|投入|比例|毛利率|订单|\d+(?:\.\d+)?\s*(?:元|万元|亿元|%|％)", assertions):
        return False
    return True


def audit_coverage(audit, request_status):
    """Match p3's qualification and actual factual-visibility requirements."""
    review = audit["review"]
    eligible = set(review["accepted_ids"]) - set(review["rejected_ids"]) - {
        cid for conflict in review["conflicts"] for cid in conflict["candidate_ids"]}
    candidates = {c["candidate_id"]: c for c in audit["candidates"]}
    cards = {c["card_key"]: c for c in audit["cards"] if c["card_key"] in audit["final_card_keys"]}
    selected = {v["cell_key"] for v in audit["selection_verification"] if v["status"] == "supported"}
    observations = {o["observation_id"]: o for o in audit["observations"]}
    exposed = set()
    for visibility in audit.get("context") or []:
        if visibility["kind"] not in {"original", "verified_summary"} or visibility["card_key"] not in cards:
            continue
        primary = cards[visibility["card_key"]]["primary_id"]
        if primary not in eligible or candidates[primary]["source_status"] != "valid":
            continue
        for oid in visibility["observation_ids"]:
            o = observations[oid]
            if (o["stage"] == "context" and o["supported"] and o["candidate_id"] == primary
                    and o["card_key"] == visibility["card_key"]):
                exposed.add(o["cell_key"])
    return selected, selected if request_status == "no_model_request" else exposed


def decide_publication(*, answer, verification, required_cells, selected_cells, context_cells,
                       answered_cells, gap_refs, items):
    """All inputs are observations; never derive answer coverage from cards."""
    required = set(required_cells)
    missing = required - (set(selected_cells) & set(context_cells) & set(answered_cells))
    unfinished = [i for i in items if i["status"] != "completed"]
    safe = bool(answer.strip()) and claims_safe(verification, answer)
    terminal = all(i["status"] == "blocked" and i.get("gap_refs") for i in unfinished)
    if not safe or not terminal or not required.intersection(answered_cells):
        return {"publishable": False, "outcome": None,
                "reason": "没有安全、实质且已独立核验的回答，或必需研究项尚未收口"}
    partial = bool(missing or gap_refs or unfinished)
    if partial and not gap_refs:
        return {"publishable": False, "outcome": None, "reason": "受限报告缺少可追溯 gap"}
    return {"publishable": True, "outcome": "partial" if partial else "complete", "reason": None}


def validate_publication_state(state):
    """No object reads here; the Store resolves and validates the full contract."""
    if state.get("status") != "completed":
        return
    items = state["plan"]["items"]
    report = state["manifest"][state["report_artifact_id"]]
    owner = next(i for i in items if i["id"] == report["plan_item_id"])
    outcome = state["outcome"]
    unfinished = [i for i in items if i["status"] != "completed"]
    if owner.get("outcome") != outcome:
        raise ValueError("Task/report publication outcomes differ")
    if outcome == "complete" and (unfinished or owner.get("gap_refs")):
        raise ValueError("Complete publication has unresolved gaps or unfinished items")
    if outcome == "partial" and (not owner.get("gap_refs") or any(
            i["status"] != "blocked" or not i.get("gap_refs") for i in unfinished)):
        raise ValueError("Partial publication needs report gaps and terminal research items")
    dependencies = report.get("artifact_dependencies") or []
    if not any(key.startswith("publication-contract-") for key in dependencies):
        raise ValueError("Completed publication lacks its contract dependency")


def validate_publication_contract(final, state, *, read):
    """Resolve actual local objects and recompute the outcome before committing."""
    from aika.research_plan import digest
    ref = final.get("publication_contract_ref")
    if not isinstance(ref, str) or not ref.startswith("publication-contract-"):
        raise ValueError("Final report lacks publication contract")
    entry = state.manifest[ref]
    contract = read(ref)
    owner = next(i for i in state.plan.items if i.id == entry.plan_item_id)
    if (entry.type != "note" or not entry.available or entry.origin_task_id or owner.kind != "comparison"
            or ref in state.invalidated_artifacts or digest(contract) != entry.content_hash
            or contract.get("type") != "research_publication_contract" or type(contract.get("version")) is not int
            or contract["version"] != 1 or contract.get("answer_digest") != digest(final["answer"])
            or contract.get("owner_id") != owner.id or contract.get("task_id") != state.task_id
            or contract.get("conversation_id") != state.conversation_id
            or contract.get("attempt_id") not in {a.attempt_id for a in state.attempts}):
        raise ValueError("Invalid publication contract identity/content")
    refs = final.get("selection_audit_refs") or []
    if len(refs) != 4 or contract.get("selection_audit_refs") != refs:
        raise ValueError("Publication contract mixes audit chains")
    context = read(refs[2])
    verification = read(refs[3])
    if (contract.get("generation_id") != context["request"]["generation_id"]
            or contract.get("input_revision") != verification.get("input_revision")
            or type(contract.get("input_revision")) is not int or contract["input_revision"] > state.revision
            or contract.get("attempt_id") != verification.get("attempt_id")
            or state.manifest[refs[3]].plan_item_id != owner.id
            or contract.get("scope_digest") != context["audit"]["scope"]["digest"]
            or verification.get("answer_coverage") != contract.get("answer_coverage")
            or verification.get("verification") != contract.get("verification")):
        raise ValueError("Publication contract mixes generation/verification/requirements")
    from aika.question_planner import QuestionPlan
    from aika.professional_qa import EvidenceCard
    from aika.research_state import CoverageCell
    if digest(contract["question_plan"]) != context["audit"]["scope"]["question_digest"]:
        raise ValueError("Publication question differs from frozen requirements")
    plan = QuestionPlan(**contract["question_plan"])
    coverage_cells = [CoverageCell(**{k: v for k, v in c.items() if k != "plan_item_id"})
                      for c in context["audit"]["scope"]["cells"]]
    by_card = {c["card_key"]: c for c in context["audit"]["cards"]}
    by_id = {c["candidate_id"]: c for c in context["audit"]["candidates"]}
    registry = {uid: citation for citation, uid in state.citation_registry.items()}
    cards = []
    for key in context["audit"]["final_card_keys"]:
        cid = by_card[key]["primary_id"]
        data = read(context["bindings"]["candidates"][cid])
        cards.append(EvidenceCard(**{**{k: v for k, v in data.items() if k in EvidenceCard.__dataclass_fields__},
                                    "citation_id": registry[by_id[cid]["evidence_uid"]]}))
    if state.cutoff_date is not None:
        from aika.as_of import item_eligible, parse_cutoff
        allow_unknown = not parse_cutoff(state.cutoff_date).precise
        for card in cards:
            allowed, reason = item_eligible(card, state.cutoff_date, allow_unknown=allow_unknown)
            if not allowed:
                raise ValueError("Publication cites evidence outside the analysis cutoff: " + reason)
    if answer_cell_coverage(final["answer"], coverage_cells, plan, cards, state.cutoff_date) != contract["answer_coverage"]:
        raise ValueError("Publication answer coverage differs from actual answer")
    from aika.agents.verification import verify_answer_support
    actual_verification = verify_answer_support(final["answer"], plan, cards, cards, question=plan.question)
    if actual_verification != verification["verification"]:
        raise ValueError("Publication fact verification differs from actual answer/evidence")
    cells = {c["key"] for c in context["audit"]["scope"]["cells"]}
    selected, context_cells = audit_coverage(context["audit"], context["request"]["status"])
    if (set(contract.get("required_cells") or []) != cells or set(contract.get("selected_cells") or []) != selected
            or set(contract.get("context_cells") or []) != context_cells):
        raise ValueError("Publication coverage differs from its actual audit")
    gaps = final.get("gap_refs") or []
    if set(contract.get("gap_refs") or []) != set(gaps) or set(owner.gap_refs) != set(gaps):
        raise ValueError("Report/contract gap references differ")
    dependencies = set(entry.artifact_dependencies)
    if not set(refs) | set(gaps) <= dependencies:
        raise ValueError("Publication contract lacks formal dependencies")
    observed_gaps = {}
    for key in context["bindings"]["gaps"]:
        data = read(key)
        if any(all(data.get(k) == v for k, v in observed.items()) for observed in context["audit"]["gaps"]):
            observed_gaps[key] = data
    missing_answers = set(contract["answer_coverage"]["missing_cell_keys"])
    cells_by_key = {c["key"]: c for c in context["audit"]["scope"]["cells"]}
    parent_gaps = {}
    for parent in state.plan.items:
        if parent.id not in owner.dependencies or parent.status != "blocked":
            continue
        for key in parent.gap_refs:
            data = read(key)
            if any(c.status != "satisfied" and all(data.get(k) == v for k, v in c.model_dump(mode="json").items())
                   for c in parent.coverage_cells):
                parent_gaps[key] = data
    if not set(context["bindings"]["gaps"]) | set(parent_gaps) <= set(gaps):
        raise ValueError("Publication omitted an open audit/research gap")
    for key in gaps:
        gap_entry = state.manifest[key]
        gap = read(key)
        if (gap_entry.type != "gap" or not gap_entry.available or gap_entry.origin_task_id
                or key in state.invalidated_artifacts or gap_entry.plan_item_id not in {owner.id, *owner.dependencies}
                or gap.get("cell_key", gap.get("key")) not in cells):
            raise ValueError("Publication gap is unrelated to current requirements")
        cell_key = gap.get("cell_key", gap.get("key"))
        cell = cells_by_key[cell_key]
        answer_gap = (gap.get("reason_code") == "answer_coverage_missing" and cell_key in missing_answers
                      and gap_entry.plan_item_id == owner.id and gap_entry.stage == "verify_answer"
                      and set(refs[:3]) <= set(gap_entry.artifact_dependencies)
                      and all(gap.get(k) == cell[k] for k in ("company", "period", "dimension")))
        if key not in observed_gaps and key not in parent_gaps and not answer_gap:
            raise ValueError("Publication gap lacks an actual unresolved observation")
    gap_cells = {read(key).get("cell_key", read(key).get("key")) for key in gaps}
    answer_gap_cells = {read(key).get("cell_key") for key in gaps if read(key).get("reason_code") == "answer_coverage_missing"}
    if not (cells - (selected & context_cells)) <= gap_cells or not missing_answers <= answer_gap_cells:
        raise ValueError("Publication hides an unresolved coverage cell")
    decision = decide_publication(answer=final["answer"], verification=verification["verification"],
        required_cells=cells, selected_cells=selected, context_cells=context_cells,
        answered_cells=contract["answer_coverage"]["answered_cell_keys"], gap_refs=gaps,
        items=[i.model_dump(mode="json") for i in state.plan.items if i.id != owner.id])
    if not decision["publishable"] or decision["outcome"] != final.get("outcome") or decision["outcome"] != owner.outcome:
        raise ValueError("Report violates publication decision")
    if contract.get("decision") != decision:
        raise ValueError("Publication decision differs from its observations")
    if state.report_artifact_id and ref not in state.manifest[state.report_artifact_id].artifact_dependencies:
        raise ValueError("Final report lacks formal publication dependency")
    return decision
