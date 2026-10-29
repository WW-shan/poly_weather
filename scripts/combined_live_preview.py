#!/usr/bin/env python3
"""Shared quote planner and read-only preview for the combined live desk.

The live executor and this preview must not re-implement the paper strategy.
Both call ``combined_shadow.quote_combined`` with the same frozen profile
configuration, then apply the live-only execution checks:

  * tick snap and exchange minimum size;
  * de-duplicate equal (token, price) rows produced by both sleeves;
  * shared notional budget (including existing inventory cost);
  * shared city-date event cap before an order is allowed to rest.

No order is signed, placed, or cancelled here.  Real-money execution lives in
``live_combined.py``; this module only builds and audits intents.
"""
import argparse
import collections
import json
import math
import os
import sys
import time


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import combined_shadow as cs
import live
import pmlib
import shadow


# Canonical command for:
# shadow_combined_qbase5_tail5_low_m3_s150_lowfirst_8095
TAIL5 = dict(
    q_base_size=5, q_fav_size=200, q_fav_size_min=0.88,
    q_premium_size=67, q_premium_size_min=0.90,
    q_tail_size=5, q_tail_size_min=0.92,
    q_min_leg=0.85, q_max_leg=0.95,
    q_min_hours=3, q_max_hours=12,
    q_improve=0,
    low_size=150, low_min_edge=0.03,
    low_min_leg=0.80, low_max_leg=0.85, low_improve=0,
    low_min_hours=24, low_max_hours=48,
    sleeve_priority='low-q',
    exposure=7500, max_event=500, max_quotes=300, book_keep=300,
)

# q200 capacity at 0.80-0.90, premium 67 at 0.90-0.92, and the minimum
# executable 5-share tail at 0.92-0.95.  Mirrors the paper arm
# shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095.
B = dict(
    TAIL5,
    profile='b',
    queue_mult=2.0,
    q_base_size=200, q_fav_size=200, q_fav_size_min=0.80,
    q_premium_size=67, q_premium_size_min=0.90,
    q_tail_size=5, q_tail_size_min=0.92,
    q_min_leg=0.80, q_max_leg=0.95,
    q_min_hours=3, q_max_hours=12,
    q_improve=0,
    low_size=150, low_min_edge=0.03,
    low_min_leg=0.80, low_max_leg=0.85, low_improve=0,
    low_min_hours=24, low_max_hours=48,
    sleeve_priority='low-q',
)

# Independent low-size 200 A/B.  It differs from B only in low_size; keeping
# it as a profile makes the read-only preview and paper/live parity checker
# use the exact paper state instead of silently comparing against s150.
B200 = dict(B, profile='b200', low_size=200)

# Exploratory low-size dose response.  s250 is the risk-adjusted candidate;
# s300 is the upper-dose absolute-P&L candidate.  Neither is a live profile
# until its independent forward gate passes.
B250 = dict(B, profile='b250', low_size=250)
B300 = dict(B, profile='b300', low_size=300)

# Forward candidate from the 2026-10-27 merge/edge study.  It keeps the
# s250 baseline unchanged and only lifts a held-leg completion bid to the
# highest post-only price that still locks the requested edge.  This is a
# separate profile so its paper state and forward gate cannot be confused
# with the s250 baseline.
B250_ATCAP3C = dict(B250, profile='b250_atcap3c',
                    low_pair_at_cap=True, low_pair_min_edge=0.03)

# Risk-first sleeve-isolation candidate.  This is the exact configuration of
# data/shadow_combined_lowonly_m3_s250_atcap3c_8095: q's base/favourite size is
# zero and its allowed time window is empty, so only the low sleeve can quote.
# q premium/tail fields intentionally keep their engine defaults; the nested
# v2 fingerprint remains authoritative and must match the running paper arm.
LOWONLY_S250_ATCAP3C = dict(
    B250_ATCAP3C, profile='lowonly_s250_atcap3c', exposure=5000,
    q_base_size=0, q_fav_size=0, q_min_hours=0, q_max_hours=0,
    q_tail_size=None, q_tail_size_min=None)

