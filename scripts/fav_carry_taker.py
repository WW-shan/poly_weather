#!/usr/bin/env python3
"""Clean favourite-carry test: buy the favourite leg at a fixed horizon and HOLD
to settlement.  No queue/fill model, no merge, no pair completion -- this isolates
whether the target's profitable 'favourite side' is a real settlement edge.

Entry prices compared: ask (conservative taker), mid (fair), bid (maker, optimistic).
Run: python3 scripts/fav_carry_taker.py
"""
import json, os, sys, collections, statistics, datetime, math

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
HORIZONS = [24, 12, 6, 3]      # hours before market end
TOL = 0.75                     # accept snapshot within +/-45 min of horizon

def epoch(s):
    return datetime.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=datetime.timezone.utc).timestamp()

def load_end():
    m = {}
    for line in open('data/tape/universe_hist.jsonl'):
        try: d = json.loads(line)
        except Exception: continue
        for r in d.get('rows', []):
            if r.get('conditionId') and r.get('end'):
                try: m[r['conditionId']] = epoch(r['end'])
                except Exception: pass
    return m

def f(x):
    try: return float(x)
    except Exception: return None

def main():
    end = load_end()
    settled = json.load(open('data/settled_cache.json'))
    print(f'conds with end={len(end)}, settled={len(settled)}')
    # best snapshot per (cond, horizon)
    best = {}
    seen = 0
    with open('data/tape/books.jsonl') as fh:
        for line in fh:
            seen += 1
            try: b = json.loads(line)
            except Exception: continue
            c = b.get('cond')
            e = end.get(c)
            if not e: continue
            ts = b.get('ts')
            if not ts: continue
            h = (e - ts) / 3600.0
            if not (0 < h <= max(HORIZONS) + 1): continue
            for H in HORIZONS:
                if abs(h - H) > TOL: continue
                key = (c, H)
                old = best.get(key)
                if old is None or abs(h - H) < old[0]:
                    best[key] = (abs(h - H), h, b)
    print(f'read {seen:,} book rows, horizon samples {len(best):,}')

    # outcome per settled condition
    out = {}
    for c, v in settled.items():
        if v.get('yes'): out[c] = 'yes'
        elif v.get('no'): out[c] = 'no'

    stats = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0, 0.0, 0])  # n, sh, cost, payout, pnl, wins
    detail = collections.defaultdict(list)
    for (c, H), (_, h, b) in best.items():
        w = out.get(c)
        if not w: continue
        yb, ya = f(b.get('yes_bid')), f(b.get('yes_ask'))
        nb, na = f(b.get('no_bid')), f(b.get('no_ask'))
        if None in (yb, ya, nb, na): continue
        ymid, nmid = (yb+ya)/2, (nb+na)/2
        leg, ask, mid, bid = ('yes', ya, ymid, yb) if ymid > nmid else ('no', na, nmid, nb)
        if mid < 0.60: continue
        if not (0.01 < ask < 0.999): continue
        for mode, px in (('ask', ask), ('mid', mid), ('bid', bid)):
            if not (0.01 < px < 0.999): continue
            key = (H, mode)
            a = stats[key]
            a[0] += 1; a[1] += 1.0; a[2] += px
            win = 1.0 if w == leg else 0.0
            a[3] += win; a[4] += win - px; a[5] += int(win)
            detail[(H, mode, int(px*10)/10)].append(win - px)
    print('\n== favourite leg held to settlement (1 share per condition) ==')
    print(f"{'horizon':>7} {'mode':>5} {'n':>6} {'avg_px':>7} {'win':>6} {'pnl/sh':>8} {'total$':>9}")
    for H in HORIZONS:
        for mode in ('ask', 'mid', 'bid'):
            a = stats.get((H, mode))
            if not a: continue
            n, sh, cost, pay, pnl, wins = a
            print(f"{H:6d}h {mode:>5} {n:6d} {cost/n:7.3f} {wins/n:6.1%} {pnl/n*100:+7.2f}c {pnl:9.1f}")
    print('\n== by entry price (ask only) ==')
    for H in HORIZONS:
        print(f'-- {H}h --')
        for b in sorted(k[2] for k in detail if k[0]==H and k[1]=='ask'):
            v = detail[(H,'ask',b)]
            print(f'  {b:.1f}-{b+0.1:.1f} n={len(v):5d} pnl/sh={sum(v)/len(v)*100:+6.2f}c win={sum(1 for x in v if x>0)/len(v):5.1%}')
    # per-condition both horizons (paired sample)
    print('\n== per-day stability at 12h ask ==')
    byday = collections.defaultdict(lambda: [0,0.0])
    for (c,H), (_,h,b) in best.items():
        if H != 12: continue
        if c not in out: continue
        w = out[c]
        yb, ya = f(b.get('yes_bid')), f(b.get('yes_ask'))
        nb, na = f(b.get('no_bid')), f(b.get('no_ask'))
        if None in (yb,ya,nb,na): continue
        ymid,nmid=(yb+ya)/2,(nb+na)/2
        leg,ask,mid = ('yes',ya,ymid) if ymid>nmid else ('no',na,nmid)
        if mid<0.60 or not (0.01<ask<0.999): continue
        d = datetime.datetime.utcfromtimestamp(end[c]).strftime('%Y-%m-%d')
        byday[d][0]+=1; byday[d][1]+= (1.0 if w==leg else 0.0)-ask
    for d in sorted(byday):
        n,p=byday[d]
        print(f'  {d} n={n:4d} pnl/sh={p/n*100:+6.2f}c total=${p:7.1f}')

if __name__ == '__main__':
    main()
