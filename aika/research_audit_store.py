"""Stage audit adapter and explicit, read-only resolution of audit dependencies.

Audit notes are provenance, never model evidence. Request bodies are inspected in
memory; only their digest, material locations and field fingerprints are saved.
"""
from __future__ import annotations

import json
import time
from functools import wraps

from aika.research_plan import digest
from aika.research_selection_audit import (
    SUPPORT_FIELDS, AuditCard, AuditGap, AuditIdentity, CandidateEvidence,
    CellVerdict, ConstraintObservation, ContextVisibility, CoverageSelectionAudit,
    ReviewConflict, ReviewObservation, SelectionStep, freeze_requirements,
    observe_support, rule_identity, validate_audit,
)

PREFIX = "selection-audit-"
NOTE_TYPE = "coverage_selection_audit_note"


def audit_boundary(method):
    @wraps(method)
    def run(self, *args, **kwargs):
        started = time.perf_counter()
        count = len(self.metrics)
        failed = True
        try:
            result = method(self, *args, **kwargs)
            failed = False
            return result
        except Exception as exc:
            from aika.research_errors import propagate_persistence_control
            propagate_persistence_control(exc, self.runtime)
            from aika.research_runtime import ResearchPersistenceError
            if not isinstance(exc, ResearchPersistenceError):
                raise self.runtime.persistence_failed(exc) from exc
            raise
        finally:
            if len(self.metrics) > count:
                self.metrics[-1]["boundary_ms"] = (time.perf_counter() - started) * 1000
            elif failed and method.__name__ in {"review", "selection", "context"}:
                self.metrics.append({"stage": method.__name__, "objects": 0, "bytes": 0,
                    "failed": True, "boundary_ms": (time.perf_counter() - started) * 1000})
            if method.__name__ == "decision_input":
                self.input_freeze_ms = (time.perf_counter() - started) * 1000
    return run


