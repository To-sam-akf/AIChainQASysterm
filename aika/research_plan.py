"""Continuous delivery plans over AgentTaskPlan; runtime and durable sinks share one reducer.

The normal LangGraph path uses a local buffer until P7 supplies durable stage execution.
Only ConversationStore's research field is authoritative for resumable execution.
"""
from __future__ import annotations

from dataclasses import asdict, is_dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import re
from typing import Any

from aika.agents.coverage import EvidenceGap
from aika.comparison_evidence import requirements as comparison_requirements, supports as comparison_supports
from aika.rd_evidence import requirements as rd_requirements, supports as rd_supports
from aika.metric_evidence import METRIC_GROUPS, has_numeric_disclosure
from aika.numeric_evidence import quantities, metric_label
from aika.as_of import item_eligible, parse_cutoff
from aika.research_state import ArtifactEntry, CoverageCell, PlanItem, ResearchPlan
from aika.research_workspace import encode_json


class ResearchPlanLimitError(ValueError):
    """The frozen scope cannot fit; never silently omit a company."""


def digest(value) -> str:
    return hashlib.sha256(encode_json(value)).hexdigest()


def company_id(company: str) -> str:
    match = re.fullmatch(r"([A-Za-z0-9]+)公司", company)
    return "company:" + (match[1] if match else digest(company))


def value(item, key):
    return (item.get(key) if isinstance(item, dict) else getattr(item, key, None)) or ""


def plain(value_):
    if is_dataclass(value_):
        return plain(asdict(value_))
    if isinstance(value_, dict):
        return {k: plain(v) for k, v in value_.items()}
    if isinstance(value_, (list, tuple)):
        return [plain(v) for v in value_]
    encode_json(value_)  # Reject runtime clients rather than stringify them.
    return value_


def requested_periods(question: str) -> list[str | None]:
    without_dates = re.sub(r"(?:19|20)\d{2}[-年]\d{1,2}[-月]\d{1,2}日?", "", question)
    return sorted(set(re.findall(r"((?:19|20)\d{2})\s*年", without_dates))) or [None]


def requested_cutoff(question: str) -> str | None:
    match = re.search(r"截至\s*((?:19|20)\d{2})[-年](\d{1,2})[-月](\d{1,2})", question)
    if not match:
        return None
    return date(*map(int, match.groups())).isoformat()


def period_scoped_text(text: str, period: str | None) -> str:
    """Bind narrative clauses to their local year; titles cannot override old-year prose."""
    if period is None:
        return text
    current = period
    selected = []
    # Keep separators, especially Markdown table newlines and punctuation inside cells.
    for clause in re.split(r"(?<=[。；;！？\n])", text):
        matches = list(re.finditer(r"((?:19|20)\d{2})\s*年度?", clause))
        if not matches:
            if current == period:
                selected.append(clause)
            continue
        if current == period and matches[0].start():
            selected.append(clause[:matches[0].start()])
        for index, match in enumerate(matches):
            current = match[1]
            end = matches[index + 1].start() if index + 1 < len(matches) else len(clause)
            if current == period:
                selected.append(clause[match.start():end])
    return "".join(selected)


