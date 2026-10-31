#!/usr/bin/env python3
"""Research-only combined shadow desk: q200-h2 + low-band s100.

Both sleeves share one portfolio, one total-exposure cap and one per-event cap.
The script only simulates fills; it never submits orders.  It reuses the
production quote/fill primitives from ``shadow.py`` but generates quotes from
two independent CFG snapshots each cycle.

The combined quote budget is allocated after quote generation: base levels for
both sleeves first, then ladder extras, with the shared exposure cap applied to
the merged rows.  This approximates a portfolio allocator; it is deliberately
separate from the existing single-sleeve arms.
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shadow
import book_tape
from asset_index import open_index


STOP = False
signal.signal(signal.SIGINT, lambda *a: globals().__setitem__('STOP', True))


BASE_CFG = dict(shadow.CFG)


def cfg(**overrides):
    out = dict(BASE_CFG)
    out.update(overrides)
    return out


Q_CFG = cfg(
    size=200, max_exposure=7500, max_event_exposure=500,
    max_mid=0.70, min_leg_price=0.80, max_leg_price=0.95,
    stable_3h_tol=0.03, max_no_spread=0.04, max_touch_depth=None,
    fav_size=200, fav_size_min=0.80, premium_size=67, premium_size_min=0.90,
    tail_size=None, tail_size_min=None,
    improve=0, ladder=3, ladder_budget=True,
    min_hours_to_end=3, max_hours_to_end=12,
    queue=True, queue_mult=1.0, sticky=True, hedge_yes=True,
    min_edge=0.02, min_vol24=25, min_yes_mid=0.0,
)

LOW_CFG = cfg(
    size=100, max_exposure=7500, max_event_exposure=500,
    max_mid=0.70, min_leg_price=0.80, max_leg_price=0.85,
    stable_3h_tol=None, max_no_spread=0.04, max_touch_depth=100,
    fav_size=100, fav_size_min=0.80, premium_size=None, premium_size_min=None,
    improve=0, ladder=3, ladder_budget=True,
    min_hours_to_end=24, max_hours_to_end=48,
    queue=True, queue_mult=1.0, sticky=True, hedge_yes=True,
    min_edge=0.02, min_vol24=0, min_yes_mid=0.0,
)

YES_CFG = cfg(
    enabled=False,
    size=5, max_exposure=7500, max_event_exposure=500,
    max_mid=0.70, min_yes_mid=0.10,
    min_leg_price=0.10, max_leg_price=0.20,
    stable_3h_tol=0.03, max_no_spread=0.04, max_touch_depth=100,
    fav_size=5, fav_size_min=0.10, premium_size=None, premium_size_min=None,
    tail_size=None, tail_size_min=None,
    improve=0, ladder=0, ladder_budget=False,
    min_hours_to_end=3, max_hours_to_end=12,
    queue=True, queue_mult=1.0, sticky=True, hedge_yes=False,
    min_edge=0.01, min_vol24=25, allow_single_leg_init=True,
)

COMBINED_CFG = cfg(
    max_exposure=7500, max_event_exposure=500,
    queue=True, queue_mult=1.0, sticky=True, min_edge=0.02,
    ladder=0, ladder_budget=False,
)

SLEEVE_ORDER = ('q', 'low')


def load_prewarm(st):
    hist = shadow.load_prewarm_hist()
    if not hist:
        return 0
    st['_mid_hist'] = hist
    return len(hist)


def expand_rows(cfg_, quotes, tick):
    """Expand a sleeve's quotes, keeping base rows ahead of ladder extras."""
    score_by_cond = {cond: float(score) for score, cond, _yo, _no in quotes}
    rows = shadow.ladder_order_rows(
        quotes, tick, cfg_.get('ladder', 0), None,
        min_leg=cfg_.get('min_leg_price'))
    seen = set()
    base, extra = [], []
    for row in rows:
        row['score'] = score_by_cond.get(row['cond'], 0.0)
        key = (row['cond'], row['leg'])
        (base if key not in seen else extra).append(row)
        seen.add(key)
    return base, extra


def merge_rows(rows_by_sleeve, remaining):
    """Merge same-price levels and trim merged notional to the shared budget.

    ``rows_by_sleeve`` is ordered base-first per sleeve.  The returned rows are
    grouped by (condition, leg, price) so two sleeves never create duplicate
    orders at the same touch level.
    """
    groups = collections.OrderedDict()
    used = 0.0
    for sleeve, rows in rows_by_sleeve:
        for row in rows:
            try:
                price = float(row['price'])
                size = float(row['size'])
            except (KeyError, TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f'invalid quote row: {row!r}') from exc
            if (not math.isfinite(price) or not 0.0 < price < 1.0
                    or not math.isfinite(size) or size <= 0):
                raise ValueError(f'invalid quote row: {row!r}')
            cost = price * size
            if used + cost > float(remaining) + 1e-9:
                continue
            key = (row['cond'], row['leg'], round(price, 8))
            if key not in groups:
                groups[key] = dict(row)
                groups[key]['size'] = 0.0
                groups[key]['sleeve_sizes'] = {}
                groups[key]['sleeves'] = []
            groups[key]['size'] += size
            groups[key]['sleeve_sizes'][sleeve] = (
                groups[key]['sleeve_sizes'].get(sleeve, 0.0)
                + size)
            if sleeve not in groups[key]['sleeves']:
                groups[key]['sleeves'].append(sleeve)
            groups[key]['score'] = max(
                float(groups[key].get('score', 0.0)),
                float(row.get('score', 0.0)))
            used += cost
    return list(groups.values()), used


