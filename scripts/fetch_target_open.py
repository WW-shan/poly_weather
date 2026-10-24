#!/usr/bin/env python3
"""Fetch a complete open-position snapshot by unioning several sort orders.

The /positions endpoint caps each (sortBy, sortDirection) scan near 10,000
rows.  A single TOKENS scan therefore omits the middle of a 20k+ position
book.  Unioning independent sorts (CURRENT, INITIAL, TOKENS, ...) recovers the
middle; each sort is fetched in both directions and de-duplicated by `asset`.
The script prints per-sort additions so the caller can see when the union has
saturated.
"""
import json, os, subprocess, time, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
ADDR='0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY=os.environ.get('PM_PROXY','socks5h://127.0.0.1:10808')
BASE='https://data-api.polymarket.com'
SORTS=('CURRENT','INITIAL','TOKENS','CASHPNL','PERCENTPNL','PRICE',
       'AVGPRICE','TITLE','RESOLVING')
def curl_json(u,t=45,retries=4):
    for i in range(retries):
        r=subprocess.run(['curl','-sL','--max-time',str(t),'--proxy',PROXY,u],capture_output=True,text=True)
        try: return json.loads(r.stdout)
        except Exception: time.sleep(1+i)
    return None
def page(sort,direction,off):
    return curl_json(f'{BASE}/positions?user={ADDR}&sizeThreshold=0&limit=500'
                     f'&offset={off}&sortBy={sort}&sortDirection={direction}')
def fetch_sort(sort,workers=6):
    seen={}
    offs=list(range(0,10000,500))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs={ex.submit(page,sort,d,o):(d,o) for o in offs for d in ('ASC','DESC')}
        for fut in as_completed(futs):
            d=fut.result()
            if isinstance(d,list):
                for r in d:
                    a=r.get('asset')
                    if a and a not in seen: seen[a]=r
    return seen
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default='data/target_open.jsonl'); a=ap.parse_args()
    allm={}
    for sort in SORTS:
        got=fetch_sort(sort)
        new=len(set(got)-set(allm))
        allm.update(got)
        print(f'{sort:10} unique={len(got):6d}  added={new:4d}  union={len(allm):6d}',flush=True)
    print(f'union unique {len(allm)}  (saturated when later sorts add 0)')
    if len(allm) < 20000:
        print('WARNING: union is below the current ~21k book; inspect API/rate limits')
    with open(a.out,'w') as f:
        for asset in sorted(allm): f.write(json.dumps(allm[asset],ensure_ascii=False)+'\n')
    print('wrote',a.out)
if __name__=='__main__': main()
