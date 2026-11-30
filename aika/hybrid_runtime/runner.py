"""Six explicit routes with lazy ports, bounded work and public-only inputs."""
from dataclasses import asdict, dataclass
import datetime
import math
import time
import uuid

from aika.hybrid_eval.exports import validate_public_task
from . import RUNTIME_VERSION, runtime_code_sha256
from .corpus import digest

VARIANTS = {'HR_B':('B',), 'HR_V':('V',), 'HR_BV':('B','V'),
            'HR_BVH':('B','V','H'), 'HR_BVG':('B','V','G'), 'HR_FULL':('B','V','H','G')}
VARIANT_MAX_CALLS = {'HR_B':1, 'HR_V':1, 'HR_BV':2, 'HR_BVH':4, 'HR_BVG':3, 'HR_FULL':5}


@dataclass(frozen=True)
class Budget:
    final_k: int = 3
    candidate_depth: int = 20
    context_bytes: int = 12000
    query_bytes: int = 4096
    wall_seconds: float = 120
    max_calls: int = 5  # FULL = B + V(original) + H + V(hypothetical) + G
    rrf_constant: int = 60

    def validate(self):
        for key in ('final_k','candidate_depth','context_bytes','query_bytes','max_calls','rrf_constant'):
            if type(getattr(self,key)) is not int or getattr(self,key) <= 0:
                raise ValueError('invalid positive integer budget: '+key)
        if self.final_k > self.candidate_depth or not math.isfinite(self.wall_seconds) or self.wall_seconds <= 0:
            raise ValueError('invalid budget configuration')
        if self.context_bytes < 2:
            raise ValueError('context budget cannot fit even an empty serialized list')


def ranked(rows, limit):
    if not isinstance(rows,list):
        raise ValueError('backend must return ranked candidate list')
    seen, out = set(), []
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('chunk_id'),str) or not row['chunk_id']:
            raise ValueError('invalid candidate identity')
        if not isinstance(row.get('score'),(int,float)) or not math.isfinite(row['score']):
            raise ValueError('invalid backend score')
        if row['chunk_id'] not in seen:
            seen.add(row['chunk_id'])
            out.append(row)
    return out[:limit]


def rrf(channels, constant=60):
    scores, contributors = {}, {}
    for name, rows in channels.items():
        for position,row in enumerate(rows,1):
            cid = row['chunk_id']
            scores[cid] = scores.get(cid,0)+1/(constant+position)
            contributors.setdefault(cid,[]).append({'channel':name,'rank':position})
    return [{'chunk_id':cid,'score':score,'contributors':contributors[cid]}
            for cid,score in sorted(scores.items(),key=lambda x:(-x[1],x[0]))]


