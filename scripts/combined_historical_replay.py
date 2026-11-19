#!/usr/bin/env python3
"""True shared-inventory historical replay for q200 + low-band sleeves.

Unlike ``combined_sleeve_replay.py`` (which merges two independent fill logs
after the fact), this script calls ``combined_shadow.quote_combined`` every
cycle on the historical tape.  Both sleeves therefore see the same positions,
the same remaining exposure, and the same merged price levels.  It remains a
queue-aware print-fill model, not real execution.

The live combined desk also requires a weather p_yes snapshot before it will
quote a condition.  Pass ``--gate`` to apply that same requirement from the
historical ``pyes_ledger``; the default remains ungated so the older research
runs stay reproducible.
"""
import argparse
import hashlib
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import combined_shadow as cs
import fill_model as fm
import pair_shadow_replay as psr
import shadow


CFG_VIEW_KEYS = (
    'size', 'fav_size', 'fav_size_min', 'premium_size', 'premium_size_min',
    'tail_size', 'tail_size_min', 'min_leg_price', 'max_leg_price',
    'min_hours_to_end', 'max_hours_to_end', 'min_edge', 'max_exposure',
    'max_event_exposure', 'max_quotes', 'improve', 'ladder', 'ladder_budget',
    'stable_3h_tol', 'stable_hours', 'max_no_spread', 'max_touch_depth',
    'queue', 'queue_mult', 'sticky', 'hedge_yes', 'hedge_yes_max_no',
    'min_yes_mid', 'max_mid', 'min_vol24', 'pair_complete_at_cap',
    'pair_complete_min_edge', 'pair_complete_min_hold_hours',
    'pair_complete_cap_fraction',
    'no_pair_completion', 'allow_single_leg_init', 'pair_completion_only',
    'no_continuation', 'no_continuation_max_no', 'no_continuation_size',
    'exclude_threshold')


def file_sha256(path):
    """SHA256 of a replay input, or None when the input is absent."""
    if not path:
        return None
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def cfg_view(cfg):
    """Small, JSON-safe effective config snapshot for auditability."""
    return {k: cfg.get(k) for k in CFG_VIEW_KEYS if k in cfg}


def limit_keep(keep, ends, max_end):
    """Restrict the replay universe before quote allocation, not after it.

    ``--max-end`` is a research filter for fully settled windows.  Filtering
    only the generated rows lets ``quote_combined`` spend its shared budget and
    quote slots on markets that will be discarded, which changes the surviving
    quote set.  Apply the same condition to the loaded universe first.
    """
    if max_end is None:
        return set(keep)
    return {c for c in keep
            if ends.get(c) is not None and ends[c] <= float(max_end)}


def replay_pair_limits(pair_cap, fill_min_edge):
    """Validate the fill-time pair cap and edge used by the replay engine.

    The defaults (0.98 / 0.02) are the live-compatible values.  A merge-first
    research arm can explicitly widen the cap to 1.0 and remove the edge gate
    at fill time without changing any existing payload.
    """
    try:
        pair_cap = float(pair_cap)
        fill_min_edge = float(fill_min_edge)
    except (TypeError, ValueError, OverflowError) as exc:
        raise SystemExit(f'invalid replay pair limit: {exc}') from exc
    if not math.isfinite(pair_cap) or not 0.0 <= pair_cap <= 1.0:
        raise SystemExit('--pair-cap must be finite and within [0, 1]')
    if not math.isfinite(fill_min_edge) or fill_min_edge < 0.0:
        raise SystemExit('--fill-min-edge must be finite and >= 0')
    return pair_cap, fill_min_edge


