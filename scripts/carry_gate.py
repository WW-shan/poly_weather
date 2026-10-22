#!/usr/bin/env python3
"""Forward gate for NO-only carry arms.

Pair-making gates require a 40% pair rate, which does not apply to a carry
strategy.  This gate instead requires, after a long enough forward sample:

  realized > 0 ; eq_mkt > 0 ; equity maxDD < 25% of cap ;
  settlement coverage of due positions >= 95%.

The settlement-coverage term is deliberately strict: a carry arm can look
profitable on realized merges/settles while holding a large unresolved book.
Use --min-age 120 for the long-horizon verdict.

Run: python3 scripts/carry_gate.py
"""
import argparse
import collections
import datetime as dt
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)

DEFAULT_DIRS = [
    'data/shadow_h8tier_8090_9095',
    'data/shadow_h8l3f100_8095',
    'data/shadow_h8l3f50_8095',
    'data/shadow_h8l3n_8095',
    'data/shadow_h8l3n_7595',
    'data/shadow_h8l3_7595',
    'data/shadow_h8l3_7595h',
    'data/shadow_h8l3_8095',
    'data/shadow_h8l5_7595',
]


def epoch_iso(iso):
    try:
        return dt.datetime.strptime(iso, '%Y-%m-%dT%H:%M:%SZ').replace(
            tzinfo=dt.timezone.utc).timestamp()
    except Exception:
        return None


def load_events(state_dir):
    path = os.path.join(state_dir, 'events.jsonl')
    out = []
    if not os.path.exists(path):
        return out
    for line in open(path, errors='ignore'):
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out


def settle_coverage(positions, events, now=None, grace=3600):
    """Realized vs still-due settlement cost, excluding future markets."""
    now = now or dt.datetime.now(dt.timezone.utc).timestamp()
    settled_cost = 0.0
    for e in events:
        if e.get('ev') != 'settle':
            continue
        try:
            settled_cost += max(0.0, float(e.get('payout') or 0) -
                                float(e.get('pnl') or 0))
        except Exception:
            pass
    due_open = future_open = 0.0
    for p in positions.values():
        if (float(p.get('yes') or 0) <= 1e-9 and
                float(p.get('no') or 0) <= 1e-9):
            continue
        cost = float(p.get('yes_cost') or 0) + float(p.get('no_cost') or 0)
        end = epoch_iso(p.get('end'))
        if end is None or end + grace <= now:
            due_open += cost
        else:
            future_open += cost
    denom = settled_cost + due_open
    return dict(settled_cost=settled_cost, due_open_cost=due_open,
                future_open_cost=future_open,
                coverage=(settled_cost / denom if denom > 1e-9 else 1.0))


def equity_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\beq_mkt\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def inventory_curve_from_log(lines):
    out = []
    for line in lines:
        m = re.search(r'\binv_sz\s+(-?\d+(?:\.\d+)?)', line)
        if m:
            out.append(float(m.group(1)))
    return out


def configured_cap_from_log(lines):
    for line in lines:
        m = re.search(r'max_exposure\s*=\s*\$?(-?\d+(?:\.\d+)?)', line)
        if m:
            return float(m.group(1))
    return None


def max_drawdown_curve(values):
    peak, dd = -float('inf'), 0.0
    for v in values:
        peak = max(peak, v)
        dd = max(dd, peak - v)
    return dd


def carry_verdict(d, min_age=120.0, maxdd_frac=0.25, min_cov=0.95,
                  min_unit_c=0.0, min_fills=0, min_buy=0.0):
    if d['age'] < min_age:
        return f"WAIT ({d['age']:.1f}h)"
    failed = []
    if d.get('fills', 0) < min_fills:
        failed.append('fills')
    if d.get('buy', 0.0) < min_buy:
        failed.append('buy')
    if d['realized'] <= 0:
        failed.append('real')
    if d['equity'] <= 0:
        failed.append('eq')
    if d['maxdd'] >= d['cap'] * maxdd_frac:
        failed.append('dd')
    if d['coverage'] < min_cov:
        failed.append('cov')
    if float(d.get('unit_c') or 0.0) < min_unit_c:
        failed.append('unit')
    return 'PASS' if not failed else 'FAIL:' + ''.join(failed)


