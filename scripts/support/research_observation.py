"""Local research observations and preservation checks; no fake providers or pytest."""
import hashlib
import json


def observe(store, cid, tid):
    turn = store.task(cid, tid)
    state = turn["research"]
    objects = {}
    for key, entry in state["manifest"].items():
        data = store.workspace.object_path(cid, tid, entry["content_hash"]).read_bytes()
        actual = hashlib.sha256(data).hexdigest()
        assert actual == entry["content_hash"], key
        objects[key] = actual
    return {"status": turn["status"], "checkpoint_id": state["checkpoint_id"],
        "next_node": state["next_node"], "round_index": state["round_index"],
        "original_question": state["original_question"], "research_goal": state["research_goal"],
        "config_fingerprint": state["config_fingerprint"], "effective_config": state["effective_config"],
        "attempt_id": state["attempt_id"], "attempts": state["attempts"],
        "plan": state["plan"], "citation_registry": state["citation_registry"],
        "receipts": state["assignment_receipts"], "budget": state["budget"], "objects": objects,
        "report_artifact_id": state["report_artifact_id"]}


def assert_preserved(before, after):
    for key in ("original_question", "research_goal", "config_fingerprint", "effective_config"):
        assert after[key] == before[key], key
    assert after["plan"]["plan_revision"] >= before["plan"]["plan_revision"]
    assert after["plan"]["change_log"][:len(before["plan"]["change_log"])] == before["plan"]["change_log"]
    assert all(after["objects"][key] == value for key, value in before["objects"].items())
    assert all(after["citation_registry"][key] == value for key, value in before["citation_registry"].items())
    for key, receipt in before["receipts"].items():
        assert after["receipts"][key] == receipt
    for key in ("calls_reserved", "calls_used", "retrieval_rounds_started", "retries_started"):
        assert after["budget"][key] >= before["budget"][key], key
    assert after["budget"]["limits"] == before["budget"]["limits"]
    assert after["budget"]["calls_reserved"] <= after["budget"]["limits"]["max_calls"]
    operations = {op["operation_id"]: op for op in after["budget"]["operations"]}
    for old in before["budget"]["operations"]:
        current = operations[old["operation_id"]]
        if old["status"] != "prepared":
            assert current == old
        else:
            assert current["status"] in {"prepared", "succeeded", "failed", "unknown"}
            for key in ("attempt_id", "operation_key", "kind", "owner_id", "node", "round_index",
                        "role", "method", "retry_index", "calls_reserved", "input_hash"):
                assert current[key] == old[key], (old["operation_id"], key)
    assert sum(op["calls_reserved"] for op in operations.values()) == after["budget"]["calls_reserved"]
    assert sum(op["calls_used"] for op in operations.values()) == after["budget"]["calls_used"]
    for item in before["plan"]["items"]:
        if item["status"] == "completed":
            current = next(row for row in after["plan"]["items"] if row["id"] == item["id"])
            assert current["status"] == "completed"


def save_observations(root, **observations):
    (root / "observations.json").write_text(json.dumps(observations, ensure_ascii=False, indent=2))
