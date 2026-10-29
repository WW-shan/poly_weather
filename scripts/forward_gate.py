#!/usr/bin/env python3
"""LEGACY pair/favourite forward gate (GO_LIVE.md §6.2).

This script evaluates an older hard-coded candidate list.  It does NOT read
data/forward3/start.json and must not be used as the forward3 or h12 verdict;
use forward3_gate.py / forward_h12_gate.py for those pre-registered samples.

Evaluates the candidate live configs on their OWN forward paper data:
  realized > 0 ; eq_mkt (cash + open mark) > 0 ; maxDD < 25% capital ;
  pair rate >= 40% ; +10min pickoff <= 35% ; fills/min >= 3
Realized cash alone can look positive while open residual legs are deeply
underwater; eq_mkt is therefore a hard gate.  Use --min-age 120 for a
long-horizon verdict, not 24h.

Run: python3 scripts/forward_gate.py [--min-age 120]
"""
import os, sys, json, time, argparse, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import adverse_selection as adv
import carry_gate as cg

CANDIDATES = [
    ('data/shadow_h8s5', 'highest+$8k+5sh', 8000.0),
    ('data/shadow_h8f50', 'highest+$8k+5sh+fav0.5', 8000.0),
    ('data/shadow_tight', 'spread<=5c', 2000.0),
    ('data/shadow_c5k', 'all-temp $5k', 5000.0),
    ('data/shadow_c8k', 'all-temp $8k', 8000.0),
    # favourite-only candidates (leg price >= 0.60 only) -- the positive-EV
    # strategy class.  fpm/pair are the binding criteria here; they are NOT
    # relaxed, the arms must earn them on their own forward data.
    ('data/shadow_h8fav6f', 'fav-only >=0.60 size5', 8000.0),
    ('data/shadow_h8fav6g', 'fav-only >=0.60 size5 g', 8000.0),
    # density challengers: same favourite-only rules, faster re-quote /
    # lower edge, to try to lift fills/min without adding cheap lottery legs.
    ('data/shadow_h8fav6c10', 'fav-only 10s cycle', 8000.0),
    ('data/shadow_h8fav6f_e5', 'fav-only 0.5c edge', 8000.0),
    ('data/shadow_h8fav6n', 'NO-only fav >=0.60', 8000.0),
]
# CONCLUSION §0-A6: fpm is a bonus, NOT a veto.  High fpm via fast requote
# degrades pickoff (30-34% -> 50-68%); target's 4.5 fills/min is a losing
# structure.  Hard constraints are realized/equity/maxDD/pair/pickoff only.
TH = dict(realized=0.0, equity=0.0, maxdd_frac=0.25, pair=0.40,
          pickoff=0.35, fpm_bonus=3.0)


def load_events(a):
    p = os.path.join(a, 'events.jsonl')
    out = []
    if os.path.exists(p):
        for l in open(p):
            try:
                out.append(json.loads(l))
            except Exception:
                pass
    return out


def realized_curve(events):
    pts, cum = [], 0.0
    for e in sorted(events, key=lambda x: x.get('ts', 0)):
        if e.get('ev') == 'merge':
            cum += float(e.get('gain') or 0)
        elif e.get('ev') == 'flatten':
            cum += float(e.get('pnl') or 0)
        elif e.get('ev') == 'settle':
            cum += float(e.get('pnl') or 0)
        else:
            continue
        pts.append((e['ts'], cum))
    return pts


def max_drawdown(pts):
    peak, dd = 0.0, 0.0
    for _, v in pts:
        peak = max(peak, v)
        dd = max(dd, peak - v)
    return dd


def equity_ok(d, th=TH):
    """Realized cash alone is not enough: open residual losses must count."""
    return float(d.get('equity') or 0.0) > th['equity']


