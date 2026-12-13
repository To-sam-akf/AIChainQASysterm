"""Read-only verification of raw runs; writes only derived P5 artifacts."""
import csv,hashlib,json,math,statistics,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent;sys.path[:0]=[str(ROOT),json.loads((ROOT/'config.json').read_text())['repo']]
from driver import write,pin_check
from replay_fixture import tree_manifest

def quant(vals,p):
    return sorted(vals)[max(0,math.ceil(len(vals)*p)-1)] if vals else None
def stats(vals,prefix):
    return {prefix+'_n':len(vals),prefix+'_total_s':sum(vals),prefix+'_p50_s':statistics.median(vals) if vals else None,prefix+'_p95_s':quant(vals,.95),prefix+'_max_s':max(vals) if vals else None}
def csvwrite(path,rows):
    keys=list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,keys);w.writeheader();w.writerows(rows)
def analyze(out):
    meta,frames=pin_check();raw=json.loads((out/'runs.json').read_text());cfg=json.loads((out/'config.json').read_text())
    for name,h in cfg['scripts_sha256'].items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h,name
    probe='probe' in out.name
    if probe:frames=frames[:8]
    expected=''.join(f['content'] for f in frames);seed=json.loads((ROOT/'p3-fixture/seed'/('conversation_'+meta['conversation_id']+'.json')).read_text())['turns'][0]
    rows=[];latencies=[];checks=[];traces={}
    for r in raw:
        case=out/r['run_id'];s=r['state_at_cutoff'];trace=json.loads((case/'server-trace.json').read_text());traces[r['run_id']]=trace
        clock=json.loads((case/'clock.json').read_text());start=s['start']
        serveroff=clock['server_before']['offset_child_minus_parent_ns'];cutoff=r['cutoff_ns']+serveroff
        end=s['persist_end'] or cutoff
        q=trace['queue'];enq=deq=mx=0
        for ts,e,d in q:
            assert e>=d and e>=enq and d>=deq and (e-enq,d-deq) in [(1,0),(0,1)]
            enq,deq=e,d;mx=max(mx,e-d)
        # A snapshot precedes termination; dump can contain a few later operations.
        assert enq>=s['enqueued'] and deq>=s['dequeued'] and mx>=s['max_backlog']
        saved=json.loads((case/'conversations'/('conversation_'+meta['conversation_id']+'.json')).read_text())['turns'][0]
        assert saved['events'][:len(seed['events'])]==seed['events']
        for key in ['budget','plan','manifest']:assert saved['research'][key]==seed['research'][key],key
        assert saved['status']==saved['research']['status']=='running'
        for f in meta['seed_files']:
            if not f['path'].startswith('conversation_'):assert hashlib.sha256((case/'conversations'/f['path']).read_bytes()).hexdigest()==f['sha256']
        suffix=saved['answer'][len(seed['answer']):];assert saved['answer'].startswith(seed['answer']) and expected.startswith(suffix)
        added=saved['events'][len(seed['events']):];assert [e['seq'] for e in added]==list(range(meta['last_seq']+1,meta['last_seq']+len(added)+1))
        assert ''.join(e.get('content','') for e in added if e['type']=='answer_delta')==suffix
        durable={row[0]:row for row in trace['durable']};assert all(seq in {e['seq'] for e in added} for seq in durable)
        assert json.loads((case/'server-guard.json').read_text())['denied']=={}
        persist_complete=bool(s['persist_end'])
        if persist_complete and r['group']!='idle':assert suffix==expected and s['enqueued']==s['dequeued']==len(frames)
        if r['group']=='idle':assert suffix==''
        row={k:r[k] for k in ['run_id','rate','group','repeat','phase','status']}
        row.update({'persistence_complete':persist_complete,'production_s':(s['producer_end']-start)/1e9 if s['producer_end'] else None,'consumption_s':(s['persist_end']-s['first_get'])/1e9 if persist_complete and s['first_get'] else None,'drain_s':max(0,(s['last_commit']-s['producer_end'])/1e9) if persist_complete and s['producer_end'] else None,'max_backlog':s['max_backlog'],'producer_end_backlog':s['producer_end_backlog'] if s['producer_end'] else None,'enqueued':s['enqueued'],'dequeued':s['dequeued'],'unconsumed_enqueued':s['enqueued']-s['dequeued'],'unconsumed_input':len(frames)-s['dequeued'] if r['group']!='idle' else 0,'returned_commits':s['commits'],'saved_prefix_chars':len(suffix),'saved_prefix_sha256':hashlib.sha256(suffix.encode()).hexdigest(),'max_enqueue_lag_s':s['max_enqueue_lag']/1e9,'measured_elapsed_s':(end-start)/1e9,'cache':'warm-cache'})
        row['setup_total_s']=(r['start_parent_ns']-r['setup_begin_ns'])/1e9
        row['copy_setup_s']=(r['copy_end_ns']-r['setup_begin_ns'])/1e9
        samples=json.loads((case/'telemetry.json').read_text());ticks=__import__('os').sysconf('SC_CLK_TCK');page=__import__('os').sysconf('SC_PAGE_SIZE')
        pids=list(dict.fromkeys(v[1] for v in samples))
        for idx,pid in enumerate(pids):
            values=[v for v in samples if v[1]==pid and v[2] is not None]
            label='server' if idx==0 else 'client'
            if len(values)>1:
                row[label+'_cpu_fraction']=((values[-1][2]+values[-1][3])-(values[0][2]+values[0][3]))/ticks/((values[-1][0]-values[0][0])/1e9)
                row[label+'_rss_max_mib']=max(v[4] for v in values)*page/1024**2
        row['drain_lower_bound_s']=max(0,(cutoff-s['producer_end'])/1e9) if not persist_complete and s['producer_end'] else None
        row['observed_consumption_lower_bound_s']=(cutoff-s['first_get'])/1e9 if not persist_complete and s['first_get'] else None
        row['batch_chars_json']=json.dumps([b[2] for b in trace['batches'] if b[1]<=end])
        for actor in ['persistence','sse']:
            for name in ['conversation','map']:
                selected=[v for v in trace['locks'] if v[0]==name and v[1]==actor and v[5]==0 and start<=v[2]<=end]
                waits=[(v[3]-v[2])/1e9 for v in selected if v[3] and v[3]<=end]
                row.update(stats(waits,actor+'_'+name+'_wait'))
                row[actor+'_'+name+'_pending_wait_lower_bound_s']=sum((end-v[2])/1e9 for v in selected if not v[3] or v[3]>end)
                row.update(stats([(min(v[4] or end,end)-v[3])/1e9 for v in selected if v[3] and v[3]<=end],actor+'_'+name+'_held'))
        for key in ['capture','projection']:
            row.update(stats([(v[2]-v[1])/1e9 for v in trace[key] if start<=v[1] and v[2]<=end],key))
        hb=[(actual-planned)/1e9 for planned,actual,missed in trace['heartbeat'] if start<=planned and actual<=end]
        row.update(stats(hb,'heartbeat_delay'));row['heartbeat_missed_periods']=sum(v[2] for v in trace['heartbeat'] if start<=v[0] and v[1]<=end)
        row['heartbeat_expected_periods']=int((end-start)//50_000_000)
        last_hb=next((v for v in reversed(trace['heartbeat']) if v[1]<=end),None)
        row['heartbeat_pending_delay_lower_bound_s']=max(0,(end-(last_hb[0]+(last_hb[2]+1)*50_000_000))/1e9) if last_hb else None
        row['saved_at_measurement_end_chars']=sum(v[3] for v in trace['durable'] if v[1]<=end and v[2]=='answer_delta')
        row['post_boundary_saved_chars']=len(suffix)-row['saved_at_measurement_end_chars']
        received=[];anomalies=[]
        if r['group']=='C':
            received=json.loads((case/'client-events.json').read_text());anomalies=json.loads((case/'client-anomalies.json').read_text());timing=json.loads((case/'client-timing.json').read_text())
            assert [v[0] for v in received]==list(range(1,len(received)+1))
            assert len(received)>=meta['last_seq'] and timing['caught_ns']
            actual=(case/'received-prefix.txt').read_text();assert suffix.startswith(actual) and expected.startswith(actual)
            assert sum(v[3] for v in received if v[0]>meta['last_seq'] and v[2]=='answer_delta')==len(actual)
            assert json.loads((case/'client-guard.json').read_text())['denied']=={}
            clientoff=clock['client_before']['offset_child_minus_parent_ns'];relative=clientoff-serveroff
            clockend_s=clock.get('server_after',clock.get('server_near_cutoff'));clockend_c=clock.get('client_after',clock.get('client_near_cutoff'))
            drift_s=abs(clockend_s['offset_child_minus_parent_ns']-serveroff) if clockend_s else 0;drift_c=abs(clockend_c['offset_child_minus_parent_ns']-clientoff) if clockend_c else 0
            uncertainty=clock['client_before']['uncertainty_ns']+clock['server_before']['uncertainty_ns']+drift_s+drift_c+(clockend_s['uncertainty_ns'] if clockend_s else 0)+(clockend_c['uncertainty_ns'] if clockend_c else 0)
            row.update({'http_complete':bool(timing['received_ns']),'received_prefix_chars':len(actual),'startup_headers_s':(timing['headers_ns']-timing['begin_ns'])/1e9,'startup_catchup_s':(timing['caught_ns']-timing['begin_ns'])/1e9,'clock_uncertainty_s':uncertainty/1e9,'clock_drift_check_available':bool(clockend_s and clockend_c),'resync_or_anomaly_count':len(anomalies)})
            if timing['received_ns']:assert actual==expected
            yields={v[0]:v for v in trace['yield']};sends={v[0]:v for v in trace['send']};caps={v[0]:v for v in trace['capture']};projs={v[0]:v for v in trace['projection']}
            case_lat=[]
            for seq,ts,kind,chars in received:
                if seq<=meta['last_seq'] or kind!='answer_delta':continue
                assert seq in durable and seq in yields and seq in sends
                y=yields[seq];cap=caps[y[2]];proj=projs[y[2]];d=durable[seq];send=sends[seq];recv=ts-relative
                assert cap[3]>=seq and d[2]=='answer_delta' and d[3]==chars
                item={'run_id':r['run_id'],'seq':seq,'revision':d[4],'chars':chars,'durable_ns':d[1],'capture_start_ns':cap[1],'capture_end_ns':cap[2],'projection_start_ns':proj[1],'projection_end_ns':proj[2],'yield_ns':y[1],'send_start_ns':send[1],'send_return_ns':send[2],'receive_server_clock_ns':recv,'clock_uncertainty_ns':uncertainty,'save_to_capture_end_s':(cap[2]-d[1])/1e9,'capture_end_to_projection_end_s':(proj[2]-cap[2])/1e9,'projection_end_to_yield_s':(y[1]-proj[2])/1e9,'save_to_yield_s':(y[1]-d[1])/1e9,'yield_to_receive_s':(recv-y[1])/1e9,'send_start_to_receive_s':(recv-send[1])/1e9,'save_to_receive_s':(recv-d[1])/1e9,'send_duration_s':(send[2]-send[1])/1e9}
                assert item['save_to_receive_s']>=-uncertainty/1e9
                case_lat.append(item);latencies.append(item)
            for metric in ['save_to_capture_end_s','capture_end_to_projection_end_s','save_to_yield_s','yield_to_receive_s','save_to_receive_s']:
                row.update(stats([v[metric] for v in case_lat],metric[:-2]))
            row['http_tail_after_last_commit_s']=(timing['received_ns']-relative-s['last_commit'])/1e9 if timing['received_ns'] and s['last_commit'] else None
            if anomalies:row['status']='protocol_anomaly'
        (case/'saved-prefix.txt').write_text(suffix)
        rows.append(row);checks.append({'run_id':r['run_id'],'integrity':'passed','protocol_anomalies':anomalies,'received_events':len(received),'durable_events':len(durable)})
    # Raw per-round observations and descriptive aggregates, with metric-specific n.
    numeric=[k for k in rows[0] if isinstance(rows[0][k],(int,float)) and k not in ['rate','repeat']]
    numeric=list(dict.fromkeys(numeric+[k for r in rows for k,v in r.items() if isinstance(v,(int,float)) and not isinstance(v,bool) and k not in ['rate','repeat']]))
    summary=rows[:]
    for rate,group in [(0,'idle'),(20,'B'),(20,'C'),(5,'B'),(5,'C')]:
        rs=[r for r in rows if r['rate']==rate and r['group']==group and r['repeat']>0]
        if not rs:continue
        for stat in ['median','min','max']:
            agg={'run_id':stat,'rate':rate,'group':group,'phase':'aggregate','attempted_n':len(rs),'completed_n':sum(r['status']=='completed' for r in rs),'status':'descriptive; unfinished timings excluded'}
            for key in numeric:
                vals=[r[key] for r in rs if r.get(key) is not None and not isinstance(r[key],bool)]
                agg[key]=(statistics.median(vals) if stat=='median' else min(vals) if stat=='min' else max(vals)) if vals else None;agg[key+'_samples']=len(vals)
            summary.append(agg)
    pairs=[]
    for rate in [20,5]:
        for rep in [1,2,3]:
            b=next((r for r in rows if r['rate']==rate and r['repeat']==rep and r['group']=='B'),None);c=next((r for r in rows if r['rate']==rate and r['repeat']==rep and r['group']=='C'),None)
            if not b or not c:continue
            pair={'rate':rate,'repeat':rep,'B':b['run_id'],'C':c['run_id'],'B_status':b['status'],'C_status':c['status']}
            for key in ['drain_s','consumption_s']:
                pair['C_minus_B_'+key]=c[key]-b[key] if c.get(key) is not None and b.get(key) is not None else None
            horizon=min(b['measured_elapsed_s'],c['measured_elapsed_s'],next(x['limit_s'] for x in raw if x['run_id']==b['run_id']),next(x['limit_s'] for x in raw if x['run_id']==c['run_id']));pair['common_horizon_s']=horizon
            for r in [b,c]:
                tr=traces[r['run_id']];rr=next(x for x in raw if x['run_id']==r['run_id']);st=rr['state_at_cutoff']['start'];until=st+int(horizon*1e9);group=r['group']
                q=[v for v in tr['queue'] if v[0]<=until];pair[group+'_common_dequeued']=q[-1][2] if q else 0;pair[group+'_common_max_backlog']=max((v[1]-v[2] for v in q),default=0)
                pair[group+'_common_saved_chars']=sum(v[3] for v in tr['durable'] if v[1]<=until and v[2]=='answer_delta')
                ls=[v for v in tr['locks'] if v[0]=='conversation' and v[1]=='persistence' and v[5]==0 and st<=v[2]<=until]
                pair[group+'_common_wait_lower_bound_s']=sum((min(v[3] or until,until)-v[2])/1e9 for v in ls)
                waits=[(v[3]-v[2])/1e9 for v in ls if v[3] and v[3]<=until]
                pair[group+'_common_wait_p95_s']=quant(waits,.95)
                hb=[(v[1]-v[0])/1e9 for v in tr['heartbeat'] if st<=v[0] and v[1]<=until]
                pair[group+'_common_heartbeat_p95_s']=quant(hb,.95)
            for key in ['common_dequeued','common_saved_chars','common_max_backlog','common_wait_lower_bound_s','common_wait_p95_s','common_heartbeat_p95_s']:pair['C_minus_B_'+key]=pair['C_'+key]-pair['B_'+key] if pair['C_'+key] is not None and pair['B_'+key] is not None else None
            pairs.append(pair)
    pair_summary=[]
    for pair in pairs:
        pair_summary.append({'run_id':'pair-'+str(pair['rate'])+'-'+str(pair['repeat']),'phase':'paired','group':'C-minus-B',**pair})
    for rate in [20,5]:
        rs=[p for p in pairs if p['rate']==rate]
        if not rs:continue
        for stat in ['median','min','max']:
            agg={'run_id':stat,'phase':'paired_aggregate','group':'C-minus-B','rate':rate,'attempted_n':len(rs),'status':'descriptive; same-window progress; completion deltas missing if censored'}
            for key in rs[0]:
                if key.startswith('C_minus_B_') or key=='common_horizon_s':
                    vals=[r[key] for r in rs if r[key] is not None];agg[key]=(statistics.median(vals) if stat=='median' else min(vals) if stat=='min' else max(vals)) if vals else None;agg[key+'_samples']=len(vals)
            pair_summary.append(agg)
    csvwrite(out/'summary.csv',summary+pair_summary);csvwrite(out/'event-latencies.csv',latencies);csvwrite(out/'paired-differences.csv',pairs);csvwrite(out/'paired-summary.csv',pair_summary)
    write(out/'derived-runs.json',rows);write(out/'verification.json',{'status':'passed','rounds':checks,'originals_and_new_version_pins':'passed','numeric_latency_rows':len(latencies),'analyzer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
    print(json.dumps({'path':str(out),'rounds':len(rows),'latency_rows':len(latencies),'status':'passed'}))
if __name__=='__main__':analyze(Path(sys.argv[1]))
