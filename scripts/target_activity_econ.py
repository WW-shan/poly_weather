#!/usr/bin/env python3
"""Reconstruct the target's activity P&L without residual-leg selection bias.

The closed-positions endpoint reports per-leg realized P&L.  That number is
useful for reconciliation, but it cannot be used to infer a directional YES
edge: when a YES and NO are merged, the merge proceeds are attributed to the
closed leg, not counted as a separate pair-lock cash flow.  Grouping those
rows by YES entry price therefore mixes merge profit into the YES "edge".

This script starts from activity prints instead:

  buy cost       = sum(price * size) by condition and side
  merge cash     = matched YES/NO sets * $1
  residual payout = remaining YES/NO shares * final outcome
  activity P&L   = merge cash + residual payout - buy cost

It decomposes activity P&L into pair lock, residual YES, and residual NO.  The
outcome cache is authoritative; target_closed is only a fallback when its
curPrice is exactly 0/1.  Near-0/1 marks are not final outcomes.  This makes
the accounting reproducible and keeps unrealized marks out of the total.

Run:
  python3 scripts/target_activity_econ.py \
    --glob 'data/activity_windows/2026-10-1[4-9]_24h.jsonl'
"""
import argparse
import collections
import glob
import json
import os
import re


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def _f(x, default=0.0):
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


def load_outcomes(settled_path='data/settled_cache.json',
                  closed_path='data/target_closed.jsonl'):
    """condition -> (yes_won, source).  Falls back to final curPrice."""
    out = {}
    if os.path.exists(settled_path):
        raw = json.load(open(settled_path))
        for cond, row in raw.items():
            if isinstance(row, dict) and row.get('yes') is not None:
                out[cond] = (bool(row['yes']), 'settled')

    fallback = {}
    if os.path.exists(closed_path):
        for line in open(closed_path):
            try:
                row = json.loads(line)
            except Exception:
                continue
            cond = row.get('conditionId')
            if not cond:
                continue
            side = (row.get('outcome') or '').lower()
            if side not in ('yes', 'no'):
                continue
            fallback.setdefault(cond, {})[side] = _f(row.get('curPrice'))

    for cond, legs in fallback.items():
        if cond in out:
            continue
        if 'yes' in legs:
            # Only exact final prices are settlement.  A closed-position row
            # can still carry a live mark (e.g. 0.95), which is not a winner.
            if legs['yes'] == 1.0:
                out[cond] = (True, 'closed_exact')
            elif legs['yes'] == 0.0:
                out[cond] = (False, 'closed_exact')
        elif 'no' in legs:
            if legs['no'] == 1.0:
                out[cond] = (False, 'closed_exact')
            elif legs['no'] == 0.0:
                out[cond] = (True, 'closed_exact')
    return out


def empty_activity():
    return dict(yes_sh=0.0, yes_cost=0.0, no_sh=0.0, no_cost=0.0,
                merge_sh=0.0)


def activity_row_key(row):
    return (row.get('transactionHash'), row.get('timestamp'), row.get('type'),
            row.get('asset'), row.get('size'), row.get('price'),
            row.get('conditionId'), row.get('side'))