def requested_cells(question_plan, task_plan) -> list[CoverageCell]:
    question = question_plan.question
    facets = []
    if re.search(r"位置|环节|产业链定位|产业链中", question):
        facets.append(("position", "company_coverage", "产业链位置"))
    only_risk = (question_plan.needs_risk and not question_plan.needs_comparison and not question_plan.needs_metrics
                 and not re.search(r"主营|业务(?:与|和|、|及)", question))
    if re.search(r"业务|产品|服务", question) and not only_risk:
        facets.append(("business", "company_coverage", "主营业务与产品服务"))
    if question_plan.needs_risk or "risk_evidence" in task_plan.required_coverage:
        facets.append(("risk", "risk_evidence", "风险披露、反证或不确定性"))
    if question_plan.needs_metrics or "metric_evidence" in task_plan.required_coverage:
        ratio_pattern = r"(资本化研发投入|研发投入资本化(?:的金额)?|研发费用|研发投入)(?:的)?占(?:营业收入|营收)(?:的)?比例"
        ratios = list(re.finditer(ratio_pattern, question))
        ratio_conditions = [
            ("资本化研发投入" if "资本化" in match[1] else match[1]) + "占营业收入比例"
            for match in ratios]
        capital_rate_pattern = r"(?:研发投入)?资本化(?:率|比例|比重)|资本化的比重"
        capital_rate = bool(re.search(capital_rate_pattern, question))
        metric_question = re.sub(ratio_pattern, "", question)
        metric_question = re.sub(capital_rate_pattern, "", metric_question)
        metric_question = re.sub(r"占(?:营业收入|营收|收入)(?:的)?比例", "", metric_question)
        metrics = [group for group in METRIC_GROUPS if any(term.casefold() in metric_question.casefold() for term in group)]
        if not metrics and not ratio_conditions and not capital_rate:
            metrics = [("指标",)]
        for group in metrics:
            label = "revenue" if group[0] == "营业收入" else "metric-" + digest(group[0])[:12]
            condition = "合并营业收入" if label == "revenue" and "合并" in question else group[0]
            facets.append((label, "metric_evidence", condition))
        # A requested ratio is its own criterion. Revenue in a denominator is not
        # a request for a revenue amount, and an amount cannot stand in for a ratio.
        if not ratios and re.search(r"占(?:营业收入|营收)(?:的)?比例", question):
            numerator = "研发费用" if re.search(r"研发费用(?:的)?占", question) else "研发投入" if "研发投入" in question else "指标"
            ratio_conditions.append(numerator + "占营业收入比例")
        for condition in ratio_conditions:
            facets.append(("metric-" + digest(condition)[:12], "metric_evidence", condition))
        if capital_rate:
            facets.append(("metric-" + digest("资本化率")[:12], "metric_evidence", "资本化率"))
    for _, _, facet in comparison_requirements(question_plan):
        facets.append((facet, "comparison_evidence", facet))
    for _, _, facet in rd_requirements(question_plan):
        facets.append(("rd-" + facet, "rd_evidence", facet))
    for coverage in task_plan.required_coverage:
        if coverage in {"company_exposure", "mechanism_evidence"}:
            facets.append((coverage, coverage, coverage))
    if not facets:
        facets.append(("business", "company_coverage", "公司业务"))
    represented = {coverage for _, coverage, _ in facets} | {"company_coverage"}
    for criterion in [*task_plan.required_coverage, *(c for subtask in task_plan.subtasks for c in subtask.success_criteria)]:
        if criterion not in represented:
            facets.append(("criterion-" + digest(criterion)[:12], criterion, criterion))
            represented.add(criterion)
    # Prefer the stronger existing annual/R&D checker when facets overlap.
    by_dimension = {dimension: (coverage, condition) for dimension, coverage, condition in facets}
    cells = []
    for company in question_plan.companies or [None]:
        for period in requested_periods(question):
            for dimension, (coverage, condition) in by_dimension.items():
                key = digest([company, coverage, period, dimension, condition])
                cells.append(CoverageCell(key="cell-" + key, company=company, period=period,
                    dimension=dimension, coverage=coverage, condition=condition))
    return cells


