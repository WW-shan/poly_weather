#!/usr/bin/env python3
"""C1 step 2 readout: which cross-category candidates SURVIVE across scans?

tags_scan_*.json snapshots are full scans (9 tags x top markets).  This tool
screens every snapshot with the same four-condition filter as §88
(postable>=1%, depth>=20, not crossed, vol24>=$500, maker free), then counts in
how many scans each market appears and reports per-tag survival + the
persistent set.  Run it on 2026-10-20 (3 days of daily scans) to decide
whether the crypto threshold-ladder shadow desk is worth opening.

Run: python3 scripts/tag_persistence.py [--json out.json]
"""
import os, sys, json, glob, statistics, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def maker_free(r):
    return r.get('rate') in (0, None) or r.get('taker_only') is True


def screen(rows, min_space=0.01, min_depth=20.0, min_vol=500.0):
    out = []
    for r in rows:
        try:
            if (r.get('postable') or 0) < min_space:
                continue
            if (r.get('depth') or 0) < min_depth:
                continue
            if r.get('crossed'):
                continue
            if (r.get('vol24') or 0) < min_vol:
                continue
            if not maker_free(r):
                continue
        except Exception:
            continue
        out.append(r)
    return out


def persist(snaps, **kw):
    """snaps: list of row-lists (one per scan).  -> per-cond survival stats.

    Distinguishes SAMPLED (the row exists in that scan; the scanner only pulls
    the top-N markets per tag, so a missing row may simply not have been
    sampled) from PASSED (row exists AND meets the four-condition screen).
    """
    seen = {}
    for rows in snaps:
        by_cond = {}
        for r in rows:
            c = r.get('cond')
            if c:
                by_cond[c] = r
        for r in screen(rows, **kw):
            c = r.get('cond')
            e = seen.setdefault(c, dict(cond=c, slug=r.get('slug'), tags=r.get('tags'),
                                        n=0, n_sampled=0, space=[], depth=[], vol24=[],
                                        daily=None))
            e['n'] += 1
            e['space'].append(r.get('space') or 0)
            e['depth'].append(r.get('depth') or 0)
            e['vol24'].append(r.get('vol24') or 0)
            if r.get('daily') is not None:
                e['daily'] = r.get('daily')
        for c, r in by_cond.items():
            e = seen.setdefault(c, dict(cond=c, slug=r.get('slug'), tags=r.get('tags'),
                                        n=0, n_sampled=0, space=[], depth=[], vol24=[],
                                        daily=None))
            e['n_sampled'] += 1
    total = len(snaps)
    for e in seen.values():
        e['everywhere'] = (e['n'] == total)
        if e['space']:
            e['space_med'] = round(statistics.median(e['space']), 4)
            e['depth_med'] = statistics.median(e['depth'])
            e['vol24_med'] = statistics.median(e['vol24'])
        else:
            e['space_med'] = e['depth_med'] = e['vol24_med'] = 0
        e.pop('space'), e.pop('depth'), e.pop('vol24')
    return seen, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--glob', default='data/snapshots/tags_scan_*.json')
    ap.add_argument('--max-scans', type=int, default=0, help='0 = all; else latest N')
    ap.add_argument('--min-frac', type=float, default=0.5,
                    help='survival threshold: fraction of scans a market must pass')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    files = sorted(glob.glob(a.glob))
    if a.max_scans and len(files) > a.max_scans:
        files = files[-a.max_scans:]
    snaps = []
    for f in files:
        try:
            snaps.append(json.load(open(f)))
        except Exception:
            continue
    if not snaps:
        print('no scans found'); return
    seen, total = persist(snaps)
    per_tag = {}
    for e in seen.values():
        if e['n'] < 1:              # sampled only, never a candidate
            continue
        for t in (e.get('tags') or ['?']):
            per_tag.setdefault(t, []).append(e)
    print(f"scans analysed: {total}  ({files[0]} .. {files[-1]})")
    print(f"\n{'tag':<14}{'候选(任一扫描)':>14}{'全扫描存活':>12}")
    for t, es in sorted(per_tag.items(), key=lambda kv: -len(kv[1])):
        ev = sum(1 for e in es if e['everywhere'])
        print(f"{t:<14}{len(es):>14}{ev:>12}")
    need = max(1, int(total * a.min_frac + 0.999))     # ceil
    persistent = sorted([e for e in seen.values() if e['n'] >= need],
                        key=lambda e: -(e['vol24_med'] or 0))
    print(f"\n持续候选(≥{a.min_frac:.0%} 扫描, 即 ≥{need}/{total}): {len(persistent)}"
          f"   [全扫描存活 {sum(1 for e in seen.values() if e['everywhere'])}]")
    print(f"(判读注意: 每 tag 只取前 60 市场, '未过筛'≠退市; 下表含采样率。)")
    print(f"{'市场':<44}{'过筛':>5}{'采样':>5}{'space':>7}{'depth':>7}{'vol24':>9}{'$/天':>6} tag")
    for e in persistent[:20]:
        print(f"{(e['slug'] or '')[:43]:<44}{e['n']:>5}{e['n_sampled']:>5}"
              f"{e['space_med']:>6.2%}{e['depth_med']:>7.0f}"
              f"{e['vol24_med']:>9.0f}{(e['daily'] if e['daily'] is not None else 0):>6.0f} "
              f"{','.join(e['tags'] or [])[:14]}")
    if a.json:
        json.dump(dict(scans=total, persistent=persistent), open(a.json, 'w'), indent=1)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
