import sys, glob, json, collections, math
from pathlib import Path
sys.path.insert(0,'/Users/ww/Project/poly_weather/scripts')
import target_first_buy_copy_oos as fb
import target_fill_copy_backtest as tfc
import target_dynamic_maker_replay as tdm
import target_queue_maker_replay as tq
import fill_model as fm

START='2026-10-27'; END='2026-11-03'
activity_paths=sorted(glob.glob('/Users/ww/Project/poly_weather/data/activity_windows/*.jsonl')) + sorted(glob.glob('/Users/ww/Project/poly_weather/data/research/target_live_activity_2026-10-26_11-04/*.jsonl'))
buys=fb.collect_target_buys(activity_paths,start_date=START,end_date=END)
by_event=collections.defaultdict(list)
for r in buys: by_event[r['event']].append(r)
first={e:min(rows,key=lambda r:r['signal_ts']) for e,rows in by_event.items()}
markets=fb.load_markets(['/Users/ww/Project/poly_weather/data/tape/universe.json','/Users/ww/Project/poly_weather/data/tape/universe_old.json'],'/Users/ww/Project/poly_weather/data/tape/universe_hist.jsonl',wanted_events=set(first))
print('events',len(first),'markets',len(markets),'buys',len(buys))
# build placeholder book requests
reqs=[]
for event,t0row in first.items():
    ms=markets.get(event) or []
    if len(ms)<2: continue
    for m in ms:
        reqs.append({'event':event,'cond':m['conditionId'].lower(),'side':'yes','signal_ts':t0row['signal_ts'],'exec_ts':t0row['signal_ts']+30,'target_size':5.0,'markets':ms})
attached=tfc.load_book_at_requests(reqs,'/Users/ww/Project/poly_weather/data/tape/books.jsonl','/Users/ww/Project/poly_weather/data/tape/books_empty.jsonl',max_age=300,selection='latest_before')
by_event_books=collections.defaultdict(dict)
for r in attached:
    if r.get('book'): by_event_books[r['event']][r['cond']]=r['book']
# select contiguous top 5
selected={}
for event,t0row in first.items():
    ms=markets.get(event) or []
    if len(ms)<2: continue
    k=min(5,len(ms))
    best=None
    for i in range(0,len(ms)-k+1):
        window=ms[i:i+k]
        books=[by_event_books[event].get(m['conditionId'].lower()) for m in window]
        if any(not b for b in books): continue
        mids=[]
        ok=True
        for b in books:
            yb=tfc._finite(b.get('yes_bid')); ya=tfc._finite(b.get('yes_ask'))
            if yb is None or ya is None or yb<=0 or ya<=0 or yb>=ya: ok=False; break
            mids.append((yb+ya)/2)
        if not ok: continue
        score=sum(mids)
        if best is None or score>best[0]: best=(score,window,books,mids)
    if best: selected[event]=(t0row,best[1],best[2],best[3])
print('selected events',len(selected),'selected conds',sum(len(v[1]) for v in selected.values()))
# windows for selected conds
windows={}
for event,(t0row,ms,books,mids) in selected.items():
    start=t0row['signal_ts']+30; end=start+28800
    for m in ms: windows[m['conditionId'].lower()]=(start,end)
book_rows,total_books=tdm.load_book_rows('/Users/ww/Project/poly_weather/data/tape/books.jsonl','/Users/ww/Project/poly_weather/data/tape/books_empty.jsonl',windows,max_age=300)
asset_map=fm.asset_map(('/Users/ww/Project/poly_weather/data/tape/universe.json','/Users/ww/Project/poly_weather/data/tape/universe_hist.jsonl','/Users/ww/Project/poly_weather/data/tape/universe_old.json'),strict=True)
print('book rows',total_books)
print_rows,total_prints=tdm.load_print_rows(['/Users/ww/Project/poly_weather/data/tape/gt.jsonl','/Users/ww/Project/poly_weather/data/tape/trades.jsonl'],asset_map,windows)
print('print rows',total_prints)
outcomes=tfc.load_outcomes('/Users/ww/Project/poly_weather/data/settled_cache.json')
results=[]; quote_requests=0; quote_updates=0; total_fills=0
for event,(t0row,ms,books,mids) in sorted(selected.items()):
    fill_reqs=[]; cond_fills=0; quote_updates=0
    for m,b in zip(ms,books):
        cond=m['conditionId'].lower(); start=t0row['signal_ts']+30; end=start+28800
        sim=tq.simulate_condition_quotes_fifo(cond=cond,start_ts=start,end_ts=end,initial_book=b,book_rows=book_rows.get(cond,[]),prints=print_rows.get(cond,[]),quote_size=5.0)
        quote_updates+=sim['quote_updates']; quote_requests+=2
        for f in sim['fills']:
            cond_fills+=1
            fill_reqs.append({'event':event,'cond':cond,'side':f['side'],'target_size':f['size'],'signal_ts':t0row['signal_ts'],'exec_ts':f['ts'],'fill_ts':f['ts'],'fill_price':f['price'],'fill_size':f['size'],'book':b})
    total_fills+=cond_fills
    res=tfc.simulate_event(event,fill_reqs,ms,outcomes,copy_fraction=1.0,extra_ticks=0.0,fee_per_share=0.0,min_conversion_amount=0.01,max_slippage=None,require_precomputed_fill=True)
    results.append(res)
agg=tfc.aggregate(results)
agg['source_events']=len(selected); agg['selected_conditions']=sum(len(v[1]) for v in selected.values()); agg['quote_requests']=quote_requests; agg['quote_updates']=quote_updates; agg['fills']=total_fills
print(json.dumps(agg,indent=2,default=str))
print('sample events',[(e,len(v[1]),v[3]) for e,v in list(selected.items())[:3]])
