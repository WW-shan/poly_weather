import sys,glob,json,collections,math
from pathlib import Path
sys.path.insert(0,'/Users/ww/Project/poly_weather/scripts')
import target_first_buy_copy_oos as fb
import target_fill_copy_backtest as tfc
import fill_model as fm
START=sys.argv[1]; END=sys.argv[2]; EDGE=float(sys.argv[3]) if len(sys.argv)>3 else .01
live=sorted(glob.glob('/Users/ww/Project/poly_weather/data/research/target_live_activity_2026-10-26_11-04/*.jsonl'))
paths=sorted(glob.glob('/Users/ww/Project/poly_weather/data/activity_windows/*.jsonl'))+live
first=fb.collect_target_first_buys(paths,start_date=START,end_date=END)
markets=fb.load_markets(['/Users/ww/Project/poly_weather/data/tape/universe.json','/Users/ww/Project/poly_weather/data/tape/universe_old.json'],'/Users/ww/Project/poly_weather/data/tape/universe_hist.jsonl',wanted_events={r['event'] for r in first})
reqs=fb.attach_markets(first,markets,delay_seconds=30)
print('first',len(first),'mapped',len(reqs),'events',len({r['event'] for r in reqs}))
reqs=tfc.load_book_at_requests(reqs,'/Users/ww/Project/poly_weather/data/tape/books.jsonl','/Users/ww/Project/poly_weather/data/tape/books_empty.jsonl',max_age=300)
# Build two target-price pair quotes per condition.
out=[]
for r in reqs:
 b=r.get('book')
 if not isinstance(b,dict): continue
 side=r['side']; other='no' if side=='yes' else 'yes'; p=float(r['signal_price'])
 same_ask=tfc._finite(b.get(f'{side}_ask'))
 opp_ask=tfc._finite(b.get(f'{other}_ask'))
 if same_ask is None or opp_ask is None: continue
 if not (0<p<same_ask-1e-9): continue
 q_opp=1.0-p-EDGE
 if not (0<q_opp<opp_ask-1e-9): continue
 for s,q in ((side,p),(other,q_opp)):
  out.append({**r,'side':s,'quote_price':q,'target_size':float(r['target_size'])})
print('quote requests',len(out),'conditions',len(reqs))
prints=fm.load_prints('/Users/ww/Project/poly_weather/data/tape/gt.jsonl','/Users/ww/Project/poly_weather/data/tape/trades.jsonl',strict=True)
amap=fm.asset_map(('/Users/ww/Project/poly_weather/data/tape/universe.json','/Users/ww/Project/poly_weather/data/tape/universe_hist.jsonl','/Users/ww/Project/poly_weather/data/tape/universe_old.json'),strict=True)
matched=tfc.match_maker_fills(out,prints,amap,fill_fraction=.25,max_wait=28800,extra_ticks=0)
outcomes=tfc.load_outcomes('/Users/ww/Project/poly_weather/data/settled_cache.json')
by_event=collections.defaultdict(list); mk={}
for r in matched:
 by_event[r['event']].append(r); mk[r['event']]=r['markets']
results=[]
for e,rs in sorted(by_event.items()):
 results.append(tfc.simulate_event(e,rs,mk[e],outcomes,copy_fraction=1.0,extra_ticks=0.0,fee_per_share=0.0,min_conversion_amount=.01,max_slippage=None,require_precomputed_fill=True))
s=tfc.aggregate(results)
s['quote_requests']=len(out); s['matched_quotes']=sum(r.get('book') is not None for r in matched); s['conditions']=len(reqs)
print(json.dumps(s,indent=2,default=str))
print('fills',s['fills'],'shares',s['buy_shares'],'net',s['net_worst'],'unit',s['unit_edge'],'ci',s['bootstrap_95_net'],'coverage',s['coverage'])
