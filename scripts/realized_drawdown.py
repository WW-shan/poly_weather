#!/usr/bin/env python3
"""Settlement-realized P&L and drawdown for replay payloads.

This metric deliberately ignores open-position marks.  It books a position
only when a definite 0/1 winner exists and its resolution time is at or before
the payload's settlement cutoff.  Missing or future settlements stay in
``unresolved_cost`` and are never treated as wins, losses, or zero P&L.  A
fill timestamped after its market's resolution is rejected as non-causal
instead of being allowed to create a retroactive winner.

Both winning and losing settlements are booked.  A completed merge is also
realized cash, not a mark.  Cashflows sharing a timestamp are netted before
the drawdown curve is updated.  ``realized_maxdd`` is the standard
peak-to-trough drawdown of cumulative realized P&L; it is reported separately
from the maximum loss measured against starting capital.

``aggregate_results`` also reports ``worst_*_maxdd`` and
``worst_*_loss_from_start`` across independent replay windows.  Those fields
are the risk headline for independently funded windows.  The aggregate curve
stitches windows together by resolution timestamp and is diagnostic only; it
is not a continuous account equity path.
"""
import argparse
import collections
import datetime as dt
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, os.path.join(ROOT, 'scripts'))

import pair_shadow_replay as psr
import pmlib


EPS = 1e-9


def _num(value, default=0.0):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _close(a, b, tol=1e-8):
    return abs(_num(a) - _num(b)) <= tol


def _payload_cutoff(payload, override=None):
    if override is not None:
        return float(override)
    raw = (payload.get('config') or {}).get('settle_cutoff')
    if raw is None:
        raise ValueError('payload has no config.settle_cutoff')
    return psr.epoch(raw)


def _payload_times(payload, override=None):
    if override is not None:
        return override
    path = (payload.get('config') or {}).get('resolution_times')
    if not path:
        return {}
    path = os.path.join(ROOT, path) if not os.path.isabs(path) else path
    if not os.path.exists(path):
        raise ValueError(f'missing resolution-times file: {path}')
    return psr.load_resolution_times(path)


def _winner(settled, cond):
    win = (settled or {}).get(cond)
    if win is None:
        win = (settled or {}).get(str(cond).lower())
    return win if psr.definite_winner(win) else None


def _fill_order(fill):
    cycle = fill.get('cycle_ts')
    if cycle is None:
        cycle = fill.get('ts')
    return (
        _num(cycle),
        0 if fill.get('cause') == 'completion' else 1,
        _num(fill.get('ts')),
        str(fill.get('cond') or '').lower(),
        str(fill.get('leg') or '').lower(),
    )


def _curve_stats(events):
    """Peak-to-trough statistics for realized cashflows grouped by timestamp."""
    pnl_by_ts = collections.defaultdict(float)
    for event in events:
        pnl_by_ts[float(event['ts'])] += _num(event.get('pnl'))
    timestamps = sorted(pnl_by_ts)
    cum = peak = maxdd = 0.0
    min_cum = 0.0
    peak_ts = timestamps[0] if timestamps else None
    trough_ts = timestamps[0] if timestamps else None
    for ts in timestamps:
        cum += pnl_by_ts[ts]
        if cum > peak:
            peak = cum
            peak_ts = ts
        if peak - cum > maxdd:
            maxdd = peak - cum
            trough_ts = ts
        min_cum = min(min_cum, cum)
    return dict(peak=peak, min=min_cum, maxdd=maxdd,
                peak_ts=peak_ts, trough_ts=trough_ts)


