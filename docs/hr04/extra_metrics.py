"""Extend the completed benchmark from existing labels and traces, offline."""
import csv
import json
import math
from pathlib import Path
import statistics

OUT = Path(__file__).resolve().parent/'final'


def load_lines(name):
    return [json.loads(s) for s in (OUT/name).read_text().splitlines() if s.strip()]


def p95(values):
    values = sorted(values)
    position = .95*(len(values)-1)
    lo = int(position)
    return values[lo]+(values[min(lo+1, len(values)-1)]-values[lo])*(position-lo)


def main():
    summary = json.loads((OUT/'summary.json').read_text())
    scores, resources = load_lines('scores.jsonl'), load_lines('resources.jsonl')
    cases = {c['case_id']: c for c in load_lines('cases.model-labeled.private.jsonl')}
    rows = []
    for variant, original in summary['variants'].items():
        quality = original['quality']['metrics']
        selected = [s for s in scores if s['variant'] == variant]
        res = [s for s in resources if s['variant'] == variant]
        assert len(selected) == len(res) == 10
        precision, hit, reciprocal, ndcg = [], [], [], []
        for score in selected:
            qrels = cases[score['case_id']]['judgments']
            ids = score['details']['selected_unique_chunk_ids']
            assert all(cid in qrels for cid in ids)
            grades = [qrels[cid]['grade'] for cid in ids]
            precision.append(grades.count(2)/6)
            first = next((i for i, g in enumerate(grades, 1) if g == 2), None)
            hit.append(float(first is not None))
            reciprocal.append(1/first if first else 0)
            dcg = lambda gains: sum(g/math.log2(i+2) for i, g in enumerate(gains))
            gains = [2**g-1 for g in grades]
            ideal = sorted((2**q['grade']-1 for q in qrels.values()), reverse=True)[:6]
            ndcg.append(dcg(gains)/dcg(ideal))
        for field, values in [('direct_precision', precision), ('hit', hit), ('mrr', reciprocal), ('ndcg', ndcg)]:
            assert math.isclose(statistics.mean(values), quality[field]['mean'], abs_tol=1e-12), (variant, field)
        tokens = sum(r['context_tokens_offline'] for r in res)
        units = sum(len(s['details']['covered_unit_ids']) for s in selected)
        api_cost = sum(r['chat_estimated_usd'] for r in res)
        row = {'variant': variant, 'queries': 10, 'direct_precision_at6': statistics.mean(precision),
            'broad_precision_at6': quality['broad_precision']['mean'],
            'hit_at6': statistics.mean(hit), 'mrr_at6': statistics.mean(reciprocal),
            'ndcg_at6': statistics.mean(ndcg),
            'complete_evidence_full': quality['complete_evidence']['mean'], 'full_eligible_queries': 5,
            'complete_evidence_partial_answerable': quality['answerable_part_complete_evidence']['mean'],
            'partial_eligible_queries': 5,
            'valid_path_hit': quality['valid_path_hit']['mean'],
            'path_eligible_queries': quality['valid_path_hit']['applicable_cases'],
            'fact_duplicate_rate': quality['fact_duplicate_rate']['mean'],
            'label_unjudged_rate_under_AI_labels': quality['unjudged_rate']['mean'],
            'execution_success_rate': 1.0, 'return_slot_fill_rate': sum(r['returned_pages'] for r in res)/60,
            'mean_context_tokens_offline': tokens/10,
            'mean_context_bytes': statistics.mean(r['context_bytes'] for r in res),
            'covered_required_units': units,
            'covered_required_units_per_1000_context_tokens': units/(tokens/1000),
            'median_retrieval_seconds': statistics.median(r['retrieval_seconds'] for r in res),
            'p95_retrieval_seconds': p95([r['retrieval_seconds'] for r in res]),
            'remote_retrieval_LLM_estimated_usd_per_query': api_cost/10}
        rows.append(row)
    result = {'source': 'Existing 60 outputs and final AI-assisted qrels; no new inference or data relabeling.',
        'k': 6, 'grading_basis': 'model_assisted_unconfirmed', 'new_model_calls': 0,
        'rows': rows, 'definitions': {
            'direct_precision_at6': 'Direct-support page slots / 6; empty slots retain denominator.',
            'complete_evidence_full': 'All required facts from at least one sufficient combination covered; five full cases.',
            'complete_evidence_partial_answerable': 'All facts of answerable part covered; not entire-question sufficiency.',
            'hit_at6': 'Fraction of ten queries with at least one direct-support page.',
            'mrr_at6': 'Mean reciprocal rank of first direct-support page; none=0.',
            'ndcg_at6': 'Gain 2^grade-1, log2 discount; ideal from pooled final-output qrels plus known anchors.',
            'valid_path_hit': 'All edges of an accepted path covered; only three eligible path cases, not all other question requirements.',
            'fact_duplicate_rate': 'Direct-support page adds no new anchor/fact; not text/token repetition rate.',
            'covered_required_units_per_1000_context_tokens': 'Sum of query-specific unique covered units / total context tokens *1000; units differ in complexity.',
            'p95_retrieval_seconds': 'Linear interpolation on ten one-shot query latencies, includes initial loading; not a production SLO.',
            'remote_retrieval_LLM_estimated_usd_per_query': 'Only retrieval remote chat cost, excluding shared evaluation and unpriced local CPU; actual bill unknown.'},
        'limits': ['Ten dev queries/four fact groups; AI labels, no new human review.',
            'nDCG ideal is relative to the declared judged pool, not exhaustive corpus truth.',
            'Recall counts fact units, Precision counts page slots; do not combine them into a conventional F1.',
            'No answers generated: answer correctness, citation support and hallucination rates remain unmeasured.']}
    with (OUT/'extended-metrics.json').open('x') as stream:
        stream.write(json.dumps(result, ensure_ascii=False, indent=2)+'\n')
    with (OUT/'extended-metrics.csv').open('x') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    lines = ['# 检索指标补充（复用60次输出，新增模型调用0）', '',
        '| 策略 | Direct Precision@6 | Hit@6 | MRR@6 | nDCG@6 | 完整证据覆盖（5题） | 路径命中（3题） |',
        '| --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        lines.append(f"| {row['variant']} | {row['direct_precision_at6']:.1%} | {row['hit_at6']:.0%} | {row['mrr_at6']:.3f} | {row['ndcg_at6']:.3f} | {row['complete_evidence_full']:.0%} | {row['valid_path_hit']:.1%} |")
    lines += ['', 'Precision回答“返回页中多少直接支撑所问事实”；Hit回答“是否至少找到一条”；MRR回答“第一条直接证据排多靠前”；nDCG评价分级相关性与排序；完整覆盖要求找齐全部必要材料。MRR、nDCG越高越好。', '',
        'BM25的Hit/MRR领先，BVH的nDCG仅略高于BM25（0.561 vs 0.557）。BVH提高事实覆盖，并未同幅改善第一条直接证据的排序。路径100%也不意味着整题证据充分：只在3题考查一条可接受路径，其余共同必答事实另计。', '',
        '| 策略 | 平均上下文token | 每千token覆盖必需单元 | 延迟中位秒 | P95秒 | 平均检索远程LLM费用USD/题 |',
        '| --- | ---: | ---: | ---: | ---: | ---: |']
    for row in rows:
        lines.append(f"| {row['variant']} | {row['mean_context_tokens_offline']:.0f} | {row['covered_required_units_per_1000_context_tokens']:.3f} | {row['median_retrieval_seconds']:.3f} | {row['p95_retrieval_seconds']:.3f} | {row['remote_retrieval_LLM_estimated_usd_per_query']:.6f} |")
    lines += ['', '每千token的单位计数是同一题集的资源效率指标，单元复杂度不同，不能当作正确答案率。远程LLM费用为峰价估算，不包含评测费和未折算的CPU成本；0仅代表没有检索chat调用。P95只有十个样本且含首次加载，不当作生产服务承诺。', '',
        '本样本六组执行成功率均100%、最终槽位填充率均96.7%、已标直接事实重复率均0%；这些指标未区分策略，0%事实重复不能解释为整页文本无冗余。最终输出在AI标签下未标注率为0，新增人审仍为0。', '',
        '全部质量数字条件于原AI辅助标签，仍为provisional。没有答案输出，因此未计算答案正确率、引用支持率或幻觉率。Recall按事实单元、Precision按页槽位，不混成常规F1。', '']
    (OUT/'extended-metrics.md').write_text('\n'.join(lines))
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
