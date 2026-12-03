#!/usr/bin/env python3
"""Post-restart collector audit: bounded, read-only observation.

Run after a manual launchctl kickstart.  Captures process family, L2 status,
and 60 samples at 5s intervals; writes JSON artifacts.  Does not restart or
mutate the collector.
"""
import json, os, subprocess, time, datetime, statistics
from pathlib import Path

ROOT=Path('/Users/ww/Project/poly_weather')
OUT=Path(__file__).resolve().parent
status_path=ROOT/'data/lake/l2_status.json'
pid_path=ROOT/'data/lake/COLLECTOR.lock'

def ps_rows():
    raw=subprocess.check_output(['ps','-axo','pid,ppid,rss,etime,command'],text=True)
    rows=[]
    for line in raw.splitlines()[1:]:
        parts=line.split(None,4)
        if len(parts)!=5: continue
        pid,ppid,rss,etime,cmd=parts
        if (cmd.endswith('research_collector.py run') or 'research_collector.py run ' in cmd or
            'clob_l2_recorder.py' in cmd or 'scripts/recorder.py' in cmd or 'scripts/sweeper.py' in cmd):
            rows.append({'pid':int(pid),'ppid':int(ppid),'rss_kib':int(rss),
                         'etime':etime,'command':cmd})
    return rows

def read_json(path):
    try:return json.loads(path.read_text())
    except Exception as e:return {'_error':f'{type(e).__name__}: {e}'}

def main():
    started=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    samples=[]
    for i in range(60):
        now=time.time()
        st=read_json(status_path)
        rows=ps_rows()
        samples.append({'i':i,'at_epoch':now,'at_utc':datetime.datetime.fromtimestamp(now,datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
          'status':st,'processes':rows})
        time.sleep(5)
    # summarize without hiding anomalies
    fam={}
    for s in samples:
        for r in s['processes']:
            fam.setdefault(r['command'].split()[1] if len(r['command'].split())>1 else r['command'],[]).append(r['rss_kib'])
    summaries={}
    for k,v in fam.items():
        summaries[k]={'n':len(v),'min_kib':min(v),'max_kib':max(v),'median_kib':statistics.median(v),'pids':sorted({r['pid'] for s in samples for r in s['processes'] if (r['command'].split()[1] if len(r['command'].split())>1 else r['command'])==k})}
    sessions=[]
    for s in samples:
        x=s['status']
        sessions.append({'session_id':x.get('session_id'),'status':x.get('status'),'ready':x.get('ready_tokens'),'registered':x.get('registered_tokens'),'missing':x.get('missing_token_count'),'errors':x.get('errors'),'cache_stats':x.get('cache_stats'),'updated':x.get('updated_at_utc'),'age_s':round(s['at_epoch']-float(x.get('updated_at_epoch',0)),3) if isinstance(x.get('updated_at_epoch'),(int,float)) else None})
    result={'schema':'collector_rollout_soak_v1','started_at_utc':started,'finished_at_utc':datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),'samples':samples,'summary':{'sample_count':len(samples),'pid_stable_by_command':{k:v for k,v in summaries.items()},'l2_sessions':sessions,'all_ready':bool(sessions) and sessions[-1]['ready']==sessions[-1]['registered'],'zero_errors':all(not x['errors'] for x in sessions),'zero_missing':all(x['missing']==0 for x in sessions),'zero_drops':all(x.get('cache_stats',{}).get('buffer_drops',0)==0 for x in sessions),'saw_transient_missing':any(x['missing']!=0 for x in sessions),'terminal':sessions[-1] if sessions else None}}
    (OUT/'soak_post_rollout.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps(result['summary'],indent=2,sort_keys=True))
    # shell-safe evidence copies
    (OUT/'status_first.json').write_text(json.dumps(samples[0]['status'],indent=2,sort_keys=True)+'\n')
    (OUT/'status_last.json').write_text(json.dumps(samples[-1]['status'],indent=2,sort_keys=True)+'\n')
    return 0 if (result['summary']['all_ready'] and result['summary']['zero_errors'] and result['summary']['zero_missing'] and result['summary']['zero_drops']) else 2
if __name__=='__main__':
    raise SystemExit(main())
