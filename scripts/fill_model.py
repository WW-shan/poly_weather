#!/usr/bin/env python3
"""Estimate maker fill rates from the recorded tape, for several quoting styles.

A resting BID on token T at price y can be consumed two ways on Polymarket's
neg-risk books:

  direct      a taker SELLs T at price p, p <= y          (hits the bid)
  complement  a taker BUYs other(T) at price p, p >= 1-y  (operator mints a
              complete set against our bid; the taker pays p, we pay y,
              their sum >= 1 funds the mint)

The complement channel dominates the target desk's fills (~6:1 over direct),
so a model that only counts SELL prints undercounts fills badly.

Tape sources (merged, dedup'd):
  data/tape/gt.jsonl     per-market sweeps  -> complete
  data/tape/trades.jsonl global head polls   -> real-time supplement
Books: data/tape/books.jsonl (only books fetched while the recorder ran).

For each quoting style we replay every print against the last-known book and
count fills per bucket; r = P(both legs fill | at least one leg fills).
Break-even for the merge strategy is r = 1/3.
"""
import json, sys, os, statistics as st
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

TICK = 0.001

def load_prints(*paths, amap=None):
    """Merge tape sources without collapsing distinct-wallet collisions.

    The authoritative per-market sweeper keys prints by wallet because two
    different wallets can trade the same token, at the same second, price and
    size.  This loader used to omit wallet, silently dropping 3,474 such rows
    from the current tape (0.57% of unique prints).

    Sources are ordered by authority (gt.jsonl first, trades.jsonl second).  A
    later source is a supplement: if the authoritative source has any print at
    the same non-wallet key, the later row is ignored rather than double-counted
    when the two APIs disagree about the wallet field.
    """
    seen, authoritative_keys, out = set(), set(), []
    canon = amap if amap is not None else asset_map()
    for p in paths:
        if not os.path.exists(p):
            continue
        source_seen, source_keys = set(), set()
        for l in open(p):
            if not l.strip():
                continue
            t = json.loads(l)
            if 'asset' not in t or 'price' not in t:
                continue
            asset = str(t.get('asset') or '')
            x = canon.get(asset)
            if x:
                t = dict(t, cond=x[0])
            # Identity is the asset, not the caller-supplied condition.  The
            # same trade was written under two conditions by an old sweeper;
            # keeping cond in this key double-counted it.
            base = (t['ts'], asset, t['price'], t['size'], t['side'])
            key = base + (str(t.get('wallet') or '').lower(),)
            if key in source_seen:
                continue
            source_seen.add(key)
            if base in authoritative_keys:
                continue
            source_keys.add(base)
            out.append(t)
        authoritative_keys |= source_keys
    return out

def load_books(path='data/tape/books.jsonl'):
    if not os.path.exists(path): return []
    return [json.loads(l) for l in open(path) if l.strip()]

def asset_map(paths=('data/tape/universe.json','data/tape/universe_hist.jsonl',
                     'data/tape/universe_old.json')):
    """tokenId -> (conditionId, 'yes'|'no').  Built from every universe ever seen."""
    m = {}
    def add(rows):
        for r in rows:
            for leg in ('yes', 'no'):
                token = str(r.get(leg) or '')
                cond = str(r.get('conditionId') or '')
                if not token or not cond:
                    continue
                mapping = (cond, leg)
                previous = m.get(token)
                if previous is not None and previous != mapping:
                    raise ValueError(
                        f'asset token {token!r} maps to both {previous} and '
                        f'{mapping}; refusing ambiguous fill attribution')
                m[token] = mapping
    for p in paths:
        if not os.path.exists(p): continue
        if p.endswith('.jsonl'):
            for l in open(p):
                try:
                    rows = json.loads(l)['rows']
                except (json.JSONDecodeError, KeyError, TypeError):
                    continue
                add(rows)
        else:
            try:
                rows = json.load(open(p))
            except (OSError, json.JSONDecodeError):
                continue
            add(rows)
    return m

def quotable(yb, ya, nb, na, cfg):
    ymid, nmid = (yb+ya)/2, (nb+na)/2
    if abs(ymid + nmid - 1) > cfg['mid_tol']: return False
    if not (cfg['min_mid'] <= ymid <= cfg['max_mid']): return False
    if (ya-yb) > cfg['max_spread'] or (na-nb) > cfg['max_spread']: return False
    return True

