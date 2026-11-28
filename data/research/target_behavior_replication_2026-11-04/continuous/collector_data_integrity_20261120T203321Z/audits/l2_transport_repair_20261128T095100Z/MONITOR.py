#!/usr/bin/env python3
import json,time,datetime,subprocess
from pathlib import Path
ROOT=Path('/Users/ww/Project/poly_weather')
AUDIT=ROOT/'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/l2_transport_repair_20261128T095100Z'
LIVE=ROOT/'data/lake/l2_status.json'
CAND=AUDIT/'CANDIDATE_DIRECT_15M/l2_status.json'
OUT=AUDIT/'CANDIDATE_DIRECT_15M/OBSERVATION.jsonl'
OUT.parent.mkdir(parents=True,exist_ok=True)

def load(p):
 try:return json.loads(p.read_text())
 except Exception:return {}

def compact(x):
 c=x.get('cache_stats') or {}
 return {'pid':x.get('pid'),'session_id':x.get('session_id'),'status':x.get('status'),'updated_at_utc':x.get('updated_at_utc'),'registered_tokens':x.get('registered_tokens'),'ready_tokens':x.get('ready_tokens'),'missing_token_count':x.get('missing_token_count'),'missing_fee_schedule_tokens':x.get('missing_fee_schedule_tokens'),'fee_schedule_status':x.get('fee_schedule_status'),'events_written':x.get('events_written'),'errors':x.get('errors'),'error_count':len(x.get('errors') or []),'gaps':x.get('gaps'),'reconnects':x.get('reconnects'),'parse_errors':x.get('parse_errors'),'persistence_errors':x.get('persistence_errors'),'heartbeats_sent':x.get('heartbeats_sent'),'pongs_received':x.get('pongs_received'),'cache':{k:c.get(k) for k in ('ready_tokens','registered_tokens','invalidations','server_time_regressions','large_server_time_regressions','stale_changes','superseded_deltas','buffer_drops','repair_required_tokens','shard_generations')},'shards':x.get('shards')}
start=time.time()
with OUT.open('w') as f:
 for i in range(96):
  now=time.time()
  row={'sample':i,'ts_epoch':now,'ts_utc':datetime.datetime.fromtimestamp(now,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),'live':compact(load(LIVE)),'candidate':compact(load(CAND))}
  f.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n');f.flush()
  if i<95:time.sleep(max(0,start+(i+1)*10-time.time()))