def configure_replay_from_args(a):
    """Apply one parsed CLI namespace to the shared sleeve configuration.

    Kept as a separate function so the effective configuration can be tested
    without running a full replay.  This is intentionally the same sequence as
    ``combined_shadow.main`` and ``combined_live_preview.configure_tail5``.
    """
    cs.configure_sleeves(q_size=a.q_size,
                         q_max_leg=a.q_max_leg, q_min_leg=a.q_min_leg,
                         q_min_hours=a.q_min_hours,
                         q_max_hours=a.q_max_hours,
                         low_size=a.low_size, low_min_edge=a.low_min_edge,
                         low_min_hours=a.low_min_hours,
                         low_max_hours=a.low_max_hours,
                         low_min_leg=a.low_min_leg,
                         low_max_leg=a.low_max_leg,
                         q_base_size=a.q_base_size,
                         q_fav_size=a.q_fav_size,
                         q_fav_size_min=a.q_fav_size_min,
                         q_tail_size=a.q_tail_size,
                         q_tail_size_min=a.q_tail_size_min,
                         q_premium_size=a.q_premium_size,
                         q_premium_size_min=a.q_premium_size_min,
                         q_improve=a.q_improve,
                         q_no_only=getattr(a, 'q_no_only', False),
                         low_no_only=getattr(a, 'low_no_only', False),
                         low_improve=a.low_improve)
    q_min_edge = getattr(a, 'q_min_edge', None)
    if q_min_edge is not None:
        cs.Q_CFG['min_edge'] = float(q_min_edge)
    if a.yes_sleeve:
        cs.YES_CFG['enabled'] = True
    if a.yes_size is not None:
        cs.YES_CFG['size'] = float(a.yes_size)
        cs.YES_CFG['fav_size'] = float(a.yes_size)
    if a.yes_min_leg is not None:
        cs.YES_CFG['min_leg_price'] = float(a.yes_min_leg)
    if a.yes_max_leg is not None:
        cs.YES_CFG['max_leg_price'] = float(a.yes_max_leg)
    if a.yes_min_edge is not None:
        cs.YES_CFG['min_edge'] = float(a.yes_min_edge)
    if a.yes_min_hours is not None:
        cs.YES_CFG['min_hours_to_end'] = float(a.yes_min_hours)
    if a.yes_max_hours is not None:
        cs.YES_CFG['max_hours_to_end'] = float(a.yes_max_hours)
    if a.yes_improve is not None:
        cs.YES_CFG['improve'] = int(a.yes_improve)
    if getattr(a, 'yes_pair_at_cap', False):
        cs.YES_CFG['pair_complete_at_cap'] = True
    if getattr(a, 'yes_pair_min_edge', None) is not None:
        cs.YES_CFG['pair_complete_min_edge'] = float(a.yes_pair_min_edge)
    cs.configure_priority(a.sleeve_priority.split('-'))
    cs.configure_queue_mult(a.queue_mult)
    if a.low_pair_at_cap:
        cs.LOW_CFG['pair_complete_at_cap'] = True
    if a.low_pair_min_edge is not None:
        cs.LOW_CFG['pair_complete_min_edge'] = a.low_pair_min_edge
    if a.low_pair_min_hold_hours is not None:
        cs.LOW_CFG['pair_complete_min_hold_hours'] = a.low_pair_min_hold_hours
    cap_fraction = getattr(a, 'low_pair_cap_fraction', None)
    if cap_fraction is not None:
        if not 0.0 <= cap_fraction <= 1.0:
            raise SystemExit('--low-pair-cap-fraction must be in [0, 1]')
        cs.LOW_CFG['pair_complete_cap_fraction'] = cap_fraction
    if a.low_hedge_max_no is not None:
        cs.LOW_CFG['hedge_yes_max_no'] = a.low_hedge_max_no
    if a.low_allow_single_leg:
        cs.LOW_CFG['allow_single_leg_init'] = True
    if a.low_pair_only:
        cs.LOW_CFG['pair_completion_only'] = True
    if a.low_no_continuation:
        cs.LOW_CFG['no_continuation'] = True
    if a.low_continuation_max_no is not None:
        cs.LOW_CFG['no_continuation_max_no'] = a.low_continuation_max_no
    if a.low_continuation_size is not None:
        cs.LOW_CFG['no_continuation_size'] = a.low_continuation_size
    if a.low_no_pair_completion:
        cs.LOW_CFG['no_pair_completion'] = True
    if getattr(a, 'q_pair_at_cap', False):
        cs.Q_CFG['pair_complete_at_cap'] = True
    if getattr(a, 'q_pair_min_edge', None) is not None:
        cs.Q_CFG['pair_complete_min_edge'] = float(a.q_pair_min_edge)
    cs.apply_shared_limits(a.exposure, a.max_event, a.max_quotes)


