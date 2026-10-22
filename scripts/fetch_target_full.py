#!/usr/bin/env python3
"""Fetch the reference address's COMPLETE closed-position history.

The data-api /closed-positions endpoint returns max 50 rows/page and its
default ordering is unstable, so naive pagination silently drops records.
We pin sortBy=TIMESTAMP&sortDirection=DESC for a stable order, page to the end
in parallel, and de-duplicate by `asset` (a unique bucket-outcome token).

Usage: python3 scripts/fetch_target_full.py [--out data/target_closed.jsonl]
"""
import json, os, subprocess, sys, time, argparse
from concurrent.futures import ThreadPoolExecutor, as_completed

ADDR = '0x496f76BD5Cf4c2819C710aE90Ed1C84B2dc6FA5D'
PROXY = os.environ.get('PM_PROXY', 'socks5h://127.0.0.1:10808')
BASE = 'https://data-api.polymarket.com'
LIMIT = 50


def curl_json(url, timeout=45, retries=4):
    for i in range(retries):
        r = subprocess.run(['curl', '-sL', '--max-time', str(timeout), '--proxy', PROXY, url],
                           capture_output=True, text=True)
        try:
            return json.loads(r.stdout)
        except Exception:
            time.sleep(1.0 + i)
    return None


def closed_page(off):
    url = (f'{BASE}/closed-positions?user={ADDR}&limit={LIMIT}&offset={off}'
           f'&sortBy=TIMESTAMP&sortDirection=DESC')
    return curl_json(url)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default='data/target_closed.jsonl')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--max-offset', type=int, default=80000)
    a = ap.parse_args()

    # discover end by doubling probe on the pinned sort
    end = None
    for off in range(56000, a.max_offset + 1, 2000):
        d = closed_page(off)
        if isinstance(d, list) and len(d) == 0:
            end = off
            break
    if end is None:
        print('could not find end; defaulting', a.max_offset); end = a.max_offset
    print(f'probing end at offset {end}')

    offsets = list(range(0, end, LIMIT))
    seen, rows, failed = set(), [], []
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        futs = {ex.submit(closed_page, off): off for off in offsets}
        done = 0
        for fut in as_completed(futs):
            off = futs[fut]; done += 1
            d = fut.result()
            if not isinstance(d, list):
                failed.append(off); continue
            for r in d:
                if not isinstance(r, dict):
                    continue
                aid = r.get('asset')
                if not aid or aid in seen:
                    continue
                seen.add(aid); rows.append(r)
            if done % 100 == 0:
                print(f'  {done}/{len(offsets)} pages, {len(rows)} unique, {time.time()-t0:.0f}s', flush=True)
    # Retry failed pages sequentially.  Do not silently accept a partial book:
    # the earlier naive pagination bug omitted $254K of losing positions.
    still_failed = []
    for off in failed:
        d = None
        for attempt in range(4):
            d = closed_page(off)
            if isinstance(d, list):
                break
            time.sleep(1 + attempt)
        if not isinstance(d, list):
            still_failed.append(off)
            continue
        for r in d:
            aid = r.get('asset')
            if aid and aid not in seen:
                seen.add(aid); rows.append(r)
    with open(a.out, 'w') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
    print(f'wrote {len(rows)} unique closed positions -> {a.out}  '
          f'({time.time()-t0:.0f}s, retried={len(failed)}, still_failed={len(still_failed)})')
    if still_failed:
        print('incomplete closed history; failed offsets:', still_failed[:20])
        raise SystemExit(2)


if __name__ == '__main__':
    main()
