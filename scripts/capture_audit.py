#!/usr/bin/env python3
"""Audit the recorder's non-weather trade capture rate (C1 step 2, §94 caveat).

The recorder polls the GLOBAL /trades feed (shallow window, ~1-3 min of
site-wide trades); per-market pulls via /trades?market=<cond> are a proper
ground truth.  For each non-weather tracked market this tool pulls its trades
since a cutoff and counts how many are present in nonweather_trades.jsonl.

Known asymmetry: the recorder only started writing that file at 01:11 CST and
the flush fix landed ~01:18 -- use --since to start after the fix.

Run: python3 scripts/capture_audit.py [--since 01:20] [--limit 200]
"""
import os, sys, json, time, argparse, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pmlib import fetch

UNI = 'data/tape/nonweather_universe.json'
TAPE = 'data/tape/nonweather_trades.jsonl'


def dedup_key(t):
    # Distinct wallets can execute the same economic print at the same second.
    # Dropping wallet here undercounted captured trades and overstated misses.
    return (int(t.get('timestamp') or t.get('ts') or 0), t.get('asset'),
            float(t.get('price') or 0), float(t.get('size') or 0),
            str(t.get('side') or '').upper(),
            str(t.get('wallet') or t.get('proxyWallet') or '').lower())


def captured_keys(path=TAPE):
    keys = set()
    if not os.path.exists(path):
        return keys
    for line in open(path):
        try:
            keys.add(dedup_key(json.loads(line)))
        except Exception:
            continue
    return keys


def ground_truth(cond, since, limit=500, max_pages=21):
    rows, seen = [], set()
    for page in range(max_pages):
        d = fetch(
            f"https://data-api.polymarket.com/trades?market={cond}"
            f"&limit={limit}&offset={page * limit}", force=True)
        if d is None:
            raise RuntimeError(f'ground truth fetch failed for {cond} page {page}')
        if not isinstance(d, list):
            raise RuntimeError(
                f'ground truth returned {type(d).__name__} for {cond} page {page}')
        for t in d:
            try:
                ts = int(t.get('timestamp') or t.get('ts') or 0)
            except (TypeError, ValueError, OverflowError):
                continue
            if ts < since:
                continue
            key = dedup_key(t)
            if key not in seen:
                seen.add(key)
                rows.append(t)
        if len(d) < limit:
            return rows
    raise RuntimeError(f'ground truth pagination exceeded for {cond}')


def audit(since, limit=200, min_notional=0.0):
    uni = json.load(open(UNI))
    caps = captured_keys()
    rows, tot_gt, tot_cap, miss_notional = [], 0, 0, 0.0
    for r in uni:
        gt = ground_truth(r['conditionId'], since, limit)
        if not gt:
            continue
        gt_keys = {dedup_key(t) for t in gt}
        got = sum(1 for k in gt_keys if k in caps)
        tot_gt += len(gt_keys); tot_cap += got
        miss = [t for t in gt if dedup_key(t) not in caps]
        mn = sum(float(t['price']) * float(t['size']) for t in miss)
        miss_notional += mn
        rows.append(dict(slug=r['slug'], n=len(gt_keys), got=got, missed=len(gt_keys) - got,
                         missed_notional=round(mn, 2)))
    return rows, tot_gt, tot_cap, miss_notional


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--since', default=None, help="HH:MM local (default: tape start)")
    ap.add_argument('--limit', type=int, default=500)
    a = ap.parse_args()
    if a.since:
        hh, mm = (int(x) for x in a.since.split(':'))
        now = datetime.datetime.now()
        since = int(now.replace(hour=hh, minute=mm, second=0, microsecond=0).timestamp())
    else:
        since = 0
    rows, tot_gt, tot_cap, miss_notional = audit(since, a.limit)
    rate = tot_cap / tot_gt if tot_gt else float('nan')
    print(f"non-weather trade capture audit   since {datetime.datetime.fromtimestamp(since)}")
    print(f"  ground truth (per-market pulls): {tot_gt} trades")
    print(f"  captured by recorder           : {tot_cap}  ({rate:.1%})")
    print(f"  missed notional                : ${miss_notional:.2f}")
    for r in sorted(rows, key=lambda x: x['n'], reverse=True)[:10]:
        print(f"  {r['slug'][:46]:<47} gt {r['n']:>3} got {r['got']:>3} "
              f"missed {r['missed']:>3} (${r['missed_notional']})")
    if not rows:
        print("  (no trades on tracked markets since the cutoff)")


if __name__ == '__main__':
    main()
