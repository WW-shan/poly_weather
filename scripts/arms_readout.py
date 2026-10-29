#!/usr/bin/env python3
"""Experiment-integrity + readout table for ALL shadow arms.

Each C6/C1 variant arm must actually obey its declared policy, or the 2-week
comparison is garbage.  This tool checks, per arm, the invariant the variant
claims, then prints one cross-arm readout table (realized, fills, inventory).

Checks (only for arms that declare a policy):
  cap   : inventory cost + open quote notional <= max_exposure (with small slack)
  band  : every open interval's market has lo <= p_yes <= hi
  edge  : for every two-leg pair 1-(qy+qn) >= min_edge (1e-6 tolerance)
  city  : no open interval in an excluded city
  size  : for live reward pools inside the arm's size_map range, size >= rewardsMinSize

Run: python3 scripts/arms_readout.py [--json out.json]
"""
import os, sys, json, re, glob, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

EXCLUDED = {'atlanta', 'shenzhen', 'munich', 'chongqing', 'ankara', 'london',
            'kuala-lumpur', 'milan', 'moscow', 'karachi', 'istanbul', 'seattle'}
ARMS = [
    ('data/shadow', 'symmetric (primary)', dict()),
    ('data/shadow_vg', 'value gate', dict()),
    ('data/shadow_nc', 'exclude-12-cities', dict(city=EXCLUDED)),
    ('data/shadow_rs', 'reward-size', dict(size=True)),
    ('data/shadow_ct', 'contested 0.15-0.85', dict(band=(0.15, 0.85))),
    ('data/shadow_e2', 'min_edge 2%', dict(edge=0.02)),
    ('data/shadow_c1k', 'cap $1000', dict(cap=1000.0)),
    ('data/shadow_c5k', 'cap $5000', dict(cap=5000.0)),
    ('data/shadow_h', 'highest-temp only', dict()),
    ('data/shadow_h5k', 'highest + $5000', dict(cap=5000.0)),
    ('data/shadow_c8k', 'cap $8000 (live target)', dict(cap=8000.0)),
    ('data/shadow_c8s5', 'cap $8000 + 5 shares', dict(cap=8000.0)),
    ('data/shadow_h8s5', 'highest + $8000 + 5sh', dict(cap=8000.0)),
    ('data/shadow_f50', 'fav-leg 0.5x to mid', dict()),
    ('data/shadow_h8f50', 'highest+$8k+5sh+fav0.5', dict(cap=8000.0)),
    ('data/shadow_h8c30', 'highest+$8k+5sh+cycle30', dict(cap=8000.0)),
    ('data/shadow_h8fs', 'highest+$8k+5sh+favsize10', dict(cap=8000.0)),
    ('data/shadow_h8dg', 'highest+$8k+5sh+dead-leg0.08', dict(cap=8000.0)),
    ('data/shadow_h8y7', 'highest+$8k+5sh+yes<=0.7', dict(cap=8000.0)),
    ('data/shadow_h8f20', 'highest+$8k+5sh+favsize20', dict(cap=8000.0)),
    ('data/shadow_h8y3', 'highest+$8k+5sh+yes<=0.3', dict(cap=8000.0)),
    ('data/shadow_h8best', 'highest+$8k+5sh+y.7+fav10+c30', dict(cap=8000.0)),
    ('data/shadow_h8clean', 'y.7+minyes.10+fav10+c30', dict(cap=8000.0)),
    ('data/shadow_h8clean2', 'y.7+minyes.20+fav10+c30', dict(cap=8000.0)),
    ('data/shadow_h8sweet', 'sweet 0.10<=yes<=0.30', dict(cap=8000.0)),
    ('data/shadow_h8sweetf', 'sweet+fav10@.70+c30', dict(cap=8000.0)),
    ('data/shadow_h8fs7', 'y.7+minyes.10+fav10@.70+c30', dict(cap=8000.0)),
    ('data/shadow_h8join', 'highest+$8k+5sh+join+c30', dict(cap=8000.0)),
    ('data/shadow_h8join7', 'join+y.7+minyes.10+fav10@.70', dict(cap=8000.0)),
    ('data/shadow_h8fs10', 'y.7+minyes.10+size10+fav20@.70', dict(cap=8000.0)),
    ('data/shadow_h8fs20', 'y.7+minyes.10+size20+fav40@.70', dict(cap=8000.0)),
    ('data/shadow_h8fav6', 'fav-only leg>=0.60', dict(cap=8000.0)),
    ('data/shadow_h8fav6f', 'fav-only leg>=0.60+fav10', dict(cap=8000.0)),
    ('data/shadow_h8fav7', 'fav-only leg>=0.70', dict(cap=8000.0)),
    ('data/shadow_h8fav6j', 'fav-only leg>=0.60+join', dict(cap=8000.0)),
    ('data/shadow_h8fav6w', 'fav-only leg>=0.60 no YES cap', dict(cap=8000.0)),
    ('data/shadow_h8fav6g', 'fav-only leg>=0.60+fav10@0.80', dict(cap=8000.0)),
    ('data/shadow_h8fav6s8', 'fav-only leg>=0.60 size8', dict(cap=8000.0)),
    ('data/shadow_h8fav6f_e5', 'fav6f + min_edge 0.5c', dict(cap=8000.0)),
    ('data/shadow_h8fav6jf', 'fav-only join + size10', dict(cap=8000.0)),
    ('data/shadow_h8fav6p', 'fav6f + pair-at-cap', dict(cap=8000.0)),
    ('data/shadow_h8fav6gp', 'fav6g + pair-at-cap', dict(cap=8000.0)),
    ('data/shadow_h8fav6c10', 'fav6f + cycle10', dict(cap=8000.0)),
    ('data/shadow_h8l3f50_8095', 'NO 0.80-0.95 50/25 cap7.5k', dict(cap=7500.0)),
    ('data/shadow_h8l3f20_8095', 'NO 0.80-0.95 20/10 cap7.5k', dict(cap=7500.0)),
    ('data/shadow_h8l3j100_8095', 'NO 0.80-0.95 100/50 join cap7.5k', dict(cap=7500.0)),
    ('data/shadow_h8l3j20_8095', 'NO 0.80-0.95 20/10 join cap7.5k', dict(cap=7500.0)),
    ('data/shadow_h8l3f100_8095', 'NO 0.80-0.95 100/50 cap7.5k', dict(cap=7500.0)),
    ('data/shadow_h8tier_8090_9095', 'NO tier 300/100 cap7.5k', dict(cap=7500.0)),
    ('data/shadow_tight', 'spread<=5c', dict()),
    ('data/shadow_nw', 'non-weather (C1)', dict()),
]
CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')