CFG = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15)

def run(ticks=0, pair_window=3600, max_book_age=600, cfg=CFG, prints=None, books=None, amap=None, since=None, fav_frac=0.0, return_fills=False):
    ticks_ = ticks
    prints = prints if prints is not None else load_prints('data/tape/gt.jsonl','data/tape/trades.jsonl')
    books  = books  if books  is not None else load_books()
    amap   = amap   if amap   is not None else asset_map()
    if since:
        prints = [t for t in prints if t['ts'] >= since]
        books = [b for b in books if b['ts'] >= since]
    if not prints or not books: return None

    import bisect
    bk = sorted(books, key=lambda x: x['ts'])
    rows_by_cond = defaultdict(list)              # cond -> [book rows] (time-sorted)
    for b in bk:
        rows_by_cond[b['cond']].append(b)
    # tick size: prefer the row, then the universe table (old rows lack 'tick')
    uni_tick = {}
    for up in ('data/tape/universe.json',):
        try:
            for r in json.load(open(up)):
                uni_tick[r['conditionId']] = r.get('tick') or TICK
        except Exception: pass
    ticks = {c: (v[0].get('tick') or uni_tick.get(c) or TICK) for c, v in rows_by_cond.items()}
    cts = {c: [r['ts'] for r in v] for c, v in rows_by_cond.items()}

    def quote_price(b, which, tick):
        """Our resting bid on leg `which` (yes/no).  fav_frac>0 bids the
        favourite (bid>=0.5) leg a fraction of the way to its mid, matching
        shadow's --fav-improve-frac; the other leg stays at touch+ticks."""
        bid, ask = b[f'{which}_bid'], b[f'{which}_ask']
        if fav_frac > 0 and bid >= 0.5:
            mid = (bid + ask) / 2.0
            y = bid + fav_frac * max(0.0, mid - bid)
            y = min(y, ask - tick)
        else:
            y = bid + ticks_ * tick
        return round(max(bid, y), 4)

    def last_row(cond, t):
        v = rows_by_cond.get(cond); ts = cts.get(cond)
        if not v: return None
        i = bisect.bisect_right(ts, t) - 1
        if i < 0 or (t - v[i]['ts']) > max_book_age: return None
        return v[i]

    fills = defaultdict(list)      # (cond,leg) -> [(ts, px_we_pay, sz)]
    valid_ts = []                  # prints that had a usable book => measurable window
    for t in sorted(prints, key=lambda x: x['ts']):
        key = amap.get(t['asset'])
        if not key: continue
        cond, leg = key
        other = 'no' if leg == 'yes' else 'yes'
        b = last_row(cond, t['ts'])
        if not b: continue
        if not quotable(b['yes_bid'], b['yes_ask'], b['no_bid'], b['no_ask'], cfg): continue
        valid_ts.append(t['ts'])
        tk = ticks.get(cond) or TICK
        min_leg = float(cfg.get('min_leg_price') or 0.0)
        max_leg = float(cfg.get('max_leg_price') or 1.0)
        if t['side'] == 'SELL':
            # direct: our bid on the print's own token
            ymid = (float(b['yes_bid']) + float(b['yes_ask'])) / 2.0
            if leg == 'yes' and not (
                    float(cfg.get('min_yes_mid') or 0.0) <= ymid <=
                    float(cfg.get('max_yes_mid') or 1.0)):
                continue
            y = quote_price(b, leg, tk)
            if min_leg <= y <= max_leg and t['price'] <= y + 1e-9:
                fills[key].append((t['ts'], y, t['size']))
        else:
            # complement: our bid on the OTHER token, effective ask 1-y
            ymid = (float(b['yes_bid']) + float(b['yes_ask'])) / 2.0
            if other == 'yes' and not (
                    float(cfg.get('min_yes_mid') or 0.0) <= ymid <=
                    float(cfg.get('max_yes_mid') or 1.0)):
                continue
            y = quote_price(b, other, tk)
            if min_leg <= y <= max_leg and t['price'] >= (1 - y) - 1e-9:
                fills[(cond, other)].append((t['ts'], y, t['size']))

    # coverage = seconds during which we actually had a live book for a bucket
    cov = 0.0
    for c, rows in rows_by_cond.items():
        ts = sorted({r['ts'] for r in rows})
        for a2, b2 in zip(ts, ts[1:]):
            if b2 - a2 <= max_book_age: cov += b2 - a2
    span_h = max(cov / 3600.0, 1e-9)   # covered bucket-hours denominator
    buckets = set(rows_by_cond)
    n_buckets = len(buckets)
    n_fills = sum(len(v) for v in fills.values())
    shares  = sum(s for v in fills.values() for _, _, s in v)
    tmax = max(valid_ts) if valid_ts else 0.0
    both = one = 0
    both_m = one_m = 0                 # "mature" = first fill >= pair_window before tape end
    for cond in buckets:
        y = fills.get((cond,'yes'), []); n = fills.get((cond,'no'), [])
        if not y and not n: continue
        paired = bool(y and n and any(abs(a[0]-b[0]) <= pair_window for a in y for b in n))
        if paired: both += 1
        else: one += 1
        t_first = min(v[0] for v in (y + n))
        if tmax - t_first >= pair_window:          # bucket observed for a full window
            if paired: both_m += 1
            else: one_m += 1
    res = dict(span_h=span_h, buckets=n_buckets, fills=n_fills, shares=shares,
               fph=n_fills/span_h, sph=shares/span_h, tmax=tmax,
               both=both, one=one, r=both/(both+one) if (both+one) else 0.0,
               both_m=both_m, one_m=one_m,
               r_m=both_m/(both_m+one_m) if (both_m+one_m) else 0.0,
               med_size=st.median([s for v in fills.values() for _,_,s in v]) if fills else 0)
    if return_fills:
        res['fills_by_leg'] = fills
    return res

