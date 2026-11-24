#!/usr/bin/env python3
"""Weather-market edge scanner (order-book version).

For every active Polymarket weather event, pull the full CLOB book for both
legs of every temperature bucket and measure the executable edge:

  maker merge edge  = 1 - (best_bid(Yes) + best_bid(No))
                    = the profit locked by posting a bid on each leg and
                      MERGEing the complete set for $1.
  depth             = shares available at the touch on each leg (bottleneck
                      of the two decides the size you can actually pair).
  taker merge cost  = best_ask(Yes) + best_ask(No) - 1  (always > 0; takers
                      additionally pay the 5% weather fee).

Saves a timestamped snapshot under data/snapshots/.
"""
import sys, os, json, time, random, math, statistics as st
from concurrent.futures import (ThreadPoolExecutor, TimeoutError as FutureTimeout,
                                as_completed)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import atomic_write_json, fetch

GAMMA = "https://gamma-api.polymarket.com/events"
CLOB  = "https://clob.polymarket.com"
BATCH = 100

def get_events(tag='weather', pages=100, force=False, strict=False):
    """Fetch active Gamma events until the first short/empty page.

    ``pages`` is an explicit safety cap, not a normal operating limit.  A full
    final page is never accepted as the end of the feed: strict mode probes the
    next offset, and non-strict mode fails closed instead of silently returning
    a truncated universe.  The previous default of six pages could truncate a
    larger weather tag without any error.
    """
    try:
        page_limit = int(pages)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('pages must be a positive integer') from exc
    if page_limit <= 0:
        raise ValueError('pages must be a positive integer')
    out, seen = [], set()
    final_page_full = False
    for page_index in range(page_limit):
        off = page_index * 100
        d = fetch(f"{GAMMA}?tag_slug={tag}&closed=false&limit=100&offset={off}"
                  f"&order=volume24hr&ascending=false", force=force)
        if d is None:
            if strict:
                raise RuntimeError(f'event page fetch failed at offset {off}')
            break
        if not isinstance(d, list):
            if strict:
                raise RuntimeError(
                    f'event page returned {type(d).__name__} at offset {off}')
            break
        if not d:
            final_page_full = False
            break
        for e in d:
            if not isinstance(e, dict) or not e.get('slug'):
                if strict:
                    raise RuntimeError(f'invalid event at offset {off}')
                continue
            if e['slug'] not in seen:
                seen.add(e['slug'])
                out.append(e)
        final_page_full = len(d) == 100
        if not final_page_full:
            break

    if not final_page_full:
        return out

    # A full final page is ambiguous.  Always probe one more page.  Strict
    # mode surfaces a non-empty continuation; non-strict callers still fail
    # closed rather than accepting a capped universe.
    off = page_limit * 100
    d = fetch(f"{GAMMA}?tag_slug={tag}&closed=false&limit=100&offset={off}"
              f"&order=volume24hr&ascending=false", force=force)
    if d is None:
        raise RuntimeError(f'event pagination probe failed at offset {off}')
    if not isinstance(d, list):
        raise RuntimeError(
            f'event pagination probe returned {type(d).__name__} at offset {off}')
    if d:
        raise RuntimeError(
            f'event pagination remained non-empty at offset {off}; '
            f'increase pages beyond {page_limit}')
    return out