def check_cap(inv_cost, open_notional, cap, slack=1.0):
    return inv_cost + open_notional <= cap + slack


def check_band(intervals, pys, lo, hi):
    bad = [iv for iv in intervals if pys.get(iv['cond']) is not None
           and not (lo <= pys[iv['cond']] <= hi)]
    return bad


def check_edge(pairs, min_edge):
    """pairs: [(qy, qn)] -> violations of 1-(qy+qn) >= min_edge."""
    return [(y, n) for y, n in pairs if 1 - (y + n) < min_edge - 1e-6]


def check_city(intervals, slug_of, excluded):
    bad = []
    for iv in intervals:
        m = CITY_RE.search(slug_of.get(iv['cond'], '') or '')
        if m and m.group(1) in excluded:
            bad.append(iv)
    return bad


def check_reward_size(intervals, meta, max_rew=200.0):
    """Count below-min quotes on live reward pools inside the size_map range."""
    miss = tot = 0
    for iv in intervals:
        m = meta.get(iv['cond'])
        if not m or not m.get('active') or m.get('daily', 0) <= 0:
            continue
        if not (5 <= float(m.get('rew_min', 0)) <= max_rew):
            continue
        tot += 1
        if iv['size'] < m['rew_min']:
            miss += 1
    return miss, tot


LEDGER = 'data/snapshots/queue_replay_ledger.jsonl'


