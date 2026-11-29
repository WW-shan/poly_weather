#!/usr/bin/env python3
"""Live tape recorder for the weather-market universe.

Records, on a loop:
  * the CLOB order book (both legs of every target bucket)   every `--book-every` s
  * the global trade tape, filtered to target markets        every `--trade-every` s

Output:
  data/tape/books.jsonl    one line per bucket per book snapshot
  data/tape/trades.jsonl   one line per executed trade in a target market
                           (ingest_ts is stamped after each feed fetch)
  data/tape/universe.json  the token universe being tracked

This is the raw material for measuring the maker fill rate `r`, the one
parameter the P&L model is most sensitive to.
"""
import sys, os, io, json, time, argparse, signal, random, math, urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datetime
from pmlib import fetch, atomic_write_json, utc_epoch
from scan import get_events, books, best
from worker_lock import WorkerLocked, exclusive_worker_lock
from weather_token_universe import (
    BACKTEST_FAMILY_TOKEN, BACKTEST_MIN_VOL24, is_backtest_market,
)

CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
# C1 step 2: non-weather tracked markets live in their own files so nothing in
# the weather pipeline (cohort discovery, shadow desks, verdicts) can see them.
EXTRA_UNI = 'data/tape/nonweather_universe.json'
TARGET_ACTIVE_SUPPLEMENT = 'data/tape/target_active_l2_membership.json'
EXTRA_BOOKS = 'data/tape/nonweather_books.jsonl'
EXTRA_TRADES = 'data/tape/nonweather_trades.jsonl'
MAIN_EMPTY_BOOKS = 'data/tape/books_empty.jsonl'
EXTRA_EMPTY_BOOKS = 'data/tape/nonweather_books_empty.jsonl'
MAIN_BOOK_COMMIT = 'data/tape/books_commit.json'
EXTRA_BOOK_COMMIT = 'data/tape/nonweather_books_commit.json'
TRADE_FEED_STATUS = 'data/lake/trade_feed_status.json'
STOP = False


def _handle_stop(_signum, _frame):
    global STOP
    STOP = True


def _install_stop_handlers():
    """Handle both interactive and supervisor-driven graceful shutdown."""
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)


_install_stop_handlers()


class BookCommitError(RuntimeError):
    """A book snapshot could not be published durably; fail the recorder."""


def _flush_fsync(fh):
    """Flush a real tape handle and force it to stable storage.

    In-memory StringIO is used only by focused unit tests; production always
    passes regular append handles and therefore takes the fsync path.
    """
    fh.flush()
    if isinstance(fh, io.StringIO):
        return
    os.fsync(fh.fileno())


def _handle_size(fh):
    try:
        return os.fstat(fh.fileno()).st_size
    except (AttributeError, OSError, ValueError):
        return None


def _commit_book_snapshot(normal_rows, tombstone_rows, fh, tombstone_fh):
    """Publish tombstones before normal rows.

    A reader must never observe a new normal quote while a tombstone from the
    same snapshot is still missing.  The sidecar is therefore flushed and
    fsynced first.  Any sidecar or main-tape failure aborts the whole commit;
    the caller must treat it as fatal rather than continue on ambiguous data.
    """
    if tombstone_fh is not None:
        if tombstone_fh is fh:
            raise BookCommitError(
                'tombstone sidecar is required and must be a separate handle')
        try:
            if tombstone_rows:
                tombstone_fh.write(''.join(
                    json.dumps(row) + '\n' for row in tombstone_rows))
            _flush_fsync(tombstone_fh)
            side_path = getattr(tombstone_fh, 'name', None)
            if side_path and not isinstance(tombstone_fh, io.StringIO):
                # Heartbeat even when this snapshot has no tombstones, so the
                # watchdog can distinguish "nothing empty" from a dead writer.
                os.utime(side_path, None)
        except Exception as exc:
            raise BookCommitError(
                f'tombstone sidecar commit failed: {exc}') from exc
    elif tombstone_rows:
        raise BookCommitError(
            'tombstone sidecar is required and must be a separate handle')
    try:
        if normal_rows:
            fh.write(''.join(json.dumps(row) + '\n' for row in normal_rows))
        _flush_fsync(fh)
    except Exception as exc:
        raise BookCommitError(f'book tape commit failed: {exc}') from exc

# Gamma endDate is a market-date boundary, not the CLOB trading cutoff.  Some
# markets (notably Hong Kong weather) remain accepting orders well after it.
# Keep an unrefreshed row for this long after endDate; a fresh row carrying
# acceptingOrders=True remains tracked regardless of age.
END_GRACE = 48 * 3600
STALE_ACCEPTING_END_GRACE = 12 * 3600
SEEN_GRACE = 7 * 86400
UNIVERSE_RETRY_SECONDS = 60.0


def _schedule_universe_refresh(now, *, last_success, interval, succeeded):
    """Schedule the next universe attempt without hot-looping on failure.

    The recorder loop wakes every second.  A failed full-universe scan used to
    leave ``uni_ts`` unchanged, so the next iteration immediately retried the
    same strict pagination request and flooded the log/network while the
    proxy was down.  A failed attempt now waits a bounded retry interval; a
    successful attempt starts the normal refresh interval from that success.
    """
    now = float(now)
    last_success = float(last_success)
    interval = max(0.0, float(interval))
    if succeeded:
        return now, now + interval
    return last_success, now + min(UNIVERSE_RETRY_SECONDS, interval)

def parse_end(s):
    return utc_epoch(s) or 0.0


def _policy_rows(rows):
    """Stamp the frozen collection policy on every persisted universe row."""
    out = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        stamped = dict(row)
        stamped['policy'] = 'highest-temperature>=500'
        out.append(stamped)
    return out

def universe(min_vol=BACKTEST_MIN_VOL24, max_spread=0.20, force=False, closed_cids=None):
    """Current Gamma universe narrowed to the frozen V4 backtest family.

    ``closed_cids`` is an optional output set.  Gamma can briefly return a
    market as closed/inactive inside an otherwise active event (or after the
    ``closed=false`` filter lags).  Recording those ids lets merge_universe()
    evict a previously tracked member immediately instead of keeping a stale
    ``acceptingOrders=True`` snapshot for days.
    """
    evs = get_events(force=force, strict=True)
    rows = []
    now = time.time()
    for e in evs:
        for m in e.get('markets', []):
            cond = m.get('conditionId')
            if not m.get('active') or m.get('closed'):
                if closed_cids is not None and cond:
                    closed_cids.add(cond)
                continue
            accepting = m.get('acceptingOrders')
            if accepting is False: continue
            end = parse_end(m.get('endDate') or '')
            # The gamma feed already asks for closed=false.  If it does not
            # expose acceptingOrders, use an explicit grace window rather than
            # dropping the market at the gamma endDate.
            if accepting is not True and end and end < now - END_GRACE:
                continue
            try:
                vol24 = float(m.get('volume24hr') or 0)
            except (TypeError, ValueError, OverflowError):
                vol24 = 0.0
            if not math.isfinite(vol24) or vol24 < 0:
                vol24 = 0.0
            if vol24 < min_vol: continue
            tids = m.get('clobTokenIds')
            if not tids: continue
            try: tids = json.loads(tids) if isinstance(tids, str) else tids
            except Exception: continue
            if len(tids) != 2 or not tids[0] or not tids[1]: continue
            if not cond: continue
            try:
                tick = float(m.get('orderPriceMinTickSize') or 0.001)
            except (TypeError, ValueError, OverflowError):
                continue
            if not math.isfinite(tick) or tick <= 0: continue
            slug = m.get('slug') or m.get('question') or cond
            if BACKTEST_FAMILY_TOKEN not in str(slug):
                continue
            row = dict(event=e.get('slug') or '',
                       bucket=m.get('groupItemTitle') or slug,
                       slug=slug, conditionId=cond,
                       yes=tids[0], no=tids[1],
                       tick=tick, vol24=vol24, end=m.get('endDate'),
                       accepting=accepting, seen=int(now),
                       policy='highest-temperature>=500')
            # Preserve the exchange's point-in-time fee and minimum-order
            # metadata.  A later backtest must not infer zero fees from a
            # missing field when Gamma explicitly supplied a nonzero schedule.
            for key in ('feesEnabled', 'makerBaseFee', 'takerBaseFee',
                        'feeSchedule', 'orderMinSize', 'rewardsMinSize',
                        'rewardsMaxSpread'):
                if key in m and m[key] is not None:
                    row[key] = m[key]
            rows.append(row)
    return _policy_rows(rows)