def order_rows(rows_by_sleeve, priority=None):
    """Order base rows from both sleeves before any ladder extras.

    ``priority`` is a research-only allocation control.  The live default
    remains q-first so changing a replay to low-first cannot silently alter an
    already-running arm.
    """
    order = tuple(priority or SLEEVE_ORDER)
    rank = {sleeve: i for i, sleeve in enumerate(order)}
    entries = sorted(
        enumerate(rows_by_sleeve),
        key=lambda item: (rank.get(item[1][0], len(rank)), item[0]))
    ordered = []
    for _pos, (sleeve, (base, _extra)) in entries:
        ordered.append((sleeve, base))
    for _pos, (sleeve, (_base, extra)) in entries:
        ordered.append((sleeve, extra))
    return ordered


def limit_conditions(rows_by_sleeve, max_quotes):
    """Keep at most ``max_quotes`` unique conditions across both sleeves.

    Each sleeve already caps its own quote list at 250.  A combined desk must
    also cap the union; otherwise two disjoint time bands could create 500
    resting quote conditions, which is not a realistic live portfolio.
    Conditions are ranked by the best sleeve score, then all rows for a kept
    condition are retained so its base/ladder structure stays intact.
    """
    if not max_quotes or int(max_quotes) <= 0:
        return rows_by_sleeve
    best = {}
    for _sleeve, (base, extra) in rows_by_sleeve:
        for row in base + extra:
            cond = row['cond']
            best[cond] = max(best.get(cond, 0.0), float(row.get('score', 0.0)))
    keep = set(sorted(best, key=lambda c: (-best[c], c))[:int(max_quotes)])
    return [(sleeve, ([r for r in base if r['cond'] in keep],
                      [r for r in extra if r['cond'] in keep]))
            for sleeve, (base, extra) in rows_by_sleeve]


def quote_combined(books, tok, vol, pys, st, tick, remaining, max_quotes=300):
    rows_by_sleeve = []
    sleeves = [('q', Q_CFG), ('low', LOW_CFG)]
    if YES_CFG.get('enabled'):
        sleeves.append(('yes', YES_CFG))
    old_shadow_cfg = dict(shadow.CFG)
    try:
        for sleeve, sleeve_cfg in sleeves:
            shadow.CFG.clear()
            shadow.CFG.update(sleeve_cfg)
            quotes = shadow.make_quotes(books, tok, vol, pys, st, tick)
            rows_by_sleeve.append((sleeve, expand_rows(sleeve_cfg, quotes, tick)))
    finally:
        shadow.CFG.clear()
        shadow.CFG.update(old_shadow_cfg)
    return merge_rows(order_rows(limit_conditions(rows_by_sleeve, max_quotes)),
                      remaining)


def configure_sleeves(q_size=None, q_max_leg=None, q_min_leg=None,
                      q_min_hours=None, q_max_hours=None,
                      low_size=None, low_min_edge=None,
                      low_min_leg=None, low_max_leg=None,
                      q_base_size=None, q_fav_size=None,
                      q_fav_size_min=None, q_tail_size=None,
                      q_tail_size_min=None, q_premium_size=None,
                      q_premium_size_min=None, q_improve=None,
                      low_improve=None, low_min_hours=None,
                      low_max_hours=None, q_single_leg=None,
                      low_single_leg=None, q_no_only=None,
                      low_no_only=None):
    """Apply optional research overrides without changing the default arm.

    The low sleeve's min-edge is also its initiation edge.  Raising it from
    2c to 3c filters thin two-leg books before either quote is placed; this
    was the only change in the low_m3 historical experiment.
    """
    if q_size is not None:
        Q_CFG['size'] = float(q_size)
        Q_CFG['fav_size'] = float(q_size)
    if q_base_size is not None:
        Q_CFG['size'] = float(q_base_size)
    if q_fav_size is not None:
        Q_CFG['fav_size'] = float(q_fav_size)
    if q_fav_size_min is not None:
        Q_CFG['fav_size_min'] = float(q_fav_size_min)
    if q_tail_size is not None:
        Q_CFG['tail_size'] = float(q_tail_size)
    if q_tail_size_min is not None:
        Q_CFG['tail_size_min'] = float(q_tail_size_min)
    if q_premium_size is not None:
        Q_CFG['premium_size'] = float(q_premium_size)
    if q_premium_size_min is not None:
        Q_CFG['premium_size_min'] = float(q_premium_size_min)
    if q_max_leg is not None:
        Q_CFG['max_leg_price'] = float(q_max_leg)
    if q_min_leg is not None:
        Q_CFG['min_leg_price'] = float(q_min_leg)
        Q_CFG['fav_size_min'] = max(float(Q_CFG.get('fav_size_min') or 0.0),
                                    float(q_min_leg))
    if q_min_hours is not None:
        Q_CFG['min_hours_to_end'] = float(q_min_hours)
    if q_max_hours is not None:
        Q_CFG['max_hours_to_end'] = float(q_max_hours)
    if q_improve is not None:
        Q_CFG['improve'] = int(q_improve)
    if q_single_leg is not None:
        Q_CFG['allow_single_leg_init'] = bool(q_single_leg)
    if q_no_only is not None:
        # Pair completion below can still re-enable YES against held NO.
        Q_CFG['min_yes_mid'] = 1.0 if q_no_only else 0.0
    if low_size is not None:
        LOW_CFG['size'] = float(low_size)
        LOW_CFG['fav_size'] = float(low_size)
    if low_min_edge is not None:
        LOW_CFG['min_edge'] = float(low_min_edge)
    if low_min_leg is not None:
        LOW_CFG['min_leg_price'] = float(low_min_leg)
        LOW_CFG['fav_size_min'] = max(float(LOW_CFG.get('fav_size_min') or 0.0),
                                      float(low_min_leg))
    if low_max_leg is not None:
        LOW_CFG['max_leg_price'] = float(low_max_leg)
    if low_min_hours is not None:
        LOW_CFG['min_hours_to_end'] = float(low_min_hours)
    if low_max_hours is not None:
        LOW_CFG['max_hours_to_end'] = float(low_max_hours)
    if low_improve is not None:
        LOW_CFG['improve'] = int(low_improve)
    if low_single_leg is not None:
        LOW_CFG['allow_single_leg_init'] = bool(low_single_leg)
    if low_no_only is not None:
        # Pair completion below can still re-enable YES against held NO.
        LOW_CFG['min_yes_mid'] = 1.0 if low_no_only else 0.0


