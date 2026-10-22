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


def max_drawdown_curve(values):
    peak, dd = -float('inf'), 0.0
    for v in values:
        peak = max(peak, v)
        dd = max(dd, peak - v)
    return dd


def carry_verdict(d, min_age=120.0, maxdd_frac=0.25, min_cov=0.95):
    if d['age'] < min_age:
        return f"WAIT ({d['age']:.1f}h)"
    failed = []
    if d['realized'] <= 0:
        failed.append('real')
    if d['equity'] <= 0:
        failed.append('eq')
    if d['maxdd'] >= d['cap'] * maxdd_frac:
        failed.append('dd')
    if d['coverage'] < min_cov:
        failed.append('cov')
    return 'PASS' if not failed else 'FAIL:' + ''.join(failed)


def audit(state_dir, now=None, cap=8000.0):
    state_path = os.path.join(state_dir, 'state.json')
    if not os.path.exists(state_path):
        return None
    st = json.load(open(state_path))
    ev = load_events(state_dir)
    fills = [e for e in ev if e.get('ev') == 'fill']
    buy = sum(float(e.get('size') or 0) * float(e.get('price') or 0)
              for e in fills)
    age = (dt.datetime.now(dt.timezone.utc).timestamp() -
           float(st.get('started') or dt.datetime.now(dt.timezone.utc).timestamp())) / 3600.0
    tag = os.path.basename(state_dir)
    if tag.startswith('shadow_'):
        tag = tag[len('shadow_'):]
    log_path = 'logs_shadow_' + tag + '.txt'
    curve = []
    if os.path.exists(log_path):
        curve = equity_curve_from_log(open(log_path, errors='ignore'))
    positions = st.get('positions') or {}
    cov = settle_coverage(positions, ev, now=now)
    return dict(name=os.path.basename(state_dir), age=age, fills=len(fills),
                buy=buy, realized=float(st.get('realized') or 0),
                equity=float(st.get('eq_mkt') or 0),
                open_cost=sum(float(p.get('yes_cost') or 0) +
                              float(p.get('no_cost') or 0)
                              for p in positions.values()),
                maxdd=max_drawdown_curve(curve), cap=cap, **cov)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('dirs', nargs='*', default=DEFAULT_DIRS)
    ap.add_argument('--min-age', type=float, default=120.0)
    ap.add_argument('--cap', type=float, default=8000.0)
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    print(f"CARRY GATE min_age={a.min_age:.0f}h cap=${a.cap:,.0f} "
          f"settle_cov>=95% eq>0 realized>0 maxDD<25%")
    print(f"{'arm':22s}{'age_h':>6}{'fills':>7}{'buy$':>9}{'realized':>9}"
          f"{'eq_mkt':>9}{'maxDD':>8}{'open$':>8}{'due$':>7}{'cov':>7}  verdict")
    for d in a.dirs:
        s = audit(d, now=now, cap=a.cap)
        if not s:
            print(f"{d:22s}  no state")
            continue
        v = carry_verdict(s, min_age=a.min_age)
        print(f"{s['name'][:22]:22s}{s['age']:>6.1f}{s['fills']:>7d}"
              f"{s['buy']:>9,.0f}{s['realized']:>9.2f}{s['equity']:>9.2f}"
              f"{s['maxdd']:>8.2f}{s['open_cost']:>8,.0f}"
              f"{s['due_open_cost']:>7,.0f}{s['coverage']:>6.1%}  {v}")


if __name__ == '__main__':
    main()