GAMMA_EVENTS = 'https://gamma-api.polymarket.com/events'
GAMMA_MARKETS = 'https://gamma-api.polymarket.com/markets'


def refresh_missing_fee_schedules(
        rows, *, fetch_fn=None, max_workers=4, timeout=20, tries=2):
    """Backfill missing fee metadata from authoritative Gamma market rows.

    The local universe is a historical snapshot and may predate the exchange's
    fee-schedule fields.  Missing metadata is unknown, never zero.  This helper
    queries the exact condition id and copies only explicitly returned fee
    fields.  A missing/invalid response leaves the row unchanged.
    """
    import urllib.parse
    from concurrent.futures import ThreadPoolExecutor, as_completed

    fetch_fn = fetch_fn or fetch
    max_workers = int(max_workers)
    if max_workers <= 0:
        raise ValueError('max_workers must be positive')
    missing = []
    seen = set()
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        cond = str(row.get('conditionId') or '').strip()
        if not cond or cond in seen:
            continue
        if row.get('feesEnabled') is False:
            continue
        if isinstance(row.get('feeSchedule'), dict) and row.get('feeSchedule'):
            continue
        seen.add(cond)
        missing.append((cond, row))

    def query(cond):
        url = GAMMA_MARKETS + '?' + urllib.parse.urlencode(
            {'condition_ids': cond})
        payload = fetch_fn(url, force=True, timeout=timeout, tries=tries)
        if not isinstance(payload, list):
            raise ValueError('market lookup is not a list')
        matches = [m for m in payload if isinstance(m, dict)
                   and str(m.get('conditionId') or '').strip() == cond]
        if len(matches) != 1:
            raise ValueError(f'expected one market for {cond}, got {len(matches)}')
        return matches[0]

    updated = []
    unknown = []
    errors = []
    if missing:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(missing))) as pool:
            jobs = {pool.submit(query, cond): (cond, row)
                    for cond, row in missing}
            for future in as_completed(jobs):
                cond, row = jobs[future]
                try:
                    market = future.result()
                except Exception as exc:  # noqa: BLE001 - retain unknown evidence
                    unknown.append(cond)
                    errors.append({'conditionId': cond,
                                   'type': type(exc).__name__,
                                   'error': str(exc)})
                    continue
                schedule = market.get('feeSchedule')
                enabled = market.get('feesEnabled')
                if not isinstance(schedule, dict) or not schedule:
                    if enabled is not False:
                        unknown.append(cond)
                        continue
                    # Explicit disabled fees are authoritative zero.
                    schedule = {
                        'rate': 0.0, 'exponent': 0, 'takerOnly': True,
                        'rebateRate': 0.0, 'feesEnabled': False,
                        'source': 'feesEnabled=false',
                    }
                for key in ('feesEnabled', 'makerBaseFee', 'takerBaseFee',
                            'feeSchedule', 'orderMinSize', 'rewardsMinSize',
                            'rewardsMaxSpread'):
                    if key in market and market[key] is not None:
                        row[key] = market[key]
                if 'feesEnabled' not in row and enabled is not None:
                    row['feesEnabled'] = enabled
                row['feeSchedule'] = dict(schedule)
                updated.append(cond)
    return {
        'complete': not unknown,
        'candidate_conditions': len(missing),
        'updated_conditions': sorted(updated),
        'unknown_conditions': sorted(unknown),
        'errors': errors,
    }


def _fetch_event_by_slug(slug):
    """Fetch one Gamma event by exact slug for authoritative bucket state."""
    url = (f"{GAMMA_EVENTS}?slug={urllib.parse.quote(str(slug), safe='')}")
    payload = fetch(url, force=True, timeout=30, tries=2)
    if not isinstance(payload, list):
        raise RuntimeError(
            f'event lookup returned {type(payload).__name__}, not a list')
    matches = [
        row for row in payload
        if isinstance(row, dict) and str(row.get('slug') or '') == str(slug)
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f'event lookup returned {len(matches)} exact matches for {slug!r}')
    return matches


def refresh_expired_event_statuses(
        rows, *, now=None, fetch_event=None, max_workers=1):
    """Audit already-expired tracked buckets against their full Gamma event.

    The active-event listing intentionally hides closed events, so a market can
    disappear from ``universe()`` without ever appearing in ``closed_cids``.
    A previously tracked row may then remain ``accepting=True`` until its 12h
    grace expires.  This audit fetches the authoritative event by slug and
    closes only conditions whose own market flags prove they are no longer
    accepting.  Fetch/parse failures stay unknown and never evict a market.
    """
    now = time.time() if now is None else float(now)
    fetch_event = fetch_event or _fetch_event_by_slug
    max_workers = int(max_workers)
    if max_workers <= 0:
        raise ValueError('max_workers must be positive')

    wanted_by_event = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        cond = str(row.get('conditionId') or '').lower()
        event = str(row.get('event') or '').strip()
        end = parse_end(row.get('end') or '')
        if (not cond or not event or not end or end >= now
                or row.get('accepting') is not True):
            continue
        wanted_by_event.setdefault(event, set()).add(cond)

    checked_events = 0
    closed = set()
    known_open = set()
    unknown = set()
    errors = []

    def audit(event, wanted):
        payload = fetch_event(event)
        if not isinstance(payload, list) or len(payload) != 1:
            raise ValueError('event payload is not one exact event')
        markets = {
            str(market.get('conditionId') or '').lower(): market
            for market in (payload[0].get('markets') or [])
            if isinstance(market, dict) and market.get('conditionId')
        }
        event_closed = False
        unknown_local = []
        closed_local = []
        open_local = []
        for cond in sorted(wanted):
            market = markets.get(cond)
            if not isinstance(market, dict):
                unknown_local.append(cond)
                continue
            if (market.get('closed') is True
                    or market.get('active') is False
                    or market.get('acceptingOrders') is False):
                closed_local.append(cond)
            elif (market.get('closed') is False
                  and market.get('active') is not False
                  and market.get('acceptingOrders') is True):
                open_local.append(cond)
            else:
                unknown_local.append(cond)
        return closed_local, open_local, unknown_local

    if wanted_by_event:
        with ThreadPoolExecutor(max_workers=min(max_workers,
                                                len(wanted_by_event))) as pool:
            jobs = {
                pool.submit(audit, event, wanted): event
                for event, wanted in sorted(wanted_by_event.items())
            }
            for future in as_completed(jobs):
                event = jobs[future]
                checked_events += 1
                try:
                    closed_local, open_local, unknown_local = future.result()
                except Exception as exc:  # noqa: BLE001 - status is evidence
                    errors.append({
                        'event': event,
                        'type': type(exc).__name__,
                        'error': str(exc),
                    })
                    unknown.update(wanted_by_event[event])
                    continue
                closed.update(closed_local)
                known_open.update(open_local)
                unknown.update(unknown_local)

    return {
        'complete': not errors and not unknown,
        'checked_events': checked_events,
        'candidate_conditions': sum(len(v) for v in wanted_by_event.values()),
        'closed_conditions': sorted(closed),
        'open_conditions': sorted(known_open),
        'unknown_conditions': sorted(unknown),
        'errors': errors,
    }


def _expired(r, now, fresh=False):
    """Whether a universe row is known closed (not merely past gamma endDate)."""
    seen = r.get('seen')
    if seen is None:
        # Every row emitted by universe() carries `seen`.  A legacy row with
        # no refresh timestamp cannot prove the market is still live; keeping
        # it forever (the old acceptingOrders=True path) requested books for
        # long-dead markets.  The next successful refresh re-adds it with a
        # timestamp if it is genuinely still active.
        return True
    if now - float(seen) > SEEN_GRACE:
        # A row that has not been refreshed for a week is not kept alive by a
        # stale acceptingOrders=True snapshot.
        return True
    accepting = r.get('accepting')
    if accepting is False:
        return True
    end = parse_end(r.get('end') or '')
    if accepting is True:
        # Only a row refreshed in THIS scan can extend membership indefinitely
        # past endDate.  An old snapshot cannot keep a resolved market alive
        # forever just because Gamma once said acceptingOrders=True.
        return bool(not fresh and end
                    and end < now - STALE_ACCEPTING_END_GRACE)
    return bool(end and end < now - END_GRACE)

