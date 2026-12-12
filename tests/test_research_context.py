"""Offline P5 evidence and context primitives."""
import pytest
from concurrent.futures import ThreadPoolExecutor

from aika.professional_qa import EvidenceCard, assign_citation_ids
from aika.agents.centralized import CentralLLMBudget
from aika.research_checkpoint import ResearchUpdates, merge_updates
from aika.research_context import (ContextBudget, ContextBudgetExhausted, build_research_context,
                                   ModelTokenCounter, check_summary, check_summary_references, estimate_tokens,
                                   evidence_record, evidence_uid)
from tests.support.workspace import current, query_store


def card(text, source="report"):
    return EvidenceCard(citation_id="", kind="rag", title=source, source=source, evidence=text)


def test_registry_is_append_only_and_legacy_path_is_unchanged(tmp_path):
    a, b, c = card("2025 收入 100 元"), card("2025 收入 200 元"), card("2025 收入 300 元")
    store, cid, state = query_store(tmp_path)
    entries = {}
    for item in (a, b, c):
        uid = evidence_uid(item.to_dict())
        digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value=item.to_dict())
        entries[uid] = {"artifact_id": uid, "type": "evidence", "content_hash": digest,
                        "plan_item_id": "a", "stage": "query_wave", "evidence_uid": uid}
    uid_a, uid_b, uid_c = (evidence_uid(item.to_dict()) for item in (a, b, c))
    with pytest.raises(ValueError, match="absent from manifest"):
        merge_updates(state, ResearchUpdates(evidence_uids=[uid_a]))
    state = merge_updates(state, ResearchUpdates(evidence_uids=[uid_a, uid_b],
                          manifest_additions={uid_a: entries[uid_a], uid_b: entries[uid_b]}))
    registry = state.citation_registry
    assert [x.citation_id for x in assign_citation_ids([b, a], registry)] == ["E2", "E1"]
    assert [x.citation_id for x in assign_citation_ids([b, a])] == ["E1", "E2"]
    state = merge_updates(state, ResearchUpdates(evidence_uids=[uid_a, uid_c], manifest_additions={uid_c: entries[uid_c]}))
    assert state.citation_registry["E1"] == registry["E1"]
    assert assign_citation_ids([c], state.citation_registry)[0].citation_id == "E3"
    assert evidence_uid(a.to_dict()) != evidence_uid(card("2026 收入 100 元").to_dict())
    assert evidence_record(a.to_dict(), original_object="a" * 64)["period"] == "unknown"


def test_context_reads_only_selected_and_dependencies_and_rejects_unavailable():
    manifest = {"a": {"type": "note", "plan_item_id": "A"},
                "b": {"type": "note", "plan_item_id": "B", "artifact_dependencies": ["d"]},
                "d": {"type": "evidence", "plan_item_id": "A", "source_dependencies": [{"source_id": "s"}]}}
    reads = []
    def read(key):
        reads.append(key)
        return {"text": key}
    args = dict(goal="B", read=read, source_status=lambda _: "valid", history=[{"content": "无关" * 500}])
    result = build_research_context(["B"], manifest, ContextBudget(800, 100, 100, 100), **args)
    assert reads == ["b", "d"]
    assert result["context"]["history"] == []
    assert result["diagnostics"]["count_kind"] == "estimated"
    reads.clear()
    args["source_status"] = lambda _: "unavailable"
    with pytest.raises(ValueError, match="source_unavailable|source_deleted"):
        build_research_context(["B"], manifest, ContextBudget(800, 100, 100, 100), **args)
    assert "d" not in reads
    args["source_status"] = lambda _: "valid"
    with pytest.raises(ContextBudgetExhausted):
        build_research_context(["B"], manifest, ContextBudget(20, 1, 1, 1), **args)


