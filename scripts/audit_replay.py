#!/usr/bin/env python3
"""Independent accounting audit for a combined historical replay JSON.

The replay writes a fill log and a summary.  This tool deliberately does not
reuse the replay's accounting functions: it rebuilds positions from the fill
log, applies the same merge rule, settles only the winners present in the
already-filtered ``settled`` map, and compares every material total with the
summary.

Usage:
  python3 scripts/audit_replay.py data/research/.../b120/w1.json
  python3 scripts/audit_replay.py --glob 'data/research/.../*.json'
"""
import argparse
import bisect
import collections
import glob
import heapq
import json
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import fill_model as fm
import pair_shadow_replay as psr
import pmlib
import book_tape


TOL = 2e-5


def event_key(slug):
    return psr.event_key(slug)


def load_universe_meta(path='data/tape/universe_hist.jsonl'):
    """Return (condition -> event key, condition -> end epoch)."""
    event_of, end_of = {}, {}
    for lineno, d in pmlib.iter_jsonl(path, strict=True, require_object=True):
        rows = d.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{path}:{lineno}: universe rows is not a list')
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError(f'{path}:{lineno}: universe row is not an object')
            cond, slug = row.get('conditionId'), row.get('slug')
            if cond and slug:
                event_of[cond] = event_key(slug)
            if cond and row.get('end'):
                try:
                    end_of[cond] = psr.epoch(row['end'])
                except Exception as exc:
                    raise ValueError(
                        f'{path}:{lineno}: bad endDate for {cond}') from exc
    return event_of, end_of


def load_event_map(path='data/tape/universe_hist.jsonl'):
    return load_universe_meta(path)[0]


def load_mark_books(path, requests):
    """Latest book at/before each requested cutoff.

    ``requests`` is ``{condition: iterable(cutoff)}``.  The tape is processed
    once in timestamp order; a heap finalizes each request immediately before
    the first later book.  The returned map is ``(condition, cutoff) -> book``.
    This deliberately does not call the replay's book loader: the audit must
    independently prove the mark snapshot.
    """
    pending = []
    for cond, cutoffs in requests.items():
        for cutoff in sorted({float(c) for c in cutoffs}):
            heapq.heappush(pending, (cutoff, str(cond)))
    if not pending:
        return {}
    max_cutoff = max(c for c, _cond in pending)
    latest = {}
    out = {}
    last_ts = None
    for source, lineno, b in book_tape.iter_rows(path, strict=True):
        normalized = _normalized_tape_row(b, source, lineno)
        cond, ts, _prices = normalized
        if last_ts is not None and ts < last_ts:
            raise ValueError(f'{source}: books not sorted at ts={ts}')
        last_ts = ts
        while pending and pending[0][0] < ts:
            cutoff, wanted = heapq.heappop(pending)
            if wanted in latest:
                out[(wanted, cutoff)] = latest[wanted]
        if cond in requests:
            if _prices is None:
                latest.pop(cond, None)
            else:
                latest[cond] = dict(
                    cond=cond, ts=ts,
                    **dict(zip(BOOK_FIELDS, _prices)))
        if ts > max_cutoff and not pending:
            break
    while pending:
        cutoff, cond = heapq.heappop(pending)
        if cond in latest:
            out[(cond, cutoff)] = latest[cond]
    return out


BOOK_FIELDS = ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')


def _normalized_book(row):
    """Return ``(cond, ts, prices)`` for a usable book row, else ``None``."""
    try:
        cond = str(row.get('cond') or '').lower()
        ts = float(row.get('ts'))
        prices = tuple(float(row[key]) for key in BOOK_FIELDS)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if (not cond or not math.isfinite(ts)
            or any(not math.isfinite(p) or not 0.0 <= p <= 1.0
                    for p in prices)
            or prices[0] > prices[1] or prices[2] > prices[3]):
        return None
    return cond, ts, prices


def _normalized_tape_row(row, source, lineno):
    """Return a numeric book or an explicit ``prices=None`` tombstone."""
    if row.get('empty') is True:
        cond = str(row.get('cond') or '').lower()
        try:
            ts = float(row.get('ts'))
        except (TypeError, ValueError, OverflowError):
            ts = None
        if not cond or ts is None or not math.isfinite(ts):
            raise ValueError(f'{source}:{lineno}: invalid empty book row')
        return cond, ts, None
    normalized = _normalized_book(row)
    if normalized is None:
        raise ValueError(f'{source}:{lineno}: invalid book row')
    return normalized


def load_book_evidence(path, mark_requests, quote_requests=None,
                       series_conds=None, empty_path=None):
    """Load cutoff marks, exact quote rows and per-condition book series.

    One pass over the tape supplies all three independent checks.  The quote
    map is keyed by ``(condition, rounded timestamp)`` so every fill's recorded
    bid/ask can be compared with the exact book row that produced it.  The
    series is compact (timestamp + four prices); the replay's mark fallback is
    rebuilt from it without calling replay internals.
    """
    series_conds = {str(c).lower() for c in (series_conds or ())}
    quote_requests = set(quote_requests or ())
    pending = []
    for cond, cutoffs in mark_requests.items():
        for cutoff in sorted({float(c) for c in cutoffs}):
            heapq.heappush(pending, (cutoff, str(cond).lower()))
    if not pending and not quote_requests and not series_conds:
        return {}, {}, {}, set()

    max_cutoff = max((c for c, _cond in pending), default=float('inf'))
    latest = {}
    marks = {}
    series = collections.defaultdict(list)
    quote_books = {}
    quote_conflicts = set()
    last_ts = None
    for source, lineno, row in book_tape.iter_rows(
            path, empty_path=empty_path, strict=True):
        normalized = _normalized_tape_row(row, source, lineno)
        cond, ts, prices = normalized
        if last_ts is not None and ts < last_ts:
            raise ValueError(f'{source}: books not sorted at ts={ts}')
        last_ts = ts
        while pending and pending[0][0] < ts:
            cutoff, wanted = heapq.heappop(pending)
            if wanted in latest:
                marks[(wanted, cutoff)] = latest[wanted]
        if cond in series_conds:
            values = prices if prices is not None else (None,) * len(BOOK_FIELDS)
            series[cond].append((ts,) + values)
        key = (cond, round(ts, 9))
        if prices is None:
            if key in quote_requests:
                quote_books.pop(key, None)
            if cond in mark_requests:
                latest.pop(cond, None)
            continue
        if key in quote_requests:
            quote_book = (ts,) + prices
            if key in quote_books and quote_books[key] != quote_book:
                quote_conflicts.add(key)
            quote_books[key] = quote_book
        if cond in mark_requests:
            latest[cond] = dict(
                cond=cond, ts=ts,
                **dict(zip(BOOK_FIELDS, prices)))
        if ts > max_cutoff and not pending:
            break
    while pending:
        cutoff, cond = heapq.heappop(pending)
        if cond in latest:
            marks[(cond, cutoff)] = latest[cond]
    return marks, dict(series), quote_books, quote_conflicts


def latest_book_from_series(series, cond, cutoff, max_age=None):
    """Latest row at/before ``cutoff``; return ``None`` when absent/stale."""
    rows = (series or {}).get(str(cond).lower()) or []
    if not rows:
        return None
    i = bisect.bisect_right(
        rows, float(cutoff), key=lambda row: row[0]) - 1
    if i < 0:
        return None
    row = rows[i]
    if len(row) < 2 or row[1] is None:
        return None
    if max_age is not None and float(cutoff) - row[0] > float(max_age) + 1e-9:
        return None
    return row


def book_quote_price(book, leg, side):
    """Read one side from the compact book tuple returned above."""
    if book is None:
        return None
    try:
        return float(book[1 + BOOK_FIELDS.index(f'{leg}_{side}')])
    except (IndexError, KeyError, TypeError, ValueError):
        return None


