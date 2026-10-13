#!/usr/bin/env python3
"""Quote engine: turn order books into maker orders.

Strategy
--------
For every temperature bucket we want to own a COMPLETE SET (1 Yes + 1 No).
Buying both legs for less than $1 and calling MERGE locks the difference.

So the engine posts a resting BID on each leg.  Two refinements matter:

1. **Price improvement.**  Joining the best bid puts us at the back of the
   queue; in thin books that rarely trades.  Paying one tick more often wins
   the fill outright.  We only improve while the edge stays above
   `min_edge`.

2. **Inventory skew.**  A one-sided fill is directional risk.  If we are long
   Yes (already hold Yes, no No) we bid more aggressively on No and back off
   on Yes, to pull the book back to balanced.

Sizing respects: exchange min order size, the depth available at our price,
a per-bucket cap and a global notional cap.
"""
import sys, os, json, math

def tick_for(price, default=0.001):
    return default

def quote_bucket(b, cfg, inv=None):
    """Return (yes_order, no_order) or (None, None).

    b    : dict with yes_bid/yes_ask/no_bid/no_ask and *_sz
    cfg  : config dict
    inv  : optional (yes_shares, no_shares) currently held in this bucket
    """
    yb, ya, nb, na = b['yes_bid'], b['yes_ask'], b['no_bid'], b['no_ask']
    tick = tick_for(yb, cfg.get('tick', 0.001))

    # --- sanity: the two books must describe the same market -------------
    # yes_mid + no_mid must be ~1.  If both legs only carry lowball bids the
    # "edge" is an artefact and the only fills we would get are the worthless
    # leg (adverse selection).  Reject those.
    ymid, nmid = (yb + ya) / 2, (nb + na) / 2
    if abs(ymid + nmid - 1) > cfg.get('mid_tol', 0.02):
        return (None, None)
    if not (cfg.get('min_mid', 0.03) <= ymid <= cfg.get('max_mid', 0.97)):
        return (None, None)
    if (ya - yb) > cfg.get('max_spread', 0.15):
        return (None, None)
    if (b.get('vol24', 0) or 0) < cfg.get('min_vol24', 25):
        return (None, None)
    min_sz = cfg.get('min_size', 5)
    max_sz = cfg.get('size', 20)
    min_edge = cfg.get('min_edge', 0.01)

    inv = inv or (0.0, 0.0)
    iy, inn = inv
    # skew: if long Yes, push No harder and pull Yes back
    skew = max(-2, min(2, (inn - iy) / max(max_sz, 1)))
    y_improve = tick if skew >= 0 else 0
    n_improve = tick if skew <= 0 else 0

    qy = round(yb + y_improve, 4)
    qn = round(nb + n_improve, 4)
    # never pay more than the edge allows
    while qy + qn > 1 - min_edge and qy + qn > 1e-9:
        if qy - yb >= qn - nb and qy > yb: qy = round(qy - tick, 4)
        elif qn > nb: qn = round(qn - tick, 4)
        else: break
    edge = 1 - (qy + qn)
    if edge < min_edge: return (None, None)

    # depth available at our price is at least the touch size
    y_sz = min(max_sz, max(min_sz, b.get('yes_bid_sz', 0)))
    n_sz = min(max_sz, max(min_sz, b.get('no_bid_sz', 0)))
    # rebalance: shrink the leg we are already long
    if iy > inn: y_sz = max(0, int(y_sz * 0.5))
    if inn > iy: n_sz = max(0, int(n_sz * 0.5))

    yo = dict(side='BUY', token=b['yes_token'], price=qy, size=y_sz) if y_sz >= min_sz else None
    no = dict(side='BUY', token=b['no_token'], price=qn, size=n_sz) if n_sz >= min_sz else None
    return yo, no, edge

def build_quotes(buckets, cfg, inventory=None):
    inventory = inventory or {}
    quotes, skipped = [], 0
    notional = 0.0
    cap = cfg.get('max_notional', 1e9)
    for b in buckets:
        r = quote_bucket(b, cfg, inventory.get(b['conditionId']))
        if len(r) == 2: skipped += 1; continue
        yo, no, edge = r
        if not yo and not no: skipped += 1; continue
        cost = 0.0
        for o in (yo, no):
            if o: cost += o['price'] * o['size']
        if notional + cost > cap: continue
        notional += cost
        quotes.append(dict(conditionId=b['conditionId'], bucket=b['bucket'], edge=edge,
                           yes=yo, no=no))
    return quotes, dict(notional=round(notional, 2), quoted=len(quotes), skipped=skipped)

if __name__ == '__main__':
    import glob
    from pmlib import load_json
    from scan import books as fetch_books, get_events
    fs = sorted(glob.glob('data/snapshots/*.json'))
    snap = load_json(fs[-1])
    cfg = dict(size=20, min_size=5, min_edge=0.01, max_notional=5000, tick=0.001,
               min_vol24=25, max_spread=0.15, mid_tol=0.02)
    # token ids are not in the snapshot; re-read them from gamma
    evs = get_events()
    tok = {}
    for e in evs:
        for m in e.get('markets', []):
            t = m.get('clobTokenIds')
            if not t: continue
            try: t = json.loads(t) if isinstance(t, str) else t
            except Exception: continue
            if len(t) == 2: tok[m['conditionId']] = t
    buckets = []
    for b in snap['buckets']:
        t = tok.get(b['conditionId'])
        if not t: continue
        b = dict(b); b['yes_token'], b['no_token'] = t
        buckets.append(b)
    quotes, meta = build_quotes(buckets, cfg)
    print("config:", cfg)
    print("buckets in:", len(buckets), " quoted:", meta['quoted'], " skipped:", meta['skipped'],
          " notional: $%.0f" % meta['notional'])
    print("\ntop 10 quotes by edge:")
    for q in sorted(quotes, key=lambda z: -z['edge'])[:10]:
        y = q['yes']; n = q['no']
        print(f"  edge {q['edge']*100:5.2f}%  "
              f"Yes {y['price'] if y else '-':>6} x {y['size'] if y else 0:<4} "
              f"No {n['price'] if n else '-':>6} x {n['size'] if n else 0:<4}  {q['bucket'][:20]:<22} {q['conditionId'][:12]}")