def collection_universe(old_rows, *, fresh_rows=None, closed=None, force=False,
                        now=None):
    """Return the V4 collection set with a stable, settlement-safe lifetime.

    A market enters the active set only when it is an accepting
    ``highest-temperature`` market with at least $500 of current 24h volume.
    Once admitted, a non-closed row is retained after a volume dip until its
    endDate grace expires.  Dropping it on the first sub-$500 refresh would
    stop both book snapshots and the authoritative print sweep mid-position and
    would make the pre-dip tape look complete when it is not.
    """
    now = time.time() if now is None else float(now)
    closed = {str(value) for value in (closed or ()) if value}
    if fresh_rows is None:
        scan_closed = set()
        fresh = universe(force=force, closed_cids=scan_closed)
        closed.update(scan_closed)
    else:
        if not isinstance(fresh_rows, list):
            raise ValueError('fresh_rows must be a list')
        fresh = fresh_rows
    fresh_by_cond = {row.get('conditionId'): row for row in fresh
                     if isinstance(row, dict) and row.get('conditionId')}
    out = []
    seen = set()

    def accepted(row, *, fresh_scan):
        cond = row.get('conditionId')
        if not cond or cond in seen or cond in closed:
            return False
        if BACKTEST_FAMILY_TOKEN not in str(row.get('slug') or ''):
            return False
        if fresh_scan and not is_backtest_market(row):
            return False
        # Retained rows must carry the narrow-policy admission marker.  They
        # may drop below $500 after admission, but they cannot retain a
        # legacy all-weather or unmarked low-volume row.
        if not fresh_scan and str(row.get('policy') or '') != 'highest-temperature>=500':
            return False
        if _expired(row, now, fresh=bool(fresh_scan)):
            return False
        return True

    # Fresh qualifying rows first.  These are the only rows that can enter the
    # collection set; a retained legacy row cannot bypass the $500 admission
    # gate merely by being old.
    for row in fresh:
        if accepted(row, fresh_scan=True):
            seen.add(row['conditionId'])
            out.append(row)

    # Retain previously admitted family members through settlement after their
    # volume dips.  A fresh Gamma row wins for mutable metadata, and an explicit
    # closed/inactive response still evicts the condition.
    for old in old_rows or []:
        if not isinstance(old, dict):
            continue
        cond = old.get('conditionId')
        if not cond or cond in seen or cond in closed:
            continue
        row = dict(fresh_by_cond.get(cond, old))
        # A legacy row that never passed the family/volume policy is not
        # grandfathered in.  When we have a fresh Gamma row, decide admission
        # from that row; otherwise trust the persisted row only if it carries
        # the explicit narrow-policy marker.
        explicit_policy = str(old.get('policy') or '') == 'highest-temperature>=500'
        if cond not in fresh_by_cond and not explicit_policy:
            continue
        if not accepted(row, fresh_scan=False):
            continue
        seen.add(cond)
        out.append(row)
    return _policy_rows(out)


def load_disk_universe(path='data/tape/universe.json'):
    """Last committed universe ([] if missing/corrupt).  Best-effort on purpose:
    a torn file must never stop the writer -- merge_universe() treats [] as
    'no prior membership'."""
    try:
        d = json.load(open(path))
        return d if isinstance(d, list) else []
    except Exception:
        return []

def merge_universe(old, new, now=None, closed=None):
    """Union of tracked buckets: keep every not-yet-expired old member and let
    fresh rows win on conflict.

    Gamma's event paging is unreliable -- a refresh can return a strict subset
    of the live universe (observed 728 -> 348 buckets at 17:13 CST with 17:02
    still at 728; single-page fetches returned 100/100/100/58/0 rows).  Blindly
    accepting a partial set silently EVICTS live markets: the recorder stops
    writing their books, the desk marks held inventory stale (66% stale / flat
    mark inflated), and the sweeper stops pulling their prints.  The safe
    direction is monotone union: membership only shrinks through a known
    `accepting=False`, an explicit closed/inactive id from the same Gamma scan,
    a 48h endDate grace, a 7d no-refresh timeout, or a legacy row without a
    refresh timestamp, never through an unlucky fetch.
    """
    now = time.time() if now is None else now
    fresh = {r.get('conditionId'): r for r in (new or []) if r.get('conditionId')}
    closed = {str(key) for key in (closed or ()) if key}
    out, seen = [], set()
    for r in old or []:
        key = r.get('conditionId')
        if not key or key in seen: continue
        if key in closed: continue
        is_fresh = key in fresh
        r = fresh.get(key, r)                      # fresh fields win
        if _expired(r, now, fresh=is_fresh): continue
        seen.add(key); out.append(r)
    for r in new or []:
        key = r.get('conditionId')
        if not key or key in seen: continue
        if key in closed: continue
        if _expired(r, now, fresh=True): continue
        seen.add(key); out.append(r)
    return out

def apply_closure_audit(rows, *, closed, now=None):
    """Apply the recorder's bounded post-end lifecycle after a status audit.

    Explicit closed ids win immediately. Rows that Gamma still labels accepting
    are retained only until the local 12h post-end grace expires; without this
    pass those stale rows had no eviction path when the audit returned
    ``closed=[]``. The helper is pure so the lifecycle can be regression-tested.
    """
    return merge_universe(
        rows, [], closed=closed, now=time.time() if now is None else now)


def load_target_active_supplement(path=TARGET_ACTIVE_SUPPLEMENT, *, now=None):
    """Load active low-volume/high+low temperature L2 membership rows.

    These rows come from the separately validated L2 membership journal.  They
    bypass the V4 $500 volume admission gate but not accepting/expiry checks.
    """
    now = time.time() if now is None else float(now)
    try:
        rows = json.load(open(path))
    except Exception:
        return []
    if not isinstance(rows, list):
        return []
    out = []
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        condition = str(row.get('conditionId') or '')
        if (not condition or condition in seen
                or row.get('policy') != 'target-active-temperature-v1'
                or row.get('accepting') is not True
                or not row.get('yes') or not row.get('no')
                or _expired(row, now, fresh=False)):
            continue
        seen.add(condition)
        out.append(dict(row))
    return out


def effective_trade_universe(base_rows, supplement_rows, *, now=None):
    """Union authoritative base rows with validated target-active membership.

    The recorder-owned base list must not be re-expired here: a fresh Gamma row
    can remain accepting after endDate while resolution is pending.  The
    supplement loader already applied its own accepting/expiry checks.
    """
    now = time.time() if now is None else float(now)
    out = []
    seen = set()
    for row in base_rows or []:
        if not isinstance(row, dict):
            continue
        condition = str(row.get('conditionId') or '')
        if not condition or condition in seen:
            continue
        seen.add(condition)
        out.append(dict(row))
    for row in supplement_rows or []:
        if not isinstance(row, dict):
            continue
        condition = str(row.get('conditionId') or '')
        if not condition or condition in seen:
            continue
        if _expired(row, now, fresh=False):
            continue
        seen.add(condition)
        out.append(dict(row))
    return out


def load_extra(path=EXTRA_UNI):
    """Non-weather tracked markets (written by nonweather_universe.py).  Best
    effort: a missing/corrupt file just means 'no extras this cycle'."""
    try:
        rows = json.load(open(path))
    except Exception:
        return []
    if not isinstance(rows, list):
        return []
    now = time.time()
    return [r for r in rows if r.get('conditionId') and r.get('yes') and r.get('no')
            and parse_end(r.get('end') or '') > now]