def ledger_summary(path=LEDGER):
    """Latest baseline vs --shift-joins row per arm from the rolling ledger.
    -> {state_dir: {'base': row, 'shift': row}}"""
    if not os.path.exists(path):
        return {}
    latest = {}
    for line in open(path):
        try:
            d = json.loads(line)
        except Exception:
            continue
        if not d.get('state_dir'):
            continue
        kind = 'shift' if d.get('shift') else 'base'
        prev = latest.get((d['state_dir'], kind))
        if prev is None or d.get('ts', 0) >= prev.get('ts', 0):
            latest[(d['state_dir'], kind)] = d
    out = {}
    for (sd, kind), row in latest.items():
        out.setdefault(sd, {})[kind] = row
    return out


def cohort_pnl(events, ends, since, from_cohort):
    """Merge/settle/flatten P&L for conditions whose cohort end is >= from_cohort."""
    total = 0.0
    for e in events:
        if e.get('ts', 0) < since:
            continue
        end = ends.get(e.get('cond'))
        if not end or end < from_cohort:
            continue
        if e.get('ev') == 'merge':
            total += float(e.get('gain') or 0)
        elif e.get('ev') == 'flatten':
            total += float(e.get('pnl') or 0)
        elif e.get('ev') == 'settle':
            total += float(e.get('pnl') or 0)
    return round(total, 2)


def cohort_pnl_since(arm, from_cohort):
    import cohort_preview as cp
    if not hasattr(cohort_pnl_since, '_ends'):
        cohort_pnl_since._ends = cp.cond_end_map()[0]
    st = json.load(open(os.path.join(arm, 'state.json')))
    since = int(st.get('started', 0) or 0)
    events = []
    p = os.path.join(arm, 'events.jsonl')
    if os.path.exists(p):
        for line in open(p):
            try:
                events.append(json.loads(line))
            except Exception:
                pass
    return cohort_pnl(events, cohort_pnl_since._ends, since, from_cohort)