def pair_rate(fills, window=14400):
    """Uncensored: conditions whose first fill is >= window before the end."""
    ts = [f.get('print_ts') or f.get('ts') for f in fills]
    if not ts:
        return None, 0
    end = max(ts)
    legs = {}
    for f, t in zip(fills, ts):
        if t <= end - window:
            legs.setdefault(f['cond'], set()).add(f['leg'])
    if not legs:
        return None, 0
    return sum(1 for v in legs.values() if len(v) >= 2) / len(legs), len(legs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--min-age', type=float, default=120.0, help='hours')
    ap.add_argument('--no-pickoff', action='store_true')
    a = ap.parse_args()

    print('WARNING: legacy pair/favourite candidate gate; not forward3/h12. '
          'Use forward3_gate.py or forward_h12_gate.py for those samples.')

    now = time.time()
    data = {}
    allconds = set()
    for arm, note, cap in CANDIDATES:
        ev = load_events(arm)
        fills = [e for e in ev if e.get('ev') == 'fill']
        st = json.load(open(os.path.join(arm, 'state.json'))) if os.path.exists(os.path.join(arm, 'state.json')) else {}
        age = (now - st.get('started', now)) / 3600
        pr, pn = pair_rate(fills)
        data[arm] = dict(note=note, cap=cap, age=age, ev=ev, fills=fills, st=st,
                         realized=float(st.get('realized') or 0),
                         equity=float(st.get('eq_mkt') or 0),
                         maxdd=max_drawdown(realized_curve(ev)),
                         pair=pr, pair_n=pn,
                         fpm=(len(fills) / (age * 60) if age > 0 else 0),
                         **cg.gate_freshness(arm, st, now=now))
        allconds |= {f['cond'] for f in fills}

    idx = None
    if not a.no_pickoff and allconds:
        idx = adv.load_mid_index(allconds)
        for arm in data:
            rows = adv.fill_drifts(data[arm]['fills'], idx, horizons=(600,))
            ds = [r['drift_600'] for r in rows if r.get('drift_600') is not None]
            data[arm]['pickoff'] = (sum(1 for d in ds if d < -0.01) / len(ds)) if ds else None
            data[arm]['pick_n'] = len(ds)

    print(f"FORWARD GATE  min_age={a.min_age:.0f}h  thresholds={TH}")
    print("  (fpm is a bonus; hard = real/eq/dd/pair/pick; use --min-age 120 for long-term)")
    print(f"{'arm':18s}{'age_h':>6}{'realized':>9}{'eq_mkt':>9}{'maxDD':>8}{'f/min':>7}{'pair':>7}{'pickoff':>8}  verdict")
    any_pass = False
    for arm, d in data.items():
        if d['age'] < a.min_age:
            verdict = f"WAIT ({d['age']:.1f}h)"
        elif not d.get('fresh', True):
            verdict = cg.freshness_wait(d)
        else:
            labels = ['real', 'eq', 'dd', 'pair']
            checks = [
                d['realized'] > TH['realized'],
                equity_ok(d),
                d['maxdd'] < TH['maxdd_frac'] * d['cap'],
                (d['pair'] or 0) >= TH['pair'],
            ]
            if not a.no_pickoff:
                labels.append('pick')
                checks.append(d.get('pickoff') is not None
                              and d['pickoff'] <= TH['pickoff'])
            ok = all(checks)
            bonus = '' if d['fpm'] < TH['fpm_bonus'] else ' +fpm'
            verdict = ('PASS' if ok else 'FAIL:' + ''.join(
                n for n, ok2 in zip(labels, checks) if not ok2)) + bonus
            any_pass |= ok
        pk = d.get('pickoff')
        print(f"{arm.replace('data/',''):18s}{d['age']:>6.1f}{d['realized']:>9.2f}"
              f"{d['equity']:>9.2f}{d['maxdd']:>8.2f}"
              f"{d['fpm']:>7.2f}{(d['pair']*100 if d['pair'] is not None else -1):>6.0f}%"
              f"{(pk*100 if pk is not None else -1):>7.0f}%  {verdict}")
    print('\nFORWARD GATE:', 'PASS (a candidate meets all criteria)' if any_pass
          else 'NO-GO (no candidate has >= min_age and all criteria)')


if __name__ == '__main__':
    main()
