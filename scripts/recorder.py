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
import sys, os, io, json, time, argparse, signal, random, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datetime
from pmlib import fetch, atomic_write_json, utc_epoch
from scan import get_events, books, best

CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
# C1 step 2: non-weather tracked markets live in their own files so nothing in
# the weather pipeline (cohort discovery, shadow desks, verdicts) can see them.
EXTRA_UNI = 'data/tape/nonweather_universe.json'
EXTRA_BOOKS = 'data/tape/nonweather_books.jsonl'
EXTRA_TRADES = 'data/tape/nonweather_trades.jsonl'
MAIN_EMPTY_BOOKS = 'data/tape/books_empty.jsonl'
EXTRA_EMPTY_BOOKS = 'data/tape/nonweather_books_empty.jsonl'
MAIN_BOOK_COMMIT = 'data/tape/books_commit.json'
EXTRA_BOOK_COMMIT = 'data/tape/nonweather_books_commit.json'
STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))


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

def parse_end(s):
    return utc_epoch(s) or 0.0

def universe(min_vol=50.0, max_spread=0.20, force=False, closed_cids=None):
    """Current Gamma universe.

    ``closed_cids`` is an optional output set.  Gamma can briefly return a
    market as closed/inactive inside an otherwise active event (or after the
    ``closed=false`` filter lags).  Recording those ids lets merge_universe()
    evict a previously tracked member immediately instead of keeping a stale
    ``acceptingOrders=True`` snapshot for days.
    """
    evs = get_events(force=force)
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
            rows.append(dict(event=e.get('slug') or '',
                             bucket=m.get('groupItemTitle') or slug,
                             slug=slug, conditionId=cond,
                             yes=tids[0], no=tids[1],
                             tick=tick, vol24=vol24, end=m.get('endDate'),
                             accepting=accepting, seen=int(now)))
    return rows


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


def snap_books(uni, fh, budget=None, workers=1, state=None,
               allow_empty=False, write_tombstones=None, tombstone_fh=None,
               commit_path=None):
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
    snapshot_ts = int(now)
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
                  if not r.get('end') or parse_end(r['end']) == 0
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
               touch_stale=True, strict=True)
    if not isinstance(bk, dict):
        raise RuntimeError('book snapshot incomplete: non-object response')
    foreign = set(bk) - expected
    if foreign:
        raise RuntimeError(
            f'book snapshot incomplete: foreign token(s) {sorted(foreign)}')
    missing = expected - set(bk)
    confirmed_empty = set()
    if missing:
        # CLOB occasionally returns a short list for a valid multi-token
        # request.  Retry only the missing tokens once before failing closed;
        # this keeps a transient truncation from discarding the whole snapshot
        # without ever publishing a partial one.
        retry = books(sorted(missing), budget=take_budget(), workers=workers,
                      strict=True)
        if not isinstance(retry, dict):
            raise RuntimeError('book snapshot incomplete: non-object retry')
        foreign = set(retry) - set(missing)
        if foreign:
            raise RuntimeError(
                f'book snapshot incomplete: foreign token(s) {sorted(foreign)}')
        bk.update(retry)
        missing = expected - set(bk)
        if missing and allow_empty:
            # A multi-token /books response omits tokens with no resting
            # orders.  Verify each omission with a single-token request so a
            # transient truncated batch is not mistaken for an empty book.
            tokens = sorted(missing)
            for i, token in enumerate(tokens):
                left = take_budget()
                if left is None:
                    probe_budget = None
                else:
                    # Leave time for the remaining probes.  scan.fetch caps
                    # its call timeout at 10s; refuse a sub-second slice rather
                    # than silently exceeding the snapshot deadline.
                    share = left / max(1, len(tokens) - i)
                    if share < 1.0:
                        raise RuntimeError(
                            'book snapshot incomplete: budget exhausted')
                    probe_budget = min(10.0, share)
                one = books([token], budget=probe_budget, workers=1,
                            strict=True)
                if not isinstance(one, dict):
                    raise RuntimeError(
                        'book snapshot incomplete: non-object probe')
                foreign = set(one) - {token}
                if foreign:
                    raise RuntimeError(
                        f'book snapshot incomplete: foreign probe token(s) '
                        f'{sorted(foreign)}')
                if token in one:
                    bk.update(one)
                elif not one:
                    confirmed_empty.add(token)
                else:
                    raise RuntimeError(
                        f'book snapshot incomplete: probe did not return {token}')
            missing = expected - set(bk)
            unconfirmed = missing - confirmed_empty
            if unconfirmed:
                raise RuntimeError(
                    f'book snapshot incomplete: unconfirmed empty token(s) '
                    f'{sorted(unconfirmed)}')
        if missing and not allow_empty:
            raise RuntimeError(
                f'book snapshot incomplete: {len(expected) - len(missing)}/'
                f'{len(expected)} tokens returned')
    if budget is not None and time.monotonic() - started_mono > budget:
        raise RuntimeError('book snapshot incomplete: budget exhausted')
    ts = snapshot_ts; n = 0
    normal_rows, tombstone_rows = [], []

    def write_tombstone(row, tokens):
        tombstone_rows.append(dict(
            ts=ts, cond=row['conditionId'], slug=row['slug'],
            tick=row.get('tick') or 0.001, empty=True,
            empty_tokens=tokens))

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
        normal_rows.append(dict(
            ts=ts, cond=r['conditionId'], slug=r['slug'],
            tick=r.get('tick') or 0.001,
            yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
            yes_bid_sz=ybz, no_bid_sz=nbz, yes_ask_sz=yaz,
            no_ask_sz=naz))
        n += 1
    _commit_book_snapshot(normal_rows, tombstone_rows, fh, tombstone_fh)
    if commit_path:
        if len(normal_rows) + len(tombstone_rows) != len(active_uni):
            raise BookCommitError(
                'book commit receipt row count does not match universe')
        receipt = dict(
            version=1,
            snapshot_ts=snapshot_ts,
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
                    tombstone_fh=None, commit_path=None):
    """Snapshot the weather feed, accepting only individually verified empties."""
    return snap_books(
        uni, fh, budget=budget, workers=workers, state=state,
        allow_empty=True, write_tombstones=True,
        tombstone_fh=tombstone_fh, commit_path=commit_path)


