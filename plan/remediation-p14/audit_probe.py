"""Synthetic contract-cost observation; never rewrites historical research.

This is not an end-to-end speed comparison: audit and publication correctness
change semantics. Report their own metrics, bytes, calls and outcome separately.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch


def main(root):
    sys.dont_write_bytecode=True
    repo=Path(__file__).resolve().parents[2]
    sys.path.insert(0,str(repo))
    for key in list(os.environ):
        if any(t in key.upper() for t in ['API_KEY','DATABASE_URL','EMBEDDING','LLM_','PROXY']):os.environ.pop(key,None)
    os.environ.update(QA_MODE='demo',QA_DISABLE_POSTGRES='true',AIKA_STREAM_COALESCE_ENABLED='false')
    from tests.p0_harness import offline_scope
    from tests.support.resume import setup
    from aika.agents.roles import role_context
    from aika.llm_client import OpenAICompatibleClient
    from aika.embedding_client import OpenAICompatibleEmbeddingClient
    def forbidden(*args,**kwargs):raise AssertionError('real provider constructor forbidden')
    output=root/'audit-probe'
    output.mkdir()
    rows=[]
    with patch.object(OpenAICompatibleClient,'__init__',forbidden),patch.object(OpenAICompatibleEmbeddingClient,'__init__',forbidden):
        for repeat in [1,2,3]:
            for legacy in ([True,False] if repeat!=2 else [False,True]):
                case=output/f"{repeat}-{'legacy' if legacy else 'current'}"
                case.mkdir()
                with offline_scope(case):
                    start=time.perf_counter_ns()
                    store,cid,engine,runtime=setup(case/'conversations',legacy_audit=legacy)
                    assert engine.retrieval_store is None
                    try:
                        with role_context(runtime.event,'chief',fallback_tools=False):
                            result=engine.answer_question(runtime.state().original_question,thinking_enabled=False,research_runtime=runtime)
                        state=runtime.state()
                        store.workspace.verify(state)
                        elapsed=(time.perf_counter_ns()-start)/1e9
                        row=dict(repeat=repeat,contract='synthetic_legacy' if legacy else 'current_audited',
                            elapsed_s=elapsed,status=state.status,outcome=state.outcome,
                            fake_model_calls=dict(engine.llm_client.counts),fake_retrieval_calls=engine.rag_index.count,
                            audit_metrics=runtime.audits.metrics,
                            workspace_objects=len(state.manifest),
                            workspace_bytes=sum(p.stat().st_size for p in (case/'conversations').rglob('objects/*.json')),
                            answer_sha256=hashlib.sha256(result['answer'].encode()).hexdigest(),
                            scope='synthetic single-company current implementation, fake services, correctness cost not speedup')
                        rows.append(row)
                        (output/'rows.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n')
                    finally:engine.close()
    print(json.dumps(dict(rounds=len(rows),current_metrics=[len(r['audit_metrics']) for r in rows],paid_calls=0)))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    main(parser.parse_args().root)
