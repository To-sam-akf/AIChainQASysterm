"""Run the explicit HR04 public-task schedule, without importing gold or scoring."""
import argparse
import importlib.metadata
import json
import os
from pathlib import Path
import time

from . import runtime_code_sha256
from .corpus import BM25, PageStore, SourceGraph, digest
from .development import DeepSeekSettings, DevelopmentHyDE, StageBudget, now
from .runner import Budget, VARIANT_MAX_CALLS, VARIANTS, run
from aika.hybrid_eval.exports import validate_public_task


def write(path, obj):
    if path.exists():
        raise ValueError('refuse to overwrite existing development output')
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    root = Path.cwd().resolve()
    config = json.loads(args.config.read_text())
    directory = args.config.resolve().parent
    schedule_path = directory/'schedule.json'
    jobs = json.loads(schedule_path.read_text())['jobs']
    output = root/config['output']
    assets = root/config['runtime_assets']
    if output.exists():
        parser.error('output already exists; do not automatically repeat development attempts')
    if not (output.resolve().is_relative_to(root) and assets.resolve().is_relative_to(root)):
        parser.error('paths must stay in the authorized workspace')
    tasks_path = root/config['public_tasks']
    rows = [json.loads(s) for s in tasks_path.read_text().splitlines() if s.strip()]
    for task in rows:
        validate_public_task(task)
    tasks = {t['request_id']: t for t in rows}
    if len(tasks) != len(rows) or len(jobs) != config['max_tasks']:
        parser.error('invalid explicit task schedule')
    if len({j['job_id'] for j in jobs}) != len(jobs) or any(j['request_id'] not in tasks for j in jobs):
        parser.error('unknown or duplicate scheduled task')
    if sum(VARIANT_MAX_CALLS[j['variant']] for j in jobs) > config['max_backend_calls']:
        parser.error('backend call cap exceeded by schedule')
    remote = sum('H' in VARIANTS[j['variant']] for j in jobs)
    if remote > config['max_remote_chat_requests']:
        parser.error('remote request cap exceeded by schedule')
    embeddings = sum(('V' in VARIANTS[j['variant']]) + ('H' in VARIANTS[j['variant']]) for j in jobs)
    if embeddings > config['max_query_embedding_calls']:
        parser.error('query embedding cap exceeded by schedule')
    budget = Budget(final_k=config['final_k'], candidate_depth=config['candidate_depth'],
        context_bytes=config['context_bytes'], query_bytes=config['query_bytes'],
        wall_seconds=config['wall_seconds'], max_calls=5, rrf_constant=config['rrf_constant'])
    budget.validate()
    settings = DeepSeekSettings.from_dotenv(root/'.env')
    if settings.model != config['model'] or config['thinking'] is not False:
        parser.error('model settings differ from the authorized protocol')
    corpus = assets/'corpus-v3.sqlite'
    corpus_meta = json.loads((root/'docs/hr03/corpus-v3-manifest.json').read_text())
    vector_meta = json.loads((root/config['vector_manifest']).read_text())
    for path, expected in [(corpus, corpus_meta['sqlite_sha256']),
            (assets/'corpus-v3.graph.sqlite', corpus_meta['graph']['index_sha256']),
            (assets/'vectors.npz', vector_meta['index_sha256'])]:
        if digest(path.read_bytes()) != expected:
            parser.error('source/index identity mismatch')
    # Only static tokenizer JSON is loaded. Do not execute downloaded Python code.
    from tokenizers import Tokenizer
    tokenizer_path = directory/'runtime/deepseek-v4-tokenizer.json'
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.no_padding()
    tokenizer.no_truncation()
    output.mkdir(parents=True)
    (output/'traces').mkdir()
    stage = StageBudget(output/'calls.jsonl', cap_usd=config['stage_budget_usd'],
        report_usd=config['report_threshold_usd'], max_requests=config['max_remote_chat_requests'],
        input_price=config['pricing']['input_usd_per_million'],
        output_price=config['pricing']['output_usd_per_million'])
    instances, init_events = {}, []
    def get(channel):
        if channel not in instances:
            start = time.monotonic()
            if channel == 'B':
                port = BM25(corpus)
            elif channel == 'V':
                from .providers import VectorSearch
                port = VectorSearch(assets/'vectors.npz', root/config['vector_manifest'],
                                    corpus, assets/'model-cache')
            elif channel == 'G':
                port = SourceGraph(assets/'corpus-v3.graph.sqlite',
                    max_expansions=config['graph_expansion_cap'], max_hops=config['graph_max_hops'])
            else:
                port = DevelopmentHyDE(settings, stage, max_tokens=config['hyde_max_tokens'],
                                       timeout=config['http_timeout_seconds'])
            instances[channel] = port
            init_events.append({'channel': channel, 'elapsed_seconds': time.monotonic()-start})
        return instances[channel]
    factories = {ch: (lambda ch=ch: get(ch)) for ch in ('B', 'V', 'H', 'G')}
    store = PageStore(corpus)
    manifest = {'started_at_utc': now(), 'config': config, 'schedule': jobs,
        'runtime_code_sha256': runtime_code_sha256(),
        'config_sha256': digest(args.config.read_bytes()), 'schedule_sha256': digest(schedule_path.read_bytes()),
        'public_tasks_sha256': digest(tasks_path.read_bytes()), 'corpus_sha256': corpus_meta['sqlite_sha256'],
        'graph_sha256': corpus_meta['graph']['index_sha256'], 'vectors_sha256': vector_meta['index_sha256'],
        'tokenizer': {'source': 'https://cdn.deepseek.com/api-docs/deepseek_v4_tokenizer.zip',
            'json_sha256': digest(tokenizer_path.read_bytes()), 'method': 'tokenizers.Tokenizer.encode(add_special_tokens=False)',
            'scope': 'offline token count of exact evidence JSON; not actual billed prompt tokens'},
        'environment_mapping': {'key_source': 'LLM_API_KEY from .env; value never logged',
            'base_source': 'LLM_BASE_URL normalized to official origin', 'model_source': 'explicit user-approved config; app alias ignored',
            'dotenv_modified': False},
        'packages': {name: importlib.metadata.version(name) for name in ('fastembed', 'tokenizers', 'numpy', 'onnxruntime')},
        'formal_test': False, 'answer_generation': False, 'scoring_inputs_accessed': False}
    write(output/'manifest.json', manifest)
    stopped = False
    started = time.monotonic()
    for index, job in enumerate(jobs):
        if stopped:
            trace = {'status': 'skipped', 'reason': 'prior backend/configuration failure; no automatic retry',
                     'calls': [], 'total_calls': 0, 'evidence': [], 'context_bytes': 0, 'elapsed_seconds': 0}
        else:
            init_index = len(init_events)
            # Set a job ID without constructing H on a disabled route.
            def h_factory():
                h = get('H')
                h.job_id = job['job_id']
                return h
            active_factories = dict(factories, H=h_factory)
            trace = run(tasks[job['request_id']], job['variant'], active_factories, store, budget)
            trace['provider_initializations'] = init_events[init_index:]
            trace['context_tokens_offline'] = len(tokenizer.encode(
                json.dumps(trace['evidence'], ensure_ascii=False, separators=(',', ':')),
                add_special_tokens=False).ids)
            trace['context_tokenizer_sha256'] = manifest['tokenizer']['json_sha256']
            trace['provenance'] = {k: manifest[k] for k in ('runtime_code_sha256', 'config_sha256',
                                   'public_tasks_sha256', 'corpus_sha256', 'graph_sha256', 'vectors_sha256')}
            stopped = trace['status'] in {'failed', 'timeout'}
        trace['job'] = job
        write(output/'traces'/(job['job_id']+'.json'), trace)
        print(json.dumps({'completed_schedule_slots': index+1, 'total': len(jobs), 'variant': job['variant'],
            'status': trace['status'], 'context_bytes': trace['context_bytes'],
            'evidence_count': len(trace['evidence']), 'seconds': round(trace['elapsed_seconds'], 3)}, ensure_ascii=False), flush=True)
    write(output/'execution.json', {'finished_at_utc': now(), 'wall_seconds': time.monotonic()-started,
        'scheduled_tasks': len(jobs), 'stopped_on_failure': stopped, 'provider_initializations': init_events,
        'actual_billed_usd': None, 'bill_status': 'unknown'})
    for port in list(instances.values()) + [store]:
        if hasattr(port, 'db'):
            port.db.close()
    return 2 if stopped else 0


if __name__ == '__main__':
    raise SystemExit(main())
