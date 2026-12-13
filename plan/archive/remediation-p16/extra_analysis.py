from pathlib import Path
import json,hashlib,statistics,sys
r=Path(sys.argv[1]);s=json.loads((r/'summary.json').read_text())
def stat(v):
 z=sorted(v);return {'n':len(z),'median_ms':statistics.median(z),'p95_ms':z[min(len(z)-1,int(.95*len(z)))],'max_ms':max(z)} if z else {'n':0}
for label in ['C','D']:
 case=r/label;t=[json.loads(l)for l in (case/'trace.jsonl').read_text().splitlines()];c=s['cases'][label]
 callbacks=[x for x in t if x['event']=='callback_enter'];sinks=[x for x in t if x['event']=='sink_enter'];wait=[];position=0
 for sink in sinks:
  n=0
  while n<sink['chars']:
   raw=callbacks[position];n+=raw['chars'];position+=1;wait.append((sink['at_ns']-raw['at_ns'])/1e6)
  assert n==sink['chars']
 assert position==len(callbacks)
 c['callback_to_sink']=stat(wait)
 sends={x['body_sha256']:x['at_ns'] for x in t if x['event']=='sse_send'and x['path'].endswith('/events')}
 group=[];timings=[]
 for row in json.loads((case/'http.json').read_text()):
  if row['line']:group.append(row['line'])
  elif group:
   h=hashlib.sha256(('\n'.join(group)+'\n\n').encode()).hexdigest();group=[]
   if h in sends:timings.append((row['at_ns']+c['parent_clock']['before']['offset_ms']*1e6-sends[h])/1e6)
 c['sse_send_to_http_parse']=stat(timings)
physical=[json.loads(l)for l in (r/'physical-calls.jsonl').read_text().splitlines()];usage={x['id']:x['usage']for x in physical if x['event']=='usage'and isinstance(x.get('usage'),dict)}
for label in ['C','D']:
 for x in [json.loads(l)for l in (r/label/'trace.jsonl').read_text().splitlines()]:
  if x['event']=='provider_line'and x['line'].startswith('data:')and x['line'][5:].strip()!='[DONE]':
   y=json.loads(x['line'][5:]);
   if y.get('usage'):usage[x['id']]=y['usage']
s['budget']['response_usage_records']=len(usage);s['budget']['reported_total_tokens']=sum(u.get('total_tokens',0)for u in usage.values());s['budget']['reported_prompt_tokens']=sum(u.get('prompt_tokens',0)for u in usage.values());s['budget']['reported_completion_tokens']=sum(u.get('completion_tokens',0)for u in usage.values())
(r/'summary-v2.json').open('x').write(json.dumps(s,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({k:s[k]for k in ['budget']},ensure_ascii=False));print({label:{k:s['cases'][label][k]for k in ['callback_to_sink','sse_send_to_http_parse']}for label in ['C','D']})