def _pointer(value, pointer):
    if pointer == "":
        return value
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        raise ValueError("Invalid audit object pointer")
    for part in pointer[1:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def resolve_audit_note(note, state, *, read, artifact_id=None):
    """Resolve against task-local manifest bytes, not a caller's claimed hashes.

    `read` must enforce current source/availability policy. Historical predicate
    versions remain readable; this function verifies recorded inputs, never
    reruns a historical decision using today's predicate.
    """
    if note.get("type") != NOTE_TYPE or type(note.get("version")) is not int or note["version"] != 1:
        raise ValueError("Unknown audit note version")
    audit = CoverageSelectionAudit.model_validate_json(json.dumps(note["audit"]))
    if (audit.identity.conversation_id, audit.identity.task_id) != (state.conversation_id, state.task_id):
        raise ValueError("Audit belongs to another task")
    if audit.identity.input_revision > state.revision:
        raise ValueError("Audit input revision is in the future")
    if audit.identity.attempt_id not in {a.attempt_id for a in state.attempts}:
        raise ValueError("Unknown audit attempt")
    expected = {cell.key: {"plan_item_id": item.id, **{field: getattr(cell, field) for field in
        ("key", "company", "period", "dimension", "coverage", "condition")}}
        for item in state.plan.items if item.kind != "supplement" for cell in item.coverage_cells}
    if (audit.scope.cutoff != state.cutoff_date or audit.scope.plan_revision > state.plan.plan_revision
            or {cell.key: cell.model_dump(mode="json") for cell in audit.scope.cells} != expected):
        raise ValueError("Audit dropped or changed frozen task requirements")
    bindings = note["bindings"]
    if artifact_id is not None and note["artifact_id"] != artifact_id:
        raise ValueError("Audit note identity differs from its manifest key")
    entry = state.manifest[note["artifact_id"]]
    if note["artifact_id"] in state.invalidated_artifacts or not entry.available:
        raise ValueError("Audit has been invalidated")
    if entry.type != "note" or entry.purpose != "coverage" or digest(note) != entry.content_hash:
        raise ValueError("Audit note content/type mismatch")
    dependencies = set(entry.artifact_dependencies)
    objects = {}
    def get(key):
        if key not in dependencies or key not in state.manifest:
            raise ValueError("Audit reference is outside its formal dependencies")
        if key in state.invalidated_artifacts or not state.manifest[key].available:
            raise ValueError("Audit dependency is invalidated or unavailable")
        if key not in objects:
            objects[key] = read(key)
        return objects[key]
    candidates = {c.candidate_id: c for c in audit.candidates}
    if set(bindings["candidates"]) != set(candidates):
        raise ValueError("Incomplete audit candidate bindings")
    from aika.research_context import evidence_uid
    for cid, candidate in candidates.items():
        key = bindings["candidates"][cid]
        data, source = get(key), state.manifest[key]
        if (source.type != "evidence" or source.content_hash != candidate.object_hash
                or source.evidence_uid != candidate.evidence_uid
                or evidence_uid(data) != candidate.evidence_uid
                or digest(data.get("evidence") or data.get("text") or "") != candidate.passage_digest):
            raise ValueError("Audit candidate does not match its stored original")
    if set(bindings["observations"]) != {o.observation_id for o in audit.observations}:
        raise ValueError("Incomplete audit observation bindings")
    for observation in audit.observations:
        binding = bindings["observations"][observation.observation_id]
        root = binding["artifact_id"]
        original_ref = bindings["candidates"][observation.candidate_id]
        summary_ref = bindings.get("summaries", {}).get(observation.card_key, {}).get("summary")
        if root != (summary_ref if observation.stage == "context" and summary_ref else original_ref):
            raise ValueError("Observation is bound to another candidate's material")
        if state.manifest[root].content_hash != observation.input_object_hash:
            raise ValueError("Audit observation object mismatch")
        get(root)
        fields = binding["fields"]
        if set(fields) != {f.name for f in observation.fields if f.present}:
            raise ValueError("Audit projection field presence mismatch")
        for field in observation.fields:
            if field.present:
                material_ref = fields[field.name]["artifact_id"]
                expected = summary_ref if observation.stage == "context" and summary_ref and field.name == "evidence" else original_ref
                pointer = "/statement" if material_ref == summary_ref else "/" + field.name
                if material_ref != expected or fields[field.name]["pointer"] != pointer:
                    raise ValueError("Observation combines unrelated projection fields")
            value = _pointer(get(fields[field.name]["artifact_id"]), fields[field.name]["pointer"]) if field.present else None
            if digest(value) != field.digest or len(value or "") != field.characters:
                raise ValueError("Audit projection differs from stored material")
    for visibility in audit.context or ():
        if visibility.kind == "verified_summary":
            refs = bindings["summaries"][visibility.card_key]
            summary, verification = get(refs["summary"]), get(refs["verification"])
            if (state.manifest[refs["summary"]].content_hash != visibility.summary_object_hash
                    or state.manifest[refs["verification"]].content_hash != visibility.verification_object_hash
                    or summary.get("status") != "verified" or verification.get("validation_result") != summary.get("validation")):
                raise ValueError("Summary lacks its actual support verification")
    saved_gaps = []
    for key in bindings["gaps"]:
        if state.manifest[key].type != "gap":
            raise ValueError("Audit gap references another artifact type")
        saved_gaps.append(get(key))
    for gap in audit.gaps:
        if not any(all(data.get(k) == v for k, v in gap.model_dump(mode="json").items()) for data in saved_gaps):
            raise ValueError("Audit gap lacks a matching formal gap object")
    previous = bindings.get("previous")
    if audit.identity.stage in {"final_selection", "context"} and not previous:
        raise ValueError("Audit lacks its predecessor stage")
    if previous:
        parent = get(previous)
        if parent.get("type") != NOTE_TYPE:
            raise ValueError("Audit chain does not reference an audit")
        earlier = CoverageSelectionAudit.model_validate_json(json.dumps(parent["audit"]))
        if earlier.scope != audit.scope or earlier.rules != audit.rules or earlier.identity.input_revision > audit.identity.input_revision:
            raise ValueError("Audit chain scope/revision mismatch")
        expected = {"review": "review", "final_selection": "review", "context": "final_selection"}.get(audit.identity.stage)
        if expected and earlier.identity.stage != expected:
            raise ValueError("Audit chain predecessor has the wrong stage")
        if audit.identity.stage in {"final_selection", "context"}:
            if (audit.candidates != earlier.candidates or audit.review != earlier.review
                    or audit.observations[:len(earlier.observations)] != earlier.observations):
                raise ValueError("Audit changed its predecessor's observations")
        if audit.identity.stage == "context":
            for field in ("cards", "initial_card_keys", "final_card_keys", "selection_steps", "selection_verification"):
                if getattr(audit, field) != getattr(earlier, field):
                    raise ValueError("Context changed the final selection decision")
            if not set(g.model_dump_json() for g in earlier.gaps) <= set(g.model_dump_json() for g in audit.gaps):
                raise ValueError("Context erased a selection gap")
        resolve_audit_note(parent, state, read=read, artifact_id=previous)
    if audit.identity.stage == "context":
        request = note.get("request")
        if not isinstance(request, dict) or request.get("status") not in {"assembled", "assembly_failed", "no_model_request"}:
            raise ValueError("Context lacks its request assembly status")
        if any(c.request_digest != request.get("digest") for c in audit.context or ()):
            raise ValueError("Context is bound to another request digest")
        if (request["status"] == "no_model_request") != (audit.context is None):
            raise ValueError("Unobserved context must explicitly have no model request")
    return audit


def query_selection_audits(store, cid, tid, *, stage=None, cell_key=None, source_status=None):
    """Explicit local query. Does not construct an engine, resume or mutate files."""
    from aika.research_state import readable_research
    from aika.research_protocol import safe_json
    state = readable_research(store.task(cid, tid)["research"])
    version = state.effective_config.get("selection_audit_version")
    if version is None:
        return {"status": "legacy/unknown", "version": None, "audits": []}
    if type(version) is not int or version != 1:
        raise ValueError("Unknown selection audit contract")
    rows = []
    for key, entry in state.manifest.items():
        if not key.startswith(PREFIX) or entry.origin_task_id:
            continue
        if stage is not None and not key.startswith(PREFIX + stage + "-"):
            continue
        note = store.read_research_artifact(cid, tid, key, source_status=source_status)
        audit = resolve_audit_note(note, state, artifact_id=key, read=lambda ref: store.read_research_artifact(cid, tid, ref, source_status=source_status))
        if cell_key is None or any(c.key == cell_key for c in audit.scope.cells):
            rows.append({"artifact_id": key, "content_hash": entry.content_hash, "content": safe_json(note)})
    rows.sort(key=lambda row: (row["content"]["audit"]["identity"]["input_revision"], row["artifact_id"]))
    return {"status": "observed" if rows else "unknown", "version": 1, "audits": rows}


def validate_audit_transition(current, candidate, *, read):
    """Validate the local audit chain and return the final object at publication."""
    if current.effective_config.get("selection_audit_version") != 1 or candidate.checkpoint_id == current.checkpoint_id:
        return
    stage = candidate.last_completed_node
    required = {"review": ("review",), "summarize": ("review", "final_selection"),
                "generate_answer": ("review", "final_selection", "context"),
                "verify_answer": ("review", "final_selection", "context"),
                "publish": ("review", "final_selection", "context")}.get(stage, ())
    if not required:
        return
    graph = read(candidate.graph_checkpoint_ref)["state"]
    refs = graph.get("runtime_metadata", {}).get("selection_audits", {})
    final = None
    if stage == "publish":
        final = read(candidate.report_artifact_id)
        refs = {read(key).get("audit", {}).get("identity", {}).get("stage"): key
                for key in final.get("selection_audit_refs", []) if key in candidate.manifest}
    for name in required:
        key = refs.get(name)
        if key not in candidate.manifest:
            raise ValueError("Stage checkpoint lacks its required audit")
        note = read(key)
        audit = resolve_audit_note(note, candidate, read=read, artifact_id=key)
        if audit.identity.stage != name or audit.identity.input_revision > current.revision:
            raise ValueError("Stage audit has the wrong decision identity")
        if (stage, name) in {("review", "review"), ("summarize", "final_selection")} and audit.identity.attempt_id != current.attempt_id:
            raise ValueError("New stage decision belongs to an old attempt")
    if "final_selection" in required and read(refs["final_selection"])["bindings"]["previous"] != refs["review"]:
        raise ValueError("Checkpoint mixes review and selection chains")
    if "context" in required:
        if read(refs["context"])["bindings"]["previous"] != refs["final_selection"]:
            raise ValueError("Checkpoint mixes selection and context chains")
        request = read(refs["context"])["request"]
        if request["status"] not in {"assembled", "no_model_request"}:
            raise ValueError("Unassembled generation cannot complete")
        if stage != "publish" and request["generation_id"] != graph.get("generation_id"):
            raise ValueError("Stage checkpoint mixes generations")
    if final is not None:
        validate_final_audits(final, candidate, read=read, refs=refs)
    return final


def validate_final_audits(final, state, *, read, refs):
    """Bind the independently recorded verification to this chain and generation."""
    expected = [refs[name] for name in ("review", "final_selection", "context")]
    declared = final.get("selection_audit_refs", [])
    if len(declared) != 4 or len(set(declared)) != 4 or declared[:3] != expected:
        raise ValueError("Final report has a mixed audit chain")
    key = declared[3]
    entry = state.manifest[key]
    verification = read(key)
    context = read(refs["context"])
    required = set(expected) | set(context["bindings"]["gaps"])
    if (entry.type != "note" or entry.origin_task_id or key in state.invalidated_artifacts or not entry.available
            or verification.get("type") != "coverage_answer_verification"
            or type(verification.get("version")) is not int or verification["version"] != 1
            or verification.get("answer_digest") != digest(final["answer"])
            or verification.get("generation_id") != context["request"]["generation_id"]
            or verification.get("selection_audit_refs") != expected
            or not required <= set(entry.artifact_dependencies)):
        raise ValueError("Final answer verification has the wrong generation or dependencies")
    if state.effective_config.get("publication_contract_version") == 1:
        from aika.research_publication import validate_publication_contract
        validate_publication_contract(final, state, read=read)
    if state.report_artifact_id:
        report_deps = set(state.manifest[state.report_artifact_id].artifact_dependencies)
        if not set(declared) | set(final.get("gap_refs", [])) <= report_deps:
            raise ValueError("Final report references lack formal dependencies")


class StageAudits:
    def __init__(self, runtime):
        self.runtime = runtime
        self.refs = {}
        self.metrics = []
        self.input_revision = None

    @property
    def enabled(self):
        value = self.runtime.state().effective_config.get("selection_audit_version")
        if value is not None and (type(value) is not int or value != 1):
            raise ValueError("Unknown selection audit contract")
        return value == 1

    @audit_boundary
    def decision_input(self):
        self.input_revision = self.runtime.state().revision
        r = self.runtime
        if self.enabled and r.scope.get()[0] == "review":
            # Supplement items repeat an owner's cells as retrieval work. They
            # do not add user requirements or acquire ownership of those cells.
            plan = r.session.plan.model_copy(update={"items": [i for i in r.session.plan.items if i.kind != "supplement"]})
            self.input_scope = freeze_requirements(r.session.question_plan, r.session.task_plan, plan, cutoff=r.session.cutoff)

    def _read(self, key):
        r = self.runtime
        if key in r.state().manifest:
            return r.store.read_research_artifact(r.cid, r.tid, key, source_status=r.source_status)
        entry = r.session.artifacts.manifest[key]
        for source in entry.source_dependencies:
            if r.source_status(source) != "valid":
                raise ValueError("source_unavailable")
        # Some resumed nodes defer the manifest until newly created plan owners
        # can be committed with the checkpoint. Materialize those staged bytes
        # before resolving them, without publishing the reference early.
        if entry.content_hash in r.session.artifacts.objects:
            for h in dict.fromkeys([entry.original_object_hash, entry.content_hash]):
                if h:
                    r.store.save_research_object(r.cid, r.tid, attempt_id=r.attempt_id,
                                                value=r.session.artifacts.objects[h])
        value = r.store.workspace.read(r.cid, r.tid, entry.content_hash)
        return value

    def _previous(self, stage):
        key = self.refs.get(stage)
        return self._read(key) if key else None

    def _observe(self, audit, candidate, projection, stage, key, bindings, *, card=None, field_refs=None):
        entry = self.runtime.session.artifacts.manifest[key]
        output = []
        for cell in audit.scope.cells:
            oid = "observation-" + digest([stage, candidate.candidate_id, card, cell.key, projection])
            obs = observe_support(oid, candidate, cell.key, projection,
                question_plan=self.runtime.session.question_plan, scope=audit.scope, stage=stage,
                card_key=card, input_object_hash=entry.content_hash)
            bindings[oid] = {"artifact_id": key, "fields": field_refs if field_refs is not None else {
                name: {"artifact_id": key, "pointer": "/" + name} for name in SUPPORT_FIELDS if name in projection}}
            output.append(obs)
        return tuple(output)

    def _write(self, audit, bindings, *, previous=None, request=None, stage=None):
        from aika.research_runtime import ResearchPersistenceError
        from aika.research_checkpoint import ResearchUpdates
        from aika.research_state import ArtifactEntry, revised
        r = self.runtime
        started = time.perf_counter()
        metric = {"stage": audit.identity.stage, "objects": 0, "bytes": 0, "failed": True}
        try:
            validate_audit(audit, expected_scope=audit.scope, known_candidates=audit.candidates)
            owner = next(i.id for i in r.session.plan.items if i.kind == "comparison")
            bindings = json.loads(json.dumps(bindings))
            for gap in audit.gaps:
                refs = [bindings["candidates"][cid] for cid in gap.candidate_ids]
                cell = next(c for c in audit.scope.cells if c.key == gap.cell_key)
                cause = {"card_budget_exceeded": "本次选证尝试超出卡片预算",
                         "context_budget_exceeded": "本次装配尝试超出上下文 token 预算",
                         "selection_omitted": "已有合格证据尚未选入；未证明资料或预算不足",
                         "no_candidate": "当前候选中未找到合格支持",
                         "summary_support_lost": "已有摘要未保留此要求的支持"}.get(gap.code, "最终材料未覆盖此要求")
                if gap.constraint:
                    cause += f"（尝试 {gap.constraint.attempted}，上限 {gap.constraint.limit}）"
                gap_key = r.session.artifacts.add(owner, "gap", r.scope.get()[0],
                    {"reason": f"{cell.company or '主题'} {cell.period or '请求适用期'} {cell.condition}：{cause}；不据此认定公司未披露。",
                     **gap.model_dump(mode="json")}, refs)
                if gap_key not in bindings["gaps"]:
                    bindings["gaps"].append(gap_key)
            dependencies = set(bindings["candidates"].values()) | set(bindings["gaps"])
            for binding in bindings["observations"].values():
                dependencies.add(binding["artifact_id"])
                dependencies.update(v["artifact_id"] for v in binding["fields"].values())
            for refs in bindings.get("summaries", {}).values():
                dependencies.update(refs.values())
            if previous:
                dependencies.add(previous)
            bindings = {**bindings, "previous": previous}
            payload = {"type": NOTE_TYPE, "version": 1, "artifact_id": "", "audit": audit.model_dump(mode="json"),
                       "bindings": bindings, "request": request,
                       "statement": "阶段覆盖与材料可见性审计；不作为事实证据", "status": "unverified",
                       "evidence_refs": [], "source_dependencies": [], "as_of_date": r.session.cutoff or "unknown"}
            # Identity excludes its own artifact_id, avoiding a recursive hash.
            key = PREFIX + audit.identity.stage + "-" + digest(payload)
            payload["artifact_id"] = key
            dependencies = sorted(dependencies)
            sources = {s.model_dump_json(): s for ref in dependencies for s in r.session.artifacts.manifest[ref].source_dependencies}
            entry = ArtifactEntry(artifact_id=key, type="note", purpose="coverage", plan_item_id=owner,
                stage=stage or r.scope.get()[0], content_hash=digest(payload), artifact_dependencies=dependencies,
                source_dependencies=list(sources.values()))
            metric["build_ms"] = (time.perf_counter() - started) * 1000
            metric["input_freeze_ms"] = getattr(self, "input_freeze_ms", 0)
            before = time.perf_counter()
            # Dependencies and the audit object are written before any reference.
            initial = r.state()
            written = {entry.content_hash: payload}
            for ref in dependencies:
                dep = r.session.artifacts.manifest[ref]
                if ref not in initial.manifest:
                    for h in dict.fromkeys([dep.original_object_hash, dep.content_hash]):
                        if h:
                            r.store.save_research_object(r.cid, r.tid, attempt_id=r.attempt_id, value=r.session.artifacts.objects[h])
                            written[h] = r.session.artifacts.objects[h]
            r.store.save_research_object(r.cid, r.tid, attempt_id=r.attempt_id, value=payload)
            metric["write_ms"] = (time.perf_counter() - before) * 1000
            additions = {ref: r.session.artifacts.manifest[ref] for ref in dependencies}
            additions[key] = entry
            current = r.state()
            view = revised(current, manifest={**current.manifest, **additions})
            before = time.perf_counter()
            resolve_audit_note(payload, view, read=self._read)
            metric["resolve_ms"] = (time.perf_counter() - before) * 1000
            r.session.artifacts.manifest[key] = entry
            r.session.artifacts.objects[entry.content_hash] = payload
            # Review/selection are committed with their stage checkpoint. Context
            # must be durable before a physical model call, so commits here.
            before = time.perf_counter()
            if audit.identity.stage == "context":
                r.commit(ResearchUpdates(manifest_additions={k: v for k, v in additions.items() if k not in current.manifest}))
            metric["commit_ms"] = (time.perf_counter() - before) * 1000 if audit.identity.stage == "context" else None
            self.refs[audit.identity.stage] = key
            from aika.research_workspace import encode_json
            metric.update(objects=len(written), bytes=sum(len(encode_json(value)) for value in written.values()), failed=False)
            return key
        except Exception as exc:
            from aika.research_errors import propagate_persistence_control
            propagate_persistence_control(exc, r)
            raise r.persistence_failed(exc) from exc
        finally:
            metric["total_ms"] = (time.perf_counter() - started) * 1000
            self.metrics.append(metric)

    @audit_boundary
    def review(self, graph):
        if not self.enabled:
            return
        r = self.runtime
        previous = self._previous("review")
        scope = self.input_scope
        if previous:
            frozen = CoverageSelectionAudit.model_validate_json(json.dumps(previous["audit"])).scope
            if scope.cells != frozen.cells or scope.cutoff != frozen.cutoff or scope.question_digest != frozen.question_digest:
                raise ValueError("Research requirements changed after freezing")
            scope = frozen
        candidates, refs, observations, bindings = [], {}, [], {}
        report = graph["review_report"]
        for candidate in graph["candidates"]:
            uid = r.candidate_uids[candidate.candidate_id]
            key = next(k for k, e in r.session.artifacts.manifest.items() if e.evidence_uid == uid)
            data = self._read(key)
            refs[candidate.candidate_id] = key
            candidates.append(CandidateEvidence(candidate_id=candidate.candidate_id, evidence_uid=uid,
                object_hash=r.session.artifacts.manifest[key].content_hash,
                passage_digest=digest(data.get("evidence") or data.get("text") or ""), source_status="valid"))
        audit = CoverageSelectionAudit(identity=AuditIdentity(conversation_id=r.cid, task_id=r.tid,
            attempt_id=r.attempt_id, input_revision=self.input_revision, stage="review", origin="new_execution"),
            scope=scope, rules=rule_identity(), candidates=tuple(candidates), saved_candidate_ids=tuple(refs),
            review=ReviewObservation(source=report.source, degraded=report.degraded,
                accepted_ids=tuple(report.accepted_ids), rejected_ids=tuple(report.rejected_ids),
                conflicts=tuple(ReviewConflict(candidate_ids=tuple(c["candidate_ids"]), explanation=str(c["reason"])[:500] if c.get("reason") else None) for c in report.conflicts)))
        for candidate in candidates:
            observations.extend(self._observe(audit, candidate, self._read(refs[candidate.candidate_id]), "candidate", refs[candidate.candidate_id], bindings))
        audit = replace_audit(audit, observations=tuple(observations))
        self._write(audit, {"candidates": refs, "observations": bindings, "gaps": [], "summaries": {}}, previous=self.refs.get("review"))

    @audit_boundary
    def selection(self, graph):
        if not self.enabled:
            return
        note = self._previous("review")
        audit = CoverageSelectionAudit.model_validate_json(json.dumps(note["audit"]))
        bindings = json.loads(json.dumps(note["bindings"]))
        candidates = {c.candidate_id: c for c in audit.candidates}
        trace = graph["summary_metadata"]["selection_trace"]
        cards, steps, observations = {}, [], list(audit.observations)
        def keys(rows):
            result = []
            for row in rows:
                ids = tuple(row["candidate_ids"])
                primary = candidates[ids[0]]
                key = "card-" + digest([list(ids), primary.passage_digest])
                cards[key] = AuditCard(card_key=key, candidate_ids=ids, primary_id=ids[0], passage_digest=primary.passage_digest)
                result.append(key)
            return tuple(result)
        initial = keys(trace[0]["cards"])
        before = initial
        for index, item in enumerate(trace[1:]):
            after = keys(item["cards"])
            overflow = item.get("attempted", 0) > item.get("limit", 0)
            constraint = ConstraintObservation(resource="cards", attempted=item["attempted"], limit=item["limit"]) if overflow else None
            steps.append(SelectionStep(step_id=f"step-{index}", before=before, after=after,
                code="card_budget_exceeded" if constraint else "replaced_for_coverage" if before != after else "unknown",
                explanation=item["reason"], constraint=constraint))
            before = after
        audit = replace_audit(audit, cards=tuple(cards.values()), initial_card_keys=initial,
            final_card_keys=before, selection_steps=tuple(steps))
        for phase, selected in [("initial_selection", initial), ("final_selection", before)]:
            for key in selected:
                candidate = candidates[cards[key].primary_id]
                ref = bindings["candidates"][candidate.candidate_id]
                observations.extend(self._observe(audit, candidate, self._read(ref), phase, ref, bindings["observations"], card=key))
        eligible = set(audit.review.accepted_ids) - set(audit.review.rejected_ids) - {i for c in audit.review.conflicts for i in c.candidate_ids}
        verdicts, gaps = [], []
        for cell in audit.scope.cells:
            witnesses = [o.observation_id for o in observations if o.stage == "final_selection" and o.cell_key == cell.key and o.supported and o.candidate_id in eligible]
            verdicts.append(CellVerdict(cell_key=cell.key, status="supported" if witnesses else "missing", observation_ids=tuple(witnesses)))
            if not witnesses:
                qualified = tuple(o.candidate_id for o in audit.observations if o.cell_key == cell.key and o.supported and o.candidate_id in eligible)
                supporting = {o.candidate_id for o in audit.observations if o.cell_key == cell.key and o.supported}
                conflicted = {i for c in audit.review.conflicts for i in c.candidate_ids}
                if qualified:
                    code, ids = "selection_omitted", tuple(dict.fromkeys(qualified))
                elif supporting and supporting <= set(audit.review.rejected_ids):
                    code, ids = "review_rejected", tuple(sorted(supporting))
                elif supporting and supporting <= conflicted:
                    code, ids = "review_conflict", tuple(sorted(supporting))
                elif not supporting:
                    code, ids = "no_candidate", ()
                else:
                    code, ids = "unknown", ()
                planned = next((g for g in graph["summary_metadata"].get("selection_gaps", [])
                                if g["cell_key"] == cell.key), None)
                constraint = None
                explanation = None
                if qualified and planned and planned["code"] in {
                        "selection_omitted", "card_budget_exceeded", "context_budget_exceeded"}:
                    code = planned["code"]
                    if planned.get("constraint"):
                        constraint = ConstraintObservation.model_validate(planned["constraint"])
                    explanation = planned.get("explanation")
                gaps.append(AuditGap(cell_key=cell.key, code=code, candidate_ids=ids,
                                     constraint=constraint, explanation=explanation))
        audit = replace_audit(audit, identity={**audit.identity.model_dump(mode="json"), "attempt_id": self.runtime.attempt_id, "stage": "final_selection", "input_revision": self.input_revision},
            observations=tuple(observations), selection_verification=tuple(verdicts), gaps=tuple(gaps))
        self._write(audit, bindings, previous=self.refs["review"])

    @audit_boundary
    def context(self, args, kwargs, *, role="", method="", failure=None):
        r = self.runtime
        if not self.enabled or r.scope.get()[0] != "generate_answer":
            return
        note = self._previous("final_selection")
        if note is None:
            raise ValueError("Generation lacks final selection audit")
        audit = CoverageSelectionAudit.model_validate_json(json.dumps(note["audit"]))
        bindings = json.loads(json.dumps(note["bindings"]))
        request_digest = digest({"args": list(args), "kwargs": kwargs})
        generation = r.active_generation.operation_id if r.active_generation else None
        previous = self._previous("context")
        if previous and previous["request"]["digest"] == request_digest and previous["request"]["generation_id"] == generation:
            return
        # Inspect only structured material channels, never search arbitrary prose
        # for a passage and mistake a quotation or a locator for factual input.
        prompt = kwargs.get("user_prompt") or (kwargs.get("messages") or [{}])[-1].get("content", "")
        try:
            start = prompt.find("{")
            payload = json.loads(prompt[start:]) if start >= 0 else {}
        except (ValueError, TypeError, AttributeError):
            payload = {}
        materials = []
        for row in payload.get("evidence_cards", []):
            materials.append((row, None))
        for obj in payload.get("research_context", {}).get("artifacts", []):
            materials.append((obj["content"], obj["artifact_id"]))
        candidates = {c.candidate_id: c for c in audit.candidates}
        cards = {c.card_key: c for c in audit.cards}
        observations, visibility, gaps = list(audit.observations), [], list(audit.gaps)
        for card_key in audit.final_card_keys:
            candidate = candidates[cards[card_key].primary_id]
            ref = bindings["candidates"][candidate.candidate_id]
            original = self._read(ref)
            def matches(data):
                if not isinstance(data, dict):
                    return False
                from aika.research_context import evidence_uid
                uid = data.get("evidence_uid")
                if uid is None and (data.get("evidence") or data.get("evidence_span") or data.get("text")):
                    try:
                        uid = evidence_uid(data)
                    except ValueError:
                        pass
                return uid == candidate.evidence_uid if uid is not None else (
                    data.get("candidate_ids", [])[:1] == [candidate.candidate_id]
                    or candidate.evidence_uid in data.get("evidence_refs", []))
            matching = [(data, key) for data, key in materials if matches(data)]
            exposed = next(((data, key) for data, key in matching if digest(data.get("evidence") or data.get("text") or "") == candidate.passage_digest), None)
            kind, summary_hash, verification_hash = "identity_only" if matching else "missing", None, None
            seen = ()
            if exposed and not failure:
                data, _ = exposed
                projection = {k: v for k, v in data.items() if k in SUPPORT_FIELDS}
                # Every claimed field must be identical to the stored original.
                if any(original.get(k) != v for k, v in projection.items()):
                    raise ValueError("Request projection is not bound to its original")
                seen = self._observe(audit, candidate, projection, "context", ref, bindings["observations"], card=card_key)
                kind = "original"
            elif not failure:
                summary = next(((data, key) for data, key in materials if key and isinstance(data, dict)
                    and data.get("status") == "verified" and data.get("evidence_refs") == [candidate.evidence_uid]
                    and data.get("statement")), None)
                if summary:
                    data, key = summary
                    owner = r.session.artifacts.manifest[key].plan_item_id
                    verification = r.session.artifacts.add(owner, "note", "generate_answer",
                        {"statement": "摘要支持核验结果", "validation_result": data["validation"]}, [key])
                    # Locator metadata contributes only when actually present in
                    # this request. Never copy hidden original metadata into the
                    # observed model input.
                    visible = next((item for item, _ in matching), {})
                    projection = {k: v for k, v in visible.items() if k in SUPPORT_FIELDS and k not in {"evidence", "text"} and original.get(k) == v}
                    projection["evidence"] = data["statement"]
                    field_refs = {k: {"artifact_id": key if k == "evidence" else ref, "pointer": "/statement" if k == "evidence" else "/" + k} for k in projection}
                    seen = self._observe(audit, candidate, projection, "context", key, bindings["observations"], card=card_key, field_refs=field_refs)
                    kind = "verified_summary"
                    summary_hash = r.session.artifacts.manifest[key].content_hash
                    verification_hash = r.session.artifacts.manifest[verification].content_hash
                    bindings["summaries"][card_key] = {"summary": key, "verification": verification}
                    for observed in seen:
                        if not observed.supported and any(o.cell_key == observed.cell_key and o.card_key == card_key and o.supported for o in audit.observations if o.stage == "final_selection"):
                            gaps.append(AuditGap(cell_key=observed.cell_key, code="summary_support_lost", candidate_ids=(candidate.candidate_id,)))
            observations.extend(seen)
            visibility.append(ContextVisibility(card_key=card_key, kind=kind, request_digest=request_digest,
                observation_ids=tuple(o.observation_id for o in seen), summary_object_hash=summary_hash, verification_object_hash=verification_hash))
        supported = {o.cell_key for o in observations if o.stage == "context" and o.supported}
        no_request = not kwargs and failure is None
        for cell in audit.scope.cells:
            if not no_request and cell.key not in supported and not any(g.cell_key == cell.key for g in gaps):
                diagnostics = getattr(failure, "diagnostics", {})
                attempted, limit = diagnostics.get("count"), diagnostics.get("available")
                constraint = ConstraintObservation(resource="tokens", attempted=attempted, limit=limit,
                    count_mode=diagnostics.get("count_kind", "estimated")) if type(attempted) is int and type(limit) is int and attempted > limit else None
                gaps.append(AuditGap(cell_key=cell.key, code="context_budget_exceeded" if constraint else "unknown", constraint=constraint))
        audit = replace_audit(audit, identity={**audit.identity.model_dump(mode="json"), "attempt_id": r.attempt_id,
            "stage": "context", "input_revision": getattr(r, "context_input_revision", r.state().revision)},
            observations=tuple(observations), context=None if no_request else tuple(visibility), gaps=tuple(gaps))
        self._write(audit, bindings, previous=self.refs["final_selection"], request={"digest": request_digest,
            "generation_id": generation, "role": role, "method": method,
            "status": "assembly_failed" if failure else "assembled" if kwargs else "no_model_request"})

    @audit_boundary
    def before_finalize(self, answer, verification):
        if not self.enabled:
            return {}
        r = self.runtime
        self.require("context")
        note = self._previous("context")
        if note["request"]["status"] == "assembly_failed":
            raise ValueError("Failed request assembly cannot be published")
        owner = next(i.id for i in r.session.plan.items if i.kind == "comparison")
        refs = [self.refs[s] for s in ("review", "final_selection", "context")]
        gaps = list(note["bindings"]["gaps"])
        publication = None
        if r.state().effective_config.get("publication_contract_version") == 1:
            from aika.professional_qa import EvidenceCard
            from aika.research_plan import plain, requested_cells
            from aika.research_publication import answer_cell_coverage, audit_coverage
            audit = note["audit"]
            by_card = {c["card_key"]: c for c in audit["cards"]}
            by_id = {c["candidate_id"]: c for c in audit["candidates"]}
            registry = {uid: cid for cid, uid in r.state().citation_registry.items()}
            cards = []
            for key in audit["final_card_keys"]:
                cid = by_card[key]["primary_id"]
                original = self._read(note["bindings"]["candidates"][cid])
                cards.append(EvidenceCard(**{**{k: v for k, v in original.items() if k in EvidenceCard.__dataclass_fields__},
                                            "citation_id": registry[by_id[cid]["evidence_uid"]]}))
            cells = requested_cells(r.session.question_plan, r.session.task_plan)
            answer_coverage = answer_cell_coverage(answer, cells, r.session.question_plan, cards, r.session.cutoff)
            for cell in cells:
                if cell.key in answer_coverage["missing_cell_keys"]:
                    key = r.session.artifacts.add(owner, "gap", "verify_answer", {
                        "cell_key": cell.key, "company": cell.company, "period": cell.period,
                        "dimension": cell.dimension, "reason_code": "answer_coverage_missing",
                        "reason": f"答案尚未实质回答 {cell.company or '主题'} {cell.period or '请求适用期'} {cell.condition}"}, refs)
                    gaps.append(key)
            selected, context_cells = audit_coverage(audit, note["request"]["status"])
            publication = {"conversation_id": r.cid, "task_id": r.tid, "attempt_id": r.attempt_id,
                "input_revision": r.state().revision, "generation_id": note["request"]["generation_id"],
                "scope_digest": audit["scope"]["digest"], "question_plan": plain(r.session.question_plan),
                "required_cells": sorted(c.key for c in cells), "selected_cells": sorted(selected),
                "context_cells": sorted(context_cells), "answer_coverage": answer_coverage, "verification": verification}
        result = r.session.artifacts.add(owner, "note", "verify_answer", {
            "statement": "最终回答独立核验记录；答案覆盖与选证覆盖分别计算", "status": "unverified",
            "type": "coverage_answer_verification", "version": 1,
            "attempt_id": r.attempt_id, "input_revision": r.state().revision,
            "answer_digest": digest(answer), "verification": verification,
            **({"answer_coverage": publication["answer_coverage"]} if publication else {}),
            "selection_audit_refs": refs, "generation_id": note["request"]["generation_id"]}, [*refs, *gaps])
        return {"audit_dependencies": [*refs, result], "audit_gap_refs": gaps,
                **({"publication": publication} if publication else {})}

    @audit_boundary
    def require(self, stage):
        if not self.enabled:
            return
        note = self._previous(stage)
        if note is None:
            raise ValueError("Required stage audit is missing")
        state = self.runtime.state()
        audit = resolve_audit_note(note, state, read=self._read)
        if audit.identity.stage != stage:
            raise ValueError("Audit stage mismatch")
        if stage == "context":
            generation = self.runtime.active_generation
            if not generation or note["request"]["generation_id"] != generation.operation_id:
                raise ValueError("Context audit belongs to another generation")

    @audit_boundary
    def publication(self, final_object, answer):
        if not self.enabled:
            return
        self.require("context")
        refs = final_object.get("selection_audit_refs", [])
        if not set(self.refs[s] for s in ("review", "final_selection", "context")) <= set(refs):
            raise ValueError("Report lacks its current audit chain")
        validate_final_audits(final_object, self.runtime.state(), read=self._read, refs=self.refs)

    @audit_boundary
    def reuse_generation(self, generation_id):
        if not self.enabled:
            return
        r = self.runtime
        matches = []
        for key in r.state().manifest:
            if key.startswith(PREFIX + "context-"):
                note = self._read(key)
                if note["request"]["generation_id"] == generation_id and note["bindings"]["previous"] == self.refs.get("final_selection"):
                    matches.append(note)
        if not matches:
            raise ValueError("Saved generation lacks its original context audit")
        note = max(matches, key=lambda value: value["audit"]["identity"]["input_revision"])
        self.refs["context"] = note["artifact_id"]
        self.require("context")


def replace_audit(audit, **changes):
    """Strict JSON round trip also validates replaced nested Pydantic values."""
    def wire(value):
        if hasattr(value, "model_dump"):
            return value.model_dump(mode="json")
        if isinstance(value, dict):
            return {k: wire(v) for k, v in value.items()}
        if isinstance(value, (list, tuple)):
            return [wire(v) for v in value]
        return value
    return CoverageSelectionAudit.model_validate_json(json.dumps({**audit.model_dump(mode="json"), **wire(changes)}))