def rebuild_intraday_equity(start, end, cycle, book_age, exposure, fills,
                            settle_log, book_series, settle_cutoff=None,
                            settled=None, ends=None, settle_grace=3600.0):
    """Rebuild the paper/live fresh-book equity path from fills and books.

    This deliberately repeats the replay's observable state transitions:
    settle at the cycle boundary, apply that cycle's prints, merge complete
    pairs once, then mark from the latest *fresh* book or the paper/live 0.5
    fallback.  It does not call the replay's accounting or mark functions.
    """
    cycle = int(cycle)
    if cycle < 1:
        raise ValueError('cycle must be >= 1')
    book_age = float(book_age)
    exposure = float(exposure)
    start = float(start)
    end = float(end)
    fills_by_cycle = collections.defaultdict(list)
    for fill in fills:
        raw = fill.get('cycle_ts')
        if raw is None:
            try:
                ts = float(fill.get('ts'))
                raw = start + int((ts - start) // cycle) * cycle
            except (TypeError, ValueError):
                continue
        try:
            cycle_ts = int(float(raw))
        except (TypeError, ValueError):
            continue
        fills_by_cycle[cycle_ts].append(fill)
    settle_events = []
    for event in settle_log:
        try:
            settle_ts = float(event.get('ts'))
        except (TypeError, ValueError):
            continue
        settle_events.append((settle_ts, event))
    settle_events.sort(key=lambda item: item[0])
    settle_index = 0

    cash = exposure
    positions = collections.defaultdict(lambda: dict(
        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
    peak = maxdd = min_eq = 0.0
    peak_last = maxdd_last = min_eq_last = 0.0
    peak_cost = maxdd_cost = min_eq_cost = 0.0
    coverage_min = 1.0
    coverage_sum = 0.0
    coverage_n = 0
    stale_cost_max = nobook_cost_max = 0.0
    coverage_end = 1.0

    def merge_all():
        nonlocal cash
        for cond in list(positions):
            p = positions[cond]
            while p['yes'] > 1e-9 and p['no'] > 1e-9:
                m = min(p['yes'], p['no'])
                ya = p['yes_cost'] / p['yes']
                na = p['no_cost'] / p['no']
                p['yes'] -= m
                p['no'] -= m
                p['yes_cost'] -= m * ya
                p['no_cost'] -= m * na
                cash += m
                if p['yes'] <= 1e-9:
                    p['yes'] = p['yes_cost'] = 0.0
                if p['no'] <= 1e-9:
                    p['no'] = p['no_cost'] = 0.0

    def apply_fill(fill):
        nonlocal cash
        cond = str(fill.get('cond') or '').lower()
        leg = fill.get('leg')
        if not cond or leg not in ('yes', 'no'):
            return
        try:
            price = float(fill.get('price'))
            size = float(fill.get('size'))
        except (TypeError, ValueError):
            return
        if not (math.isfinite(price) and math.isfinite(size)):
            return
        p = positions[cond]
        p[leg] += size
        p[leg + '_cost'] += size * price
        cash -= size * price

    for now in range(int(start), int(end), cycle):
        # Paper/live settle before the next interval's prints.  Settlement
        # observations can arrive between cycle boundaries; apply each one at
        # the first cycle at or after its timestamp rather than dropping it.
        while (settle_index < len(settle_events)
               and settle_events[settle_index][0] <= now + 1e-9):
            event = settle_events[settle_index][1]
            settle_index += 1
            cond = str(event.get('cond') or '').lower()
            p = positions.get(cond)
            win = event.get('winner') or {}
            if p is None or not psr.definite_winner(win):
                continue
            cash += p['yes'] if win.get('yes') else p['no']
            p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
        cycle_fills = fills_by_cycle.get(now, ())
        # The replay completes and merges the completion batch before it
        # processes that cycle's maker prints.  Preserve that ordering so the
        # cost basis and drawdown path are independently reproducible.
        for fill in cycle_fills:
            if fill.get('cause') == 'completion':
                apply_fill(fill)
        merge_all()
        for fill in cycle_fills:
            if fill.get('cause') != 'completion':
                apply_fill(fill)
        merge_all()
        marked = last_marked = cost_marked = 0.0
        fresh_cost = stale_cost = nobook_cost = total_cost = 0.0
        for cond, p in positions.items():
            if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
                continue
            pos_cost = p['yes_cost'] + p['no_cost']
            total_cost += pos_cost
            cost_marked += pos_cost
            book = latest_book_from_series(book_series, cond, now, book_age)
            if book is None:
                mid = 0.5
                last_book = latest_book_from_series(book_series, cond, now)
                if last_book is None:
                    last_mid = 0.5
                    nobook_cost += pos_cost
                else:
                    last_mid = (last_book[1] + last_book[2]) / 2.0
                    stale_cost += pos_cost
            else:
                mid = (book[1] + book[2]) / 2.0
                last_mid = mid
                fresh_cost += pos_cost
            marked += p['yes'] * mid + p['no'] * (1.0 - mid)
            last_marked += p['yes'] * last_mid + p['no'] * (1.0 - last_mid)
        eq = cash - exposure + marked
        eq_last = cash - exposure + last_marked
        eq_cost = cash - exposure + cost_marked
        peak = max(peak, eq)
        maxdd = max(maxdd, peak - eq)
        min_eq = min(min_eq, eq)
        peak_last = max(peak_last, eq_last)
        maxdd_last = max(maxdd_last, peak_last - eq_last)
        min_eq_last = min(min_eq_last, eq_last)
        peak_cost = max(peak_cost, eq_cost)
        maxdd_cost = max(maxdd_cost, peak_cost - eq_cost)
        min_eq_cost = min(min_eq_cost, eq_cost)
        if total_cost > 1e-12:
            coverage = fresh_cost / total_cost
            coverage_min = min(coverage_min, coverage)
            coverage_sum += coverage
            coverage_n += 1
        stale_cost_max = max(stale_cost_max, stale_cost)
        nobook_cost_max = max(nobook_cost_max, nobook_cost)

    eq_end_last = eq_end_cost = None
    if settle_cutoff is not None and settled is not None and ends is not None:
        cutoff = float(settle_cutoff)
        for event in settle_log:
            try:
                ts = float(event.get('ts'))
            except (TypeError, ValueError):
                continue
            if ts > cutoff + 1e-9:
                continue
            cond = str(event.get('cond') or '').lower()
            p = positions.get(cond)
            win = event.get('winner') or {}
            if p is None or not psr.definite_winner(win):
                continue
            cash += p['yes'] if win.get('yes') else p['no']
            p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
        for cond, p in positions.items():
            if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
                continue
            win = (settled or {}).get(cond) or (settled or {}).get(cond.lower())
            end = ends.get(cond)
            if (psr.definite_winner(win) and end is not None
                    and float(end) + float(settle_grace) <= cutoff + 1e-9):
                cash += p['yes'] if win.get('yes') else p['no']
                p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
        flat_end = last_end = cost_end = 0.0
        fresh_cost = stale_cost = nobook_cost = total_cost = 0.0
        for cond, p in positions.items():
            if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
                continue
            pos_cost = p['yes_cost'] + p['no_cost']
            total_cost += pos_cost
            cost_end += pos_cost
            fresh_book = latest_book_from_series(
                book_series, cond, cutoff, book_age)
            last_book = latest_book_from_series(book_series, cond, cutoff)
            if fresh_book is None:
                flat_mid = 0.5
            else:
                flat_mid = (fresh_book[1] + fresh_book[2]) / 2.0
                fresh_cost += pos_cost
            if last_book is None:
                last_mid = 0.5
                nobook_cost += pos_cost
            else:
                last_mid = (last_book[1] + last_book[2]) / 2.0
                if fresh_book is None:
                    stale_cost += pos_cost
            flat_end += p['yes'] * flat_mid + p['no'] * (1.0 - flat_mid)
            last_end += p['yes'] * last_mid + p['no'] * (1.0 - last_mid)
        eq_end_last = cash - exposure + last_end
        eq_end_cost = cash - exposure + cost_end
        peak_last = max(peak_last, eq_end_last)
        maxdd_last = max(maxdd_last, peak_last - eq_end_last)
        min_eq_last = min(min_eq_last, eq_end_last)
        peak_cost = max(peak_cost, eq_end_cost)
        maxdd_cost = max(maxdd_cost, peak_cost - eq_end_cost)
        min_eq_cost = min(min_eq_cost, eq_end_cost)
        coverage_end = (fresh_cost / total_cost if total_cost > 1e-12 else 1.0)
        stale_cost_max = max(stale_cost_max, stale_cost)
        nobook_cost_max = max(nobook_cost_max, nobook_cost)
    return dict(cash=cash, peak=peak, maxdd=maxdd, min_eq=min_eq,
                peak_last_mid=peak_last, maxdd_last_mid=maxdd_last,
                min_eq_last_mid=min_eq_last,
                peak_cost=peak_cost, maxdd_cost=maxdd_cost,
                min_eq_cost=min_eq_cost,
                fresh_book_coverage_min=coverage_min,
                fresh_book_coverage_avg=(coverage_sum / coverage_n
                                         if coverage_n else 1.0),
                fresh_book_coverage_end=coverage_end,
                eq_end_last_mid=eq_end_last,
                eq_end_cost=eq_end_cost,
                stale_book_cost_max=stale_cost_max,
                nobook_book_cost_max=nobook_cost_max)


def load_print_index(paths=('data/tape/gt.jsonl', 'data/tape/trades.jsonl'),
                     amap=None):
    """(print_ts, asset) -> normalized tape rows, for fill provenance checks."""
    idx = collections.defaultdict(list)
    for p in fm.load_prints(*paths, amap=amap, strict=True):
        try:
            key = (round(float(p['ts']), 9), str(p.get('asset') or ''))
        except (KeyError, TypeError, ValueError):
            continue
        idx[key].append(p)
    return idx


def close(a, b, tol=TOL):
    return abs(float(a) - float(b)) <= tol


def is_replay_payload(path):
    """True for a replay JSON payload, not an aggregate/metadata document."""
    try:
        d = pmlib.load_json_strict(path)
    except (OSError, ValueError):
        return False
    return (isinstance(d, dict) and isinstance(d.get('fills'), list)
            and isinstance(d.get('summary'), dict))


def validate_settled_winners(settled, cache):
    """Compare every booked winner with the frozen settlement cache."""
    errors = []
    for cond, win in (settled or {}).items():
        if not psr.definite_winner(win):
            errors.append(f'settled winner is not definite: {cond} {win!r}')
            continue
        src = ((cache or {}).get(str(cond))
               or (cache or {}).get(str(cond).lower()))
        if not isinstance(src, dict):
            errors.append(f'settled condition missing from settlement cache: {cond}')
            continue
        if bool(src.get('yes')) == bool(src.get('no')):
            errors.append(f'settlement cache winner is not definite: {cond} {src!r}')
            continue
        if (bool(win.get('yes')) != bool(src.get('yes'))
                or bool(win.get('no')) != bool(src.get('no'))):
            errors.append(f'settled winner mismatch: {cond} replay={win!r} cache={src!r}')
    return errors


def resolution_coverage_errors(positions, ends, settled, settled_cache,
                              resolution_times, cutoff, settle_grace):
    """Reject a due winner that the replay silently treated as unresolved."""
    errors = []
    if (resolution_times is None or settled_cache is None
            or cutoff is None or ends is None):
        return errors
    for cond, pos in (positions or {}).items():
        if (float(pos.get('yes') or 0.0) <= 1e-9
                and float(pos.get('no') or 0.0) <= 1e-9):
            continue
        if cond in (settled or {}) or str(cond).lower() in (settled or {}):
            continue
        end = ends.get(cond)
        if end is None or float(end) + float(settle_grace) > float(cutoff) + 1e-9:
            continue
        win = (settled_cache or {}).get(str(cond).lower())
        if not psr.definite_winner(win):
            continue
        resolved = resolution_times.get(str(cond).lower())
        if resolved is None:
            errors.append(
                f'due winner lacks resolution time: {cond} '
                f'end={float(end):g} cutoff={float(cutoff):g}')
        elif float(resolved) <= float(cutoff) + 1e-9:
            errors.append(
                f'due winner omitted from settled map: {cond} '
                f'resolution={float(resolved):g} cutoff={float(cutoff):g}')
    return errors


def effective_limit_errors(config, effective_config):
    """Check that recorded sleeve configs carry the run's shared limits."""
    errors = []
    if not isinstance(effective_config, dict):
        return errors
    sleeves = ['q', 'low', 'combined']
    if config.get('yes_sleeve'):
        sleeves.append('yes')
    for sleeve in sleeves:
        cfg = effective_config.get(sleeve)
        if not isinstance(cfg, dict):
            errors.append(f'effective_config missing sleeve {sleeve}')
            continue
        for key, run_key in (('max_exposure', 'exposure'),
                             ('max_event_exposure', 'max_event'),
                             ('max_quotes', 'max_quotes')):
            if key not in cfg or config.get(run_key) is None:
                continue
            try:
                same = abs(float(cfg[key]) - float(config[run_key])) <= 1e-9
            except (TypeError, ValueError):
                same = False
            if not same:
                errors.append(f'effective {sleeve}.{key}={cfg.get(key)!r} '
                              f'!= config.{run_key}={config.get(run_key)!r}')
    priority = effective_config.get('priority')
    want_priority = config.get('sleeve_priority')
    if priority is not None and want_priority:
        want = str(want_priority).split('-')
        # The yes sleeve is an optional third sleeve appended after the
        # q/low order.  Only config.yes_sleeve activates it; an unused
        # effective-config block must not change the expected order.
        if config.get('yes_sleeve'):
            want.append('yes')
        if list(priority) != want:
            errors.append(f'effective priority {priority!r} != '
                          f'config.sleeve_priority {want_priority!r}'
                          + (' + yes' if 'yes' in want else ''))
    return errors


def causal_tick_error(fill, tick_hist):
    """Return an error when a fill used a tick not known at its cycle."""
    if fill.get('tick') is None:
        return None
    cond = str(fill.get('cond') or '')
    raw_ts = fill.get('cycle_ts', fill.get('print_ts', fill.get('ts')))
    try:
        ts = float(raw_ts)
        # New payloads distinguish the quote-book tick (used to price the
        # order) from the independent universe tick (used for causality).
        recorded = float(fill.get('universe_tick', fill['tick']))
    except (KeyError, TypeError, ValueError):
        return None
    if not cond or not tick_hist:
        return None
    if cond not in tick_hist:
        return f'fill condition lacks tick history {fill!r}'
    causal = psr.tick_at(tick_hist, cond, ts, 0.001)
    if abs(recorded - causal) > 1e-12:
        return (f'non-causal fill tick {cond} at {ts:g}: '
                f'recorded={recorded:g} causal={causal:g}')
    return None


def audit_file(path, amap=None, event_of=None, resolution_times=None,
               print_index=None, end_of=None, mark_books=None,
               settled_cache=None, tick_hist=None, late_print_keys=None,
               quote_books=None, equity_books=None, quote_conflicts=None):
    d = pmlib.load_json_strict(path)
    if not isinstance(d, dict):
        raise ValueError(f'{path}: replay root is not an object')
    fills = d.get('fills')
    settled = d.get('settled') or {}
    summary = d.get('summary')
    cfg = d.get('config') or {}
    if not isinstance(fills, list):
        raise ValueError(f'{path}: fills is not a list')
    if not isinstance(settled, dict):
        raise ValueError(f'{path}: settled is not an object')
    if not isinstance(summary, dict):
        raise ValueError(f'{path}: summary is not an object')
    if not isinstance(cfg, dict):
        raise ValueError(f'{path}: config is not an object')
    settle_log = d.get('settle_log') or summary.get('settle_log') or []
    if not isinstance(settle_log, list):
        raise ValueError(f'{path}: settle_log is not a list')
    start, end = d.get('start'), d.get('end')
    try:
        start_ts = psr.epoch(start) if start else None
        end_ts = psr.epoch(end) if end else None
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{path}: bad replay start/end') from exc
    if start_ts is None or end_ts is None or end_ts <= start_ts:
        raise ValueError(f'{path}: replay start/end is missing or inverted')
    try:
        cycle = int(cfg.get('cycle') or 30)
        book_age = float(cfg.get('book_age') or 900)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{path}: bad cycle/book_age') from exc
    if cycle < 1 or not math.isfinite(book_age) or book_age <= 0:
        raise ValueError(f'{path}: invalid cycle/book_age')
    require_cycle = bool(cfg.get('cycle')) and bool(fills)
    cutoff_text = cfg.get('settle_cutoff')
    try:
        cutoff = psr.epoch(cutoff_text) if cutoff_text else None
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'{path}: bad settle_cutoff') from exc
    if cutoff is None:
        end_of = None
        mark_books = None
    max_book_age = book_age + cycle + 1.0
    if amap is None:
        amap = fm.asset_map()
    if event_of is None:
        event_of = load_event_map()

    errors = []
    if resolution_times is not None and cutoff is not None:
        for cond in settled:
            resolved = resolution_times.get(str(cond).lower())
            if resolved is None:
                errors.append(f'settled condition lacks resolution time: {cond}')
            elif resolved > cutoff:
                errors.append(f'settled after cutoff: {cond} '
                              f'{resolved} > {cutoff}')
    if settled_cache is not None:
        errors.extend(validate_settled_winners(settled, settled_cache))
    errors.extend(effective_limit_errors(cfg, d.get('effective_config')))
    seen = set()
    filled_by_print = collections.defaultdict(float)
    filled_by_print_wallet = collections.defaultdict(float)
    pos = collections.defaultdict(lambda: dict(
        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
    try:
        pair_cap = (float(cfg['pair_cap'])
                    if cfg.get('pair_cap') is not None else None)
        if pair_cap is not None and (not math.isfinite(pair_cap)
                                     or not 0.0 <= pair_cap <= 1.0):
            raise ValueError('must be finite and within [0, 1]')
    except (TypeError, ValueError) as exc:
        errors.append(f'invalid pair_cap {cfg.get("pair_cap")!r}: {exc}')
        pair_cap = None
    buy_sh = buy_cost = 0.0
    merge_pnl = merged_cost = merged_sets = 0.0
    max_inv = max_event = 0.0
    intra_settled_cost = 0.0
    intra_settle_pnl = 0.0
    intra_settle_yes_pnl = 0.0
    intra_settle_no_pnl = 0.0
    settle_events = sorted(settle_log, key=lambda e: float(e.get('ts', 0)))
    settle_i = 0
    try:
        settle_grace = (float(cfg['settle_grace'])
                        if cfg.get('settle_grace') is not None else 3600.0)
        if not math.isfinite(settle_grace) or settle_grace < 0:
            raise ValueError('must be finite and >= 0')
    except (TypeError, ValueError) as exc:
        errors.append(f'invalid settle_grace {cfg.get("settle_grace")!r}: {exc}')
        settle_grace = 3600.0

    def refresh_max():
        nonlocal max_inv, max_event
        inv = sum(p['yes_cost'] + p['no_cost'] for p in pos.values())
        max_inv = max(max_inv, inv)
        by_event = collections.defaultdict(float)
        for cond, p in pos.items():
            by_event[event_of.get(cond, cond)] += p['yes_cost'] + p['no_cost']
        if by_event:
            max_event = max(max_event, max(by_event.values()))

    def apply_settle_event(e):
        nonlocal intra_settled_cost, intra_settle_pnl
        nonlocal intra_settle_yes_pnl, intra_settle_no_pnl
        cond = e.get('cond')
        try:
            ts = float(e.get('ts'))
            end = float(e.get('end'))
            rts = float(e.get('resolution_ts'))
            qy = float(e.get('yes') or 0.0)
            qn = float(e.get('no') or 0.0)
        except (TypeError, ValueError, OverflowError):
            errors.append(f'bad intra-window settle event {e!r}')
            return
        if (not all(math.isfinite(v) for v in (ts, end, rts, qy, qn))
                or end <= 0 or rts <= 0 or qy < 0 or qn < 0):
            errors.append(f'non-finite/negative intra settle fields {e!r}')
            return
        for key in ('cost', 'payout', 'pnl'):
            if key not in e:
                continue
            try:
                value = float(e[key])
            except (TypeError, ValueError, OverflowError):
                errors.append(f'bad intra settle {key} {e!r}')
                return
            if not math.isfinite(value):
                errors.append(f'non-finite intra settle {key} {e!r}')
                return
        win = e.get('winner') or {}
        if not psr.definite_winner(win):
            errors.append(f'intra settle winner not definite {e!r}')
            return
        if resolution_times is None:
            errors.append(f'intra settle lacks resolution-time sidecar {e!r}')
        else:
            sidecar_rt = resolution_times.get(str(cond).lower())
            if sidecar_rt is None:
                errors.append(f'intra settle condition lacks resolution time {cond}')
            elif abs(float(sidecar_rt) - rts) > 1e-6:
                errors.append(f'intra settle resolution-time mismatch {e!r}')
            if rts > ts + 1e-6:
                errors.append(f'intra settle uses future resolution {e!r}')
        if ts < start_ts - 1e-6:
            errors.append(f'intra settle before window start {e!r}')
        if (ts - start_ts) % cycle > 1e-6:
            errors.append(f'intra settle not on the replay grid {e!r}')
        if cutoff is not None and ts > cutoff + 1e-6:
            errors.append(f'intra settle after cutoff {e!r}')
        if cutoff is not None and rts > cutoff + 1e-6:
            errors.append(f'intra settle after cutoff {e!r}')
        if ts <= end + settle_grace + 1e-6:
            errors.append(f'intra settle before end+grace {e!r}')
        if end_of is not None:
            known_end = end_of.get(cond) or end_of.get(str(cond).lower())
            if known_end is not None and abs(float(known_end) - end) > 1e-6:
                errors.append(f'intra settle end mismatch {e!r}')
        src = (settled or {}).get(cond) or (settled or {}).get(str(cond).lower())
        if not isinstance(src, dict):
            errors.append(f'intra settle condition missing from settled map {cond}')
        elif (bool(src.get('yes')) != win['yes']
              or bool(src.get('no')) != win['no']):
            errors.append(f'intra settle winner mismatch {cond} {win!r} vs {src!r}')
        if settled_cache is not None:
            cache_win = ((settled_cache or {}).get(str(cond))
                         or (settled_cache or {}).get(str(cond).lower()))
            if (not isinstance(cache_win, dict)
                    or bool(cache_win.get('yes')) != win['yes']
                    or bool(cache_win.get('no')) != win['no']):
                errors.append(f'intra settle cache mismatch {cond}')
        p = pos.get(cond)
        if p is None:
            errors.append(f'intra settle has no position {cond}')
            return
        if abs(p['yes'] - qy) > TOL or abs(p['no'] - qn) > TOL:
            errors.append(f'intra settle share mismatch {cond}: '
                          f'rebuilt {p["yes"]:.9g}/{p["no"]:.9g} '
                          f'event {qy:.9g}/{qn:.9g}')
            return
        cost = p['yes_cost'] + p['no_cost']
        payout = qy if win['yes'] else qn
        pnl = payout - cost
        if not close(cost, e.get('cost', cost)):
            errors.append(f'intra settle cost mismatch {cond}')
        if not close(payout, e.get('payout', payout)):
            errors.append(f'intra settle payout mismatch {cond}')
        if not close(pnl, e.get('pnl', pnl)):
            errors.append(f'intra settle pnl mismatch {cond}')
        intra_settled_cost += cost
        intra_settle_pnl += pnl
        intra_settle_yes_pnl += (qy if win['yes'] else 0.0) - p['yes_cost']
        intra_settle_no_pnl += (qn if win['no'] else 0.0) - p['no_cost']
        p['yes'] = p['no'] = p['yes_cost'] = p['no_cost'] = 0.0
        p['settled'] = {'yes': win['yes'], 'ts': int(ts)}

    def merge_dirty():
        nonlocal merge_pnl, merged_cost, merged_sets
        for cond in list(dirty):
            p = pos[cond]
            while p['yes'] > 1e-9 and p['no'] > 1e-9:
                m = min(p['yes'], p['no'])
                ya = p['yes_cost'] / p['yes']
                na = p['no_cost'] / p['no']
                cost = m * (ya + na)
                p['yes'] -= m
                p['no'] -= m
                p['yes_cost'] -= m * ya
                p['no_cost'] -= m * na
                merge_pnl += m - cost
                merged_cost += cost
                merged_sets += m
        dirty.clear()

    dirty = set()
    batched_merge = any('cycle_ts' in f for f in fills)
    last_cycle = None
    completion_pending_merge = False
    def fill_order(f):
        # Completions run at the cycle boundary, before any maker print from
        # the same second.  Keep the recorded append order for ties so the
        # audit follows the engine instead of inventing a cond/leg ordering.
        return (float(f.get('print_ts', f.get('ts', 0))),
                0 if f.get('cause') == 'completion' else 1)

    for fill in sorted(fills, key=fill_order):
        cond, leg = fill.get('cond'), fill.get('leg')
        if leg not in ('yes', 'no'):
            errors.append(f'bad leg {leg!r}')
            continue
        try:
            px = float(fill['price'])
            size = float(fill['size'])
            ts = float(fill.get('print_ts', fill.get('ts')))
        except (KeyError, TypeError, ValueError):
            errors.append(f'bad fill numbers {fill!r}')
            continue
        if batched_merge:
            cycle_ts = fill.get('cycle_ts')
            if cycle_ts is not None and last_cycle is not None and cycle_ts != last_cycle:
                merge_dirty()
                completion_pending_merge = False
            if cycle_ts is not None:
                last_cycle = cycle_ts
        while (settle_i < len(settle_events)
               and float(settle_events[settle_i].get('ts', 0)) <= ts):
            apply_settle_event(settle_events[settle_i])
            settle_i += 1
        if not math.isfinite(px) or not math.isfinite(size) or not math.isfinite(ts):
            errors.append(f'non-finite fill {fill!r}')
            continue
        if px < 0 or px > 1 or size <= 0:
            errors.append(f'out-of-range fill {fill!r}')
        if not (start_ts <= ts < end_ts):
            errors.append(f'fill outside window {fill!r}')
        cycle_ts = fill.get('cycle_ts')
        if cycle_ts is None:
            if require_cycle:
                errors.append(f'fill lacks cycle_ts provenance {fill!r}')
        else:
            try:
                cycle_ts = float(cycle_ts)
            except (TypeError, ValueError, OverflowError):
                errors.append(f'bad cycle_ts {fill!r}')
                cycle_ts = None
            if cycle_ts is not None:
                if (not math.isfinite(cycle_ts)
                        or abs(cycle_ts - round(cycle_ts)) > 1e-6
                        or (cycle_ts - start_ts) % cycle > 1e-6):
                    errors.append(f'cycle_ts is not on the replay grid {fill!r}')
                if cycle_ts > ts + 1e-6:
                    errors.append(f'fill precedes its cycle {fill!r}')
                if cause := fill.get('cause'):
                    if cause == 'maker' and ts >= cycle_ts + cycle + 1e-6:
                        errors.append(f'maker fill outside its cycle {fill!r}')
                    if cause == 'completion' and abs(ts - cycle_ts) > 1e-6:
                        errors.append(f'completion ts != cycle_ts {fill!r}')
                qts = fill.get('quote_book_ts')
                if qts is not None:
                    try:
                        qts = float(qts)
                    except (TypeError, ValueError, OverflowError):
                        errors.append(f'bad quote_book_ts {fill!r}')
                        qts = None
                    if qts is not None:
                        if qts > cycle_ts + 1e-6:
                            errors.append(f'quote book after its cycle {fill!r}')
                        if cycle_ts - qts > book_age + 1e-6:
                            errors.append(
                                f'quote book stale at cycle start {fill!r}')
        asset = str(fill.get('asset') or '')
        mapped = amap.get(asset)
        if mapped and mapped[0].lower() != str(cond).lower():
            errors.append(f'asset/condition mismatch {fill!r}')
        if late_print_keys and fill.get('cause') == 'maker':
            try:
                late_key = (round(float(fill.get('print_ts')), 9), asset,
                            str(fill.get('wallet') or '').lower(),
                            str(fill.get('print_side') or ''))
            except (TypeError, ValueError):
                late_key = None
            if late_key in late_print_keys:
                errors.append(f'fill uses a paper-invisible late print {late_key!r}')
        key = (round(ts, 9), asset, str(fill.get('wallet') or '').lower(),
               str(fill.get('side') or ''), round(px, 12), round(size, 12))
        if key in seen:
            errors.append(f'duplicate fill key {key!r}')
        seen.add(key)

        if tick_hist is not None:
            tick_err = causal_tick_error(fill, tick_hist)
            if tick_err:
                errors.append(tick_err)

        cause = fill.get('cause')
        if cause not in ('maker', 'completion'):
            errors.append(f'unknown fill cause {cause!r}')
        if cause == 'maker' and completion_pending_merge:
            # All completions in a cycle happen before its maker prints.  The
            # pair is merged once, after the completion batch and before the
            # first maker fill, matching shadow.complete_naked -> do_merges.
            merge_dirty()
            completion_pending_merge = False
        print_ts = fill.get('print_ts')
        if cause != 'completion' and pair_cap is not None:
            opp = 'no' if leg == 'yes' else 'yes'
            prior = pos.get(cond) or {}
            opp_sh = float(prior.get(opp) or 0.0)
            if opp_sh > 1e-9:
                opp_avg = float(prior.get(opp + '_cost') or 0.0) / opp_sh
                if opp_avg + px > pair_cap + 1e-9:
                    errors.append(
                        f'pair cap violated {cond}: opposite avg '
                        f'{opp_avg:.9g} + fill {px:.9g} > {pair_cap:.9g}')
        if print_index is not None and asset and cause != 'completion':
            try:
                pkey = (round(float(print_ts), 9), asset)
            except (TypeError, ValueError):
                errors.append(f'fill lacks print_ts {fill!r}')
                pkey = None
            if pkey is not None:
                matches = print_index.get(pkey) or []
                if not matches:
                    errors.append(f'fill has no matching tape print {pkey!r}')
                else:
                    wallet = str(fill.get('wallet') or '').lower()
                    if wallet and not any(
                            str(p.get('wallet') or '').lower() == wallet
                            for p in matches):
                        errors.append(f'fill wallet not in matching prints {pkey!r}')
                    if cause != 'completion':
                        filled_by_print[pkey] += size
                        wallet = str(fill.get('wallet') or '').lower()
                        if wallet:
                            filled_by_print_wallet[(pkey, wallet)] += size
                    side = fill.get('print_side')
                    if cause == 'maker' and side not in ('SELL', 'BUY'):
                        errors.append(f'maker fill has invalid print_side {fill!r}')
                    if cause == 'maker' and fill.get('print_price') is None:
                        errors.append(f'maker fill lacks print_price {fill!r}')
                    if side and not any(p.get('side') == side for p in matches):
                        errors.append(f'fill print_side not in matching prints {pkey!r}')
                    elif cause == 'maker':
                        # Replay groups tape into one sweep per
                        # (second, asset, wallet, side).  Multiple wallets can
                        # trade the same token in the same second, so taking
                        # the extreme across every matching row would reject a
                        # valid fill against another wallet's sweep.
                        wallet = str(fill.get('wallet') or '').lower()
                        prices = []
                        for p in matches:
                            if p.get('side') != side:
                                continue
                            if (wallet and str(p.get('wallet') or '').lower()
                                    != wallet):
                                continue
                            try:
                                prices.append(float(p['price']))
                            except (KeyError, TypeError, ValueError):
                                pass
                        if prices:
                            expected = (min(prices) if side == 'SELL'
                                        else max(prices))
                            try:
                                got = float(fill.get('print_price'))
                            except (TypeError, ValueError):
                                got = None
                            if got is None or abs(got - expected) > TOL:
                                errors.append(
                                    f'fill print_price mismatch {pkey!r}: '
                                    f'recorded={fill.get("print_price")!r} '
                                    f'expected={expected:g}')
                if cause == 'maker' and mapped is None and amap:
                    errors.append(f'maker fill asset missing from universe map {asset!r}')
        elif cause == 'maker' and print_index is not None:
            errors.append(f'maker fill lacks asset/print provenance {fill!r}')

        alloc = fill.get('sleeve_alloc')
        if alloc is not None:
            if not isinstance(alloc, dict):
                errors.append(f'sleeve_alloc is not an object {fill!r}')
            else:
                total_alloc = 0.0
                for sleeve, qty in alloc.items():
                    try:
                        qv = float(qty)
                    except (TypeError, ValueError):
                        errors.append(f'bad sleeve_alloc value {fill!r}')
                        continue
                    if not math.isfinite(qv) or qv < -1e-12:
                        errors.append(f'invalid sleeve_alloc value {fill!r}')
                    total_alloc += qv
                    sleeves = fill.get('sleeves') or []
                    if sleeves and sleeve not in sleeves:
                        errors.append(f'sleeve_alloc key absent from sleeves {fill!r}')
                if abs(total_alloc - size) > 1e-6 * max(1.0, size):
                    errors.append(
                        f'sleeve_alloc sum mismatch {fill!r}: '
                        f'{total_alloc:.12g} != {size:.12g}')

        # Every maker quote must be a legal post-only tick price below the ask
        # at the book snapshot that created it.  Completion legs are taker
        # fills at the ask, so the maker tick/cross checks do not apply -- but
        # the book freshness check does, for both causes.
        fill_ts = print_ts if print_ts is not None else fill.get('ts')
        qts = fill.get('quote_book_ts')
        quote_age = None
        if cause == 'maker':
            missing_quote = [k for k in ('quote_book_ts', 'quote_bid', 'quote_ask')
                             if fill.get(k) is None]
            if missing_quote:
                errors.append(f'maker fill lacks {", ".join(missing_quote)} {fill!r}')
        for qkey in ('quote_bid', 'quote_ask'):
            qv = fill.get(qkey)
            if qv is not None:
                try:
                    qv = float(qv)
                except (TypeError, ValueError):
                    errors.append(f'bad {qkey} {fill!r}')
                    continue
                if not math.isfinite(qv) or qv < 0 or qv > 1:
                    errors.append(f'{qkey} out of range {fill!r}')
        qbid, qask = fill.get('quote_bid'), fill.get('quote_ask')
        if qbid is not None and qask is not None:
            try:
                if float(qbid) > float(qask) + 1e-12:
                    errors.append(f'quote bid exceeds ask {fill!r}')
            except (TypeError, ValueError):
                pass
        if quote_books is not None and qts is not None:
            try:
                qkey = (str(cond).lower(), round(float(qts), 9))
            except (TypeError, ValueError):
                qkey = None
            if qkey is None:
                errors.append(f'bad quote book timestamp {fill!r}')
            else:
                if quote_conflicts and qkey in quote_conflicts:
                    errors.append(f'ambiguous duplicate quote book row {qkey!r}')
                book = quote_books.get(qkey)
                if book is None:
                    errors.append(f'quote book row missing from tape {qkey!r}')
                else:
                    for side, recorded in (('bid', qbid), ('ask', qask)):
                        if recorded is None:
                            continue
                        expected = book_quote_price(book, leg, side)
                        try:
                            same = (expected is not None
                                    and abs(float(recorded) - expected) <= TOL)
                        except (TypeError, ValueError):
                            same = False
                        if not same:
                            errors.append(
                                f'quote {side} mismatch {qkey!r}: '
                                f'recorded={recorded!r} book={expected!r}')
        if qts is not None and fill_ts is not None:
            age = float(fill_ts) - float(qts)
            quote_age = age
            if age < -1e-9:
                errors.append(f'fill uses future quote book {fill!r}')
            elif age > max_book_age + 1e-6:
                errors.append(f'quote book too old at fill {fill!r}')
        recorded_age = fill.get('quote_age')
        if (recorded_age is not None and quote_age is not None
                and abs(float(recorded_age) - quote_age) > TOL):
            errors.append(f'quote age mismatch {fill!r}')
        if cause != 'completion':
            tick = fill.get('tick')
            if tick is not None:
                tick = float(tick)
                if tick <= 0:
                    errors.append(f'non-positive tick {fill!r}')
                else:
                    steps = px / tick
                    if abs(steps - round(steps)) > 1e-6:
                        errors.append(f'off-tick maker price {fill!r}')
            qask = fill.get('quote_ask')
            if qask is not None and px >= float(qask) - 1e-12:
                errors.append(f'maker price crosses quote ask {fill!r}')
            pp = fill.get('print_price')
            ps = fill.get('print_side')
            if pp is not None and ps in ('SELL', 'BUY'):
                threshold = float(pp) if ps == 'SELL' else 1.0 - float(pp)
                if px + 1e-9 < threshold:
                    errors.append(f'maker price worse than print {fill!r}')
            if mapped and ps in ('SELL', 'BUY'):
                asset_leg = mapped[1]
                if ((ps == 'SELL' and leg != asset_leg)
                        or (ps == 'BUY' and leg == asset_leg)):
                    errors.append(f'print side/leg mismatch {fill!r}')
        else:
            # A completion is a taker lift at the displayed opposite ask.  The
            # recorded ask must be the fill price, and the recorded age must
            # agree with the book timestamp when both are present.
            if not asset:
                errors.append(f'completion lacks asset {fill!r}')
            if fill.get('side') != 'BUY':
                errors.append(f'completion side must be BUY {fill!r}')
            if qts is None:
                errors.append(f'completion lacks quote book ts {fill!r}')
            qask = fill.get('quote_ask')
            if qask is None:
                errors.append(f'completion lacks quote ask {fill!r}')
            elif abs(px - float(qask)) > TOL:
                errors.append(f'completion price != quote ask {fill!r}')

        p = pos[cond]
        p[leg] += size
        p[leg + '_cost'] += size * px
        buy_sh += size
        buy_cost += size * px
        dirty.add(cond)
        if cause == 'completion':
            # Capture the transient inventory peak before the completion batch
            # is merged.  Defer the merge until the first maker fill or the
            # next cycle so multiple completions in one cycle accumulate
            # exactly as they do in the replay engine.
            refresh_max()
            completion_pending_merge = True
        elif not batched_merge:
            merge_dirty()
        refresh_max()

    merge_dirty()
    while settle_i < len(settle_events):
        apply_settle_event(settle_events[settle_i])
        settle_i += 1

    residual_sh = residual_cost = settled_cost = settle_pnl = 0.0
    settle_yes_pnl = settle_no_pnl = 0.0
    mark_pnl = mark_cost = stale_mark_pnl = stale_mark_cost = 0.0
    unknown_cost = 0.0
    mark_yes_pnl = mark_no_pnl = 0.0
    mark_ages, stale_mark_ages = [], []
    mark_conditions = stale_mark_conditions = unknown_conditions = 0
    mark_max_age = (float(summary.get('mark_max_age'))
                    if summary.get('mark_max_age') is not None else
                    float(cfg.get('mark_max_age') or cfg.get('book_age') or 900))
    missing_end = set()
    for cond, p in pos.items():
        qy, qn = p['yes'], p['no']
        if qy <= 1e-9 and qn <= 1e-9:
            continue
        cost = p['yes_cost'] + p['no_cost']
        residual_sh += qy + qn
        residual_cost += cost
        winner = (settled.get(cond) or settled.get(str(cond).lower()))
        end = ((end_of.get(cond) or end_of.get(str(cond).lower()))
               if end_of is not None else None)
        if winner is not None and end_of is not None and end is None:
            missing_end.add(cond)
        if (winner is not None and (end_of is None or
                                    (end is not None
                                     and end + settle_grace <= cutoff + 1e-9))):
            payout = qy if winner.get('yes') else qn
            settled_cost += cost
            settle_pnl += payout - cost
            settle_yes_pnl += (qy if winner.get('yes') else 0.0) - p['yes_cost']
            settle_no_pnl += (qn if not winner.get('yes') else 0.0) - p['no_cost']
        elif mark_books is not None:
            book = mark_books.get(cond) or mark_books.get(str(cond).lower())
            pair = None
            age = None
            if book is not None and all(
                    k in book for k in ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')):
                try:
                    pair = ((float(book['yes_bid']) + float(book['yes_ask'])) / 2.0,
                            (float(book['no_bid']) + float(book['no_ask'])) / 2.0)
                    age = float(cutoff) - float(book['ts'])
                except (TypeError, ValueError):
                    pair = None
            if pair is None:
                unknown_cost += cost
                unknown_conditions += 1
            elif age <= mark_max_age + 1e-9:
                mark_cost += cost
                mark_pnl += qy * pair[0] + qn * pair[1] - cost
                mark_yes_pnl += qy * pair[0] - p['yes_cost']
                mark_no_pnl += qn * pair[1] - p['no_cost']
                mark_ages.append(age)
                mark_conditions += 1
            else:
                stale_mark_cost += cost
                stale_mark_pnl += qy * pair[0] + qn * pair[1] - cost
                stale_mark_ages.append(age)
                stale_mark_conditions += 1

    final_settled_cost = settled_cost
    settled_cost += intra_settled_cost
    settle_pnl += intra_settle_pnl
    settle_yes_pnl += intra_settle_yes_pnl
    settle_no_pnl += intra_settle_no_pnl

    if missing_end:
        errors.append(f'settled conditions missing endDate: {sorted(missing_end)[:5]}')
    errors.extend(resolution_coverage_errors(
        pos, end_of, settled, settled_cache, resolution_times,
        cutoff, settle_grace))

    realized = merge_pnl + settle_pnl
    checks = {
        'fills': (len(fills), summary.get('fills')),
        'buy_sh': (buy_sh, summary.get('buy_sh')),
        'buy_cost': (buy_cost, summary.get('buy_cost')),
        'merged': (merged_sets, summary.get('merged')),
        'merge_pnl': (merge_pnl, summary.get('merge_pnl')),
        'merge_cost': (merged_cost, summary.get('merge_cost')),
        'settle_pnl': (settle_pnl, summary.get('settle_pnl')),
        'realized_total': (realized, summary.get('realized_total')),
        'residual_sh': (residual_sh, summary.get('residual_sh')),
        'residual_cost': (residual_cost, summary.get('residual_cost')),
        'settled_cost': (settled_cost, summary.get('settled_cost')),
        'unresolved_cost': (residual_cost - final_settled_cost,
                            summary.get('unresolved_cost')),
        'max_inv': (max_inv, summary.get('max_inv')),
        'max_event_inv': (max_event, summary.get('max_event_inv')),
        # The replay keeps zero-sized condition entries after a full merge or
        # settlement; count the same dictionary size, not only live positions.
        'positions': (len(pos), summary.get('positions')),
        'settle_yes_pnl': (settle_yes_pnl, summary.get('settle_yes_pnl')),
        'settle_no_pnl': (settle_no_pnl, summary.get('settle_no_pnl')),
    }
    if 'intra_settled_cost' in summary:
        checks.update({
            'intra_settled_cost': (intra_settled_cost,
                                   summary.get('intra_settled_cost')),
            'intra_settle_pnl': (intra_settle_pnl,
                                 summary.get('intra_settle_pnl')),
            'intra_settle_events': (len(settle_events),
                                    summary.get('intra_settle_events')),
        })
    for name, (got, want) in checks.items():
        if want is None:
            errors.append(f'{name}: missing from summary')
        elif not close(got, want):
            errors.append(f'{name}: rebuilt={got:.12g} summary={want:.12g}')
    # Cost closure: every buy is either merged, settled, or still on the book.
    # This catches a replay that books a merge/settle without removing its cost
    # from residual inventory (the old pre-tick-cash defect).
    if summary.get('buy_cost') is not None:
        expected_buy = (merged_cost + intra_settled_cost
                        + float(summary.get('residual_cost') or 0.0))
        if not close(float(summary['buy_cost']), expected_buy):
            errors.append(
                f'buy_cost != merge + intra-settled + residual: '
                f'{float(summary["buy_cost"]):.12g} != {expected_buy:.12g}')
    if summary.get('closed_cost') is not None:
        expected_closed = merged_cost + settled_cost
        if not close(float(summary['closed_cost']), expected_closed):
            errors.append(
                f'closed_cost != merge_cost + settled_cost: '
                f'{float(summary["closed_cost"]):.12g} != {expected_closed:.12g}')
    cash = summary.get('cash')
    exposure = cfg.get('exposure')
    expected_cash = None
    if cash is not None and exposure is not None:
        expected_cash = (float(exposure) - buy_cost + merged_sets
                         + settled_cost + settle_pnl)
        if not close(expected_cash, cash):
            errors.append(f'cash: rebuilt={expected_cash:.12g} '
                          f'summary={float(cash):.12g}')
        if float(cash) < -1e-6:
            errors.append(f'cash is negative: {float(cash):.12g}')

    total = summary.get('total')
    if total is not None and not close(realized + float(summary.get('mark_pnl') or 0), total):
        errors.append('total != realized_total + mark_pnl')
    if summary.get('eq_mkt_end') is not None and total is not None:
        if not close(float(summary['eq_mkt_end']), float(total)):
            errors.append('eq_mkt_end != total')
    if summary.get('realized_roi') is not None:
        closed = summary.get('closed_cost')
        try:
            expected_roi = (realized / float(closed)) if float(closed) else 0.0
        except (TypeError, ValueError, ZeroDivisionError):
            expected_roi = None
        if expected_roi is None or not close(expected_roi,
                                             float(summary['realized_roi'])):
            errors.append('realized_roi != realized_total / closed_cost')
    total_stale = summary.get('total_with_stale_marks')
    if total_stale is not None and not close(
            realized + float(summary.get('mark_pnl') or 0) +
            float(summary.get('stale_mark_pnl') or 0), total_stale):
        errors.append('total_with_stale_marks != realized + mark + stale_mark')
    if summary.get('stale_mark_cost') is not None:
        if float(summary['stale_mark_cost']) > float(summary.get('unresolved_cost') or 0) + 1e-6:
            errors.append('stale_mark_cost exceeds unresolved_cost')
    if summary.get('unknown_cost') is not None:
        if float(summary['unknown_cost']) > float(summary.get('unresolved_cost') or 0) + 1e-6:
            errors.append('unknown_cost exceeds unresolved_cost')
    if mark_books is not None:
        optional = {
            'mark_pnl': (mark_pnl, summary.get('mark_pnl')),
            'mark_cost': (mark_cost, summary.get('mark_cost')),
            'stale_mark_pnl': (stale_mark_pnl, summary.get('stale_mark_pnl')),
            'stale_mark_cost': (stale_mark_cost, summary.get('stale_mark_cost')),
            'unknown_cost': (unknown_cost, summary.get('unknown_cost')),
            'mark_conditions': (mark_conditions, summary.get('mark_conditions')),
            'stale_mark_conditions': (stale_mark_conditions,
                                      summary.get('stale_mark_conditions')),
            'unknown_conditions': (unknown_conditions,
                                   summary.get('unknown_conditions')),
            'mark_yes_pnl': (mark_yes_pnl, summary.get('mark_yes_pnl')),
            'mark_no_pnl': (mark_no_pnl, summary.get('mark_no_pnl')),
        }
        for name, (got, want) in optional.items():
            if want is None:
                errors.append(f'{name}: missing from summary')
            elif not close(got, want):
                errors.append(f'{name}: rebuilt={got:.12g} summary={want:.12g}')
        for name, got, want in (
                ('mark_age_med', statistics.median(mark_ages) if mark_ages else None,
                 summary.get('mark_age_med')),
                ('mark_age_max', max(mark_ages) if mark_ages else None,
                 summary.get('mark_age_max')),
                ('stale_mark_age_med',
                 statistics.median(stale_mark_ages) if stale_mark_ages else None,
                 summary.get('stale_mark_age_med')),
                ('stale_mark_age_max',
                 max(stale_mark_ages) if stale_mark_ages else None,
                 summary.get('stale_mark_age_max'))):
            if got is None or want is None:
                if not (got is None and want is None):
                    errors.append(f'{name}: rebuilt={got!r} summary={want!r}')
            elif not close(got, want):
                errors.append(f'{name}: rebuilt={got:.12g} summary={want:.12g}')
        if not close(mark_cost + stale_mark_cost + unknown_cost,
                     residual_cost - final_settled_cost):
            errors.append('mark/stale/unknown cost != unresolved_cost')
        if total is not None and not close(realized + mark_pnl, total):
            errors.append('total != rebuilt realized + rebuilt mark')
        if total_stale is not None and not close(
                realized + mark_pnl + stale_mark_pnl, total_stale):
            errors.append('total_with_stale_marks != rebuilt realized + mark + stale')
    # Limits must come from the replay config, not a hard-coded B profile:
    for pkey, got in sorted(filled_by_print.items()):
        rows = print_index.get(pkey) or []
        cap = sum(float(p.get('size') or 0.0) for p in rows)
        if cap > 0 and got > cap + 1e-6:
            errors.append(f'fill exceeds tape print size {pkey!r}: '
                          f'{got:.6f} > {cap:.6f}')
    for (pkey, wallet), got in sorted(filled_by_print_wallet.items()):
        rows = [p for p in (print_index.get(pkey) or [])
                if str(p.get('wallet') or '').lower() == wallet]
        cap = sum(float(p.get('size') or 0.0) for p in rows)
        if cap > 0 and got > cap + 1e-6:
            errors.append(f'fill exceeds wallet print size {pkey!r} {wallet}: '
                          f'{got:.6f} > {cap:.6f}')
    # research runs use other exposure/event caps, and a hard-coded 7500/500
    # would silently reject valid evidence (or accept an invalid cap).
    exposure_cap = cfg.get('exposure')
    if (exposure_cap is not None and summary.get('max_inv') is not None
            and float(summary['max_inv']) > float(exposure_cap) + 1e-6):
        errors.append(f"max_inv exceeds config exposure {float(exposure_cap):g}")
    event_cap = cfg.get('max_event')
    if (event_cap is not None and summary.get('max_event_inv') is not None
            and float(summary['max_event_inv']) > float(event_cap) + 1e-6):
        errors.append(f"max_event_inv exceeds config max_event {float(event_cap):g}")
    mark_cutoff = summary.get('mark_cutoff')
    if mark_cutoff is not None and cutoff is not None:
        if abs(float(mark_cutoff) - float(cutoff)) > 1e-6:
            errors.append(f'mark_cutoff {mark_cutoff} != settle cutoff {cutoff}')
    mark_max_age = summary.get('mark_max_age')
    if mark_max_age is not None:
        want = float(cfg.get('mark_max_age') or cfg.get('book_age') or 900)
        if abs(float(mark_max_age) - want) > 1e-6:
            errors.append(f'mark_max_age {mark_max_age} != config {want}')

    equity = None
    if equity_books is not None:
        try:
            cycle = int(cfg.get('cycle') or 30)
            book_age = float(cfg.get('book_age') or 900)
            exposure = float(cfg['exposure'])
            start_ts = psr.epoch(d.get('start'))
            end_ts = psr.epoch(d.get('end'))
            equity = rebuild_intraday_equity(
                start_ts, end_ts, cycle, book_age, exposure,
                fills, settle_events, equity_books,
                settle_cutoff=cutoff, settled=settled,
                ends=end_of, settle_grace=settle_grace)
            final_eq = realized + mark_pnl
            peak = max(equity['peak'], final_eq)
            equity['maxdd'] = max(equity['maxdd'], peak - final_eq)
            equity['min_eq'] = min(equity['min_eq'], final_eq)
            equity['eq_mkt_end'] = final_eq
            for name, got, want in (
                    ('maxdd_mkt', equity['maxdd'], summary.get('maxdd_mkt')),
                    ('min_eq_mkt', equity['min_eq'], summary.get('min_eq_mkt')),
                    ('eq_mkt_end', final_eq, summary.get('eq_mkt_end'))):
                if want is None:
                    errors.append(f'{name}: missing from summary')
                elif not close(got, want):
                    errors.append(
                        f'{name}: rebuilt={float(got):.12g} '
                        f'summary={float(want):.12g}')
            frac = summary.get('maxdd_mkt_frac')
            if frac is not None:
                if exposure <= 0:
                    errors.append('maxdd_mkt_frac present with non-positive exposure')
                elif not close(equity['maxdd'] / exposure, frac):
                    errors.append(
                        f'maxdd_mkt_frac: rebuilt={equity["maxdd"] / exposure:.12g} '
                        f'summary={float(frac):.12g}')
            for name, got, want in (
                    ('maxdd_mkt_last_mid', equity['maxdd_last_mid'],
                     summary.get('maxdd_mkt_last_mid')),
                    ('min_eq_mkt_last_mid', equity['min_eq_last_mid'],
                     summary.get('min_eq_mkt_last_mid')),
                    ('eq_mkt_end_last_mid', equity['eq_end_last_mid'],
                     summary.get('eq_mkt_end_last_mid')),
                    ('maxdd_mkt_cost', equity['maxdd_cost'],
                     summary.get('maxdd_mkt_cost')),
                    ('min_eq_mkt_cost', equity['min_eq_cost'],
                     summary.get('min_eq_mkt_cost')),
                    ('eq_mkt_end_cost', equity['eq_end_cost'],
                     summary.get('eq_mkt_end_cost')),
                    ('fresh_book_coverage_min', equity['fresh_book_coverage_min'],
                     summary.get('fresh_book_coverage_min')),
                    ('fresh_book_coverage_avg', equity['fresh_book_coverage_avg'],
                     summary.get('fresh_book_coverage_avg')),
                    ('fresh_book_coverage_end', equity['fresh_book_coverage_end'],
                     summary.get('fresh_book_coverage_end')),
                    ('stale_book_cost_max', equity['stale_book_cost_max'],
                     summary.get('stale_book_cost_max')),
                    ('nobook_book_cost_max', equity['nobook_book_cost_max'],
                     summary.get('nobook_book_cost_max'))):
                if want is None:
                    continue
                if got is None:
                    errors.append(f'{name}: rebuilt is missing')
                elif not close(got, want):
                    errors.append(
                        f'{name}: rebuilt={float(got):.12g} '
                        f'summary={float(want):.12g}')
            for name, got, want, denom in (
                    ('maxdd_mkt_last_mid_frac', equity['maxdd_last_mid'],
                     summary.get('maxdd_mkt_last_mid_frac'), exposure),
                    ('maxdd_mkt_cost_frac', equity['maxdd_cost'],
                     summary.get('maxdd_mkt_cost_frac'), exposure)):
                if want is None:
                    continue
                if denom <= 0:
                    errors.append(f'{name} present with non-positive exposure')
                elif not close(got / denom, want):
                    errors.append(
                        f'{name}: rebuilt={got / denom:.12g} '
                        f'summary={float(want):.12g}')
        except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            errors.append(f'intraday equity rebuild failed: {exc}')
            equity = None

    return dict(path=path, errors=errors,
                rebuilt=dict(fills=len(fills), buy_sh=buy_sh,
                             buy_cost=buy_cost, realized=realized,
                             merge_pnl=merge_pnl, settle_pnl=settle_pnl,
                             residual_cost=residual_cost,
                             settled_cost=settled_cost,
                             mark_pnl=mark_pnl,
                             stale_mark_pnl=stale_mark_pnl,
                             unknown_cost=unknown_cost,
                             max_inv=max_inv, max_event=max_event,
                             cash=expected_cash,
                             equity=equity))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('paths', nargs='*')
    ap.add_argument('--glob', action='append', default=None)
    ap.add_argument('--json-out', default=None)
    ap.add_argument('--resolution-times', default=None,
                    help='sidecar used by the replay; verifies every booked '
                         'settlement is at/before the declared cutoff')
    ap.add_argument('--no-print-check', action='store_true',
                    help='skip matching every maker fill to a tape print')
    ap.add_argument('--prints', action='append', default=None,
                    help='tape print file(s) for provenance checks; default '
                         'gt.jsonl + trades.jsonl')
    ap.add_argument('--universe-file', default='data/tape/universe.json')
    ap.add_argument('--universe-hist-file',
                    default='data/tape/universe_hist.jsonl')
    ap.add_argument('--universe-old-file', default='data/tape/universe_old.json')
    ap.add_argument('--books-file', default='data/tape/books.jsonl',
                    help='tape books used to independently rebuild cutoff marks')
    ap.add_argument('--no-mark-check', action='store_true',
                    help='skip independent cutoff mark reconstruction')
    ap.add_argument('--no-quote-check', action='store_true',
                    help='skip exact fill quote bid/ask -> book-row checks')
    ap.add_argument('--no-equity-check', action='store_true',
                    help='skip independent intraday fresh-book maxDD/min_eq '
                         'reconstruction')
    ap.add_argument('--settled-file', default=None,
                    help='frozen settlement cache; verifies every booked '
                         'winner and that the winner is definite')
    a = ap.parse_args()
    paths = list(a.paths)
    for path in paths:
        if not is_replay_payload(path):
            ap.error(f'not a replay payload: {path}')
    for pattern in (a.glob or []):
        paths.extend(sorted(p for p in glob.glob(pattern)
                            if is_replay_payload(p)))
    # The audit file is itself evidence: its byte order must not depend on the
    # order in which the caller supplied --glob patterns.
    paths = sorted(set(paths))
    if not paths:
        ap.error('provide at least one replay JSON or --glob')
    amap = fm.asset_map(paths=(a.universe_file, a.universe_hist_file,
                               a.universe_old_file))
    event_of, end_of = load_universe_meta(a.universe_hist_file)
    tick_hist = psr.load_tick_history(a.universe_hist_file)
    print_index = (None if a.no_print_check else
                   load_print_index(paths=(a.prints or
                                           ('data/tape/gt.jsonl',
                                            'data/tape/trades.jsonl')),
                                    amap=amap))
    resolution_times = (psr.load_resolution_times(a.resolution_times)
                        if a.resolution_times else None)
    settled_cache = (pmlib.load_json_strict(a.settled_file)
                     if a.settled_file else None)
    if settled_cache is not None and not isinstance(settled_cache, dict):
        ap.error('settled cache root is not an object')
    late_by_cfg = {}
    late_pair_by_path = {}
    for path in paths:
        try:
            cfg = (pmlib.load_json_strict(path).get('config') or {})
        except Exception:
            continue
        if not (cfg.get('paper_arrival_filter')
                or cfg.get('require_arrival_proof')):
            continue
        gt_path = cfg.get('gt_file') or (a.prints[0] if a.prints else
                                         'data/tape/gt.jsonl')
        trades_path = (cfg.get('trades_file') or
                       (a.prints[1] if a.prints and len(a.prints) > 1 else
                        'data/tape/trades.jsonl'))
        pair = (gt_path, trades_path,
                float(cfg.get('print_late_seconds') or 7200))
        late_pair_by_path[path] = pair
        if pair not in late_by_cfg:
            inferred = psr.late_gt_print_keys(
                gt_path, 0, float('inf'), realtime_paths=(trades_path,),
                late_seconds=pair[2])
            exact = psr.exact_late_print_keys(
                (gt_path, trades_path), late_seconds=pair[2])
            late_by_cfg[pair] = inferred | exact
            print(f'late-print audit: {len(late_by_cfg[pair]):,} keys from '
                  f'{gt_path}', flush=True)
    cutoffs = {}
    requests = collections.defaultdict(set)
    quote_requests = set()
    series_conds = set()
    for path in paths:
        try:
            d = pmlib.load_json_strict(path)
        except Exception as exc:
            print(f'[FAIL] {path}: cannot read replay: {exc}')
            continue
        cfg = d.get('config') or {}
        cutoff_text = cfg.get('settle_cutoff')
        cutoff = psr.epoch(cutoff_text) if cutoff_text else None
        if cutoff is not None:
            cutoffs[path] = cutoff
        for fill in d.get('fills') or []:
            cond = str(fill.get('cond') or '').lower()
            if not cond:
                continue
            if cutoff is not None:
                requests[cond].add(cutoff)
            if not a.no_equity_check:
                series_conds.add(cond)
            if not a.no_quote_check and fill.get('quote_book_ts') is not None:
                try:
                    quote_requests.add(
                        (cond, round(float(fill['quote_book_ts']), 9)))
                except (TypeError, ValueError):
                    pass
    books_by_path = {}
    book_series = {}
    quote_books = {}
    quote_conflicts = set()
    if requests or quote_requests or series_conds:
        if not os.path.exists(a.books_file):
            ap.error(f'books file not found: {a.books_file}')
        print(f'independent book evidence: conditions={len(requests):,} '
              f'marks={sum(len(v) for v in requests.values()):,} '
              f'quotes={len(quote_requests):,} series={len(series_conds):,}',
              flush=True)
        indexed, book_series, quote_books, quote_conflicts = load_book_evidence(
            a.books_file, requests,
            quote_requests=(None if a.no_quote_check else quote_requests),
            series_conds=(None if a.no_equity_check else series_conds))
        for (cond, cutoff), book in indexed.items():
            books_by_path.setdefault(cutoff, {})[cond] = book
    results = []
    bad = 0
    for path in paths:
        result = audit_file(path, amap=amap, event_of=event_of,
                            resolution_times=resolution_times,
                            print_index=print_index, end_of=end_of,
                            mark_books=(None if a.no_mark_check or path not in cutoffs
                                        else books_by_path.get(cutoffs[path], {})),
                            settled_cache=settled_cache,
                            tick_hist=tick_hist,
                            late_print_keys=late_by_cfg.get(
                                late_pair_by_path.get(path)),
                            quote_books=(None if a.no_quote_check else quote_books),
                            equity_books=(None if a.no_equity_check else book_series),
                            quote_conflicts=quote_conflicts)
        results.append(result)
        status = 'OK' if not result['errors'] else f"FAIL ({len(result['errors'])})"
        print(f"[{status}] {path}")
        for err in result['errors'][:20]:
            print('   ', err)
        if len(result['errors']) > 20:
            print(f'    ... {len(result["errors"]) - 20} more')
        bad += bool(result['errors'])
    print(f'audited={len(results)} failed={bad}')
    if a.json_out:
        json.dump(results, open(a.json_out, 'w', encoding='utf-8'), indent=1)
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