# Small-capital smoke profile used by the audited 1K at-cap replays.  This is
# not a proportional copy of the 5K arm: the archived 1K evidence uses q
# 25/10/5, low 20, event cap $67 and 75 quote conditions.
CAP1000_ATCAP3C = dict(
    TAIL5, profile='cap1000_atcap3c', exposure=1000,
    max_event=67, max_quotes=75,
    q_base_size=25, q_fav_size=25, q_fav_size_min=0.80,
    q_premium_size=10, q_premium_size_min=0.90,
    q_tail_size=5, q_tail_size_min=0.92,
    q_min_leg=0.80, q_max_leg=0.95,
    q_min_hours=3, q_max_hours=12, q_improve=0,
    low_size=20, low_min_edge=0.03,
    low_min_leg=0.80, low_max_leg=0.85,
    low_min_hours=24, low_max_hours=48, low_improve=0,
    low_pair_at_cap=True, low_pair_min_edge=0.03,
    sleeve_priority='low-q', queue_mult=2.0, book_keep=300)

PROFILES = {'tail5': TAIL5, 'b': B, 'b200': B200, 'b250': B250, 'b300': B300,
            'b250_atcap3c': B250_ATCAP3C,
            'lowonly_s250_atcap3c': LOWONLY_S250_ATCAP3C,
            'cap1000_atcap3c': CAP1000_ATCAP3C}

SIZE_DECIMALS = 2       # v2 order size is floored to 0.01 shares


# Capture the untouched engine defaults once.  configure_tail5() is then
# idempotent and cannot inherit a previous preview's overrides.
_DEFAULT_Q = dict(cs.Q_CFG)
_DEFAULT_LOW = dict(cs.LOW_CFG)
_DEFAULT_YES = dict(cs.YES_CFG)
_DEFAULT_COMBINED = dict(cs.COMBINED_CFG)


CFG_SPECS = (
    ('--q-base-size', 'q_base_size', float,
     'q sleeve size below q-fav-size-min (default 5)'),
    ('--q-fav-size', 'q_fav_size', float,
     'q sleeve favourite size at/above q-fav-size-min (default 200)'),
    ('--q-fav-size-min', 'q_fav_size_min', float,
     'q favourite price floor (default 0.88)'),
    ('--q-premium-size', 'q_premium_size', float,
     'q premium size at/above q-premium-size-min (default 67)'),
    ('--q-premium-size-min', 'q_premium_size_min', float,
     'q premium price floor (default 0.90)'),
    ('--q-tail-size', 'q_tail_size', float,
     'q micro-tail size at/above q-tail-size-min (default 5)'),
    ('--q-tail-size-min', 'q_tail_size_min', float,
     'q micro-tail price floor (default 0.92)'),
    ('--q-min-leg', 'q_min_leg', float,
     'q sleeve minimum leg price (default 0.85)'),
    ('--q-max-leg', 'q_max_leg', float,
     'q sleeve maximum leg price (default 0.95)'),
    ('--q-min-hours', 'q_min_hours', float,
     'q sleeve minimum hours to expiry (default 3)'),
    ('--q-max-hours', 'q_max_hours', float,
     'q sleeve maximum hours to expiry (default 12)'),
    ('--q-improve', 'q_improve', int,
     'q sleeve touch improvement in ticks (default 0=join)'),
    ('--low-size', 'low_size', float,
     'low sleeve size (default 150)'),
    ('--low-min-edge', 'low_min_edge', float,
     'low sleeve initiation edge (default 0.03)'),
    ('--low-min-leg', 'low_min_leg', float,
     'low sleeve minimum leg price (default 0.80)'),
    ('--low-max-leg', 'low_max_leg', float,
     'low sleeve maximum leg price (default 0.85)'),
    ('--low-improve', 'low_improve', int,
     'low sleeve touch improvement in ticks (default 0=join)'),
    ('--low-min-hours', 'low_min_hours', float,
     'low sleeve minimum hours to expiry (default 24)'),
    ('--low-max-hours', 'low_max_hours', float,
     'low sleeve maximum hours to expiry (default 48)'),
    ('--max-exposure', 'exposure', float,
     'shared filled-inventory + resting-order notional cap (default 7500)'),
    ('--max-event', 'max_event', float,
     'shared city-date event cost cap (default 500)'),
    ('--max-quotes', 'max_quotes', int,
     'combined cap on unique quoted conditions (default 300)'),
    ('--book-keep', 'book_keep', float,
     'maximum quote-book age in seconds (default 300)'),
    ('--low-pair-min-edge', 'low_pair_min_edge', float,
     'held-leg completion minimum locked edge (default unset)'),
)