if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--all', action='store_true', help='also include the old lossy captures')
    ap.add_argument('--since', type=float, default=0, help='only prints after this unix ts')
    aa = ap.parse_args()
    src = ['data/tape/gt.jsonl','data/tape/trades.jsonl']
    if aa.all: src += ['data/tape/trades.old.jsonl','data/tape/trades.prev.old.jsonl']
    prints = load_prints(*src)
    since = aa.since or (min(t['ts'] for t in prints) if prints else 0)
    books  = load_books()
    amap   = asset_map()
    print(f"prints {len(prints)}   book snapshots {len(books)}   token map {len(amap)}")
    base = run(prints=prints, books=books, amap=amap, since=since)
    if not base:
        print("not enough tape data yet"); sys.exit(0)
    print(f"covered bucket-hours {base['span_h']:.2f}   buckets {base['buckets']}\n")
    print(f"{'style':<10}{'fills':>7}{'fills/bkt/h':>13}{'sh/bkt/h':>11}{'med size':>10}{'both':>6}{'one':>6}{'r':>8}")
    for nm, tk in (('join', 0), ('improve1', 1), ('improve2', 2)):
        r = run(ticks=tk, prints=prints, books=books, amap=amap, since=since)
        print(f"{nm:<10}{r['fills']:>7}{r['fph']:>13.3f}{r['sph']:>11.2f}{r['med_size']:>10.1f}"
              f"{r['both']:>6}{r['one']:>6}{r['r']:>8.3f}")
    print("\n== r vs pairing window (improve1) ==")
    print("  (r_all = every bucket with >=1 fill; r_mat = only buckets whose FIRST fill")
    print("   happened a full window before the tape ends, i.e. right-censoring removed)")
    print(f"{'window':>8}{'both':>7}{'one':>7}{'r_all':>8}{'both_m':>8}{'one_m':>7}{'r_mat':>8}")
    for w in (300, 900, 1800, 3600, 7200):
        rr = run(ticks=1, pair_window=w, prints=prints, books=books, amap=amap, since=since)
        print(f"{w/60:>7.0f}m{rr['both']:>7}{rr['one']:>7}{rr['r']:>8.3f}"
              f"{rr['both_m']:>8}{rr['one_m']:>7}{rr['r_m']:>8.3f}")
    print("\nbreak-even r = 0.333   (r saturates at the observation window length;")
    print(" the target desk's 0.46 is measured over 19h of quoting)")
