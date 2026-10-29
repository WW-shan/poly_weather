#!/usr/bin/env python3
"""Interim per-cohort preview while a settlement wave is still landing.

post_settle fires at 80% coverage; meanwhile the arms are already settling
positions.  This tool replays each arm's event log filtered to ONE cohort
(condition end == cohort) and prints merge / settle / realized-so-far, plus a
by-city breakdown of the settle bleed -- the quantity that decides the A/B.
Strictly a preview: the official numbers come from post_settle's report.

Run: python3 scripts/cohort_preview.py --cohort 2026-10-16T12:00:00Z
"""
import os, sys, json, re, argparse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pmlib

CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
ARMS = ('data/shadow', 'data/shadow_vg')


def cond_end_map(paths=('data/tape/universe_hist.jsonl', 'data/tape/universe.json')):
    ends, slugs = {}, {}
    for path in paths:
        if not os.path.exists(path):
            continue
        if path.endswith('.jsonl'):
            docs = (row for _lineno, row in pmlib.iter_jsonl(
                path, strict=True, require_object=True))
        else:
            docs = (pmlib.load_json_strict(path),)
        for d in docs:
            rows = d.get('rows') if isinstance(d, dict) else d
            if not isinstance(rows, list):
                raise ValueError(f'{path}: universe document has no row list')
            for r in rows or []:
                if not isinstance(r, dict):
                    raise ValueError(f'{path}: universe row is not an object')
                c = r.get('conditionId')
                if not isinstance(c, str) or not c:
                    raise ValueError(f'{path}: conditionId missing')
                end = r.get('end')
                if not isinstance(end, str) or not end or pmlib.utc_epoch(end) is None:
                    raise ValueError(f'{path}: end missing/invalid for {c}')
                if c in ends and ends[c] != end:
                    raise ValueError(f'{path}: conflicting end for {c}')
                ends[c] = end
                if r.get('slug'):
                    if c in slugs and slugs[c] != r['slug']:
                        raise ValueError(f'{path}: conflicting slug for {c}')
                    slugs[c] = r['slug']
    return ends, slugs


def load_events(path):
    if not os.path.exists(path):
        return []
    return [row for _lineno, row in pmlib.iter_jsonl(
        path, strict=True, require_object=True)]


def state_started(path):
    if not os.path.exists(path):
        return 0
    st = pmlib.load_json_strict(path)
    if not isinstance(st, dict):
        raise ValueError(f'{path}: state is not an object')
    return int(st.get('started', 0) or 0)


def summarize(events, end_of, cohort, slugs=None, since=0):
    """Aggregate one cohort's merge/settle/flatten P&L.

    ``complete`` is a taker purchase that creates the missing leg; its P&L is
    booked by the merge that immediately follows, so it is reported as cost,
    not added to realized a second time.  ``flatten`` sells a residual leg and
    carries its own realized P&L.
    """
    out = dict(merge=0.0, merge_n=0, settle=0.0, settle_n=0,
               flatten=0.0, flatten_n=0, complete=0.0, complete_n=0,
               by_city=collections.Counter())
    for e in events:
        if e.get('ts', 0) < since:
            continue
        c = e.get('cond')
        if not c or end_of.get(c) != cohort:
            continue
        if e.get('ev') == 'merge':
            out['merge'] += float(e.get('gain') or 0)
            out['merge_n'] += 1
        elif e.get('ev') == 'settle':
            pnl = float(e.get('pnl') or 0)
            out['settle'] += pnl
            out['settle_n'] += 1
            if slugs is not None:
                m = CITY_RE.search(slugs.get(c, '') or '')
                out['by_city'][m.group(1) if m else '?'] += pnl
        elif e.get('ev') == 'flatten':
            pnl = float(e.get('pnl') or 0)
            out['flatten'] += pnl
            out['flatten_n'] += 1
            if slugs is not None:
                m = CITY_RE.search(slugs.get(c, '') or '')
                out['by_city'][m.group(1) if m else '?'] += pnl
        elif e.get('ev') == 'complete':
            out['complete'] += float(e.get('size') or 0) * float(e.get('price') or 0)
            out['complete_n'] += 1
    out['realized'] = out['merge'] + out['settle'] + out['flatten']
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cohort', required=True)
    ap.add_argument('--arms', default=','.join(ARMS))
    a = ap.parse_args()
    ends, slugs = cond_end_map()
    print(f"cohort preview {a.cohort}  (official numbers: post_settle report)")
    for arm in a.arms.split(','):
        p = os.path.join(arm, 'events.jsonl')
        if not os.path.exists(p):
            continue
        sp = os.path.join(arm, 'state.json')
        try:
            since = state_started(sp)
            events = load_events(p)
        except Exception as exc:
            raise SystemExit(f'cohort_preview: refusing corrupt input '
                             f'{type(exc).__name__}: {exc}')
        s = summarize(events, ends, a.cohort, slugs, since=since)
        extra = ''
        if s['flatten_n']:
            extra += f" + flatten ${s['flatten']:+.2f} ({s['flatten_n']})"
        if s['complete_n']:
            extra += f" + complete ${s['complete']:.2f} ({s['complete_n']})"
        print(f"  {arm:<16} merge ${s['merge']:+.2f} ({s['merge_n']}) + "
              f"settle ${s['settle']:+.2f} ({s['settle_n']})"
              f"{extra} = ${s['realized']:+.2f}")
        worst = sorted(s['by_city'].items(), key=lambda kv: kv[1])[:6]
        if worst:
            label = 'settle/flatten' if s['flatten_n'] else 'settle'
            print(f"      {label} worst cities: " +
                  ', '.join(f"{c} {v:+.1f}" for c, v in worst))


if __name__ == '__main__':
    main()
