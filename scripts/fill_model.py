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
import bisect, json, math, sys, os, statistics as st
from collections import defaultdict
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib
import book_tape

TICK = 0.001

def load_prints(*paths, amap=None, strict=False):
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
        for lineno, t in pmlib.iter_jsonl(p, strict=strict, require_object=True):
            try:
                ts = float(t['ts'])
                price = float(t['price'])
                size = float(t['size'])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                if strict:
                    raise ValueError(f'{p}:{lineno}: malformed print') from exc
                continue
            side = str(t.get('side') or '').upper()
            if (not math.isfinite(ts) or ts <= 0
                    or not math.isfinite(price) or not 0.0 <= price <= 1.0
                    or not math.isfinite(size) or size <= 0
                    or side not in ('BUY', 'SELL')):
                if strict:
                    raise ValueError(f'{p}:{lineno}: invalid print')
                continue
            asset = str(t.get('asset') or '')
            if not asset:
                if strict:
                    raise ValueError(f'{p}:{lineno}: print lacks asset')
                continue
            x = canon.get(asset)
            if x:
                t = dict(t, cond=x[0])
            t = dict(t, ts=ts, price=price, size=size, side=side)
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

def load_books(path='data/tape/books.jsonl', empty_path=None, strict=True):
    """Load numeric books plus tombstone rows from the conventional sidecar."""
    out = []
    for source, lineno, b in book_tape.iter_rows(
            path, empty_path=empty_path, strict=strict):
        try:
            cond = str(b.get('cond') or '')
            ts = float(b.get('ts'))
            if b.get('empty') is True:
                if not cond or not math.isfinite(ts) or ts <= 0:
                    raise ValueError('invalid empty-book row')
                out.append(dict(b, cond=cond, ts=ts))
                continue
            prices = tuple(float(b[k]) for k in
                           ('yes_bid', 'yes_ask', 'no_bid', 'no_ask'))
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            if strict:
                raise ValueError(f'{source}:{lineno}: malformed book') from exc
            continue
        if (not cond or not math.isfinite(ts) or ts <= 0
                or any(not math.isfinite(p) or not 0.0 <= p <= 1.0
                       for p in prices)
                or prices[0] > prices[1] or prices[2] > prices[3]):
            if strict:
                raise ValueError(f'{source}:{lineno}: invalid book')
            continue
        row = dict(b, cond=cond, ts=ts,
                   yes_bid=prices[0], yes_ask=prices[1],
                   no_bid=prices[2], no_ask=prices[3])
        if b.get('tick') is not None:
            try:
                tick = float(b['tick'])
            except (TypeError, ValueError, OverflowError) as exc:
                if strict:
                    raise ValueError(f'{source}:{lineno}: bad book tick') from exc
                continue
            if not math.isfinite(tick) or tick <= 0:
                if strict:
                    raise ValueError(f'{source}:{lineno}: bad book tick')
                continue
            row['tick'] = tick
        out.append(row)
    return out

def asset_map(paths=('data/tape/universe.json','data/tape/universe_hist.jsonl',
                     'data/tape/universe_old.json'), strict=True):
    """tokenId -> (conditionId, 'yes'|'no').  Built from every universe ever seen."""
    m = {}
    def add(rows):
        for r in rows:
            if not isinstance(r, dict):
                if strict:
                    raise ValueError('universe row is not an object')
                continue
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
            for lineno, d in pmlib.iter_jsonl(p, strict=strict,
                                              require_object=True):
                rows = d.get('rows')
                if not isinstance(rows, list):
                    if strict:
                        raise ValueError(
                            f'{p}:{lineno}: universe rows is not a list')
                    continue
                add(rows)
        else:
            try:
                rows = pmlib.load_json_strict(p)
            except (OSError, ValueError) as exc:
                if strict:
                    raise ValueError(f'{p}: unreadable universe file') from exc
                continue
            if isinstance(rows, dict):
                rows = rows.get('rows')
            if not isinstance(rows, list):
                if strict:
                    raise ValueError(f'{p}: universe root is not a list')
                continue
            add(rows)
    return m


_TICK_HIST_CACHE = {}