def summarize_payload(payload, resolution_times=None, cutoff=None):
    """Book only definite, causal final settlements for one payload."""
    cutoff = _payload_cutoff(payload, cutoff)
    resolution_times = _payload_times(payload, resolution_times)
    positions = collections.defaultdict(lambda: dict(
        yes=0.0, no=0.0, yes_cost=0.0, no_cost=0.0))
    events = []
    merged_pairs = 0.0
    merge_pnl = 0.0

    def merge_cond(cond, now):
        nonlocal merged_pairs, merge_pnl
        pos = positions[cond]
        while pos['yes'] > EPS and pos['no'] > EPS:
            size = min(pos['yes'], pos['no'])
            yes_avg = pos['yes_cost'] / pos['yes']
            no_avg = pos['no_cost'] / pos['no']
            pnl = size - size * (yes_avg + no_avg)
            pos['yes'] -= size
            pos['no'] -= size
            pos['yes_cost'] -= size * yes_avg
            pos['no_cost'] -= size * no_avg
            merged_pairs += size
            merge_pnl += pnl
            events.append(dict(
                ts=now, kind='merge', cond=cond, pnl=pnl,
                price=yes_avg + no_avg, size=size))
            if pos['yes'] <= EPS:
                pos['yes'] = pos['yes_cost'] = 0.0
            if pos['no'] <= EPS:
                pos['no'] = pos['no_cost'] = 0.0

    fills = sorted(payload.get('fills') or [], key=_fill_order)
    for fill in fills:
        cond = str(fill.get('cond') or '').lower()
        ts = _num(fill.get('ts'), float('nan'))
        cycle = _num(fill.get('cycle_ts'), ts)
        if not math.isfinite(ts) or ts <= 0.0:
            raise ValueError(
                f'fill has invalid timestamp for {cond}: {fill.get("ts")!r}')
        if ts > cutoff + EPS or cycle > cutoff + EPS:
            raise ValueError(
                f'fill after settlement cutoff for {cond}: '
                f'ts={ts:g} cycle={cycle:g} cutoff={cutoff:g}')
        resolved = resolution_times.get(cond)
        if resolved is not None and (ts > float(resolved) + EPS
                                     or cycle > float(resolved) + EPS):
            raise ValueError(
                f'fill after final resolution for {cond}: '
                f'ts={ts:g} cycle={cycle:g} resolution={float(resolved):g}')

    groups = collections.OrderedDict()
    for fill in fills:
        cycle = fill.get('cycle_ts')
        if cycle is None:
            cycle = fill.get('ts')
        key = _num(cycle)
        groups.setdefault(key, []).append(fill)

    def apply_fill(fill):
        side = str(fill.get('side') or 'BUY').upper()
        if side != 'BUY':
            raise ValueError(
                f"unsupported fill side {side!r}; this replay accountant "
                "only books BUY fills")
        cond = str(fill.get('cond') or '').lower()
        leg = str(fill.get('leg') or '').lower()
        if not cond or leg not in ('yes', 'no'):
            raise ValueError(f'invalid fill condition/leg: {cond!r}/{leg!r}')
        size = _num(fill.get('size'))
        price = _num(fill.get('price'))
        if size <= EPS or price < 0.0 or price > 1.0:
            raise ValueError(
                f'invalid fill size/price for {cond}: {size!r}/{price!r}')
        pos = positions[cond]
        pos[leg] += size
        pos[leg + '_cost'] += size * price
        return cond

    def merge_all(now, conds=None):
        if conds is None:
            conds = list(positions)
        for cond in conds:
            merge_cond(cond, now)

    for cycle, group in groups.items():
        completions = [f for f in group if f.get('cause') == 'completion']
        makers = [f for f in group if f.get('cause') != 'completion']
        if completions:
            touched = {c for c in (apply_fill(f) for f in completions) if c}
            merge_all(cycle, touched)
        if makers:
            touched = {c for c in (apply_fill(f) for f in makers) if c}
            merge_all(cycle, touched)

    settle_pnl = 0.0
    settled_cost = 0.0
    unresolved_cost = 0.0
    unresolved = []
    wins = losses = flats = 0
    gross_wins = gross_losses = 0.0
    worst = None
    settled = payload.get('settled') or {}
    for cond, pos in positions.items():
        if pos['yes'] <= EPS and pos['no'] <= EPS:
            continue
        cost = pos['yes_cost'] + pos['no_cost']
        win = _winner(settled, cond)
        resolved = resolution_times.get(cond)
        reason = None
        if win is None:
            reason = 'missing_winner'
        elif resolved is None:
            reason = 'missing_resolution_time'
        elif float(resolved) > cutoff + 1e-9:
            reason = 'resolution_after_cutoff'
        if reason is not None:
            unresolved_cost += cost
            unresolved.append(dict(
                cond=cond, reason=reason, cost=cost,
                resolution_ts=resolved,
                yes=pos['yes'], no=pos['no']))
            continue
        payout = pos['yes'] if win.get('yes') else pos['no']
        pnl = payout - cost
        settled_cost += cost
        settle_pnl += pnl
        if pnl > EPS:
            wins += 1
            gross_wins += pnl
        elif pnl < -EPS:
            losses += 1
            gross_losses += pnl
        else:
            flats += 1
        if worst is None or pnl < worst['pnl']:
            worst = dict(cond=cond, pnl=pnl, payout=payout, cost=cost,
                         resolution_ts=float(resolved),
                         winner_yes=bool(win.get('yes')),
                         yes=pos['yes'], no=pos['no'])
        events.append(dict(
            ts=float(resolved), kind='settle', cond=cond, pnl=pnl,
            payout=payout, cost=cost, winner_yes=bool(win.get('yes')),
            yes=pos['yes'], no=pos['no']))

    events.sort(key=lambda e: (e['ts'], 0 if e['kind'] == 'merge' else 1,
                               e['cond']))
    curve = _curve_stats(events)
    settlement_curve = _curve_stats(
        [event for event in events if event['kind'] == 'settle'])

    residual_cost = settled_cost + unresolved_cost
    coverage = (settled_cost / residual_cost if residual_cost > EPS else 1.0)
    summary = payload.get('summary') or {}
    declared = dict(
        realized_total=_num(summary.get('realized_total')),
        merge_pnl=_num(summary.get('merge_pnl')),
        settle_pnl=_num(summary.get('settle_pnl')),
        unresolved_cost=_num(summary.get('unresolved_cost')),
        settlement_coverage=_num(summary.get('settlement_coverage'), 0.0),
    )
    computed = dict(
        realized_total=merge_pnl + settle_pnl,
        merge_pnl=merge_pnl,
        settle_pnl=settle_pnl,
        unresolved_cost=unresolved_cost,
        settlement_coverage=coverage,
    )
    mismatch = {
        key: dict(computed=computed[key], declared=declared[key])
        for key in computed
        if not _close(computed[key], declared[key])
        and not (key == 'settlement_coverage'
                 and abs(computed[key] - declared[key]) <= 1e-9)
    }
    exposure = _num((payload.get('config') or {}).get('exposure'))
    return dict(
        name=payload.get('name'), start=payload.get('start'),
        end=payload.get('end'), cutoff=cutoff, exposure=exposure,
        fills=len(payload.get('fills') or []),
        events=events, merged_pairs=merged_pairs,
        merge_pnl=merge_pnl, settle_pnl=settle_pnl,
        realized_total=merge_pnl + settle_pnl,
        settled_cost=settled_cost, unresolved_cost=unresolved_cost,
        settlement_coverage=coverage, unresolved=unresolved,
        settlement_wins=wins, settlement_losses=losses,
        settlement_flats=flats, gross_settlement_wins=gross_wins,
        gross_settlement_losses=gross_losses,
        worst_settlement=worst,
        realized_peak=curve['peak'], realized_min=curve['min'],
        realized_maxdd=curve['maxdd'], peak_ts=curve['peak_ts'],
        trough_ts=curve['trough_ts'],
        realized_maxdd_frac=(curve['maxdd'] / exposure
                             if exposure > EPS else None),
        realized_loss_from_start=max(0.0, -curve['min']),
        settlement_peak=settlement_curve['peak'],
        settlement_min=settlement_curve['min'],
        settlement_maxdd=settlement_curve['maxdd'],
        settlement_peak_ts=settlement_curve['peak_ts'],
        settlement_trough_ts=settlement_curve['trough_ts'],
        settlement_maxdd_frac=(settlement_curve['maxdd'] / exposure
                               if exposure > EPS else None),
        settlement_loss_from_start=max(0.0, -settlement_curve['min']),
        summary_match=not mismatch, summary_mismatch=mismatch,
    )