def test_omission_audit_is_budgeted_before_stopping_evidence_reduction():
    import json
    manifest = {f"e{i}": {"type": "evidence", "plan_item_id": "A"} for i in range(6)}
    contents = {key: {"evidence": "x" * 120, "score": i} for i, key in enumerate(manifest)}
    objects = [{"artifact_id": key, "type": "evidence", "content": contents[key]} for key in manifest]
    # Dropping one passage fits only if its omission record is forgotten.
    # Another optional passage must be removed without truncating originals.
    before_audit = {"goal": "goal", "plan_item_ids": ["A"], "artifacts": objects[1:], "history": []}
    available = len(json.dumps(before_audit, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    result = build_research_context(["A"], manifest, ContextBudget(available + 3, 1, 1, 1),
        goal="goal", read=contents.__getitem__, source_status=lambda _: "valid", count=len, count_kind="exact")
    payload = result["context"]
    assert len(payload["omitted_artifact_ids"]) >= 2
    assert len(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))) <= available
    assert payload["artifacts"] and all(obj["content"] == contents[obj["artifact_id"]] for obj in payload["artifacts"])


def test_summary_reference_gate():
    registry = {"E1": "a" * 64}
    assert check_summary_references("证据 [E1]", registry, lambda _: True) == []
    assert check_summary_references("无引用", registry, lambda _: True) == ["missing_citation"]
    assert check_summary_references("证据 [E2]", registry, lambda _: True) == ["unresolved:E2"]
    assert check_summary_references("证据 [E1]", registry, lambda _: False) == ["missing_source:E1"]


def test_summary_gate_preserves_quantities_dates_citations_and_gaps():
    registry = {"E1": "a" * 64}
    notes = [{"statement": "2025年收入100亿元", "evidence_refs": ["a" * 64], "as_of_date": "2025-12-31"}]
    good = "2025年收入100亿元 [E1]，截至2025-12-31；风险未核实"
    assert check_summary(good, notes, ["风险未核实"], registry, lambda _: True) == []
    bad = "2025年收入1100万元 [E1]"
    assert set(check_summary(bad, notes, ["风险未核实"], registry, lambda _: True)) == {
        "note_quantity_missing:0", "note_date_missing:0", "unresolved_missing:0"}


def test_registry_survives_concurrent_commits_and_reload(tmp_path):
    store, cid, state = query_store(tmp_path)
    cards = [card(f"证据 {i}") for i in range(8)]
    uids = [evidence_uid(item.to_dict()) for item in cards]
    entries = {}
    for uid, item in zip(uids, cards):
        digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value=item.to_dict())
        entries[uid] = {"artifact_id": uid, "type": "evidence", "content_hash": digest,
                        "plan_item_id": "a", "stage": "query_wave", "evidence_uid": uid}
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda uid: store.register_research_evidence(cid, "task", attempt_id=state.attempt_id,
                                                                   evidence_uids=[uid], artifacts={uid: entries[uid]}), uids))
    saved = current(store, cid)
    assert set(saved.citation_registry.values()) == set(uids)
    assert list(sorted(int(key[1:]) for key in saved.citation_registry)) == list(range(1, 9))
    from aika.conversation_store import ConversationStore
    assert current(ConversationStore(tmp_path), cid).citation_registry == saved.citation_registry


def test_registration_rejects_mismatched_original_before_commit(tmp_path):
    from aika.conversation_store import ConversationConflictError
    store, cid, state = query_store(tmp_path)
    uid = evidence_uid(card("真实原文").to_dict())
    digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value=card("不同原文").to_dict())
    entry = {"artifact_id": "evidence", "type": "evidence", "content_hash": digest,
             "plan_item_id": "a", "stage": "query_wave", "evidence_uid": uid}
    with pytest.raises(ConversationConflictError):
        store.register_research_evidence(cid, "task", attempt_id=state.attempt_id,
                                         evidence_uids=[uid], artifacts={"evidence": entry})
    assert current(store, cid).citation_registry == {}
    assert "evidence" not in current(store, cid).manifest