def books(token_ids, budget=None, workers=1, stale_first=None, touch_stale=False,
          strict=False, executor=None):
    """Fetch books in chunks.

    ``budget`` (seconds) bounds the whole pass: a wedged proxy must not turn a
    recorder snapshot into a 20-30min stall.

    When a budget applies, chunk order decides which tokens get covered: pure
    random shuffling let one slow chunk starve for 512 minutes (10-19, Madrid
    12C had zero books while the global tape was healthy).  Pass
    ``stale_first`` = {token: last_seen_ts} and chunks are ordered by their
    OLDEST token first, so every token is reached within a bounded number of
    passes.  Without it we fall back to shuffling.
    """
    res = {}
    chunks = [token_ids[i:i+BATCH] for i in range(0, len(token_ids), BATCH)]
    if budget is not None:
        if stale_first:
            def staleness(chunk):
                return min(stale_first.get(t, 0.0) for t in chunk)
            chunks.sort(key=staleness)          # oldest last-seen -> first
        else:
            random.shuffle(chunks)
    t0 = time.monotonic()

    def one(i, chunk):
        # A budgeted snapshot may have dozens of chunks in flight.  A single
        # transient 429/timeout used to discard the entire snapshot because
        # budget mode forced tries=1.  Keep the snapshot fail-closed, but give
        # each chunk one bounded retry inside the same overall budget.
        attempts = 2 if budget is not None and strict else 1
        last_error = 'fetch failed'
        d = None
        for attempt in range(attempts):
            left = (budget - (time.monotonic() - t0)) if budget is not None else 30
            if budget is not None and left <= 0:
                if strict:
                    raise RuntimeError('book snapshot incomplete: budget exhausted')
                return None
            d = fetch(f"{CLOB}/books", post=json.dumps([{'token_id': t} for t in chunk]),
                      out=f"/tmp/pm_books_{os.getpid()}_{i}.json", force=True,
                      timeout=max(1, min(20, left)),
                      tries=1 if budget is not None else 3,
                      breaker=False)
            if d is None:
                last_error = f'book chunk fetch failed at index {i}'
            elif not isinstance(d, list):
                last_error = f'book chunk returned {type(d).__name__}'
                d = None
            else:
                break
            if attempt + 1 < attempts:
                remaining = (budget - (time.monotonic() - t0)
                             if budget is not None else 1.0)
                if remaining > 0:
                    time.sleep(min(0.25, remaining))
        if d is None and strict:
            raise RuntimeError(last_error)
        # A failed chunk must not monopolize the stale-first queue forever:
        # record the attempt so the next pass rotates it behind chunks that
        # have not been tried since.  Successful rows are still timestamped
        # by the caller from the actual response.
        if touch_stale and stale_first is not None:
            now = time.time()
            for t in chunk:
                stale_first[t] = now
        return d

    def recover(i, chunk):
        """Retry a failed chunk by recursively splitting it.

        The CLOB sometimes times out one large multi-token request while the
        individual books are healthy.  Fail closed at the single-token leaf,
        but never discard an otherwise complete snapshot because one large
        request was too heavy.
        """
        try:
            return one(i, chunk)
        except RuntimeError:
            if len(chunk) <= 1:
                raise
            middle = len(chunk) // 2
            merged = []
            for suffix, part in (('a', chunk[:middle]), ('b', chunk[middle:])):
                value = recover(f'{i}{suffix}', part)
                if value:
                    merged.extend(value)
            return merged

    if workers > 1 and budget is not None:
        owns_executor = executor is None
        ex = ThreadPoolExecutor(max_workers=workers) if owns_executor else executor
        jobs = {ex.submit(one, i, chunk): (i, chunk)
                for i, chunk in enumerate(chunks)}
        timed_out = False
        failures = []
        try:
            timeout = max(0.0, budget - (time.monotonic() - t0))
            for fut in as_completed(jobs, timeout=timeout):
                i, chunk = jobs[fut]
                try:
                    d = fut.result()
                except RuntimeError as exc:
                    if strict:
                        failures.append((i, chunk, exc))
                    continue
                if d:
                    res.update({b['asset_id']: b for b in d})
        except FutureTimeout:
            timed_out = True
        finally:
            # A caller-owned executor is kept across snapshots.  Recreating a
            # ThreadPoolExecutor every minute accumulated per-thread malloc
            # arenas in the long-running recorder; the live process reached
            # ~553 MB peak RSS while its live Python heap stayed ~6 MB.
            # Pending work is still cancelled, but the worker threads survive
            # for the next snapshot.
            for future in jobs:
                future.cancel()
            if owns_executor:
                ex.shutdown(wait=False, cancel_futures=True)
        if strict and timed_out:
            raise RuntimeError('book snapshot incomplete: budget exhausted')
        for i, chunk, _exc in sorted(failures, key=lambda item: str(item[0])):
            d = recover(i, chunk)
            if d:
                res.update({b['asset_id']: b for b in d})
        return res

    for i, chunk in enumerate(chunks):
        if budget is not None:
            left = budget - (time.monotonic() - t0)
            if left <= 0:
                if strict:
                    raise RuntimeError('book snapshot incomplete: budget exhausted')
                break
        else:
            left = 30
        d = recover(i, chunk) if strict else one(i, chunk)
        if d: res.update({b['asset_id']: b for b in d})
    return res

def best(levels, side, strict=False):
    """levels = [{'price','size'}]; side='bid' -> highest price, 'ask' -> lowest."""
    if not levels: return (None, 0.0)
    try:
        lv = sorted(levels, key=lambda x: float(x['price']),
                    reverse=(side == 'bid'))
        price = float(lv[0]['price'])
        size = float(lv[0]['size'])
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        if strict:
            raise ValueError('invalid book level') from exc
        return (None, 0.0)
    if not (math.isfinite(price) and 0.0 <= price <= 1.0
            and math.isfinite(size) and size >= 0.0):
        if strict:
            raise ValueError(f'invalid book level price={price!r} size={size!r}')
        return (None, 0.0)
    return price, size

