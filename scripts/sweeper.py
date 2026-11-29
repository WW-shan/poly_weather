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
from pmlib import (fetch, atomic_write_json, breaker_cooldown,
                   canonical_json_sha256)
from recorder import (universe, merge_universe, load_disk_universe, normalize_trade,
                      _trade_provenance, load_target_active_supplement,
                      effective_trade_universe)
from worker_lock import WorkerLocked, exclusive_worker_lock

DATA = 'https://data-api.polymarket.com'
PAGE_LIMIT = 500
DEFAULT_COVERAGE_PATH = 'data/tape/gt_coverage.jsonl'
DEFAULT_PARTICIPANTS_PATH = 'data/tape/gt_participants.jsonl'
UNIVERSE_SNAPSHOT_DIR = 'data/tape/gt_universe_snapshots'
# A page that is provably sorted descending and already contains a pre-cutoff
# row stops earlier (the normal case for low-frequency markets).  If a busy
# market still has another page at the cap, fail closed rather than silently
# writing a truncated tape.
MAX_PAGES = 21
# The full and taker-only Data API views are eventually consistent. Observed
# role-view lag exceeded the old 60-second grace, so authoritative sweeps only
# finalize rows at least five minutes old. The realtime recorder continues to
# capture fresh public prints; later sweeper cycles backfill this bounded lag.
ROLE_SETTLE_SECONDS = 300
STOP = False


def _handle_stop(_signum, _frame):
    global STOP
    STOP = True


def _install_stop_handlers():
    """Handle both interactive and supervisor-driven graceful shutdown."""
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)


_install_stop_handlers()

def _pkey(t):
    """Dedup key for one API participant row.

    Include wallet and on-chain provenance. Wallet separation prevents the
    known same-second/different-wallet collisions; transaction/order/log
    identity prevents distinct executions that share every economic field,
    including two transactions from the same wallet, from collapsing into one
    tape row.
    """
    tx = str(t.get('transactionHash') or t.get('transaction_hash') or '').lower()
    order = str(t.get('orderHash') or t.get('order_hash') or '').lower()
    log_index = t.get('logIndex', t.get('log_index'))
    return (t['ts'], t['cond'], t.get('asset'), t['price'], t['size'],
            t['side'], str(t.get('wallet') or '').lower(), tx, order, log_index)


def _fetch_trade_page(row, wid, cursor=None, *, taker_only=False):
    """Fetch one cursor-paged page from Data API v2.

    v2 retired the v1 ``market``/``offset`` contract. It filters by
    ``condition`` and pages with an opaque ``next_cursor``. The endpoint
    defaults to ``takerOnly=true``; the authoritative sweep asks for the full
    participant view and separately asks for the taker-only view so every row
    can be assigned an exchange-side role without guessing.
    """
    params = {
        'limit': PAGE_LIMIT,
        'condition': row['conditionId'],
        'takerOnly': 'true' if taker_only else 'false',
    }
    if cursor is not None:
        params['cursor'] = cursor
    url = f"{DATA}/v2/trades?{urllib.parse.urlencode(params)}"
    # ``wid`` is a worker hint, not a thread identity: a completed task can be
    # followed by another task with the same wid while the first is still in
    # flight. A shared filename would let two curl writes clobber each other.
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


def _sweep_market_view(row, wid, cutoff, *, taker_only, window_end=None):
    """Return every canonical print in one API role view for one market."""
    allowed = {str(row.get('yes') or ''), str(row.get('no') or '')}
    out = []
    seen = set()
    cursor = None
    for _page in range(MAX_PAGES):
        d, cursor, has_more = _fetch_trade_page(
            row, wid, cursor, taker_only=taker_only)
        page_ts = []
        for raw in d:
            t = normalize_trade(raw)
            if t is None:
                continue
            page_ts.append(t['ts'])
            if t['ts'] < cutoff or (
                    window_end is not None and t['ts'] > int(window_end)):
                continue
            # Always validate the returned token against this condition. A
            # mislabelled or stale feed row must never be stamped with the
            # wrong condition id and contaminate the authoritative tape.
            if str(t.get('asset') or '') not in allowed:
                continue
            trade = dict(
                ts=t['ts'], cond=row['conditionId'], price=t['price'],
                size=t['size'], side=t['side'], asset=t['asset'],
                wallet=t.get('wallet'), bucket=row['bucket'],
                event=row['event'], **_trade_provenance(t))
            k = _pkey(trade)
            if k in seen:
                continue
            seen.add(k)
            out.append(trade)
        if not has_more:
            return out
        # Market trades are newest-first (verified on both a weather market
        # and the busiest non-weather market). If this full page is monotone
        # descending and has already crossed the cutoff, all later pages are
        # older and cannot contribute. If the order is not monotone, keep
        # paging rather than risk dropping a recent print.
        if (page_ts and min(page_ts) < cutoff
                and all(a >= b for a, b in zip(page_ts, page_ts[1:]))):
            return out
    raise RuntimeError(
        f"market {row.get('conditionId')} still has >=500 trades after "
        f"{MAX_PAGES} pages ({MAX_PAGES * PAGE_LIMIT:,} rows); refusing a "
        f"silently truncated sweep")


