#!/usr/bin/env python3
"""Fetch open positions from both size extremes (API caps offset at 10,000).

The /positions endpoint is sorted by TOKENS desc by default and hard-caps the
offset at 10,000, so a single pass only sees the 10,500 LARGEST positions.
Fetching TOKENS ASC and TOKENS DESC separately and unioning by `asset` recovers
the smallest positions too. If the two sets do not overlap the middle band is
still missing and is reported as such.
"""
import json, os, subprocess, time, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
ADDR='0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY=os.environ.get('PM_PROXY','socks5h://127.0.0.1:10808')
BASE='https://data-api.polymarket.com'
def curl_json(u,t=45,retries=4):
    for i in range(retries):
        r=subprocess.run(['curl','-sL','--max-time',str(t),'--proxy',PROXY,u],capture_output=True,text=True)
        try: return json.loads(r.stdout)
        except Exception: time.sleep(1+i)
    return None
def page(sort,off):
    return curl_json(f'{BASE}/positions?user={ADDR}&sizeThreshold=0&limit=500&offset={off}&sortBy=TOKENS&sortDirection={sort}')
def fetch_sort(sort,workers=5):
    seen={}
    offs=list(range(0,10500,500))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs={ex.submit(page,sort,o):o for o in offs}
        for fut in as_completed(futs):
            d=fut.result()
            if isinstance(d,list):
                for r in d:
                    a=r.get('asset')
                    if a and a not in seen: seen[a]=r
    return seen
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default='data/target_open.jsonl'); a=ap.parse_args()
    up=fetch_sort('ASC'); dn=fetch_sort('DESC')
    print(f'ASC unique {len(up)}, DESC unique {len(dn)}, overlap {len(set(up)&set(dn))}')
    allm=dict(dn); allm.update(up)
    print(f'union unique {len(allm)}  (if < 21000 the middle band may be missing)')
    with open(a.out,'w') as f:
        for r in allm.values(): f.write(json.dumps(r,ensure_ascii=False)+'\n')
    print('wrote',a.out)
if __name__=='__main__': main()
