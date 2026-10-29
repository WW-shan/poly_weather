#!/usr/bin/env python3
"""C1 step 2: build the non-weather tracking universe for the recorder.

Reads the newest tags_scan snapshot, applies the §88 four-condition screen
(postable>=1%, depth>=20, not crossed, vol24>=$500, maker free), drops weather
tag markets (the weather desk has its own pipeline), requires end > now+4h, and
merges with the previous nonweather_universe.json so an already-tracked market
is not dropped mid-life (membership shrinks through expiry, like the weather
merge_universe rule).  Capped by score: postable * min(depth,200) * sqrt(vol24).

Output: data/tape/nonweather_universe.json  (rows shaped like universe.json)

Run: python3 scripts/nonweather_universe.py [--cap 100]
"""
import os, sys, json, glob, time, math, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tag_persistence import screen
from pmlib import atomic_write_json
from recorder import parse_end

OUT = 'data/tape/nonweather_universe.json'


def cid_of(r):
    return r.get('conditionId') or r.get('cond')


def score_of(r):
    try:
        postable = float(r.get('postable') or 0)
        depth = float(r.get('depth') or 0)
        vol24 = float(r.get('vol24') or 0)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not (math.isfinite(postable) and math.isfinite(depth)
            and math.isfinite(vol24)):
        return 0.0
    if postable <= 0 or depth <= 0 or vol24 <= 0:
        return 0.0
    return postable * min(depth, 200) * math.sqrt(vol24)


def build_rows(snap, now=None, cap=100, old=None):
    now = time.time() if now is None else now
    cand = [r for r in screen(snap)
            if 'weather' not in (r.get('tags') or [])
            and r.get('yes_token') and r.get('no_token')
            and parse_end(r.get('end') or '') > now + 4 * 3600
            and cid_of(r)]
    cand.sort(key=score_of, reverse=True)
    rows, seen = [], set()
    if not isinstance(old, list):
        old = []
    for r in old:
        if not isinstance(r, dict):
            continue
        if parse_end(r.get('end') or '') < now or r.get('conditionId') in seen:
            continue
        seen.add(r['conditionId'])
        rows.append(r)
    for r in cand:
        c = cid_of(r)
        if c in seen:
            continue
        seen.add(c)
        rows.append(dict(event=r.get('slug'), bucket='', slug=r.get('slug'),
                         conditionId=c, yes=r['yes_token'], no=r['no_token'],
                         tick=r.get('tick') or 0.001, vol24=r.get('vol24') or 0,
                         end=r.get('end'), score=round(score_of(r), 3),
                         tags=r.get('tags') or []))
    if cap and len(rows) > cap:
        keep = [r for r in rows if 'score' not in r]          # legacy/old rows win
        rest = sorted([r for r in rows if 'score' in r],
                      key=lambda r: -(r.get('score') or 0))
        rows = keep + rest[:max(0, cap - len(keep))]
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cap', type=int, default=100)
    a = ap.parse_args()
    files = sorted(glob.glob('data/snapshots/tags_scan_*.json'))
    if not files:
        print('no tags_scan snapshots'); return
    snap = json.load(open(files[-1]))
    if not isinstance(snap, list):
        raise ValueError(f'{files[-1]}: nonweather snapshot is not a row list')
    old = []
    if os.path.exists(OUT):
        try:
            old = json.load(open(OUT))
        except Exception as exc:
            raise ValueError(f'{OUT}: unreadable nonweather universe: {exc}') from exc
        if not isinstance(old, list):
            raise ValueError(f'{OUT}: nonweather universe is not a row list')
    rows = build_rows(snap, cap=a.cap, old=old)
    atomic_write_json(OUT, rows)
    print(f"nonweather universe: {len(rows)} markets  (snapshot {files[-1]}, old kept "
          f"{sum(1 for r in rows if 'score' not in r)}) -> {OUT}")
    for r in rows[:12]:
        print(f"  {(r.get('slug') or '')[:52]:<53} vol24 {(r.get('vol24') or 0):>8.0f} "
              f"tick {r.get('tick')} tags {','.join(r.get('tags') or [])[:24]}")


if __name__ == '__main__':
    main()