def load_tick_history(path='data/tape/universe_hist.jsonl', strict=True):
    """Causal condition -> sorted [(snapshot_ts, tick), ...]."""
    try:
        stat = os.stat(path)
    except OSError:
        return {}
    key = (os.path.abspath(path), stat.st_mtime_ns, stat.st_size)
    cached = _TICK_HIST_CACHE.get(key)
    if cached is not None:
        return cached
    out = defaultdict(list)
    for lineno, d in pmlib.iter_jsonl(path, strict=strict, require_object=True):
        rows = d.get('rows')
        if not isinstance(rows, list):
            if strict:
                raise ValueError(f'{path}:{lineno}: universe rows is not a list')
            continue
        try:
            ts = int(d.get('ts'))
        except (TypeError, ValueError, OverflowError) as exc:
            if strict:
                raise ValueError(f'{path}:{lineno}: bad snapshot ts') from exc
            continue
        if ts <= 0:
            if strict:
                raise ValueError(f'{path}:{lineno}: non-positive snapshot ts')
            continue
        for r in rows:
            if not isinstance(r, dict):
                if strict:
                    raise ValueError(f'{path}:{lineno}: universe row is not an object')
                continue
            cond = r.get('conditionId')
            if not cond or r.get('tick') is None:
                continue
            try:
                tick = float(r['tick'])
            except (TypeError, ValueError, OverflowError) as exc:
                if strict:
                    raise ValueError(f'{path}:{lineno}: bad tick for {cond}') from exc
                continue
            if not math.isfinite(tick) or tick <= 0:
                if strict:
                    raise ValueError(f'{path}:{lineno}: bad tick for {cond}')
                continue
            out[cond].append((ts, tick))
    for cond in out:
        out[cond].sort()
    result = dict(out)
    _TICK_HIST_CACHE.clear()
    _TICK_HIST_CACHE[key] = result
    return result


def tick_at(tick_hist, cond, ts, default=TICK):
    """Last observed tick at/before ``ts``; unknown is not future information."""
    arr = (tick_hist or {}).get(cond) or []
    i = bisect.bisect_right(arr, (float(ts), float('inf'))) - 1
    return arr[i][1] if i >= 0 else float(default)

def quotable(yb, ya, nb, na, cfg):
    ymid, nmid = (yb+ya)/2, (nb+na)/2
    if abs(ymid + nmid - 1) > cfg['mid_tol']: return False
    if not (cfg['min_mid'] <= ymid <= cfg['max_mid']): return False
    if (ya-yb) > cfg['max_spread'] or (na-nb) > cfg['max_spread']: return False
    return True

CFG = dict(mid_tol=0.02, min_mid=0.03, max_mid=0.97, max_spread=0.15)

def run(ticks=0, pair_window=3600, max_book_age=600, cfg=CFG, prints=None,
        books=None, amap=None, since=None, fav_frac=0.0, return_fills=False,
        tick_hist=None):
    ticks_ = ticks
    prints = (prints if prints is not None else
              load_prints('data/tape/gt.jsonl', 'data/tape/trades.jsonl',
                          strict=True))
    books  = books  if books  is not None else load_books()
    amap   = amap   if amap   is not None else asset_map()
    tick_hist = (tick_hist if tick_hist is not None
                 else load_tick_history())
    if since:
        prints = [t for t in prints if t['ts'] >= since]
        books = [b for b in books if b['ts'] >= since]
    if not prints or not books: return None

    import bisect
    bk = sorted(books, key=lambda x: (
        x['ts'], 1 if x.get('empty') is True else 0))
    rows_by_cond = defaultdict(list)              # cond -> [book rows] (time-sorted)
    for b in bk:
        rows_by_cond[b['cond']].append(b)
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
        if (i < 0 or v[i].get('empty') is True
                or (t - v[i]['ts']) > max_book_age):
            return None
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
        # A book row's own tick is causal (the row timestamp is <= print ts).
        # When old books omit it, use the last universe snapshot at/before the
        # print, never the final tick from the end of the tape.
        try:
            tk = float(b.get('tick') or tick_at(tick_hist, cond, t['ts'], TICK))
        except (TypeError, ValueError, OverflowError):
            tk = TICK
        if not math.isfinite(tk) or tk <= 0:
            tk = TICK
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
        # A tombstone ends the live interval.  The next normal snapshot starts
        # a new interval; never count the unobservable gap as coverage.
        for a2, b2 in zip(rows, rows[1:]):
            if (a2.get('empty') is not True
                    and b2['ts'] - a2['ts'] <= max_book_age):
                cov += b2['ts'] - a2['ts']
    span_h = max(cov / 3600.0, 1e-9)   # covered bucket-hours denominator
    buckets = {c for c, rows in rows_by_cond.items()
               if any(r.get('empty') is not True for r in rows)}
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
    prints = load_prints(*src, strict=True)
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
