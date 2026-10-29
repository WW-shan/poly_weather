#!/usr/bin/env python3
"""Report real-winner coverage for one or more settlement cohorts.

The post_settle daemon counts only positions held by the legacy shadow arms.
Historical replay needs the FULL universe for a cohort, so this tool counts
each condition once from universe_hist and requires a definite winner in
settled_cache.  Near-0/1 prices are not winners.

Run:
  python3 scripts/cohort_coverage.py --end 2026-10-22T12:00:00Z \
      2026-10-23T12:00:00Z --family highest
  python3 scripts/cohort_coverage.py --end ... --json out.json
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pmlib


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def family_match(slug, family):
    if family == 'highest':
        return 'highest-temperature' in slug
    if family == 'lowest':
        return 'lowest-temperature' in slug
    if family == 'temperature':
        return ('highest-temperature' in slug) or ('lowest-temperature' in slug)
    if family == 'weather':
        return any(x in slug for x in ('highest-temperature', 'lowest-temperature',
                                       'precipitation', 'snow'))
    if family == 'all':
        return True
    raise ValueError(f'unknown family {family!r}')


def load_due(universe_path, family):
    due = {}
    end_by_cond = {}
    for lineno, row in pmlib.iter_jsonl(
            universe_path, strict=True, require_object=True):
        rows = row.get('rows')
        if not isinstance(rows, list):
            raise ValueError(f'{universe_path}:{lineno}: rows is not a list')
        for r in rows:
            if not isinstance(r, dict):
                raise ValueError(f'{universe_path}:{lineno}: row is not an object')
            slug = str(r.get('slug') or '')
            if not family_match(slug, family):
                continue
            cond, end = r.get('conditionId'), r.get('end')
            if not isinstance(cond, str) or not cond:
                raise ValueError(f'{universe_path}:{lineno}: conditionId missing')
            if not isinstance(end, str) or not end or pmlib.utc_epoch(end) is None:
                raise ValueError(f'{universe_path}:{lineno}: end missing/invalid for {cond}')
            old_end = end_by_cond.setdefault(cond, end)
            if old_end != end:
                raise ValueError(
                    f'{universe_path}:{lineno}: conflicting end for {cond}: '
                    f'{old_end!r} != {end!r}')
            due.setdefault((end, cond), r)
    return due


def coverage_for(due, cache, end):
    conds = sorted({c for e, c in due if e == end})
    resolved = [c for c in conds if definite_winner(cache.get(c))]
    missing = [c for c in conds if c not in cache]
    unresolved = [c for c in conds if c in cache and not definite_winner(cache.get(c))]
    return dict(end=end, due=len(conds), resolved=len(resolved),
                coverage=len(resolved) / len(conds) if conds else 0.0,
                missing=len(missing), missing_sample=missing[:10],
                invalid=len(unresolved), invalid_sample=unresolved[:10])


def definite_winner(row):
    """True only for a genuine 0/1 settlement, never a near-price or conflict."""
    if not isinstance(row, dict):
        return False
    yes, no = row.get('yes'), row.get('no')
    return (isinstance(yes, bool) and isinstance(no, bool) and yes != no)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--end', action='append', required=True,
                    help='cohort endDate ISO; repeat for multiple cohorts')
    ap.add_argument('--family', default='highest',
                    choices=('highest', 'temperature', 'lowest', 'weather', 'all'))
    ap.add_argument('--universe', default='data/tape/universe_hist.jsonl')
    ap.add_argument('--cache', default='data/settled_cache.json')
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    cache = pmlib.load_json_strict(a.cache) if os.path.exists(a.cache) else {}
    if not isinstance(cache, dict):
        raise ValueError(f'{a.cache}: cache root is not an object')
    due = load_due(a.universe, a.family)
    out = []
    print(f'cohort coverage  family={a.family}  cache={len(cache):,}')
    print(f'{"cohort":24} {"due":>6} {"resolved":>9} {"coverage":>9} {"missing":>8}')
    for end in a.end:
        row = coverage_for(due, cache, end)
        out.append(row)
        print(f'{end:24} {row["due"]:6d} {row["resolved"]:9d} '
              f'{row["coverage"]:9.1%} {row["missing"]:8d}')
    if a.json:
        pmlib.atomic_write_json(a.json, out)
        print('wrote', a.json)


if __name__ == '__main__':
    main()