def load_arm(arm):
    st = json.load(open(os.path.join(arm, 'state.json')))
    inv = sum(p['yes_cost'] + p['no_cost'] for p in st.get('positions', {}).values())
    open_iv = [iv for iv in st.get('intervals', []) if iv.get('t1') is None]
    return st, inv, open_iv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default=None)
    ap.add_argument('--cohort-from', default='2026-10-18T12:00:00Z',
                    help='common cohort window for variant comparison')
    a = ap.parse_args()
    pys = {}
    fs = sorted(glob.glob('data/weather/probs_*.json'))
    if fs:
        pys = {r['cond']: r['p_yes'] for r in json.load(open(fs[-1]))['rows']}
    from rewards_yield import load_reward_meta
    meta = {c: m for c, m in load_reward_meta().items()
            if m.get('active') and m.get('daily', 0) > 0 and 5 <= m['rew_min'] <= 200}
    out = {}
    print(f"{'arm':<18}{'policy':<20}{'realized':>9}{'c18+$':>9}{'fills':>7}{'f/min':>7}{'paired':>7}{'inv$':>8}{'open':>6}  integrity")
    for arm, note, pol in ARMS:
        d = os.path.join(arm, 'state.json')
        if not os.path.exists(d):
            continue
        st, inv, open_iv = load_arm(arm)
        slug_of = {c: b.get('slug', '') for c, b in
                   (st.get('_books_last') or {}).items()
                   if isinstance(b, dict) and b.get('empty') is not True}
        issues = []
        if 'cap' in pol:
            on = sum(iv['price'] * iv['size'] for iv in open_iv)
            if not check_cap(inv, on, pol['cap']):
                issues.append(f"cap: {inv:.0f}+{on:.0f} > {pol['cap']:.0f}")
        if 'band' in pol:
            lo, hi = pol['band']
            bad = check_band(open_iv, pys, lo, hi)
            if bad:
                issues.append(f"band: {len(bad)}/{len(open_iv)} outside [{lo},{hi}]")
        if 'edge' in pol:
            per = {}
            for iv in open_iv:
                per.setdefault(iv['cond'], {})[iv['leg']] = iv['price']
            pairs = [(v['yes'], v['no']) for v in per.values() if 'yes' in v and 'no' in v]
            bad = check_edge(pairs, pol['edge'])
            if bad:
                issues.append(f"edge: {len(bad)} pairs < {pol['edge']}")
        if 'city' in pol:
            bad = check_city(open_iv, slug_of, pol['city'])
            if bad:
                issues.append(f"city: {len(bad)} excluded-city intervals")
        if pol.get('size'):
            miss, tot = check_reward_size(open_iv, meta)
            if tot and miss / tot > 0.05:
                issues.append(f"size: {miss}/{tot} below rewardsMinSize")
        # realized = state.realized (merges + settled pnl), the verdict口径.
        # queue_check.replay() counts fills+merges only and silently drops
        # settlement losses; using it here once showed 1095 vs state 493 on the
        # same arm (2026-10-18 audit).  Keep the merge-only number as a
        # diagnostic column in --json, never as the cross-arm metric.
        real = float(st.get('realized') or 0.0)
        c18 = cohort_pnl_since(arm, a.cohort_from)
        merge_real = None
        fills, events = 0, []
        pair_conv = None
        fill_rate = None
        try:
            import queue_check as qc
            fl, events = qc.load_fills(arm)
            n_have = int(st.get('fills_count') or 0)
            if n_have and n_have < len(fl):
                keep = {id(f) for f in fl[-n_have:]}
                fl = fl[-n_have:]
                events = [e for e in events if e.get('ev') != 'fill' or id(e) in keep]
            fills = len(fl)
            merge_real, _merged = qc.replay(events, lambda e: True)
            fill_size = sum(float(e.get('size') or 0) for e in events if e.get('ev') == 'fill')
            merge_sets = sum(float(e.get('size') or 0) for e in events if e.get('ev') == 'merge')
            if fill_size > 0:
                pair_conv = min(1.0, 2 * merge_sets / fill_size)
            ts = [float(e.get('ts') or 0) for e in fl if e.get('ts')]
            if len(ts) >= 2 and max(ts) > min(ts):
                fill_rate = fills / ((max(ts) - min(ts)) / 60.0)
        except Exception as e:
            pass
        tag = 'OK' if not issues else '; '.join(issues)
        pc = '' if pair_conv is None else f"{pair_conv:>6.0%}"
        fr = '' if fill_rate is None else f"{fill_rate:>7.2f}"
        print(f"{arm:<18}  {note:<20}{real:>+9.2f}{c18:>+9.2f}{fills:>7}{fr}{pc:>7}{inv:>8.0f}{len(open_iv):>6}  {tag}")
        out[arm] = dict(note=note, realized=round(real, 2),
                        cohort_from=a.cohort_from, cohort_pnl=c18,
                        merge_realized=(None if merge_real is None else round(merge_real, 2)),
                        metric='state.realized (merges+settled)', fills=fills,
                        fill_rate=(None if fill_rate is None else round(fill_rate, 2)),
                        pair_conv=(None if pair_conv is None else round(pair_conv, 3)),
                        inv=round(inv, 2), open=len(open_iv), issues=issues)
    print("\nrealized = state.realized (merges + settled; verdict口径); f/min = fills / observed span; "
          f"c18+$ = cohort end >= {a.cohort_from} (common window for C6); "
          "merge-only replay is in --json as merge_realized")
    print("c18+$ is weather-only; shadow_nw uses its own non-weather universe.")
    ls = ledger_summary()
    if ls:
        print("\n== queue_replay 滚动反事实(最新账本行) ==")
        for sd, kinds in sorted(ls.items()):
            b, sh = kinds.get('base'), kinds.get('shift')
            if b and sh:
                print(f"  {sd:<16} base fills {b['fills']:>3} realized {b['realized']:>+7.2f}"
                      f" | shift-joins fills {sh['fills']:>3} realized {sh['realized']:>+7.2f}")
            elif b:
                print(f"  {sd:<16} base fills {b['fills']:>3} realized {b['realized']:>+7.2f}"
                      f" | (no shift row yet)")
    if a.json:
        json.dump(dict(arms=out, queue_ledger={k: {kk: vv.get('realized') for kk, vv in kv.items()}
                                              for k, kv in ls.items()}),
                  open(a.json, 'w'), indent=1)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