BOOL_CFG_SPECS = (
    ('--low-pair-at-cap', 'low_pair_at_cap',
     'lift held-leg completion to the highest post-only edge cap'),
)


def add_config_args(ap, defaults=None):
    """Add the selected frozen profile's overrides to an argparse parser."""
    d = dict(TAIL5 if defaults is None else defaults)
    for flag, dest, typ, help_text in CFG_SPECS:
        ap.add_argument(flag, dest=dest, type=typ, default=d.get(dest),
                        help=help_text)
    for flag, dest, help_text in BOOL_CFG_SPECS:
        ap.add_argument(flag, dest=dest, action='store_true',
                        default=bool(d.get(dest, False)), help=help_text)
    ap.add_argument('--sleeve-priority', choices=('q-low', 'low-q'),
                    dest='sleeve_priority',
                    default=d.get('sleeve_priority', 'low-q'),
                    help='shared exposure allocation order (default low-q)')
    return ap


def config_from_args(args, base=None):
    """Build a complete config dict from parsed CLI overrides."""
    out = dict(TAIL5 if base is None else base)
    for _flag, dest, _typ, _help in CFG_SPECS:
        value = getattr(args, dest, None)
        if value is not None:
            out[dest] = value
    for _flag, dest, _help in BOOL_CFG_SPECS:
        value = bool(getattr(args, dest, False))
        # Keep the baseline profiles byte-for-byte unchanged.  A false flag is
        # only material when the profile explicitly carries it (the at-cap
        # research profile does); otherwise the default is already false in
        # the engine and adding it would make every old paper fingerprint look
        # different.
        if value or dest in out:
            out[dest] = value
    priority = getattr(args, 'sleeve_priority', None)
    if priority:
        out['sleeve_priority'] = priority
    return out


def configure_tail5(cfg=None):
    """Load the exact q+low sleeve configuration used by the shadow arm."""
    override = dict(cfg or {})
    cfg = dict(TAIL5)
    cfg.update(override)

    cs.Q_CFG.clear()
    cs.Q_CFG.update(_DEFAULT_Q)
    cs.LOW_CFG.clear()
    cs.LOW_CFG.update(_DEFAULT_LOW)
    cs.YES_CFG.clear()
    cs.YES_CFG.update(_DEFAULT_YES)
    cs.COMBINED_CFG.clear()
    cs.COMBINED_CFG.update(_DEFAULT_COMBINED)
    cs.apply_shared_limits(cfg['exposure'], cfg['max_event'],
                           cfg['max_quotes'])

    cs.configure_sleeves(
        q_base_size=cfg['q_base_size'], q_fav_size=cfg['q_fav_size'],
        q_fav_size_min=cfg['q_fav_size_min'],
        q_premium_size=cfg['q_premium_size'],
        q_premium_size_min=cfg['q_premium_size_min'],
        q_tail_size=cfg['q_tail_size'], q_tail_size_min=cfg['q_tail_size_min'],
        q_min_leg=cfg['q_min_leg'], q_max_leg=cfg['q_max_leg'],
        q_min_hours=cfg['q_min_hours'], q_max_hours=cfg['q_max_hours'],
        q_improve=cfg['q_improve'],
        low_size=cfg['low_size'], low_min_edge=cfg['low_min_edge'],
        low_min_leg=cfg['low_min_leg'], low_max_leg=cfg['low_max_leg'],
        low_min_hours=cfg['low_min_hours'],
        low_max_hours=cfg['low_max_hours'],
        low_improve=cfg['low_improve'])
    cs.LOW_CFG['pair_complete_at_cap'] = bool(
        cfg.get('low_pair_at_cap', False))
    if cfg.get('low_pair_min_edge') is not None:
        cs.LOW_CFG['pair_complete_min_edge'] = float(
            cfg['low_pair_min_edge'])
    cs.configure_priority(tuple(cfg['sleeve_priority'].split('-')))
    if cfg.get('queue_mult') is not None:
        cs.configure_queue_mult(cfg['queue_mult'])
    return cfg