def supports_cell(item, cell: CoverageCell, question_plan, cutoff: str | None) -> bool:
    company = value(item, "company")
    if cell.company and company != cell.company:
        return False
    text = str(value(item, "evidence") or value(item, "text"))
    source = str(value(item, "source") or value(item, "source_title"))
    if cutoff:
        allowed, _ = item_eligible(item, cutoff)
        if not allowed:
            return False
    period = str(value(item, "period"))
    if cell.period:
        if period and period != cell.period:
            return False
        if not period and cell.period not in source and cell.period not in text:
            return False
        # An explicitly different financial period cannot inherit the source title year.
        text_years = set(re.findall(r"((?:19|20)\d{2})年度?", text))
        if text_years and cell.period not in text_years:
            return False
    requirement = (cell.company, cell.period, cell.dimension)
    if requirement in comparison_requirements(question_plan):
        scoped = period_scoped_text(text, cell.period)
        return comparison_supports({**plain(item), "text": scoped, "evidence": scoped}, requirement)
    if cell.dimension.startswith("rd-"):
        return rd_supports(item, (cell.company, cell.period, cell.dimension[3:]))
    if cell.dimension == "revenue":
        return any(q.label == "revenue" and q.unit in {"元", "万元", "亿元"}
                   and (not cell.company or q.company == cell.company)
                   and (cell.period is None or q.year == cell.period)
                   and (cell.condition != "合并营业收入" or consolidated_row(text, q, item))
                   for q in quantities(text, company=company, source_year=cell.period or ""))
    if cell.dimension.startswith("metric-"):
        label = "rd_cap" if cell.condition == "研发投入资本化" else metric_label(cell.condition)
        if label:
            units = {"元", "万元", "亿元"} if label in {"rd_cap", "rd_total", "rd_expense", "profit", "orders", "revenue"} else {"%", "％"}
            return any(q.label == label and q.unit in units and (not cell.company or q.company == cell.company)
                       and (cell.period is None or q.year == cell.period)
                       for q in quantities(text, company=company, source_year=cell.period or ""))
        # Unsupported numeric formats remain a visible gap; do not borrow another year.
        return False
    if cell.dimension == "risk":
        scoped = period_scoped_text(text, cell.period)
        typed_risk = (cell.period is None or scoped == text) and (value(item, "claim_type") == "risk" or value(item, "relation") == "DISCLOSES_RISK")
        return (bool(scoped.strip()) and not re.search(r"无风险|没有风险|未披露.{0,6}风险|未检索到.{0,12}风险", scoped)
                and (typed_risk or bool(re.search(r"风险|不确定|波动|不及预期|反证", scoped))))
    if cell.dimension == "position":
        scoped = period_scoped_text(text, cell.period)
        return bool(scoped.strip()) and ((cell.period is None and value(item, "relation") == "BELONGS_TO_CHAIN")
            or bool(re.search(r"位于|环节|产业链.{0,10}(?:位置|定位)", scoped)))
    if cell.dimension == "business":
        scoped = period_scoped_text(text, cell.period)
        return bool(scoped.strip()) and ((cell.period is None and value(item, "relation") == "HAS_PRODUCT") or bool(re.search(
            r"主营|业务|产品|提供|(?:布局|制造|供应|销售).{0,25}(?:服务器|设备|服务)", scoped)))
    if cell.dimension == "company_exposure":
        return bool(company) and (value(item, "claim_type") == "company_exposure" or bool(text))
    if cell.dimension == "mechanism_evidence":
        return (value(item, "claim_type") in {"mechanism", "bottleneck", "supply_chain", "trend", "indicator"}
                or value(item, "relation") in {"CONSTRAINS", "ENABLES", "DRIVES", "DEPENDS_ON", "HAS_INDICATOR"}
                or bool(re.search(r"机理|瓶颈|传导|指标|带宽|功耗|散热", text)))
    return False


def consolidated_row(text, quantity, item):
    line = text.splitlines()[quantity.line]
    section = str(value(item, "section"))
    if re.search(r"分部|母公司|分产品|分地区|分行业", line + section):
        return False
    if "|" in line:
        headings = [re.sub(r"^\s*#+\s*", "", prior).strip()
                    for prior in text.splitlines()[:quantity.line]
                    if re.match(r"^\s*#+\s*", prior) or re.match(r"^\s*(?:合并|母公司|分部).*(?:利润表|损益表)\s*$", prior)]
        heading = headings[-1] if headings else section
        return "合并" in line or bool(re.fullmatch(r"合并(?:利润表|损益表)(?:[（(].*[）)])?", heading))
    return any(re.search(r"合并(?:口径)?(?:营业)?收入", clause) and has_numeric_disclosure(clause, "营业收入")
               and quantity.text.replace(",", "") in re.sub(r"\s+", "", clause).replace(",", "")
               for clause in re.split(r"[。；;]", line))


class ArtifactBuffer:
    """Content-addressed local results, not durable receipts or recovery state."""
    def __init__(self):
        self.manifest: dict[str, ArtifactEntry] = {}
        self.objects: dict[str, Any] = {}

    def add(self, owner, kind, stage, payload, dependencies=()):
        payload = plain(payload)
        content_hash = digest(payload)
        artifact_id = "artifact-" + digest([owner, kind, stage, content_hash, list(dependencies)])
        entry = ArtifactEntry(artifact_id=artifact_id, content_hash=content_hash, type=kind,
            plan_item_id=owner, stage=stage, artifact_dependencies=list(dependencies))
        self.manifest[artifact_id] = entry
        self.objects[content_hash] = payload
        return artifact_id

    @classmethod
    def from_state(cls, state, workspace):
        workspace.verify(state)
        buffer = cls()
        buffer.manifest = dict(state.manifest)
        for entry in state.manifest.values():
            if entry.available:
                buffer.objects[entry.content_hash] = workspace.read(state.conversation_id, state.task_id, entry.content_hash)
        return buffer


