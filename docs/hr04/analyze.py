"""Score HR04 traces against existing judgments; new pages stay unjudged."""
import csv
import datetime
import hashlib
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from aika.hybrid_eval.scoring import aggregate, score_retrieval


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    if path.exists():
        raise ValueError('refuse to overwrite analysis; use a new version')
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n')


def jsonl(path, rows):
    if path.exists():
        raise ValueError('refuse to overwrite existing output')
    path.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows))


def percentile(values, q):
    values = sorted(values)
    p = (len(values)-1)*q
    lo = int(p)
    return values[lo] + (values[min(lo+1, len(values)-1)]-values[lo])*(p-lo)


def main():
    out = ROOT/'docs/hr04/run-v1'
    manifest = read(out/'manifest.json')
    traces = [read(out/'traces'/(job['job_id']+'.json')) for job in manifest['schedule']]
    cases = {c['case_id']: c for c in map(json.loads,
        (ROOT/'docs/hr03/bound-v2/cases.private.jsonl').read_text().splitlines())}
    mapping = read(ROOT/'docs/hr02/prepared-v2/tasks.private-map.json')
    scored, candidate_scored, k3_scored, resources = [], [], [], []
    for trace in traces:
        job = trace['job']
        case_id = mapping[job['request_id']]['case_id']
        status = 'invalid_config' if trace['status'] == 'skipped' else trace['status']
        status = 'ok' if status == 'empty' else status
        row = score_retrieval(cases[case_id], [p['chunk_id'] for p in trace['evidence']],
                              k=manifest['config']['final_k'], run_status=status)
        row.update(variant=job['variant'], job_id=job['job_id'], batch=job['batch'])
        scored.append(row)
        candidate = score_retrieval(cases[case_id], [p['chunk_id'] for p in trace.get('fusion', [])],
                                    k=20, run_status=status)
        candidate.update(variant=job['variant'], job_id=job['job_id'])
        candidate_scored.append(candidate)
        k3 = score_retrieval(cases[case_id], [p['chunk_id'] for p in trace['evidence']], k=3, run_status=status)
        k3.update(variant=job['variant'], job_id=job['job_id'],
                  note='offline prefix of final evidence; same 32000-byte budget/candidates, no new retrieval or latency measurement')
        k3_scored.append(k3)
        resources.append({'case_id': case_id, 'variant': job['variant'], 'batch': job['batch'],
            'status': trace['status'], 'retrieval_seconds': trace['elapsed_seconds'],
            'context_bytes': trace['context_bytes'], 'context_tokens_offline': trace.get('context_tokens_offline'),
            'returned_pages': len(trace['evidence']), 'skipped_whole_pages': len(trace.get('skipped', [])),
            'backend_calls': trace['total_calls'],
            'initialization_seconds': sum(e['elapsed_seconds'] for e in trace.get('provider_initializations', [])),
            'H_truncated': any(c.get('model_metadata', {}).get('finish_reason') == 'length' for c in trace['calls'] if c['channel'] == 'H'),
            'G_capped': any(c.get('usage', {}).get('cap_reached') for c in trace['calls'] if c['channel'] == 'G')})
    summaries = {}
    for variant in sorted({s['variant'] for s in scored}):
        rows = [s for s in scored if s['variant'] == variant]
        stats = [r for r in resources if r['variant'] == variant]
        seconds = [r['retrieval_seconds'] for r in stats if r['status'] in {'ok', 'empty'}]
        summaries[variant] = {'quality': aggregate(rows),
            'by_category': {category: aggregate([r for r in rows if r['category'] == category])
                            for category in sorted({r['category'] for r in rows})},
            'candidate_quality_at20': aggregate([s for s in candidate_scored if s['variant'] == variant]),
            'derived_quality_at3': aggregate([s for s in k3_scored if s['variant'] == variant]), 'resources': {
            'median_retrieval_seconds': statistics.median(seconds) if seconds else None,
            'p95_retrieval_seconds': percentile(seconds, .95) if seconds else None,
            'latency_samples': len(seconds), 'p95_method': 'linear interpolation; exploratory small sample',
            'mean_context_bytes': statistics.mean(r['context_bytes'] for r in stats),
            'mean_context_tokens_offline': statistics.mean(r['context_tokens_offline'] or 0 for r in stats),
            'H_truncations': sum(r['H_truncated'] for r in stats), 'G_caps': sum(r['G_capped'] for r in stats)}}
    comparisons = []
    for treatment, control in [('HR_BV', 'HR_B'), ('HR_BV', 'HR_V'),
            ('HR_FULL', 'HR_BVH'), ('HR_FULL', 'HR_BVG'), ('HR_BVH', 'HR_BV'), ('HR_BVG', 'HR_BV')]:
        a = {r['case_id']: r for r in scored if r['variant'] == treatment}
        b = {r['case_id']: r for r in scored if r['variant'] == control}
        shared = sorted(a.keys() & b.keys())
        differences = []
        for cid in shared:
            metrics = {}
            for key in a[cid]['metrics']:
                x, y = a[cid]['metrics'][key], b[cid]['metrics'][key]
                if x['lower'] is not None and y['lower'] is not None:
                    metrics[key] = {'lower': x['lower']-y['upper'], 'upper': x['upper']-y['lower'],
                                    'confirmed_anchor_lower_bound_difference': x['lower']-y['lower'],
                                    'status': 'provisional' if 'provisional' in (x['status'], y['status']) else 'scored'}
            ra = next(r for r in resources if r['case_id'] == cid and r['variant'] == treatment)
            rb = next(r for r in resources if r['case_id'] == cid and r['variant'] == control)
            differences.append({'case_id': cid, 'metrics': metrics,
                'retrieval_seconds_difference': ra['retrieval_seconds']-rb['retrieval_seconds'],
                'context_bytes_difference': ra['context_bytes']-rb['context_bytes'],
                'cross_batch': a[cid]['batch'] != b[cid]['batch']})
        comparisons.append({'treatment': treatment, 'control': control, 'shared_cases': shared,
            'treatment_on_shared_cases': aggregate([a[c] for c in shared]),
            'control_on_shared_cases': aggregate([b[c] for c in shared]), 'paired': differences})

    # Anonymous final-K and deeper candidate pool for human review. No new labels
    # are invented, and this scoring-side output is never a retrieval input.
    pool = {}
    private = {}
    selected_keys = set()
    for trace in traces:
        job = trace['job']
        cid = mapping[job['request_id']]['case_id']
        selected = {p['chunk_id']: p for p in trace['evidence']}
        candidates = {r['chunk_id'] for rows in trace.get('channel_candidates', {}).values() for r in rows}
        for chunk in candidates | selected.keys():
            if chunk in cases[cid]['judgments']:
                continue
            key = hashlib.sha256((job['request_id']+'\0'+chunk).encode()).hexdigest()[:24]
            if key not in private:
                private[key] = {'case_id': cid, 'chunk_id': chunk, 'selected_by': [], 'candidate_by': []}
            private[key]['candidate_by'].append(job['variant'])
            if chunk in selected:
                selected_keys.add(key)
                private[key]['selected_by'].append(job['variant'])
                pool[key] = {'review_id': key, 'question': trace['question'],
                    'source': selected[chunk], 'grade': None, 'anchor_ids': None,
                    'contradiction': None, 'reviewer': None, 'reviewed_at': None}
    import sqlite3
    corpus = ROOT/'docs/hr03/runtime/corpus-v3.sqlite'
    with sqlite3.connect(corpus.as_uri()+'?mode=ro', uri=True) as db:
        for key, item in private.items():
            if key not in pool:
                source = json.loads(db.execute('SELECT body FROM pages WHERE chunk_id=?', (item['chunk_id'],)).fetchone()[0])
                task = next(t for t in traces if mapping[t['job']['request_id']]['case_id'] == item['case_id'])
                pool[key] = {'review_id': key, 'question': task['question'], 'source': source,
                             'grade': None, 'anchor_ids': None, 'contradiction': None, 'reviewer': None, 'reviewed_at': None}
    priority = sorted(pool, key=lambda key: (key not in selected_keys, key))
    jsonl(out/'review-queue.public.jsonl', [pool[k] for k in priority])
    write(out/'review-map.private.json', private)
    ledger_path = out/'calls.jsonl'
    calls = [json.loads(s) for s in ledger_path.read_text().splitlines()] if ledger_path.exists() else []
    attempts = [c for c in calls if c['event'] == 'reserved']
    finished = [c for c in calls if c['event'] == 'finished']
    costs = {'chat_attempts': len(attempts), 'finished_attempts': len(finished),
        'usage_prompt_tokens': sum(c.get('usage', {}).get('prompt_tokens', 0) for c in finished if c.get('usage')),
        'usage_completion_tokens': sum(c.get('usage', {}).get('completion_tokens', 0) for c in finished if c.get('usage')),
        'estimated_peak_uncached_usd': sum(c.get('estimated_usd', 0) for c in finished),
        'conservative_reserved_usd': sum(c['reserved_usd'] for c in attempts),
        'actual_billed_usd': None, 'usage_missing_attempts': len(attempts)-sum(bool(c.get('usage')) for c in finished),
        'stage_cap_usd': 1.0, 'report_threshold_usd': .1}
    summary = {'created_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'scope': '10 dev questions/4 fact groups; H/G subset 4; existing HR01 anchors only; all quality remains provisional',
        'variants': summaries, 'cost': costs, 'scheduled_tasks': len(traces),
        'status_counts': {s: sum(t['status'] == s for t in traces) for s in sorted({t['status'] for t in traces})},
        'review_queue': {'final_k_unknown_query_page_pairs': len(selected_keys), 'all_candidate_unknown_query_page_pairs': len(pool),
                         'human_new_reviews': 0},
        'formal_test': False, 'answer_generation': False}
    jsonl(out/'scores.jsonl', scored)
    jsonl(out/'candidate-scores.jsonl', candidate_scored)
    jsonl(out/'derived-k3-scores.jsonl', k3_scored)
    jsonl(out/'resources.jsonl', resources)
    write(out/'summary.json', summary)
    write(out/'comparisons.json', comparisons)
    with (out/'resources.csv').open('w') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(resources[0]))
        writer.writeheader(); writer.writerows(resources)
    lines = ['# HR-04 首批开发探索结果', '',
        '十题/四事实组，仅开发；H/G 方案四题。质量基于既有来源锚点，新增候选尚无人审，以下为上下界，不是最终效果。', '',
        '| 方案 | 题数 | 完整可答题召回范围 | 部分可答部分召回范围 | Direct Precision@6 范围 | 未标注槽位 | 平均bytes | 平均离线token | 检索中位秒 | P95秒 |',
        '| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |']
    def percent_interval(metric):
        return 'N/A' if metric['lower'] is None else f"{metric['lower']:.1%}–{metric['upper']:.1%}"
    for variant, item in summaries.items():
        q, r = item['quality'], item['resources']; m = q['metrics']
        median = f"{r['median_retrieval_seconds']:.3f}" if r['median_retrieval_seconds'] is not None else 'N/A'
        p95 = f"{r['p95_retrieval_seconds']:.3f}" if r['p95_retrieval_seconds'] is not None else 'N/A'
        lines.append(f"| {variant} | {q['cases']} | {percent_interval(m['evidence_recall'])} | {percent_interval(m['answerable_part_evidence_recall'])} | {percent_interval(m['direct_precision'])} | {m['unjudged_rate']['lower']:.1%} | {r['mean_context_bytes']:.0f} | {r['mean_context_tokens_offline']:.0f} | {median} | {p95} |")
    lines += ['', f"实际终态：{summary['status_counts']}。chat 尝试 {costs['chat_attempts']} 次；prompt {costs['usage_prompt_tokens']} / completion {costs['usage_completion_tokens']} tokens；峰时未缓存保守估算 ${costs['estimated_peak_uncached_usd']:.8f}；预留 ${costs['conservative_reserved_usd']:.8f}；实际账单 unknown。", '',
        f"待人工判定：最终K内 {len(selected_keys)} 个问题×页组合；全候选池 {len(pool)} 个。队列前部优先最终K，匿名文件不含方案，私有映射单独保存。人审新增0，不将Agent运行或来源字符串匹配冒充新的人审。", '',
        '比较只用同题交集，逐题差值和保守差值区间见 comparisons.json。十题基线均值不能与四题H/G均值直接相减。包含模型/索引第一次加载；静态资源随后复用，无查询/H缓存，初始化另记。跨批延迟差值有批次/顺序混杂，P95仅小样本探索，不是生产SLO。', '',
        'token为官方V4 tokenizer对实际证据紧凑JSON的离线计数，不是发送过的生成prompt或实付账单token；本阶段没有生成答案。费用按固定峰价估算，实际可能因时段/缓存不同而变化。', '',
        '当前不足以认定混合检索收益、非劣或业务阈值已满足。先复核最终K内未知项，再确定主K/预算/δ/ε；HR-05未启动。', '']
    (out/'report.md').write_text('\n'.join(lines))
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