def audit(state_dir, now=None, cap=None):
    state_path = os.path.join(state_dir, 'state.json')
    if not os.path.exists(state_path):
        return None
    st = json.load(open(state_path))
    ev = load_events(state_dir)
    fills = [e for e in ev if e.get('ev') == 'fill']
    buy = sum(float(e.get('size') or 0) * float(e.get('price') or 0)
              for e in fills)
    buy_sh = sum(float(e.get('size') or 0) for e in fills)
    age = (dt.datetime.now(dt.timezone.utc).timestamp() -
           float(st.get('started') or dt.datetime.now(dt.timezone.utc).timestamp())) / 3600.0
    tag = os.path.basename(state_dir)
    if tag.startswith('shadow_'):
        tag = tag[len('shadow_'):]
    log_path = 'logs_shadow_' + tag + '.txt'
    lines, curve = [], []
    if os.path.exists(log_path):
        lines = open(log_path, errors='ignore').readlines()
        curve = equity_curve_from_log(lines)
    log_cap = configured_cap_from_log(lines)
    effective_cap = float(cap if cap is not None else (log_cap or 8000.0))
    positions = st.get('positions') or {}
    cov = settle_coverage(positions, ev, now=now)
    realized = float(st.get('realized') or 0)
    open_cost = sum(float(p.get('yes_cost') or 0) +
                    float(p.get('no_cost') or 0)
                    for p in positions.values())
    return dict(name=os.path.basename(state_dir), age=age, fills=len(fills),
                buy=buy, buy_sh=buy_sh, realized=realized,
                edge_pct=(realized / buy * 100.0 if buy > 1e-9 else 0.0),
                unit_c=(realized / buy_sh * 100.0 if buy_sh > 1e-9 else 0.0),
                equity=float(st.get('eq_mkt') or 0),
                open_cost=open_cost,
                max_inv=max(inventory_curve_from_log(lines), default=0.0),
                maxdd=max_drawdown_curve(curve), cap=effective_cap, **cov)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dirs', nargs='*', default=DEFAULT_DIRS)
    ap.add_argument('--min-age', type=float, default=120.0)
    ap.add_argument('--cap', type=float, default=None,
                    help='override risk cap; default reads max_exposure from each arm log')
    ap.add_argument('--min-unit-c', type=float, default=0.0,
                    help='minimum realized cents per bought share (target long-run '
                         'benchmark is 3.22c; use 4.0 for a stretch/surpass claim)')
    ap.add_argument('--min-fills', type=int, default=0,
                    help='minimum number of forward fills before a verdict (default 0; '
                         'use e.g. 200 for a 120h live gate)')
    ap.add_argument('--min-buy', type=float, default=0.0,
                    help='minimum forward buy notional before a verdict (default 0; '
                         'use e.g. 2000 for a 120h live gate)')
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    print(f"CARRY GATE min_age={a.min_age:.0f}h min_unit={a.min_unit_c:.2f}c "
          f"min_fills={a.min_fills} min_buy=${a.min_buy:,.0f} "
          f"settle_cov>=95% eq>0 realized>0 maxDD<25%")
    print(f"{'arm':24s}{'age_h':>6}{'fills':>7}{'buy$':>9}{'edge%':>7}{'c/sh':>7}"
          f"{'realized':>9}{'eq_mkt':>9}{'maxinv':>8}{'maxDD':>8}"
          f"{'open$':>8} {'cov':>6}  verdict")
    for d in a.dirs:
        s = audit(d, now=now, cap=a.cap)
        if not s:
            print(f"{d:22s}  no state")
            continue
        v = carry_verdict(s, min_age=a.min_age,
                          min_unit_c=a.min_unit_c,
                          min_fills=a.min_fills, min_buy=a.min_buy)
        print(f"{s['name'][:24]:24s}{s['age']:>6.1f}{s['fills']:>7d}"
              f"{s['buy']:>9,.0f}{s['edge_pct']:>7.2f}{s['unit_c']:>7.2f}{s['realized']:>9.2f}"
              f"{s['equity']:>9.2f}{s['max_inv']:>8,.0f}{s['maxdd']:>8.2f}"
              f"{s['open_cost']:>8,.0f} {s['coverage']:>6.1%}  {v}")


if __name__ == '__main__':
    main()
