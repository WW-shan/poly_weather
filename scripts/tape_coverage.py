#!/usr/bin/env python3
"""Audit book-tape silence for one settlement cohort.

Books are live-only snapshots: a gap cannot be backfilled, unlike the print
tape.  This tool reports the fraction of condition-hours with a gap larger
than --max-gap (default 30 min), plus the worst single gap.  Use
--held-only to restrict the denominator to conditions the shadow arms hold.

Run: python3 scripts/tape_coverage.py --cohort 2026-10-18T12:00:00Z --held-only
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib


def _same_timestamp(left, right):
    if left == right:
        return True
    a = pmlib.utc_epoch(str(left or ''))
    b = pmlib.utc_epoch(str(right or ''))
    return a is not None and b is not None and a == b


def cohort_conditions(paths, cohort):
    out = set()
    for path in paths:
        if not os.path.exists(path):
            continue
        if path.endswith('.jsonl'):
            for line in open(path):
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                rows = d.get('rows') if isinstance(d, dict) else d
                if not isinstance(rows, list):
                    continue
                for r in rows or []:
                    if (isinstance(r, dict) and _same_timestamp(r.get('end'), cohort)
                            and r.get('conditionId')):
                        out.add(r['conditionId'])
        else:
            try:
                rows = json.load(open(path))
            except Exception:
                continue
            if not isinstance(rows, list):
                continue
            for r in rows or []:
                if (isinstance(r, dict) and _same_timestamp(r.get('end'), cohort)
                        and r.get('conditionId')):
                    out.add(r['conditionId'])
    return out


def held_conditions(cohort, arms=('data/shadow', 'data/shadow_vg')):
    out = set()
    for arm in arms:
        p = os.path.join(arm, 'state.json')
        if not os.path.exists(p):
            continue
        try:
            st = json.load(open(p))
        except Exception:
            continue
        for c, pos in st.get('positions', {}).items():
            if not _same_timestamp(pos.get('end'), cohort):
                continue
            if pos.get('yes', 0) > 0 or pos.get('no', 0) > 0 or pos.get('settled'):
                out.add(c)
    return out


def compute(rows, conds, max_gap=1800):
    ts = {}
    n_rows = 0
    all_ts = []
    for d in rows:
        if not isinstance(d, dict):
            continue
        n_rows += 1
        c = d.get('cond')
        try:
            value = int(d.get('ts') or 0)
        except (TypeError, ValueError, OverflowError):
            continue
        if value >= 0:
            all_ts.append(value)
            if c in conds:
                ts.setdefault(c, []).append(value)
    span = silence = 0.0
    worst = 0
    per = []
    with_books = single = 0
    window_start = min(all_ts) if all_ts else None
    window_end = max(all_ts) if all_ts else None
    window = (window_end - window_start) if all_ts else 0
    for c in conds:
        vals = sorted(set(ts.get(c, [])))
        if vals:
            with_books += 1
        if len(vals) == 1:
            single += 1
        if all_ts:
            points = [window_start] + vals + [window_end]
            gaps = [b - a for a, b in zip(points, points[1:])
                    if b - a > max_gap]
        else:
            points, gaps = [], []
        sp = window
        sil = sum(gaps)
        span += sp
        silence += sil
        worst = max(worst, max(gaps, default=0))
        per.append(dict(cond=c, n=len(vals), span_min=round(sp / 60.0, 1),
                        silence_min=round(sil / 60.0, 1),
                        max_gap_min=round(max(gaps, default=0) / 60.0, 1)))
    return dict(conditions=len(conds), conditions_with_books=with_books,
                conditions_missing=max(0, len(conds) - with_books),
                conditions_single_book=single,
                coverage_complete=bool(conds and with_books == len(conds)
                                       and single == 0),
                window_start=window_start, window_end=window_end,
                book_rows=n_rows, span_hours=round(span / 3600.0, 2),
                silence_minutes=round(silence / 60.0, 1),
                silence_pct=(round(100.0 * silence / span, 2) if span else None),
                max_gap_minutes=round(worst / 60.0, 1), per_condition=per)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', required=True)
    ap.add_argument('--books', default='data/tape/books.jsonl')
    ap.add_argument('--universe', nargs='+',
                    default=['data/tape/universe_hist.jsonl', 'data/tape/universe.json'])
    ap.add_argument('--held-only', action='store_true')
    ap.add_argument('--max-gap', type=float, default=1800)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    conds = cohort_conditions(a.universe, a.cohort)
    if a.held_only:
        conds &= held_conditions(a.cohort)
    if not os.path.exists(a.books):
        print(f'books file not found: {a.books}', file=sys.stderr)
        return 1
    with open(a.books) as fh:
        out = compute((json.loads(line) for line in fh if line.strip()), conds,
                      max_gap=a.max_gap)
    out.update(cohort=a.cohort, generated=time.strftime('%Y-%m-%d %H:%M:%S'),
               books=a.books, max_gap_seconds=a.max_gap)
    print(f"cohort {a.cohort}  held_only={a.held_only}")
    print(f"  conditions {out['conditions_with_books']}/{out['conditions']} with books")
    print(f"  span {out['span_hours']:.2f} cond-h; silence {out['silence_minutes']:.1f} "
          f"cond-min ({out['silence_pct']}%); max gap {out['max_gap_minutes']:.1f} min")
    if a.json:
        pmlib.atomic_write_json(a.json, out)
        print(f'  -> {a.json}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
