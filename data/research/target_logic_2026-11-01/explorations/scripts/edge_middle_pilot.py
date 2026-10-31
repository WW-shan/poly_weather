import sys,json,collections,statistics,random
sys.path.insert(0,'scripts')
import event_range_pair_pilot as p
import fill_model as fm
events=p.load_event_catalogs()
conditions={m['cond'] for e in events for m in e['markets']}
print('loading books...',flush=True)
series,times=p.load_book_series(conditions)
selected_events=[]
for e in events:
 dt=e['end_ts']-30*3600
 sel=p.select_range(e,series,times,dt,5,0.70,3600)
 if sel is not None: selected_events.append((e,sel))
print('eligible',len(selected_events),flush=True)
conds={m['cond'] for e,s in selected_events for m in s['selected']}
since=min(e['end_ts']-72*3600 for e,s in selected_events); until=max(e['end_ts'] for e,s in selected_events)
prints=p.load_prints_for_conditions(conds,since,until)
print('prints',len(prints),flush=True)
asset_map=fm.asset_map(); settled=json.load(open('data/settled_cache.json'))
def run(name,keep_positions):
 results=[]
 for e,sel in selected_events:
  chosen=[m for i,m in enumerate(sel['selected']) if i in keep_positions]
  if not chosen: continue
  sub=dict(sel); sub['selected']=chosen
  r=p.simulate_event(e,sub,series,times,prints,settled,asset_map,size_shares=5,pair_cap=1.0,min_pair_edge=0.01,event_cap=20.0,max_book_age=300.0)
  results.append(r)
 a=p.aggregate(results)
 print('\n',name,json.dumps(a,indent=2))
 print('events',len(results),'fills',a['fills'],'net',a['net_pnl'],'lock',a['merge_lock'],'resid',a['residual_pnl'])
 print('top5',a['top5_event_share'])
for name,ps in [('edges',{0,4}),('middle3',{1,2,3}),('top_edge',{4}),('bottom_edge',{0})]:
 run(name,ps)
