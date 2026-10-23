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
outcome cache is authoritative; target_closed curPrice is only a fallback for
conditions not yet present there.  This makes the accounting reproducible and
keeps unrealized marks out of the realized total.

Run:
  python3 scripts/target_activity_econ.py \
    --glob 'data/activity_windows/2026-10-1[4-9]_24h.jsonl'
"""
import argparse
import collections
import glob
import json
import os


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
            # A closed YES at 1 / 0 is the final outcome.  Intermediate marks
            # are deliberately not treated as settlement.
            if legs['yes'] >= 0.95:
                out[cond] = (True, 'closed_price')
            elif legs['yes'] <= 0.05:
                out[cond] = (False, 'closed_price')
        elif 'no' in legs:
            if legs['no'] >= 0.95:
                out[cond] = (False, 'closed_price')
            elif legs['no'] <= 0.05:
                out[cond] = (True, 'closed_price')
    return out


def empty_activity():
    return dict(yes_sh=0.0, yes_cost=0.0, no_sh=0.0, no_cost=0.0,
                merge_sh=0.0)


def load_window(path):
    """Aggregate one activity-window JSONL by condition."""
    by_cond = collections.defaultdict(empty_activity)
    n_rows = 0
    for line in open(path):
        try:
            row = json.loads(line)
        except Exception:
            continue
        n_rows += 1
        cond = row.get('conditionId')
        if not cond:
            continue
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
    return dict(by_cond=by_cond, n_rows=n_rows, path=path)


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
    per_window = []
    for path in files:
        window = load_window(path)
        agg, missing = decompose(window['by_cond'], outcomes)
        print_result(os.path.basename(path), agg, missing)
        per_window.append(dict(path=path, agg=dict(agg), missing=len(missing)))
        for cond, row in window['by_cond'].items():
            dst = all_activity[cond]
            for key in dst:
                dst[key] += row[key]

    total, missing = decompose(all_activity, outcomes)
    print_result('TOTAL (deduplicated by condition)', total, missing)
    closed_pnl, closed_rows = closed_realized(a.closed, set(all_activity))
    print(f"closed rows for the same conditions: {closed_rows:,}  "
          f"realized=${closed_pnl:+,.0f} (includes merge proceeds; not a "
          f"directional leg edge)")

    if a.json:
        payload = dict(files=files, per_window=per_window,
                       total=dict(total), missing_total=len(missing),
                       closed_rows=closed_rows, closed_realized=closed_pnl)
        with open(a.json, 'w') as fh:
            json.dump(payload, fh, indent=1)
        print(f'-> {a.json}')


if __name__ == '__main__':
    main()
