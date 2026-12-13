"""Apply frozen P9 diagnostic thresholds; historical runs remain read-only."""
import collections,csv,hashlib,json,statistics,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;REPO=HERE.parents[2]

def sha_file(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def load_config():
    assert sha_file(HERE/'config.json')==(HERE/'config.sha256').read_text().split()[0], 'frozen config changed'
    return json.loads((HERE/'config.json').read_bytes())
def tail(v,cfg):
    if v is None:return 'unknown'
    t=cfg['diagnostic_thresholds']['drain_tail_s']
    return 'priority' if v>t['priority_strictly_gt'] else 'obvious' if v>t['obvious_strictly_gt'] else 'below_trigger'
def overlap(a,b):
    width=min(max(a)-min(a),max(b)-min(b))
    if width==0:return min(a)==max(a)==min(b)==max(b)
    return max(0,min(max(a),max(b))-max(min(a),min(b)))/width>=.5
def compare(a,b,kind,cfg,correctness=False):
    t=cfg['diagnostic_thresholds'][kind];need=t['minimum_complete_repeats_per_group']
    if len(a)!=need or len(b)!=need:return {'decision':'not_evaluable','reason':'three complete repetitions per group required; bounds excluded','complete_n':[len(a),len(b)]}
    base,new=statistics.median(a),statistics.median(b)
    if kind=='C_vs_B':
        delta=new-base;ratio=delta/base if base>0 else None
        met=delta>=t['absolute_increase_s_gte'] and ratio is not None and ratio>=t['relative_increase_gte']
    else:
        delta=base-new;ratio=delta/base if base>0 else None
        met=delta>=t['absolute_reduction_s_gte'] and ratio is not None and ratio>=t['relative_reduction_gte'] and correctness
    return {'decision':'candidate' if met else 'not_met','absolute_s':delta,'relative':ratio,'base_range':[min(a),max(a)],'new_range':[min(b),max(b)],'heavy_overlap':overlap(a,b),'followup':'待更多复测' if met and overlap(a,b) else None}
def csvread(p):return list(csv.DictReader(p.open()))
def number(row,key):return float(row[key]) if row.get(key) not in ['',None] else None
def main():
    cfg=load_config();root=Path(cfg['source_root']);sys.path[:0]=[str(root),str(REPO)];sys.dont_write_bytecode=True
    import requests
    from isolation import OfflineGuard
    guard=OfflineGuard(HERE);guard.install()
    from replay_fixture import load_fixture,verify_pins
    verify_pins();meta,frames=load_fixture()
    # Verify saved P7/P8 evidence, not just prose; no rewriting either directory.
    evidence=[]
    for phase in ['p7','p8']:
        directory=REPO/'plan'/('perf-'+phase);pin=json.loads((directory/'config.json').read_bytes())
        for name,h in pin['artifacts_sha256'].items():assert sha_file(directory/name)==h,(phase,name)
        for name,h in pin['scripts_sha256'].items():assert sha_file(directory/name)==h,(phase,name)
        evidence.append({'path':str(directory/'config.json'),'sha256':sha_file(directory/'config.json')})
    rows=[];traces=[];sources=[];pairdata={}
    for phase in ['p4','p5','p6']:
        pin=json.loads((root/(phase+'-config.json')).read_bytes());directory=Path(pin['authoritative_run'])
        for name,h in pin['scripts_sha256'].items():assert sha_file(root/name)==h,(phase,name)
        if phase=='p4':assert sha_file(directory/'summary.csv')==pin['summary_sha256']
        for name,h in pin.get('artifacts_sha256',{}).items():assert sha_file(directory/name)==h,(phase,name)
        sources.append({'path':str(root/(phase+'-config.json')),'sha256':sha_file(root/(phase+'-config.json')),'scripts_sha256':pin['scripts_sha256']})
        for name in ['config.json','summary.csv','paired-differences.csv']:
            p=directory/name
            if p.exists():sources.append({'path':str(p),'sha256':sha_file(p)})
        if phase!='p4':pairdata[phase]=csvread(directory/'paired-differences.csv')
        # Existing summaries contain aggregate rows; retain only actual case directories.
        for raw in csvread(directory/'summary.csv'):
            case=directory/raw['run_id']
            if not case.is_dir() or not (case/'result.json').exists():continue
            result=json.loads((case/'result.json').read_bytes());trace=case/('trace.jsonl' if phase=='p4' else 'server-trace.json')
            source={'phase':phase,'run_id':case.name,'path':str(trace),'exists':trace.exists()}
            if trace.exists():source.update(sha256=sha_file(trace),bytes=trace.stat().st_size)
            traces.append(source)
            if phase=='p4':
                guardcounts=json.loads((case/'guard.json').read_bytes())
            else:guardcounts=json.loads((case/'server-guard.json').read_bytes())['denied']
            assert guardcounts=={},(case,guardcounts)
            rate=int(raw['rate']);idle=raw['group']=='idle'
            prod=number(raw,'production_s');drain=number(raw,'drain_s');bound=number(raw,'drain_lower_bound_s');heart=number(raw,'heartbeat_delay_p95_s')
            complete=drain is not None
            if not idle:assert prod is not None and prod>=(len(frames)-1)/rate
            row=dict(phase=phase,run_id=raw['run_id'],group=raw['group'],rate=rate,repeat=raw.get('repeat'),case_phase=raw['phase'],timing=raw.get('timing') or 'lightweight',status=raw['status'],planned_production_s=(len(frames)-1)/rate if rate else None,production_s=prod,consumption_s=number(raw,'consumption_s'),consumption_lower_bound_s=number(raw,'observed_consumption_lower_bound_s') if not raw.get('consumption_s') else None,drain_s=drain,drain_lower_bound_s=bound,drain_is_complete=complete,tail_trigger=tail(drain if complete else bound,cfg),tail_basis='completed' if complete else 'censored_lower_bound' if bound is not None else 'not_applicable',heartbeat_p95_s=heart,heartbeat_candidate=heart>cfg['diagnostic_thresholds']['heartbeat']['p95_delay_s_strictly_gt'] if heart is not None else None,max_enqueue_lag_s=number(raw,'max_enqueue_lag_s'),max_event_backlog=raw.get('max_backlog'),event_backlog_at_producer_end=raw.get('producer_end_backlog'),raw_backlog_at_producer_end=raw.get('raw_producer_end_backlog_including_adapter'),saved_chars=raw.get('saved_prefix_chars') or raw.get('saved_suffix_chars'),trace=str(trace),trace_missing=not trace.exists(),guard_denied=0)
            rows.append(row)
    assert len(rows)==45
    decisions=[]
    for rate in [20,5]:
        for metric in cfg['diagnostic_thresholds']['C_vs_B']['metrics']:
            b=[r[metric] for r in rows if r['phase']=='p5' and r['case_phase']=='formal' and r['rate']==rate and r['group']=='B' and r[metric] is not None]
            c=[r[metric] for r in rows if r['phase']=='p5' and r['case_phase']=='formal' and r['rate']==rate and r['group']=='C' and r[metric] is not None]
            decisions.append({'comparison':'C_vs_B','rate':rate,'metric':metric,**compare(b,c,'C_vs_B',cfg)})
        c=[r['drain_s'] for r in rows if r['phase']=='p6' and r['case_phase']=='formal' and r['rate']==rate and r['group']=='C' and r['drain_s'] is not None]
        d=[r['drain_s'] for r in rows if r['phase']=='p6' and r['case_phase']=='formal' and r['rate']==rate and r['group']=='D' and r['drain_s'] is not None]
        decisions.append({'comparison':'D_vs_C','rate':rate,'metric':'drain_s','full_original_input_correctness':False,**compare(c,d,'D_vs_C',cfg,False)})
    with (HERE/'summary.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
    # Retain paths+hashes of early failures, authoritative timeouts, and missing traces.
    failures=[]
    for pattern in ['**/error.json','**/server-error.json','**/client-error.json']:
        for p in root.glob(pattern):failures.append({'path':str(p),'sha256':sha_file(p)})
    for p in [REPO/'plan/archive/perf-p8/results/first-driver-failure.log',REPO/'plan/archive/perf-p8/results/first-publish-assertion-failure.log',REPO/'plan/archive/perf-p8/results/attempts.json']:
        failures.append({'path':str(p),'sha256':sha_file(p)})
    traceindex={'config_sha256':sha_file(HERE/'config.json'),'config_frozen_before_classification':True,'analysis_script_sha256':sha_file(Path(__file__)),'summary_sha256':sha_file(HERE/'summary.csv'),'input':{'fixture_sha256':sha_file(root/'p3-fixture/fixture.json'),'fragments_sha256':sha_file(root/'p3-fixture/fragments.jsonl'),'fragments':len(frames),'chars':meta['total_characters'],'text_sha256':meta['text_sha256'],'seed_files':meta['seed_files']},'sources':sources,'P7_P8_verified_configs':evidence,'raw_traces':traces,'threshold_decisions':decisions,'pairdata':pairdata,'failure_evidence':failures,'unfinished_cases':[r['trace'] for r in rows if r['status']=='unfinished'],'missing_trace_count':sum(r['trace_missing'] for r in rows),'P1_pins_before_after':True,'new_external_attempts':dict(guard.counts),'new_paid_calls':0,'scope':'read-only retrospective classification; no new end-to-end experiment','late_checks':'default check is recorded separately from classification'}
    verify_pins();assert not guard.counts
    (HERE/'trace.json').write_text(json.dumps(traceindex,ensure_ascii=False,indent=2)+'\n')
    render(rows,traceindex,cfg)
    assert sha_file(HERE/'config.json')==(HERE/'config.sha256').read_text().split()[0]
    print('PASS: 45 original cases; frozen thresholds; six censored comparisons; raw trace and P1-P8 evidence hashes checked')

def render(rows,tr,cfg):
    s='''# P9：持久化与流式性能结论（2026-12-08）

模式：Explore。只读归纳 P1～P8，不新增性能重放、不修改业务实现。P9 的诊断触发线在执行归纳前写入 [config.json](config.json)，由独立 config.sha256 校验；原实验早已完成，因此这是 **P9 归纳前冻结**，不是历史实验前预注册。下述是本次诊断门槛，**不是系统 SLA 或生产上限**。

## 四个问题的回答

| 问题 | 证据支持的结论 | 尚不能声称 |
|---|---|---|
| 是否存在持久化消费瓶颈 | **存在，限受测离线保存链路。**20/s 独立生产约90.5秒结束，B 到180秒仍未排空，下界约89.5秒；A 全量完成、队列最大1。最少计时B也unfinished，生产结束积压828原片段，末9字未保存，不能只归因完整trace开销 | 无观测开销下的精确吞吐、磁盘是唯一瓶颈、生产环境上限 |
| 主要时间花在哪里 | 细分B exclusive：JSON decode、事件索引、全对象读取/校验；C/D粗分为runtime.state、workspace.verify与提交，fsync不是唯一大项。synthetic单变量证实引用规模影响verify、事件历史影响整文件decode | 将exclusive称CPU、将wall−CPU称磁盘时间，或把跨线程锁等待和嵌套span相加为墙钟 |
| SSE是否放大竞争 | **同窗口竞争/进度证据支持。**同期P5 C相对B保存侧会话锁外层等待增加、保存正文减少，心跳从空载毫秒级升至约秒级 | 按“完整排空/消费中位增加≥20%且≥1秒”门槛已通过；正式C未完成，无法计算该完整比值 |
| 粒度调整是否有效 | **20/s有前缀进度收益，5/s未见稳定收益。**D每原始片段调用密度下降，20/s同180秒多保存849～862字；5/s没有合并 | D完整排空时间减少≥30%且≥1秒、全量正确性通过、可直接上线；正式C/D均unfinished |

## 冻结门槛及判定

- 生产结束后排空 **>2秒**为明显拖尾，**>10秒**优先处理。unfinished 的已观察下界若已超过门槛，可以确认触发，但不能将下界当作完整排空时长。
- 同期 C/B 完整排空或消费时长，三次中位同时 **增加≥20%且≥1秒**为 SSE 增量开销候选；显示三次范围。D/C 完整排空三次中位同时 **减少≥30%且≥1秒**，并且完整输入正确性通过，才达到粒度调整值得进一步验证的时间门槛。
- 心跳 p95 延迟 **>100ms**为同步路径阻塞候选，结合空载与trace定位，不能单独确定根因。
- 范围明显重叠时写“待更多复测”：本轮在config固定为交集长度/较短非零范围宽度≥0.5（同一点范围重合也算），任何重叠均披露。缺完整范围时不编造重叠程度。

P5两速率C的完整排空/消费样本均0；20/s的B也0，5/s的B各3。P6两速率C/D完整排空样本均0。因此 C/B 的四项、D/C 的两项时间判定全部 **not_evaluable**；详见 trace.json.threshold_decisions。没有拿截尾下界、共同前缀p95、出队进度或短探针替代完整时间门槛。完整三次范围无法比较，待更多复测。多个路径可同时有瓶颈，不强行选唯一原因。

## 每组实际生产时长及排空

统一真实输入：1811个原始内容片段、2903字符，哈希与P3相同；不是核查后4636字符报告。速率20/s的计划生产时长90.5秒，5/s为362秒，独立生产线程与无界Queue；不使用历史created_at调度。表内三次值按原run编号顺序列出，非排序；排空“≥”是未完成观察下界，完整值另标。正式轮范围和原始逐轮精度保存在 [summary.csv](summary.csv)。

| 同期实验 | 组/速率 | 实际生产秒（三次） | 排空秒（三次） | 触发线判定 |
|---|---|---|---|---|
'''
    for phase,group in [('p4','A'),('p4','B'),('p5','B'),('p5','C'),('p6','C'),('p6','D')]:
        for rate in [20,5]:
            rs=[r for r in rows if r['phase']==phase and r['group']==group and r['rate']==rate and r['case_phase']=='formal']
            assert len(rs)==3
            prods='/'.join(f"{r['production_s']:.6f}" for r in rs)
            drains='/'.join(('完整 ' if r['drain_is_complete'] else '≥')+f"{(r['drain_s'] if r['drain_is_complete'] else r['drain_lower_bound_s']):.6f}" for r in rs)
            s+=f'| {phase.upper()} | {group}/{rate}/s | {prods} | {drains} | '+ '/'.join(r['tail_trigger'] for r in rs)+' |\n'
    s+='''
P4 5/s B中位排空1.129593秒，但范围0.667257～33.441848秒：末轮仍触发优先处理，不能用中位掩盖波动。P5 5/s B中位0.902804秒、范围0.851914～0.923026秒，三轮均未触发。其余正式20/s B、两速率C/D的未完成下界均>10秒。这里只对同期组比较，不把P4 full包装与P5轻量包装相减。

所有正式生产时长均接近独立绝对计划（单片段调度滞后和生产结束积压在summary.csv）；没有以生产器被消费者阻塞而拉长整体生成时间来制造“无排队”。D队列事件数与原始片段数分列，不能因合并后队列较短就宣称原片段积压消失。P5三次idle各60秒，无研究/正文生产。P4预热和full/minimal开销轮保留在summary，但不混入正式三次中位。

## SSE：竞争、心跳与传输边界

同进程Store/会话锁、独立HTTP客户端的同期P5 B/C，两速率各三对交替顺序；P6 C/D是另一同期组。P5同窗口（20/s前180秒、5/s到B完整保存结束）配对差如下：

| 速率 | 保存侧会话锁外层等待C−B（三对秒） | 新增已保存正文C−B（三对字符） |
|---|---|---|
'''
    for rate in [20,5]:
        pairs=[p for p in tr['pairdata']['p5'] if int(p['rate'])==rate]
        s+=f"| {rate}/s | "+'/'.join(f"{float(p['C_minus_B_common_wait_lower_bound_s']):.6f}" for p in pairs)+' | '+'/'.join(p['C_minus_B_common_saved_chars'] for p in pairs)+' |\n'
    s+='''
等待是外层获取等待的同窗口观测（含截止时待获取下界，原配对列已标lower_bound），不等于单独可相加的耗时损失。CPU/GIL、公开投影与批次变化也在因果链内；这证明活动SSE放大了本机竞争/进度代价，未隔离每一因素的独立贡献。

各轮心跳p95（三次秒；50ms心跳计划；不把三轮p95再混成一次总体分位数）：

| 实验 | 组/速率 | 心跳p95 | >100ms |
|---|---|---|---|
'''
    for phase,group,rate in [('p5','idle',0),('p5','B',20),('p5','B',5),('p5','C',20),('p5','C',5),('p6','C',20),('p6','C',5),('p6','D',20),('p6','D',5)]:
        rs=[r for r in rows if r['phase']==phase and r['group']==group and r['rate']==rate]
        s+=f'| {phase.upper()} | {group}/{rate}/s | '+ '/'.join(f"{r['heartbeat_p95_s']:.6f}" for r in rs)+' | '+('三轮均触发' if all(r['heartbeat_candidate'] for r in rs) else '均未触发')+' |\n'
    s+='''
P5空载p95约1.28ms，B约11～17ms，C约1.08～1.17秒；P6 C/D仍约1.00～1.16秒。结合capture/公开投影同步trace，属于同步路径阻塞候选；P5 yield→HTTP完整解析逐轮p95约0.5～0.6ms，主要可见延迟在服务端，不能推广为真实代理/公网/浏览器性能。漏心跳周期及未唤醒等待下界保留在原trace，没有当作零延迟。

## 主要成本、规模及粒度

P7从B所有已结束span扣同线程/task直接子调用，20/s三次exclusive总量中位：decode约109.834秒、事件索引21.599秒、path.read_bytes残余12.386秒、workspace.read残余8.727秒、状态校验7.302秒；目录fsync约1.928秒，文件fsync另列。P6仅五类选定边界，runtime.state、verify、commit为主要残余；包含未包装内部工作和等待。不能把这些中位数跨线程或与inclusive相加。P4完整包装明显影响进度：20/s完整/最少计时B都未完成，但最少计时保存2894字、完整2345字；这些并非无开销绝对性能。

P7固定真实样本预热后各10次中位：session decode16.796ms、状态model_validate0.694ms、verify24.342ms、atomic_write12.771ms。原子探针只写临时目录、保留回读比较及3次目录+1次文件fsync；微观成本不能代替端到端。B实读是Python返回字节，非物理磁盘I/O；P5/P6缺完整读取字节/对象读取计数，P7仅提供verify×固定176对象/2,246,222字节的推导下界，不冒充实测。

synthetic独立轴：固定1383事件时引用对象176/306/566，verify中位23.876/29.518/39.230ms；固定176引用对象时事件1383/2766/5532，decode14.534/19.231/31.164ms，verify约24ms持平。没有真实早期完整阶段快照，未删manifest引用；不把synthetic曲线当作真实任务阶段规律，也未独立分离对象个数和对象字节影响。

P6 20/s D输出1811→696～698事件，同180秒新增保存配对多849/862/860字；每原始片段require_active、verify、提交/fsync调用密度约降六成，但同窗绝对正文提交仍约165次。共同已收原始片段前缀338～343，p95配对差中位−105.599秒，非全量尾延迟；首字接收配对中位增加约92ms。5/s D仍1811事件、没有合并，同窗正文配对−15/−28/+52字，不能宣称稳定收益；首字增加约144ms。实际定时最大等待约162ms、超出100ms触发目标，不是硬实时。D只作为后续实验方向，**没有证据证明达到本轮30%+1秒且全量正确性的正式触发线，更未完成可用性验收**。

## 正确性、终止和发布分别评价

P8核对60个历史轮次：历史1383事件前缀、预算/计划/manifest及176引用对象字节保持；新增seq/revision和客户端事件逐片比对通过各自范围。短输入C/D三方哈希相等，正式C/D仅前缀；A只原内存记录、B无客户端。没有用final覆盖补全文。

独立D静态副本实际关闭HTTP后从cursor1386重连，1387至1713共330新增事件、1424字与磁盘一致，GET无执行且文件不变；不是活动生产中重连或全部2903字接收。受控SIGKILL的64片段/99字：保留已提交34，未提交65丢失（sink缓冲2、尚未接受63）；副本仍running，没有声称完整恢复。

partial发布是独立当前代码缺陷：comparison outcome=partial但所有计划项completed，触发“Partial outcome requires blocked items with explicit gaps”，被包装为ResearchPersistenceError；权威JSON及原对象不变，新增2个未引用graph对象保留。P8堆栈是离线复现，未取得历史现场堆栈。不能因发布失败把正文消费当未发生，也不能因正文变快就声称发布已修复。

## 最小后续改动方向及必须保持的保护

以下仅为建议，不代表批准的实现或已证实收益。优先减少重复工作，再独立试粒度；缩小校验和核心持久化语义变更须升级Strict。

| 顺序/方向 | 最小试验 | 来源有效性 | 先保存后发送 | 恢复与游标重放保护 |
|---|---|---|---|---|
| 1 减少冗余状态读取 | 在同一已加锁、已验证的capture/revision内传递只读状态，避免require_active/state重复整文件decode；mutation或attempt/revision变化即失效 | 不跨请求复用来源状态，选用/读取/发布仍核验当前来源版本、删除与不可用；磁盘对象哈希检查不取消 | 保持原提交、验证、真实fsync与异常传播；提交返回前不yield | 保留CAS、有效attempt、预算/receipt和checkpoint原子边界；用迟到写入/并发变更/重启回读验证快照不会变陈旧 |
| 2 减少SSE同步投影并审视锁范围 | 同一capture的不可变事件快照在锁内取得，派生投影放到工作线程或锁外；避免重复投影整会话 | 不能因缓存revision相同就忽略来源删除/失效；公开投影仍脱敏并拒绝不合法引用 | 只投影已提交事件；转线程不能读取未完成提交；cursor/seq快照保持一致 | GET保持只读，snapshot与事件同一capture，连续seq/无resync掩盖丢号；测试断开/重连、交错提交与来源失效 |
| 3 单独验证有界合并/批量提交 | 以现D适配为实验起点，固定字符/时间窗口，先完成全1811片输入端到端再谈30%门槛 | 合并不跳过原片段所属attempt/generation及来源检查，终止时拒绝失效批次 | 批次完整原子落盘并同步后才能发送；不删fsync/verify换速度，尾刷与异常传播必须保留 | 保留每提交revision/seq与预算，精确量化新增缓冲可能丢失的尾部；若保护要求不允许扩大丢失窗口，应另设计持久队列并Strict审查，不能把内存批次称可恢复 |
| 4 缩小每次工作区校验（较高风险） | 只在明确定义不可变对象信任边界后，研究新增引用/变更部分校验；完整加载/恢复/发布校验及读取时哈希校验作为基线保留 | 不以对象哈希缓存替代实时来源有效性；缺失/坏哈希/非法JSON/被删除来源仍必须拒绝 | 原子对象先写后引用、临时回读、真实同步与失败停止均保留 | 明确外部损坏可检测性是否改变；若减小原安全保证则不接受；先用缺对象/改字节/新引用/跨attempt故障注入及新目录回滚验收 |

不要一次并行改动所有因素再声称单一原因。每个候选固定相同输入/配置、同期B/C或C/D三次顺序交替，记录真实生产时长、完整消费/排空、心跳与原始trace；保持180/422秒保护限时。优化后仍超时就报告截尾，若需更长诊断窗口须另行预先冻结新实验配置，不能延长原轮次。正确性必须完整通过，否则更快也不评可用。partial计划/发布语义单独立项，不能通过把partial改complete掩盖。

后续真正修改核心持久化/恢复语义，按Strict安排独立审查、完整目录新副本回滚、提交/同步失败及中止故障验证。真实模型、embedding、数据库与部署/代理/浏览器集成另列预算及授权，**不继承任何历史实验额度**；本轮没有发生此类调用。

## 未确认假设与未运行项

GIL/CPU饱和、磁盘同步延迟、重复公开投影对锁的各自因果贡献未独立消融；低速B末轮33秒拖尾原因未定位。没有完整C/D排空和正式全量接收哈希，故两个相对时间门槛无法判定。P5/P6历史读取总字节计数缺失，不能补写为实测。

冷缓存、慢磁盘、其他/跨文件系统、新多层父目录同步、断电持久性、多后端进程、真实模型/检索/数据库/公网代理/浏览器全链路、生产长期负载均未验收。独立离线适配器和本地HTTP结果不能替代真实集成；所有数字是warm-cache单机WSL下描述性结果，三轮不声称统计显著。

## 证据、失败、复现与收尾

只交付本 report.md 作为P9报告，配合冻结config、45个实际轮次的summary和原始证据索引trace.json；不为每个步骤追加报告。trace.json保存原始trace路径/大小/SHA256、输入及源summary哈希、配对差原始行、截尾/缺失清单及既有失败文件索引。原trace保留在原目录，未删除或改写；索引不是替代原trace，临时目录若被清理就缺少原始复验依据，不能称证据完整。正式原始trace当前均存在；P4未记录心跳属于未采集，不伪造成零。P4 minimal未采完整成本span、P5没有细分成本span、P6只有五类选定成本边界；文件存在不代表每项指标均有trace。

P2/P4的导入期探针失败、P5支持脚本失败、P6派生脚本修正与P8首次异常断言错误仍保留，P8失败日志另有仓库副本。未采集的历史现场堆栈/完整计数明确记缺失；保护超时不删除、不算成功。P7/P8的既有完整证据由其config哈希复核，P1原始文件/业务pins初末验证保持，无新增外部尝试、模型/embedding/数据库或外网调用。进程防护非OS沙箱；不宣称本轮重新执行了历史端到端。

复现本次相同数据归纳（先保留本轮目录，或在conclude.py为HERE指定另一个新输出目录，复制冻结config/config.sha256）：

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python plan/archive/perf-p9/conclude.py
.venv/bin/python -m unittest discover -s plan/archive/perf-p9 -p 'test_*.py' -v
```

同输入重新做端到端实验须使用原p4.py、p5.py、p6.py的drive入口，它们创建新runs目录；先核验P3固定片段、seed、脚本及业务pins，相同配置和同步步骤，禁止覆盖历史目录。原入口与哈希见trace.json.sources和各p4/p5/p6-config；本报告提供重算路径，不承诺系统调度/磁盘波动下复跑出相同数值。

本轮只做阈值归纳、自检与针对分类逻辑的边界测试，没有重跑全量pytest/前端/真实服务。默认check结果和验证日志见validation.log（如仍由既有数据空白阻断则不能称check通过）。HANDOFF/PROGRESS更新；没有长期生效决策或业务功能状态变化，features/DECISIONS不变，未提交/推送。
'''
    (HERE/'report.md').write_text(s)
if __name__=='__main__':main()
