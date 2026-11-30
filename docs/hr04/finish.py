"""Finish the fixed ten-query/six-strategy development comparison.

Retrieval and grading are separate functions; grading inputs never reach retrieval.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import random
import sqlite3
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from aika.hybrid_runtime import runtime_code_sha256
from aika.hybrid_runtime.corpus import BM25, PageStore, SourceGraph
from aika.hybrid_runtime.development import DeepSeekSettings, DevelopmentHyDE, StageBudget, now
from aika.hybrid_runtime.runner import Budget, VARIANTS, run
from aika.hybrid_eval.exports import validate_public_task

OUT = ROOT/'docs/hr04/final'


def read(path):
    return json.loads(Path(path).read_text())


def write(path, obj):
    with Path(path).open('x') as stream:
        stream.write(json.dumps(obj, ensure_ascii=False, indent=2)+'\n')


class ReportNeeded(Exception):
    pass


class CompletionBudget(StageBudget):
    """One cumulative ledger including the earlier batch; settle known usage."""
    def reserve(self, job_id, prompt_bytes, max_tokens):
        is_judge = job_id.startswith('judge-')
        if not 0 < prompt_bytes <= (150000 if is_judge else 4096):
            raise ValueError('input exceeds fixed completion bounds')
        if max_tokens != (4096 if is_judge else 512):
            raise ValueError('unexpected output token limit')
        with self.path.open('a+') as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            stream.seek(0)
            rows = [json.loads(s) for s in stream if s.strip()]
            attempts = [r for r in rows if r['event'] == 'reserved']
            finished = {r['job_id']: r for r in rows if r['event'] == 'finished'}
            if any(r['job_id'] == job_id for r in attempts) or len(attempts) >= 30:
                raise ValueError('duplicate attempt or thirty-request stage limit')
            held = sum(finished[r['job_id']]['estimated_usd']
                if finished.get(r['job_id'], {}).get('status') == 'completed'
                and finished[r['job_id']].get('estimated_usd') is not None
                else r['reserved_usd'] for r in attempts)
            amount = self.cost(prompt_bytes+1024, max_tokens)
            if held+amount > 1.0:
                raise ValueError('cumulative one-dollar cap would be exceeded')
            if held+amount >= .1 and not (OUT/'threshold-reported.json').exists():
                # Persist only public amounts, never connection settings.
                if not (OUT/'threshold-pause.json').exists():
                    write(OUT/'threshold-pause.json', {'held_usd': held,
                        'next_reservation_usd': amount, 'projected_usd': held+amount,
                        'job_id': job_id, 'at_utc': now()})
                raise ReportNeeded('report before cumulative estimate/reservation reaches $0.10')
            row = {'event': 'reserved', 'job_id': job_id, 'reservation': len(attempts)+1,
                'at_utc': now(), 'prompt_bytes': prompt_bytes, 'max_tokens': max_tokens,
                'input_token_bound': prompt_bytes+1024, 'reserved_usd': amount}
            self._append(stream, row)
        return row


def supplement(budget, settings):
    assets = ROOT/'docs/hr03/runtime'
    tasks = [json.loads(s) for s in (ROOT/'docs/hr02/prepared-v2/tasks.public.jsonl').read_text().splitlines()]
    for task in tasks:
        validate_public_task(task)
    old = [read(p) for p in (ROOT/'docs/hr04/run-v1/traces').glob('*.json')]
    present = {(t['request_id'], t['variant']) for t in old}
    jobs = [(t, variant) for t in tasks for variant in VARIANTS if (t['request_id'], variant) not in present]
    random.Random(20261130).shuffle(jobs)
    if len(jobs) != 18:
        raise ValueError('expected exactly eighteen missing development tasks')
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(ROOT/'docs/hr04/runtime/deepseek-v4-tokenizer.json'))
    tokenizer.no_padding(); tokenizer.no_truncation()
    ports = {}
    initializations = []
    def port(channel):
        if channel not in ports:
            start = time.monotonic()
            if channel == 'B':
                ports[channel] = BM25(assets/'corpus-v3.sqlite')
            elif channel == 'V':
                from aika.hybrid_runtime.providers import VectorSearch
                ports[channel] = VectorSearch(assets/'vectors.npz', ROOT/'docs/hr03/vector-manifest-r02.json',
                    assets/'corpus-v3.sqlite', assets/'model-cache')
            elif channel == 'G':
                ports[channel] = SourceGraph(assets/'corpus-v3.graph.sqlite', max_expansions=2000)
            else:
                ports[channel] = DevelopmentHyDE(settings, budget)
            initializations.append({'channel': channel, 'elapsed_seconds': time.monotonic()-start})
        return ports[channel]
    store = PageStore(assets/'corpus-v3.sqlite')
    for index, (task, variant) in enumerate(jobs):
        job_id = 'supplement-'+task['request_id']+'-'+variant
        path = OUT/'traces'/(job_id+'.json')
        if path.exists():
            if read(path)['status'] != 'ok':
                raise ValueError('prior failed task retained; no automatic retry')
            continue
        def h():
            instance = port('H'); instance.job_id = job_id
            return instance
        factories = {ch: (lambda ch=ch: port(ch)) for ch in ('B', 'V', 'G')}
        factories['H'] = h
        start_init = len(initializations)
        trace = run(task, variant, factories, store, Budget(final_k=6, context_bytes=32000))
        trace['job'] = {'job_id': job_id, 'request_id': task['request_id'], 'variant': variant, 'batch': 'supplement'}
        trace['provider_initializations'] = initializations[start_init:]
        trace['context_tokens_offline'] = len(tokenizer.encode(
            json.dumps(trace['evidence'], ensure_ascii=False, separators=(',', ':')), add_special_tokens=False).ids)
        trace['provenance'] = {'runtime_code_sha256': runtime_code_sha256(),
            'source_manifest': 'docs/hr04/run-v1/manifest.json', 'role': 'completion of same fixed ten-query development matrix'}
        write(path, trace)
        print(json.dumps({'supplement': index+1, 'total': 18, 'variant': variant, 'status': trace['status']}), flush=True)
        if trace['status'] != 'ok':
            raise ValueError('backend failure; stopping with original trace retained')
    for instance in list(ports.values())+[store]:
        if hasattr(instance, 'db'):
            instance.db.close()


def grade(budget, settings):
    cases = [json.loads(s) for s in (ROOT/'docs/hr03/bound-v2/cases.private.jsonl').read_text().splitlines()]
    mapping = read(ROOT/'docs/hr02/prepared-v2/tasks.private-map.json')
    traces = [read(p) for folder in [ROOT/'docs/hr04/run-v1/traces', OUT/'traces'] for p in folder.glob('*.json')]
    if len(traces) != 60 or len({(t['request_id'], t['variant']) for t in traces}) != 60:
        raise ValueError('incomplete six-strategy matrix')
    system = '''你是检索相关性评审。只依据提供的真实原文页，对问题的证据需求判0/1/2；不回答问题、不评价方案、不可自行补事实。
0=不支持/无关（含主体/时期错误）；1=仅背景相关；2=直接支持至少一个给定证据锚点的全部事实。
锚点可能包含多个并列事实：必须全部成立才算该锚点匹配，不能用仅有CCL的材料支持同时列CCL与PCB的复合锚点。数值必须指标、时期、单位一致；原文未明示的单位不补定；关系共现不当作交易或因果。明确冲突另记。
逐页独立判断，不因为同公司或同报告自动给2。不支持任何完整锚点时不得给2。grade2的每个matches项目必须有anchor_id及quotes数组，quotes必须是该页逐字连续原文（每条15到200字，可多条；保留断行），足以支持匹配。不能从别页补足。可以以新原文表述支持相同完整事实，不要求与锚点引文逐字同句。
只输出JSON对象：{"judgments":[{"id":"p01","grade":0,"matches":[],"contradiction":false,"reason":"最多30字"}]}。每个输入页必须恰有一项。grade0/1的matches为空。'''
    with sqlite3.connect((ROOT/'docs/hr03/runtime/corpus-v3.sqlite').as_uri()+'?mode=ro', uri=True) as db:
        for index, case in enumerate(cases):
            target = OUT/'judgments'/(case['case_id']+'.json')
            if target.exists():
                continue
            page_ids = {p['chunk_id'] for t in traces if mapping[t['request_id']]['case_id'] == case['case_id'] for p in t['evidence']}
            page_ids.update(case['judgments'])  # Existing positives are hidden calibration examples.
            page_ids = sorted(page_ids, key=lambda x: hashlib.sha256((case['case_id']+x).encode()).hexdigest())
            pages = []
            private = {}
            for i, chunk_id in enumerate(page_ids):
                page = json.loads(db.execute('SELECT body FROM pages WHERE chunk_id=?', (chunk_id,)).fetchone()[0])
                ident = 'p'+str(i+1).zfill(2)
                pages.append({'id': ident, 'company': page.get('company'), 'title': page.get('title'),
                              'physical_page': page['physical_page'], 'text': page['text']})
                private[ident] = chunk_id
            payload_input = {'question': case['question'], 'forbidden_inferences': case['forbidden_inferences'],
                'anchors': {key: {'report_id': value['report_id'], 'quote': value['quote']} for key, value in case['anchors'].items()},
                'pages': pages}
            messages = [{'role': 'system', 'content': system},
                        {'role': 'user', 'content': json.dumps(payload_input, ensure_ascii=False, separators=(',', ':'))}]
            prompt_bytes = len(json.dumps(messages, ensure_ascii=False).encode())
            reservation = budget.reserve('judge-'+case['case_id'], prompt_bytes, 4096)
            request = urllib.request.Request(settings.base+'/chat/completions', data=json.dumps({
                'model': settings.model, 'messages': messages, 'thinking': {'type': 'disabled'}, 'temperature': 0,
                'max_tokens': 4096, 'response_format': {'type': 'json_object'}, 'stream': False}).encode(),
                headers={'Content-Type': 'application/json', 'Authorization': 'Bearer '+settings.key})
            start = time.monotonic()
            metadata = {'requested_model': settings.model, 'actual_billed_usd': None}
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    result = json.load(response)
                metadata.update(usage=result.get('usage'), returned_model=result.get('model'),
                    finish_reason=result['choices'][0].get('finish_reason'))
                usage = metadata['usage']
                if not usage or result.get('model') != settings.model or usage['completion_tokens'] > 4096 or usage['prompt_tokens'] > reservation['input_token_bound']:
                    raise ValueError('invalid judge identity or usage')
                metadata.update(status='completed', estimated_usd=budget.cost(usage['prompt_tokens'], usage['completion_tokens']))
                content = result['choices'][0]['message']['content']
                # Keep raw output even if JSON or quote validation subsequently fails.
                write(target, {'case_id': case['case_id'], 'judgment_basis': 'model_assisted_unconfirmed',
                    'input_sha256': hashlib.sha256(json.dumps(payload_input, ensure_ascii=False).encode()).hexdigest(),
                    'private_page_map': private, 'raw_content': content, 'metadata': metadata})
            except Exception as exc:
                metadata.update(status='failed', error_type=type(exc).__name__, http_status=getattr(exc, 'code', None))
                raise RuntimeError('judge attempt failed; no retry') from None
            finally:
                metadata['elapsed_seconds'] = time.monotonic()-start
                budget.finish(reservation, metadata)
            print(json.dumps({'graded_cases': index+1, 'pages': len(pages),
                              'completion_tokens': usage['completion_tokens']}), flush=True)


def main():
    OUT.mkdir(exist_ok=True)
    (OUT/'traces').mkdir(exist_ok=True)
    (OUT/'judgments').mkdir(exist_ok=True)
    ledger = OUT/'stage-calls.jsonl'
    if not ledger.exists():
        with ledger.open('x') as stream:
            stream.write((ROOT/'docs/hr04/run-v1/calls.jsonl').read_text())
    budget = CompletionBudget(ledger, max_requests=30)
    settings = DeepSeekSettings.from_dotenv(ROOT/'.env')
    supplement(budget, settings)  # Does not load private cases or grading inputs.
    grade(budget, settings)       # Runs only after all retrieval outputs exist.


if __name__ == '__main__':
    try:
        main()
    except ReportNeeded:
        print('PAUSED_FOR_COST_REPORT', flush=True)
        raise SystemExit(75)