def sweep_market(row, wid, cutoff, *, window_end=None):
    """Pull one market's full role-labelled trade history.

    ``takerOnly=false`` returns every participant row, including the resting
    maker side that the default API view omits. A second ``takerOnly=true``
    pass marks which canonical rows the exchange classifies as taker. The two
    live views are not transactionally consistent: a taker row can be visible
    in the filtered view before the full view catches up. Retry once, then
    reconcile by union instead of discarding the entire market. Taker-only
    rows carry an explicit ``apiFullViewMissing`` marker so the drift remains
    auditable.
    """
    full_by_key = {}
    taker_by_key = {}
    full_order = []
    taker_order = []
    for attempt in range(2):
        full = _sweep_market_view(
            row, wid, cutoff, taker_only=False, window_end=window_end)
        taker = _sweep_market_view(
            row, wid, cutoff, taker_only=True, window_end=window_end)
        for trade in full:
            key = _pkey(trade)
            if key not in full_by_key:
                full_order.append(key)
                full_by_key[key] = trade
        for trade in taker:
            key = _pkey(trade)
            if key not in taker_by_key:
                taker_order.append(key)
                taker_by_key[key] = trade
        missing_from_full = set(taker_by_key) - set(full_by_key)
        if not missing_from_full:
            break

    out = []
    for key in full_order:
        item = dict(full_by_key[key])
        is_taker = key in taker_by_key
        item['marketRole'] = 'taker' if is_taker else 'maker'
        item['marketRoleSource'] = 'api_taker_only_comparison'
        item['marketRoleView'] = 'both' if is_taker else 'full_only'
        out.append(item)
    for key in taker_order:
        if key in full_by_key:
            continue
        item = dict(taker_by_key[key])
        item['marketRole'] = 'taker'
        item['marketRoleSource'] = 'api_taker_only_comparison'
        item['marketRoleView'] = 'taker_only_after_retry'
        item['apiFullViewMissing'] = True
        out.append(item)
    out.sort(key=lambda trade: (-trade['ts'], _pkey(trade)))
    return row, out

def cancel_pending_futures(futs):
    """Cancel not-yet-running market fetches after a stop request."""
    return sum(bool(future.cancel()) for future in futs)


def _write_coverage(fh, row):
    if fh is None:
        return
    fh.write(json.dumps(row, sort_keys=True, separators=(',', ':')) + chr(10))


def _write_cycle_universe_snapshot(rows):
    """Freeze and identify the exact market set a sweep cycle promises to cover."""
    canonical_rows = []
    seen = set()
    for raw in rows or []:
        if not isinstance(raw, dict):
            raise ValueError('universe snapshot row is not an object')
        row = dict(raw)
        cond = str(row.get('conditionId') or '')
        if not cond:
            raise ValueError('universe snapshot row lacks conditionId')
        if cond in seen:
            raise ValueError(f'duplicate universe snapshot condition {cond}')
        seen.add(cond)
        canonical_rows.append(row)
    canonical_rows.sort(key=lambda row: str(row['conditionId']))
    digest = canonical_json_sha256(canonical_rows)
    os.makedirs(UNIVERSE_SNAPSHOT_DIR, exist_ok=True)
    path = os.path.join(UNIVERSE_SNAPSHOT_DIR, f'{digest}.json')
    snapshot = {
        'schema': 'poly_weather.gt_universe_snapshot_v1',
        'sha256': digest,
        'rows': canonical_rows,
    }
    if os.path.exists(path):
        with open(path, encoding='utf-8') as fh:
            existing = json.load(fh)
        if (not isinstance(existing, dict)
                or existing.get('schema') != snapshot['schema']
                or existing.get('sha256') != digest
                or canonical_json_sha256(existing.get('rows')) != digest):
            raise ValueError(f'universe snapshot identity conflict: {path}')
    else:
        atomic_write_json(path, snapshot)
    token_count = sum(
        bool(row.get('yes')) + bool(row.get('no')) for row in canonical_rows)
    return {
        'universe_sha256': digest,
        'universe_snapshot_path': path,
        'universe_conditions': len(canonical_rows),
        'universe_tokens': token_count,
    }