def aggregate_results(results):
    events = [event for result in results for event in result['events']]
    events.sort(key=lambda e: (e['ts'], 0 if e['kind'] == 'merge' else 1,
                               e['cond']))
    curve = _curve_stats(events)
    settlement_curve = _curve_stats(
        [event for event in events if event['kind'] == 'settle'])
    exposure = max((result.get('exposure') or 0.0) for result in results)

    def worst_window(key):
        rows = [(float(result[key]), result) for result in results
                if result.get(key) is not None]
        if not rows:
            return None, None
        value, result = max(rows, key=lambda row: row[0])
        return value, dict(start=result.get('start'), end=result.get('end'),
                           path=result.get('path'))

    worst_realized_dd, worst_realized_dd_window = worst_window(
        'realized_maxdd')
    worst_settlement_dd, worst_settlement_dd_window = worst_window(
        'settlement_maxdd')
    worst_realized_loss, worst_realized_loss_window = worst_window(
        'realized_loss_from_start')
    worst_settlement_loss, worst_settlement_loss_window = worst_window(
        'settlement_loss_from_start')
    return dict(
        windows=len(results),
        realized_total=sum(result['realized_total'] for result in results),
        merge_pnl=sum(result['merge_pnl'] for result in results),
        settle_pnl=sum(result['settle_pnl'] for result in results),
        settled_cost=sum(result['settled_cost'] for result in results),
        unresolved_cost=sum(result['unresolved_cost'] for result in results),
        settlement_wins=sum(result['settlement_wins'] for result in results),
        settlement_losses=sum(result['settlement_losses'] for result in results),
        settlement_flats=sum(result['settlement_flats'] for result in results),
        gross_settlement_wins=sum(result['gross_settlement_wins'] for result in results),
        gross_settlement_losses=sum(result['gross_settlement_losses'] for result in results),
        realized_peak=curve['peak'], realized_min=curve['min'],
        realized_maxdd=curve['maxdd'], peak_ts=curve['peak_ts'],
        trough_ts=curve['trough_ts'],
        realized_maxdd_frac=(curve['maxdd'] / exposure
                             if exposure > EPS else None),
        realized_loss_from_start=max(0.0, -curve['min']),
        settlement_peak=settlement_curve['peak'],
        settlement_min=settlement_curve['min'],
        settlement_maxdd=settlement_curve['maxdd'],
        settlement_peak_ts=settlement_curve['peak_ts'],
        settlement_trough_ts=settlement_curve['trough_ts'],
        settlement_maxdd_frac=(settlement_curve['maxdd'] / exposure
                               if exposure > EPS else None),
        settlement_loss_from_start=max(0.0, -settlement_curve['min']),
        exposure=exposure,
        worst_realized_maxdd=worst_realized_dd,
        worst_realized_maxdd_window=worst_realized_dd_window,
        worst_settlement_maxdd=worst_settlement_dd,
        worst_settlement_maxdd_window=worst_settlement_dd_window,
        worst_realized_loss_from_start=worst_realized_loss,
        worst_realized_loss_from_start_window=worst_realized_loss_window,
        worst_settlement_loss_from_start=worst_settlement_loss,
        worst_settlement_loss_from_start_window=worst_settlement_loss_window,
        negative_windows=sum(1 for result in results
                             if result['realized_total'] < -EPS),
        flat_windows=sum(1 for result in results
                         if abs(result['realized_total']) <= EPS),
        summary_match=all(result['summary_match'] for result in results),
        per_window=[
            dict(name=result['name'], start=result['start'], end=result['end'],
                 path=result.get('path'),
                 realized_total=result['realized_total'],
                 realized_maxdd=result['realized_maxdd'],
                 settlement_wins=result['settlement_wins'],
                 settlement_losses=result['settlement_losses'],
                 gross_settlement_wins=result['gross_settlement_wins'],
                 gross_settlement_losses=result['gross_settlement_losses'],
                 realized_loss_from_start=result['realized_loss_from_start'],
                 settlement_maxdd=result['settlement_maxdd'],
                 settlement_loss_from_start=result['settlement_loss_from_start'],
                 unresolved_cost=result['unresolved_cost'],
                 summary_match=result['summary_match'])
            for result in results
        ],
    )


