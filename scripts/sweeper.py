#!/usr/bin/env python3
"""Authoritative per-market trade sweeper.

The global feed is shallow, so it cannot be used as ground truth.  Data API v2
provides a condition-filtered `/v2/trades` feed with opaque keyset cursors.  We
re-send the same condition filter on every page and follow `next_cursor` until
the API says there are no more rows; the retired v1 `market`/`offset` contract
returns HTTP 410.

This sweeper rotates through the whole tracked universe, pulling each market's
history and appending every unseen print to data/tape/gt.jsonl.  A full cycle
takes a few minutes; the union of cycles is a complete tape because our busiest
market prints far fewer than 500 trades between visits.

  data/tape/gt.jsonl   one JSON line per trade
                       (dedup key: ts/cond/asset/price/size/side/wallet)
                       Each row also carries ingest_ts, stamped when this
                       market's fetch completed.  It is provenance only and
                       is not part of the dedup key.

Run:  python3 scripts/sweeper.py --minutes 1440 --workers 4
"""
import sys, os, json, time, random, argparse, signal, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pmlib import fetch, atomic_write_json, breaker_cooldown
from recorder import universe, merge_universe, load_disk_universe, normalize_trade

DATA = 'https://data-api.polymarket.com'
PAGE_LIMIT = 500
# A page that is provably sorted descending and already contains a pre-cutoff
# row stops earlier (the normal case for low-frequency markets).  If a busy
# market still has another page at the cap, fail closed rather than silently
# writing a truncated tape.
MAX_PAGES = 21
STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))

def _pkey(t):
    """Dedup key for a print.

    MUST include the wallet: ~1% of API rows collide on
    (ts, cond, asset, price, size, side) and ~0.4% are two DISTINCT trades from
    different wallets (measured on 12 busy markets, 3632 rows) -- keying without
    the wallet silently drops those prints from the authoritative tape.
    """
    return (t['ts'], t['cond'], t.get('asset'), t['price'], t['size'], t['side'],
            t.get('wallet'))


def _fetch_trade_page(row, wid, cursor=None):
    """Fetch one cursor-paged page from Data API v2.

    v2 retired the v1 ``market``/``offset`` contract.  It filters by
    ``condition`` and pages with an opaque ``next_cursor``; sending ``offset``
    is a 400.  Keep every page's filter identical because the cursor is only an
    anchor, not a self-contained query.
    """
    params = {'limit': PAGE_LIMIT, 'condition': row['conditionId']}
    if cursor is not None:
        params['cursor'] = cursor
    url = f"{DATA}/v2/trades?{urllib.parse.urlencode(params)}"
    # ``wid`` is a worker hint, not a thread identity: a completed task can be
    # followed by another task with the same wid while the first is still in
    # flight.  A shared filename would let two curl writes clobber each other.
    out = (f"/tmp/pm_sweep_{os.getpid()}_{wid}_{time.time_ns()}_"
           f"{id(row)}.json")
    try:
        d = fetch(url, out=out, force=True)
    finally:
        try:
            os.remove(out)
        except OSError:
            pass
    if d is None:
        raise RuntimeError(f"trade fetch failed for {row.get('conditionId')}")
    if not isinstance(d, dict):
        raise ValueError(f"trade feed returned {type(d).__name__}, not an object")
    rows = d.get('data')
    pagination = d.get('pagination')
    if not isinstance(rows, list) or not isinstance(pagination, dict):
        raise ValueError('trade feed did not return the v2 data/pagination envelope')
    has_more = pagination.get('has_more')
    next_cursor = pagination.get('next_cursor')
    if not isinstance(has_more, bool):
        raise ValueError('trade feed pagination.has_more must be boolean')
    if has_more and (not isinstance(next_cursor, str) or not next_cursor):
        raise ValueError('trade feed says has_more but omitted next_cursor')
    return rows, (next_cursor if has_more else None), has_more