def configure_priority(priority):
    """Set the research allocation order for the active sleeves."""
    order = tuple(priority)
    if sorted(order) != ['low', 'q']:
        raise ValueError('sleeve priority must contain q and low exactly once')
    if YES_CFG.get('enabled'):
        order = order + ('yes',)
    global SLEEVE_ORDER
    SLEEVE_ORDER = order


def configure_queue_mult(value):
    """Apply one FIFO stress multiplier to every sleeve and the fill model."""
    qm = float(value)
    if not math.isfinite(qm) or qm <= 0:
        raise ValueError('queue_mult must be finite and > 0')
    for sleeve_cfg in (Q_CFG, LOW_CFG, YES_CFG, COMBINED_CFG):
        sleeve_cfg['queue_mult'] = qm
    return qm


def configure_combined_min_edge(value=None):
    """Set the fill-time pair floor for a research arm without changing peers."""
    if value is None:
        return
    try:
        edge = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('combined min_edge must be finite and in [0, 1)') from exc
    if not math.isfinite(edge) or not (0.0 <= edge < 1.0):
        raise ValueError('combined min_edge must be finite and in [0, 1)')
    COMBINED_CFG['min_edge'] = edge


def apply_shared_limits(max_exposure, max_event, max_quotes, max_city=None,
                        max_residual=None):
    """Apply portfolio limits to every sleeve and the combined allocator.

    ``limit_conditions`` caps the union at ``max_quotes``, but each sleeve's
    quote engine also truncates its own candidate list at ``CFG['max_quotes']``.
    If the sleeve cap stays at the engine default (250), a 300-quote combined
    desk can never allocate the last 50 slots even when one sleeve has enough
    candidates.  Keep both layers on the same explicit limit.
    """
    mq = int(max_quotes)
    if mq < 1:
        raise ValueError('max_quotes must be >= 1')
    for sleeve_cfg in (Q_CFG, LOW_CFG, YES_CFG, COMBINED_CFG):
        sleeve_cfg['max_exposure'] = float(max_exposure)
        sleeve_cfg['max_event_exposure'] = float(max_event)
        sleeve_cfg['max_quotes'] = mq
        # Preserve legacy state fingerprints unless this arm explicitly opts
        # into the city cap.
        if max_city is not None:
            sleeve_cfg['max_city_exposure'] = float(max_city)
        if max_residual is not None:
            sleeve_cfg['max_residual_exposure'] = float(max_residual)
    return mq


def _canonical_cfg(cfg):
    """Return a JSON-safe, deterministic snapshot of one sleeve config."""
    out = {}
    for key in sorted(cfg):
        value = cfg[key]
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError(f'non-finite config value {key}={value!r}')
        if isinstance(value, dict):
            out[str(key)] = _canonical_cfg(value)
        elif isinstance(value, (list, tuple)):
            out[str(key)] = list(value)
        else:
            out[str(key)] = value
    return out


def state_config_snapshot(max_exposure, max_event, max_quotes, cycle, book_keep,
                          settle_fetch_cycles=40):
    """Fingerprint every parameter that can change quotes, fills, or allocation.

    The flat keys are kept for the live gate and older tooling.  The nested
    sleeve snapshots are authoritative: research flags such as pair-at-cap,
    continuation, hedge limits, and pair-completion filters must not be
    silently changed on an existing ledger.
    """
    return dict(
        config_version=2,
        queue_mult=float(COMBINED_CFG.get('queue_mult') or 1.0),
        exposure=float(max_exposure),
        max_event=float(max_event),
        max_quotes=int(max_quotes),
        cycle=int(cycle),
        book_keep=float(book_keep),
        settle_fetch_cycles=int(settle_fetch_cycles),
        weather_gate=bool(shadow.GATE),
        books_file=str(shadow.BOOKS_FILE),
        empty_books_file=str(shadow.EMPTY_BOOKS_FILE),
        prints_files=list(shadow.PRINTS_FILES),
        sleeve_priority='-'.join(SLEEVE_ORDER),
        q_size=float(Q_CFG['size']),
        q_base_size=float(Q_CFG['size']),
        q_fav_size=float(Q_CFG['fav_size']),
        q_fav_size_min=float(Q_CFG['fav_size_min']),
        q_premium_size=float(Q_CFG['premium_size'] or 0.0),
        q_premium_size_min=float(Q_CFG['premium_size_min'] or 0.0),
        q_tail_size=float(Q_CFG['tail_size'] or 0.0),
        q_tail_size_min=float(Q_CFG['tail_size_min'] or 0.0),
        q_min_leg=float(Q_CFG['min_leg_price']),
        q_max_leg=float(Q_CFG['max_leg_price']),
        q_min_hours=float(Q_CFG['min_hours_to_end']),
        q_max_hours=float(Q_CFG['max_hours_to_end']),
        q_improve=int(Q_CFG.get('improve') or 0),
        low_size=float(LOW_CFG['size']),
        low_min_edge=float(LOW_CFG['min_edge']),
        low_min_leg=float(LOW_CFG['min_leg_price']),
        low_max_leg=float(LOW_CFG['max_leg_price']),
        low_min_hours=float(LOW_CFG['min_hours_to_end']),
        low_max_hours=float(LOW_CFG['max_hours_to_end']),
        low_improve=int(LOW_CFG.get('improve') or 0),
        low_pair_at_cap=bool(LOW_CFG.get('pair_complete_at_cap')),
        low_pair_min_edge=(None if LOW_CFG.get('pair_complete_min_edge') is None
                           else float(LOW_CFG['pair_complete_min_edge'])),
        q=_canonical_cfg(Q_CFG),
        low=_canonical_cfg(LOW_CFG),
        yes=_canonical_cfg(YES_CFG),
        combined=_canonical_cfg(COMBINED_CFG),
    )