def _normalize_book_levels(book, token, side):
    """Validate one complete REST book side without discarding any level.

    The CLOB ``/books`` response is the authoritative same-response snapshot.
    Returning the raw list preserved both the touch and every deeper level; a
    malformed level anywhere on either side is an integrity failure, not a
    reason to silently publish a partial book.
    """
    raw = book.get(side) if isinstance(book, dict) else None
    if not isinstance(raw, list):
        raise RuntimeError(
            f'invalid depth level: {token} {side} must be a list')
    out = []
    seen_prices = set()
    for index, level in enumerate(raw):
        if not isinstance(level, dict):
            raise RuntimeError(
                f'invalid depth level: {token} {side}[{index}] is not an object')
        try:
            price = float(level.get('price'))
            size = float(level.get('size'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise RuntimeError(
                f'invalid depth level: {token} {side}[{index}] price/size') from exc
        if (not math.isfinite(price) or not (0.0 <= price <= 1.0)
                or not math.isfinite(size) or size < 0.0):
            raise RuntimeError(
                f'invalid depth level: {token} {side}[{index}] out of range')
        if price in seen_prices:
            raise RuntimeError(
                f'invalid depth level: {token} {side}[{index}] duplicate price')
        seen_prices.add(price)
        # The exchange's canonical decimal spelling is retained.  Zero-size
        # levels are legal in a REST response but carry no executable depth;
        # keep the row as observed so provenance stays complete.
        out.append({
            'price': str(level.get('price')),
            'size': str(level.get('size')),
        })
    return out


def _rest_depth(book, token, required):
    """Return the four complete sides for one REST token response."""
    if not isinstance(book, dict):
        return None
    bids = _normalize_book_levels(book, token, 'bids')
    asks = _normalize_book_levels(book, token, 'asks')
    if required and (not bids and not asks):
        # Empty books are handled by snap_books tombstones; a full depth row
        # must never be invented from an absent side.
        raise RuntimeError(
            f'invalid depth level: {token} has neither bids nor asks')
    return {'bids': bids, 'asks': asks}


def _book_server_provenance(book, token, *, required):
    """Return the exchange book timestamp and hash for one token.

    The REST response timestamp is the exchange's state clock, not the local
    request time.  Keeping it separate from ``ts`` (the time the complete
    snapshot became readable) is required to distinguish quote age from
    response latency.  Production collection fails closed when either field is
    absent so an API change cannot silently degrade the tape to approximate
    local timestamps.
    """
    raw_ts = book.get('timestamp') if isinstance(book, dict) else None
    raw_hash = book.get('hash') if isinstance(book, dict) else None
    try:
        book_ts_ms = int(str(raw_ts))
    except (TypeError, ValueError, OverflowError):
        book_ts_ms = None
    if book_ts_ms is not None and book_ts_ms < 100_000_000_000:
        # Polymarket's market-channel/REST timestamp is epoch milliseconds.
        # A seconds value would silently look ~1000x too old.
        book_ts_ms = None
    book_hash = str(raw_hash or '').strip()
    if required and (book_ts_ms is None or not book_hash):
        raise RuntimeError(
            'book snapshot incomplete: server timestamp/hash missing for '
            f'{token}')
    return book_ts_ms, (book_hash or None)


def snap_books(uni, fh, budget=None, workers=1, state=None,
               allow_empty=False, write_tombstones=None, tombstone_fh=None,
               commit_path=None, require_book_provenance=False, executor=None):
    """One book snapshot pass.

    When ``state`` is given, per-token last-seen timestamps are kept and passed
    to books() as ``stale_first`` so a budgeted pass always starts with the
    least recently covered chunk (10-19: a slow chunk starved 512 minutes).

    ``allow_empty`` permits markets with genuinely empty books in either feed.
    Missing tokens are first retried in a small batch, then verified
    one-by-one; only a successful empty response is accepted.  A fetch error
    still fails closed.

    ``write_tombstones`` persists a clearing row for a returned book with no
    usable top-of-book.  It defaults to on for ``allow_empty`` feeds; the
    weather main feed opts in explicitly.
    """
    if write_tombstones is None:
        write_tombstones = allow_empty
    if budget is not None and (not math.isfinite(float(budget)) or budget <= 0):
        raise ValueError('book budget must be finite and positive')
    started_mono = time.monotonic()
    now = time.time()
    request_ts = int(now)
    main_before = _handle_size(fh)
    sidecar_before = _handle_size(tombstone_fh)

    def take_budget():
        """Remaining time in this snapshot, or raise when it is exhausted."""
        if budget is None:
            return None
        left = budget - (time.monotonic() - started_mono)
        if left <= 0:
            raise RuntimeError('book snapshot incomplete: budget exhausted')
        return left
    # `merge_universe` deliberately keeps recently ended markets for
    # settlement, but CLOB no longer returns their books.  They are not part
    # of a live book snapshot; including them would make every complete fetch
    # look partial forever.
    active_uni = [r for r in uni
                  if r.get('accepting') is True
                  or not r.get('end') or parse_end(r['end']) == 0
                  or parse_end(r['end']) > now]
    toks = [t for r in active_uni for t in (r['yes'], r['no'])]
    seen = None
    if state is not None:
        seen = state.setdefault('book_seen', {})
        now0 = time.time()
        # bound memory: drop entries not in the current universe
        if len(seen) > 4 * len(toks):
            keep = set(toks)
            state['book_seen'] = seen = {k: v for k, v in seen.items() if k in keep}
    expected = set(toks)
    bk = books(toks, budget=take_budget(), workers=workers, stale_first=seen,
               touch_stale=True, strict=True, executor=executor)
    if not isinstance(bk, dict):
        raise RuntimeError('book snapshot incomplete: non-object response')
    foreign = set(bk) - expected
    if foreign:
        raise RuntimeError(
            f'book snapshot incomplete: foreign token(s) {sorted(foreign)}')
    missing = expected - set(bk)
    # Shared with the normal-row loop below: a returned book with one empty
    # side must be tombstoned with the same explicit evidence.
    confirmed_empty: set[str] = set()
    empty_evidence: dict[str, str] = {}
    if missing:
        # The batch endpoint can omit a token transiently.  An omission is
        # not immediately empty evidence: retry it once, then probe each
        # remaining token individually.  A repeated empty-array result from
        # that individual probe is explicit no-book evidence and may be
        # committed as a tombstone.  It never creates a synthetic quote.
        try:
            retry = books(sorted(missing), budget=take_budget(),
                          workers=workers, strict=True, executor=executor)
        except RuntimeError as exc:
            if 'budget exhausted' in str(exc):
                raise
            raise RuntimeError(
                'book snapshot incomplete: empty verification failed') from exc
        if not isinstance(retry, dict):
            raise RuntimeError('book snapshot incomplete: non-object retry')
        foreign = set(retry) - set(missing)
        if foreign:
            raise RuntimeError(
                f'book snapshot incomplete: foreign token(s) {sorted(foreign)}')
        if retry:
            bk.update(retry)
            missing = expected - set(bk)
        if missing and allow_empty:
            still_missing = sorted(missing)
            probes = books(still_missing, budget=take_budget(),
                           workers=workers, strict=True, executor=executor)
            if not isinstance(probes, dict):
                raise RuntimeError('book snapshot incomplete: non-object empty probe')
            foreign = set(probes) - set(still_missing)
            if foreign:
                raise RuntimeError(
                    f'book snapshot incomplete: foreign token(s) {sorted(foreign)}')
            omitted_empty: set[str] = set()
            for token in still_missing:
                book = probes.get(token)
                if not isinstance(book, dict):
                    # ``books()`` returns only returned book objects.  A
                    # successful individual probe that omits the token is a
                    # repeated empty response, not a transport failure.
                    empty_evidence[token] = 'rest_omitted_empty_confirmation'
                    confirmed_empty.add(token)
                    omitted_empty.add(token)
                    continue
                explicit_empty = (
                    isinstance(book.get('bids'), list)
                    and isinstance(book.get('asks'), list)
                    and not book['bids'] and not book['asks'])
                if explicit_empty:
                    _book_server_provenance(book, token, required=True)
                    empty_evidence[token] = 'rest_explicit_empty_book'
                    confirmed_empty.add(token)
                else:
                    raise RuntimeError(
                        'book snapshot incomplete: '
                        f'empty probe returned non-empty book for {token}')
                bk[token] = book
                if seen is not None:
                    seen[token] = int(time.time())
            missing = expected - set(bk) - omitted_empty
        if missing and allow_empty:
            raise RuntimeError(
                f'book snapshot incomplete: unconfirmed empty token(s) '
                f'{sorted(missing)}')
        if missing and not allow_empty:
            raise RuntimeError(
                f'book snapshot incomplete: {len(expected) - len(missing)}/'
                f'{len(expected)} tokens returned')
    # A retained book object with both sides explicitly empty is positive
    # evidence even when it arrived in the recovery batch rather than the
    # final per-token probe.  Tag it only after all omissions are resolved.
    for token in expected:
        book = bk.get(token)
        if not (isinstance(book, dict)
                and isinstance(book.get('bids'), list)
                and isinstance(book.get('asks'), list)
                and not book['bids'] and not book['asks']):
            continue
        if require_book_provenance:
            _book_server_provenance(book, token, required=True)
        empty_evidence[token] = 'rest_returned_book_without_touch'
        confirmed_empty.add(token)
    if budget is not None and time.monotonic() - started_mono > budget:
        raise RuntimeError('book snapshot incomplete: budget exhausted')
    # Timestamp the completed snapshot, not the request start.  A slow request
    # must never make data that arrived later appear visible to an earlier
    # decision.  request_ts records the start separately for audit.
    observed_at = time.time()
    completion_ts = int(observed_at)
    observed_ts_ms = int(observed_at * 1000)
    ts = completion_ts
    n = 0
    normal_rows, tombstone_rows = [], []

    def write_tombstone(row, tokens):
        labels = []
        for token in tokens:
            if token in empty_evidence:
                labels.append(empty_evidence[token])
            elif token in confirmed_empty:
                labels.append('rest_explicit_empty_book')
            else:
                # A returned book object with an empty side but no executable
                # touch is still REST evidence, not a generic omission.
                labels.append('rest_returned_book_without_touch')
        evidence = sorted(set(labels))
        tombstone_rows.append(dict(
            ts=ts, request_ts=request_ts, cond=row['conditionId'],
            slug=row['slug'], tick=row.get('tick') or 0.001, empty=True,
            empty_tokens=tokens, empty_evidence='+'.join(evidence)))

    for r in active_uni:
        by, bn = bk.get(r['yes']), bk.get(r['no'])
        # Mark the tokens as fetched even when one side has no bids/asks: such
        # a bucket is not quotable, but leaving it permanently "oldest" made
        # stale_first spend every budget retrying it and starve healthy chunks
        # (10-20: 199 conditions stayed >30min stale while the tape was alive).
        if seen is not None:
            seen[r['yes']] = ts
            seen[r['no']] = ts
        yb, ybz = best(by['bids'], 'bid') if by else (None, 0.0)
        ya, yaz = best(by['asks'], 'ask') if by else (None, 0.0)
        nb, nbz = best(bn['bids'], 'bid') if bn else (None, 0.0)
        na, naz = best(bn['asks'], 'ask') if bn else (None, 0.0)
        empty_tokens = []
        if by is None or yb is None or ya is None:
            empty_tokens.append(r['yes'])
        if bn is None or nb is None or na is None:
            empty_tokens.append(r['no'])
        if empty_tokens:
            # A returned book with no usable top of book is as unquotable as
            # an omitted token.  Persist a tombstone for the extra feed so a
            # consumer cannot keep using the prior non-empty quote.
            if write_tombstones:
                write_tombstone(r, empty_tokens)
            continue
        try:
            prices = (float(yb), float(ya), float(nb), float(na))
        except (TypeError, ValueError, OverflowError):
            if write_tombstones:
                write_tombstone(r, [r['yes'], r['no']])
            continue
        if any(not math.isfinite(p) or not (0.0 <= p <= 1.0) for p in prices):
            if write_tombstones:
                write_tombstone(r, [r['yes'], r['no']])
            continue
        yb, ya, nb, na = prices
        if yb > ya or nb > na:          # crossed / corrupt book
            if write_tombstones:
                write_tombstone(r, [r['yes'], r['no']])
            continue
        yes_book_ts_ms, yes_book_hash = _book_server_provenance(
            by, r['yes'], required=require_book_provenance)
        no_book_ts_ms, no_book_hash = _book_server_provenance(
            bn, r['no'], required=require_book_provenance)
        yes_depth = _rest_depth(by, r['yes'], require_book_provenance)
        no_depth = _rest_depth(bn, r['no'], require_book_provenance)
        normal_rows.append(dict(
            ts=ts, request_ts=request_ts,
            request_ts_ms=int(now * 1000), observed_ts_ms=observed_ts_ms,
            cond=r['conditionId'], slug=r['slug'],
            tick=r.get('tick') or 0.001,
            yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
            yes_bid_sz=ybz, no_bid_sz=nbz, yes_ask_sz=yaz,
            no_ask_sz=naz,
            yes_book_ts_ms=yes_book_ts_ms, no_book_ts_ms=no_book_ts_ms,
            yes_book_hash=yes_book_hash, no_book_hash=no_book_hash,
            yes_bid_levels=yes_depth['bids'], yes_ask_levels=yes_depth['asks'],
            no_bid_levels=no_depth['bids'], no_ask_levels=no_depth['asks'],
            book_depth_source='rest_same_response'))
        n += 1
    _commit_book_snapshot(normal_rows, tombstone_rows, fh, tombstone_fh)
    if commit_path:
        if len(normal_rows) + len(tombstone_rows) != len(active_uni):
            raise BookCommitError(
                'book commit receipt row count does not match universe')
        receipt = dict(
            version=1,
            snapshot_ts=ts,
            request_ts=request_ts,
            committed_at=time.time(),
            expected_conditions=len(active_uni),
            normal_rows=len(normal_rows),
            tombstone_rows=len(tombstone_rows),
            main_before=main_before,
            main_after=_handle_size(fh),
            sidecar_before=sidecar_before,
            sidecar_after=_handle_size(tombstone_fh),
        )
        try:
            atomic_write_json(commit_path, receipt)
        except Exception as exc:
            raise BookCommitError(f'book commit receipt failed: {exc}') from exc
    return n


def snap_main_books(uni, fh, *, budget=None, workers=1, state=None,
                    tombstone_fh=None, commit_path=None, executor=None):
    """Snapshot the weather feed, accepting only individually verified empties."""
    return snap_books(
        uni, fh, budget=budget, workers=workers, state=state,
        allow_empty=True, write_tombstones=True,
        tombstone_fh=tombstone_fh, commit_path=commit_path,
        require_book_provenance=True, executor=executor)


_TRADE_PROVENANCE_FIELDS = (
    ('transactionHash', ('transactionHash', 'transaction_hash')),
    ('outcome', ('outcome',)),
    ('outcomeIndex', ('outcomeIndex', 'outcome_index')),
    ('makerAddress', ('makerAddress', 'maker_address')),
    ('takerAddress', ('takerAddress', 'taker_address')),
    ('orderHash', ('orderHash', 'order_hash')),
    ('blockNumber', ('blockNumber', 'block_number')),
    ('logIndex', ('logIndex', 'log_index')),
    ('feeRateBps', ('feeRateBps', 'fee_rate_bps')),
)


def _trade_provenance(t):
    """Canonical public-print provenance fields.

    Data API v2 has used both camelCase and snake_case field names.  Preserve
    transaction/outcome/role fields on the tape even when the feed changes
    spelling; these fields are required to join fills to settlements and to
    reproduce taker/maker economics.
    """
    out = {}
    for target, aliases in _TRADE_PROVENANCE_FIELDS:
        for alias in aliases:
            value = t.get(alias)
            if value is not None:
                out[target] = value
                break
    return out


def _head_key(t, include_cond=True):
    """Stable dedup identity for one API participant row.

    Economic fields plus wallet are insufficient: two distinct transactions
    from the same wallet can have identical time/token/price/size/side. Keep
    the on-chain provenance in the identity so neither row is silently lost.
    """
    ts = int(t.get('timestamp') or t.get('ts') or 0)
    tx = str(t.get('transactionHash') or t.get('transaction_hash') or '').lower()
    order = str(t.get('orderHash') or t.get('order_hash') or '').lower()
    log_index = t.get('logIndex', t.get('log_index'))
    wallet = str(t.get('proxyWallet') or t.get('wallet') or '').lower()
    base = (ts,)
    if include_cond:
        base += (t.get('conditionId') or t.get('cond'),)
    return (*base, t.get('asset'), float(t.get('price') or 0),
            float(t.get('size') or 0), t.get('side'), wallet,
            tx, order, log_index)


def normalize_trade(t):
    """Return a validated tape row, or None for a malformed API row.

    The public feeds occasionally emit rows with missing/string numeric fields
    or an unexpected side.  Direct indexing used to crash the recorder or write
    a bad row into the append-only tape.  Normalize once at the boundary.
    """
    if not isinstance(t, dict):
        return None
    try:
        ts = int(t.get('timestamp') or t.get('ts') or 0)
        price = float(t.get('price'))
        size = float(t.get('size'))
    except (TypeError, ValueError, OverflowError):
        return None
    side = str(t.get('side') or '').upper()
    asset = str(t.get('asset') or t.get('token_id') or '')
    if (ts <= 0 or not asset
            or not math.isfinite(price) or not math.isfinite(size)
            or not (0.0 <= price <= 1.0)
            or not (size > 0.0) or side not in ('BUY', 'SELL')):
        return None
    wallet = t.get('proxyWallet') or t.get('proxy_wallet') or t.get('wallet')
    cond = t.get('conditionId') or t.get('condition_id') or t.get('cond')
    row = dict(t, ts=ts, price=price, size=size, side=side,
               asset=asset, wallet=wallet)
    if cond:
        row['conditionId'] = cond
    row.update(_trade_provenance(t))
    return row


def _v2_trade_page(payload):
    """Return ``(rows, next_cursor, has_more)`` for a v2 trades envelope.

    A malformed envelope is an incomplete capture, not an empty terminal page.
    Callers must fail closed instead of advancing past data they did not see.
    """
    if not isinstance(payload, dict):
        raise ValueError(f'trade feed returned {type(payload).__name__}, not an object')
    rows = payload.get('data')
    pagination = payload.get('pagination')
    if not isinstance(rows, list) or not isinstance(pagination, dict):
        raise ValueError('trade feed did not return the v2 data/pagination envelope')
    has_more = pagination.get('has_more')
    next_cursor = pagination.get('next_cursor')
    if not isinstance(has_more, bool):
        raise ValueError('trade feed pagination.has_more must be boolean')
    if has_more and (not isinstance(next_cursor, str) or not next_cursor):
        raise ValueError('trade feed says has_more but omitted next_cursor')
    if not has_more and next_cursor is not None:
        raise ValueError('terminal trade page unexpectedly has next_cursor')
    return rows, (next_cursor if has_more else None), has_more


def _fetch_v2_trade_page(url, *, timeout):
    """Fetch one v2 page, retrying one transient malformed/empty response.

    ``pmlib.fetch`` deliberately returns ``None`` after exhausting its own
    transport attempts.  The recorder calls it with a short budget, so a
    single transient null response previously escaped as ``trade err`` and
    made an otherwise healthy tape look degraded.  Keep the envelope strict,
    but give a page one bounded second attempt before surfacing failure.
    """
    last_error = None
    for attempt in range(2):
        payload = fetch(url, force=True, timeout=timeout, tries=1)
        try:
            return _v2_trade_page(payload)
        except ValueError as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(0.2)
    raise last_error


def seed_seen(path, window, now=None, include_cond=True):
    """Rebuild the in-memory dedup set after a recorder restart.

    Without this, every restart re-appends the last 30 minutes of the global
    feed (and 24h of extra-market trades) to the raw JSONL files.  Downstream
    readers dedup, but the raw tape must not contain duplicate prints.
    """
    now = int(time.time() if now is None else now)
    seen = set()
    if not os.path.exists(path):
        return seen
    for line in open(path, errors='ignore'):
        try:
            t = json.loads(line)
            ts = int(t.get('timestamp') or t.get('ts') or 0)
            if ts and now - ts <= window:
                seen.add(_head_key(t, include_cond=include_cond))
        except Exception:
            continue
    return seen

def poll_extra_trades(extra, fh, state, limit=500, window=86400, budget=None,
                      max_pages=20):
    """Per-market trades for the non-weather universe.

    Data API v2 is condition-filtered and cursor-paged.  A single page is not
    a complete poll: a busy market can emit more than 500 prints between two
    visits.  Follow ``next_cursor`` to its terminal page and fail closed at the
    safety cap rather than silently dropping the remainder.
    """
    if int(max_pages) <= 0:
        raise ValueError('max_pages must be positive')
    seen = state.setdefault('seen_extra', set())
    now = int(time.time())
    if len(seen) > 200000:
        state['seen_extra'] = seen = {k for k in seen if now - k[0] < window}
    added = 0
    rows = list(extra)
    if budget is not None:
        random.shuffle(rows)
    t0 = time.monotonic()
    for r in rows:
        cursor = None
        page_count = 0
        while True:
            left = (budget - (time.monotonic() - t0)) if budget is not None else 30
            if budget is not None and left <= 0:
                if cursor is not None:
                    raise RuntimeError(
                        'non-weather trade pagination budget exhausted')
                break
            if page_count >= int(max_pages):
                raise RuntimeError(
                    'non-weather trade pagination reached page cap '
                    f'{max_pages}')
            params = {
                'condition': r['conditionId'],
                'limit': limit,
                'takerOnly': 'false',
            }
            if cursor is not None:
                params['cursor'] = cursor
            query = urllib.parse.urlencode(params)
            try:
                page_rows, next_cursor, has_more = _fetch_v2_trade_page(
                    f"{DATA}/v2/trades?{query}",
                    timeout=max(1, min(30, left)))
            except ValueError as exc:
                if 'returned NoneType, not an object' not in str(exc):
                    raise
                # The global per-market feed is supplemental; a null response
                # after the bounded retry is an availability event, not a
                # reason to abort the main recorder loop.  The next visit
                # retries the same condition from its beginning.
                break
            page_count += 1
            ingest_ts = int(time.time())
            for raw in page_rows:
                t = normalize_trade(raw)
                if t is None:
                    continue
                ts = t['ts']
                if not ts or ts < now - window:
                    continue
                allowed = {str(r.get('yes') or ''), str(r.get('no') or '')}
                if str(t.get('asset') or '') not in allowed:
                    # The market-filtered feed can return foreign assets.  Never
                    # stamp a foreign token with this conditionId.
                    continue
                # Include the wallet.  Distinct wallets can execute the same
                # economic print at the same second; keying without it silently
                # drops the second trade.
                k = _head_key(t, include_cond=False)
                if k in seen:
                    continue
                seen.add(k)
                fh.write(json.dumps(dict(
                    ts=ts, cond=r['conditionId'], price=t['price'],
                    size=t['size'], side=t['side'], asset=t['asset'],
                    wallet=t.get('wallet'), bucket=r.get('bucket') or '',
                    ingest_ts=ingest_ts, **_trade_provenance(t))) + chr(10))
                added += 1
            if not has_more:
                break
            cursor = next_cursor
    fh.flush()
    return added


def poll_trades(uni, fh, state, max_pages=2, window=1800, extra=None,
                extra_fh=None, budget=None):
    """Capture the global tape.

    Data API v2 exposes a keyset cursor instead of the retired v1 offsets.  We
    poll the newest pages every few seconds and de-duplicate; the authoritative
    per-market sweeper remains the ground truth for capture coverage.
    """
    mkt = {r['conditionId']: (fh, r) for r in uni}
    for r in (extra or []):
        mkt.setdefault(r['conditionId'], (extra_fh, r))
    seen = state.setdefault('seen', set())
    now = int(time.time())
    if len(seen) > 200000:
        state['seen'] = seen = {k for k in seen if now - k[0] < 7200}
    added = 0
    poll_result = {
        'ok': False,
        'pages_fetched': 0,
        'rows_added': 0,
        'error': None,
    }
    state['trade_poll_result'] = poll_result
    t0 = time.monotonic()
    cursor = None
    for page in range(max_pages):
        left = (budget - (time.monotonic() - t0)) if budget is not None else 30
        if budget is not None and left <= 0:
            if not poll_result['pages_fetched']:
                poll_result['error'] = 'trade poll budget exhausted before a page completed'
            break
        # Preserve both visible counterparties of every transaction.  The
        # endpoint defaults to takerOnly=true, which omits maker-side rows.
        params = {'limit': 500, 'takerOnly': 'false'}
        if cursor is not None:
            params['cursor'] = cursor
        try:
            page_rows, cursor, has_more = _fetch_v2_trade_page(
                f"{DATA}/v2/trades?{urllib.parse.urlencode(params)}",
                timeout=max(1, min(30, left)))
        except ValueError as exc:
            if 'returned NoneType, not an object' not in str(exc):
                raise
            # A null supplemental page is retried on the next poll.  Do not
            # advance the cursor or emit a synthetic trade row.
            poll_result['error'] = str(exc)
            break
        poll_result['pages_fetched'] += 1
        if not page_rows:
            break
        ingest_ts = int(time.time())
        for raw in page_rows:
            t = normalize_trade(raw)
            if t is None:
                continue
            if now - t['ts'] > window: continue
            cid = t.get('conditionId')
            ent = mkt.get(cid)
            if not ent: continue
            target, row = ent
            if target is None: continue
            allowed = {str(row.get('yes') or ''), str(row.get('no') or '')}
            if str(t.get('asset') or '') not in allowed:
                # The global feed is a supplement and has occasionally carried
                # a foreign asset under a target conditionId.
                continue
            k = _head_key(t, include_cond=True)
            if k in seen: continue
            seen.add(k)
            target.write(json.dumps(dict(
                ts=t['ts'], cond=cid, price=t['price'], size=t['size'],
                side=t['side'], asset=t['asset'], wallet=t.get('wallet'),
                bucket=row.get('bucket') or '', ingest_ts=ingest_ts,
                **_trade_provenance(t))) + chr(10))
            added += 1
        if not has_more:
            break
    poll_result['rows_added'] = added
    poll_result['ok'] = (
        poll_result['pages_fetched'] > 0 and poll_result['error'] is None)
    poll_result['completed_at_epoch'] = time.time()
    fh.flush()
    if extra_fh is not None:
        extra_fh.flush()
    return added


def publish_trade_feed_status(path, poll_result, state, *, now=None):
    """Persist proof that a trade poll completed, including empty pages.

    The trade tape only changes when a matching trade occurs.  Without this
    sidecar a quiet but healthy feed becomes indistinguishable from a dead
    writer after the source-age threshold.  Failures retain the last success
    so consumers can distinguish stale data from an actively failing feed.
    """
    current = time.time() if now is None else float(now)
    previous = state.get('trade_feed_status')
    if not isinstance(previous, dict):
        try:
            with open(path, encoding='utf-8') as fh:
                previous = json.load(fh)
        except (OSError, ValueError, TypeError):
            previous = {}
    ok = bool(poll_result.get('ok'))
    last_success = current if ok else previous.get('last_success_epoch')
    prior_failures = previous.get('consecutive_failures', 0)
    if not isinstance(prior_failures, int) or isinstance(prior_failures, bool):
        prior_failures = 0
    failures = 0 if ok else prior_failures + 1
    payload = {
        'schema': 'poly_weather.trade_feed_status_v1',
        'status': 'fresh' if ok else 'failed',
        'updated_at_epoch': current,
        'updated_at_utc': datetime.datetime.fromtimestamp(
            current, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'last_attempt_epoch': current,
        'last_success_epoch': last_success,
        'consecutive_failures': failures,
        'last_pages_fetched': int(poll_result.get('pages_fetched') or 0),
        'last_rows_added': int(poll_result.get('rows_added') or 0),
        'last_error': None if ok else str(
            poll_result.get('error') or 'trade poll failed'),
        'successful_empty_poll': bool(ok and not poll_result.get('rows_added')),
    }
    atomic_write_json(path, payload)
    state['trade_feed_status'] = payload
    return payload

def parse_args(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('--minutes', type=float, default=30)
    ap.add_argument('--book-every', type=int, default=60)
    ap.add_argument('--book-budget', type=float, default=90,
                    help='seconds allowed for one complete book snapshot')
    ap.add_argument('--book-workers', type=int, default=8,
                    help='parallel CLOB book requests per snapshot')
    ap.add_argument('--extra-book-budget', type=float, default=60,
                    help='seconds allowed for one non-weather book snapshot')
    ap.add_argument('--extra-book-workers', type=int, default=4,
                    help='parallel CLOB requests for non-weather books')
    ap.add_argument('--trade-every', type=int, default=4)
    ap.add_argument('--refresh-every', type=int, default=1800)
    ap.add_argument('--extra-trade-every', type=int, default=60,
                    help='per-market trades poll for the non-weather universe')
    ap.add_argument('--no-extra', action='store_true',
                    help='disable the non-weather feed (default for V4)')
    a = ap.parse_args(argv)
    if not math.isfinite(a.book_budget) or a.book_budget <= 0:
        ap.error('--book-budget must be positive')
    if a.book_workers <= 0:
        ap.error('--book-workers must be positive')
    if not math.isfinite(a.extra_book_budget) or a.extra_book_budget <= 0:
        ap.error('--extra-book-budget must be positive')
    if a.extra_book_workers <= 0:
        ap.error('--extra-book-workers must be positive')
    return a


def _main_locked():
    a = parse_args()
    # Start from the on-disk universe: a gamma refresh can take minutes on a
    # slow proxy and used to delay the FIRST books snapshot (and trip the
    # watchdog's stale-tape check).  Only fetch at startup when there is no
    # disk universe at all; the periodic refresh still updates it while running.
    raw_uni = load_disk_universe()
    # The frozen V4 collection set is authoritative.  Do not carry legacy
    # low-volume/family rows forward merely because they were once fetched.
    try:
        uni = collection_universe(raw_uni)
    except Exception as exc:
        print(f"universe refresh failed; keeping current rows: "
              f"{type(exc).__name__}: {exc}", flush=True)
        uni = [r for r in raw_uni if is_backtest_market(r)]
    if uni != raw_uni:
        atomic_write_json('data/tape/universe.json', uni)
    # Old universe snapshots may predate fee metadata.  Backfill only exact
    # condition ids from Gamma; never infer zero and never let a failed lookup
    # mutate a row.
    fee_audit = refresh_missing_fee_schedules(uni)
    if fee_audit['updated_conditions']:
        atomic_write_json('data/tape/universe.json', uni)
        print(f"fee metadata backfilled: {len(fee_audit['updated_conditions'])} conditions",
              flush=True)
    if fee_audit['unknown_conditions'] or fee_audit['errors']:
        print(f"fee metadata unknown: {len(fee_audit['unknown_conditions'])} conditions "
              f"errors={len(fee_audit['errors'])}", flush=True)
    fresh = []
    if not uni:
        closed = set()
        fresh = universe(force=False, closed_cids=closed)
        uni = [r for r in fresh if is_backtest_market(r)
               and not _expired(r, time.time(), fresh=True)]
        atomic_write_json('data/tape/universe.json', uni)
        with open('data/tape/universe_hist.jsonl', 'a') as fh:
            fh.write(json.dumps(dict(ts=int(time.time()), rows=_policy_rows(uni),
                                     fresh=len(fresh),
                                     policy='highest-temperature>=500')) + chr(10))
    target_supplement = load_target_active_supplement()
    trade_uni = effective_trade_universe(uni, target_supplement)
    last_target_supplement_reload = time.time()
    uni_ts = time.time()
    print(f"universe: {len(uni)} buckets ({len(fresh)} fresh); "
          f"target-active supplement: {len(target_supplement)} buckets",
          flush=True)
    bf = open('data/tape/books.jsonl', 'a')
    ebf = open(MAIN_EMPTY_BOOKS, 'a')
    tf = open('data/tape/trades.jsonl', 'a')
    extra = [] if a.no_extra else load_extra()
    ef = open(EXTRA_BOOKS, 'a') if extra else None
    et = open(EXTRA_TRADES, 'a') if extra else None
    eef = open(EXTRA_EMPTY_BOOKS, 'a') if extra else None
    if extra:
        print(f"non-weather tracking: {len(extra)} markets -> {EXTRA_BOOKS}", flush=True)
    state = {
        'seen': seed_seen('data/tape/trades.jsonl', 1800),
        'seen_extra': seed_seen(EXTRA_TRADES, 86400, include_cond=False),
    }
    t_end = time.time() + a.minutes*60
    last_book = 0.0; last_trade = 0.0; last_xtrade = 0.0
    last_universe_audit = 0.0
    next_universe_attempt = 0.0
    # Keep one executor per feed for the whole process. Recreating a
    # ThreadPoolExecutor for every snapshot retained thread/malloc arenas
    # and caused the long-running recorder RSS to climb by hundreds of MB.
    book_executor = ThreadPoolExecutor(max_workers=a.book_workers)
    extra_book_executor = (
        ThreadPoolExecutor(max_workers=a.extra_book_workers)
        if not a.no_extra else None)
    try:
        while time.time() < t_end and not STOP:
            now = time.time()
            if now >= next_universe_attempt and now - uni_ts >= a.refresh_every:
                attempt_ok = False
                try:
                    closed = set()
                    fresh = universe(force=True, closed_cids=closed)
                    audit = refresh_expired_event_statuses(
                        uni, now=time.time(), max_workers=6)
                    closed.update(audit['closed_conditions'])
                    last_universe_audit = time.time()
                    # Build from this refresh's already-fetched rows and
                    # preserve previously admitted markets through settlement.
                    # Reusing collection_universe here would issue a second
                    # full Gamma scan on every refresh.
                    nu = collection_universe(
                        uni, fresh_rows=fresh, closed=closed, now=time.time())
                    fee_audit = refresh_missing_fee_schedules(nu)
                    if fee_audit['updated_conditions']:
                        print(f"[{time.strftime('%H:%M:%S')}] fee metadata "
                              f"backfilled: {len(fee_audit['updated_conditions'])} "
                              f"conditions", flush=True)
                    if audit['errors'] or audit['unknown_conditions']:
                        print(f"closure audit: checked={audit['checked_events']} "
                              f"closed={len(audit['closed_conditions'])} "
                              f"unknown={len(audit['unknown_conditions'])} "
                              f"errors={len(audit['errors'])}", flush=True)
                    uni = nu
                    target_supplement = load_target_active_supplement()
                    trade_uni = effective_trade_universe(uni, target_supplement)
                    last_target_supplement_reload = time.time()
                    atomic_write_json('data/tape/universe.json', uni)
                    with open('data/tape/universe_hist.jsonl', 'a') as fh:
                        fh.write(json.dumps(dict(ts=int(time.time()), rows=_policy_rows(uni), fresh=len(fresh),
                                     policy='highest-temperature>=500')) + chr(10))
                    print(f"[{time.strftime('%H:%M:%S')}] universe refreshed: {len(uni)} buckets "
                          f"({len(fresh)} fresh)", flush=True)
                    attempt_ok = True
                except Exception as e:
                    print(f"universe err: {type(e).__name__}: {e}", flush=True)
                finally:
                    uni_ts, next_universe_attempt = _schedule_universe_refresh(
                        time.time(), last_success=uni_ts,
                        interval=a.refresh_every, succeeded=attempt_ok)
                old_n = len(extra)
                extra = [] if a.no_extra else load_extra()
                if extra and old_n and len(extra) != old_n:
                    print(f"[{time.strftime('%H:%M:%S')}] non-weather list reloaded: "
                          f"{old_n} -> {len(extra)} markets", flush=True)
                if extra and ef is None:
                    ef = open(EXTRA_BOOKS, 'a'); et = open(EXTRA_TRADES, 'a')
                    eef = open(EXTRA_EMPTY_BOOKS, 'a')
                    print(f"[{time.strftime('%H:%M:%S')}] non-weather tracking ON: "
                          f"{len(extra)} markets", flush=True)
                elif not extra and ef is not None:
                    ef.close(); et.close(); eef.close(); ef = et = eef = None
                    print(f"[{time.strftime('%H:%M:%S')}] non-weather tracking OFF", flush=True)
            if now - last_target_supplement_reload >= 30:
                target_supplement = load_target_active_supplement()
                trade_uni = effective_trade_universe(
                    uni, target_supplement, now=now)
                last_target_supplement_reload = now
            if now - last_trade >= a.trade_every:
                try:
                    n = poll_trades(trade_uni, tf, state, budget=10)
                    print(f"[{time.strftime('%H:%M:%S')}] trades +{n}", flush=True)
                except Exception as e:
                    state['trade_poll_result'] = {
                        'ok': False,
                        'pages_fetched': 0,
                        'rows_added': 0,
                        'error': f'{type(e).__name__}: {e}',
                    }
                    print("trade err", e, flush=True)
                finally:
                    try:
                        publish_trade_feed_status(
                            TRADE_FEED_STATUS,
                            state.get('trade_poll_result', {}),
                            state,
                        )
                    except Exception as status_exc:
                        print('trade liveness err', status_exc, flush=True)
                last_trade = now
            if extra and et is not None and now - last_xtrade >= a.extra_trade_every:
                try:
                    n2 = poll_extra_trades(extra, et, state, budget=10)
                    print(f"[{time.strftime('%H:%M:%S')}] non-weather trades +{n2}", flush=True)
                except Exception as e:
                    print("extra trade err", e, flush=True)
                last_xtrade = now
            if now - last_book >= a.book_every:
                try:
                    n = snap_main_books(
                        uni, bf, budget=a.book_budget,
                        workers=a.book_workers, state=state,
                        tombstone_fh=ebf, commit_path=MAIN_BOOK_COMMIT,
                        executor=book_executor)
                    if extra and ef is not None:
                        # The non-weather feed is independent of the weather tape.
                        # A failed extra snapshot must not hide a successful main
                        # snapshot or make the main feed look stale in the logs.
                        try:
                            ne = snap_books(extra, ef, budget=a.extra_book_budget,
                                            workers=a.extra_book_workers,
                                            allow_empty=True,
                                            write_tombstones=True,
                                            tombstone_fh=eef,
                                            commit_path=EXTRA_BOOK_COMMIT,
                                            require_book_provenance=True,
                                            executor=extra_book_executor)
                        except BookCommitError:
                            raise
                        except Exception as e:
                            print(f"[{time.strftime('%H:%M:%S')}] books {n} buckets "
                                  f"(non-weather err: {e})", flush=True)
                        else:
                            print(f"[{time.strftime('%H:%M:%S')}] books {n} buckets "
                                  f"(+{ne} non-weather)", flush=True)
                    else:
                        print(f"[{time.strftime('%H:%M:%S')}] books {n} buckets", flush=True)
                except BookCommitError:
                    raise
                except Exception as e: print("book err", e, flush=True)
                last_book = time.time()
            if now - last_universe_audit >= a.refresh_every:
                try:
                    audit = refresh_expired_event_statuses(
                        uni, now=time.time(), max_workers=6)
                    closed = set(audit['closed_conditions'])
                    last_universe_audit = time.time()
                    nu = apply_closure_audit(
                        uni, closed=closed, now=time.time())
                    if nu != uni:
                        removed = len(uni) - len(nu)
                        uni = nu
                        atomic_write_json('data/tape/universe.json', uni)
                        with open('data/tape/universe_hist.jsonl', 'a') as fh:
                            fh.write(json.dumps(dict(
                                ts=int(time.time()), rows=_policy_rows(uni), fresh=0,
                                policy='highest-temperature>=500',
                                closure_audit=True, closed=len(closed),
                                removed=removed)) + chr(10))
                        print(f"[{time.strftime('%H:%M:%S')}] closure pruned "
                              f"{removed} expired bucket(s)", flush=True)
                    print(f"[{time.strftime('%H:%M:%S')}] closure audit: "
                          f"checked={audit['checked_events']} "
                          f"closed={len(audit['closed_conditions'])} "
                          f"unknown={len(audit['unknown_conditions'])} "
                          f"errors={len(audit['errors'])}", flush=True)
                except Exception as e:
                    last_universe_audit = time.time()
                    print(f"closure audit err: {type(e).__name__}: {e}", flush=True)
            time.sleep(1)
    finally:
        bf.close(); ebf.close(); tf.close()
        if ef is not None: ef.close()
        if et is not None: et.close()
        if eef is not None: eef.close()
        book_executor.shutdown(wait=True, cancel_futures=True)
        if extra_book_executor is not None:
            extra_book_executor.shutdown(wait=True, cancel_futures=True)
        print("done", flush=True)

def main():
    """Acquire the single writer lock before touching the tape files."""
    try:
        with exclusive_worker_lock('data/tape/.recorder.lock', 'recorder'):
            return _main_locked()
    except WorkerLocked as exc:
        print(f'refused: {exc}', flush=True)
        return 2

if __name__ == '__main__':
    main()
