#!/usr/bin/env python3
"""C3: monetise Polymarket liquidity rewards for the weather desk (pure calc).

Official scoring (docs.polymarket.com/programs/liquidity-rewards), pinned:
  S(v,s) = ((v - s)/v)^2        v = rewardsMaxSpread (cents), s = distance from
                                the size-cutoff-adjusted midpoint; orders with
                                size < rewardsMinSize score ZERO.
  Q_one  = sum of S*size over BIDs on m and ASKs on m'   (the complement)
  Q_two  = sum of S*size over ASKs on m and BIDs on m'
  Q_min  = max(min(Q_one,Q_two), max(Q_one,Q_two)/c), c=3, if mid in [0.10,0.90]
           min(Q_one,Q_two)                            outside that band
  reward share per market = Q_epoch / sum over makers (minute samples, 1440/day).

Our desk ALWAYS bids both legs (YES bid on m -> Q_one; NO bid on m' -> Q_two),
i.e. the two-sided pattern the programme boosts.  What we cannot see is the
competition's Q_min sum, so the pool figures are ceilings; and the "adjusted"
midpoint is approximated by the plain touch midpoint (documented in FINDINGS).

Units (docs /market-data/market-details): rewardsMinSize = shares, rewardsMaxSpread
= cents, rewardsDailyRate = $ available per day during the allocation window.
Only the allocation ACTIVE today counts; inactive entries are ignored.

Usage:
  python3 scripts/rewards_yield.py                 # both arms' states, full universe
  python3 scripts/rewards_yield.py --json data/snapshots/rewards_2026-10-17.json
"""
import os, sys, json, glob, time, argparse, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from quote_engine import quote_bucket

CACHE = 'data/raw'
CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_vol24=25, max_spread=0.15, mid_tol=0.02, min_p_side=0.02)


# ------------------------------------------------------------------ reward meta
def pick_allocation(clob, today=None):
    """(daily, start, end) for the allocation active today; falls back to the
    highest rate when none matches (e.g. future-dated test configs)."""
    import datetime as _dt
    today = today or _dt.date.today().isoformat()

    def _f(x, d=0.0):
        try:
            return float(x)
        except (TypeError, ValueError):
            return d

    best = (0.0, None, None)
    for cr in clob or []:
        daily = _f(cr.get('rewardsDailyRate'))
        start, end = cr.get('startDate'), cr.get('endDate')
        active = (not start or str(start) <= today) and (not end or str(end) >= today)
        if active and daily > 0:
            return daily, start, end, True
        if daily > best[0]:
            best = (daily, start, end)
    return best[0], best[1], best[2], False


def load_reward_meta(cache_dir=CACHE):
    """cond -> {rew_min, rew_spread, daily, start} from every cached gamma payload."""
    meta = {}

    def walk(o):
        if isinstance(o, dict):
            if 'conditionId' in o and 'rewardsMinSize' in o and o.get('rewardsMinSize') is not None:
                daily, start, _end, active = pick_allocation(o.get('clobRewards'))
                try:
                    meta[o['conditionId']] = dict(
                        rew_min=float(o['rewardsMinSize']),
                        rew_spread=float(o.get('rewardsMaxSpread') or 0),
                        daily=(daily if active else 0.0), start=start,
                        active=active, slug=o.get('slug', ''))
                except (TypeError, ValueError):
                    pass
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    for f in glob.glob(os.path.join(cache_dir, '*.json')):
        try:
            walk(json.load(open(f)))
        except Exception:
            continue
    return meta


# ------------------------------------------------------------------ scoring
def order_score(price, mid, v_cents, size, rew_min):
    """(S, eligible).  S is zero when the order misses the size cutoff or the
    spread band; s (cents) is clamped into [0, v]."""
    if not price or size is None or size < rew_min or v_cents <= 0:
        return 0.0, False
    s = abs(price - mid) * 100.0
    if s > v_cents:
        return 0.0, False
    r = (v_cents - s) / v_cents
    return r * r, True


def q_min(q_one, q_two, mid):
    if 0.10 <= mid <= 0.90:
        return max(min(q_one, q_two), max(q_one, q_two) / 3.0)
    return min(q_one, q_two)


def is_quote_book(book):
    """Return True only for a normal numeric book, never a tombstone."""
    if not isinstance(book, dict) or book.get('empty') is True:
        return False
    try:
        prices = [float(book[k]) for k in
                  ('yes_bid', 'yes_ask', 'no_bid', 'no_ask')]
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    return (all(math.isfinite(p) and 0.0 <= p <= 1.0 for p in prices)
            and prices[0] <= prices[1] and prices[2] <= prices[3])