def test_workspace_read_checks_transitive_sources_and_fails_closed(tmp_path):
    from aika.conversation_store import ConversationConflictError
    store, cid, state = query_store(tmp_path)
    digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"statement": "derived"})
    dep = {"source_id": "doc", "version": "1", "content_hash": "a" * 64}
    entries = {"source": {"artifact_id": "source", "content_hash": digest, "type": "evidence",
                          "plan_item_id": "a", "stage": "query_wave", "source_dependencies": [dep]},
               "note": {"artifact_id": "note", "content_hash": digest, "type": "note",
                        "plan_item_id": "a", "stage": "query_wave", "artifact_dependencies": ["source"]}}
    store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
                                    updates=ResearchUpdates(manifest_additions=entries))
    for checker in (None, lambda _: "deleted", lambda _: "unavailable"):
        with pytest.raises(ConversationConflictError, match="source_unavailable|source_deleted"):
            store.read_research_artifact(cid, "task", "note", source_status=checker)
    assert store.read_research_artifact(cid, "task", "note", source_status=lambda _: "valid") == {"statement": "derived"}


def test_workspace_targeted_read_does_not_read_unrelated_objects(tmp_path, monkeypatch):
    store, cid, state = query_store(tmp_path)
    entries = {}
    for name in ("a", "b", "dep"):
        digest = store.save_research_object(cid, "task", attempt_id=state.attempt_id, value={"name": name})
        entries[name] = {"artifact_id": name, "content_hash": digest, "type": "note",
                         "plan_item_id": "a", "stage": "query_wave",
                         "artifact_dependencies": ["dep"] if name == "b" else []}
    store.merge_research_transition(cid, "task", attempt_id=state.attempt_id,
                                    updates=ResearchUpdates(manifest_additions=entries))
    original = store.workspace.read
    reads = []
    def capture(conversation, task, digest):
        reads.append(digest)
        return original(conversation, task, digest)
    monkeypatch.setattr(store.workspace, "read", capture)
    assert store.read_research_artifact(cid, "task", "b") == {"name": "b"}
    assert set(reads) == {entries["b"]["content_hash"], entries["dep"]["content_hash"]}
    store.workspace.object_path(cid, "task", entries["a"]["content_hash"]).write_bytes(b"damaged")
    reads.clear()
    assert store.read_research_artifact(cid, "task", "b") == {"name": "b"}
    assert entries["a"]["content_hash"] not in reads
    assert store.research_view(cid, "task")["reason_code"] == "object_hash_mismatch"


def test_model_context_guard_blocks_before_call_and_records_no_prompt():
    class Model:
        calls = 0
        def chat_text(self, **kwargs):
            self.calls += 1
            return "ok"
    model = Model()
    budget = CentralLLMBudget(model, max_calls=5, context_budget=ContextBudget(300, 20, 20, 20))
    client = budget.client("answer")
    assert client.chat_text(user_prompt="表格") == "ok"
    with pytest.raises(ContextBudgetExhausted):
        client.chat_text(user_prompt="长来源标识" * 200)
    assert model.calls == 1 and budget.calls["total"] == 1
    diagnostics = budget.diagnostics()["context_checks"]
    assert len(diagnostics) == 2 and diagnostics[1]["count_kind"] == "estimated"
    assert "长来源标识" not in str(diagnostics)
    model.max_tokens = 21
    with pytest.raises(ContextBudgetExhausted, match="output reserve too small"):
        client.chat_text(user_prompt="短内容")
    assert model.calls == 1


def test_context_window_requires_explicit_configuration(monkeypatch):
    monkeypatch.delenv("QA_RESEARCH_CONTEXT_WINDOW", raising=False)
    assert ContextBudget.from_env() is None
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_WINDOW", "8192")
    monkeypatch.setenv("QA_RESEARCH_OUTPUT_RESERVE", "2048")
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_OVERHEAD", "1024")
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_MARGIN", "1024")
    assert ContextBudget.from_env().available == 4096
    monkeypatch.setenv("QA_RESEARCH_CONTEXT_WINDOW", "4000")
    with pytest.raises(ValueError, match="Invalid context budget"):
        ContextBudget.from_env()