def build_research_plan(question_plan, task_plan, *, max_items=16) -> ResearchPlan:
    cells = requested_cells(question_plan, task_plan)
    companies = question_plan.companies or [None]
    comparing = len(companies) > 1 and (question_plan.needs_comparison or question_plan.answer_type == "company_compare")
    if len(companies) + int(comparing) > max_items:
        raise ResearchPlanLimitError("研究范围超过计划条目上限，未执行检索；请缩小公司范围")
    items = []
    for company in companies:
        scoped = [c for c in cells if c.company == company]
        items.append(PlanItem(id=company_id(company) if company else "research", kind="company" if company else "research",
            goal=f"研究{company or '主题'}的请求维度", company=company, dimension=None, priority="high",
            created_revision=1, coverage_cells=scoped,
            completion_criteria=[{"id": c.key, "description": f"{c.period or '请求适用期'} {c.condition}"} for c in scoped]))
    if comparing:
        items.append(PlanItem(id="compare", kind="comparison", goal="基于各公司成果形成有明确限制的比较报告",
            company=None, dimension=None, dependencies=[i.id for i in items], dependency_policy="results_with_gaps",
            reason="等待公司研究成果与缺口", created_revision=1, priority="low",
            completion_criteria=[{"id": "verified-report", "description": "生成并核验可引用的比较报告，明确剩余缺口"}]))
    return ResearchPlan(plan_revision=1, items=items, max_items=max_items,
        required_coverage=list(task_plan.required_coverage),
        success_criteria=list(dict.fromkeys(c for s in task_plan.subtasks for c in s.success_criteria)),
        execution_limits={"max_steps": task_plan.budgets.max_steps, "max_llm_calls": task_plan.budgets.max_llm_calls,
                          "max_retrieval_rounds": task_plan.budgets.max_retrieval_rounds + 1},
        change_log=[{"revision": 1, "reason": "按冻结问题建立交付计划", "item_ids": [i.id for i in items],
                     "changed_at": datetime.now(timezone.utc).isoformat()}])