def sweep_market(row, wid, cutoff):
    """Pull one market's full trade history, return (row, [trades])."""
    allowed = {str(row.get('yes') or ''), str(row.get('no') or '')}
    out = []
    seen = set()
    cursor = None
    for page in range(MAX_PAGES):
        d, cursor, has_more = _fetch_trade_page(row, wid, cursor)
        page_ts = []
        for raw in d:
            t = normalize_trade(raw)
            if t is None:
                continue
            page_ts.append(t['ts'])
            if t['ts'] < cutoff: continue
            # Always validate the returned token against this condition.  A
            # mislabelled or stale feed row must never be stamped with the
            # wrong condition id and contaminate the authoritative tape.
            if str(t.get('asset') or '') not in allowed:
                continue
            trade = dict(ts=t['ts'], cond=row['conditionId'], price=t['price'],
                         size=t['size'], side=t['side'], asset=t['asset'],
                         wallet=t.get('wallet'), bucket=row['bucket'],
                         event=row['event'])
            k = _pkey(trade)
            if k in seen:
                continue
            seen.add(k)
            out.append(trade)
        if not has_more:
            return row, out
        # Market trades are newest-first (verified on both a weather market
        # and the busiest non-weather market).  If this full page is monotone
        # descending and has already crossed the cutoff, all later pages are
        # older and cannot contribute.  If the order is not monotone, keep
        # paging rather than risk dropping a recent print.
        if (page_ts and min(page_ts) < cutoff
                and all(a >= b for a, b in zip(page_ts, page_ts[1:]))):
            return row, out
    raise RuntimeError(
        f"market {row.get('conditionId')} still has >=500 trades after "
        f"{MAX_PAGES} pages ({MAX_PAGES * PAGE_LIMIT:,} rows); refusing a "
        f"silently truncated sweep")

def run_cycle(ex, uni, fh, seen, a):
    """One full sweep of the universe. Returns (added, done, errs, seconds)."""
    cutoff = time.time() - a.hours * 3600
    order = list(range(len(uni)))
    random.shuffle(order)
    t0 = time.time(); added = 0; done = 0; errs = 0
    futs = {}
    for i in order:
        futs[ex.submit(sweep_market, uni[i], i % a.workers, cutoff)] = i
    for fu in as_completed(futs):
        if STOP: break
        try:
            row, trades = fu.result()
        except Exception as e:
            errs += 1
            if errs <= 5:
                failed = uni[futs[fu]]
                print(f"  sweep error {failed.get('conditionId')}: "
                      f"{type(e).__name__} {e}", flush=True)
            continue
        done += 1
        ingest_ts = int(time.time())
        for t in trades:
            k = _pkey(t)
            if k in seen: continue
            seen.add(k)
            fh.write(json.dumps(dict(t, ingest_ts=ingest_ts)) + chr(10))
            added += 1
        if done % 200 == 0:
            fh.flush()
            print(f"  {done}/{len(uni)} markets  +{added} new  ({time.time()-t0:.0f}s)", flush=True)
    fh.flush()
    return added, done, errs, time.time() - t0


def cycle_delay(min_cycle=5.0, cooldown=None):
    """Seconds to sleep between sweeps.

    When pmlib's circuit breaker is open, every per-market fetch returns None
    immediately.  Without this floor the outer loop can run thousands of
    "0s, +0 new" cycles per second (observed 2026-10-24), burning CPU and
    flooding the log while the proxy is unavailable.
    """
    cd = breaker_cooldown() if cooldown is None else float(cooldown)
    wait = max(float(min_cycle), cd)
    if cd > 0:
        print(f"[{time.strftime('%H:%M:%S')}] fetch breaker open; "
              f"sleeping {wait:.0f}s before next sweep", flush=True)
    return wait

