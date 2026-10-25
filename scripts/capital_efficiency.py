#!/usr/bin/env python3
"""Capital efficiency of the two shadow arms (FINDINGS §65).

The A/B verdict so far is stated in absolute dollars (realized), which ignores
how much capital each arm tied up to earn it -- the number that matters once the
desk runs on a real, finite balance.

Everything here is reconstructed from the event log alone (fills/complete add
inventory cost, merges/settles/flatten release it), so it needs no state
snapshots:

  inventory cost(t)   piecewise constant; time-weighted average over the epoch
  turnover            total fill notional / average inventory cost
  return              realized / average inventory cost (per the measured epoch)
  holding time        Little's law W = L / lambda: average inventory (shares)
                      divided by the fill rate (shares/hour)
  cash-out window     time from t0 until realized >= first cost of the epoch
                      (how long the arm is net-underwater before it pays back)

Run: python3 scripts/capital_efficiency.py [--dirs data/shadow data/shadow_vg]
"""
import os, sys, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load_events(state_dir):
    out = []
    p = os.path.join(state_dir, 'events.jsonl')
    if not os.path.exists(p):
        return out
    for line in open(p):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get('ev') in ('fill', 'complete', 'merge', 'flatten', 'settle') and 'ts' in e:
            out.append(e)
    out.sort(key=lambda e: e['ts'])
    return out


def series(state_dir):
    """(t0, t1, samples, totals) where samples = [(ts, inv_cost, shares)]."""
    ev = load_events(state_dir)
    if not ev:
        return None
    cost = shares = 0.0
    realized = 0.0
    fill_notional = fill_shares = 0.0
    samples = []
    for e in ev:
        if e['ev'] == 'fill':
            c = e['size'] * e['price']
            cost += c; shares += e['size']
            fill_notional += c; fill_shares += e['size']
        elif e['ev'] == 'complete':
            c = e['size'] * e['price']
            cost += c; shares += e['size']
            fill_notional += c; fill_shares += e['size']
        elif e['ev'] == 'flatten':
            qty = e['size']
            avg = e.get('avg', 0.0)
            cost -= avg * qty
            shares -= qty
            realized += e.get('pnl', 0.0)
        elif e['ev'] == 'merge':
            m = e['size']
            cost -= m * (e.get('yes_avg', 0.0) + e.get('no_avg', 0.0))
            shares -= 2 * m
            realized += e.get('gain', 0.0)
        elif e['ev'] == 'settle':               # everything in that market leaves
            cost -= e.get('payout', 0.0) - e.get('pnl', 0.0)
            shares -= e.get('yes', 0.0) + e.get('no', 0.0)
            realized += e.get('pnl', 0.0)
        else:
            continue
        samples.append((e['ts'], max(cost, 0.0), max(shares, 0.0), realized))
    return samples, fill_notional, fill_shares


def twa(samples, t_from=None):
    """Time-weighted average of (cost, shares, realized) over [t_from, end].

    Starts from the piecewise-constant level in force at t_from, so measuring a
    sub-window of a longer run keeps the inventory carried into it (A/B arms do
    not start at the same time; the overlap window is the fair comparison)."""
    if t_from is None:
        t_from = samples[0][0]
    base = None
    num = [0.0, 0.0, 0.0]
    for s in samples:
        if s[0] <= t_from:
            base = s          # events AT the window start are already applied
            continue
        break
    if base is None:
        base = (t_from, 0.0, 0.0, 0.0)
    prev = (t_from,) + base[1:]
    r_from = None
    for s in samples:
        if s[0] < t_from:
            continue
        if r_from is None:
            r_from = s[3]
        dt = s[0] - prev[0]
        if dt > 0:
            for j in range(3):
                num[j] += prev[1 + j] * dt
        prev = s
    span = samples[-1][0] - t_from
    if span <= 0:
        return [0.0, 0.0, 0.0], 0.0, 0.0
    r_from = r_from if r_from is not None else 0.0
    return [n / span for n in num], span, samples[-1][3] - r_from


def report(state_dir, t_from=None, label=None):
    r = series(state_dir)
    if not r:
        print(f"{state_dir}: no events")
        return None
    samples, fill_notional, fill_shares = r
    if t_from is None:
        t_from = samples[0][0]
    (avg_cost, avg_shares, avg_realized), span, realized = twa(samples, t_from)
    # fill flow inside the measured window
    win_fill_notional = win_fill_shares = 0.0
    for e in load_events(state_dir):
        if e.get('ts', 0) < t_from or e['ev'] not in ('fill', 'complete'):
            continue
        win_fill_notional += e['size'] * e['price']
        win_fill_shares += e['size']
    hours = span / 3600.0
    out = dict(dir=state_dir, t_from=t_from, span_h=hours,
               fills_notional=win_fill_notional, fills_shares=win_fill_shares,
               avg_inv_cost=avg_cost, avg_inv_shares=avg_shares, realized=realized,
               turnover=(win_fill_notional / avg_cost) if avg_cost > 0 else None,
               roi_epoch=(realized / avg_cost) if avg_cost > 0 else None,
               realized_per_day=(realized / (hours / 24.0)) if hours else None,
               holding_h=(avg_shares / (win_fill_shares / hours)) if win_fill_shares and hours else None,
               fill_rate_per_h=(win_fill_shares / hours) if hours else 0.0)
    print(f"\n=== {state_dir}" + (f"   [{label}]" if label else ""))
    print(f"  window {hours:5.2f}h (from {time.strftime('%m-%d %H:%M', time.localtime(t_from))})"
          f"   fill notional ${win_fill_notional:8.1f} / {win_fill_shares:7.1f} sh"
          f"   realized ${realized:+.2f}")
    print(f"  avg inventory  ${avg_cost:8.2f} cost / {avg_shares:7.1f} sh")
    if out['turnover']:
        print(f"  turnover {out['turnover']:5.2f}x   "
              f"ROI over the window {100*out['roi_epoch']:+.2f}%   "
              f"realized ${out['realized_per_day']:+.2f}/day")
        print(f"  holding time (L/lambda) {out['holding_h']:5.2f}h   "
              f"fill rate {out['fill_rate_per_h']:6.1f} sh/h")
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dirs', nargs='+', default=['data/shadow', 'data/shadow_vg'])
    a = ap.parse_args()
    res = [report(d) for d in a.dirs]
    res = [r for r in res if r]
    if len(res) >= 2:
        # A/B fairness: the two arms did not start together, so also measure the
        # OVERLAP window (inventory carried in counts, flow is counted from t).
        t0 = max(r['t_from'] for r in res)
        print("\n-- overlap window (both arms running) --")
        res = [report(d, t_from=t0, label='overlap') for d in a.dirs]
        print("\n-- capital verdict --")
        for r in res:
            print(f"  {r['dir']:<18} realized ${r['realized']:+7.2f}   "
                  f"avg inv ${r['avg_inv_cost']:7.2f}   "
                  f"realized/avg-inv {100*(r['roi_epoch'] or 0):+6.2f}%   "
                  f"turnover {r['turnover']:.2f}x   holding {r['holding_h']:.2f}h")
        key = lambda r: r['roi_epoch'] or 0
        best = max(res, key=key)
        print(f"  realized-per-capital winner: {os.path.basename(best['dir'])}  "
              f"({100*key(best):+.2f}%)")


if __name__ == '__main__':
    main()
