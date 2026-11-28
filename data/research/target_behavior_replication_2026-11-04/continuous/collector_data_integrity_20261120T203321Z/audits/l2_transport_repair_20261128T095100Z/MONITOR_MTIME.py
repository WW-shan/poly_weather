#!/usr/bin/env python3
import json,time,datetime
from pathlib import Path
ROOT=Path('/Users/ww/Project/poly_weather')
AUDIT=ROOT/'data/research/target_behavior_replication_2026-11-04/continuous/collector_data_integrity_20261120T203321Z/audits/l2_transport_repair_20261128T095100Z'
P=ROOT/'data/lake/l2_status.json'; OUT=AUDIT/'LIVE_MTIME_MONITOR_20261128T100000Z.jsonl'
initial=json.loads(P.read_text()); sid=initial.get('session_id'); start=time.time(); last_mtime=None
with OUT.open('w') as f:
 i=0
 while time.time()-start < 3.2*3600:
  now=time.time()
  try: mtime=P.stat().st_mtime
  except OSError: mtime=None
  try:x=json.loads(P.read_text())
  except Exception:x={}
  row={'sample':i,'ts_epoch':now,'ts_utc':datetime.datetime.fromtimestamp(now,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),'expected_session':sid,'session_id':x.get('session_id'),'pid':x.get('pid'),'status':x.get('status'),'updated_at_epoch':x.get('updated_at_epoch'),'updated_at_utc':x.get('updated_at_utc'),'status_file_age_seconds':None if mtime is None else round(now-mtime,3),'mtime_delta_seconds':None if mtime is None or last_mtime is None else round(mtime-last_mtime,3),'events_written':x.get('events_written'),'heartbeats_sent':x.get('heartbeats_sent'),'errors':x.get('errors'),'gaps':x.get('gaps'),'reconnects':x.get('reconnects')}
  f.write(json.dumps(row,sort_keys=True,separators=(',',':'))+'\n'); f.flush(); last_mtime=mtime
  if x.get('session_id')!=sid: break
  i+=1; time.sleep(max(0,1-(time.time()-now)))