def ensure_state_config(st, config, state_exists):
    """Refuse to mix incompatible fill models in one paper ledger.

    States written before the config fingerprint existed cannot prove which
    queue multiplier produced their fills.  The old CLI had no --queue-mult,
    so those states are safe to adopt only at the historical 1.0 default.  A
    run that now requires 2.0 (the B evidence) must start in a fresh state
    directory; silently stamping 2.0 onto a 1x ledger would make the forward
    sample look clean when it is not.
    """
    old = st.get('config')
    if old is None:
        wanted_qm = float(config.get('queue_mult') or 1.0)
        if state_exists and abs(wanted_qm - 1.0) > 1e-9:
            print('REFUSED: legacy paper state has no config fingerprint and '
                  f'this run requires queue_mult={wanted_qm:g}; use a fresh '
                  'state directory', flush=True)
            raise SystemExit(2)
        if state_exists:
            print('WARN: adopting legacy paper state at queue_mult=1.0',
                  flush=True)
        st['config'] = dict(config)
        return
    if not isinstance(old, dict):
        print('REFUSED: paper state.config is not an object', flush=True)
        raise SystemExit(2)
    # `low_pair_at_cap`/`low_pair_min_edge` were added as flat mirrors of the
    # nested low sleeve after config_version=2 states already existed.  The
    # nested snapshot is authoritative; migrate only a missing/None mirror
    # from it.  A real nested change still fails the comparison below.
    low = old.get('low')
    if isinstance(low, dict):
        if old.get('low_pair_at_cap') is None and 'pair_complete_at_cap' in low:
            old['low_pair_at_cap'] = bool(low['pair_complete_at_cap'])
        if (old.get('low_pair_min_edge') is None
                and 'pair_complete_min_edge' in low):
            old['low_pair_min_edge'] = low['pair_complete_min_edge']
    diffs = []
    for key, want in config.items():
        got = old.get(key)
        if isinstance(want, (int, float)) and not isinstance(want, bool):
            try:
                same = abs(float(got) - float(want)) <= 1e-9
            except (TypeError, ValueError):
                same = False
        else:
            same = got == want
        if not same:
            diffs.append(f'{key}={got!r} (want {want!r})')
    if diffs:
        print('REFUSED: paper state config changed: ' + ', '.join(diffs),
              flush=True)
        raise SystemExit(2)
    st['config'] = dict(config)


def mark_equity_metrics(st, books, pys):
    """Return flat, last-known-mid and cost equity for open inventory.

    ``eq_mkt`` is the paper/live gate convention: missing fresh books are
    marked at 0.5.  ``eq_last_mid`` carries the latest causal book from
    ``_books_last`` even when it is stale.  ``eq_cost`` leaves open inventory
    at purchase cost.  Reporting only; never feeds fills or settlement.
    """
    cash = float(st.get('cash') or 0.0)
    eq_mkt = eq_wx = eq_last_mid = eq_cost = cash
    fresh_cost = stale_cost = nobook_cost = total_cost = 0.0
    for cond, pos in (st.get('positions') or {}).items():
        yes = float(pos.get('yes') or 0.0)
        no = float(pos.get('no') or 0.0)
        if yes <= 1e-12 and no <= 1e-12:
            continue
        pos_cost = float(pos.get('yes_cost') or 0.0) + float(pos.get('no_cost') or 0.0)
        total_cost += pos_cost
        eq_cost += pos_cost
        b = (books or {}).get(cond) or {}
        try:
            pm = (float(b['yes_bid']) + float(b['yes_ask'])) / 2.0
            eq_mkt += yes * pm + no * (1.0 - pm)
            eq_last_mid += yes * pm + no * (1.0 - pm)
            fresh_cost += pos_cost
        except (KeyError, TypeError, ValueError):
            pm = 0.5
            eq_mkt += yes * pm + no * (1.0 - pm)
            latest = (st.get('_books_last') or {}).get(cond) or {}
            try:
                last_mid = (float(latest['yes_bid']) + float(latest['yes_ask'])) / 2.0
                eq_last_mid += yes * last_mid + no * (1.0 - last_mid)
                stale_cost += pos_cost
            except (KeyError, TypeError, ValueError):
                eq_last_mid += yes * pm + no * (1.0 - pm)
                nobook_cost += pos_cost
        try:
            pw = float((pys or {}).get(cond, 0.5))
        except (TypeError, ValueError):
            pw = 0.5
        eq_wx += yes * pw + no * (1.0 - pw)
    coverage = (fresh_cost / total_cost) if total_cost > 1e-12 else 1.0
    return dict(eq_mkt=eq_mkt, eq_wx=eq_wx, eq_last_mid=eq_last_mid,
                eq_cost=eq_cost, fresh_book_coverage=coverage,
                fresh_cost=fresh_cost, stale_cost=stale_cost,
                nobook_cost=nobook_cost, total_cost=total_cost)