def profile_from_argv(argv=None):
    """Return the selected profile without consuming argparse defaults."""
    argv = list(sys.argv[1:] if argv is None else argv)
    for i, item in enumerate(argv):
        if item == '--profile' and i + 1 < len(argv):
            return argv[i + 1]
        if item.startswith('--profile='):
            return item.split('=', 1)[1]
    return 'tail5'


def profile_defaults(name):
    try:
        return PROFILES[name]
    except KeyError:
        raise SystemExit(
            f'unknown profile {name!r}; choose from {sorted(PROFILES)}')


def event_of(cond, books, positions=None, books_last=None):
    return shadow.condition_event(cond, books, positions, books_last)


def event_costs(intents, positions, books, books_last=None):
    costs = {}
    for cond, pos in (positions or {}).items():
        ev = event_of(cond, books, positions, books_last)
        costs[ev] = costs.get(ev, 0.0) + \
            float(pos.get('yes_cost', 0.0)) + float(pos.get('no_cost', 0.0))
    for intent in intents or ():
        ev = event_of(intent['cond'], books, positions, books_last)
        costs[ev] = costs.get(ev, 0.0) + \
            float(intent['price']) * float(intent['size'])
    return costs


def cap_intents_by_event(intents, positions, books, max_event,
                         books_last=None, min_size=5.0):
    """Apply the shared city-date cap BEFORE resting orders are placed.

    The shadow fill loop can accept a partial fill up to the remaining event
    room.  Live must reserve that room up front, otherwise two resting sleeves
    could both fill and exceed the same cap before the next reconcile.  When a
    row does not fit, resize it down to the remaining room if that leaves at
    least the exchange minimum; otherwise drop it.
    """
    return shadow.cap_rows_by_event(
        intents, positions, books, max_event, min_size=min_size,
        books_last=books_last, size_decimals=SIZE_DECIMALS)


def _merge_sleeves(dst, row):
    sizes = dict(dst.get('sleeve_sizes') or {})
    for sleeve, size in (row.get('sleeve_sizes') or {}).items():
        sizes[sleeve] = sizes.get(sleeve, 0.0) + float(size)
    dst['sleeve_sizes'] = sizes
    dst['sleeves'] = list(dict.fromkeys(
        list(dst.get('sleeves') or []) + list(row.get('sleeves') or [])))


def rows_to_intents(rows, tick, tok, min_size=5.0):
    """Convert merged quote rows into executable BUY intents.

    Equal (condition, leg, token, price) rows are merged into one order.  The
    combined quote planner already does this, but keeping the guard here makes
    the live path safe if a future sleeve adds another row source.
    """
    intents = collections.OrderedDict()
    off_grid, undersized = [], []
    duplicates = 0
    for row in rows:
        cond = row['cond']
        try:
            t = float(tick.get(cond) or row.get('tick') or 0.001)
            raw_price = float(row['price'])
            raw_size = float(row['size'])
            price = live.snap_price(raw_price, t)
        except (KeyError, TypeError, ValueError, OverflowError):
            off_grid.append(dict(row, reason='invalid price/tick'))
            continue
        if (not math.isfinite(t) or t <= 0
                or not math.isfinite(raw_price)
                or not math.isfinite(raw_size) or raw_size <= 0):
            off_grid.append(dict(row, reason='invalid price/tick/size'))
            continue
        size = math.floor(raw_size * 100 + 1e-9) / 100
        if (price <= 0 or price >= 1
                or abs(round(price / t) * t - price) > 1e-6):
            off_grid.append(dict(row, tick=t, snapped=price))
            continue
        if size < float(min_size) - 1e-9:
            undersized.append(row)
            continue
        pair = tok.get(cond) or ()
        token = pair[0] if row['leg'] == 'yes' else pair[1]
        if not token:
            off_grid.append(dict(row, reason='missing token'))
            continue
        key = (str(token), round(price, 8), cond, row['leg'])
        if key in intents:
            dst = intents[key]
            dst['size'] = round(dst['size'] + size, 8)
            _merge_sleeves(dst, row)
            duplicates += 1
            continue
        intents[key] = dict(
            cond=cond, leg=row['leg'], token=token, price=price, size=size,
            tick=t, raw_price=raw_price,
            price_snapped=abs(price - raw_price) > 1e-9,
            sleeves=list(row.get('sleeves') or []),
            sleeve_sizes=dict(row.get('sleeve_sizes') or {}))
    return list(intents.values()), off_grid, undersized, duplicates


