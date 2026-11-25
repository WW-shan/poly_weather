#!/usr/bin/env python3
"""Event-driven historical replay of the pair-making quote engine.

Unlike fill_model, this calls the REAL shadow.make_quotes every 30 seconds,
carries inventory/cost, enforces the pair cap and $8K exposure, and merges
complete pairs.  It still assumes every print that reaches our bid fills
(no queue) and has no historical weather p_yes gate, so it is a middle bound
between fill_model and the forward shadow desk.

Run: python3 scripts/pair_shadow_replay.py --start 2026-10-19T12:00:00Z \
       --end 2026-10-20T12:00:00Z
"""
import argparse
import bisect
import collections
import datetime as dt
import json
import math
import os
import re
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fill_model as fm
import book_tape
import pmlib
from pmlib import load_pyes_ledger
import shadow
import paper_copy_execution as pce


EVENT_RE = re.compile(r'^(.*?-on-[a-z]+-\d+-\d{4})')


def event_key(slug):
    """City-date event key, dropping the final bucket label."""
    m = EVENT_RE.match(slug or '')
    return m.group(1) if m else (slug or '?')


def fresh_books(latest, now, max_age):
    """Latest book per condition, excluding quotes older than max_age seconds."""
    return {c: b for c, b in latest.items()
            if not b.get('empty') and now - b.get('ts', 0) <= max_age}


DEPTH_FULL_L2 = 'full_l2'
DEPTH_TOUCH_FALLBACK = 'touch_size_fallback'
DEPTH_MISSING_SIZE_FALLBACK = 'missing_touch_size_fallback'
DEPTH_INVALID_L2 = 'invalid_l2'


def _depth_evidence(source, *, available, fallback_reason=None,
                    ahead=0.0):
    return dict(depth_available=bool(available), depth_source=source,
                depth_fallback_reason=fallback_reason,
                depth_ahead_shares=float(ahead))


def _numeric_max(values):
    parsed = []
    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        if not math.isfinite(number):
            return None
        parsed.append(number)
    return max(parsed) if parsed else None


def _book_depth_identity(book, leg):
    """Copy the full-L2 snapshot identity into a fill's evidence."""
    yes_hash = book.get('yes_book_hash')
    no_hash = book.get('no_book_hash')
    yes_ts = book.get('yes_book_ts_ms')
    no_ts = book.get('no_book_ts_ms')
    # A fill row is a first-class replay artifact.  Preserve the full four-
    # side snapshot so a later verifier does not need to join it back to a
    # mutable book stream by timestamp.
    stored_fill = {f'{side}_levels': book.get(f'{side}_levels')
                   for side in ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')}
    return {
        'depth_book_hash': book.get(f'{leg}_book_hash'),
        'depth_book_ts_ms': book.get(f'{leg}_book_ts_ms'),
        'depth_yes_book_hash': yes_hash,
        'depth_no_book_hash': no_hash,
        'depth_yes_book_ts_ms': yes_ts,
        'depth_no_book_ts_ms': no_ts,
        'depth_session_ids': list(book.get('depth_session_ids') or []),
        'depth_last_update_ts_ms': book.get('depth_last_update_ts_ms'),
        'depth_last_applied_server_ts_ms': _numeric_max([
            book.get('yes_depth_last_applied_server_ts_ms'),
            book.get('no_depth_last_applied_server_ts_ms'),
        ]),
        'depth_last_received_ts': _numeric_max([
            book.get('yes_depth_last_received_ts'),
            book.get('no_depth_last_received_ts'),
        ]),
        'depth_last_applied_received_ts': _numeric_max([
            book.get('yes_depth_last_applied_received_ts'),
            book.get('no_depth_last_applied_received_ts'),
        ]),
        'depth_causal_complete': bool(book.get('depth_causal_complete')),
        # Keep the synthetic provenance in the per-fill evidence.  A REST
        # reconstruction is real depth evidence, but the gate also needs to
        # distinguish it from a synthetic bootstrap book.
        'yes_depth_synthetic': book.get('yes_depth_synthetic'),
        'no_depth_synthetic': book.get('no_depth_synthetic'),
        'depth_synthetic': book.get('depth_synthetic'),
        'depth_locator': {side: list(book.get(f'{side}_levels') or [])
                          for side in ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')},
        **stored_fill,
    }


def bid_depth_ahead_with_evidence(book, leg, price, queue_mult,
                                  fallback_size, *,
                                  touch_size_available=True,
                                  require_explicit_depth=False):
    """Return queue-ahead shares and auditable depth provenance.

    ``bid_depth_ahead`` is kept as a numeric compatibility wrapper.  The
    replay uses this richer form so a touch-size fallback can never be mistaken
    for a complete L2 observation.  A malformed or contradictory depth record
    is marked invalid and yields zero ahead; the data-quality gate subsequently
    rejects any fill carrying that evidence.
    """
    try:
        px = float(price)
        mult = float(queue_mult)
    except (TypeError, ValueError, OverflowError):
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='invalid price or queue multiplier')
    if not math.isfinite(px) or not 0.0 <= px <= 1.0:
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='invalid quote price')
    if not math.isfinite(mult) or mult <= 0:
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='invalid queue multiplier')
    raw = book.get(f'{leg}_bid_levels')
    if raw is None:
        try:
            fallback = float(fallback_size)
        except (TypeError, ValueError, OverflowError):
            fallback = 0.0
            valid_fallback = False
        else:
            valid_fallback = math.isfinite(fallback) and fallback >= 0
        if not valid_fallback:
            return 0.0, _depth_evidence(
                DEPTH_INVALID_L2, available=False,
                fallback_reason='invalid touch size')
        if not touch_size_available:
            return 0.0, _depth_evidence(
                DEPTH_MISSING_SIZE_FALLBACK, available=False,
                fallback_reason='bid_levels_and_touch_size_missing',
                ahead=max(0.0, fallback) * mult)
        return (max(0.0, fallback) * mult,
                _depth_evidence(
                    DEPTH_TOUCH_FALLBACK, available=False,
                    fallback_reason='bid_levels_missing',
                    ahead=max(0.0, fallback) * mult))
    if not isinstance(raw, list):
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='bid_levels_not_list')
    if book.get('depth_available') is False:
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='depth_available_false')
    if require_explicit_depth and book.get('depth_available') is not True:
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='explicit_depth_flag_missing')
    try:
        best = float(book.get(f'{leg}_bid'))
    except (TypeError, ValueError, OverflowError):
        best = None
    levels = []
    seen_prices = set()
    for level in raw:
        try:
            if not isinstance(level, dict):
                raise TypeError
            level_price = float(level['price'])
            level_size = float(level['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return 0.0, _depth_evidence(
                DEPTH_INVALID_L2, available=False,
                fallback_reason='invalid bid level')
        if (not math.isfinite(level_price)
                or not math.isfinite(level_size)
                or level_price < 0 or level_price > 1 or level_size <= 0):
            return 0.0, _depth_evidence(
                DEPTH_INVALID_L2, available=False,
                fallback_reason='invalid bid level')
        if level_price in seen_prices:
            return 0.0, _depth_evidence(
                DEPTH_INVALID_L2, available=False,
                fallback_reason='duplicate bid level')
        seen_prices.add(level_price)
        levels.append((level_price, level_size))
    if best is not None and (not math.isfinite(best) or best < 0 or best > 1):
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='invalid best bid')
    # A full book must agree with the touch.  In particular, a non-empty
    # levels list without the reported best bid, or a best bid absent from the
    # levels list, is contradictory evidence and must never be treated as a
    # complete queue snapshot.
    if best is None:
        if levels:
            return 0.0, _depth_evidence(
                DEPTH_INVALID_L2, available=False,
                fallback_reason='best bid missing for nonempty levels')
    elif not levels or abs(max(price for price, _size in levels) - best) > 1e-12:
        return 0.0, _depth_evidence(
            DEPTH_INVALID_L2, available=False,
            fallback_reason='best bid disagrees with levels')
    ahead = 0.0
    if best is None or px <= best + 1e-12:
        for level_price, level_size in levels:
            if abs(level_price - px) <= 1e-12:
                ahead = max(0.0, level_size) * mult
                break
    evidence = _depth_evidence(
        DEPTH_FULL_L2, available=True, ahead=ahead)
    evidence.update(_book_depth_identity(book, leg))
    return ahead, evidence


def bid_depth_ahead(book, leg, price, queue_mult, fallback_size):
    """Return displayed shares ahead of a bid at an exact price."""
    return bid_depth_ahead_with_evidence(
        book, leg, price, queue_mult, fallback_size)[0]


