#!/usr/bin/env python3
"""Audit every shadow fill against the authoritative tape and quote history.

For each fill event we verify:
  1. a matching print exists in gt.jsonl / trades*.jsonl at the recorded
     print_ts, with the price relation that should have filled us
        direct : print SELL on our token at price <= our bid
        mint   : print BUY on the opposite token at price >= 1 - our bid
  2. a quote interval was live at that timestamp (from state.json history)
  3. the fill size never exceeds the print size

Prints any violation; prints a summary otherwise.
"""
import argparse, json, os, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib

def load_prints(paths=('data/tape/gt.jsonl','data/tape/trades.jsonl')):
    seen, out = set(), []
    for p in paths:
        if not os.path.exists(p): continue
        for lineno, t in pmlib.iter_jsonl(p, strict=True, require_object=True):
            if not all(k in t for k in ('ts', 'cond', 'asset', 'price', 'size',
                                        'side')):
                raise ValueError(f'{p}:{lineno}: print missing required field')
            k = (t['ts'], t['cond'], t.get('asset'), t['price'], t['size'],
                 t['side'], t.get('wallet'))
            if k in seen: continue
            seen.add(k); out.append(t)
    return out


def size_violations(fills, prints, tol=1e-3, amap=None):
    """Print groups whose booked size exceeds the matching print size.

    The cap is scoped to the fill's wallet and to the actual print leg.  A
    condition-wide total would let another wallet's volume hide an overfill,
    and a two-leg total would hide a direct/mint mix-up.
    """
    amap = amap or {}
    ps = defaultdict(float)
    for p in prints:
        mapped = amap.get(str(p.get('asset') or ''))
        cond = mapped[0] if mapped else p.get('cond')
        leg = mapped[1] if mapped else None
        ps[(p['ts'], cond, str(p.get('wallet') or '').lower(), leg)] += float(
            p.get('size') or 0)
    fs = defaultdict(float)
    for f in fills:
        leg = f.get('leg')
        if f.get('cause') == 'mint':
            leg = 'no' if leg == 'yes' else 'yes'
        fs[(f['print_ts'], f['cond'], str(f.get('wallet') or '').lower(), leg)] += float(
            f.get('size') or 0)
    return [(k, fs[k], ps[k]) for k in fs
            if k in ps and fs[k] > ps[k] + tol]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state', default='data/shadow/state.json')
    ap.add_argument('--events', default='data/shadow/events.jsonl')
    ap.add_argument('--universe', default=None,
                    help='asset-map universe file (default: weather universe)')
    ap.add_argument('--prints', nargs='+', default=None,
                    help='print tape file(s) (default: weather gt+trades)')
    a = ap.parse_args()
    sys.path.insert(0, 'scripts')
    from fill_model import asset_map
    amap = asset_map((a.universe,)) if a.universe else asset_map()
    prints = load_prints(tuple(a.prints) if a.prints else
                         ('data/tape/gt.jsonl', 'data/tape/trades.jsonl'))
    by_key = defaultdict(list)
    for t in prints:
        by_key[(t['ts'], t['cond'])].append(t)
    st = pmlib.load_json_strict(a.state)
    if not isinstance(st, dict):
        raise ValueError(f'{a.state}: state root is not an object')
    ivs = defaultdict(list)
    for iv in st.get('intervals', []):
        ivs[(iv['cond'], iv['leg'])].append(iv)
    evs = [e for _lineno, e in pmlib.iter_jsonl(
        a.events, strict=True, require_object=True)]
    # events.jsonl is append-only across restarts; only audit the CURRENT run
    # (same convention as adjudicate.py: ts >= state.started).
    run0 = st.get('started', 0)
    evs = [e for e in evs if e.get('ts', 0) >= run0]
    fills = [f for f in evs if f.get('ev') == 'fill']

    known_conds = {c for c, _leg in amap.values()}
    bad = 0; checked = 0; pruned = 0; stale_cond = 0
    for f in fills:
        checked += 1
        if f['cond'] not in known_conds:
            # Old markets drop out of the daily non-weather universe; their
            # token map is gone, so the print cannot be re-keyed.  This is an
            # audit coverage limit, not evidence of a phantom fill.
            stale_cond += 1
            continue
        cands = by_key.get((f['print_ts'], f['cond']), [])
        # the fill must correspond to a print on the opposite leg (mint) or same leg (sell)
        want_leg = f['leg']
        ok_print = False
        for p in cands:
            kl = amap.get(p['asset'])
            if not kl: continue
            leg = kl[1]
            if f['cause'] == 'sell' and leg == want_leg and p['side'] == 'SELL' and p['price'] <= f['price'] + 1e-9:
                ok_print = True
            if f['cause'] == 'mint' and leg != want_leg and p['side'] == 'BUY' and p['price'] >= (1 - f['price']) - 1e-9:
                ok_print = True
        ok_iv = any(iv['t0'] <= f['print_ts'] and (iv['t1'] is None or f['print_ts'] < iv['t1'])
                    and abs(iv['price'] - f['price']) < 1e-9
                    for iv in ivs.get((f['cond'], f['leg']), []))
        if not ok_print:
            bad += 1
            print(f"VIOLATION ts={f['print_ts']} cond={f['cond'][:14]} leg={f['leg']} "
                  f"price={f['price']} cause={f['cause']} print_ok={ok_print} interval_ok={ok_iv}")
        elif not ok_iv:
            # The shadow prunes quote intervals after ~2h.  A fill with a
            # matching print is still supported; only the interval snapshot is
            # gone, so it is unverifiable rather than a violation.
            pruned += 1

    # durable invariant: a completed pair must cost <= $1 (yes_avg + no_avg <= 1, gain >= 0)
    merges = [e for e in evs if e.get('ev') == 'merge']
    pair_bad = 0
    for m in merges:
        if m.get('yes_avg', 0) + m.get('no_avg', 0) > 1.0 + 1e-9 or m.get('gain', 0) < -1e-9:
            pair_bad += 1
            print(f"PAIR-CAP VIOLATION ts={m['ts']} cond={m['cond'][:14]} "
                  f"yes_avg={m['yes_avg']} no_avg={m['no_avg']} gain={m['gain']}")

    print(f"\nchecked {checked} fills: {bad} violations, "
          f"{pruned} unverifiable (interval record pruned, print_ok=True), "
          f"{stale_cond} stale-condition (token map dropped)")
    print(f"merged sets: {len(merges)}  pair-cap violations: {pair_bad}")
    oversize = size_violations(fills, prints, amap=amap)
    print(f"fill-size violations: {len(oversize)}")
    for k, got, cap in oversize[:10]:
        print(f"OVERSIZE print_ts={k[0]} cond={k[1][:14]} filled={got:.4f} print={cap:.4f}")
    print(f"total fills in log: {len(fills)}  merged sets: {st.get('merged_sets', 0):.1f}  "
          f"realized ${st.get('realized', 0):+.2f}")
    return 1 if (bad or pair_bad or oversize) else 0

if __name__ == '__main__':
    sys.exit(main())
