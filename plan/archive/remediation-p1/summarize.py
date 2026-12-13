"""Publish derived P1 evidence only after every baseline round was attempted."""
import csv
import ast
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import sys

HERE = Path(__file__).resolve().parent


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, value):
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')


def main(root, run):
    cfg = json.loads((root / 'config.json').read_text())
    assert json.loads((root / 'final-integrity.json').read_text())['passed']
    raw = json.loads((run / 'runs.json').read_text())
    formal = [r for r in raw if r['phase'] == 'formal']
    assert len(formal) == 12
    assert [(r['rate'], r['group'], r['repeat']) for r in formal] == [tuple(v) for v in cfg['schedule']]
    assert not any(r['status'] == 'failed' for r in raw)
    assert json.loads((run / 'verification.json').read_text())['status'] == 'passed'
    derived = json.loads((run / 'derived-runs.json').read_text())
    rows = [r for r in derived if r['phase'] == 'formal']
    result_dir = HERE / 'results'
    result_dir.mkdir(exist_ok=False)
    source_identity = {}
    for name, executed_hash in cfg['scripts_sha256'].items():
        current = HERE / name
        assert ast.dump(ast.parse(current.read_text())) == ast.dump(ast.parse((root / name).read_text())), name
        source_identity[name] = {'executed_sha256': executed_hash, 'repository_sha256': sha(current),
            'python_ast_equal': True,
            'note': 'executed copy remains pinned; repository replay_fixture only had trailing whitespace removed' if sha(current) != executed_hash else 'identical'}
    write(result_dir / 'source-identity.json', source_identity)
    trace_index = []
    for r in raw:
        case = run / r['run_id']
        for name in ['server-guard.json'] + (['client-guard.json'] if r['group'] == 'C' else []):
            assert json.loads((case / name).read_text())['denied'] == {}
        counts = json.loads((case / 'call-counts.json').read_text())
        events = json.loads((case / 'conversations' / ('conversation_' + json.loads((root / 'p3-fixture/fixture.json').read_text())['conversation_id'] + '.json')).read_text())['turns'][0]['events']
        ids = [e['event_id'] for e in events]
        assert len(ids) == len(set(ids)), r['run_id']
        seed_events = 1383
        previous = events[seed_events - 1]['revision']
        for e in events[seed_events:]:
            assert e['revision'] >= previous
            if e['revision'] > previous:
                assert e['revision'] == previous + 1, r['run_id']
            assert e['base_revision'] == e['revision'] - 1, r['run_id']
            assert e['attempt_id'] == events[seed_events - 1]['attempt_id'], r['run_id']
            previous = e['revision']
        artifacts = {str(p.relative_to(case)): {'path': str(p), 'bytes': p.stat().st_size,
                    'sha256': sha(p)} for p in sorted(case.rglob('*')) if p.is_file()}
        trace_index.append({'run_id': r['run_id'], 'phase': r['phase'], 'status': r['status'],
                            'artifacts': artifacts, 'counts': counts})
    comparisons = []
    table = []
    for rate in [20, 5]:
        b = [r for r in rows if r['rate'] == rate and r['group'] == 'B']
        c = [r for r in rows if r['rate'] == rate and r['group'] == 'C']
        for group, selected in [('B', b), ('C', c)]:
            for r in selected:
                drain = f"{r['drain_s']:.3f}" if r.get('drain_s') is not None else f">={r['drain_lower_bound_s']:.3f}" if r.get('drain_lower_bound_s') is not None else '未知'
                hb = r.get('heartbeat_delay_p95_s')
                production = r.get('production_s')
                table.append(f"| {rate} | {group} | {r['repeat']} | {r['status']} | {production:.3f} | {drain} | {r['saved_prefix_chars']} | {r.get('received_prefix_chars', 'N/A')} | {hb * 1000:.3f} |" if production is not None and hb is not None else f"| {rate} | {group} | {r['repeat']} | {r['status']} | {production} | {drain} | {r['saved_prefix_chars']} | {r.get('received_prefix_chars', 'N/A')} | 未知 |")
        for metric in ['drain_s', 'consumption_s']:
            complete_b = [r[metric] for r in b if r.get(metric) is not None and r['status'] == 'completed']
            complete_c = [r[metric] for r in c if r.get(metric) is not None and r['status'] == 'completed']
            item = {'rate': rate, 'comparison': 'C/B', 'metric': metric,
                    'complete_B': len(complete_b), 'complete_C': len(complete_c),
                    'verdict': 'not_evaluable'}
            if len(complete_b) == len(complete_c) == 3:
                mb, mc = statistics.median(complete_b), statistics.median(complete_c)
                intersection = max(0, min(max(complete_b), max(complete_c)) - max(min(complete_b), min(complete_c)))
                widths = [max(v) - min(v) for v in [complete_b, complete_c] if max(v) > min(v)]
                heavy = intersection / min(widths) >= .5 if widths else min(complete_b) == min(complete_c)
                item.update(B_median=mb, C_median=mc, B_range=[min(complete_b), max(complete_b)],
                            C_range=[min(complete_c), max(complete_c)], heavy_overlap=heavy,
                            verdict='待更多复测' if heavy else 'candidate' if mc - mb >= 1 and mc >= mb * 1.2 else 'threshold_not_met')
            comparisons.append(item)
    for name in ['config.json', 'config.sha256', 'backup-verification.json', 'final-integrity.json',
                 'fixture-index.json', 'fixture-index.sha256', 'selftest-results.json']:
        shutil.copy2(root / name, result_dir / name)
    for name in ['summary.csv', 'paired-differences.csv', 'paired-summary.csv', 'verification.json', 'derived-runs.json']:
        if name.endswith('.csv'):
            # Repository mirrors use LF; original CSV bytes remain in the execution root.
            (result_dir / name).write_bytes((run / name).read_bytes().replace(b'\r\n', b'\n'))
        else:
            shutil.copy2(run / name, result_dir / name)
    write(result_dir / 'trace.json', {'execution_root': str(root), 'baseline': str(run), 'runs': trace_index,
          'baseline_artifacts': {p.name: {'path': str(p), 'sha256': sha(p)} for p in run.iterdir() if p.is_file()},
          'repository_csv_mirrors': 'LF-normalized; raw CSV bytes and hashes retained at baseline_artifacts',
          'summarizer_sha256': sha(Path(__file__)), 'external_attempts': 0,
          'trace_boundary': 'raw dumps may include cutoff-to-termination operations; summary time spans filtered at cutoff',
          'historical_results_changed': False})
    per_run_diagnosis = []
    for r in rows:
        tail = r.get('drain_s') if r.get('drain_s') is not None else r.get('drain_lower_bound_s')
        heartbeat = r.get('heartbeat_delay_p95_s')
        per_run_diagnosis.append({'run_id': r['run_id'],
            'tail_seconds_or_lower_bound': tail, 'tail_is_lower_bound': r.get('drain_s') is None,
            'tail_obvious_gt_2s': tail > 2 if tail is not None else None,
            'tail_priority_gt_10s': tail > 10 if tail is not None else None,
            'heartbeat_p95_seconds': heartbeat,
            'heartbeat_candidate_gt_100ms': heartbeat > .1 if heartbeat is not None else None})
    write(result_dir / 'diagnosis.json', {'comparisons': comparisons, 'per_run': per_run_diagnosis,
        'D': 'not_run; reserved for p13',
        'policy': 'P9 diagnostic lines, not SLA; incomplete values excluded from complete medians'})
    unfinished = sum(r['status'] == 'unfinished' for r in rows)
    report = f'''# 改进执行 p1：固定范围与未优化实现基线

日期：2026-12-08。模式：Explore。完成隔离、备份、新驱动及12轮B/C基线采集；{unfinished}轮保护超时截尾。没有实施业务优化或新发布合同。

## 项目与冻结身份

AIKA以证据驱动AI算力投研，LangGraph编排、FastAPI/SSE输出、React展示；会话JSON是进度权威，工作区为不可变引用对象。先提交再发送、完整对象检查、真实fsync与attempt/revision隔离保持。

- HEAD：`{cfg['head']}`；含用户既有未提交改动，以工作区源码快照和哈希为基线。
- 执行根：`{root}`；正式轮：`{run}`。备份位于执行根 `backup/`，完整恢复核对在 `restore-check/`，没有硬链接或覆盖原件。
- config SHA-256：`{sha(root / 'config.json')}`。源码、驱动、输入和备份清单分别固定；历史代码pins未关闭。原脚本及历史P1～P9含失败轮全部保持。
- 原输入1811片/2903字符，seed1383事件/130 manifest/176引用对象。4636字符核查报告单独哈希，不作为性能输入、不补齐SSE。
- `fixtures/synthetic/`为显式新任务；`fixtures/historical-defect/`为历史原任务独立副本，未新增审计、未发布、未改合同。新合同正确性待后续步骤。

## 调度与计量

20/s、5/s各按BC/CB/BC，12正式轮；四轮8片预热、三轮60秒idle，另六轮含0.15秒截尾的保护探针独立保存，不混入正式统计。每轮全新P3副本，warm-cache不清缓存，绝对生产计划与原队列；180/422秒上限不延长。

P5轻量计时包装对等复用，新增同步调用计数，因此本次与未来同驱动同期比较，不能把与历史P5的时间差单独归因为业务优化。perf_counter_ns、前后各11次IPC校准、50ms事件循环心跳；setup/历史追平不计生产时长。调用计数区分setup及生产后至dump，截尾到进程终止可能有额外操作；原始trace保留，时间统计按截止边界筛选。锁等待、嵌套调用与并发时间不相加为墙钟。

| 片/s | 组 | 次 | 状态 | 实际生产秒 | 排空秒/下界 | 磁盘新增字符 | SSE字符 | 心跳p95毫秒 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
''' + '\n'.join(table) + '''

完整排空与消费比较的逐组样本数、诊断见 diagnosis.json；不足双方各三次的完整样本为 not_evaluable，截尾下界不代入完整中位。summary.csv含逐轮计数、队列、锁等待/持锁、capture/投影、提交与心跳；event-latencies.csv在执行根正式轮目录保留逐事件SSE分段。trace.json关联原始文件哈希、原始计数及截尾状态。

## 安全与验证边界

完整备份、恢复目录、历史副本及P3引用闭包通过；输入/落盘/接收全文或截尾前缀、历史事件/预算/计划/manifest/对象、seq/event_id/revision链核对通过。12项负向防护测试的故意拒绝独立于正式计数；正式轮模型、embedding、数据库、外网调用与尝试均0，仅允许本轮独占localhost HTTP。

这是进程级guard，不是OS沙箱；SnapshotSources仅声明冻结fixture来源假设，不证明真实资料仍有效。未测浏览器、代理、生产部署、断电恢复或真实外部服务，不用离线结果替代真实集成。

首次prepare因不存在的tests/__init__.py失败；已修正并在新根重新准备，失败根 `aika-persistence-p1-20261208T040901635809Z` 保留，不作为样本。第一版驱动的根 `aika-persistence-p1-20261208T040932954299Z` 在计数器信号重入问题自检后受控中止，所有成功及中止轮保留，不混入最终基线。第二版使用RLock并新增SIGTERM重入反例。默认check退出2，既有data空白阻断于pytest之前；完整日志另存validation/，不记作通过。定向测试结果以validation记录为准。未提交或推送，未启动/重启现有服务。
'''
    (HERE / 'report.md').write_text(report)
    files = {str(p.relative_to(result_dir)): sha(p) for p in result_dir.rglob('*') if p.is_file()}
    write(result_dir / 'artifacts.sha256.json', files)
    print(json.dumps({'baseline_rounds': 12, 'unfinished': unfinished, 'report': str(HERE / 'report.md')}))


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