def test_source_metadata_distinguishes_title_url_and_known_version():
    record = evidence_record({"kind": "rag", "title": "展示标题", "source": "2025年度报告", "evidence": "正文",
                              "semantic_ref_id": "knowledge:" + "e"*32 + ":7:12"}, original_object="b"*64)
    assert record["source_title"] == "2025年度报告"
    assert record["source_url"] == "unknown" and record["published_at"] == "unknown"
    assert record["version"] == "7" and record["document_id"] == "e"*32


def test_context_drops_whole_low_relevance_evidence_without_cutting_markers():
    manifest = {str(i): {"plan_item_id": "B", "type": "evidence"} for i in range(3)}
    values = {str(i): {"evidence": "2025年100万元 [E1] 来源:定位 " + "长"*120, "score": i} for i in range(3)}
    result = build_research_context(["B"], manifest, ContextBudget(800,100,100,100), goal="B", read=values.__getitem__, source_status=lambda _: "valid")
    assert result["diagnostics"]["omitted_artifact_ids"]
    assert all(obj["content"]["evidence"].startswith("2025年100万元 [E1] 来源:定位") for obj in result["context"]["artifacts"])


def test_tokenizer_binding_and_unavailability_are_explicit():
    samples = ["中文公司的业务与风险", "|2025年度|收入（万元）|\n|2025|100.5|", "knowledge:" + "f"*64 + ":12:123456"]
    matched = ModelTokenCounter("test-model", tokenizer_model_id="test-model", encode=list)
    assert matched.kind == "exact"
    assert all(matched(sample) == len(sample) for sample in samples)
    unmatched = matched.for_model("another-model")
    assert unmatched.kind == "estimated"
    assert all(unmatched(sample) == estimate_tokens(sample) for sample in samples)
    def unavailable(text):
        raise LookupError("tokenizer unavailable")
    counter = ModelTokenCounter("test-model", tokenizer_model_id="test-model", encode=unavailable)
    assert counter(samples[0]) == estimate_tokens(samples[0]) and counter.kind == "estimated"
    counter = ModelTokenCounter("test-model", tokenizer_model_id="test-model", encode=unavailable)
    result = build_research_context([], {}, ContextBudget(1000,100,100,100), goal="中文", read=lambda _:None,
                                    source_status=lambda _:"valid", count=counter, count_kind="exact")
    assert result["diagnostics"]["count_kind"] == "estimated"


def test_corrupt_registry_remains_readable_in_markdown_export():
    from aika.conversation_store import conversation_markdown
    from tests.support.state import initial, turn_for
    turn = turn_for(initial())
    turn["research"]["citation_registry"] = {"E1": [], "E2": {"bad": "uid"}}
    turn["research"]["manifest"] = {"broken": {"evidence_uid": []}}
    markdown = conversation_markdown({"id": "conversation", "turns": [turn]})
    assert "checkpoint_invalid" in markdown and "引用登记含损坏" in markdown

def test_estimate_tokens_is_calibrated_and_still_conservative():
    chinese = "英维克是业内领先的精密温控节能解决方案提供商。" * 10
    ascii_text = "FY2025 revenue 100.5 million CNY, see section 3." * 10
    assert estimate_tokens("") == 0
    assert estimate_tokens("a") == 1
    # A byte is no longer treated as a token, so text must be cheaper than its
    # UTF-8 size, while staying above the observed provider ratio (>=2.4 B/t).
    assert estimate_tokens(chinese) < len(chinese.encode("utf-8"))
    assert estimate_tokens(ascii_text) < len(ascii_text.encode("utf-8"))
    assert estimate_tokens(chinese) >= int(len(chinese) * 0.6)
    assert estimate_tokens(ascii_text) >= int(len(ascii_text) * 0.2)


def test_default_window_holds_the_heaviest_recorded_request():
    # P12 real acceptance measured a 55302-unit summary request that the old
    # byte counter rejected against its 25600 ceiling. The calibrated token
    # budget must hold the same envelope with real headroom.
    request = "x" * 55302
    budget = ContextBudget(65536, 4096, 1024, 4096)
    assert budget.available == 56320
    assert estimate_tokens(request) == 25138
    assert estimate_tokens(request) <= budget.available * 0.5