def _head_key(t, include_cond=True):
    ts = int(t.get('timestamp') or t.get('ts') or 0)
    if include_cond:
        return (ts, t.get('conditionId') or t.get('cond'), t.get('asset'),
                float(t.get('price') or 0), float(t.get('size') or 0),
                t.get('side'), str(t.get('proxyWallet') or t.get('wallet') or '').lower())
    return (ts, t.get('asset'), float(t.get('price') or 0),
            float(t.get('size') or 0), t.get('side'),
            str(t.get('proxyWallet') or t.get('wallet') or '').lower())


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
    asset = str(t.get('asset') or '')
    if (ts <= 0 or not asset
            or not math.isfinite(price) or not math.isfinite(size)
            or not (0.0 <= price <= 1.0)
            or not (size > 0.0) or side not in ('BUY', 'SELL')):
        return None
    wallet = t.get('proxyWallet') or t.get('wallet')
    return dict(t, ts=ts, price=price, size=size, side=side,
                asset=asset, wallet=wallet)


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

def poll_extra_trades(extra, fh, state, limit=500, window=86400, budget=None):
    """Per-market trades for the non-weather universe.

    The global feed window is ~30s of site-wide trades (measured 2026-10-17:
    500 rows = 15s), so routing extras through poll_trades captured only ~11%
    of their trades (scripts/capture_audit.py).  /trades?market=<cond> is
    market-filtered, so each poll sees a deep window; one request per market
    every --extra-trade-every seconds gives ~full coverage.
    """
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
        left = (budget - (time.monotonic() - t0)) if budget is not None else 30
        if budget is not None and left <= 0:
            break
        d = fetch(f"{DATA}/trades?market={r['conditionId']}&limit={limit}",
                  force=True, timeout=max(1, min(30, left)),
                  tries=1 if budget is not None else 3)
        ingest_ts = int(time.time())
        for raw in d or []:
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
            # drops the second trade (the same defect already fixed in the
            # authoritative sweeper).
            k = (ts, t['asset'], t['price'], t['size'], t['side'],
                 str(t.get('wallet') or '').lower())
            if k in seen:
                continue
            seen.add(k)
            fh.write(json.dumps(dict(ts=ts, cond=r['conditionId'], price=t['price'],
                size=t['size'], side=t['side'], asset=t['asset'],
                wallet=t.get('wallet'), bucket=r.get('bucket') or '',
                ingest_ts=ingest_ts)) + chr(10))
            added += 1
    fh.flush()
    return added