def run_cycle(ex, uni, fh, seen, a, *, coverage_fh=None,
              participants_fh=None, seen_participants=None,
              cycle_number=None, run_id=None):
    """One full sweep of the universe. Returns (added, done, errs, seconds)."""
    now = int(time.time())
    universe_identity = _write_cycle_universe_snapshot(uni)
    cutoff = now - a.hours * 3600
    # Freeze the upper bound for every market in this cycle. Both role views
    # must have time to converge, otherwise a taker row can be misclassified
    # as maker merely because the filtered view indexed it first.
    window_end = max(int(cutoff) + 1, now - ROLE_SETTLE_SECONDS)
    started_at = now
    order = list(range(len(uni)))
    random.shuffle(order)
    t0 = time.time(); added = 0; done = 0; errs = 0
    taker_prints = maker_prints = unclassified_prints = 0
    role_view_full_missing_taker = 0
    role_view_full_only_makers = 0
    new_participant_prints = new_taker_prints = new_maker_prints = 0
    futs = {}
    for i in order:
        futs[ex.submit(
            sweep_market, uni[i], i % a.workers, cutoff,
            window_end=window_end)] = i
    for fu in as_completed(futs):
        if STOP:
            cancel_pending_futures(futs)
            break
        try:
            row, trades = fu.result()
        except Exception as e:
            errs += 1
            failed = uni[futs[fu]]
            if errs <= 5:
                print(f"  sweep error {failed.get('conditionId')}: "
                      f"{type(e).__name__} {e}", flush=True)
            _write_coverage(coverage_fh, {
                'schema': 'poly_weather.gt_market_coverage_v1',
                'run_id': run_id,
                'cycle': cycle_number,
                'condition_id': str(failed.get('conditionId') or ''),
                'status': 'error',
                'fetched_at_epoch': int(time.time()),
                'cutoff_epoch': int(cutoff),
                'window_end_epoch': window_end,
                **universe_identity,
                'error_type': type(e).__name__,
                'error': str(e)[:500],
            })
            continue
        done += 1
        ingest_ts = int(time.time())
        cycle_added = 0
        cycle_taker = sum(
            t.get('marketRole') == 'taker'
            and t.get('marketRoleSource') == 'api_taker_only_comparison'
            for t in trades)
        cycle_maker = sum(
            t.get('marketRole') == 'maker'
            and t.get('marketRoleSource') == 'api_taker_only_comparison'
            for t in trades)
        cycle_unclassified = len(trades) - cycle_taker - cycle_maker
        cycle_full_missing_taker = sum(
            t.get('apiFullViewMissing') is True for t in trades)
        cycle_full_only_makers = sum(
            t.get('marketRole') == 'maker'
            and t.get('marketRoleView') == 'full_only'
            for t in trades)
        taker_prints += cycle_taker
        maker_prints += cycle_maker
        unclassified_prints += cycle_unclassified
        role_view_full_missing_taker += cycle_full_missing_taker
        role_view_full_only_makers += cycle_full_only_makers
        cycle_new_participants = 0
        cycle_new_takers = 0
        cycle_new_makers = 0
        participant_seen = seen_participants if seen_participants is not None else set()
        for t in trades:
            k = _pkey(t)
            role = t.get('marketRole')
            if participants_fh is not None and k not in participant_seen:
                participant_seen.add(k)
                participants_fh.write(json.dumps(dict(t, ingest_ts=ingest_ts)) + chr(10))
                cycle_new_participants += 1
                if role == 'taker':
                    cycle_new_takers += 1
                elif role == 'maker':
                    cycle_new_makers += 1
            # gt.jsonl remains one canonical taker print per match.  Writing
            # both participant rows here would double-count executions in all
            # existing tape consumers.  Maker rows live in the role ledger.
            if role != 'taker':
                continue
            if k in seen: continue
            seen.add(k)
            fh.write(json.dumps(dict(t, ingest_ts=ingest_ts)) + chr(10))
            added += 1
            cycle_added += 1
        new_participant_prints += cycle_new_participants
        new_taker_prints += cycle_new_takers
        new_maker_prints += cycle_new_makers
        _write_coverage(coverage_fh, {
            'schema': 'poly_weather.gt_market_coverage_v1',
            'run_id': run_id,
            'cycle': cycle_number,
            'condition_id': str(row.get('conditionId') or ''),
            'status': 'complete',
            'fetched_at_epoch': ingest_ts,
            'cutoff_epoch': int(cutoff),
            'window_end_epoch': window_end,
            **universe_identity,
            'trades_returned': len(trades),
            'taker_prints': cycle_taker,
            'maker_prints': cycle_maker,
            'unclassified_prints': cycle_unclassified,
            'role_complete': cycle_unclassified == 0,
            'role_view_full_missing_taker': cycle_full_missing_taker,
            'role_view_full_only_makers': cycle_full_only_makers,
            'new_prints': cycle_added,
            'new_participant_prints': cycle_new_participants,
            'new_taker_prints': cycle_new_takers,
            'new_maker_prints': cycle_new_makers,
            'oldest_trade_ts': min((t['ts'] for t in trades), default=None),
            'newest_trade_ts': max((t['ts'] for t in trades), default=None),
            'error_type': None,
            'error': None,
        })
        if done % 200 == 0:
            fh.flush()
            if participants_fh is not None:
                participants_fh.flush()
            print(f"  {done}/{len(uni)} markets  +{added} new taker prints  "
                  f"+{new_participant_prints} participants  "
                  f"({time.time()-t0:.0f}s)", flush=True)
    fh.flush()
    if participants_fh is not None:
        participants_fh.flush()
    elapsed = time.time() - t0
    _write_coverage(coverage_fh, {
        'schema': 'poly_weather.gt_cycle_coverage_v1',
        'run_id': run_id,
        'cycle': cycle_number,
        'status': 'complete' if (done == len(uni) and errs == 0 and not STOP) else 'incomplete',
        'started_at_epoch': started_at,
        'finished_at_epoch': int(time.time()),
        'cutoff_epoch': int(cutoff),
        'window_end_epoch': window_end,
        **universe_identity,
        'markets_planned': len(uni),
        'markets_complete': done,
        'errors': errs,
        'stopped': bool(STOP),
        'new_prints': added,
        'new_participant_prints': new_participant_prints,
        'new_taker_prints': new_taker_prints,
        'new_maker_prints': new_maker_prints,
        'taker_prints': taker_prints,
        'maker_prints': maker_prints,
        'unclassified_prints': unclassified_prints,
        'role_complete': unclassified_prints == 0,
        'role_view_full_missing_taker': role_view_full_missing_taker,
        'role_view_full_only_makers': role_view_full_only_makers,
        'elapsed_seconds': round(elapsed, 3),
        'complete': bool(done == len(uni) and errs == 0 and not STOP),
    })
    if coverage_fh is not None:
        coverage_fh.flush()
    return added, done, errs, elapsed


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