def prepare_state(st, positions, tok, books=None):
    """Build the quote-engine state without changing the caller's positions."""
    qstate = dict(st)
    qstate['positions'] = positions or {}
    qstate['_end'] = shadow.merge_ends(st.get('_end'), tok.get('_end'))
    missing = [cond for cond, pos in qstate['positions'].items()
               if 'end' not in pos and (pos.get('yes', 0) > 1e-9
                                         or pos.get('no', 0) > 1e-9)]
    if missing:
        qstate['_end'] = shadow.merge_ends(
            qstate['_end'], shadow.historical_ends(missing))
    shadow.freeze_ends(qstate, qstate['_end'])
    last = {
        cond: book
        for cond, book in (st.get('_books_last') or {}).items()
        if isinstance(book, dict) and book.get('empty') is not True
    }
    last.update({
        cond: book for cond, book in (books or {}).items()
        if isinstance(book, dict) and book.get('empty') is not True
    })
    qstate['_books_last'] = last
    return qstate


def build_intents(books, tok, vol, tick, pys, st, cfg):
    books_last = {
        cond: book
        for cond, book in (st.get('_books_last') or {}).items()
        if isinstance(book, dict) and book.get('empty') is not True
    }
    positions = st.get('positions') or {}
    inv_cost = sum(float(pos.get('yes_cost', 0.0))
                   + float(pos.get('no_cost', 0.0))
                   for pos in positions.values())
    budget = max(0.0, float(cfg['exposure']) - inv_cost)
    rows, rows_notional = cs.quote_combined(
        books, tok, vol, pys, st, tick, budget,
        max_quotes=cfg['max_quotes'])
    rows, row_trimmed = shadow.cap_rows_by_event(
        rows, positions, books, cfg['max_event'],
        min_size=5.0, books_last=books_last,
        size_decimals=SIZE_DECIMALS)
    intents, off_grid, undersized, duplicates = rows_to_intents(
        rows, tick, tok)
    kept, intent_trimmed = cap_intents_by_event(
        intents, positions, books, cfg['max_event'],
        books_last=books_last)
    trimmed = row_trimmed + intent_trimmed
    kept_notional = sum(float(intent['price']) * float(intent['size'])
                        for intent in kept)
    costs = event_costs(kept, positions, books, books_last)
    max_event_usage = max(costs.values(), default=0.0)
    event_dropped = sum(1 for row in trimmed
                        if row.get('reason') == 'dropped')
    event_resized = sum(1 for row in trimmed
                        if row.get('reason') == 'resized')
    return dict(
        rows=rows, intents=intents, kept=kept, trimmed=trimmed,
        inventory_cost=inv_cost, budget=budget,
        rows_notional=rows_notional, kept_notional=kept_notional,
        budget_ok=kept_notional <= budget + 1e-6,
        event_cap=float(cfg['max_event']),
        max_event_usage=max_event_usage,
        event_cap_ok=max_event_usage <= float(cfg['max_event']) + 1e-6,
        off_grid=off_grid, undersized=undersized,
        event_dropped=event_dropped, event_resized=event_resized,
        duplicate_merges=duplicates,
        price_snapped=sum(1 for intent in intents
                          if intent.get('price_snapped')))


def compare_rows_to_intervals(rows, intervals, price_tol=1e-6,
                              size_tol=1e-6):
    """Audit a planner row set against the shadow's active intervals."""
    def key(obj):
        return (obj['cond'], obj['leg'], round(float(obj['price']), 6),
                round(float(obj['size']), 4))

    want = collections.Counter(key(row) for row in rows)
    have = collections.Counter(key(iv) for iv in intervals)
    return dict(
        expected=sum(want.values()), actual=sum(have.values()),
        missing=sum((want - have).values()),
        extra=sum((have - want).values()),
        exact=(want == have),
        missing_sample=list((want - have).elements())[:5],
        extra_sample=list((have - want).elements())[:5],
        price_tol=price_tol, size_tol=size_tol)