def load_window(path, seen=None):
    """Aggregate one activity-window JSONL by condition.

    Adjacent 24h fetch windows include their shared 12:00:00Z endpoint.  Pass
    the same ``seen`` set across files to count a boundary row exactly once.
    """
    by_cond = collections.defaultdict(empty_activity)
    events = {}
    n_rows = 0
    for line in open(path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if seen is not None:
            key = activity_row_key(row)
            if key in seen:
                continue
            seen.add(key)
        n_rows += 1
        cond = row.get('conditionId')
        if not cond:
            continue
        events.setdefault(cond, row.get('eventSlug') or row.get('title') or cond)
        typ = row.get('type')
        if typ == 'TRADE' and row.get('side') == 'BUY':
            side = (row.get('outcome') or '').lower()
            px, size = _f(row.get('price')), _f(row.get('size'))
            if side == 'yes' and size > 0:
                by_cond[cond]['yes_sh'] += size
                by_cond[cond]['yes_cost'] += size * px
            elif side == 'no' and size > 0:
                by_cond[cond]['no_sh'] += size
                by_cond[cond]['no_cost'] += size * px
        elif typ == 'MERGE':
            by_cond[cond]['merge_sh'] += _f(row.get('size'))
    return dict(by_cond=by_cond, events=events, n_rows=n_rows, path=path)


def decompose(activity, outcomes):
    """Return pair-lock / residual-YES / residual-NO / total P&L.

    MERGE size is capped at min(yes_sh, no_sh).  This prevents a malformed or
    partial activity window from creating negative residual inventory.
    """
    agg = collections.Counter()
    missing = []
    for cond, row in activity.items():
        outcome = outcomes.get(cond)
        if outcome is None:
            missing.append(cond)
            agg['missing_conditions'] += 1
            agg['missing_buy_sh'] += row['yes_sh'] + row['no_sh']
            agg['missing_buy_cost'] += row['yes_cost'] + row['no_cost']
            continue
        yes_won = bool(outcome[0])
        yes_sh, no_sh = row['yes_sh'], row['no_sh']
        yes_avg = row['yes_cost'] / yes_sh if yes_sh else 0.0
        no_avg = row['no_cost'] / no_sh if no_sh else 0.0
        merged = min(row['merge_sh'], yes_sh, no_sh)
        resid_yes = yes_sh - merged
        resid_no = no_sh - merged

        lock = merged * (1.0 - yes_avg - no_avg)
        resid_yes_pnl = resid_yes * ((1.0 if yes_won else 0.0) - yes_avg)
        resid_no_pnl = resid_no * ((0.0 if yes_won else 1.0) - no_avg)

        agg['conditions'] += 1
        agg['buy_sh'] += yes_sh + no_sh
        agg['buy_cost'] += row['yes_cost'] + row['no_cost']
        agg['yes_sh'] += yes_sh
        agg['no_sh'] += no_sh
        agg['merge_sh'] += merged
        agg['resid_yes_sh'] += resid_yes
        agg['resid_no_sh'] += resid_no
        agg['pair_lock'] += lock
        agg['resid_yes'] += resid_yes_pnl
        agg['resid_no'] += resid_no_pnl

    agg['total'] = agg['pair_lock'] + agg['resid_yes'] + agg['resid_no']
    agg['unit_c'] = (agg['total'] / agg['buy_sh'] * 100.0
                     if agg['buy_sh'] else 0.0)
    return agg, missing


def unresolved_event_bounds(activity, outcomes, events):
    """Bound unresolved P&L under one-YES-per-event exclusivity.

    For each temperature event exactly one bucket resolves YES and every other
    bucket resolves NO.  The two admissible extremes are therefore: a YES
    winner outside the unresolved set (all unresolved residual NO shares pay),
    or one unresolved bucket wins YES.  Conversion is value-neutral under
    every outcome, so this bound also covers converted adjacent-NO inventory.

    This is an accounting range, not a mark-to-market estimate.  It deliberately
    does not choose a winner for unresolved conditions.
    """
    known = {cond: row for cond, row in activity.items() if cond in outcomes}
    known_agg, _ = decompose(known, outcomes)
    missing = [cond for cond in activity if cond not in outcomes]
    by_event = collections.defaultdict(list)
    for cond in missing:
        row = activity[cond]
        yes_sh, no_sh = row['yes_sh'], row['no_sh']
        yes_avg = row['yes_cost'] / yes_sh if yes_sh else 0.0
        no_avg = row['no_cost'] / no_sh if no_sh else 0.0
        merged = min(row['merge_sh'], yes_sh, no_sh)
        resid_yes, resid_no = yes_sh - merged, no_sh - merged
        fixed = (merged * (1.0 - yes_avg - no_avg)
                 - resid_yes * yes_avg - resid_no * no_avg)
        by_event[events.get(cond) or cond].append(
            dict(cond=cond, fixed=fixed, resid_yes=resid_yes,
                 resid_no=resid_no))

    lower = upper = known_agg['total']
    for rows in by_event.values():
        common = (sum(x['fixed'] for x in rows)
                  + sum(x['resid_no'] for x in rows))
        deltas = [x['resid_yes'] - x['resid_no'] for x in rows]
        lower += common + min([0.0] + deltas)
        upper += common + max([0.0] + deltas)
    missing_shares = sum(activity[c]['yes_sh'] + activity[c]['no_sh']
                         for c in missing)
    missing_cost = sum(activity[c]['yes_cost'] + activity[c]['no_cost']
                       for c in missing)
    return dict(known_total=known_agg['total'], lower=lower, upper=upper,
                known_conditions=known_agg['conditions'],
                missing_conditions=len(missing),
                missing_shares=missing_shares,
                missing_cost=missing_cost,
                events=len(by_event))


def _condition_pnl(row, outcome):
    yes_won = bool(outcome[0])
    yes_sh, no_sh = row['yes_sh'], row['no_sh']
    yes_avg = row['yes_cost'] / yes_sh if yes_sh else 0.0
    no_avg = row['no_cost'] / no_sh if no_sh else 0.0
    merged = min(row['merge_sh'], yes_sh, no_sh)
    resid_yes, resid_no = yes_sh - merged, no_sh - merged
    return (merged * (1.0 - yes_avg - no_avg)
            + resid_yes * ((1.0 if yes_won else 0.0) - yes_avg)
            + resid_no * ((0.0 if yes_won else 1.0) - no_avg))


def group_summary(activity, outcomes, events):
    """Condition-level P&L grouped by city-date event and city."""
    event_pnl = collections.defaultdict(float)
    city_pnl = collections.defaultdict(float)
    total = 0.0
    n = 0
    pattern = re.compile(
        r'^(?:highest|lowest)-temperature-in-(.+?)-on-[a-z]+-\d+-\d{4}$')
    for cond, row in activity.items():
        outcome = outcomes.get(cond)
        if outcome is None:
            continue
        pnl = _condition_pnl(row, outcome)
        event = events.get(cond) or cond
        match = pattern.match(event)
        city = match.group(1) if match else '?'
        event_pnl[event] += pnl
        city_pnl[city] += pnl
        total += pnl
        n += 1
    top_events = sorted(event_pnl.items(), key=lambda item: -item[1])
    top_cities = sorted(city_pnl.items(), key=lambda item: -item[1])
    top1 = sum(v for _, v in top_events[:1])
    top5 = sum(v for _, v in top_events[:5])
    return dict(
        conditions=n, total=total, events=len(event_pnl),
        positive_events=sum(v > 0 for v in event_pnl.values()),
        negative_events=sum(v < 0 for v in event_pnl.values()),
        top1_event=top1, top5_events=top5,
        top1_share=(top1 / total if total else 0.0),
        top5_share=(top5 / total if total else 0.0),
        cities=len(city_pnl),
        positive_cities=sum(v > 0 for v in city_pnl.values()),
        top5_cities=sum(v for _, v in top_cities[:5]),
        top5_city_share=(sum(v for _, v in top_cities[:5]) / total
                         if total else 0.0),
        event_pnl=dict(event_pnl), city_pnl=dict(city_pnl))


def closed_realized(closed_path, conds=None, date_lo=None, date_hi=None):
    total = 0.0
    rows = 0
    if not os.path.exists(closed_path):
        return total, rows
    for line in open(closed_path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        if conds is not None and row.get('conditionId') not in conds:
            continue
        end = (row.get('endDate') or '')[:10]
        if date_lo and end < date_lo:
            continue
        if date_hi and end > date_hi:
            continue
        total += _f(row.get('realizedPnl'))
        rows += 1
    return total, rows


def print_result(name, agg, missing):
    covered = agg['buy_cost'] / (agg['buy_cost'] + agg['missing_buy_cost']) \
        if (agg['buy_cost'] + agg['missing_buy_cost']) else 0.0
    print(f"\n== {name} ==")
    print(f"conditions={agg['conditions']:,} unresolved={len(missing):,} "
          f"buy_shares={agg['buy_sh']:,.0f} buy_cost=${agg['buy_cost']:,.0f} "
          f"covered={covered:.1%}")
    if missing:
        print(f"unresolved buy_cost=${agg['missing_buy_cost']:,.0f} "
              f"shares={agg['missing_buy_sh']:,.0f} (excluded, not marked)")
    print(f"merged={agg['merge_sh']:,.0f}sh  residual YES/NO="
          f"{agg['resid_yes_sh']:,.0f}/{agg['resid_no_sh']:,.0f}sh")
    print(f"pair_lock=${agg['pair_lock']:+,.0f}  "
          f"resid_yes=${agg['resid_yes']:+,.0f}  "
          f"resid_no=${agg['resid_no']:+,.0f}  "
          f"total=${agg['total']:+,.0f}  unit={agg['unit_c']:+.2f}c/sh")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', action='append', default=None,
                    help='activity JSONL glob; repeat for disjoint window sets')
    ap.add_argument('--settled', default='data/settled_cache.json')
    ap.add_argument('--closed', default='data/target_closed.jsonl')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()

    outcomes = load_outcomes(a.settled, a.closed)
    patterns = a.glob or ['data/activity_windows/*_24h.jsonl']
    files = []
    for pattern in patterns:
        files.extend(glob.glob(pattern))
    files = sorted({p for p in files if os.path.getsize(p) > 0})
    if not files:
        raise SystemExit(f'no non-empty activity windows match {a.glob!r}')

    all_activity = collections.defaultdict(empty_activity)
    all_events = {}
    per_window = []
    seen_rows = set()
    for path in files:
        window = load_window(path, seen=seen_rows)
        agg, missing = decompose(window['by_cond'], outcomes)
        print_result(os.path.basename(path), agg, missing)
        per_window.append(dict(path=path, agg=dict(agg), missing=len(missing)))
        for cond, row in window['by_cond'].items():
            dst = all_activity[cond]
            for key in dst:
                dst[key] += row[key]
            all_events.setdefault(cond, window['events'][cond])

    total, missing = decompose(all_activity, outcomes)
    bounds = unresolved_event_bounds(all_activity, outcomes, all_events)
    groups = group_summary(all_activity, outcomes, all_events)
    print_result('TOTAL (deduplicated by condition)', total, missing)
    if missing:
        print(f"unresolved event bounds=${bounds['lower']:+,.0f} .. "
              f"${bounds['upper']:+,.0f} (one YES per event; not a mark)")
    print(f"events={groups['events']:,} positive={groups['positive_events']:,} "
          f"top1=${groups['top1_event']:,.0f} top5=${groups['top5_events']:,.0f} "
          f"cities+={groups['positive_cities']}/{groups['cities']}")
    closed_pnl, closed_rows = closed_realized(a.closed, set(all_activity))
    print(f"closed rows for the same conditions: {closed_rows:,}  "
          f"realized=${closed_pnl:+,.0f} (includes merge proceeds; not a "
          f"directional leg edge)")

    if a.json:
        payload = dict(files=files, per_window=per_window,
                       total=dict(total), missing_total=len(missing),
                       bounds=bounds,
                       groups=groups,
                       closed_rows=closed_rows, closed_realized=closed_pnl)
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print(f'-> {a.json}')


if __name__ == '__main__':
    main()
