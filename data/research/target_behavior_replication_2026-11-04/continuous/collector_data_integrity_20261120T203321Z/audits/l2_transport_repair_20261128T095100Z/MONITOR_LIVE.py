#!/usr/bin/env python3
import datetime,json,subprocess,time
from pathlib import Path
ROOT=Path('/Users/ww/Project/poly_weather')
AUDIT=ROOT/'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/l2_transport_repair_20261128T095100Z'
STATUS=ROOT/'data/lake/l2_status.json'
STATE=ROOT/'data/lake/STATE.json'
OUT=AUDIT/'LIVE_MONITOR_20261128T095600Z.jsonl'
SOCK='/var/run/clash-verge-service/users/501/verge-mihomo.sock'

def load(p):
 try:return json.loads(p.read_text())
 except Exception:return {}
def pids():
 try:
  out=subprocess.check_output(['pgrep','-P','8078'],text=True).split()
  return sorted(int(x) for x in out)
 except Exception:return []
def proxy_ws():
 try:
  raw=subprocess.check_output(['curl','-sS','--max-time','3','--unix-socket',SOCK,'http://localhost/connections'],text=True,timeout=5)
  data=json.loads(raw); rows=[r for r in data.get('connections',[]) if (r.get('metadata') or {}).get('host')=='ws-subscriptions-clob.polymarket.com']
  return {'count':len(rows),'download':sum(int(r.get('download') or 0) for r in rows),'upload':sum(int(r.get('upload') or 0) for r in rows),'chains':sorted({tuple(r.get('chains') or []) for r in rows}),'connections':[{'sourcePort':(r.get('metadata') or {}).get('sourcePort'),'download':r.get('download'),'upload':r.get('upload'),'start':r.get('start')} for r in rows]}
 except Exception as e:return {'error':f'{type(e).__name__}: {e}'}

def compact(x):
 c=x.get('cache_stats') or {}
 return {'pid':x.get('pid'),'session_id':x.get('session_id'),'status':x.get('status'),'updated_at_utc':x.get('updated_at_utc'),'registered_tokens':x.get('registered_tokens'),'ready_tokens':x.get('ready_tokens'),'missing_token_count':x.get('missing_token_count'),'missing_fee_schedule_tokens':x.get('missing_fee_schedule_tokens'),'fee_schedule_status':x.get('fee_schedule_status'),'events_written':x.get('events_written'),'errors':x.get('errors'),'gaps':x.get('gaps'),'reconnects':x.get('reconnects'),'heartbeats_sent':x.get('heartbeats_sent'),'pongs_received':x.get('pongs_received'),'cache':{k:c.get(k) for k in ('invalidations','server_time_regressions','large_server_time_regressions','stale_changes','superseded_deltas','buffer_drops','repair_required_tokens','shard_generations')}}
initial=load(STATUS); sid=initial.get('session_id'); start=time.time(); last_proxy=None
with OUT.open('w') as f:
 i=0
 while time.time()-start < 3.2*3600:
  now=time.time(); l2=compact(load(STATUS)); st=load(STATE); px=proxy_ws()
  if last_proxy is not None and not px.get('error') and not last_proxy.get('error'):
   px['download_delta']=px.get('download',0)-last_proxy.get('download',0); px['upload_delta']=px.get('upload',0)-last_proxy.get('upload',0)
  last_proxy=px
  sources={k:{'status':v.get('status'),'age_seconds':v.get('age_seconds')} for k,v in (st.get('sources') or {}).items()}
  row={'sample':i,'ts_epoch':now,'ts_utc':datetime.datetime.fromtimestamp(now,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),'expected_session':sid,'l2':l2,'worker_pids':pids(),'sources':sources,'proxy_ws':px}
  f.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n');f.flush()
  if l2.get('session_id')!=sid: break
  if l2.get('status') not in {'running','starting','degraded','error'} and i>0: break
  i+=1; time.sleep(max(0,10-(time.time()-now)))