def books_as_of(state, snapshot_ts, keep):
    """Return only books visible at the paper quote snapshot.

    ``_books_last`` is updated while a cycle runs.  A preview launched just
    after the state write can therefore see a book timestamped after the
    active intervals it is trying to reproduce.  Using that future book makes
    the planner emit quotes the paper desk could not have quoted yet, so the
    parity audit reports a false mismatch.
    """
    out = {}
    for cond, book in (state.get('_books_last') or {}).items():
        if not isinstance(book, dict) or book.get('empty') is True:
            continue
        try:
            ts = float(book.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        if (math.isfinite(ts) and ts > 0 and ts <= snapshot_ts
                and snapshot_ts - ts <= float(keep)):
            out[cond] = book
    return out


def preview(state_dir, cfg=None):
    cfg = configure_tail5(cfg)
    live.HIGHEST_ONLY = True
    state = pmlib.load_json_strict(os.path.join(state_dir, 'state.json'))
    active = [iv for iv in state.get('intervals') or []
              if iv.get('t1') is None]
    snapshot_ts = max([iv['t0'] for iv in active] or [time.time()])
    keep = float(cfg['book_keep'])
    books = books_as_of(state, snapshot_ts, keep)
    _uni, tok, vol, tick = shadow.load_universe()
    tok, vol, tick = shadow.highest_only_filter(_uni, tok, vol, tick)
    pys = shadow.load_pyes()[0] if shadow.GATE else {}
    if not state.get('_mid_hist'):
        cs.load_prewarm(state)
    shadow.update_mid_hist(state, books, snapshot_ts)
    state = prepare_state(state, state.get('positions') or {}, tok, books)
    out = build_intents(books, tok, vol, tick, pys, state, cfg)
    parity = compare_rows_to_intervals(out['rows'], active)
    kept_parity = compare_rows_to_intervals(out['kept'], active)
    return dict(
        state_dir=state_dir,
        snapshot_ts=int(snapshot_ts),
        state_age_s=round(time.time() - snapshot_ts, 1),
        books=len(books),
        inventory_cost=round(out['inventory_cost'], 2),
        budget=round(out['budget'], 2),
        rows_notional=round(out['rows_notional'], 2),
        kept_notional=round(out['kept_notional'], 2),
        budget_ok=out['budget_ok'],
        event_cap=out['event_cap'],
        max_event_usage=round(out['max_event_usage'], 2),
        event_cap_ok=out['event_cap_ok'],
        rows=len(out['rows']), intents=len(out['intents']),
        kept=len(out['kept']), event_trimmed=len(out['trimmed']),
        event_dropped=out['event_dropped'],
        event_resized=out['event_resized'],
        off_grid=len(out['off_grid']), undersized=len(out['undersized']),
        duplicate_merges=out['duplicate_merges'],
        price_snapped=out['price_snapped'],
        q_rows=sum(1 for row in out['rows']
                   if 'q' in (row.get('sleeves') or [])),
        low_rows=sum(1 for row in out['rows']
                     if 'low' in (row.get('sleeves') or [])),
        shadow_active=len(active),
        row_parity=parity,
        kept_parity=kept_parity,
        intents_sample=out['kept'][:8],
        event_trimmed_sample=out['trimmed'][:5],
        note='READ-ONLY preview; no orders placed or signed',
    )


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    defaults = profile_defaults(profile_from_argv(argv))
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', required=True)
    ap.add_argument('--json', default=None)
    ap.add_argument('--profile', choices=sorted(PROFILES),
                    default=defaults.get('profile', 'tail5'))
    add_config_args(ap, defaults=defaults)
    args = ap.parse_args(argv)
    out = preview(args.state_dir, config_from_args(args, base=defaults))
    print(json.dumps(out, indent=1, default=str))
    if args.json:
        with open(args.json, 'w') as fh:
            json.dump(out, fh, indent=1, default=str)
        print('wrote', args.json)


if __name__ == '__main__':
    main()