def _authoritative_reused_universe(rows):
    """Return the recorder-committed rows without re-expiring them.

    The recorder has already applied the Gamma admission/closure policy. A
    second local endDate expiry here makes L2 and authoritative trade coverage
    disagree whenever a genuinely accepting resolution is still pending.
    """
    out = []
    seen = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        cond = str(row.get('conditionId') or '')
        if not cond or cond in seen:
            continue
        seen.add(cond)
        out.append(dict(row))
    return out


def startup_universe(*, reuse=False):
    """Select the shared universe without letting the sweeper mutate it.

    The recorder owns ``data/tape/universe.json``.  A second full Gamma scan
    here can return a transient subset and evict live weather markets from the
    shared file; because the two writers disagree, the next recorder snapshot
    then shrinks too.  In supervised mode the safe behavior is to consume the
    recorder's committed universe and never scan or rewrite it.
    """
    closed = set()
    now = time.time()
    supplement = load_target_active_supplement(now=now)
    if reuse:
        uni = _authoritative_reused_universe(load_disk_universe())
        uni = effective_trade_universe(uni, supplement, now=now)
        if not uni:
            raise RuntimeError(
                '--reuse-universe needs a non-empty data/tape/universe.json')
        return uni, [], closed, True
    fresh = universe(force=True, closed_cids=closed)
    uni = merge_universe(load_disk_universe(), fresh, closed=closed)
    uni = effective_trade_universe(uni, supplement, now=now)
    return uni, fresh, closed, False


