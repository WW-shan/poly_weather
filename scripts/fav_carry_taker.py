#!/usr/bin/env python3
"""Clean favourite-carry test: buy the favourite leg at a fixed horizon and HOLD
to settlement.  No queue/fill model, no merge, no pair completion -- this isolates
whether the target's profitable 'favourite side' is a real settlement edge.

Entry prices compared: ask (conservative taker), mid (fair), bid (maker, optimistic).
Run: python3 scripts/fav_carry_taker.py
"""
import json, os, sys, collections, statistics, datetime, math
import book_tape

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


def load_horizon_books(end, horizons=None, tol=TOL,
                       path='data/tape/books.jsonl', empty_path=None,
                       stats=None):
    """Nearest live book per (condition, horizon), segmented by clears."""
    horizons = tuple(HORIZONS if horizons is None else horizons)
    targets = {}
    by_cond = collections.defaultdict(list)
    for cond, end_ts in end.items():
        if not end_ts:
            continue
        for hours in horizons:
            key = (cond, hours)
            targets[key] = float(end_ts) - float(hours) * 3600
            by_cond[cond].append(key)
    states = {
        key: dict(left_ts=None, left=None, left_empty=False,
                  right_seen=False, right_ts=None, right=None,
                  right_empty=False)
        for key in targets
    }
    tolerance = float(tol) * 3600
    seen = 0
    for _, _, b in book_tape.iter_rows(path, empty_path=empty_path,
                                        strict=False):
        seen += 1
        cond = b.get('cond')
        keys = by_cond.get(cond)
        if not keys:
            continue
        try:
            ts = float(b.get('ts'))
        except (TypeError, ValueError, OverflowError):
            continue
        for key in keys:
            target = targets[key]
            state = states[key]
            if ts <= target:
                if state['left_ts'] is None or ts > state['left_ts']:
                    state.update(left_ts=ts, left=b,
                                 left_empty=b.get('empty') is True)
                elif ts == state['left_ts'] and b.get('empty') is True:
                    state.update(left_empty=True)
            elif not state['right_seen'] and ts <= target + tolerance:
                state.update(right_seen=True, right_ts=ts, right=b,
                             right_empty=b.get('empty') is True)
            elif ts == state['right_ts'] and b.get('empty') is True:
                state.update(right_empty=True)

    best = {}
    for key, state in states.items():
        cond, hours = key
        target = targets[key]
        if state['left_ts'] is not None and state['left_empty']:
            continue
        candidates = []
        if (state['left_ts'] is not None
                and target - state['left_ts'] <= tolerance):
            candidates.append((target - state['left_ts'], state['left']))
        if (state['right_seen'] and not state['right_empty']
                and state['right_ts'] - target <= tolerance):
            candidates.append((state['right_ts'] - target, state['right']))
        if not candidates:
            continue
        dist, book = min(candidates, key=lambda item: item[0])
        actual_hours = (float(end[cond]) - float(book['ts'])) / 3600.0
        best[key] = (dist, actual_hours, book)
    if stats is not None:
        stats['rows'] = seen
    return best


def main():
    end = load_end()
    settled = json.load(open('data/settled_cache.json'))
    print(f'conds with end={len(end)}, settled={len(settled)}')
    # best snapshot per (cond, horizon)
    load_stats = {}
    best = load_horizon_books(end, stats=load_stats)
    print(f'read {load_stats.get("rows", 0):,} book rows, '
          f'horizon samples {len(best):,}')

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