def poll_trades(uni, fh, state, max_pages=2, window=1800, extra=None,
                extra_fh=None, budget=None):
    """Capture the global tape.

    The public /trades feed is NOT globally time-ordered across offsets (offset
    1000 can return trades newer than offset 0), so paging is unreliable.  We
    therefore hammer the head of the feed every few seconds and de-duplicate;
    `verify_capture.py` measures the resulting capture rate against per-market
    ground truth.
    """
    mkt = {r['conditionId']: (fh, r) for r in uni}
    for r in (extra or []):
        mkt.setdefault(r['conditionId'], (extra_fh, r))
    seen = state.setdefault('seen', set())
    now = int(time.time())
    if len(seen) > 200000:
        state['seen'] = seen = {k for k in seen if now - k[0] < 7200}
    added = 0
    t0 = time.monotonic()
    for page in range(max_pages):
        left = (budget - (time.monotonic() - t0)) if budget is not None else 30
        if budget is not None and left <= 0:
            break
        d = fetch(f"{DATA}/trades?limit=500&offset={page*500}", force=True,
                  timeout=max(1, min(30, left)),
                  tries=1 if budget is not None else 3)
        if not d: break
        if not isinstance(d, list):
            break
        ingest_ts = int(time.time())
        for raw in d:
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
            k = (t['ts'], cid, t['asset'], t['price'], t['size'],
                 t['side'], str(t.get('wallet') or '').lower())
            if k in seen: continue
            seen.add(k)
            target.write(json.dumps(dict(ts=t['ts'], cond=cid, price=t['price'],
                size=t['size'], side=t['side'], asset=t['asset'],
                wallet=t.get('wallet'), bucket=row.get('bucket') or '',
                ingest_ts=ingest_ts)) + chr(10))
            added += 1
        if len(d) < 500: break
    fh.flush()
    if extra_fh is not None:
        extra_fh.flush()
    return added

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


def main():
    a = parse_args()
    # Start from the on-disk universe: a gamma refresh can take minutes on a
    # slow proxy and used to delay the FIRST books snapshot (and trip the
    # watchdog's stale-tape check).  Only fetch at startup when there is no
    # disk universe at all; the periodic refresh still updates it while running.
    raw_uni = load_disk_universe()
    # Apply expiry immediately on startup.  A legacy row without `seen` used
    # to survive forever when it carried acceptingOrders=True.
    uni = merge_universe(raw_uni, [], now=time.time())
    if len(uni) != len(raw_uni):
        atomic_write_json('data/tape/universe.json', uni)
    fresh = []
    if not uni:
        closed = set()
        fresh = universe(force=False, closed_cids=closed)
        uni = merge_universe(uni, fresh, closed=closed)
        atomic_write_json('data/tape/universe.json', uni)
        with open('data/tape/universe_hist.jsonl', 'a') as fh:
            fh.write(json.dumps(dict(ts=int(time.time()), rows=uni,
                                     fresh=len(fresh))) + chr(10))
    uni_ts = time.time()
    print(f"universe: {len(uni)} buckets ({len(fresh)} fresh)", flush=True)
    bf = open('data/tape/books.jsonl', 'a')
    ebf = open(MAIN_EMPTY_BOOKS, 'a')
    tf = open('data/tape/trades.jsonl', 'a')
    extra = load_extra()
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
    while time.time() < t_end and not STOP:
        now = time.time()
        if now - uni_ts >= a.refresh_every:
            try:
                closed = set()
                fresh = universe(force=True, closed_cids=closed)
                nu = merge_universe(uni, fresh, closed=closed)
                if nu:
                    uni = nu; uni_ts = time.time()
                    atomic_write_json('data/tape/universe.json', uni)
                    with open('data/tape/universe_hist.jsonl', 'a') as fh:
                        fh.write(json.dumps(dict(ts=int(time.time()), rows=uni, fresh=len(fresh))) + chr(10))
                    print(f"[{time.strftime('%H:%M:%S')}] universe refreshed: {len(uni)} buckets "
                          f"({len(fresh)} fresh)", flush=True)
            except Exception as e:
                print("universe err", e, flush=True)
            old_n = len(extra)
            extra = load_extra()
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
        if now - last_trade >= a.trade_every:
            try:
                n = poll_trades(uni, tf, state, budget=10)
                print(f"[{time.strftime('%H:%M:%S')}] trades +{n}", flush=True)
            except Exception as e: print("trade err", e, flush=True)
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
                    tombstone_fh=ebf, commit_path=MAIN_BOOK_COMMIT)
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
                                        commit_path=EXTRA_BOOK_COMMIT)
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
        time.sleep(1)
    bf.close(); ebf.close(); tf.close()
    if ef is not None: ef.close()
    if et is not None: et.close()
    if eef is not None: eef.close()
    print("done", flush=True)

if __name__ == '__main__':
    main()