def reload_reused_universe(current, *, path='data/tape/universe.json', now=None):
    """Reload the recorder-owned universe without scanning or merging old rows.

    In supervised ``--reuse-universe`` mode the recorder remains the sole
    universe writer.  Keeping the startup copy forever means closure audits and
    newly discovered buckets never reach the authoritative print sweeper.  An
    empty/unreadable disk file is treated as transient and leaves the current
    list untouched; a valid file is authoritative exactly as committed.
    """
    now = time.time() if now is None else float(now)
    disk = load_disk_universe(path)
    if not disk:
        return list(current or []), False
    rows = _authoritative_reused_universe(disk)
    rows = effective_trade_universe(
        rows, load_target_active_supplement(now=now), now=now)
    return rows, rows != list(current or [])


def _main_locked():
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
    participants_fh = open(DEFAULT_PARTICIPANTS_PATH, 'a')
    coverage_fh = open(DEFAULT_COVERAGE_PATH, 'a')
    run_id = f'{os.getpid()}-{int(time.time())}'
    seen = set()
    seen_participants = set()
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
    if os.path.exists(DEFAULT_PARTICIPANTS_PATH):
        for l in open(DEFAULT_PARTICIPANTS_PATH):
            try:
                t = json.loads(l)
                if t['ts'] < seed_cut: continue
                seen_participants.add(_pkey(t))
            except Exception: pass
    print(f"seeded {len(seen)} taker prints and "
          f"{len(seen_participants)} participant rows within the last "
          f"{a.hours}h", flush=True)

    t_end = time.time() + a.minutes * 60
    cycle = 0
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        while time.time() < t_end and not STOP:
            cycle += 1
            if time.time() - uni_ts >= a.refresh_every:
                try:
                    if a.reuse_universe:
                        nu, changed = reload_reused_universe(uni)
                        uni = nu
                        uni_ts = time.time()
                        if changed:
                            print(f"[{time.strftime('%H:%M:%S')}] universe "
                                  f"reloaded from recorder: {len(nu)} buckets",
                                  flush=True)
                    else:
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
                            print(f"[{time.strftime('%H:%M:%S')}] universe refreshed: {len(nu)} buckets "
                                  f"({len(fresh)} fresh)", flush=True)
                except Exception as e:
                    print("universe err", e, flush=True)
            try:
                added, done, errs, dt = run_cycle(
                    ex, uni, fh, seen, a, coverage_fh=coverage_fh,
                    participants_fh=participants_fh,
                    seen_participants=seen_participants,
                    cycle_number=cycle, run_id=run_id)
            except Exception as e:
                print(f"[{time.strftime('%H:%M:%S')}] cycle error: {type(e).__name__} {e}", flush=True)
                if fh.closed:                      # never let one bad cycle kill the daemon
                    fh = open('data/tape/gt.jsonl', 'a')
                if participants_fh.closed:
                    participants_fh = open(DEFAULT_PARTICIPANTS_PATH, 'a')
                continue
            print(f"[{time.strftime('%H:%M:%S')}] cycle {cycle}: {done} markets in {dt:.0f}s, "
                  f"+{added} new prints, errs {errs}, seen {len(seen)}", flush=True)
            time.sleep(cycle_delay(a.min_cycle))
            keep = time.time() - a.hours * 3600 * 1.5
            if len(seen) > 100000:
                seen = {k for k in seen if k[0] >= keep}
            if len(seen_participants) > 300000:
                seen_participants = {
                    k for k in seen_participants if k[0] >= keep}
    fh.close()
    participants_fh.close()
    coverage_fh.close()
    print("done", flush=True)


def main():
    """Acquire the single writer lock before touching the print tape."""
    try:
        with exclusive_worker_lock('data/tape/.sweeper.lock', 'sweeper'):
            return _main_locked()
    except WorkerLocked as exc:
        print(f'refused: {exc}', flush=True)
        return 2

if __name__ == '__main__':
    main()
