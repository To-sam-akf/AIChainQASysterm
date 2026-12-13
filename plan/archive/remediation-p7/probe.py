"""Identical single-point counters against either isolated application snapshot."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("root", type=Path)
parser.add_argument("variant", choices=["baseline", "candidate"])
parser.add_argument("--label", default="initial")
args = parser.parse_args()
repo = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(args.root / args.variant), str(repo / "plan/archive/remediation-p1")]
import requests  # Same import-time local capability probe as the p1 harness.
from p5_guard import LocalGuard
guard = LocalGuard(args.root, "probe", 0)
guard.install()
from counts import CallCounts
from aika import conversation_store, research_workspace
from aika.langgraph_runner import LangGraphAgentRunner
from aika.research_context import ContextBudget
from aika.research_runtime import TaskResearchRuntime
from tests.support.workspace import make_store

directory = args.root / ("single-point-" + args.variant + "-" + args.label)
directory.mkdir(exist_ok=False)
store, cid, state = make_store(directory / "conversations")
runtime = TaskResearchRuntime(store, cid, state.task_id, state.attempt_id,
                              budget=ContextBudget(32768, 4096, 1024, 2048))
counts = CallCounts()
original_read = Path.read_bytes
def read_bytes(path):
    data = original_read(path)
    kind = 'object' if 'objects' in path.parts else 'temporary' if path.suffix == '.tmp' else 'session'
    with counts.lock:
        counts.values[kind + '.read_bytes'] += len(data)
        counts.values[kind + '.file_reads'] += 1
    return data
Path.read_bytes = read_bytes
counts.install()
counts.wrap(conversation_store, "decode_json", "session.decode_json")
counts.wrap(research_workspace, "decode_json", "object.decode_json")
results = {}
counts.mark_start()
for _ in range(8):
    runtime.event({"type": "answer_delta", "content": "探针"})
results["eight_events"] = counts.snapshot()
runtime._resume_graph = {"question": state.original_question, "errors": [], "timings_ms": {}}
runner = LangGraphAgentRunner(SimpleNamespace(llm_client=None), research_runtime=runtime)
runner._graph = SimpleNamespace(invoke=lambda graph: {"entry_node": graph["entry_node"],
    "thinking_enabled": graph["thinking_enabled"], "reasoning_effort": graph["reasoning_effort"]})
counts.mark_start()
results["invoke_result"] = runner._invoke("probe", None, thinking_enabled=False,
    reasoning_effort=None, streaming=False, progress_callback=None)
results["invoke_setup"] = counts.snapshot()
results["guard_denied"] = dict(guard.counts)
results["source_sha256"] = {
    "probe.py": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    "counts.py": hashlib.sha256((repo / "plan/archive/remediation-p1/counts.py").read_bytes()).hexdigest(),
}
for name in ["aika/research_runtime.py", "aika/langgraph_runner.py", "aika/conversation_store.py"]:
    results["source_sha256"][name] = hashlib.sha256((args.root / args.variant / name).read_bytes()).hexdigest()
(directory / "probe-source.py").write_bytes(Path(__file__).read_bytes())
results["boundary"] = "synthetic event and real _invoke setup; graph replaced, no research/model execution"
(directory / "counts.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({key: value["observed_through_dump"] for key, value in results.items() if key in {"eight_events", "invoke_setup"}}, ensure_ascii=False))