def startup_universe(*, reuse=False):
    """Select the shared universe without letting the sweeper mutate it.

    The recorder owns ``data/tape/universe.json``.  A second full Gamma scan
    here can return a transient subset and evict live weather markets from the
    shared file; because the two writers disagree, the next recorder snapshot
    then shrinks too.  In supervised mode the safe behavior is to consume the
    recorder's committed universe and never scan or rewrite it.
    """
    closed = set()
    if reuse:
        uni = merge_universe(load_disk_universe(), [], now=time.time())
        if not uni:
            raise RuntimeError(
                '--reuse-universe needs a non-empty data/tape/universe.json')
        return uni, [], closed, True
    fresh = universe(force=True, closed_cids=closed)
    uni = merge_universe(load_disk_universe(), fresh, closed=closed)
    return uni, fresh, closed, False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--hours', type=float, default=6, help='keep trades newer than this')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--refresh-every', type=int, default=1800)
    ap.add_argument('--min-cycle', type=float, default=5.0,
                    help='minimum seconds between full sweep cycles')
    ap.add_argument('--reuse-universe', action='store_true',
                    help='consume the recorder-owned universe without scanning '
                         'or rewriting it (single-collector mode)')
    a = ap.parse_args()

    uni, fresh, _closed, reused = startup_universe(reuse=a.reuse_universe)
    uni_ts = time.time()
    if reused:
        print(f"universe: reusing {len(uni)} buckets from recorder", flush=True)
    else:
        atomic_write_json('data/tape/universe.json', uni)
        with open('data/tape/universe_hist.jsonl', 'a') as ufh:
            ufh.write(json.dumps(dict(ts=int(time.time()), rows=uni, fresh=len(fresh))) + chr(10))
        print(f"universe: {len(uni)} buckets ({len(fresh)} fresh)", flush=True)
    fh = open('data/tape/gt.jsonl', 'a')
    seen = set()
    # seed dedup with prints inside the pull window only (bounded memory);
    # we never re-pull older prints, so keys outside the window can't recur.
    seed_cut = time.time() - a.hours * 3600
    if os.path.exists('data/tape/gt.jsonl'):
        for l in open('data/tape/gt.jsonl'):
            try:
                t = json.loads(l)
                if t['ts'] < seed_cut: continue
                seen.add(_pkey(t))
            except Exception: pass
    print(f"seeded {len(seen)} prints within the last {a.hours}h", flush=True)

    t_end = time.time() + a.minutes * 60
    cycle = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        while time.time() < t_end and not STOP:
            cycle += 1
            if not a.reuse_universe and time.time() - uni_ts >= a.refresh_every:
                try:
                    closed = set()
                    fresh = universe(force=True, closed_cids=closed)
                    nu = merge_universe(uni, fresh, closed=closed)
                    if nu:
                        uni = nu; uni_ts = time.time()
                        atomic_write_json('data/tape/universe.json', uni)
                        # NB: separate handle name — reusing `fh` here would close
                        # the gt.jsonl tape file and crash the next write.
                        with open('data/tape/universe_hist.jsonl', 'a') as ufh:
                            ufh.write(json.dumps(dict(ts=int(time.time()), rows=nu, fresh=len(fresh))) + chr(10))
                        print(f"[{time.strftime('%H:%M:%S')}] universe refreshed: {len(uni)} buckets "
                              f"({len(fresh)} fresh)", flush=True)
                except Exception as e:
                    print("universe err", e, flush=True)
            try:
                added, done, errs, dt = run_cycle(ex, uni, fh, seen, a)
            except Exception as e:
                print(f"[{time.strftime('%H:%M:%S')}] cycle error: {type(e).__name__} {e}", flush=True)
                if fh.closed:                      # never let one bad cycle kill the daemon
                    fh = open('data/tape/gt.jsonl', 'a')
                continue
            print(f"[{time.strftime('%H:%M:%S')}] cycle {cycle}: {done} markets in {dt:.0f}s, "
                  f"+{added} new prints, errs {errs}, seen {len(seen)}", flush=True)
            time.sleep(cycle_delay(a.min_cycle))
            keep = time.time() - a.hours * 3600 * 1.5
            if len(seen) > 100000:
                seen = {k for k in seen if k[0] >= keep}
    fh.close()
    print("done", flush=True)

if __name__ == '__main__':
    main()