# ------------------------------------------------------------------ inputs
def latest_probs():
    fs = sorted(glob.glob('data/weather/probs_*.json'))
    if not fs:
        return {}
    d = json.load(open(fs[-1]))
    return {r['cond']: r['p_yes'] for r in d['rows']}


def universe_rows():
    rows = json.load(open('data/tape/universe.json'))
    return rows if isinstance(rows, list) else rows.get('rows', [])


def books_from_states(arms, keep=300):
    """Latest book per cond across the arms' state.json (_books_last)."""
    books = {}
    now = time.time()
    for arm in arms:
        p = os.path.join(arm, 'state.json')
        if not os.path.exists(p):
            continue
        try:
            st = json.load(open(p))
        except Exception:
            continue
        for c, b in (st.get('_books_last') or {}).items():
            if not is_quote_book(b):
                continue
            try:
                ts = float(b.get('ts'))
            except (TypeError, ValueError, OverflowError):
                continue
            if (not math.isfinite(ts) or ts <= 0
                    or ts > now + 300 or now - ts > keep):
                continue
            if c not in books or ts > float(books[c]['ts']):
                books[c] = b
    return books


# ------------------------------------------------------------------ analysis
_META = {}


def analyse(cfg=CFG):
    global _META
    meta = load_reward_meta()
    _META = meta
    pys = latest_probs()
    books = books_from_states(['data/shadow', 'data/shadow_vg'])
    uni = universe_rows()
    out = []
    for r in uni:
        c = r['conditionId']
        m = meta.get(c)
        b = books.get(c)
        if not m or not b or c not in pys:
            continue
        row = dict(conditionId=c, bucket=r.get('bucket', ''), yes_token=r.get('yes'),
                   no_token=r.get('no'), tick=r.get('tick') or b.get('tick') or 0.001,
                   yes_bid=b['yes_bid'], yes_ask=b['yes_ask'],
                   no_bid=b['no_bid'], no_ask=b['no_ask'],
                   yes_bid_sz=b.get('yes_bid_sz', 0), no_bid_sz=b.get('no_bid_sz', 0),
                   vol24=r.get('vol24', 0), p_yes=pys[c])
        mid = (row['yes_bid'] + row['yes_ask']) / 2
        yo, no, edge = quote_bucket(row, cfg, None, pys[c], p_alt=mid)
        if not yo and not no:
            continue
        mid_no = 1.0 - mid
        v = m['rew_spread']
        s_y, ok_y = order_score(yo['price'], mid, v, yo['size'], m['rew_min']) if yo else (0, False)
        s_n, ok_n = order_score(no['price'], mid_no, v, no['size'], m['rew_min']) if no else (0, False)
        q1 = s_y * (yo['size'] if yo else 0)
        q2 = s_n * (no['size'] if no else 0)
        qm = q_min(q1, q2, mid)
        # counterfactual: bump a short leg up to rew_min when the touch depth allows
        bump_y = yo and ok_y is False and yo['size'] < m['rew_min'] and \
            (row['yes_bid_sz'] or 0) >= m['rew_min'] and abs(yo['price'] - mid) * 100 <= v
        bump_n = no and ok_n is False and no['size'] < m['rew_min'] and \
            (row['no_bid_sz'] or 0) >= m['rew_min'] and abs(no['price'] - mid_no) * 100 <= v
        sy2 = order_score(yo['price'], mid, v, m['rew_min'], m['rew_min'])[0] if bump_y else s_y
        sn2 = order_score(no['price'], mid_no, v, m['rew_min'], m['rew_min'])[0] if bump_n else s_n
        qm_bump = q_min(sy2 * (m['rew_min'] if bump_y else (yo['size'] if yo else 0)),
                        sn2 * (m['rew_min'] if bump_n else (no['size'] if no else 0)), mid)
        out.append(dict(cond=c, slug=r.get('slug') or m['slug'], bucket=row['bucket'],
                        rew_min=m['rew_min'], rew_spread=v, daily=m['daily'],
                        mid=mid, edge=edge,
                        qy=yo['price'] if yo else None, qy_sz=yo['size'] if yo else 0,
                        qn=no['price'] if no else None, qn_sz=no['size'] if no else 0,
                        s_y=s_y, s_n=s_n, ok_y=ok_y, ok_n=ok_n,
                        qmin=qm, qmin_bumped=qm_bump, bump=bump_y or bump_n,
                        bid_depth=min(row['yes_bid_sz'] or 0, row['no_bid_sz'] or 0)))
    return out