def _iso(ts):
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).isoformat()


def _public(result):
    out = {k: v for k, v in result.items() if k != 'events'}
    for key in ('peak_ts', 'trough_ts'):
        out[key] = _iso(out.get(key))
    if out.get('worst_settlement'):
        out['worst_settlement'] = dict(out['worst_settlement'])
        out['worst_settlement']['resolution_ts'] = _iso(
            out['worst_settlement']['resolution_ts'])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument('payloads', nargs='+')
    ap.add_argument('--resolution-times',
                    help='override one sidecar for every payload')
    ap.add_argument('--settle-cutoff', type=float,
                    help='override epoch cutoff for every payload')
    ap.add_argument('--json-out')
    args = ap.parse_args(argv)
    times = None
    if args.resolution_times:
        times = psr.load_resolution_times(args.resolution_times)
    results = []
    for path in args.payloads:
        payload = pmlib.load_json_strict(path)
        result = summarize_payload(payload, times, args.settle_cutoff)
        result['path'] = path
        results.append(result)
    aggregate = aggregate_results(results)
    out = dict(payloads=[_public(result) for result in results],
               aggregate=aggregate)
    if args.json_out:
        with open(args.json_out, 'w', encoding='utf-8') as fh:
            json.dump(out, fh, indent=1, default=str)
            fh.write('\n')
    print(json.dumps(_public(aggregate), indent=1, default=str))
    return 0 if aggregate['summary_match'] else 1


if __name__ == '__main__':
    sys.exit(main())