def scan(force=False):
    evs = get_events(force=force, strict=True)
    todo = []            # (event, market, yes_token, no_token)
    for e in evs:
        for m in e.get('markets', []):
            if not m.get('active') or m.get('closed'): continue
            tids = m.get('clobTokenIds')
            if not tids: continue
            try: tids = json.loads(tids) if isinstance(tids, str) else tids
            except Exception: continue
            if len(tids) != 2: continue
            todo.append((e, m, tids[0], tids[1]))
    toks = [t for _,_,a,b in todo for t in (a,b)]
    bk = books(toks, strict=True)
    ts = int(time.time())
    rows = []
    for e, m, ty, tn in todo:
        by, bn = bk.get(ty), bk.get(tn)
        if not by or not bn: continue
        yb, ybz = best(by['bids'], 'bid', strict=True);  ya, yaz = best(by['asks'], 'ask', strict=True)
        nb, nbz = best(bn['bids'], 'bid', strict=True);  na, naz = best(bn['asks'], 'ask', strict=True)
        if None in (yb, ya, nb, na): continue
        rows.append(dict(
            ts=ts, event=e['slug'], bucket=m.get('groupItemTitle') or m['slug'],
            slug=m['slug'], conditionId=m.get('conditionId'),
            yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
            yes_bid_sz=ybz, no_bid_sz=nbz, yes_ask_sz=yaz, no_ask_sz=naz,
            spread=round(ya-yb, 6),
            maker_edge=round(1-(yb+nb), 6),
            taker_cost=round((ya+na)-1, 6),
            pair_size=min(ybz, nbz),
            liq=round(m.get('liquidityNum') or 0, 2),
            vol24=round(m.get('volume24hr') or 0, 2),
            min_size=m.get('orderMinSize'), tick=m.get('orderPriceMinTickSize'),
            rwd_min=m.get('rewardsMinSize'), rwd_spread=m.get('rewardsMaxSpread'),
            end=m.get('endDate'),
        ))
    snap = dict(ts=ts, complete=True, buckets=rows)
    os.makedirs('data/snapshots', exist_ok=True)
    path = f"data/snapshots/snap_{ts}.json"
    atomic_write_json(path, snap)
    return snap, path, len(evs), len(todo), len(bk)

def report(snap, path, n_ev, n_mkt, n_book):
    b = snap['buckets']
    me = [x['maker_edge'] for x in b]
    q = lambda a, f: sorted(a)[min(len(a)-1, int(len(a)*f))]
    print(f"events {n_ev}   markets {n_mkt}   books {n_book}   usable buckets {len(b)}")
    print(f"\n== maker merge edge  1-(yes_bid+no_bid) ==")
    print(f"  median {st.median(me)*100:5.2f}%  mean {st.mean(me)*100:5.2f}%  "
          f"p25 {q(me,.25)*100:5.2f}%  p75 {q(me,.75)*100:5.2f}%  p90 {q(me,.90)*100:5.2f}%")
    print(f"  >0: {sum(1 for x in me if x>0)}   >=2%: {sum(1 for x in me if x>=.02)}"
          f"   >=5%: {sum(1 for x in me if x>=.05)}   >=10%: {sum(1 for x in me if x>=.10)}")
    print(f"  taker cost median {st.median([x['taker_cost'] for x in b])*100:+.2f}%  (must be >0)")
    print(f"\n== top 12 by maker edge (pair_size = min depth at touch) ==")
    print(f"  {'edge':>7} {'pair_sz':>8} {'yes_bid':>8} {'no_bid':>7} {'liq$':>9} {'vol24$':>9}  bucket")
    for x in sorted(b, key=lambda z: -z['maker_edge'])[:12]:
        print(f"  {x['maker_edge']*100:6.2f}% {x['pair_size']:8.0f} {x['yes_bid']:8.3f} {x['no_bid']:7.3f} "
              f"{x['liq']:9,.0f} {x['vol24']:9,.0f}  {x['bucket'][:22]:<24}{x['event'][:34]}")
    print(f"\nsnapshot -> {path}")

if __name__ == '__main__':
    snap, path, a, b, c = scan()
    report(snap, path, a, b, c)
