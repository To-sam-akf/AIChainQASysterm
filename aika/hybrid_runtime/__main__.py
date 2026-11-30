"""Explicit HR03 preflight; no automatic 10x6 experiment or answer scoring."""
import argparse
import json
from pathlib import Path

from . import RUNTIME_VERSION, runtime_code_sha256
from .corpus import BM25,PageStore,SourceGraph,digest
from .runner import Budget,VARIANTS,run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--task-file',required=True)
    parser.add_argument('--request-id',required=True)
    parser.add_argument('--variant',required=True,choices=sorted(VARIANTS))
    parser.add_argument('--output',required=True)
    parser.add_argument('--runtime',default='docs/hr03/runtime')
    parser.add_argument('--context-bytes',type=int,default=12000)
    parser.add_argument('--final-k',type=int,default=3)
    parser.add_argument('--candidate-depth',type=int,default=20)
    parser.add_argument('--query-bytes',type=int,default=4096)
    parser.add_argument('--wall-seconds',type=float,default=120)
    parser.add_argument('--max-calls',type=int,default=5)
    parser.add_argument('--rrf-constant',type=int,default=60)
    args = parser.parse_args()
    output, runtime = Path(args.output),Path(args.runtime)
    if output.exists():
        parser.error('refuse to overwrite preflight trace')
    tasks = [json.loads(line) for line in Path(args.task_file).read_text().splitlines() if line.strip()]
    from aika.hybrid_eval.exports import validate_public_task
    from aika.hybrid_eval.schema import ContractError
    for task in tasks:
        try:
            validate_public_task(task)
        except ContractError as exc:
            parser.error('public task rejected: '+str(exc))
    matches = [t for t in tasks if t['request_id']==args.request_id]
    if len(matches)!=1:
        parser.error('request ID must identify exactly one public task')
    budget = Budget(final_k=args.final_k,candidate_depth=args.candidate_depth,
                    context_bytes=args.context_bytes,query_bytes=args.query_bytes,
                    wall_seconds=args.wall_seconds,max_calls=args.max_calls,
                    rrf_constant=args.rrf_constant)
    try:
        budget.validate()
    except ValueError as exc:
        parser.error('invalid budget: '+str(exc))
    corpus = runtime/'corpus-v3.sqlite'
    vector_manifest = runtime.parent/'vector-manifest-r02.json'
    if not vector_manifest.exists():
        vector_manifest = runtime.parent/'vector-current-manifest.json'
    # Imports and backend construction are lazy; HR_B never imports FastEmbed or reads V/H/G files.
    def vector():
        from .providers import VectorSearch
        return VectorSearch(runtime/'vectors.npz',vector_manifest,corpus,runtime/'model-cache')
    def hyde():
        from .providers import HyDE
        return HyDE(runtime/'hyde-ledger-r02.jsonl')
    factories = {'B':lambda:BM25(corpus),'V':vector,'H':hyde,'G':lambda:SourceGraph(runtime/'corpus-v3.graph.sqlite')}
    trace = run(matches[0],args.variant,factories,PageStore(corpus),budget)
    trace['provenance'] = {'corpus_sha256':digest(corpus.read_bytes()),'task_file_sha256':digest(Path(args.task_file).read_bytes()),
                           'runtime_version':RUNTIME_VERSION,'runtime_code_sha256':runtime_code_sha256(),
                           'preflight_protocol':'hr03_r02','vector_manifest':str(vector_manifest),
                           'role':'few-query real preflight only; no accuracy or scheme-benefit comparison'}
    output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps(trace,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'status':trace['status'],'variant':args.variant,'calls':trace['total_calls'],
                      'effective_max_calls':trace['effective_max_calls'],'evidence_count':len(trace['evidence']),
                      'context_bytes':trace['context_bytes'],'runtime_version':RUNTIME_VERSION,
                      'runtime_code_sha256':trace['runtime_code_sha256'],'trace':str(output)}))
    raise SystemExit(0 if trace['status'] in ('ok','empty') else 2)


if __name__ == '__main__':
    main()