def mark_equity(st, books, pys):
    """Backward-compatible ``(eq_mkt, eq_wx)`` wrapper."""
    metrics = mark_equity_metrics(st, books, pys)
    return metrics['eq_mkt'], metrics['eq_wx']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-dir', default='data/shadow_combined_h2_s100_8095')
    ap.add_argument('--dump-config', default=None,
                    help='write the exact state-config fingerprint and exit without creating state')
    ap.add_argument('--minutes', type=float, default=1440)
    ap.add_argument('--cycle', type=int, default=30)
    ap.add_argument('--book-keep', type=float, default=300)
    ap.add_argument('--max-exposure', type=float, default=7500)
    ap.add_argument('--max-event', type=float, default=500)
    ap.add_argument('--max-city', type=float, default=None,
                    help='optional hard cap on resting/filled cost per city')
    ap.add_argument('--max-residual', type=float, default=None,
                    help='optional hard cap on unmatched-leg cost across the book')
    ap.add_argument('--combined-min-edge', type=float, default=None,
                    help='fill-time pair floor for this research arm')
    ap.add_argument('--max-quotes', type=int, default=300,
                    help='combined cap on unique quoted conditions (default 300)')
    ap.add_argument('--q-size', type=float, default=None,
                    help='override q sleeve size/fav-size (default 200)')
    ap.add_argument('--q-base-size', type=float, default=None,
                    help='override q base size below --q-fav-size-min')
    ap.add_argument('--q-fav-size', type=float, default=None,
                    help='override q favourite size at/above --q-fav-size-min')
    ap.add_argument('--q-fav-size-min', type=float, default=None,
                    help='price floor for q favourite size')
    ap.add_argument('--q-tail-size', type=float, default=None,
                    help='micro size for the q tail above --q-tail-size-min')
    ap.add_argument('--q-tail-size-min', type=float, default=None,
                    help='price floor for q tail size (default 0.92 when set)')
    ap.add_argument('--q-premium-size', type=float, default=None,
                    help='override q premium size at/above --q-premium-size-min')
    ap.add_argument('--q-premium-size-min', type=float, default=None,
                    help='price floor for q premium size (default 0.90)')
    ap.add_argument('--q-max-leg', type=float, default=None,
                    help='override q sleeve max leg price (default 0.95)')
    ap.add_argument('--q-min-leg', type=float, default=None,
                    help='override q sleeve min leg price (default 0.80)')
    ap.add_argument('--q-min-hours', type=float, default=None,
                    help='override q sleeve minimum hours to expiry (default 3)')
    ap.add_argument('--q-max-hours', type=float, default=None,
                    help='override q sleeve maximum hours to expiry (default 12)')
    ap.add_argument('--q-single-leg', action='store_true',
                    help='allow q sleeve NO-only initiation when its YES leg is '
                         'outside the configured leg band')
    ap.add_argument('--q-no-only', action='store_true',
                    help='block fresh q-sleeve YES initiation; held-NO pair '
                         'completion remains enabled')
    ap.add_argument('--q-pair-at-cap', action='store_true',
                    help='research: lift a held-NO q-sleeve YES completion to '
                         'the highest maker price that still locks the pair edge')
    ap.add_argument('--q-pair-min-edge', type=float, default=None,
                    help='pair-completion edge for the q sleeve (defaults to '
                         'the q initiation min-edge)')
    ap.add_argument('--sleeve-priority', choices=('q-low', 'low-q'),
                    default='q-low',
                    help='shared quote/exposure allocation order (default q-low)')
    ap.add_argument('--low-size', type=float, default=None,
                    help='override low sleeve size/fav-size (default 100)')
    ap.add_argument('--low-min-edge', type=float, default=None,
                    help='override low sleeve initiation/pair edge (default 0.02)')
    ap.add_argument('--low-min-leg', type=float, default=None,
                    help='override low sleeve minimum leg price (default 0.80)')
    ap.add_argument('--low-max-leg', type=float, default=None,
                    help='override low sleeve maximum leg price (default 0.85)')
    ap.add_argument('--low-single-leg', action='store_true',
                    help='allow low sleeve NO-only initiation when its YES leg '
                         'is outside the configured leg band')
    ap.add_argument('--low-no-only', action='store_true',
                    help='block fresh low-sleeve YES initiation; held-NO pair '
                         'completion remains enabled')
    ap.add_argument('--low-pair-at-cap', action='store_true',
                    help='lift a held-NO low-sleeve YES completion to the '
                         'highest maker price that still locks the pair edge')
    ap.add_argument('--low-pair-min-edge', type=float, default=None,
                    help='pair-completion edge for the low sleeve (defaults '
                         'to low min-edge)')
    ap.add_argument('--low-pair-min-hold-hours', type=float, default=None,
                    help='minimum age of a held low-band leg before completing '
                         'the opposite side (default: no delay)')
    ap.add_argument('--low-hedge-max-no', type=float, default=None,
                    help='only complete low-sleeve pairs when held NO avg is '
                         'at or below this price')
    ap.add_argument('--low-pair-only', action='store_true',
                    help='research: when completing a held low-band leg, do '
                         'not add a fresh quote on the original side')
    ap.add_argument('--low-no-continuation', action='store_true',
                    help='research: keep quoting NO at the touch when the low '
                         'sleeve already holds NO, even if the two-touch edge '
                         'is below min-edge')
    ap.add_argument('--low-continuation-max-no', type=float, default=None,
                    help='maximum held-NO average for --low-no-continuation')
    ap.add_argument('--low-continuation-size', type=float, default=None,
                    help='cap continuation NO size (default: sleeve size)')
    ap.add_argument('--low-no-pair-completion', action='store_true',
                    help='research: disable low-sleeve opposite-leg completion')
    ap.add_argument('--yes-sleeve', action='store_true',
                    help='research: enable a small YES initiation sleeve')
    ap.add_argument('--yes-size', type=float, default=None)
    ap.add_argument('--yes-min-leg', type=float, default=None)
    ap.add_argument('--yes-max-leg', type=float, default=None)
    ap.add_argument('--yes-min-edge', type=float, default=None)
    ap.add_argument('--yes-min-hours', type=float, default=None)
    ap.add_argument('--yes-max-hours', type=float, default=None)
    ap.add_argument('--yes-improve', type=int, default=None)
    ap.add_argument('--yes-pair-at-cap', action='store_true',
                    help='research: lift the YES sleeve completion bid to the '
                         'highest post-only price that still locks its pair edge')
    ap.add_argument('--yes-pair-min-edge', type=float, default=None,
                    help='pair-completion edge for the YES sleeve (defaults '
                         'to the YES sleeve initiation edge)')
    ap.add_argument('--q-improve', type=int, default=None,
                    help='override q sleeve tick improvement (default 0)')
    ap.add_argument('--low-improve', type=int, default=None,
                    help='override low sleeve tick improvement (default 0)')
    ap.add_argument('--queue-mult', type=float, default=1.0,
                    help='FIFO queue-depth stress multiplier for all sleeves '
                         '(default 1.0)')
    ap.add_argument('--settle-fetch-cycles', type=int, default=40,
                    help='fetch real resolutions every N cycles; 0 disables')
    ap.add_argument('--books-file', default=shadow.BOOKS_FILE)
    ap.add_argument('--empty-books-file', default=None,
                    help='tombstone sidecar; defaults next to --books-file')
    ap.add_argument('--prints-files', default=','.join(shadow.PRINTS_FILES))
    ap.add_argument('--no-weather-gate', action='store_true')
    a = ap.parse_args()

    shadow.SHADOW = a.state_dir
    shadow.BOOKS_FILE = a.books_file
    shadow.EMPTY_BOOKS_FILE = book_tape.resolve_empty_path(
        a.books_file, a.empty_books_file)
    shadow.PRINTS_FILES = [x.strip() for x in a.prints_files.split(',') if x.strip()]
    shadow.GATE = not a.no_weather_gate
    apply_shared_limits(a.max_exposure, a.max_event, a.max_quotes,
                        a.max_city, a.max_residual)
    configure_combined_min_edge(a.combined_min_edge)
    if a.yes_sleeve:
        YES_CFG['enabled'] = True
    if a.yes_size is not None:
        YES_CFG['size'] = float(a.yes_size)
        YES_CFG['fav_size'] = float(a.yes_size)
    if a.yes_min_leg is not None:
        YES_CFG['min_leg_price'] = float(a.yes_min_leg)
    if a.yes_max_leg is not None:
        YES_CFG['max_leg_price'] = float(a.yes_max_leg)
    if a.yes_min_edge is not None:
        YES_CFG['min_edge'] = float(a.yes_min_edge)
    if a.yes_min_hours is not None:
        YES_CFG['min_hours_to_end'] = float(a.yes_min_hours)
    if a.yes_max_hours is not None:
        YES_CFG['max_hours_to_end'] = float(a.yes_max_hours)
    if a.yes_improve is not None:
        YES_CFG['improve'] = int(a.yes_improve)
    if a.yes_pair_at_cap:
        YES_CFG['pair_complete_at_cap'] = True
    if a.yes_pair_min_edge is not None:
        YES_CFG['pair_complete_min_edge'] = float(a.yes_pair_min_edge)
    configure_sleeves(a.q_size, a.q_max_leg, a.q_min_leg,
                      a.q_min_hours, a.q_max_hours,
                      a.low_size, a.low_min_edge, a.low_min_leg, a.low_max_leg,
                      q_base_size=a.q_base_size, q_fav_size=a.q_fav_size,
                      q_fav_size_min=a.q_fav_size_min,
                      q_tail_size=a.q_tail_size,
                      q_tail_size_min=a.q_tail_size_min,
                      q_premium_size=a.q_premium_size,
                      q_premium_size_min=a.q_premium_size_min,
                      q_improve=a.q_improve, low_improve=a.low_improve,
                      q_single_leg=(True if a.q_single_leg else None),
                      low_single_leg=(True if a.low_single_leg else None),
                      q_no_only=(True if a.q_no_only else None),
                      low_no_only=(True if a.low_no_only else None))
    if a.q_pair_at_cap:
        Q_CFG['pair_complete_at_cap'] = True
    if a.q_pair_min_edge is not None:
        Q_CFG['pair_complete_min_edge'] = float(a.q_pair_min_edge)
    configure_priority(a.sleeve_priority.split('-'))
    configure_queue_mult(a.queue_mult)
    if a.low_pair_at_cap:
        LOW_CFG['pair_complete_at_cap'] = True
    if a.low_pair_min_edge is not None:
        LOW_CFG['pair_complete_min_edge'] = a.low_pair_min_edge
    if a.low_pair_min_hold_hours is not None:
        LOW_CFG['pair_complete_min_hold_hours'] = a.low_pair_min_hold_hours
    if a.low_hedge_max_no is not None:
        LOW_CFG['hedge_yes_max_no'] = a.low_hedge_max_no
    if a.low_pair_only:
        LOW_CFG['pair_completion_only'] = True
    if a.low_no_continuation:
        LOW_CFG['no_continuation'] = True
    if a.low_continuation_max_no is not None:
        LOW_CFG['no_continuation_max_no'] = a.low_continuation_max_no
    if a.low_continuation_size is not None:
        LOW_CFG['no_continuation_size'] = a.low_continuation_size
    if a.low_no_pair_completion:
        LOW_CFG['no_pair_completion'] = True
    if a.dump_config:
        config = state_config_snapshot(
            a.max_exposure, a.max_event, a.max_quotes, a.cycle, a.book_keep,
            a.settle_fetch_cycles)
        parent = os.path.dirname(os.path.abspath(a.dump_config))
        os.makedirs(parent, exist_ok=True)
        tmp = a.dump_config + '.tmp'
        with open(tmp, 'w') as fh:
            json.dump(config, fh, indent=1, sort_keys=True)
            fh.write('\n')
        os.replace(tmp, a.dump_config)
        print(a.dump_config)
        return
    os.makedirs(shadow.SHADOW, exist_ok=True)
    if shadow.acquire_state_lock() is None:
        print(f'REFUSED: another paper process holds '
              f'{shadow.SHADOW}/state.lock', flush=True)
        raise SystemExit(2)

    state_path = os.path.join(shadow.SHADOW, 'state.json')
    state_exists = os.path.exists(state_path)
    st = shadow.load_state()
    shadow.mark_generation_start(st)
    state_config = state_config_snapshot(
        a.max_exposure, a.max_event, a.max_quotes, a.cycle, a.book_keep,
        a.settle_fetch_cycles)
    ensure_state_config(st, state_config, state_exists)
    stale = shadow.expire_stale_intervals(st, cycle=a.cycle)
    if stale:
        print(f'stale intervals expired after gap: {stale} '
              f'(gap {st.get("gap_seconds", 0)}s)', flush=True)
    pre = load_prewarm(st)
    st['_amap'] = open_index()
    kind, n = shadow.reconcile_events_file(st)
    if kind != 'ok':
        print(f'events WAL reconcile: {kind} ({n} bytes)', flush=True)
    seeded = shadow.seed_processed_prints(st)
    if seeded:
        print(f'processed_prints seeded: {seeded}', flush=True)
    print(f'combined shadow starting: prewarm={pre} quote_conds '
          f'q={len(Q_CFG)} low={len(LOW_CFG)} max_quotes={a.max_quotes} '
          f'max_exposure = ${a.max_exposure:g} max_event = ${a.max_event:g} '
          f'max_city = ${COMBINED_CFG.get("max_city_exposure") or 0:g} '
          f'max_residual = ${COMBINED_CFG.get("max_residual_exposure") or 0:g}',
          flush=True)
    print(f'sleeves: q_size={Q_CFG["size"]:g} '
          f'q_fav={Q_CFG["fav_size"]:g}@{Q_CFG["fav_size_min"]:g} '
          f'q_premium={Q_CFG["premium_size"]:g}@{Q_CFG["premium_size_min"]:g} '
          f'q_tail={Q_CFG["tail_size"]}@{Q_CFG["tail_size_min"]} '
          f'q_leg={Q_CFG["min_leg_price"]:g}-{Q_CFG["max_leg_price"]:g} '
          f'q_improve={Q_CFG.get("improve", 0)} '
          f'low_size={LOW_CFG["size"]:g} '
          f'low_leg={LOW_CFG["min_leg_price"]:g}-{LOW_CFG["max_leg_price"]:g} '
          f'low_improve={LOW_CFG.get("improve", 0)} '
          f'low_min_edge={LOW_CFG["min_edge"]:g} '
          f'low_pair_at_cap={LOW_CFG.get("pair_complete_at_cap", False)} '
          f'low_pair_min_edge={LOW_CFG.get("pair_complete_min_edge")} '
          f'yes_pair_at_cap={YES_CFG.get("pair_complete_at_cap", False)} '
          f'yes_pair_min_edge={YES_CFG.get("pair_complete_min_edge")} '
          f'low_hedge_max_no={LOW_CFG.get("hedge_yes_max_no")} '
          f'priority={"-".join(SLEEVE_ORDER)}', flush=True)
    ev = open(shadow.events_path(), 'a')
    t_end = time.time() + a.minutes * 60

    while time.time() < t_end and not STOP:
        t0 = time.time()
        st['cycle'] = int(st.get('cycle', 0)) + 1
        books_new = shadow.tail_book_rows(st)
        print_rows = []
        for pf in shadow.PRINTS_FILES:
            key = os.path.basename(pf)
            rows_pf, st['offsets'][key] = shadow.tail_jsonl(
                pf, st['offsets'].get(key, 0))
            print_rows.extend(rows_pf)
        seen = {tuple(k) for k in st.get('recent_keys', [])}
        prints = []
        for p in print_rows:
            k = (p.get('ts'), p.get('cond'), p.get('asset'), p.get('price'),
                 p.get('size'), p.get('side'), p.get('wallet'))
            if k in seen:
                continue
            seen.add(k)
            st.setdefault('recent_keys', []).append(list(k))
            prints.append(p)

        now = time.time()
        books = shadow.latest_books(books_new, st, a.book_keep)
        shadow.update_mid_hist(st, books, now)

        shadow.CFG.clear()
        shadow.CFG.update(COMBINED_CFG)
        fills = shadow.process_prints(prints, st, ev, now)
        merged = shadow.do_merges(st, ev)

        for iv in st.get('intervals', []):
            if iv.get('t1') is None:
                iv['t1'] = int(now)
        st['intervals'] = [iv for iv in st.get('intervals', [])
                           if iv.get('t1', 0) > now - 7200]
        sticky_prev = {}
        if COMBINED_CFG.get('sticky'):
            for iv in st['intervals']:
                if iv.get('t1') == int(now) and iv.get('remaining', 0) > 1e-9:
                    sleeve_key = tuple(sorted(
                        (k, round(float(v), 6))
                        for k, v in (iv.get('sleeve_sizes') or {}).items()))
                    key = (iv['cond'], iv['leg'], iv['price'],
                           round(float(iv.get('size') or 0), 6), sleeve_key)
                    sticky_prev[key] = iv

        uni, tok, vol, tick = shadow.load_universe()
        tok, vol, tick = shadow.highest_only_filter(uni, tok, vol, tick)
        st['_end'] = shadow.merge_ends(st.get('_end'), tok.get('_end'))
        missing = [c for c, p in st.get('positions', {}).items()
                   if 'end' not in p and (p.get('yes', 0) > 1e-9 or p.get('no', 0) > 1e-9)]
        if missing:
            st['_end'] = shadow.merge_ends(st['_end'],
                                           shadow.historical_ends(missing))
        shadow.freeze_ends(st, st['_end'])
        if st['cycle'] % 10 == 1:
            st['_amap'].update_rows(uni)

        pys = shadow.load_pyes()[0] if shadow.GATE else {}
        inv_cost = sum(p['yes_cost'] + p['no_cost']
                       for p in st.get('positions', {}).values())
        remaining = max(0.0, float(a.max_exposure) - inv_cost)
        rows, used = quote_combined(books, tok, vol, pys, st, tick, remaining,
                                    a.max_quotes)
        rows, _event_trimmed = shadow.cap_rows_by_event(
            rows, st.get('positions'), books, a.max_event,
            min_size=shadow.CFG.get('min_size', 5),
            books_last=st.get('_books_last'))
        max_city = COMBINED_CFG.get('max_city_exposure')
        if max_city is not None:
            rows, _city_trimmed = shadow.cap_rows_by_city(
                rows, st.get('positions'), books, max_city,
                min_size=shadow.CFG.get('min_size', 5),
                books_last=st.get('_books_last'))
        max_residual = COMBINED_CFG.get('max_residual_exposure')
        if max_residual is not None:
            rows, _residual_trimmed = shadow.cap_rows_by_residual(
                rows, st.get('positions'), max_residual,
                min_size=shadow.CFG.get('min_size', 5))
        used = sum(float(row['price']) * float(row['size']) for row in rows)
        nq = 0
        for row in rows:
            cond, leg, px = row['cond'], row['leg'], float(row['price'])
            b = books.get(cond) or {}
            if leg == 'yes':
                qbid, qsz, qask = b.get('yes_bid'), b.get('yes_bid_sz'), b.get('yes_ask')
            else:
                qbid, qsz, qask = b.get('no_bid'), b.get('no_bid_sz'), b.get('no_ask')
            ahead = 0.0
            if (COMBINED_CFG.get('queue') and qbid is not None
                    and px <= float(qbid) + 1e-9):
                ahead = float(qsz or 0.0) * float(COMBINED_CFG.get('queue_mult') or 1.0)
            new_iv = dict(
                cond=cond, leg=leg, price=px, size=float(row['size']),
                remaining=float(row['size']), t0=int(now), t1=None,
                q_bid=qbid, q_bid_sz=qsz, q_ask=qask,
                q_pyes=(None if pys.get(cond) is None else round(float(pys[cond]), 4)),
                ahead=ahead, sleeves=row.get('sleeves', []),
                sleeve_sizes=dict(row.get('sleeve_sizes') or {}),
                sleeve_remaining=dict(row.get('sleeve_sizes') or {}))
            sleeve_key = tuple(sorted(
                (k, round(float(v), 6))
                for k, v in new_iv['sleeve_sizes'].items()))
            prev = sticky_prev.get((cond, leg, px,
                                    round(float(row['size']), 6), sleeve_key))
            if prev is not None:
                new_iv['remaining'] = float(prev.get('remaining', row['size']))
                new_iv['ahead'] = float(prev.get('ahead', ahead))
                new_iv['sleeve_remaining'] = dict(
                    prev.get('sleeve_remaining') or new_iv['sleeve_remaining'])
            st['intervals'].append(new_iv)
            nq += 1

        shadow.CFG.clear()
        shadow.CFG.update(COMBINED_CFG)
        settled = shadow.settle(st, ev, st['_end'], fetch=False)
        if a.settle_fetch_cycles > 0 and st['cycle'] % a.settle_fetch_cycles == 0:
            settled += shadow.settle(st, ev, st['_end'], fetch=True)
        inv_cost = sum(p['yes_cost'] + p['no_cost']
                       for p in st.get('positions', {}).values())
        inv_sz = sum(p.get('yes', 0) + p.get('no', 0)
                     for p in st.get('positions', {}).values())
        marks = mark_equity_metrics(st, books, pys)
        eq_mkt = marks['eq_mkt']
        eq_wx = marks['eq_wx']
        st['eq_mkt'] = round(eq_mkt, 2)
        st['eq_wx'] = round(eq_wx, 2)
        st['eq_last_mid'] = round(marks['eq_last_mid'], 2)
        st['eq_cost'] = round(marks['eq_cost'], 2)
        st['book_cov'] = round(marks['fresh_book_coverage'], 4)
        st['stale_cost'] = round(marks['stale_cost'], 2)
        st['nobook_cost'] = round(marks['nobook_cost'], 2)
        st['last_cycle_ts'] = int(time.time())
        ev.flush()
        st['ev_size'] = os.path.getsize(shadow.events_path())
        shadow.save_state(st)
        line = (f"[{dt.datetime.now().strftime('%H:%M:%S')}] cycle {st['cycle']}: "
                f"prints {len(prints)} fills {len(fills)} merged {merged:.1f}sets "
                f"quotes {nq} quote_notional {used:.0f} cash {st.get('cash', 0):.2f} "
                f"realized {st.get('realized', 0):.2f} inv {inv_cost:.2f} "
                f"inv_sz {inv_sz:.1f} eq_mkt {eq_mkt:.2f} eq_wx {eq_wx:.2f} "
                 f"eq_last_mid {marks['eq_last_mid']:.2f} "
                 f"eq_cost {marks['eq_cost']:.2f} "
                 f"book_cov {marks['fresh_book_coverage']:.4f} "
                f"shares {inv_sz:.1f} settled {settled}")
        print(line, flush=True)
        open(os.path.join(shadow.SHADOW, 'heartbeat.txt'), 'w').write(line + '\n')
        dtm = time.time() - t0
        if dtm < a.cycle:
            time.sleep(a.cycle - dtm)
    shadow.close_open_intervals(st)
    ev.flush()
    shadow.save_state(st)
    print('combined shadow stopped', flush=True)


if __name__ == '__main__':
    main()