def ask_levels_agree_with_touch(book, leg):
    """Return whether ask levels contradict the reported best ask.

    Full-L2 completion fills may only consume levels that are internally
    consistent with the book's reported touch.  A malformed list must never be
    promoted to ``full_l2`` merely because it yields a plausible average.
    """
    raw = book.get(f'{leg}_ask_levels')
    if not isinstance(raw, list) or not raw:
        return False
    try:
        touch = float(book[f'{leg}_ask'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    if not math.isfinite(touch) or touch < 0 or touch > 1:
        return False
    prices = []
    seen_prices = set()
    for row in raw:
        try:
            price = float(row['price'])
            size = float(row['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            return False
        if (not math.isfinite(price) or not math.isfinite(size)
                or price < 0 or price > 1 or size < 0):
            return False
        if price in seen_prices:
            return False
        seen_prices.add(price)
        if size > 0:
            prices.append(price)
    return bool(prices) and abs(min(prices) - touch) <= 1e-12


def sweep_ask_levels(book, leg, qty, *, max_price=None, max_notional=None):
    """Walk displayed ask levels for a taker order.

    The returned rows are actual quantities consumed at each level.  Legacy
    books without full levels return an empty list; callers then use the
    touch-size fallback.  A level above ``max_price`` is never consumed.
    """
    if qty <= 0:
        return [], 0.0
    raw = book.get(f'{leg}_ask_levels')
    if not isinstance(raw, list) or not raw:
        return [], 0.0
    levels = []
    for row in raw:
        try:
            price = float(row['price'])
            size = float(row['size'])
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError('invalid ask level')
        if (not math.isfinite(price) or not math.isfinite(size)
                or price < 0 or price > 1 or size < 0):
            raise ValueError('invalid ask level')
        if size > 0:
            levels.append((price, size))
    levels.sort(key=lambda item: item[0])
    remaining = float(qty)
    budget = None if max_notional is None else float(max_notional)
    if budget is not None and (not math.isfinite(budget) or budget < 0):
        raise ValueError('max_notional must be finite and non-negative')
    used = []
    cost = 0.0
    for price, size in levels:
        if remaining <= 1e-12:
            break
        if max_price is not None and price > float(max_price) + 1e-12:
            break
        take = min(remaining, size)
        if budget is not None:
            if price > 0:
                take = min(take, max(0.0, budget) / price)
            else:
                take = min(take, max(0.0, budget))
        if take <= 1e-12:
            continue
        used.append({'price': price, 'size': take})
        notional = take * price
        cost += notional
        remaining -= take
        if budget is not None:
            budget -= notional
    return used, cost


def expand_ladder_quotes(quotes, tick=None, ladder=0, budget=None, hybrid=False,
                         tier_base=None, tier_extra=None, min_leg=None):
    """Expand quote-engine output to orders, base rungs before ladder extras.

    ``tier_base`` / ``tier_extra`` optionally resize the first touch rung and
    all deeper rungs independently.  This is a research-only capacity test:
    keep a small high-edge tranche at the touch while allowing a larger deep
    tranche, instead of forcing every level to the same size.
    """
    rows = shadow.ladder_order_rows(quotes, tick, ladder, None, hybrid=hybrid,
                                    min_leg=min_leg)
    if tier_base is not None or tier_extra is not None:
        seen = set()
        for row in rows:
            key = (row['cond'], row['leg'])
            if key not in seen:
                if tier_base is not None:
                    row['size'] = float(tier_base)
                seen.add(key)
            elif tier_extra is not None:
                row['size'] = float(tier_extra)
    if budget is None:
        return rows
    kept, used = [], 0.0
    for row in rows:
        cost = row['price'] * row['size']
        if used + cost > float(budget) + 1e-9:
            continue
        kept.append(row)
        used += cost
    return kept


def fill_size_bucket(shares):
    if shares < 5:
        return '<5'
    if shares < 10:
        return '5-10'
    if shares < 20:
        return '10-20'
    if shares < 50:
        return '20-50'
    if shares < 100:
        return '50-100'
    return '100+'


def fill_size_report(fill_log, settled, ends, settle_cutoff, lo=0.80, hi=0.95):
    """Settlement edge of NO-only fills by individual fill size.

    Conditions that ever received a YES fill are excluded: for those, a
    fill-level NO edge would double-count the pair/merge economics.  This is a
    diagnostic for whether a 300-share quote is still earning target-like edge
    at the sizes the tape actually prints.
    """
    yes_conds = {f['cond'] for f in fill_log if f['leg'] == 'yes'}
    rows = [f for f in fill_log
            if f['leg'] == 'no' and f['cond'] not in yes_conds
            and _settled_winner(settled, f['cond']) is not None
            and lo <= f['price'] < hi
            and ends.get(f['cond'], settle_cutoff + 1) <= settle_cutoff]
    agg = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])
    for f in rows:
        won = 1.0 if _settled_winner(settled, f['cond']).get('no') else 0.0
        a = agg[fill_size_bucket(f['size'])]
        a[0] += 1
        a[1] += f['size']
        a[2] += f['size'] * f['price']
        a[3] += f['size'] * won
    print(f'  NO-only fill-size edge: n={len(rows):,} '
          f'sh={sum(f["size"] for f in rows):,.0f}')
    print(f"    {'size':>8}{'n':>7}{'shares':>10}{'win':>8}{'edge_c':>9}")
    for b in ('<5', '5-10', '10-20', '20-50', '50-100', '100+'):
        if b not in agg:
            continue
        n, sh, cost, pay = agg[b]
        print(f'{b:>8}{n:>7}{sh:>10,.0f}{pay/sh:>8.1%}'
              f'{(pay-cost)/sh*100:>+9.2f}')


def epoch(s):
    return int(dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())


def load_family(slug, family):
    if family == 'highest':
        return 'highest-temperature' in slug
    if family == 'lowest':
        return 'lowest-temperature' in slug
    if family == 'temperature':
        return ('highest-temperature' in slug) or ('lowest-temperature' in slug)
    if family == 'precip':
        return 'precipitation' in slug
    if family == 'snow':
        return 'snow' in slug
    if family == 'weather':
        return any(x in slug for x in ('highest-temperature', 'lowest-temperature',
                                       'precipitation', 'snow'))
    if family == 'all':
        return True
    raise ValueError(f'unknown family {family!r}')


def load_allow_conditions(path):
    """Read a JSON list (or {"conditions": [...]}) of condition ids."""
    data = pmlib.load_json_strict(path)
    if isinstance(data, dict):
        data = data.get('conditions') or data.get('conds') or []
    if not isinstance(data, list):
        raise ValueError('allow-file must be a list or a conditions wrapper')
    return {str(c).lower() for c in data if c}


def load_resolution_times(path):
    """Read condition -> resolution epoch from a JSON map.

    The permanent settlement cache stores only the final winner.  It has no
    resolution timestamp, so using it with an end-date cutoff can leak future
    information: a market may have ended before the cutoff but only resolved
    afterwards.  This sidecar is produced from Gamma's ``closedTime`` and is
    used to keep historical replays causal.

    Accepted shapes:
      {"0x...": 1790000000, ...}
      {"times": {"0x...": 1790000000, ...}, "meta": {...}}
      {"0x...": {"closed_ts": 1790000000}, ...}
    """
    raw = pmlib.load_json_strict(path)
    if isinstance(raw, dict) and isinstance(raw.get('times'), dict):
        raw = raw['times']
    if not isinstance(raw, dict):
        raise ValueError('resolution-times must be a JSON object')
    out = {}
    for cond, value in raw.items():
        if isinstance(value, dict):
            value = value.get('closed_ts', value.get('ts'))
        try:
            ts = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(ts) and ts > 0:
            out[str(cond).lower()] = ts
    return out


def settlement_lookahead_error(end, cutoff, resolution_times,
                               allow_noncausal=False):
    """Reject a future cutoff without causal resolution-time evidence."""
    if cutoff < end:
        return ('--settle-cutoff is before --end; the fill window would run '
                'past the settlement/mark cutoff')
    if cutoff > end and resolution_times is None and not allow_noncausal:
        return ('--settle-cutoff is after --end but --resolution-times is '
                'missing; refusing future settlement lookahead '
                '(pass --allow-noncausal-settlement only for legacy diagnostics)')
    return None


def definite_winner(row):
    """True only for a genuine two-sided 0/1 settlement.

    Do not infer a missing side: a one-sided cache row is structurally
    ambiguous and must stay unresolved.  This matches pmlib.definite_winner().
    """
    return (isinstance(row, dict)
            and isinstance(row.get('yes'), bool)
            and isinstance(row.get('no'), bool)
            and row['yes'] != row['no'])


def settled_at_cutoff(settled, resolution_times, cutoff, ends=None,
                      settle_grace=0.0):
    """Keep only winners whose real resolution time is at/before ``cutoff``.

    A missing timestamp is deliberately treated as unresolved.  This is the
    conservative choice: an end date alone is not evidence that the winner was
    knowable at the replay cutoff.

    When no resolution-time sidecar exists, the only causal fallback is
    ``endDate + settlement grace <= cutoff``.  The old fallback returned every
    definite winner in the final cache, which leaked future resolutions into
    earlier windows.  Callers must now provide ``ends`` for that fallback.
    """
    cutoff = float(cutoff)
    settle_grace = float(settle_grace)
    if not math.isfinite(cutoff) or not math.isfinite(settle_grace):
        raise ValueError('cutoff and settle_grace must be finite')
    if settle_grace < 0:
        raise ValueError('settle_grace must be >= 0')
    if resolution_times is None:
        if ends is None:
            raise ValueError('ends are required when resolution_times is None')
        out = {}
        for cond, win in (settled or {}).items():
            if not definite_winner(win):
                continue
            end = ends.get(cond)
            if end is None:
                end = ends.get(str(cond).lower())
            if end is None:
                continue
            if float(end) + settle_grace <= cutoff + 1e-9:
                out[str(cond).lower()] = win
        return out
    return {str(c).lower(): w for c, w in (settled or {}).items()
            if definite_winner(w)
            and resolution_times.get(str(c).lower(), float('inf')) <= cutoff}


def _reject_json_constant(value):
    raise ValueError(f'non-finite JSON constant {value!r}')


def load_settled_cache(path):
    """Read a settlement cache and fail closed on an unreadable/non-object file."""
    if not path:
        raise ValueError('settled cache path is required')
    try:
        raw = pmlib.load_json_strict(path)
    except Exception as exc:
        raise ValueError(f'settled cache unreadable: {path}: '
                         f'{type(exc).__name__}: {exc}') from exc
    if not isinstance(raw, dict):
        raise ValueError(f'settled cache root is {type(raw).__name__}, not object')
    return raw


def load_meta(family='highest', path='data/tape/universe_hist.jsonl'):
    tok, vol, tick, end, slug = {}, {}, {}, {}, {}
    for lineno, d in pmlib.iter_jsonl(path, strict=True, require_object=True):
        rows = d.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{path}:{lineno}: universe snapshot rows is not a list')
        for r in rows:
            if not isinstance(r, dict):
                raise ValueError(f'{path}:{lineno}: universe row is not an object')
            c = r.get('conditionId')
            if not c or not r.get('yes') or not r.get('no'):
                continue
            try:
                vol24 = float(r.get('vol24', 0) or 0)
                tick_size = float(r.get('tick') or 0.001)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(
                    f'{path}:{lineno}: bad vol/tick for {c}') from exc
            if not math.isfinite(vol24) or vol24 < 0:
                raise ValueError(f'{path}:{lineno}: bad vol24 for {c}: {vol24!r}')
            if not math.isfinite(tick_size) or tick_size <= 0:
                raise ValueError(f'{path}:{lineno}: bad tick for {c}: {tick_size!r}')
            tok[c] = (str(r['yes']), str(r['no']))
            vol[c] = vol24
            tick[c] = tick_size
            slug[c] = str(r.get('slug') or '')
            if r.get('end'):
                try:
                    end[c] = epoch(r['end'])
                except Exception as exc:
                    raise ValueError(
                        f'{path}:{lineno}: bad endDate for {c}: {r.get("end")!r}') from exc
    keep = {c for c, s in slug.items() if load_family(s, family)}
    return tok, vol, tick, end, keep


def load_vol_history(path='data/tape/universe_hist.jsonl'):
    """condition -> sorted [(snapshot_ts, vol24), ...].

    ``load_meta`` returns the last observed volume for each condition.  Using
    that in a historical replay would leak future volume into earlier cycles
    whenever a quote filter uses ``min_vol24``.  Keep the full snapshot series
    so ``simulate`` can look up the value known at each cycle.
    """
    out = collections.defaultdict(list)
    for lineno, d in pmlib.iter_jsonl(path, strict=True, require_object=True):
        rows = d.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{path}:{lineno}: universe snapshot rows is not a list')
        try:
            ts = int(d.get('ts'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{path}:{lineno}: bad snapshot ts') from exc
        if ts <= 0:
            raise ValueError(f'{path}:{lineno}: non-positive snapshot ts')
        for r in rows:
            if not isinstance(r, dict):
                raise ValueError(f'{path}:{lineno}: universe row is not an object')
            cond = r.get('conditionId')
            vol = r.get('vol24')
            if cond and vol is not None:
                try:
                    vol = float(vol)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError(
                        f'{path}:{lineno}: bad vol24 for {cond}') from exc
                if not math.isfinite(vol) or vol < 0:
                    raise ValueError(
                        f'{path}:{lineno}: bad vol24 for {cond}: {vol!r}')
                out[cond].append((ts, vol))
    for cond in out:
        out[cond].sort()
    return dict(out)


def vol_at(vol_hist, cond, ts, default=0.0):
    """Last vol24 snapshot at/before ``ts``; unknown history is 0, not future."""
    arr = (vol_hist or {}).get(cond) or []
    i = bisect.bisect_right(arr, (float(ts), float('inf'))) - 1
    return arr[i][1] if i >= 0 else float(default)


def load_tick_history(path='data/tape/universe_hist.jsonl'):
    """condition -> sorted [(snapshot_ts, tick), ...].

    ``load_meta`` returns each condition's final observed tick.  Historical
    quoting must instead use the last tick snapshot at or before the cycle;
    using the final value would put earlier quotes on a future price grid.
    """
    out = collections.defaultdict(list)
    for lineno, d in pmlib.iter_jsonl(path, strict=True, require_object=True):
        rows = d.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{path}:{lineno}: universe snapshot rows is not a list')
        try:
            ts = int(d.get('ts'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{path}:{lineno}: bad snapshot ts') from exc
        if ts <= 0:
            raise ValueError(f'{path}:{lineno}: non-positive snapshot ts')
        for r in rows:
            if not isinstance(r, dict):
                raise ValueError(f'{path}:{lineno}: universe row is not an object')
            cond = r.get('conditionId')
            if not cond:
                continue
            if r.get('tick') is None:
                # Legacy universe snapshots can omit tick; the replay treats
                # that as unknown (default 0.001), never as a corrupt row.
                continue
            try:
                tick = float(r.get('tick'))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'{path}:{lineno}: bad tick for {cond}') from exc
            if not math.isfinite(tick) or tick <= 0:
                raise ValueError(f'{path}:{lineno}: bad tick for {cond}: {tick!r}')
            out[cond].append((ts, tick))
    for cond in out:
        out[cond].sort()
    return dict(out)


def load_fee_schedule_history(path='data/tape/universe_hist.jsonl'):
    """condition -> sorted [(snapshot_ts, fee_schedule), ...].

    A market's fee rate can differ from the category default and can change
    during its life.  Keep the observed schedule series so fills use only the
    last schedule known at their decision timestamp.
    """
    out = collections.defaultdict(list)
    for lineno, d in pmlib.iter_jsonl(path, strict=True, require_object=True):
        rows = d.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{path}:{lineno}: universe snapshot rows is not a list')
        try:
            ts = int(d.get('ts'))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{path}:{lineno}: bad snapshot ts') from exc
        if ts <= 0:
            raise ValueError(f'{path}:{lineno}: non-positive snapshot ts')
        for r in rows:
            if not isinstance(r, dict):
                raise ValueError(f'{path}:{lineno}: universe row is not an object')
            cond = r.get('conditionId')
            schedule = r.get('feeSchedule')
            if not cond or (schedule is None and r.get('feesEnabled') is not False):
                continue
            try:
                schedule = pce._fee_schedule(dict(
                    schedule or {}, feesEnabled=r.get('feesEnabled')))
            except (AttributeError, TypeError, ValueError) as exc:
                raise ValueError(
                    f'{path}:{lineno}: invalid fee schedule for {cond}') from exc
            out[cond].append((ts, schedule))
    for cond in out:
        out[cond].sort(key=lambda row: row[0])
    return dict(out)


def fee_schedule_at(fee_hist, cond, ts):
    """Last observed fee schedule at/before ``ts``; missing is not zero."""
    arr = (fee_hist or {}).get(cond) or []
    i = bisect.bisect_right(arr, (float(ts), float('inf'))) - 1
    if i < 0:
        return None
    return dict(arr[i][1])


def tick_at(tick_hist, cond, ts, default=0.001):
    """Last observed tick at/before ``ts``; unknown history is not future."""
    arr = (tick_hist or {}).get(cond) or []
    i = bisect.bisect_right(arr, (float(ts), float('inf'))) - 1
    return arr[i][1] if i >= 0 else float(default)


def load_books(start, end, keep, mark_cutoff=None, path=None, empty_path=None):
    """Load warm-up books through the later of window end and mark cutoff.

    Fills still stop at ``end`` inside ``simulate()``.  The extra tail is used
    only to mark inventory at the settlement cutoff; loading it here keeps the
    mark causal (never a book after the cutoff) and avoids the old bug where a
    48h/72h run marked at the 24h window end.
    """
    stop = max(end, mark_cutoff if mark_cutoff is not None else end)
    out = []
    path = path or 'data/tape/books.jsonl'
    empty_path = (book_tape.empty_path_for(path)
                  if empty_path is None else empty_path)
    for src, lineno, b in book_tape.iter_rows(path, empty_path, strict=True):
        if b.get('empty') is True:
            try:
                cond = str(b.get('cond') or '')
                ts = float(b.get('ts'))
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'{src}:{lineno}: malformed empty book row') from exc
            if not cond or not math.isfinite(ts) or ts <= 0:
                raise ValueError(f'{src}:{lineno}: invalid empty book row')
            if not (ts < start - 4 * 3600 - 1800 or ts > stop):
                out.append(dict(b, cond=cond, ts=ts, empty=True))
            continue
        try:
            cond = str(b.get('cond') or '')
            ts = float(b.get('ts'))
            # New recorder rows carry millisecond observation and exchange
            # timestamps.  Use the precise local completion time for decision
            # availability while preserving the server clocks for audit.
            if b.get('observed_ts_ms') is not None:
                observed_ms = int(b['observed_ts_ms'])
                if not math.isfinite(observed_ms) or observed_ms <= 0:
                    raise ValueError('invalid observed timestamp')
                ts = observed_ms / 1000.0
            if b.get('request_ts_ms') is not None:
                request_ms = int(b['request_ts_ms'])
                if request_ms <= 0 or request_ms > ts * 1000.0:
                    raise ValueError('invalid request timestamp')
            for key in ('yes_book_ts_ms', 'no_book_ts_ms'):
                if b.get(key) is None:
                    continue
                try:
                    server_ms = int(b[key])
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError(f'invalid server timestamp {key}') from exc
                if server_ms <= 0:
                    raise ValueError(f'invalid server timestamp {key}')
            for key in ('yes_book_hash', 'no_book_hash'):
                if b.get(key) is not None and not str(b[key]).strip():
                    raise ValueError(f'invalid server hash {key}')
            prices = tuple(float(b[k]) for k in
                           ('yes_bid', 'yes_ask', 'no_bid', 'no_ask'))
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            if isinstance(exc, ValueError) and any(
                    marker in str(exc) for marker in
                    ('server timestamp', 'server hash', 'observed timestamp',
                     'request timestamp')):
                raise
            raise ValueError(f'{src}:{lineno}: malformed book row') from exc
        if (not cond or not math.isfinite(ts) or ts <= 0
                or any(not math.isfinite(p) or not 0.0 <= p <= 1.0
                       for p in prices)
                or prices[0] > prices[1] or prices[2] > prices[3]):
            raise ValueError(f'{src}:{lineno}: invalid book row')
        if b.get('tick') is not None:
            try:
                tick = float(b['tick'])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'{src}:{lineno}: bad book tick') from exc
            if not math.isfinite(tick) or tick <= 0:
                raise ValueError(f'{src}:{lineno}: bad book tick')
        for key in ('yes_bid_sz', 'no_bid_sz', 'yes_ask_sz', 'no_ask_sz'):
            if b.get(key) is None:
                continue
            try:
                size = float(b[key])
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'{src}:{lineno}: bad book size {key}') from exc
            if not math.isfinite(size) or size < 0:
                raise ValueError(f'{src}:{lineno}: bad book size {key}')
        if ts < start - 4 * 3600 - 1800 or ts > stop:
            continue
        if cond in keep:
            out.append(dict(b, cond=cond, ts=ts,
                            yes_bid=prices[0], yes_ask=prices[1],
                            no_bid=prices[2], no_ask=prices[3]))
    out.sort(key=lambda b: (b['ts'], 1 if b.get('empty') else 0))
    return out


def latest_books_at(books, cutoff):
    """Latest book per condition at or before ``cutoff`` (books are sorted)."""
    out = {}
    for b in books:
        if b.get('ts', 0) > cutoff:
            break
        if b.get('empty'):
            out.pop(b['cond'], None)
        else:
            out[b['cond']] = b
    return out


def _print_key(p):
    """Economic taker-sweep identity used by paper/live print matching."""
    try:
        ts = float(p['ts'])
    except (KeyError, TypeError, ValueError):
        return None
    return (ts, str(p.get('asset') or p.get('cond') or ''),
            str(p.get('wallet') or '').lower(), str(p.get('side') or ''))


def _ingest_delay(p):
    """Exact print arrival delay when the collector recorded ``ingest_ts``.

    Historical ``gt.jsonl`` rows predate the ingest timestamp.  New rows do
    carry it, and the paper desk drops a print when processing it more than
    two hours after the trade.  A replay must not silently keep a row whose
    exact recorded arrival already proves paper invisibility.
    """
    if p.get('ingest_ts') is None:
        return None
    try:
        return float(p['ingest_ts']) - float(p['ts'])
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def realtime_print_keys(paths, late_seconds=None):
    """Keys present in the real-time trade feed(s), not in inferred sweeps.

    When ``late_seconds`` is given, a real-time row whose own exact ingest
    timestamp proves it was late is not arrival proof.  A real-time row with
    no ingest timestamp still counts: older feeds predate that field.
    """
    keys = set()
    for path in paths or ():
        if not path or not os.path.exists(path):
            continue
        for _lineno, p in pmlib.iter_jsonl(path, strict=True, require_object=True):
            key = _print_key(p)
            if key is None:
                continue
            delay = _ingest_delay(p)
            if (late_seconds is not None and delay is not None
                    and delay > float(late_seconds)):
                continue
            keys.add(key)
    return keys


def exact_late_print_keys(paths, late_seconds=7200):
    """Keys whose exact ``ingest_ts - ts`` proves paper lateness.

    This complements :func:`late_gt_print_keys`: the old helper can only prove
    lateness from a contiguous fetch block.  New tapes have a stronger signal.
    A key observed on time in any source is retained, matching the paper's
    key-level dedup.
    """
    # Membership in the real-time feed is arrival evidence even when that row
    # has no ingest_ts (older trades.jsonl rows predate the field).  It must
    # override a late exact timestamp from the authoritative gt source, or the
    # key-level late set would still discard a print the paper desk saw live.
    realtime = realtime_print_keys(paths[1:], late_seconds=late_seconds)
    late, ontime = set(), set()
    for path in paths or ():
        if not path or not os.path.exists(path):
            continue
        for _lineno, p in pmlib.iter_jsonl(path, strict=True, require_object=True):
            delay = _ingest_delay(p)
            if delay is None:
                continue
            key = _print_key(p)
            if key is None:
                continue
            (late if delay > float(late_seconds) else ontime).add(key)
    return late - ontime - realtime


def late_gt_print_keys(gt_path, start, end, realtime_paths=(), late_seconds=7200):
    """Keys the paper desk could not have seen within ``late_seconds``.

    ``gt.jsonl`` is written in per-market fetch batches.  A line has no ingest
    timestamp, so the batch's maximum trade timestamp is a lower bound on when
    the batch was fetched: every row in that batch was already available.
    If that lower bound is more than ``late_seconds`` after a row's trade time,
    the row was provably invisible to the paper desk's 2h late-print filter.

    A matching key in the real-time ``trades.jsonl`` feed is never treated as
    late.  This is deliberately conservative: rows without proof of lateness
    are retained, and unknown arrival times are not invented.
    """
    if not gt_path or not os.path.exists(gt_path):
        return set()
    start, end, late_seconds = float(start), float(end), float(late_seconds)

    realtime = set()
    for path in realtime_paths:
        if not path or not os.path.exists(path):
            continue
        for _lineno, p in pmlib.iter_jsonl(path, strict=True, require_object=True):
            key = _print_key(p)
            if key is not None:
                realtime.add(key)

    late, ontime = set(), set()
    block = []
    block_max = None
    block_cond = None

    def finish_block():
        nonlocal block, block_max, block_cond
        if block_max is not None:
            for key, ts in block:
                if block_max - ts > late_seconds:
                    late.add(key)
                else:
                    ontime.add(key)
        block = []
        block_max = None

    for _lineno, p in pmlib.iter_jsonl(gt_path, strict=True, require_object=True):
        try:
            ts = float(p['ts'])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{gt_path}: malformed print timestamp') from exc
        if not math.isfinite(ts) or ts <= 0:
            raise ValueError(f'{gt_path}: invalid print timestamp {ts!r}')
        cond = str(p.get('cond') or '')
        if block_cond is not None and cond != block_cond:
            finish_block()
        block_cond = cond
        block_max = ts if block_max is None else max(block_max, ts)
        if start <= ts < end:
            key = _print_key(p)
            if key is not None:
                block.append((key, ts))
    finish_block()
    return late - ontime - realtime


def load_prints(start, end, keep, amap, paths=None,
                paper_arrival_filter=False, print_late_seconds=7200,
                require_arrival_proof=False):
    out = []
    paths = paths or ('data/tape/gt.jsonl', 'data/tape/trades.jsonl')
    filter_arrival = bool(paper_arrival_filter or require_arrival_proof)
    realtime = (realtime_print_keys(paths[1:], late_seconds=print_late_seconds)
                if filter_arrival else set())
    late = (late_gt_print_keys(paths[0], start, end, realtime_paths=paths[1:],
                               late_seconds=print_late_seconds)
            if filter_arrival else set())
    if filter_arrival:
        # A gt row without ingest_ts can still be linked by key to a trades
        # row whose exact arrival proves it late.  Apply that stronger proof
        # to the whole key set, not only to the row that carried ingest_ts.
        late |= exact_late_print_keys(paths, late_seconds=print_late_seconds)
    for p in fm.load_prints(*paths, amap=amap, strict=True):
        if p.get('ts', 0) < start or p.get('ts', 0) >= end:
            continue
        key = _print_key(p)
        delay = _ingest_delay(p)
        # Exact arrival evidence is stronger than block inference.  The old
        # frozen tape has no ingest_ts, so this leaves historical evidence
        # byte-for-byte unchanged.
        # A real-time-feed match is stronger evidence than the gt row's fetch
        # timestamp: the same sweep was observable before the late gt batch.
        if (filter_arrival and delay is not None
                and delay > float(print_late_seconds) and key not in realtime):
            continue
        if late and key in late:
            continue
        # In proof mode only a real-time-feed row or an exact ingest timestamp
        # counts as evidence that the paper desk could have seen the print.
        if (require_arrival_proof and delay is None
                and key not in realtime):
            continue
        x = amap.get(p.get('asset'))
        if x and x[0] in keep:
            out.append(p)
    out.sort(key=lambda p: p['ts'])
    return out


def load_pyes(start, end, keep, path=None):
    out = collections.defaultdict(list)
    path = path or 'data/weather/pyes_ledger.jsonl'
    if not os.path.exists(path):
        return out
    for d in load_pyes_ledger(path, conds=keep, start=start - 3600, end=end,
                              strict=True):
        out[d['cond']].append((int(d['ts']), float(d['p'])))
    for v in out.values():
        v.sort()
    return out


def merge_pairs(st, cond, merge_pnl, pc_list, pc_bins):
    p = st['positions'][cond]
    while p['yes'] > 1e-9 and p['no'] > 1e-9:
        m = min(p['yes'], p['no'])
        ya = p['yes_cost'] / p['yes']
        na = p['no_cost'] / p['no']
        cost = m * (ya + na)
        p['yes'] -= m; p['no'] -= m
        p['yes_cost'] -= m * ya; p['no_cost'] -= m * na
        if p['yes'] <= 1e-9:
            p.pop('yes_ts', None)
        if p['no'] <= 1e-9:
            p.pop('no_ts', None)
        st['cash'] += m
        st['realized'] += m - cost
        st['merged_cost'] = st.get('merged_cost', 0.0) + cost
        if st.get('_event_of'):
            ev = st['_event_of'].get(cond, cond)
            events = st.setdefault('_event_realized', {})
            events[ev] = events.get(ev, 0.0) + (m - cost)
        merge_pnl.append(m - cost)
        pc_list.append(ya + na)
        pc = ya + na
        b = '<.95' if pc < .95 else '.95-.98' if pc < .98 else '.98-1' if pc < 1 else '>=1'
        row = pc_bins[b]
        row[0] += 1; row[1] += m; row[2] += m - cost
        st['merged_sets'] = st.get('merged_sets', 0.0) + m


def _settled_winner(settled, cond):
    """Case-insensitive lookup for a normalized settlement map."""
    if not isinstance(settled, dict):
        return None
    win = settled.get(cond)
    if win is None:
        win = settled.get(str(cond).lower())
    return win


def end_iso_map(ends):
    """Epoch end map -> ISO strings expected by shadow.make_quotes."""
    return {c: dt.datetime.utcfromtimestamp(int(e)).strftime('%Y-%m-%dT%H:%M:%SZ')
            for c, e in ends.items() if e}


def account_residuals(positions, ends, settled, marks, settle_cutoff,
                      event_of=None, stale_marks=None, settle_grace=3600.0):
    """Split remaining inventory into settlement, fresh mark, stale mark, unknown.

    A position is realized when its market end plus the paper/live settlement
    grace is at or before ``settle_cutoff`` and a definite winner exists.  That
    intentionally allows holding inventory past the replay window until its
    real settlement.  A missing winner is NOT a zero: it stays in
    ``unresolved_cost`` and is never folded into realized P&L.  Only marks whose
    book is no older than the mark-age limit are fresh and enter ``mark_pnl`` /
    ``total``.  Older books are kept in ``stale_mark_pnl`` as a diagnostic and
    never folded into the headline total.
    """
    out = dict(settle_pnl=0.0, mark_pnl=0.0, settled_cost=0.0,
               mark_cost=0.0, unknown_cost=0.0, residual_sh=0.0,
               residual_cost=0.0, resid_yes_sh=0.0, resid_no_sh=0.0,
               resid_yes_cost=0.0, resid_no_cost=0.0,
               settle_yes_pnl=0.0, settle_no_pnl=0.0,
               mark_yes_pnl=0.0, mark_no_pnl=0.0, settle_payout=0.0,
               stale_mark_pnl=0.0, stale_mark_cost=0.0,
               stale_mark_yes_pnl=0.0, stale_mark_no_pnl=0.0,
               mark_conditions=0, stale_mark_conditions=0,
               unknown_conditions=0)
    stale_marks = stale_marks or {}
    settle_event = collections.defaultdict(float)
    for c, p in positions.items():
        qy, qn = p['yes'], p['no']
        if qy <= 1e-9 and qn <= 1e-9:
            continue
        cost = p['yes_cost'] + p['no_cost']
        out['residual_sh'] += qy + qn
        out['residual_cost'] += cost
        out['resid_yes_sh'] += qy
        out['resid_no_sh'] += qn
        out['resid_yes_cost'] += p['yes_cost']
        out['resid_no_cost'] += p['no_cost']
        s = _settled_winner(settled, c)
        if not definite_winner(s):
            s = None
        end = ends.get(c)
        if (s is not None and end is not None
                and end + float(settle_grace) <= settle_cutoff + 1e-9):
            payout = qy if s.get('yes') else qn
            out['settled_cost'] += cost
            out['settle_pnl'] += payout - cost
            out['settle_payout'] += payout
            out['settle_yes_pnl'] += (qy if s.get('yes') else 0.0) - p['yes_cost']
            out['settle_no_pnl'] += (qn if not s.get('yes') else 0.0) - p['no_cost']
            if event_of is not None:
                settle_event[event_of.get(c, c)] += payout - cost
        elif c in marks:
            ym, nm = marks[c]
            out['mark_cost'] += cost
            out['mark_pnl'] += qy * ym + qn * nm - cost
            out['mark_yes_pnl'] += qy * ym - p['yes_cost']
            out['mark_no_pnl'] += qn * nm - p['no_cost']
            out['mark_conditions'] += 1
        elif c in stale_marks:
            ym, nm = stale_marks[c]
            out['stale_mark_cost'] += cost
            out['stale_mark_pnl'] += qy * ym + qn * nm - cost
            out['stale_mark_yes_pnl'] += qy * ym - p['yes_cost']
            out['stale_mark_no_pnl'] += qn * nm - p['no_cost']
            out['stale_mark_conditions'] += 1
        else:
            # No winner and no book at all: keep the cost visible, do not
            # invent a zero payout or a mark-to-zero loss.
            out['unknown_cost'] += cost
            out['unknown_conditions'] += 1
    out['unresolved_cost'] = out['residual_cost'] - out['settled_cost']
    out['settle_event'] = dict(settle_event)
    return out


def marked_equity_metrics(st, fresh_books, latest_books, initial_cash, now=None):
    """Return flat, last-known-mid and cost-basis equity P&L.

    ``flat`` is the paper/live convention: a position without a book newer
    than ``book_age`` is marked at 0.5.  ``last_mid`` carries the latest
    causal book even when it is stale.  ``cost`` leaves open inventory at its
    purchase cost.  The latter two are diagnostics for risk measurement; they
    never feed fills, settlement or the headline total.
    """
    cash_pnl = float(st.get('cash') or 0.0) - float(initial_cash)
    flat = last_mid = cost = cash_pnl
    fresh_cost = stale_cost = nobook_cost = total_cost = 0.0
    n_open = n_fresh = n_stale = n_nobook = 0
    max_age = None
    fresh_books = fresh_books or {}
    latest_books = latest_books or {}
    try:
        mark_now = float(now if now is not None else st.get('_mark_now'))
    except (TypeError, ValueError):
        mark_now = None
    for cond, pos in (st.get('positions') or {}).items():
        yes = float(pos.get('yes') or 0.0)
        no = float(pos.get('no') or 0.0)
        if yes <= 1e-12 and no <= 1e-12:
            continue
        n_open += 1
        pos_cost = float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        total_cost += pos_cost
        cost += pos_cost
        fresh = fresh_books.get(cond) or {}
        try:
            fresh_mid = (float(fresh['yes_bid']) + float(fresh['yes_ask'])) / 2.0
            flat += yes * fresh_mid + no * (1.0 - fresh_mid)
            last_mid += yes * fresh_mid + no * (1.0 - fresh_mid)
            fresh_cost += pos_cost
            n_fresh += 1
            age = 0.0
        except (KeyError, TypeError, ValueError):
            latest = latest_books.get(cond) or {}
            try:
                latest_mid = (float(latest['yes_bid']) + float(latest['yes_ask'])) / 2.0
                last_mid += yes * latest_mid + no * (1.0 - latest_mid)
                stale_cost += pos_cost
                n_stale += 1
                try:
                    age = (max(0.0, mark_now - float(latest.get('ts') or 0.0))
                           if mark_now is not None else None)
                except (TypeError, ValueError):
                    age = None
            except (KeyError, TypeError, ValueError):
                flat += 0.5 * (yes + no)
                last_mid += 0.5 * (yes + no)
                nobook_cost += pos_cost
                n_nobook += 1
                age = None
            else:
                flat += 0.5 * (yes + no)
        if age is not None:
            max_age = age if max_age is None else max(max_age, age)
    coverage = (fresh_cost / total_cost) if total_cost > 1e-12 else 1.0
    return dict(
        flat=flat, last_mid=last_mid, cost=cost,
        fresh_cost=fresh_cost, stale_cost=stale_cost,
        nobook_cost=nobook_cost, total_cost=total_cost,
        coverage=coverage, n_open=n_open, n_fresh=n_fresh,
        n_stale=n_stale, n_nobook=n_nobook, max_age=max_age)


def marked_equity_pnl(st, books, initial_cash):
    """Mark a replay portfolio to fresh book mid, excluding injected cash."""
    return marked_equity_metrics(st, books, books, initial_cash)['flat']


def gate_settlement_coverage(positions, ends, settled, now, grace=3600):
    """Gate-style coverage: settled cost / (settled + due-open cost).

    Markets ending in the future are excluded from the denominator, matching
    ``carry_gate.settle_coverage``.  A market that has ended but still lacks a
    strict 0/1 winner stays in due-open and is never marked as settled.
    """
    settled_cost = due_open = future_open = 0.0
    for cond, pos in (positions or {}).items():
        cost = float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        if cost <= 1e-12:
            continue
        end = ends.get(cond)
        if (end is not None and end + grace <= float(now)
                and definite_winner(_settled_winner(settled, cond))):
            settled_cost += cost
        elif end is None or end + grace <= float(now):
            due_open += cost
        else:
            future_open += cost
    denom = settled_cost + due_open
    return dict(settled_cost=settled_cost, due_open_cost=due_open,
                future_open_cost=future_open,
                coverage=(settled_cost / denom if denom > 1e-12 else 1.0))


def coverage_lag_sensitivity(positions, ends, now,
                             lags=(0, 6, 12, 24, 36, 48),
                             extra_settled=None):
    """Coverage if every market ending within L hours of the gate is unresolved.

    This is a deterministic end-date stress, not an empirical UMA delay.  It
    answers the gate-relevant question without inventing resolution timestamps:
    how much of the due position cost was bought in the final L hours before
    the measurement point and therefore could still be open?
    """
    due = []
    for cond, pos in (positions or {}).items():
        cost = float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        if cost <= 1e-12:
            continue
        end = ends.get(cond)
        if end is None or end <= float(now):
            due.append((end, cost))
    # Positions settled inside the replay are no longer in ``positions``.  The
    # lag stress must still include their cost: a market that ended within the
    # stress window could have remained unresolved at the gate.
    for cond, cost in (extra_settled or {}).items():
        cost = float(cost or 0.0)
        if cost <= 1e-12:
            continue
        end = ends.get(cond)
        if end is None or end <= float(now):
            due.append((end, cost))
    total = sum(cost for _end, cost in due)
    out = {}
    for lag in lags:
        resolved = sum(cost for end, cost in due
                       if end is not None and end <= float(now) - float(lag) * 3600)
        out[str(lag)] = (resolved / total if total > 1e-12 else 1.0)
    return out


def simulate(tok, vol, tick, ends, prints, books, amap, start, end, min_yes_mid,
             size=5.0, exposure=8000.0, pair_cap=0.99, min_edge=0.01,
             improve=1,
             pyes=None, gate=False, fav_frac=0.0, pair_at_cap=False,
             min_leg=None, max_leg=None, max_yes_mid=0.97, fav_size=None,
             fav_size_min=None, premium_size=None, premium_size_min=None,
             premium_max_hours=None,
             max_no_spread=None, stable_3h=None, complete_naked=False,
             stable_hours=3.0,
             nontoxic=False, exclude_threshold=False, ladder=0,
             ladder_budget=False, max_event=None, max_condition=None,
             max_quotes=250,
             hedge_yes=False, hedge_yes_max_no=None, hybrid=False,
             tier_base=None, tier_extra=None,
             complete_max_cost=0.99,
             queue=False, queue_mult=1.0, sticky=False, settle_cutoff=None,
             mark_cutoff=None, mark_max_age=None,
             resolution_times=None,
             min_hours_to_end=None, max_hours_to_end=None, exclude=None,
             exclude_cities=None,
             max_end=None, no_pair_completion=False,
             late_size=None, late_hours=12.0,
             mid_size=None, mid_hours_lo=9.0, mid_hours_hi=12.0,
             min_vol24=0.0,
             max_touch_depth=None,
             pair_complete_min_edge=None,
             pair_complete_min_hold_hours=None,
             allow_single_leg_init=False,
             pair_completion_only=False,
             quote_fn=None,
             cycle=30, book_age=900, print_dedup=False,
             settled_path='data/settled_cache.json', vol_hist=None,
             tick_hist=None,
             fee_hist=None,
             mid_hist_mode='book', settle_during=None, settle_grace=3600):
    cycle = int(cycle)
    if cycle < 1:
        raise ValueError('cycle must be >= 1')
    try:
        start_num = float(start)
        end_num = float(end)
        exposure = float(exposure)
        size = float(size)
        pair_cap = float(pair_cap)
        min_edge = float(min_edge)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'invalid replay numeric input: {exc}') from exc
    if (not math.isfinite(start_num) or not math.isfinite(end_num)
            or not start_num.is_integer() or not end_num.is_integer()
            or end_num <= start_num):
        raise ValueError('replay start/end must be finite and end > start')
    start, end = int(start_num), int(end_num)
    min_edge_value = float(min_edge)
    if not math.isfinite(exposure) or exposure < 0:
        raise ValueError('exposure must be finite and >= 0')
    if not math.isfinite(size) or size < 0:
        raise ValueError('size must be finite and >= 0')
    if not math.isfinite(pair_cap) or not 0.0 <= pair_cap <= 1.0:
        raise ValueError('pair_cap must be finite and within [0, 1]')
    if not math.isfinite(min_edge) or min_edge < 0:
        raise ValueError('min_edge must be finite and >= 0')
    if complete_naked and fee_hist is None:
        raise ValueError(
            'complete_naked requires point-in-time fee history')
    for name, value in (('max_event', max_event),
                        ('max_condition', max_condition)):
        if value is None:
            continue
        try:
            value = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f'{name} must be finite and >= 0') from exc
        if not math.isfinite(value) or value < 0:
            raise ValueError(f'{name} must be finite and >= 0')
    queue_mult = float(queue_mult)
    if not math.isfinite(queue_mult) or queue_mult <= 0:
        raise ValueError('queue_mult must be finite and > 0')
    settle_grace = float(settle_grace)
    if not math.isfinite(settle_grace) or settle_grace < 0:
        raise ValueError('settle_grace must be finite and >= 0')
    if mid_hist_mode not in ('book', 'cycle'):
        raise ValueError("mid_hist_mode must be 'book' or 'cycle'")
    if settle_during is None:
        # A winner can only be booked inside the window when we know when it
        # became available.  Without resolution times, keep the legacy
        # hold-to-cutoff behaviour rather than using a future winner.
        settle_during = resolution_times is not None
    saved_cfg = dict(shadow.CFG)
    real_time = shadow.time.time
    try:
        settle_cutoff = float(end if settle_cutoff is None else settle_cutoff)
        mark_cutoff = float(settle_cutoff if mark_cutoff is None else mark_cutoff)
        mark_max_age = float(book_age if mark_max_age is None else mark_max_age)
        book_age = float(book_age)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'invalid replay cutoff/age: {exc}') from exc
    if not math.isfinite(settle_cutoff) or not math.isfinite(mark_cutoff):
        raise ValueError('settle_cutoff and mark_cutoff must be finite')
    if settle_cutoff < float(end):
        raise ValueError('settle_cutoff must be >= replay end')
    if mark_cutoff < float(end):
        raise ValueError('mark_cutoff must be >= replay end')
    if (not math.isfinite(mark_max_age) or mark_max_age < 0
            or not math.isfinite(book_age) or book_age <= 0):
        raise ValueError('mark_max_age must be finite >= 0 and book_age > 0')
    initial_cash = float(exposure)
    st = dict(cash=initial_cash, realized=0.0, positions={}, merged_sets=0.0,
              merged_cost=0.0, _mid_hist={}, _end=end_iso_map(ends))
    bi = 0
    # Books before `start` are intentional warm-up.  Prints before `start` are
    # not: a caller that passes a wider tape range must not book fills from a
    # previous window (this silently contaminated multi-window ad-hoc runs).
    if print_dedup:
        print_sweeps = shadow.collapse_prints(prints)
    else:
        print_sweeps = [shadow.as_sweep(p) for p in prints]
    pi = 0
    while pi < len(print_sweeps) and print_sweeps[pi]['ts'] < start:
        pi += 1
    latest = {}
    mid_hist = collections.defaultdict(list)
    st['_mid_hist'] = mid_hist
    last_sample = {}
    # A continuously running paper desk already has a 3h mid history when a
    # replay window starts.  Cycle-mode sampling must build that warm-up at
    # cycle boundaries too; otherwise the first three hours of every window
    # would be artificially blocked by the stable-3h gate.
    if mid_hist_mode == 'cycle':
        warm_start = start - 4 * 3600
        warm_bi = 0
        warm_latest = {}
        for wt in range(warm_start, start, cycle):
            while warm_bi < len(books) and books[warm_bi]['ts'] <= wt:
                b = books[warm_bi]
                if b.get('empty'):
                    warm_latest.pop(b['cond'], None)
                else:
                    warm_latest[b['cond']] = b
                warm_bi += 1
            shadow.update_mid_hist(st, fresh_books(warm_latest, wt, book_age), wt)
        bi = warm_bi
        latest = warm_latest
    settle_pnl = 0.0
    intra_settle_pnl = 0.0
    intra_settled_cost = 0.0
    intra_settled_by_cond = collections.Counter()
    intra_settle_yes_pnl = 0.0
    intra_settle_no_pnl = 0.0
    settle_log = []
    buy_cost = buy_sh = 0.0
    side_usd = collections.Counter()
    side_sh = collections.Counter()
    merge_pnl = []
    pc_list = []
    pc_bins = collections.defaultdict(lambda: [0, 0.0, 0.0])
    quotes_n = 0
    quoted_conditions = set()
    fill_n = 0
    fill_log = []
    fee_paid = 0.0
    fee_by_cause = collections.Counter()
    fee_by_cond = collections.Counter()
    fills_missing_fee_schedule = 0
    fee_schedule_fill_sources = collections.Counter()
    max_inv_cost = 0.0
    max_event_inv = 0.0
    min_cash = initial_cash
    peak_eq_mkt = 0.0
    maxdd_mkt = 0.0
    min_eq_mkt = 0.0
    peak_eq_last_mid = 0.0
    maxdd_last_mid = 0.0
    min_eq_last_mid = 0.0
    peak_eq_cost = 0.0
    maxdd_cost = 0.0
    min_eq_cost = 0.0
    coverage_min = 1.0
    coverage_sum = 0.0
    coverage_n = 0
    stale_cost_max = 0.0
    nobook_cost_max = 0.0
    persistent = {}
    event_of = {b['cond']: event_key(b.get('slug', '')) for b in books}
    st['_event_of'] = event_of
    settled_all = {}
    if settle_during:
        raw_settled = load_settled_cache(settled_path)
        settled_all = {str(c).lower(): w for c, w in (raw_settled or {}).items()
                       if definite_winner(w)}
    rt_all = {str(c).lower(): float(ts)
              for c, ts in (resolution_times or {}).items()}
    allowed_conds = ({c for c, e in ends.items() if e and e <= max_end}
                     if max_end is not None else None)

    def event_cost(cond):
        ev = event_of.get(cond, cond)
        return sum(p2['yes_cost'] + p2['no_cost']
                   for c2, p2 in st['positions'].items()
                   if event_of.get(c2, c2) == ev)

    def condition_cost(cond):
        p = st['positions'].get(cond)
        return (p['yes_cost'] + p['no_cost']) if p else 0.0

    def sleeve_alloc(order, take):
        """Split a merged quote fill across the sleeves that own it."""
        rem = order[4] if len(order) > 4 else None
        if not rem:
            return None
        rem = {k: max(0.0, float(v)) for k, v in rem.items()
               if float(v) > 1e-12}
        total = sum(rem.values())
        if total <= 1e-12:
            order[4] = rem
            return None
        left = float(take)
        alloc = {}
        keys = list(rem)
        for i, key in enumerate(keys):
            qty = left if i == len(keys) - 1 else float(take) * rem[key] / total
            qty = min(qty, rem[key])
            if qty > 1e-12:
                alloc[key] = qty
                rem[key] = max(0.0, rem[key] - qty)
            left -= qty
        order[4] = rem
        return alloc

    def refresh_event_peak():
        nonlocal max_event_inv
        by_event = collections.defaultdict(float)
        for cond, p in st['positions'].items():
            by_event[event_of.get(cond, cond)] += p['yes_cost'] + p['no_cost']
        if by_event:
            max_event_inv = max(max_event_inv, max(by_event.values()))
        return by_event

    def merge_all_pairs():
        """Apply the paper desk's single post-print merge pass."""
        for cond in list(st['positions']):
            merge_pairs(st, cond, merge_pnl, pc_list, pc_bins)

    def taker_fee_quote(cond, price, shares, *, decision_ts):
        """Return (fee, schedule) from the point-in-time schedule."""
        schedule = fee_schedule_at(fee_hist, cond, decision_ts)
        if not isinstance(schedule, dict):
            return None, None
        if schedule.get('takerOnly') is True:
            amount = float(pce.weather_taker_fee(
                price, shares, fee_schedule=schedule))
        else:
            return None, schedule
        return amount, schedule

    def record_taker_fee(cond, amount, schedule, *, cause):
        nonlocal fee_paid
        fee_paid += amount
        fee_by_cause[str(cause)] += amount
        fee_by_cond[cond] += amount
        fee_schedule_fill_sources['point_in_time_universe'] += 1
        return schedule

    def settle_due(now):
        """Book positions that are due and whose winner was knowable by `now`.

        Paper/live calls ``shadow.settle`` every cycle.  Holding a resolved
        position until the end of a 120h replay would keep its cost inside the
        exposure cap and silently understate capacity.  This mirrors the live
        rule: end + one-hour grace, a definite winner, and a resolution time
        no later than the current cycle.
        """
        nonlocal intra_settle_pnl, intra_settled_cost
        nonlocal intra_settle_yes_pnl, intra_settle_no_pnl
        if not settle_during:
            return 0
        n = 0
        for cond, pos in list(st['positions'].items()):
            if pos.get('yes', 0.0) <= 1e-9 and pos.get('no', 0.0) <= 1e-9:
                continue
            end = ends.get(cond)
            win = settled_all.get(str(cond).lower())
            rt = rt_all.get(str(cond).lower())
            if (end is None or win is None or rt is None
                    or now <= float(end) + float(settle_grace)
                    or now < float(rt) or now > float(settle_cutoff)):
                continue
            qy, qn = pos.get('yes', 0.0), pos.get('no', 0.0)
            cost = pos.get('yes_cost', 0.0) + pos.get('no_cost', 0.0)
            payout = qy if win.get('yes') else qn
            pnl = payout - cost
            st['cash'] += payout
            st['realized'] += pnl
            intra_settle_pnl += pnl
            intra_settled_cost += cost
            intra_settled_by_cond[cond] += cost
            intra_settle_yes_pnl += (qy if win.get('yes') else 0.0) - pos.get('yes_cost', 0.0)
            intra_settle_no_pnl += (qn if win.get('no') else 0.0) - pos.get('no_cost', 0.0)
            if st.get('_event_of'):
                ev = event_of.get(cond, cond)
                events = st.setdefault('_event_realized', {})
                events[ev] = events.get(ev, 0.0) + pnl
            settle_log.append(dict(
                cond=cond, ts=int(now), end=float(end), resolution_ts=float(rt),
                yes=qy, no=qn, cost=cost, payout=payout, pnl=pnl,
                winner={'yes': bool(win.get('yes')), 'no': bool(win.get('no'))}))
            pos['yes'] = pos['no'] = pos['yes_cost'] = pos['no_cost'] = 0.0
            pos['settled'] = {'yes': bool(win.get('yes')), 'ts': int(now)}
            n += 1
        return n
    try:
        shadow.CFG.clear()
        shadow.CFG.update(saved_cfg)
        shadow.CFG.update(dict(size=size, min_size=5, min_edge=min_edge,
                               tick=0.001, improve=improve, min_vol24=min_vol24,
                               max_spread=0.15, mid_tol=0.02, min_p_side=0.02,
                               max_quotes=max_quotes, max_exposure=exposure,
                               min_yes_mid=min_yes_mid, max_mid=max_yes_mid,
                               min_leg_price=min_leg, max_leg_price=max_leg,
                               stable_3h_tol=stable_3h, max_no_spread=max_no_spread,
                               max_touch_depth=max_touch_depth,
                               pair_complete_min_edge=pair_complete_min_edge,
                               pair_complete_min_hold_hours=pair_complete_min_hold_hours,
                               allow_single_leg_init=allow_single_leg_init,
                               pair_completion_only=pair_completion_only,
                               stable_hours=stable_hours,
                               nontoxic=nontoxic,
                               exclude_threshold=exclude_threshold,
                               hedge_yes=hedge_yes,
                               hedge_yes_max_no=hedge_yes_max_no,
                               fav_size=fav_size,
                               fav_size_min=(0.85 if fav_size_min is None
                                             else fav_size_min),
                               premium_size=premium_size,
                               premium_size_min=premium_size_min,
                               premium_max_hours=premium_max_hours,
                               fav_improve_frac=fav_frac,
                               pair_complete_at_cap=pair_at_cap,
                               no_pair_completion=no_pair_completion,
                               late_size=late_size, late_hours=late_hours,
                               mid_size=mid_size, mid_hours_lo=mid_hours_lo,
                               mid_hours_hi=mid_hours_hi,
                               complete_naked=complete_naked,
                               min_hours_to_end=min_hours_to_end,
                               max_hours_to_end=max_hours_to_end,
                               exclude_cities=exclude_cities))
        def take_completions():
            """Complete a one-sided position at the opposite ask when it locks
            at least min_edge.  This is the target-style taker leg; the book's
            ask size caps each take so the replay does not assume infinite depth.
            """
            nonlocal buy_cost, buy_sh, fill_n, max_inv_cost, min_cash
            nonlocal fills_missing_fee_schedule
            fresh = fresh_books(latest, t, book_age)
            for cond, pos in list(st['positions'].items()):
                y, n = pos['yes'], pos['no']
                if abs(y - n) <= 1e-9:
                    continue
                # A completion is a taker fill against the opposite ask.  It
                # must use the same freshness gate as maker quotes: a stale
                # book cannot justify a fill at a price that may no longer be
                # available.
                b = fresh.get(cond)
                if not b:
                    continue
                held = 'yes' if y > n else 'no'
                opp = 'no' if held == 'yes' else 'yes'
                qty = abs(y - n)
                held_avg = pos[held + '_cost'] / pos[held]
                min_edge = float(pair_complete_min_edge
                                 if pair_complete_min_edge is not None
                                 else min_edge_value)
                # The frozen strategy locks a pair only when the post-fee
                # edge remains positive.  Apply the threshold to the published
                # ask first; the actual all-in edge is checked again after the
                # fee-aware sweep so a fee resize cannot hide a zero-edge fill.
                opp_ask = b.get(opp + '_ask')
                try:
                    opp_ask = float(opp_ask)
                except (TypeError, ValueError, OverflowError):
                    continue
                if (not math.isfinite(opp_ask)
                        or held_avg + opp_ask > 1.0 - min_edge + 1e-12):
                    continue
                max_price = float(complete_max_cost) - held_avg
                if max_price <= 0:
                    continue
                inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                               for p2 in st['positions'].values())
                cap_values = [max(0.0, exposure - inv_cost)]
                if max_event is not None:
                    cap_values.append(max(0.0, float(max_event) -
                                         event_cost(cond)))
                if max_condition is not None:
                    cap_values.append(max(0.0, float(max_condition) -
                                         condition_cost(cond)))
                cap_room = min(cap_values) if cap_values else None
                # The fee consumes the same all-in cap as notional.  Fetch the
                # full affordable-by-price and event-room depth first, then
                # solve for the deepest prefix whose exact notional + fee fits.
                # A half-cap provisional sweep can erase a valid completion
                # when the fee is high or the remaining room is tiny.
                max_notional = cap_room
                if cap_room is not None and cap_room <= 0:
                    continue
                raw_levels = b.get(opp + '_ask_levels')
                levels_used = []
                cost = 0.0
                depth_evidence = None
                if isinstance(raw_levels, list):
                    # Levels are execution evidence only when the tape marks
                    # them complete.  A list attached to depth_available=False
                    # is contradictory and must not become a full-depth fill.
                    if b.get('depth_available') is not True:
                        continue
                    if not ask_levels_agree_with_touch(b, opp):
                        continue
                    try:
                        # First obtain the full visible fill up to the
                        # event/exposure room; the all-in solver below shrinks
                        # the quantity once using exact per-level fees.
                        levels_used, cost = sweep_ask_levels(
                            b, opp, qty, max_price=max_price,
                            max_notional=max_notional)
                    except ValueError:
                        levels_used, cost = [], 0.0
                    if not levels_used:
                        continue
                    top_ask = float(levels_used[0]['price'])
                    qty = sum(float(level['size']) for level in levels_used)

                    def _all_in_cap_ok(candidate_levels):
                        schedule = fee_schedule_at(fee_hist, cond, t)
                        if not isinstance(schedule, dict):
                            return False
                        try:
                            candidate_fee = float(pce.sweep_fee(
                                candidate_levels, fee_schedule=schedule))
                        except ValueError:
                            return False
                        candidate_cost = sum(
                            float(level['size']) * float(level['price'])
                            for level in candidate_levels)
                        return candidate_cost + candidate_fee <= cap_room + 1e-9

                    # Fit the all-in (notional + exact rounded fee) cap.
                    # Asks are swept in price order: keep whole affordable
                    # levels, then bisect the first level whose full quantity
                    # does not fit.  If even the first unit at that level
                    # cannot fit, stop: deeper asks are never acceptable while
                    # an earlier ask price is still displayed.
                    if cap_room is not None and levels_used:
                        full_levels = [dict(level) for level in levels_used]
                        fitted = []
                        for level in full_levels:
                            candidate = fitted + [dict(level)]
                            if _all_in_cap_ok(candidate):
                                fitted = candidate
                                continue
                            lo, hi = 0.0, float(level['size'])
                            for _ in range(48):
                                mid = (lo + hi) / 2.0
                                probe = fitted + [dict(level, size=mid)]
                                if _all_in_cap_ok(probe):
                                    lo = mid
                                else:
                                    hi = mid
                            if lo > 1e-9:
                                fitted.append(dict(level, size=lo))
                            break
                        levels_used = fitted
                        if not levels_used:
                            continue
                        cost = sum(float(level['size']) * float(level['price'])
                                   for level in levels_used)
                        qty = sum(float(level['size']) for level in levels_used)
                        # Reject any residual exact violation rather than let
                        # a floating-point boundary emit an over-cap fill.
                        if not _all_in_cap_ok(levels_used):
                            continue
                    ask = cost / qty if qty > 1e-12 else 0.0
                    schedule_now = fee_schedule_at(fee_hist, cond, t)
                    if not isinstance(schedule_now, dict):
                        fills_missing_fee_schedule += 1
                        continue
                    if schedule_now.get('takerOnly') is not True:
                        fills_missing_fee_schedule += 1
                        continue
                    try:
                        fee_now = float(pce.sweep_fee(
                            levels_used, fee_schedule=schedule_now))
                    except ValueError:
                        fills_missing_fee_schedule += 1
                        continue
                    if (qty > 1e-12
                            and held_avg + (cost + fee_now) / qty
                            > 1.0 - min_edge + 1e-12):
                        continue
                    if qty <= 1e-9 or ask <= 0:
                        continue
                    depth_evidence = dict(
                        depth_available=True, depth_source=DEPTH_FULL_L2,
                        depth_fallback_reason=None,
                        depth_levels_used=len(levels_used),
                        depth_available_qty=qty,
                        depth_touch_size_used=None,
                        depth_missing_size_assumed=False)
                    depth_evidence.update(_book_depth_identity(b, opp))
                    fee_amount = fee_now
                    fee_schedule = schedule_now
                    # Consume the visible levels so a later cycle cannot reuse
                    # the same displayed ask liquidity.
                    remaining_levels = []
                    for raw in raw_levels:
                        try:
                            price = float(raw['price'])
                            size = float(raw['size'])
                        except (KeyError, TypeError, ValueError, OverflowError):
                            continue
                        used_size = sum(float(level['size'])
                                        for level in levels_used
                                        if abs(float(level['price']) - price) <= 1e-12)
                        size -= used_size
                        if size > 1e-12:
                            remaining_levels.append(dict(raw, size=size))
                    # Keep the aggregate touch fields intact for marking.
                    # The depth list is the execution source; once it is empty,
                    # later takers see no displayed depth rather than reusing
                    # the original touch.
                    b[opp + '_ask_levels'] = remaining_levels
                else:
                    try:
                        top_ask = float(b[opp + '_ask'])
                    except (KeyError, TypeError, ValueError, OverflowError):
                        continue
                    if (not math.isfinite(top_ask)
                            or top_ask <= 0 or top_ask > max_price + 1e-12):
                        continue
                    ask_sz_raw = b.get(opp + '_ask_sz')
                    missing_size_assumed = ask_sz_raw is None
                    if missing_size_assumed:
                        ask_sz = qty
                    else:
                        try:
                            ask_sz = float(ask_sz_raw)
                        except (TypeError, ValueError, OverflowError):
                            continue
                        if not math.isfinite(ask_sz) or not (ask_sz > 0):
                            continue
                    qty = min(qty, ask_sz)
                    if qty <= 0:
                        continue
                    if top_ask > 1e-12:
                        qty = min(qty, max(0.0, max_notional or 0.0) / top_ask)
                    if qty <= 1e-9:
                        continue
                    ask = top_ask
                    cost = qty * ask
                    fee_amount, fee_schedule = taker_fee_quote(
                        cond, ask, qty, decision_ts=t)
                    if fee_amount is None:
                        fills_missing_fee_schedule += 1
                        continue
                    if (cap_room is not None
                            and cost + fee_amount > cap_room + 1e-9):
                        # The touch fallback cannot be resized safely without
                        # an all-in solve; reject rather than exceed the cap.
                        continue
                    depth_evidence = dict(
                        depth_available=False,
                        depth_source=DEPTH_TOUCH_FALLBACK,
                        depth_fallback_reason=(
                            'ask_levels_and_size_missing'
                            if missing_size_assumed else 'ask_levels_missing'),
                        depth_levels_used=0,
                        depth_available_qty=ask_sz,
                        depth_touch_size_used=(None if missing_size_assumed
                                               else ask_sz),
                        depth_missing_size_assumed=missing_size_assumed)
                record_taker_fee(cond, fee_amount, fee_schedule,
                                 cause='completion')
                st['cash'] -= cost + fee_amount
                min_cash = min(min_cash, st['cash'])
                pos[opp] += qty
                # Cost basis is all-in.  The taker fee belongs to the shares
                # being held and must flow through merge/settlement PnL once.
                pos[opp + '_cost'] += cost + fee_amount
                if pos[opp] - qty <= 1e-9:
                    pos[opp + '_ts'] = t
                yes_token, no_token = tok.get(cond, (None, None))
                asset = yes_token if opp == 'yes' else no_token
                fill_log.append(dict(
                    cond=cond, leg=opp, price=ask, size=qty, ts=t,
                    cause='completion',
                    asset=asset, side='BUY', wallet='completion',
                    tick=float(tick_now.get(cond) or 0.001),
                    cycle_ts=int(t),
                    quote_book_ts=b.get('ts'), quote_bid=b.get(opp + '_bid'),
                    quote_ask=top_ask,
                    quote_age=(t - b['ts']) if b.get('ts') is not None else None,
                    levels_used=levels_used,
                    fee=fee_amount,
                    fee_schedule=fee_schedule,
                    fee_source='point_in_time_universe',
                    **depth_evidence))
                buy_cost += cost + fee_amount
                buy_sh += qty
                side_usd[opp] += cost
                side_sh[opp] += qty
                fill_n += 1
                inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                               for p2 in st['positions'].values())
                max_inv_cost = max(max_inv_cost, inv_cost)

        for t in range(start, end, cycle):
            while bi < len(books) and books[bi]['ts'] <= t:
                b = books[bi]
                if b.get('empty'):
                    latest.pop(b['cond'], None)
                else:
                    latest[b['cond']] = b
                bi += 1
                c = b['cond']
                try:
                    mid = (float(b['no_bid']) + float(b['no_ask'])) / 2.0
                except Exception:
                    continue
                if mid_hist_mode == 'book':
                    if c not in last_sample or b['ts'] - last_sample[c] >= 600:
                        mid_hist[c].append([int(b['ts']), round(mid, 4)])
                        last_sample[c] = b['ts']
                        if len(mid_hist[c]) > 24:
                            del mid_hist[c][:-24]
            recent = fresh_books(latest, t, book_age)
            if mid_hist_mode == 'cycle':
                # Match the paper/live desk: sample the latest fresh book at
                # each cycle boundary, not at the book's own timestamp.  The
                # 3h stability gate compares samples against time.time(), so
                # book-time sampling can shift the chosen sample at the
                # 900-second matching boundary.
                shadow.update_mid_hist(st, recent, t)
                mid_hist = st['_mid_hist']
            vol_now = vol
            if vol_hist is not None:
                # Only use a volume snapshot that existed at this cycle.  A
                # missing prior snapshot is unknown -> 0, never the final tape
                # value (which would be lookahead).
                vol_now = {c: vol_at(vol_hist, c, t, 0.0) for c in recent}
            tick_now = tick
            if tick_hist is not None:
                # Ticks change over a market's life.  The paper desk reads the
                # latest universe snapshot each cycle; historical replay must
                # do the same instead of using load_meta()'s final tick.
                tick_now = {c: tick_at(tick_hist, c, t, 0.001)
                            for c in recent}
            # Live order is process-prints -> merge -> complete -> mount
            # quotes.  At a replay cycle boundary, ``recent`` is the book the
            # desk could see at ``t`` and the position state predates prints in
            # [t, t+cycle).  Completing here prevents a taker leg from using
            # inventory that only arrives later in the same cycle (a
            # look-ahead that also made completion timestamps precede their
            # own maker fills in the audit).
            if complete_naked:
                take_completions()
                refresh_event_peak()
            merge_all_pairs()
            refresh_event_peak()
            pys = {}
            if gate and pyes:
                for c in recent:
                    arr = pyes.get(c)
                    if not arr:
                        continue
                    i = bisect.bisect_right(arr, (t, 2.0)) - 1
                    if i >= 0:
                        pys[c] = arr[i][1]
            shadow.time.time = lambda t=t: t
            st['_mid_hist'] = mid_hist
            inv_cost_now = sum(p2['yes_cost'] + p2['no_cost']
                               for p2 in st['positions'].values())
            remaining = max(0.0, exposure - inv_cost_now)
            if quote_fn is not None:
                rows = quote_fn(recent, tok, vol_now, pys, st, tick_now,
                                remaining,
                                max_quotes)
                if allowed_conds is not None:
                    rows = [r for r in rows if r['cond'] in allowed_conds]
                if exclude:
                    rows = [r for r in rows if r['cond'] not in exclude]
            else:
                out = shadow.make_quotes(recent, tok, vol_now, pys, st,
                                         tick_now,
                                         gate=gate)
                if allowed_conds is not None:
                    out = [x for x in out if x[1] in allowed_conds]
                if exclude:
                    out = [x for x in out if x[1] not in exclude]
                budget = remaining if ladder_budget else None
                rows = expand_ladder_quotes(
                    out, tick_now, ladder, budget, hybrid=hybrid,
                    tier_base=tier_base, tier_extra=tier_extra,
                    min_leg=min_leg)
            # Live reserves the shared event cap before orders rest.  Apply the
            # same reservation here so replay fills cannot come from quotes the
            # real executor would have trimmed or dropped.
            rows, _event_trimmed = shadow.cap_rows_by_event(
                rows, st.get('positions'), latest, max_event,
                min_size=shadow.CFG.get('min_size', 5), books_last=latest)
            # Paper/live order is process-prints -> merge -> mount quotes ->
            # settle.  The newly mounted quotes therefore see pre-settlement
            # exposure, while fills in the following interval see the released
            # exposure.  Settlement must not run before quote generation.
            settle_due(t)
            quoted_conditions.update(r['cond'] for r in rows)
            quotes_n += len(rows)
            qmap = collections.defaultdict(list)
            new_persistent = {}
            for row in rows:
                cond, leg, px = row['cond'], row['leg'], row['price']
                sz, tk = row['size'], row['tick']
                # A combined quote function can resize a level when the shared
                # budget changes, and the paper desk keys sticky orders by both
                # size and sleeve composition.  Include both here so a quote
                # that changes ownership does not inherit an unrelated FIFO
                # remainder.
                sleeve_key = (tuple(sorted(
                    (str(k), round(float(v), 6))
                    for k, v in (row.get('sleeve_sizes') or {}).items()))
                    if quote_fn is not None else ())
                key = ((cond, leg, round(float(px), 8), round(float(sz), 6),
                        sleeve_key)
                       if quote_fn is not None else (cond, leg, px))
                if key in new_persistent:
                    continue
                b = recent.get(cond) or {}
                bid_sz_raw = b.get(leg + '_bid_sz')
                try:
                    bid = float(b[leg + '_bid'])
                except Exception:
                    bid = None
                try:
                    bid_sz = float(bid_sz_raw or 0.0)
                except (TypeError, ValueError, OverflowError):
                    bid_sz = 0.0
                if sticky and key in persistent:
                    order = persistent[key]
                else:
                    # A queue-aware quote must carry the provenance of the
                    # depth used to place it.  A touch-size fallback is retained
                    # for diagnosis but is rejected by the execution gate.
                    queued = queue and bid is not None and px <= bid + 1e-9
                    ahead, depth_evidence = bid_depth_ahead_with_evidence(
                        b, leg, px, queue_mult, bid_sz,
                        touch_size_available=bid_sz_raw is not None,
                        require_explicit_depth=True)
                    if not queued:
                        ahead = 0.0
                    sleeve_sizes = dict(row.get('sleeve_sizes') or {})
                    sleeves = list(row.get('sleeves') or sleeve_sizes)
                    order = [px, sz, ahead, key, sleeve_sizes, sleeves,
                             float(tk), depth_evidence, b.get('ts'), ahead,
                             b.get('ts')]
                new_persistent[key] = order
                qmap[(cond, leg)].append(order)
            for key in list(qmap):
                qmap[key].sort(key=lambda z: -z[0])
            if sticky:
                persistent = new_persistent
            while pi < len(print_sweeps) and print_sweeps[pi]['ts'] < t + cycle:
                p = print_sweeps[pi]; pi += 1
                x = amap.get(p.get('asset'))
                if not x:
                    continue
                cond, leg = x
                other = 'no' if leg == 'yes' else 'yes'
                qleg = leg if p['side'] == 'SELL' else other
                arr = qmap.get((cond, qleg))
                if not arr:
                    continue
                levels = p['levels']
                pmin = min(px for px, _sz in levels)
                pmax = max(px for px, _sz in levels)
                used = 0.0
                for order in list(arr):
                    px, rem, ahead, order_key = order[:4]
                    if p['side'] == 'SELL':
                        hit = pmin <= px + 1e-9
                    else:
                        hit = px >= (1 - pmax) - 1e-9
                    if not hit:
                        break
                    left = shadow.sweep_reach(p, px, p['side']) - used
                    if left <= 1e-9:
                        continue
                    if ahead > 1e-9:
                        eaten = min(left, ahead)
                        order[2] -= eaten
                        left -= eaten
                        used += eaten
                        if left <= 0:
                            break
                    # ``size`` is the quote engine's base size, not a cap on
                    # every expanded row.  A combined/tiered quote can be
                    # larger (low s300, tier-extra), and the paper desk fills
                    # the full resting remainder.  Using the base size here
                    # silently capped every low-s300 replay at 200 shares.
                    qty = min(left, rem)
                    if qty <= 0:
                        continue
                    pos = st['positions'].setdefault(cond, dict(
                        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
                    opp = 'no' if qleg == 'yes' else 'yes'
                    if pos[opp] > 1e-9:
                        opp_avg = pos[opp + '_cost'] / pos[opp]
                        if opp_avg + px > pair_cap + 1e-12:
                            continue
                    inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                                   for p2 in st['positions'].values())
                    # The paper/live fill loop partially fills up to the
                    # remaining cap instead of dropping a print that would
                    # exceed it.  Mirror that here; otherwise a print that is
                    # one share too large disappears entirely and understates
                    # capacity.  Cash is not a separate gate in shadow.py:
                    # max_exposure already bounds filled inventory cost.  Fees
                    # already paid are sunk and must not reduce future maker
                    # capacity; taker cost basis includes them.
                    if px > 1e-12:
                        qty = min(qty, max(0.0, exposure - inv_cost) / px)
                        if max_event is not None:
                            qty = min(qty, max(0.0, float(max_event) -
                                               event_cost(cond)) / px)
                        if max_condition is not None:
                            qty = min(qty, max(0.0, float(max_condition) -
                                               condition_cost(cond)) / px)
                    if qty <= 1e-9:
                        continue
                    # Weather makers are never charged.  A missing fee
                    # schedule is still rejected because it proves the token
                    # metadata was incomplete; zero fee is not inferred from
                    # absence.
                    fill_ts = float(p.get('ts') or t)
                    schedule_now = fee_schedule_at(fee_hist, cond, fill_ts)
                    if fee_hist and schedule_now is None:
                        fills_missing_fee_schedule += 1
                        continue
                    fee_amount, fee_schedule = 0.0, schedule_now
                    st['cash'] -= qty * px
                    min_cash = min(min_cash, st['cash'])
                    if pos[qleg] <= 1e-9:
                        pos[qleg + '_ts'] = fill_ts
                    pos[qleg] += qty
                    pos[qleg + '_cost'] += qty * px
                    qb = recent.get(cond) or {}
                    # Queue-ahead consumption mutates order[2] as earlier
                    # prints consume the resting queue.  Preserve the original
                    # quote-time queue count and bind every fill to the
                    # immutable snapshot that produced it.
                    stored_depth = (order[7] if len(order) > 7
                                    and isinstance(order[7], dict) else None)
                    if stored_depth is not None:
                        depth_evidence = dict(stored_depth)
                        depth_evidence['depth_ahead_shares'] = float(
                            order[9] if len(order) > 9 else ahead)
                    else:
                        depth_evidence = _depth_evidence(
                            DEPTH_INVALID_L2, available=False,
                            fallback_reason='order_depth_evidence_missing')
                    fill = dict(
                        cond=cond, leg=qleg, price=px, size=qty, ts=fill_ts,
                        cycle_ts=int(t),
                        wallet=p.get('wallet'), asset=p.get('asset'),
                        print_ts=fill_ts, cause='maker',
                        print_side=p.get('side'),
                        print_price=(pmin if p['side'] == 'SELL' else pmax),
                        # The quote engine prices on the book's tick grid.  The
                        # universe snapshot can legitimately differ while a
                        # tick migration is being observed, so keep both values:
                        # `tick` validates the fill price; `universe_tick` is
                        # the independent causal-audit signal.
                        tick=float(order[6] if len(order) > 6 else
                                   tick_now.get(cond) or 0.001),
                        universe_tick=float(tick_now.get(cond) or 0.001),
                        quote_book_ts=qb.get('ts'),
                        quote_bid=qb.get(qleg + '_bid'),
                        quote_ask=qb.get(qleg + '_ask'),
                        quote_age=(fill_ts - qb['ts']
                                   if qb.get('ts') is not None else None),
                        fee=fee_amount,
                        fee_schedule=fee_schedule,
                        fee_source='maker_zero_by_protocol',
                        **depth_evidence)
                    alloc = sleeve_alloc(order, qty)
                    if len(order) > 5 and order[5]:
                        fill['sleeves'] = list(order[5])
                    if alloc:
                        fill['sleeve_alloc'] = alloc
                    fill_log.append(fill)
                    order[1] -= qty
                    left -= qty
                    used += qty
                    if order[1] <= 1e-9:
                        arr.remove(order)
                    buy_cost += qty * px; buy_sh += qty
                    side_usd[qleg] += qty * px; side_sh[qleg] += qty
                    fill_n += 1
                    inv_cost = sum(p2['yes_cost'] + p2['no_cost']
                                   for p2 in st['positions'].values())
                    max_inv_cost = max(max_inv_cost, inv_cost)
                    refresh_event_peak()
            if sticky:
                for orders in qmap.values():
                    for order in orders:
                        if order[1] <= 1e-9:
                            persistent.pop(order[3], None)
            merge_all_pairs()
            refresh_event_peak()
            # Paper/live rebuild the mark from fresh books only (book_keep);
            # an old touch must not leak into the intraday max-DD series.
            eq_now = marked_equity_pnl(st, recent, initial_cash)
            mark_now = marked_equity_metrics(
                st, recent, latest, initial_cash, now=t)
            peak_eq_mkt = max(peak_eq_mkt, eq_now)
            maxdd_mkt = max(maxdd_mkt, peak_eq_mkt - eq_now)
            min_eq_mkt = min(min_eq_mkt, eq_now)
            eq_last = mark_now['last_mid']
            peak_eq_last_mid = max(peak_eq_last_mid, eq_last)
            maxdd_last_mid = max(maxdd_last_mid, peak_eq_last_mid - eq_last)
            min_eq_last_mid = min(min_eq_last_mid, eq_last)
            eq_cost = mark_now['cost']
            peak_eq_cost = max(peak_eq_cost, eq_cost)
            maxdd_cost = max(maxdd_cost, peak_eq_cost - eq_cost)
            min_eq_cost = min(min_eq_cost, eq_cost)
            if mark_now['total_cost'] > 1e-12:
                coverage_min = min(coverage_min, mark_now['coverage'])
                coverage_sum += mark_now['coverage']
                coverage_n += 1
            stale_cost_max = max(stale_cost_max, mark_now['stale_cost'])
            nobook_cost_max = max(nobook_cost_max, mark_now['nobook_cost'])
        settled = load_settled_cache(settled_path)
        settled = settled_at_cutoff(
            settled, resolution_times, settle_cutoff,
            ends=ends, settle_grace=settle_grace)
        # Mark at the cutoff, not at the fill window end.  For a 48h/72h
        # settlement-grace run these are different instants, and using the
        # window-end book silently reported the wrong mark P&L.
        mark_books = latest_books_at(books, mark_cutoff)
        marks = {}
        stale_marks = {}
        for c, b in mark_books.items():
            if not all(k in b for k in ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')):
                continue
            pair = ((float(b['yes_bid']) + float(b['yes_ask'])) / 2.0,
                    (float(b['no_bid']) + float(b['no_ask'])) / 2.0)
            age = mark_cutoff - float(b.get('ts') or 0)
            if age <= mark_max_age + 1e-9:
                marks[c] = pair
            else:
                stale_marks[c] = pair
        acc = account_residuals(st['positions'], ends, settled, marks,
                                settle_cutoff, event_of=event_of,
                                stale_marks=stale_marks,
                                settle_grace=settle_grace)
        # Final-cutoff settlements occur after the cycle loop, so account for
        # their cash and realized P&L here.  Without this, `cash` omitted every
        # residual payout (48h/72h runs were short by the full final payout),
        # even though the headline `total` was already correct via `settle_pnl`.
        st['cash'] += acc.get('settle_payout', 0.0)
        st['realized'] += acc.get('settle_pnl', 0.0)
        settle_pnl = intra_settle_pnl + acc['settle_pnl']
        mark_pnl = acc['mark_pnl']
        settled_cost = intra_settled_cost + acc['settled_cost']
        mark_cost = acc['mark_cost']
        stale_mark_pnl = acc['stale_mark_pnl']
        stale_mark_cost = acc['stale_mark_cost']
        unknown_cost = acc['unknown_cost']
        residual_sh = acc['residual_sh']
        residual_cost = acc['residual_cost']
        resid_yes_sh = acc['resid_yes_sh']
        resid_no_sh = acc['resid_no_sh']
        resid_yes_cost = acc['resid_yes_cost']
        resid_no_cost = acc['resid_no_cost']
        mark_yes_pnl = acc['mark_yes_pnl']
        mark_no_pnl = acc['mark_no_pnl']
        settle_yes_pnl = intra_settle_yes_pnl + acc['settle_yes_pnl']
        settle_no_pnl = intra_settle_no_pnl + acc['settle_no_pnl']
        unresolved_cost = acc['unresolved_cost']
        mark_ages = []
        stale_mark_ages = []
        for c, p in st['positions'].items():
            if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
                continue
            s = settled.get(c)
            end = ends.get(c)
            if (s is not None and end is not None
                    and end + float(settle_grace) <= settle_cutoff + 1e-9):
                continue
            if c in marks and c in mark_books:
                mark_ages.append(mark_cutoff - float(mark_books[c].get('ts') or 0))
            elif c in stale_marks and c in mark_books:
                stale_mark_ages.append(mark_cutoff - float(mark_books[c].get('ts') or 0))
        both = sum(1 for p in st['positions'].values()
                   if p['yes'] > 1e-9 and p['no'] > 1e-9)
        gate_cov = gate_settlement_coverage(
            st['positions'], ends, settled, mark_cutoff,
            grace=settle_grace)
        # Positions settled inside the window are no longer in st['positions'];
        # include their cost in the coverage numerator.  Otherwise a fully
        # settled book would misleadingly show 0% because only the unresolved
        # tail remains.
        settled_total = intra_settled_cost + gate_cov['settled_cost']
        coverage_denom = settled_total + gate_cov['due_open_cost']
        coverage = (settled_total / coverage_denom
                    if coverage_denom > 1e-12 else 1.0)
        coverage_by_lag = coverage_lag_sensitivity(
            st['positions'], ends, mark_cutoff,
            extra_settled=intra_settled_by_cond)
    finally:
        shadow.time.time = real_time
        shadow.CFG.clear(); shadow.CFG.update(saved_cfg)
    # ``settle_pnl`` and the position cost basis are already net of taker fees;
    # buy_cost is the all-in cash outlay.  Do not subtract fees twice here.
    realized_total = sum(merge_pnl) + settle_pnl
    eq_mkt_end = realized_total + mark_pnl
    total_with_stale_marks = realized_total + mark_pnl + stale_mark_pnl
    residual_positions = {}
    for c, p in st['positions'].items():
        s = _settled_winner(settled, c)
        end = ends.get(c)
        if (definite_winner(s) and end is not None
                and end + float(settle_grace) <= settle_cutoff + 1e-9):
            continue
        residual_positions[c] = p
    final_marks = marked_equity_metrics(
        dict(cash=st['cash'], positions=residual_positions),
        {}, mark_books, initial_cash)
    eq_mkt_end_last_mid = final_marks['last_mid']
    eq_mkt_end_cost = final_marks['cost']
    residual_fresh_cost = 0.0
    residual_open_cost = 0.0
    for c, p in residual_positions.items():
        if p['yes'] <= 1e-9 and p['no'] <= 1e-9:
            continue
        pos_cost = p['yes_cost'] + p['no_cost']
        residual_open_cost += pos_cost
        if c in marks:
            residual_fresh_cost += pos_cost
    peak_eq_mkt = max(peak_eq_mkt, eq_mkt_end)
    maxdd_mkt = max(maxdd_mkt, peak_eq_mkt - eq_mkt_end)
    min_eq_mkt = min(min_eq_mkt, eq_mkt_end)
    peak_eq_last_mid = max(peak_eq_last_mid, eq_mkt_end_last_mid)
    maxdd_last_mid = max(maxdd_last_mid, peak_eq_last_mid - eq_mkt_end_last_mid)
    min_eq_last_mid = min(min_eq_last_mid, eq_mkt_end_last_mid)
    peak_eq_cost = max(peak_eq_cost, eq_mkt_end_cost)
    maxdd_cost = max(maxdd_cost, peak_eq_cost - eq_mkt_end_cost)
    min_eq_cost = min(min_eq_cost, eq_mkt_end_cost)
    coverage_end = (residual_fresh_cost / residual_open_cost
                    if residual_open_cost > 1e-12 else 1.0)
    coverage_avg = (coverage_sum / coverage_n if coverage_n else 1.0)
    nonempty_books = [b for b in books if not b.get('empty')]
    server_book_ok = sum(
        1 for b in nonempty_books
        if b.get('yes_book_ts_ms') is not None
        and b.get('no_book_ts_ms') is not None
        and b.get('yes_book_hash') and b.get('no_book_hash')
        and b.get('depth_available') is True
        and b.get('yes_depth_synthetic') is False
        and b.get('no_depth_synthetic') is False
        and b.get('depth_causal_complete') is True)
    server_book_coverage = (server_book_ok / len(nonempty_books)
                            if nonempty_books else 0.0)
    depth_book_ok = sum(1 for b in nonempty_books
                        if b.get('depth_available') is True)
    depth_book_coverage = (depth_book_ok / len(nonempty_books)
                           if nonempty_books else 0.0)
    fill_quote_ages = []
    fills_missing_quote_age = 0
    fills_stale_quote = 0
    fill_depth_sources = collections.Counter()
    fill_depth_fallback_reasons = collections.Counter()
    fill_depth_ok = 0
    fills_missing_depth_provenance = 0
    maker_fills_without_full_depth = 0
    completion_fills_without_full_depth = 0
    for fill in fill_log:
        raw_age = fill.get('quote_age')
        try:
            age = float(raw_age)
        except (TypeError, ValueError, OverflowError):
            fills_missing_quote_age += 1
            age = None
        if age is None:
            pass
        elif not math.isfinite(age):
            fills_missing_quote_age += 1
        elif age < 0 or age > book_age + 1e-9:
            fills_stale_quote += 1
        else:
            fill_quote_ages.append(age)

        source = fill.get('depth_source')
        if not isinstance(source, str) or not source:
            source = 'missing_depth_provenance'
            fills_missing_depth_provenance += 1
        fill_depth_sources[source] += 1
        reason = fill.get('depth_fallback_reason')
        if reason:
            fill_depth_fallback_reasons[str(reason)] += 1
        is_full = (fill.get('depth_available') is True
                   and source == DEPTH_FULL_L2)
        if is_full:
            fill_depth_ok += 1
        elif fill.get('cause') == 'maker':
            maker_fills_without_full_depth += 1
        elif fill.get('cause') == 'completion':
            completion_fills_without_full_depth += 1
    fills_without_full_depth = fill_n - fill_depth_ok
    fill_depth_coverage = (fill_depth_ok / fill_n if fill_n else 1.0)
    merge_cost = st.get('merged_cost', 0.0)
    closed_cost = merge_cost + settled_cost
    event_count = len(refresh_event_peak())
    event_pnl = dict(st.get('_event_realized') or {})
    for ev, pnl in (acc.get('settle_event') or {}).items():
        event_pnl[ev] = event_pnl.get(ev, 0.0) + pnl
    return dict(fills=fill_n, quotes=quotes_n, buy_cost=buy_cost, buy_sh=buy_sh,
                quoted_conditions=sorted(quoted_conditions),
                no_usd=side_usd['no'], yes_usd=side_usd['yes'],
                merged=st['merged_sets'], merge_pnl=sum(merge_pnl),
                settle_pnl=settle_pnl, mark_pnl=mark_pnl,
                total=realized_total + mark_pnl,
                total_with_stale_marks=total_with_stale_marks,
                realized_total=realized_total, merge_cost=merge_cost,
                closed_cost=closed_cost,
                eq_mkt_end=eq_mkt_end, maxdd_mkt=maxdd_mkt,
                maxdd_mkt_frac=(maxdd_mkt / exposure if exposure else 0.0),
                min_eq_mkt=min_eq_mkt,
                eq_mkt_end_last_mid=eq_mkt_end_last_mid,
                maxdd_mkt_last_mid=maxdd_last_mid,
                maxdd_mkt_last_mid_frac=(maxdd_last_mid / exposure
                                         if exposure else 0.0),
                min_eq_mkt_last_mid=min_eq_last_mid,
                eq_mkt_end_cost=eq_mkt_end_cost,
                maxdd_mkt_cost=maxdd_cost,
                maxdd_mkt_cost_frac=(maxdd_cost / exposure if exposure else 0.0),
                min_eq_mkt_cost=min_eq_cost,
                fresh_book_coverage_min=coverage_min,
                fresh_book_coverage_avg=coverage_avg,
                fresh_book_coverage_end=coverage_end,
                stale_book_cost_max=stale_cost_max,
                nobook_book_cost_max=nobook_cost_max,
                server_book_coverage=server_book_coverage,
                depth_book_coverage=depth_book_coverage,
                server_book_count=len(nonempty_books),
                server_book_ok=server_book_ok,
                depth_book_ok=depth_book_ok,
                fills_missing_quote_age=fills_missing_quote_age,
                fills_stale_quote=fills_stale_quote,
                fill_quote_age_max=(max(fill_quote_ages)
                                    if fill_quote_ages else None),
                fills_without_full_depth=fills_without_full_depth,
                fills_missing_depth_provenance=fills_missing_depth_provenance,
                maker_fills_without_full_depth=maker_fills_without_full_depth,
                completion_fills_without_full_depth=(
                    completion_fills_without_full_depth),
                fill_depth_coverage=fill_depth_coverage,
                fill_depth_sources=dict(sorted(fill_depth_sources.items())),
                fill_depth_fallback_reasons=dict(
                    sorted(fill_depth_fallback_reasons.items())),
                fill_quote_age_median=(statistics.median(fill_quote_ages)
                                       if fill_quote_ages else None),
                fee_paid=fee_paid,
                fee_by_cause=dict(sorted(fee_by_cause.items())),
                fee_by_cond=dict(sorted(fee_by_cond.items())),
                fills_missing_fee_schedule=fills_missing_fee_schedule,
                fee_schedule_fill_sources=dict(
                    sorted(fee_schedule_fill_sources.items())),
                settlement_coverage=coverage,
                mark_cutoff=int(mark_cutoff),
                mark_max_age=mark_max_age,
                mark_age_med=(statistics.median(mark_ages) if mark_ages else None),
                mark_age_max=(max(mark_ages) if mark_ages else None),
                stale_mark_age_med=(statistics.median(stale_mark_ages)
                                    if stale_mark_ages else None),
                stale_mark_age_max=(max(stale_mark_ages)
                                    if stale_mark_ages else None),
                coverage_by_lag_h=coverage_by_lag,
                due_open_cost=gate_cov['due_open_cost'],
                future_open_cost=gate_cov['future_open_cost'],
                realized_roi=(realized_total / closed_cost if closed_cost else 0.0),
                unresolved_cost=unresolved_cost,
                cash=st['cash'], min_cash=min_cash,
                pc_med=statistics.median(pc_list) if pc_list else 0.0,
                pc_bins=dict(pc_bins),
                residual_sh=residual_sh, residual_cost=residual_cost,
                resid_yes_sh=resid_yes_sh, resid_no_sh=resid_no_sh,
                resid_yes_cost=resid_yes_cost, resid_no_cost=resid_no_cost,
                settled_cost=settled_cost, mark_cost=mark_cost,
                stale_mark_pnl=stale_mark_pnl,
                stale_mark_cost=stale_mark_cost,
                intra_settled_cost=intra_settled_cost,
                intra_settle_pnl=intra_settle_pnl,
                intra_settle_events=len(settle_log),
                settle_log=settle_log,
                mark_conditions=acc['mark_conditions'],
                stale_mark_conditions=acc['stale_mark_conditions'],
                unknown_conditions=acc['unknown_conditions'],
                unknown_cost=unknown_cost,
                mark_yes_pnl=mark_yes_pnl, mark_no_pnl=mark_no_pnl,
                settle_yes_pnl=settle_yes_pnl, settle_no_pnl=settle_no_pnl,
                max_inv=max_inv_cost, both=both, positions=len(st['positions']),
                max_event_inv=max_event_inv,
                event_count=event_count, event_pnl=event_pnl,
                fill_log=fill_log, settled=settled)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', default='2026-10-19T12:00:00Z')
    ap.add_argument('--end', default='2026-10-20T12:00:00Z')
    ap.add_argument('--size', type=float, default=5.0)
    ap.add_argument('--exposure', type=float, default=8000.0)
    ap.add_argument('--gate', action='store_true')
    ap.add_argument('--fav-frac', type=float, default=0.0)
    ap.add_argument('--pair-at-cap', action='store_true')
    ap.add_argument('--pair-complete-min-edge', type=float, default=None,
                    help='minimum locked edge for completing an existing leg; '
                         'defaults to --min-edge')
    ap.add_argument('--pair-min-hold-hours', type=float, default=None,
                    help='minimum age of a held leg before completing the '
                         'opposite side (default: no delay)')
    ap.add_argument('--allow-single-leg', action='store_true',
                    help='quote one leg even when the two touch quotes do not '
                         'lock min_edge and the other leg is blocked')
    ap.add_argument('--pair-completion-only', action='store_true',
                    help='research: when completing a held leg, suppress a '
                         'fresh quote on the original side')
    ap.add_argument('--no-pair-completion', action='store_true',
                    help='research: leave a filled leg naked instead of quoting '
                         'the opposite leg')
    ap.add_argument('--pair-cap', type=float, default=0.99,
                    help='maximum combined pair cost accepted at fill time '
                         '(default 0.99)')
    ap.add_argument('--min-edge', type=float, default=0.01,
                    help='minimum locked pair edge used by quote and fill '
                         'checks (default 0.01 = pair cost <= 0.99)')
    ap.add_argument('--min-vol24', type=float, default=0.0,
                    help='minimum reported 24h volume for a quoted bucket '
                         '(0 disables the live default filter)')
    ap.add_argument('--min-leg', type=float)
    ap.add_argument('--max-leg', type=float)
    ap.add_argument('--max-yes-mid', type=float, default=0.97)
    ap.add_argument('--min-yes-mid', type=float,
                    help='hard YES-mid floor; 1.0 disables YES initiation (NO-only)')
    ap.add_argument('--fav-size', type=float)
    ap.add_argument('--fav-size-min', type=float, default=None,
                    help='price floor for --fav-size (default 0.85; shadow arms '
                         'use 0.75/0.80, so pass the same value for an exact replay)')
    ap.add_argument('--premium-size', type=float, default=None,
                    help='cap quote size at/above --premium-size-min; used to '
                         'down-size NO 0.90-0.95 after sizing up the 0.80-0.90 band')
    ap.add_argument('--premium-size-min', type=float, default=0.90,
                    help='price floor for --premium-size (default 0.90)')
    ap.add_argument('--premium-max-hours', type=float, default=None,
                    help='only initiate the premium band inside this many hours '
                         'to close; lower-band quotes are unaffected')
    ap.add_argument('--max-no-spread', type=float)
    ap.add_argument('--max-touch-depth', type=float, default=None,
                    help='skip a join quote when the recorded touch depth ahead '
                         'exceeds this share count (research filter)')
    ap.add_argument('--stable-3h', type=float)
    ap.add_argument('--stable-hours', type=float, default=3.0,
                    help='lookback hours for --stable-3h (default 3; research)')
    ap.add_argument('--late-size', type=float, default=None,
                    help='near-expiry size boost (research)')
    ap.add_argument('--late-hours', type=float, default=12.0,
                    help='lookback for --late-size (default 12h)')
    ap.add_argument('--mid-size', type=float, default=None,
                    help='research: quote at least this size inside the '
                         'mid-hours window (default off)')
    ap.add_argument('--mid-hours-lo', type=float, default=9.0,
                    help='mid-horizon lower bound in hours to expiry (default 9)')
    ap.add_argument('--mid-hours-hi', type=float, default=12.0,
                    help='mid-horizon upper bound in hours to expiry (default 12)')
    ap.add_argument('--complete-naked', action='store_true',
                    help='take the opposite ask to complete a pair when it still '
                         'locks min_edge (target-style taker completion)')
    ap.add_argument('--complete-max-cost', type=float, default=0.99,
                    help='maximum combined pair cost accepted by --complete-naked; '
                         'values just above 1.00 allow a small controlled loss')
    ap.add_argument('--nontoxic', action='store_true',
                    help='skip buckets with adverse 1h/3h NO drift (same rule as shadow)')
    ap.add_argument('--exclude-threshold', action='store_true',
                    help='skip or-higher/or-below temperature buckets; exact and '
                         'between-range buckets remain eligible')
    ap.add_argument('--ladder', type=int, default=0,
                    help='number of extra deeper price levels per quote (each '
                         'level keeps the same share size; 0=off)')
    ap.add_argument('--ladder-budget', action='store_true',
                    help='cap total resting notional across base and ladder '
                         'levels, matching live.intents_from')
    ap.add_argument('--hybrid', action='store_true',
                    help='split the top two levels half join / half improve1; '
                         'keep total ladder notional with one extra deep rung')
    ap.add_argument('--tier-base-size', type=float, default=None,
                    help='research: size of the touch rung when using a size-tiered ladder')
    ap.add_argument('--tier-extra-size', type=float, default=None,
                    help='research: size of deeper ladder rungs when using a size-tiered ladder')
    ap.add_argument('--max-event-exposure', type=float, default=None,
                    help='cap inventory cost per city-date event (e.g. 750); '
                         'protects against correlated bucket losses')
    ap.add_argument('--max-condition-exposure', type=float, default=None,
                    help='cap inventory cost per condition (e.g. 200); protects '
                         'against repeated fills on one bucket')
    ap.add_argument('--max-quotes', type=int, default=250,
                    help='maximum distinct conditions quoted per replay cycle '
                         '(default 250, matching the live shadow arms)')
    ap.add_argument('--hedge-yes', action='store_true',
                    help='when holding NO, rest a passive YES bid at the highest '
                         'price that still locks min_edge')
    ap.add_argument('--hedge-yes-max-no', type=float, default=None,
                    help='only hedge a held NO when its average entry price is '
                         'at or below this level')
    ap.add_argument('--queue', action='store_true',
                    help='FIFO model: a print must first consume the touch depth '
                         'recorded at quote time before it can fill us')
    ap.add_argument('--queue-mult', type=float, default=1.0,
                    help='stress multiplier for FIFO depth at/below the touch '
                         '(default 1; e.g. 2 assumes twice the recorded depth)')
    ap.add_argument('--sticky', action='store_true',
                    help='keep an unchanged price-level order across cycles so its '
                         'FIFO queue position is not reset every 30s')
    ap.add_argument('--improve', type=int,
                    help='quote this many ticks relative to the touch; negative '
                         'tests a deeper resting bid (default: replay 1 and 0)')
    ap.add_argument('--settle-cutoff', default=None,
                    help='ISO UTC; hold inventory to settlement through this cutoff '
                         '(default: only settle markets ending inside the window)')
    ap.add_argument('--resolution-times', default=None,
                    help='JSON condition -> real resolution epoch. When set, a '
                         'winner is used only if its resolution time is <= '
                         '--settle-cutoff (prevents settlement lookahead).')
    ap.add_argument('--allow-noncausal-settlement', action='store_true',
                    help='legacy diagnostics only: allow a future settle cutoff '
                         'without resolution timestamps')
    ap.add_argument('--max-end', default=None,
                    help='ISO UTC; only quote markets whose endDate is at or before '
                         'this instant (research filter for fully settled windows)')
    ap.add_argument('--min-hours-to-end', type=float, default=None)
    ap.add_argument('--max-hours-to-end', type=float, default=None)
    ap.add_argument('--exclude-cities', default=None,
                    help='comma-separated city slugs; skip their buckets')
    ap.add_argument('--family', default='highest',
                    choices=('highest', 'lowest', 'temperature', 'precip', 'snow',
                             'weather', 'all'),
                    help='market family to replay (default: highest temperature)')
    ap.add_argument('--allow-file', default=None,
                    help='JSON list of condition ids; restrict quotes/prints to '
                         'this universe (research filter)')
    ap.add_argument('--fill-size-report', action='store_true',
                    help='report NO-only settlement edge by individual fill size')
    ap.add_argument('--fill-log-out', default=None,
                    help='optional JSON file with the per-fill log and summary')
    ap.add_argument('--cycle', type=int, default=30,
                    help='quote refresh interval in seconds (default 30)')
    ap.add_argument('--book-age', type=float, default=900,
                    help='maximum age in seconds for a book to remain quotable '
                         '(default 900; use 120 for fresh-book stress)')
    ap.add_argument('--mark-max-age', type=float, default=None,
                    help='maximum book age for a fresh final mark; older books '
                         'are reported as stale and excluded from total '
                         '(default: --book-age)')
    ap.add_argument('--books-file', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books-file', default=None,
                    help='tombstone sidecar; defaults next to --books-file')
    ap.add_argument('--gt-file', default='data/tape/gt.jsonl')
    ap.add_argument('--trades-file', default='data/tape/trades.jsonl')
    ap.add_argument('--pyes-file', default='data/weather/pyes_ledger.jsonl')
    ap.add_argument('--settled-file', default='data/settled_cache.json')
    ap.add_argument('--universe-file', default='data/tape/universe.json')
    ap.add_argument('--universe-hist-file',
                    default='data/tape/universe_hist.jsonl')
    ap.add_argument('--universe-old-file', default='data/tape/universe_old.json')
    ap.add_argument('--sweep-dedup', '--print-dedup-ts-cond',
                    dest='print_dedup_ts_cond', action='store_true',
                    help='group raw tape rows into one sweep per '
                         '(wallet, asset, side, second); this is the canonical '
                         'paper/live model. Without it every raw row is an '
                         'optimistic per-print upper bound.')
    a = ap.parse_args()
    start, end = epoch(a.start), epoch(a.end)
    settle_cutoff = epoch(a.settle_cutoff) if a.settle_cutoff else end
    resolution_times = (load_resolution_times(a.resolution_times)
                        if a.resolution_times else None)
    lookahead = settlement_lookahead_error(
        end, settle_cutoff, resolution_times, a.allow_noncausal_settlement)
    if lookahead:
        raise SystemExit('REFUSED: ' + lookahead)
    if resolution_times is None:
        print('WARNING: no --resolution-times; a winner is assumed known once '
              'endDate + --settle-grace <= --settle-cutoff. This is a coarse '
              'causal fallback, not an exact closedTime.', file=sys.stderr)
    max_end = epoch(a.max_end) if a.max_end else None
    tok, vol, tick, ends, keep = load_meta(a.family, a.universe_hist_file)
    vol_hist = load_vol_history(a.universe_hist_file)
    tick_hist = load_tick_history(a.universe_hist_file)
    fee_hist = load_fee_schedule_history(a.universe_hist_file)
    if a.allow_file:
        allow = load_allow_conditions(a.allow_file)
        keep &= allow
        print(f'allow-file: {len(allow):,} conditions, matched universe '
              f'{len(keep):,}')
    books = load_books(start, end, keep, mark_cutoff=settle_cutoff,
                       path=a.books_file, empty_path=a.empty_books_file)
    amap = fm.asset_map(paths=(a.universe_file, a.universe_hist_file,
                               a.universe_old_file))
    prints = load_prints(start, end, keep, amap,
                         paths=(a.gt_file, a.trades_file))
    pyes = load_pyes(start, end, keep, path=a.pyes_file) if a.gate else None
    print(f'window {a.start} .. {a.end}: {len(books):,} books, {len(prints):,} prints, '
          f'{len(keep):,} {a.family} conds')
    if not books or not prints:
        print('no tape coverage for this window (books/prints are only available '
              'for the recent recorder period); nothing replayed')
        return
    sfx = f'_f{a.fav_frac:g}' if a.fav_frac else ''
    if a.min_yes_mid is not None:
        imp = 1 if a.improve is None else a.improve
        configs = ((f'h8s5_ym{a.min_yes_mid:g}_i{imp}{sfx}', a.min_yes_mid, imp),)
    elif a.improve is None:
        configs = ((f'h8s5_i1{sfx}', 0.0, 1), (f'h8s5_i0{sfx}', 0.0, 0),
                   (f'h8s5y10_i1{sfx}', 0.10, 1), (f'h8s5y10_i0{sfx}', 0.10, 0))
    else:
        configs = ((f'h8s5_i{a.improve}{sfx}', 0.0, a.improve),
                   (f'h8s5y10_i{a.improve}{sfx}', 0.10, a.improve))
    for name, floor, improve in configs:
        s = simulate(tok, vol, tick, ends, prints, books, amap, start, end, floor,
                     size=a.size, exposure=a.exposure, improve=improve,
                     pyes=pyes, gate=a.gate, fav_frac=a.fav_frac,
                     pair_at_cap=a.pair_at_cap, pair_cap=a.pair_cap,
                     min_edge=a.min_edge, min_leg=a.min_leg,
                     pair_complete_min_edge=a.pair_complete_min_edge,
                     pair_complete_min_hold_hours=a.pair_min_hold_hours,
                     allow_single_leg_init=a.allow_single_leg,
                     pair_completion_only=a.pair_completion_only,
                     max_leg=a.max_leg, max_yes_mid=a.max_yes_mid,
                     fav_size=a.fav_size, fav_size_min=a.fav_size_min,
                     premium_size=a.premium_size,
                     premium_size_min=a.premium_size_min,
                     premium_max_hours=a.premium_max_hours,
                     max_no_spread=a.max_no_spread,
                     stable_3h=a.stable_3h, complete_naked=a.complete_naked,
                     stable_hours=a.stable_hours,
                     nontoxic=a.nontoxic,
                     exclude_threshold=a.exclude_threshold, ladder=a.ladder,
                     ladder_budget=a.ladder_budget,
                     hybrid=a.hybrid,
                     tier_base=a.tier_base_size,
                     tier_extra=a.tier_extra_size,
                     max_event=a.max_event_exposure,
                     max_condition=a.max_condition_exposure,
                     max_quotes=a.max_quotes,
                     hedge_yes=a.hedge_yes,
                     hedge_yes_max_no=a.hedge_yes_max_no,
                     no_pair_completion=a.no_pair_completion,
                     late_size=a.late_size, late_hours=a.late_hours,
                     mid_size=a.mid_size, mid_hours_lo=a.mid_hours_lo,
                     mid_hours_hi=a.mid_hours_hi,
                     min_vol24=a.min_vol24,
                     max_touch_depth=a.max_touch_depth,
                     complete_max_cost=a.complete_max_cost, queue=a.queue,
                     queue_mult=a.queue_mult,
                     sticky=a.sticky, settle_cutoff=settle_cutoff,
                     resolution_times=resolution_times,
                     max_end=max_end,
                     min_hours_to_end=a.min_hours_to_end,
                     max_hours_to_end=a.max_hours_to_end,
                     exclude_cities=({c.strip() for c in a.exclude_cities.split(',')
                                      if c.strip()} if a.exclude_cities else None),
                     cycle=max(1, a.cycle), book_age=a.book_age,
                     mark_max_age=a.mark_max_age,
                     print_dedup=a.print_dedup_ts_cond,
                     settled_path=a.settled_file, vol_hist=vol_hist,
                     tick_hist=tick_hist, fee_hist=fee_hist)
        buy = s['buy_cost']
        print(f'\n{name}: fills={s["fills"]:,} buy=${buy:,.0f} sh={s["buy_sh"]:,.0f} '
              f'NO$={s["no_usd"]/buy if buy else 0:.1%} merged={s["merged"]:,.0f} '
              f'merge/buy={s["merged"]/s["buy_sh"] if s["buy_sh"] else 0:.1%} '
              f'pc={s["pc_med"]:.4f}')
        print(f'  REALIZED merge=${s["merge_pnl"]:,.0f} settle=${s["settle_pnl"]:,.0f} '
              f'total=${s["realized_total"]:,.0f} roi={s["realized_roi"]*100:+.2f}% '
              f'closed=${s["closed_cost"]:,.0f} '
              f'closed_cov={s["closed_cost"]/buy if buy else 0:.1%} '
              f'unresolved=${s["unresolved_cost"]:,.0f}')
        print(f'  mark=${s["mark_pnl"]:,.0f} mark_total=${s["total"]:,.0f} '
              f'mark_per_buy={s["mark_pnl"]/buy*100 if buy else 0:+.2f}% '
              f'resid={s["residual_sh"]:,.0f}sh/${s["residual_cost"]:,.0f} '
              f'maxinv=${s["max_inv"]:,.0f} maxevent=${s["max_event_inv"]:,.0f} '
              f'events={s["event_count"]} cash=${s["cash"]:,.0f} '
              f'mincash=${s["min_cash"]:,.0f} pos={s["positions"]}')
        ev = s.get('event_pnl') or {}
        if ev:
            vals = sorted(ev.values(), reverse=True)
            ev_total = sum(vals)
            topn = max(1, (len(vals) + 99) // 100)
            print(f'  event_net=${ev_total:,.0f} top1%={sum(vals[:topn]):,.0f} '
                  f'max=${vals[0]:,.0f} min=${vals[-1]:,.0f} '
                  f'neg={sum(x < 0 for x in vals)}/{len(vals)}')
        print(f'  residual YES={s["resid_yes_sh"]:,.0f}sh/${s["resid_yes_cost"]:,.0f} '
              f'NO={s["resid_no_sh"]:,.0f}sh/${s["resid_no_cost"]:,.0f}; '
              f'coverage={s["settlement_coverage"]:.1%} '
              f'mark YES=${s["mark_yes_pnl"]:,.0f} NO=${s["mark_no_pnl"]:,.0f}; '
              f'settle YES=${s["settle_yes_pnl"]:,.0f} NO=${s["settle_no_pnl"]:,.0f}')
        if a.fill_size_report:
            fill_size_report(s['fill_log'], s['settled'], ends, settle_cutoff)
        if a.fill_log_out:
            # Keep the effective execution config in the payload.  The
            # independent audit replays fills with the same cycle/book-age
            # and cap semantics; without this block a fill log can only be
            # checked against the summary, not against the execution model.
            config = dict(
                cycle=max(1, a.cycle),
                book_age=a.book_age,
                exposure=a.exposure,
                max_event=a.max_event_exposure,
                max_quotes=a.max_quotes,
                settle_cutoff=a.settle_cutoff,
                settle_grace=3600,
                pair_cap=a.pair_cap,
                min_edge=a.min_edge,
            )
            json.dump(dict(name=name, start=a.start, end=a.end,
                           config=config,
                           summary={k: v for k, v in s.items()
                                    if k not in ('fill_log', 'settled')},
                           fills=s['fill_log'], settled=s['settled']),
                      open(a.fill_log_out, 'w'), indent=1, default=list)
            print('  wrote', a.fill_log_out)
        print('  pc bins: ' + ' '.join(
            f'{b}:n={v[0]},sh={v[1]:.0f},lock=${v[2]:.0f}'
            for b, v in sorted(s['pc_bins'].items())))


if __name__ == '__main__':
    main()