def agg(rows):
    q = [r for r in rows]
    elig = [r for r in q if r['qmin'] > 0]
    elig_b = [r for r in q if r['qmin_bumped'] > 0]
    pool = sum(r['daily'] for r in q if r['daily'] > 0)
    full = {}
    for r in universe_rows():
        m = _META.get(r['conditionId'])
        if m and m['daily'] > 0:
            full[r['conditionId']] = m['daily']
    return dict(
        pool_universe=round(sum(full.values()), 2),
        universe_markets_with_pool=len(full),
        quotable=len(q),
        both_legs=sum(1 for r in q if r['qy'] and r['qn']),
        eligible=len(elig),
        eligible_bumped=len(elig_b),
        pool_all=round(pool, 2),
        pool_eligible=round(sum(r['daily'] for r in elig if r['daily'] > 0), 2),
        pool_eligible_bumped=round(sum(r['daily'] for r in elig_b if r['daily'] > 0), 2),
        pool_missed=round(sum(r['daily'] for r in q
                              if r['daily'] > 0 and r['qmin'] <= 0), 2),
        bump_candidates=sum(1 for r in q if r['bump']),
    )


def print_table(rows, top=15):
    rows = sorted(rows, key=lambda r: (-r['daily'], -r['qmin']))
    print(f"{'市场(桶)':<34}{'min':>4}{'v¢':>4}{'$/天':>6}{'mid':>6}"
          f"{'我们 YES':>12}{'我们 NO':>12}{'Q_min':>9}{'加码后':>9}")
    for r in rows[:top]:
        name = (r['slug'] or r['cond'])[-33:]
        print(f"{name:<34}{r['rew_min']:>4.0f}{r['rew_spread']:>4.0f}{r['daily']:>6.0f}"
              f"{r['mid']:>6.3f}"
              f"{('%.3f x%d' % (r['qy'], r['qy_sz'])) if r['qy'] else '-':>12}"
              f"{('%.3f x%d' % (r['qn'], r['qn_sz'])) if r['qn'] else '-':>12}"
              f"{r['qmin']:>9.1f}{r['qmin_bumped']:>9.1f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default=None)
    ap.add_argument('--top', type=int, default=15)
    args = ap.parse_args()
    rows = analyse()
    a = agg(rows)
    print('=== C3 天气做市奖励金化(纯计算,竞争份额未知 -> 池子=上限)')
    for k, v in a.items():
        print(f'  {k:>20}: {v}')
    print()
    import re as _re
    pat = _re.compile(r'temperature-in-([a-z0-9-]+?)-on-')
    tops = {}
    for r in rows:
        if r['daily'] > 0:
            mm = pat.search(r['slug'] or '')
            if not mm:
                continue
            tops[mm.group(1)] = tops.get(mm.group(1), 0.0) + r['daily']
    top_cities = sorted(tops.items(), key=lambda kv: -kv[1])[:8]
    print('活跃奖励池 Top 城市($/天, 仅可报价子集): ' +
          ', '.join(f'{c} {v:.0f}' for c, v in top_cities))
    print()
    print_table(rows, args.top)
    # what the live desks actually rest right now
    print('\n=== 当前实际挂单(两盘 open intervals)')
    for arm in ('data/shadow', 'data/shadow_vg'):
        st = json.load(open(os.path.join(arm, 'state.json')))
        meta = load_reward_meta()
        op = [iv for iv in st['intervals'] if iv.get('t1') is None]
        ok = 0
        for iv in op:
            m = meta.get(iv['cond'])
            b = (st.get('_books_last') or {}).get(iv['cond'])
            if not m or not is_quote_book(b):
                continue
            mid = (b['yes_bid'] + b['yes_ask']) / 2
            price = iv['price'] if iv['leg'] == 'yes' else iv['price']
            mid_l = mid if iv['leg'] == 'yes' else 1 - mid
            _s, good = order_score(price, mid_l, m['rew_spread'], iv['size'], m['rew_min'])
            ok += 1 if good else 0
        print(f'  {arm}: {len(op)} 单, 符合奖励条件 {ok}')
    if args.json:
        json.dump(dict(summary=a, rows=rows), open(args.json, 'w'), indent=1)
        print(f'\n-> {args.json}')


if __name__ == '__main__':
    main()