def run(task, variant, factories, store, budget=None):
    """Factories only instantiated for enabled channels. No persistent query cache."""
    validate_public_task(task)
    if variant not in VARIANTS:
        raise ValueError('unknown variant')
    budget = budget or Budget()
    budget.validate()
    if len(task['question'].encode()) > budget.query_bytes:
        raise ValueError('query exceeds byte limit')
    enabled = VARIANTS[variant]
    effective_max_calls = min(budget.max_calls, VARIANT_MAX_CALLS[variant])
    start = time.monotonic()
    trace = {'runtime_version':RUNTIME_VERSION,'runtime_code_sha256':runtime_code_sha256(),
             'variant_max_calls':VARIANT_MAX_CALLS[variant],'effective_max_calls':effective_max_calls,
             'run_id':str(uuid.uuid4()),'request_id':task['request_id'],
             'started_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'question':task['question'],'variant':variant,'enabled':list(enabled),'budget':asdict(budget),
             'status':'running','calls':[],'channel_candidates':{},'evidence':[],
             'context_bytes':0,'skipped':[],'deadline_type':'soft wall check; HTTP separately bounded',
             'cache_policy':'no persistent query/result/HyDE cache', 'retry_count':0,
             'context_budget_unit':'UTF-8 serialized source records, not generator tokens'}
    ports = {}

    def check_time():
        if time.monotonic()-start > budget.wall_seconds:
            raise TimeoutError('soft wall budget exceeded')

    def call(channel, query):
        check_time()
        if channel not in enabled or len(trace['calls']) >= effective_max_calls:
            raise ValueError('forbidden channel or exhausted call budget')
        record = {'channel':channel,'query':query,'query_sha256':digest(query),'status':'reserved'}
        trace['calls'].append(record)  # Reserve before any service/factory access.
        before = time.monotonic()
        try:
            if channel not in ports:
                ports[channel] = factories[channel]()
            record['provider'] = getattr(ports[channel],'identity',{'class':type(ports[channel]).__name__})
            result = ports[channel].generate(query) if channel=='H' else ports[channel].search(query,budget.candidate_depth)
            record['usage'] = getattr(ports[channel],'last_usage',None)
            record['status'] = 'completed'
            if channel == 'H':
                if not isinstance(result,dict) or not isinstance(result.get('text'),str) or not result['text'].strip():
                    raise ValueError('empty HyDE response')
                if len(result['text'].encode()) > budget.query_bytes:
                    raise ValueError('HyDE exceeds query byte budget')
                record['model_metadata'] = {k:v for k,v in result.items() if k!='text'}
                if result.get('usage') is not None:
                    record['usage'] = result['usage']
            else:
                record['raw_candidate_count'] = len(result)
                result = ranked(result,budget.candidate_depth)
                record['candidates'] = result
            check_time()
            return result
        except Exception as exc:
            record['status'] = 'failed'
            record['error_type'] = type(exc).__name__
            port = ports.get(channel)
            metadata = getattr(port,'last_metadata',None) if port is not None else None
            if metadata is not None:
                record['model_metadata'] = metadata
                if isinstance(metadata,dict) and metadata.get('usage') is not None:
                    record['usage'] = metadata['usage']
            raise
        finally:
            record['elapsed_seconds'] = time.monotonic()-before

    try:
        channels = {}
        if 'B' in enabled:
            channels['B'] = call('B',task['question'])
        if 'V' in enabled:
            original = call('V',task['question'])
            vectors = {'original':original}
            if 'H' in enabled:
                hypothesis = call('H',task['question'])
                vectors['hypothetical'] = call('V',hypothesis['text'])
                trace['hypothetical_passage'] = {'text':hypothesis['text'],
                    'role':'query expansion only; never source evidence or a verified answer'}
            channels['V'] = rrf(vectors,budget.rrf_constant)[:budget.candidate_depth]
            trace['vector_fusion'] = {'inputs':vectors,'output':channels['V']}
        if 'G' in enabled:
            channels['G'] = call('G',task['question'])
        trace['channel_candidates'] = channels
        fusion = rrf(channels,budget.rrf_constant)
        trace['fusion'] = fusion
        import json
        # Budget the exact serialized evidence list, including attribution metadata.
        trace['context_bytes'] = len('[]'.encode())
        for row in fusion:
            check_time()
            source = store.get(row['chunk_id'])
            if source['chunk_id'] != row['chunk_id'] or digest(source['text']) != source['text_sha256']:
                raise ValueError('source attribution mismatch')
            selected = trace['evidence'] + [source]
            size = len(json.dumps(selected,ensure_ascii=False,separators=(',',':')).encode())
            if size > budget.context_bytes:
                trace['skipped'].append({'chunk_id':row['chunk_id'],'reason':'whole_page_over_context_budget','prospective_bytes':size})
                continue
            trace['evidence'] = selected
            trace['context_bytes'] = size
            if len(selected) >= budget.final_k:
                break
        trace['status'] = 'ok' if trace['evidence'] else 'empty'
    except Exception as exc:
        trace['status'] = 'timeout' if isinstance(exc,TimeoutError) else 'failed'
        trace['error_type'] = type(exc).__name__
        trace['evidence'] = []
        trace['context_bytes'] = 0
    trace['elapsed_seconds'] = time.monotonic()-start
    trace['total_calls'] = len(trace['calls'])
    return trace
