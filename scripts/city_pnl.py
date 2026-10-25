#!/usr/bin/env python3
"""C2: realised P&L by CITY (and by market) for the two shadow desks.

Merges carry the locked pair gain, settles carry the redemption P&L, and
flattens carry the residual-leg sale P&L; all are already per-condition in
events.jsonl.  ``complete`` is a taker purchase that creates the missing leg;
its gain is booked by the following merge, so it is reported as cost/count and
never added to realized a second time.  The city comes from the condition's
event slug, which the universe history (data/tape/universe_hist.jsonl) keeps
even after a market leaves the live universe.

  python3 scripts/city_pnl.py            # both arms
  python3 scripts/city_pnl.py --arm data/shadow --top 25
"""
import os, sys, json, glob, re, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

CITY_RE = re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
ARMS = ['data/shadow', 'data/shadow_vg']


def cond_city_map(hist='data/tape/universe_hist.jsonl', universe='data/tape/universe.json'):
    """conditionId -> (city, bucket).  Latest snapshot wins; both files feed it
    so a market that already rotated out is still attributable."""
    out = {}
    for path in (hist, universe):
        if not os.path.exists(path):
            continue
        with open(path) as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                rows = d.get('rows') if isinstance(d, dict) else d
                for r in rows or []:
                    c = r.get('conditionId')
                    slug = r.get('slug') or r.get('event') or ''
                    m = CITY_RE.search(slug)
                    if c and m:
                        out[c] = (m.group(1), r.get('bucket') or '')
    return out


def arm_pnl(arm_dir):
    """{cond: dict(merge=, settle=, flatten=, fills=, notional=, ...)} for one arm."""
    per = {}
    ev = os.path.join(arm_dir, 'events.jsonl')
    if os.path.exists(ev):
        with open(ev) as fh:
            for line in fh:
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                c = d.get('cond')
                if not c:
                    continue
                r = per.setdefault(c, dict(merge=0.0, settle=0.0, flatten=0.0,
                                           fills=0, notional=0.0, complete=0,
                                           complete_notional=0.0, cost_open=0.0))
                k = d.get('ev')
                if k == 'merge':
                    r['merge'] += float(d.get('gain') or 0)
                elif k == 'settle':
                    r['settle'] += float(d.get('pnl') or 0)
                elif k == 'flatten':
                    r['flatten'] += float(d.get('pnl') or 0)
                elif k == 'complete':
                    r['complete'] += 1
                    r['complete_notional'] += (float(d.get('price') or 0) *
                                               float(d.get('size') or 0))
                elif k == 'fill':
                    r['fills'] += 1
                    r['notional'] += float(d.get('price') or 0) * float(d.get('size') or 0)
    st_path = os.path.join(arm_dir, 'state.json')
    if os.path.exists(st_path):
        try:
            st = json.load(open(st_path))
        except Exception:
            st = {}
        for c, p in (st.get('positions') or {}).items():
            r = per.setdefault(c, dict(merge=0.0, settle=0.0, flatten=0.0,
                                       fills=0, notional=0.0, complete=0,
                                       complete_notional=0.0, cost_open=0.0))
            r['cost_open'] = float(p.get('yes_cost') or 0) + float(p.get('no_cost') or 0)
    return per


def by_city(per, cmap):
    agg, unknown = {}, 0
    for c, r in per.items():
        city = cmap.get(c, (None, None))[0]
        if not city:
            unknown += 1
            continue
        a = agg.setdefault(city, dict(conds=0, merge=0.0, settle=0.0, flatten=0.0,
                                      realized=0.0, fills=0, notional=0.0,
                                      complete=0, complete_notional=0.0, cost_open=0.0))
        a['conds'] += 1
        a['merge'] += r['merge']; a['settle'] += r['settle']; a['flatten'] += r['flatten']
        a['realized'] += r['merge'] + r['settle'] + r['flatten']
        a['fills'] += r['fills']; a['notional'] += r['notional']
        a['complete'] += r['complete']; a['complete_notional'] += r['complete_notional']
        a['cost_open'] += r['cost_open']
    return agg, unknown


def print_arm(name, agg, unknown, top):
    rows = sorted(agg.items(), key=lambda kv: -kv[1]['realized'])
    print(f'\n=== {name}  城市数 {len(rows)}  未映射条件 {unknown}')
    print(f"{'城市':<16}{'桶数':>5}{'realized':>10}{'merge':>9}{'settle':>9}"
          f"{'flatten':>9}{'成交':>7}{'名义额':>10}{'补腿':>7}{'在库成本':>10}")
    for city, a in rows[:top]:
        print(f"{city:<16}{a['conds']:>5}{a['realized']:>+10.2f}{a['merge']:>+9.2f}"
              f"{a['settle']:>+9.2f}{a['flatten']:>+9.2f}{a['fills']:>7}"
              f"{a['notional']:>10.0f}{a['complete']:>7}{a['cost_open']:>10.0f}")
    if len(rows) > top:
        tail = rows[top:]
        print(f"  ... 其余 {len(tail)} 城: realized {sum(a['realized'] for _c, a in tail):+.2f} "
              f"(最差: " + ', '.join(f"{c} {a['realized']:+.1f}" for c, a in tail[-3:]) + ')')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', action='append')
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    cmap = cond_city_map()
    out = {}
    for arm in (a.arm or ARMS):
        per = arm_pnl(arm)
        agg, unknown = by_city(per, cmap)
        print_arm(arm, agg, unknown, a.top)
        out[arm] = agg
    if a.json:
        json.dump(out, open(a.json, 'w'), indent=1)
        print(f'\n-> {a.json}')


if __name__ == '__main__':
    main()