class ResearchPlanSession:
    def __init__(self, question_plan, task_plan, *, plan=None, artifacts=None, on_revision=None):
        self.question_plan, self.task_plan = question_plan, task_plan
        self.plan = plan if plan is not None else build_research_plan(question_plan, task_plan)
        self.artifacts = artifacts if artifacts is not None else ArtifactBuffer()
        self.cutoff = requested_cutoff(question_plan.question)
        self.as_of_exclusions: list[dict[str, Any]] = []
        self.on_revision = on_revision

    def candidate_in_scope(self, card):
        if self.cutoff:
            allowed, _ = item_eligible(card, self.cutoff,
                allow_unknown=not parse_cutoff(self.cutoff).precise)
            return allowed
        return True

    def candidate_cutoff_reason(self, card):
        return item_eligible(card, self.cutoff,
            allow_unknown=self.cutoff is not None and not parse_cutoff(self.cutoff).precise)

    def _revise(self, items, reason, *, gaps=(), stop_reason=...):
        if stop_reason is ...:
            stop_reason = self.plan.stop_reason
        old = self.plan.model_dump(mode="json")
        changed = [i.id for i in items if next((v for v in self.plan.items if v.id == i.id), None) != i]
        if not changed and self.plan.stop_reason == stop_reason:
            return False
        def refs(item):
            return list(dict.fromkeys([*item.result_refs, *item.evidence_refs, *item.gap_refs]))
        revision = self.plan.plan_revision + 1
        change = {"revision": revision, "reason": reason + (f"（{stop_reason}）" if stop_reason else ""), "item_ids": changed,
            "trigger_gap_keys": list(gaps), "changed_at": datetime.now(timezone.utc).isoformat(),
            "before_refs": {i.id: refs(i) for i in self.plan.items if i.id in changed},
            "after_refs": {i.id: refs(i) for i in items if i.id in changed}}
        self.plan = ResearchPlan.model_validate({**old, "items": [i.model_dump(mode="json") for i in items],
            "plan_revision": revision, "change_log": [*old["change_log"], change], "stop_reason": stop_reason})
        if self.on_revision is not None:
            self.on_revision(self)
        return True

    @staticmethod
    def _item(item, **changes):
        return PlanItem.model_validate({**item.model_dump(mode="json"), **changes})

    def bind(self, assignments):
        output = []
        for assignment in assignments:
            companies = assignment.filters.get("companies") or ([assignment.filters["company"]] if assignment.filters.get("company") else [])
            if self.question_plan.companies and any(c not in self.question_plan.companies for c in companies):
                companies = list(self.question_plan.companies)
                assignment = replace(assignment, query=self.question_plan.question, filters={"companies": companies})
            allowed_goals = {c.coverage for i in self.plan.items for c in i.coverage_cells}
            goals = [g for g in assignment.coverage_goals if g in allowed_goals]
            assignment = replace(assignment, coverage_goals=goals)
            ids = [i.id for i in self.plan.items if i.kind != "comparison" and i.status != "completed"
                   and (not companies or i.company in companies)
                   and (not assignment.coverage_goals or any(c.coverage in assignment.coverage_goals for c in i.coverage_cells))]
            output.append(replace(assignment, plan_item_ids=ids))
        return output

    def started(self, assignments):
        ids = {a.assignment_id: a.plan_item_ids for a in assignments}
        items = []
        for item in self.plan.items:
            keys = sorted(k for k, owners in ids.items() if item.id in owners and k not in item.execution_keys)
            if not keys or item.status == "completed":
                items.append(item)
            else:
                items.append(self._item(item, status="running", reason=None,
                    execution_count=item.execution_count + len(keys), execution_keys=[*item.execution_keys, *keys]))
        self._revise(items, "真实查询开始")

    def results(self, results):
        by_owner = {}
        for result in sorted(results, key=lambda r: r.assignment.assignment_id):
            for owner in result.assignment.plan_item_ids:
                ref = self.artifacts.add(owner, "query_result", "query_wave",
                    {"assignment": result.assignment.to_dict(), "diagnostic": result.diagnostic(), "output": plain(result.output)})
                by_owner.setdefault(owner, []).append(ref)
        items = [self._item(i, result_refs=list(dict.fromkeys([*i.result_refs, *by_owner[i.id]])))
                 if i.id in by_owner and i.status != "completed" else i for i in self.plan.items]
        self._revise(items, "登记真实查询结果（运行期结果不表示持久化 receipt）")

    def review(self, cards, *, conflicts=(), expand=True):
        items = []
        gaps = []
        conflict_ids = {candidate_id for conflict in conflicts for candidate_id in conflict.get("candidate_ids", [])}
        cards = [c for c in cards if not conflict_ids.intersection(value(c, "candidate_ids") or [])]
        for item in self.plan.items:
            if item.kind == "comparison" or item.status == "completed":
                items.append(item)
                continue
            if item.kind == "supplement" and not item.execution_keys and not any(
                    supports_cell(card, item.coverage_cells[0], self.question_plan, self.cutoff) for card in cards):
                items.append(item)
                continue
            cells = []
            for cell in item.coverage_cells:
                refs = [self.artifacts.add(item.id, "evidence", "review",
                        {k: v for k, v in plain(card).items() if k not in {"citation_id", "candidate_ids", "score", "reason", "retrieval_agent"}}) for card in cards
                        if supports_cell(card, cell, self.question_plan, self.cutoff)]
                reason = None if refs else f"{cell.company or '主题'} {cell.period or '请求适用期'} 缺少可核验的{cell.condition}"
                cells.append(CoverageCell.model_validate({**cell.model_dump(mode="json"), "status": "satisfied" if refs else "missing",
                                                         "evidence_refs": refs, "reason": reason}))
            missing = [c for c in cells if c.status != "satisfied"]
            gap_refs = [self.artifacts.add(item.id, "gap", "review", c.model_dump(mode="json")) for c in missing]
            evidence = list(dict.fromkeys(ref for c in cells for ref in c.evidence_refs))
            note = self.artifacts.add(item.id, "note", "review", {"company": item.company,
                "coverage": [c.model_dump(mode="json") for c in cells]}, [*evidence, *gap_refs])
            complete = not missing and bool(evidence)
            updated = self._item(item, coverage_cells=[c.model_dump(mode="json") for c in cells],
                status="completed" if complete else "blocked", reason=None if complete else "；".join(c.reason for c in missing),
                execution_count=max(1, item.execution_count) if complete else item.execution_count,
                result_refs=list(dict.fromkeys([*item.result_refs, note])),
                evidence_refs=evidence, gap_refs=gap_refs,
                completion_criteria=[{**c.model_dump(mode="json"), "satisfied": complete if len(item.completion_criteria) == 1
                    else next((cell.status == "satisfied" for cell in cells if cell.key == c.id), False)} for c in item.completion_criteria])
            items.append(updated)
            if item.kind != "supplement":
                gaps.extend(self._gap(updated, c) for c in missing)
        existing = {i.gap_key for i in items if i.gap_key}
        limit = False
        if expand:
            for gap in sorted(gaps, key=lambda g: (self._priority(g), g.gap_key)):
                if gap.gap_key in existing:
                    continue
                if len(items) >= self.plan.max_items:
                    limit = True
                    continue
                parent = gap.plan_item_ids[0]
                cell = next(c for i in items if i.id == parent for c in i.coverage_cells if c.key == gap.gap_key)
                items.append(PlanItem(id="supplement:" + gap.gap_key, kind="supplement", parent_item_id=parent,
                    gap_key=gap.gap_key, created_revision=self.plan.plan_revision + 1, goal=gap.query_suffix,
                    company=cell.company, dimension=None, priority="high", coverage_cells=[cell],
                    completion_criteria=[{"id": cell.key, "description": cell.condition}]))
                existing.add(gap.gap_key)
        self._revise(items, "按接受证据核验公司与补检覆盖", gaps=[g.gap_key for g in gaps],
                     stop_reason="plan_item_limit_reached" if limit else self.plan.stop_reason)
        return gaps

    @staticmethod
    def _priority(gap):
        return 0 if gap.dimension in {"business", "position"} else 1 if gap.coverage in {"metric_evidence", "rd_evidence", "comparison_evidence"} else 2

    @staticmethod
    def _gap(item, cell):
        query = " ".join(v for v in (cell.company, f"{cell.period}年度" if cell.period else None, cell.condition, "原文 单位" if cell.coverage == "metric_evidence" else "原文") if v)
        reason = cell.reason or f"最终选用证据缺少 {cell.company or '主题'} {cell.period or '请求适用期'} {cell.condition}"
        return EvidenceGap(coverage=cell.coverage, reason=reason, query_suffix=query,
            companies=[cell.company] if cell.company else [], period=cell.period, dimension=cell.dimension,
            condition=cell.condition, gap_key=cell.key, plan_item_ids=[item.id])

    def supplement_assignments(self, available, *, round_index, max_workers):
        from aika.agents.centralized import AgentAssignment
        agents = [a for a in ("rag", "research", "semantic", "graph", "graphrag") if a in available]
        if not agents:
            self.stop("no_query_agent")
            return []
        output, items = [], list(self.plan.items)
        parents = {item.id: item for item in items}
        def priority(pair):
            item = pair[1]
            if item.kind != "supplement":
                return (2, 99, item.id)
            parent = parents[item.parent_item_id]
            # Give an entirely uncovered company a chance before adding more
            # facets for companies which already have usable original evidence.
            return (0 if parent.company and not parent.evidence_refs else 1,
                    self._priority(self._gap(item, item.coverage_cells[0])), item.id)
        for index, item in sorted(enumerate(items), key=priority):
            if item.kind != "supplement" or item.status == "completed":
                continue
            parent = next(i for i in items if i.id == item.parent_item_id)
            cell = next(c for c in parent.coverage_cells if c.key == item.gap_key)
            if cell.status == "satisfied":
                continue
            fingerprint = digest([cell.key, sorted(parent.evidence_refs)])
            if fingerprint in item.attempted_inputs:
                continue
            gap = self._gap(parent, cell)
            output.append(AgentAssignment(assignment_id=f"r{round_index}-gap-{item.gap_key}", agent_type=agents[0],
                query=gap.query_suffix, filters={"companies": gap.companies} if gap.companies else {},
                coverage_goals=[gap.coverage], round_index=round_index,
                plan_item_ids=[parent.id, item.id], target_gap_key=gap.gap_key))
            items[index] = self._item(item, attempted_inputs=[*item.attempted_inputs, fingerprint])
            if len(output) >= max_workers:
                break
        self._revise(items, "预留有依据的定向补检，保持原目标与预算", stop_reason=self.plan.stop_reason)
        if not output:
            self.stop("plan_item_limit_reached" if self.plan.stop_reason == "plan_item_limit_reached" else "no_new_evidence")
        return output

    def stop(self, reason):
        items = []
        for item in self.plan.items:
            if item.kind == "supplement" and item.status != "completed":
                refs = [self.artifacts.add(item.id, "gap", "review", {"reason": reason, "gap_key": item.gap_key})]
                items.append(self._item(item, status="blocked", reason=reason, gap_refs=list(dict.fromkeys([*item.gap_refs, *refs]))))
            else:
                items.append(item)
        self._revise(items, "停止扩展/执行，保留缺口", stop_reason=reason)

    def finalize(self, answer, cards, *, verified, audit_dependencies=(), audit_gap_refs=(), publication=None):
        if self.cutoff is not None and parse_cutoff(self.cutoff).precise:
            from aika.as_of import item_eligible
            import re
            cited = set(re.findall(r"\[(E[1-9][0-9]*)\]", answer))
            for card in cards:
                if card.citation_id and card.citation_id not in cited:
                    continue
                allowed, reason = item_eligible(card, self.cutoff)
                if not allowed:
                    raise ValueError("最终报告包含超出分析时点的证据：" + reason)
        if publication is not None:
            return self._finalize_publication(answer, cards, publication, audit_dependencies, audit_gap_refs)
        comparison = next((i for i in self.plan.items if i.kind == "comparison"), None)
        if comparison is None or comparison.status == "completed":
            return
        parents = [i for i in self.plan.items if i.id in comparison.dependencies]
        gaps = [ref for i in parents for ref in i.gap_refs]
        gaps.extend(audit_gap_refs)
        selected_missing = [c for i in parents for c in i.coverage_cells
            if not any(supports_cell(card, c, self.question_plan, self.cutoff) for card in cards)]
        gaps.extend(self.artifacts.add(comparison.id, "gap", "verify_answer",
            {**c.model_dump(mode="json"), "status": "missing", "evidence_refs": [],
             "reason": f"最终选用证据缺少 {c.company or '主题'} {c.period or '请求适用期'} {c.condition}"}) for c in selected_missing)
        partial = any(i.status != "completed" for i in parents) or bool(selected_missing)
        can_finish = (verified and bool(answer.strip())
                      and any(self.artifacts.manifest[r].available for i in parents for r in i.evidence_refs)
                      and all(any(self.artifacts.manifest[r].available for r in i.result_refs) for i in parents))
        if can_finish:
            report = self.artifacts.add(comparison.id, "final_result", "verify_answer", {"answer": answer,
                "outcome": "partial" if partial else "complete", "gap_refs": gaps,
                **({"selection_audit_refs": list(audit_dependencies)} if audit_dependencies else {})},
                [*[ref for i in parents for ref in i.result_refs], *audit_dependencies, *(gaps if audit_dependencies else [])])
            updated = self._item(comparison, status="completed", reason="部分覆盖，报告保留明确缺口" if partial else None,
                execution_count=1, result_refs=[report], gap_refs=list(dict.fromkeys(gaps)), outcome="partial" if partial else "complete",
                completion_criteria=[{**c.model_dump(mode="json"), "satisfied": True} for c in comparison.completion_criteria])
        else:
            gap = self.artifacts.add(comparison.id, "gap", "verify_answer", {"reason": "没有通过核验的可用比较报告"})
            updated = self._item(comparison, status="blocked", reason="没有通过核验的可用比较报告", gap_refs=[gap])
        self._revise([updated if i.id == comparison.id else i for i in self.plan.items], "最终报告核验后记录比较成果", stop_reason=self.plan.stop_reason)

    def _finalize_publication(self, answer, cards, publication, audit_dependencies, audit_gap_refs):
        from aika.research_publication import decide_publication
        comparison = next(i for i in self.plan.items if i.kind == "comparison")
        if comparison.status == "completed":
            return
        parents = [i for i in self.plan.items if i.id in comparison.dependencies]
        gaps = list(dict.fromkeys([*(ref for i in parents for ref in i.gap_refs), *audit_gap_refs]))
        decision = decide_publication(answer=answer, verification=publication["verification"],
            required_cells=publication["required_cells"], selected_cells=publication["selected_cells"],
            context_cells=publication["context_cells"], answered_cells=publication["answer_coverage"]["answered_cell_keys"],
            gap_refs=gaps, items=[i.model_dump(mode="json") for i in self.plan.items if i.id != comparison.id])
        if decision["publishable"]:
            contract = {"type": "research_publication_contract", "version": 1,
                **publication, "owner_id": comparison.id, "answer_digest": digest(answer),
                "selection_audit_refs": list(audit_dependencies), "gap_refs": gaps, "decision": decision,
                "statement": "最终报告发布合同；覆盖、答案核验与执行状态独立判定", "status": "unverified"}
            ref = self.artifacts.add(comparison.id, "note", "verify_answer", contract, [*audit_dependencies, *gaps])
            entry = self.artifacts.manifest.pop(ref)
            contract_ref = "publication-contract-" + entry.content_hash
            self.artifacts.manifest[contract_ref] = ArtifactEntry.model_validate({**entry.model_dump(), "artifact_id": contract_ref})
            report = self.artifacts.add(comparison.id, "final_result", "verify_answer", {
                "answer": answer, "outcome": decision["outcome"], "gap_refs": gaps,
                "selection_audit_refs": list(audit_dependencies), "publication_contract_ref": contract_ref},
                list(dict.fromkeys([*(ref for i in parents for ref in i.result_refs), *audit_dependencies, contract_ref, *gaps])))
            updated = self._item(comparison, status="completed", reason="部分覆盖，报告保留明确缺口" if gaps else None,
                execution_count=1, result_refs=[report], gap_refs=gaps, outcome=decision["outcome"],
                completion_criteria=[{**c.model_dump(mode="json"), "satisfied": True} for c in comparison.completion_criteria])
        else:
            gap = self.artifacts.add(comparison.id, "gap", "verify_answer", {"reason": decision["reason"]})
            updated = self._item(comparison, status="blocked", reason=decision["reason"], gap_refs=[*gaps, gap])
        self._revise([updated if i.id == comparison.id else i for i in self.plan.items],
                     "按共享发布合同记录核验结果", stop_reason=self.plan.stop_reason)

    def progress(self):
        unresolved = {c.key: c.model_dump(mode="json") for i in self.plan.items if i.kind != "supplement"
                      for c in i.coverage_cells if c.status != "satisfied"}
        for item in self.plan.items:
            if item.kind == "comparison":
                for ref in item.gap_refs:
                    payload = self.artifacts.objects.get(self.artifacts.manifest[ref].content_hash)
                    if isinstance(payload, dict):
                        key = payload.get("cell_key") or payload.get("key")
                        if key:
                            cell = next((c for parent in self.plan.items for c in parent.coverage_cells if c.key == key), None)
                            unresolved.setdefault(key, {**(cell.model_dump(mode="json") if cell else {}),
                                                        **payload, "key": key, "status": "missing"})
        return {"completed": sum(i.status == "completed" for i in self.plan.items), "total": len(self.plan.items),
                "unresolved_gaps": list(unresolved.values()),
                "stop_reason": self.plan.stop_reason}

    def commit(self, store, conversation_id, task_id, *, attempt_id, expected_plan_revision,
               receipts=(), research_changes=None, events=None):
        """P3 adapter: publish objects, then commit plan/manifest/receipts together.

        An I/O/CAS failure propagates. No worker or external service is started here.
        """
        from aika.research_checkpoint import ResearchUpdates
        from aika.research_state import ResearchState
        state = ResearchState.model_validate(store.task(conversation_id, task_id)["research"])
        if state.plan.plan_revision != expected_plan_revision:
            raise ValueError("Plan revision changed; re-evaluate the plan delta")
        if self.plan.plan_revision != expected_plan_revision + 1:
            raise ValueError("Commit each plan revision before advancing to the next reducer step")
        for content_hash, payload in self.artifacts.objects.items():
            saved_hash = store.save_research_object(conversation_id, task_id, attempt_id=attempt_id, value=payload)
            if saved_hash != content_hash:
                raise ValueError("Artifact hash changed")
        return store.merge_research_transition(conversation_id, task_id, attempt_id=attempt_id,
            updates=ResearchUpdates(base_plan_revision=expected_plan_revision, base_checkpoint_id=state.checkpoint_id,
                research={"plan": self.plan.model_dump(mode="json"), **(research_changes or {})},
                manifest_additions={k: v for k, v in self.artifacts.manifest.items() if k not in state.manifest},
                receipt_additions={r.receipt_id: r for r in receipts}), events=events or [])