def quote_rows(books, tok, vol, pys, st, tick, remaining, max_quotes):
    rows, _used = cs.quote_combined(books, tok, vol, pys, st, tick,
                                    remaining, max_quotes)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--start', required=True)
    ap.add_argument('--end', required=True)
    ap.add_argument('--allow-file', default=None)
    ap.add_argument('--family', default='highest',
                    choices=('highest', 'lowest', 'temperature', 'precip',
                             'snow', 'weather', 'all'),
                    help='market family to replay (default: highest temperature)')
    ap.add_argument('--exposure', type=float, default=7500.0)
    ap.add_argument('--max-event', type=float, default=500.0)
    ap.add_argument('--max-quotes', type=int, default=300)
    ap.add_argument('--q-size', type=float, default=None,
                    help='override the q sleeve size (default: live 200)')
    ap.add_argument('--q-base-size', type=float, default=None,
                    help='q base size below --q-fav-size-min')
    ap.add_argument('--q-fav-size', type=float, default=None,
                    help='q favourite size at/above --q-fav-size-min')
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
    ap.add_argument('--q-max-leg', type=float, default=0.95)
    ap.add_argument('--q-min-leg', type=float, default=0.80)
    ap.add_argument('--q-min-edge', type=float, default=None,
                    help='override q-sleeve initiation/pair edge (default: '
                         'the live 0.02)')
    ap.add_argument('--q-min-hours', type=float, default=3.0,
                    help='q sleeve minimum hours to expiry (default 3)')
    ap.add_argument('--q-max-hours', type=float, default=12.0,
                    help='q sleeve maximum hours to expiry (default 12)')
    ap.add_argument('--q-pair-at-cap', action='store_true',
                    help='research: lift a held-NO q-sleeve YES completion to '
                         'the highest maker price that still locks the pair edge')
    ap.add_argument('--q-pair-min-edge', type=float, default=None,
                    help='pair-completion edge for the q sleeve (defaults to '
                         'the q initiation min-edge)')
    ap.add_argument('--q-improve', type=int, default=None,
                    help='override q sleeve tick improvement (default 0)')
    ap.add_argument('--q-no-only', action='store_true',
                    help='block fresh q-sleeve YES initiation; held-NO pair '
                         'completion remains enabled')
    ap.add_argument('--sleeve-priority', choices=('q-low', 'low-q'),
                    default='q-low',
                    help='shared quote/exposure allocation order')
    ap.add_argument('--low-no-only', action='store_true',
                    help='block fresh low-sleeve YES initiation; held-NO pair '
                         'completion remains enabled')
    ap.add_argument('--low-size', type=float, default=100.0)
    ap.add_argument('--low-min-edge', type=float, default=0.02)
    ap.add_argument('--low-min-hours', type=float, default=24.0,
                    help='low sleeve minimum hours to expiry (default 24)')
    ap.add_argument('--low-max-hours', type=float, default=48.0,
                    help='low sleeve maximum hours to expiry (default 48)')
    ap.add_argument('--low-min-leg', type=float, default=None)
    ap.add_argument('--low-max-leg', type=float, default=None)
    ap.add_argument('--low-pair-at-cap', action='store_true',
                    help='lift a low-sleeve held-NO YES completion to the '
                         'highest maker price that still locks the pair edge')
    ap.add_argument('--low-pair-min-edge', type=float, default=None,
                    help='pair-completion edge for the low sleeve (defaults '
                         'to the low initiation min-edge)')
    ap.add_argument('--low-pair-min-hold-hours', type=float, default=None,
                    help='minimum age of a held low-band leg before completing '
                         'the opposite side (default: no delay)')
    ap.add_argument('--low-pair-cap-fraction', type=float, default=None,
                    help='research: interpolate a low-sleeve completion bid '
                         'from the ordinary quote (0) to the at-cap price (1)')
    ap.add_argument('--low-hedge-max-no', type=float, default=None,
                    help='only complete low-sleeve pairs when held NO avg is '
                         'at or below this price')
    ap.add_argument('--low-allow-single-leg', action='store_true',
                    help='quote low NO even when the YES side is blocked and '
                         'the two touch quotes do not lock the initiation edge')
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
    ap.add_argument('--pair-cap', type=float, default=0.98,
                    help='fill-time maximum combined pair cost (default 0.98; '
                         'merge-first research may use 1.0)')
    ap.add_argument('--fill-min-edge', type=float, default=0.02,
                    help='fill-time minimum locked pair edge (default 0.02; '
                         'merge-first research may use 0)')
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
    ap.add_argument('--low-improve', type=int, default=None,
                    help='override low sleeve tick improvement (default 0)')
    ap.add_argument('--settle-cutoff', default='2026-10-27T12:00:00Z')
    ap.add_argument('--resolution-times', default=None,
                    help='JSON condition -> real resolution epoch. When set, '
                         'only winners resolved at/before --settle-cutoff are '
                         'booked as settled (prevents future settlement data).')
    ap.add_argument('--allow-noncausal-settlement', action='store_true',
                    help='legacy diagnostics only: allow a future settle cutoff '
                         'without resolution timestamps')
    ap.add_argument('--max-end', default=None,
                    help='only quote markets whose endDate is at/before this '
                         'instant (research filter for clean OOS windows)')
    ap.add_argument('--book-age', type=float, default=300.0)
    ap.add_argument('--mark-max-age', type=float, default=None,
                    help='maximum book age for a fresh final mark; older books '
                         'are reported as stale and excluded from total '
                         '(default: --book-age)')
    ap.add_argument('--books-file', default='data/tape/books.jsonl')
    ap.add_argument('--empty-books-file', default=None,
                    help='tombstone sidecar; defaults next to --books-file')
    ap.add_argument('--gt-file', default='data/tape/gt.jsonl')
    ap.add_argument('--trades-file', default='data/tape/trades.jsonl')
    ap.add_argument('--pyes-file', default=None,
                    help='weather p_yes ledger; required with --gate.  Use '
                         'the frozen tape copy for research A/B runs')
    ap.add_argument('--settled-file', default='data/settled_cache.json')
    ap.add_argument('--universe-file', default='data/tape/universe.json')
    ap.add_argument('--universe-hist-file',
                    default='data/tape/universe_hist.jsonl')
    ap.add_argument('--universe-old-file', default='data/tape/universe_old.json')
    ap.add_argument('--cycle', type=int, default=30)
    ap.add_argument('--queue-mult', type=float, default=1.0,
                    help='stress multiplier for recorded FIFO depth at the touch')
    ap.add_argument('--mid-hist-mode', choices=('book', 'cycle'), default='cycle',
                    help='3h stability sample clock: cycle boundary (default, '
                         'matches paper/live update_mid_hist) or book timestamp '
                         '(legacy research only)')
    ap.add_argument('--settle-during', dest='settle_during', action='store_true',
                    default=None,
                    help='settle due positions inside the window using the '
                         'resolution-time sidecar (default: on when the sidecar '
                         'is supplied)')
    ap.add_argument('--no-settle-during', dest='settle_during', action='store_false',
                    help='hold all positions to the final cutoff (legacy)')
    ap.add_argument('--settle-grace', type=float, default=3600.0,
                    help='seconds after endDate before a position may settle')
    ap.add_argument('--sweep-dedup', '--print-dedup-ts-cond',
                    dest='print_dedup_ts_cond', action='store_true',
                    help='group raw tape rows into one sweep per '
                         '(wallet, asset, side, second); canonical paper/live '
                         'model. Without it every raw row is an optimistic '
                         'per-print upper bound.')
    ap.add_argument('--paper-arrival-filter', action='store_true',
                    help='drop gt-only sweeps whose fetch batch proves they '
                         'arrived after --print-late-seconds; matching rows '
                         'seen in the real-time trades tape are retained')
    ap.add_argument('--require-arrival-proof', action='store_true',
                    help='conservative lower bound: keep only prints with a '
                         'real-time-feed match or an exact ingest_ts showing '
                         'arrival within --print-late-seconds; unknown '
                         'historical gt arrival times are dropped')
    ap.add_argument('--print-late-seconds', type=float, default=7200.0,
                    help='paper/live late-print cutoff (default 7200s)')
    ap.add_argument('--gate', action='store_true',
                    help='require historical weather p_yes and apply the same '
                         'value/contested-band gate as the live desk')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    if int(a.cycle) < 1:
        raise SystemExit('--cycle must be >= 1')
    if a.gate and not a.pyes_file:
        raise SystemExit('REFUSED: --gate requires an explicit --pyes-file; '
                         'research runs must use the frozen tape ledger')
    if not a.pyes_file:
        a.pyes_file = 'data/weather/pyes_ledger.jsonl'
    pair_cap, fill_min_edge = replay_pair_limits(a.pair_cap,
                                                 a.fill_min_edge)

    start, end = psr.epoch(a.start), psr.epoch(a.end)
    cutoff = psr.epoch(a.settle_cutoff)
    resolution_times = (psr.load_resolution_times(a.resolution_times)
                        if a.resolution_times else None)
    lookahead = psr.settlement_lookahead_error(
        end, cutoff, resolution_times, a.allow_noncausal_settlement)
    if lookahead:
        raise SystemExit('REFUSED: ' + lookahead)
    if resolution_times is None:
        print('WARNING: no --resolution-times; a winner is assumed known once '
              'endDate + --settle-grace <= --settle-cutoff. This is a coarse '
              'causal fallback, not an exact closedTime.', file=sys.stderr)
    max_end = psr.epoch(a.max_end) if a.max_end else None
    tok, vol, tick, ends, keep = psr.load_meta(a.family,
                                                a.universe_hist_file)
    keep = limit_keep(keep, ends, max_end)
    vol_hist = psr.load_vol_history(a.universe_hist_file)
    tick_hist = psr.load_tick_history(a.universe_hist_file)
    allow = None
    if a.allow_file:
        allow = psr.load_allow_conditions(a.allow_file)
        keep &= allow
        print(f'allow-file: {len(allow):,} conditions, matched universe '
              f'{len(keep):,}')
    books = psr.load_books(start, end, keep, mark_cutoff=cutoff,
                           path=a.books_file, empty_path=a.empty_books_file)
    amap = fm.asset_map(paths=(a.universe_file, a.universe_hist_file,
                               a.universe_old_file))
    prints = psr.load_prints(
        start, end, keep, amap, paths=(a.gt_file, a.trades_file),
        paper_arrival_filter=a.paper_arrival_filter,
        print_late_seconds=a.print_late_seconds,
        require_arrival_proof=a.require_arrival_proof)
    pyes = (psr.load_pyes(start, end, keep, path=a.pyes_file)
            if a.gate else None)
    print(f'window {a.start} .. {a.end}: {len(books):,} books, '
          f'{len(prints):,} prints, {len(keep):,} {a.family} conds')
    if a.gate:
        print(f'weather gate: {len(pyes):,} conditions with p_yes, '
              f'{sum(len(v) for v in pyes.values()):,} snapshots')
    if not books or not prints:
        raise SystemExit('no tape coverage for this window')

    configure_replay_from_args(a)

    old_gate = shadow.GATE
    shadow.GATE = a.gate
    try:
        # pair_cap=0.98 matches the combined live fill check
        # (COMBINED_CFG min_edge=0.02).  Low initiation remains 3c where set.
        s = psr.simulate(
            tok, vol, tick, ends, prints, books, amap, start, end, 0.0,
            size=200.0, exposure=a.exposure, pair_cap=pair_cap,
            min_edge=fill_min_edge,
            improve=0, pyes=pyes, gate=a.gate,
            min_leg=0.80, max_leg=a.q_max_leg,
            max_yes_mid=0.70, fav_size=200, fav_size_min=0.80,
            max_event=a.max_event, max_quotes=a.max_quotes,
            ladder=0, ladder_budget=False, queue=True,
            queue_mult=a.queue_mult,
            sticky=True, settle_cutoff=cutoff,
            resolution_times=resolution_times, cycle=a.cycle,
            max_end=max_end,
            book_age=a.book_age, mark_max_age=a.mark_max_age,
            quote_fn=quote_rows,
            print_dedup=a.print_dedup_ts_cond,
            settled_path=a.settled_file, vol_hist=vol_hist,
            tick_hist=tick_hist,
            mid_hist_mode=a.mid_hist_mode,
            settle_during=a.settle_during, settle_grace=a.settle_grace)
    finally:
        shadow.GATE = old_gate

    effective_config = dict(
        q=cfg_view(cs.Q_CFG), low=cfg_view(cs.LOW_CFG),
        combined=cfg_view(cs.COMBINED_CFG),
        priority=list(cs.SLEEVE_ORDER))
    if cs.YES_CFG.get('enabled'):
        effective_config['yes'] = cfg_view(cs.YES_CFG)

    payload = dict(
        name='combined_true_replay',
        start=a.start, end=a.end,
        effective_config=effective_config,
        summary={k: v for k, v in s.items()
                 if k not in ('fill_log', 'settled', 'settle_log')},
        fills=s['fill_log'], settled=s['settled'],
        settle_log=s.get('settle_log') or [],
        config=dict(exposure=a.exposure, max_event=a.max_event,
                    family=a.family,
                    max_quotes=a.max_quotes, q_max_leg=a.q_max_leg,
                    q_min_leg=a.q_min_leg,
                    q_min_hours=a.q_min_hours,
                    q_max_hours=a.q_max_hours,
                    q_pair_at_cap=bool(
                        cs.Q_CFG.get('pair_complete_at_cap')),
                    q_pair_min_edge=cs.Q_CFG.get('pair_complete_min_edge'),
                    q_size=a.q_size, q_base_size=a.q_base_size,
                    q_fav_size=a.q_fav_size,
                    q_fav_size_min=a.q_fav_size_min,
                    q_tail_size=a.q_tail_size,
                    q_tail_size_min=a.q_tail_size_min,
                    q_premium_size=a.q_premium_size,
                    low_pair_at_cap=a.low_pair_at_cap,
                    low_pair_min_edge=a.low_pair_min_edge,
                    low_pair_min_hold_hours=a.low_pair_min_hold_hours,
                    low_pair_cap_fraction=a.low_pair_cap_fraction,
                    low_hedge_max_no=a.low_hedge_max_no,
                    low_allow_single_leg=a.low_allow_single_leg,
                    low_pair_only=a.low_pair_only,
                    low_no_continuation=a.low_no_continuation,
                    low_continuation_max_no=a.low_continuation_max_no,
                    low_continuation_size=a.low_continuation_size,
                    low_no_pair_completion=a.low_no_pair_completion,
                    yes_sleeve=a.yes_sleeve,
                    yes_size=a.yes_size,
                    yes_min_leg=a.yes_min_leg,
                    yes_max_leg=a.yes_max_leg,
                    yes_min_edge=a.yes_min_edge,
                    yes_min_hours=a.yes_min_hours,
                    yes_max_hours=a.yes_max_hours,
                    yes_improve=a.yes_improve,
                    yes_pair_at_cap=bool(
                        cs.YES_CFG.get('pair_complete_at_cap')),
                    yes_pair_min_edge=cs.YES_CFG.get('pair_complete_min_edge'),
                    q_premium_size_min=a.q_premium_size_min,
                    q_improve=a.q_improve, q_no_only=a.q_no_only,
                    low_no_only=a.low_no_only,
                    low_improve=a.low_improve,
                    sleeve_priority=a.sleeve_priority,
                    q_min_edge=cs.Q_CFG.get('min_edge'),
                    low_size=a.low_size, low_min_edge=a.low_min_edge,
                    low_min_leg=a.low_min_leg, low_max_leg=a.low_max_leg,
                    low_min_hours=a.low_min_hours,
                    low_max_hours=a.low_max_hours,
                    settle_cutoff=a.settle_cutoff, max_end=a.max_end,
                    allow_file=a.allow_file,
                    allow_file_sha256=file_sha256(a.allow_file),
                    allow_conditions=(len(allow) if allow is not None else None),
                    resolution_times=a.resolution_times,
                    book_age=a.book_age,
                    mark_max_age=a.mark_max_age,
                    books_file=a.books_file, gt_file=a.gt_file,
                    trades_file=a.trades_file, pyes_file=a.pyes_file,
                    settled_file=a.settled_file,
                    universe_file=a.universe_file,
                    universe_hist_file=a.universe_hist_file,
                    universe_old_file=a.universe_old_file,
                    cycle=a.cycle, pair_cap=pair_cap,
                    fill_min_edge=fill_min_edge, gate=a.gate,
                    queue_mult=a.queue_mult,
                    mid_hist_mode=a.mid_hist_mode,
                    settle_during=bool(a.settle_during if a.settle_during is not None
                                       else resolution_times is not None),
                    settle_grace=a.settle_grace,
                    print_dedup_ts_cond=a.print_dedup_ts_cond,
                    paper_arrival_filter=a.paper_arrival_filter,
                    require_arrival_proof=a.require_arrival_proof,
                    print_late_seconds=a.print_late_seconds,
                    vol24_lookup='causal_universe_hist_at_cycle',
                    vol_history_file=a.universe_hist_file,
                    tick_lookup='causal_universe_hist_at_cycle',
                    tick_history_file=a.universe_hist_file,
                    future_tick_used=False))
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    tmp = a.out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(payload, fh, indent=1, default=list)
        fh.write('\n')
    os.replace(tmp, a.out)
    print(json.dumps(payload['summary'], indent=2, default=list))
    print('wrote', a.out)


if __name__ == '__main__':
    main()
