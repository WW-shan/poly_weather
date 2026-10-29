#!/usr/bin/env python3
"""Independent band-carry test: buy a favourite leg in a price band at a fixed
horizon and hold to settlement.  No queue model, no merge.

Unlike fav_carry_taker.py (which picks the higher-mid leg), this selects the
requested side and price band, e.g. NO 0.85-0.95 -- the clean single-leg sweet
spot.  Run: python3 scripts/fav_band_carry.py --side no --lo 0.85 --hi 0.95
"""
import json, os, sys, argparse, collections, datetime, statistics
import book_tape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
HORIZONS = [24, 12, 6, 3]
TOL = 0.75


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
        if candidates:
            dist, book = min(candidates, key=lambda item: item[0])
            best[key] = (dist, book)
    if stats is not None:
        stats['rows'] = seen
    return best


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--side', choices=['yes', 'no'], default='no')
    ap.add_argument('--lo', type=float, default=0.85)
    ap.add_argument('--hi', type=float, default=0.95)
    a = ap.parse_args()
    end = load_end()
    settled = json.load(open('data/settled_cache.json'))
    out = {c: ('yes' if v.get('yes') else 'no') for c, v in settled.items()}
    load_stats = {}
    best = load_horizon_books(end, stats=load_stats)
    print(f'read {load_stats.get("rows", 0):,} book rows, '
          f'horizon samples {len(best):,}')
    stats = collections.defaultdict(lambda: [0, 0.0, 0.0, 0])
    for (c, H), (_, b) in best.items():
        w = out.get(c)
        if not w: continue
        yb, ya, nb, na = f(b.get('yes_bid')), f(b.get('yes_ask')), f(b.get('no_bid')), f(b.get('no_ask'))
        if None in (yb, ya, nb, na): continue
        if a.side == 'yes':
            bid, mid, ask = yb, (yb + ya) / 2, ya
        else:
            bid, mid, ask = nb, (nb + na) / 2, na
        if not (a.lo <= mid <= a.hi): continue
        for mode, px in (('ask', ask), ('mid', mid), ('bid', bid)):
            if not (0.01 < px < 0.999): continue
            s = stats[(H, mode)]
            s[0] += 1; s[1] += px; s[2] += (1.0 if w == a.side else 0.0)
            s[3] += int(w == a.side)
    print(f'{a.side.upper()} band {a.lo:.2f}-{a.hi:.2f}, settled sample')
    print(f"{'horizon':>7} {'mode':>5} {'n':>6} {'avg_px':>7} {'win':>6} {'pnl/sh':>8}")
    for H in HORIZONS:
        for mode in ('ask', 'mid', 'bid'):
            s = stats.get((H, mode))
            if not s: continue
            n, cost, pay, wins = s
            print(f'{H:6d}h {mode:>5} {n:6d} {cost/n:7.3f} {wins/n:6.1%} {(pay-cost)/n*100:+7.2f}c')


if __name__ == '__main__':
    main()
