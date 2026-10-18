#!/usr/bin/env python3
"""C1: does the weather playbook transfer to OTHER Polymarket categories?

The weather edge is not "weather" -- it is four conditions: (a) maker fee <= 0,
(b) both legs quotable below $1 (a merge space), (c) enough taker flow that the
quotes actually fill, (d) a settlement rhythm that recycles capital.  This tool
measures (a)-(c) across tags with the SAME formula the weather engine uses:

    merge space = 1 - (best_yes_bid + best_no_bid)
    postable    = space - 2*tick        (improve both legs by one tick)

plus the bottleneck depth (min of the two bid sizes) and the book-consistency
check that kills the fake "two 1c lowball" edges.

  python3 scripts/scan_tags.py --per-tag 40
  python3 scripts/scan_tags.py --tags politics sports crypto --per-tag 60
"""
import os, sys, json, time, argparse, statistics as st
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from pmlib import fetch

GAMMA = 'https://gamma-api.polymarket.com'
CLOB = 'https://clob.polymarket.com'
DEFAULT_TAGS = ['politics', 'sports', 'crypto', 'business', 'economics',
                'geopolitics', 'tech', 'world', 'weather']


def markets_for_tag(tag, n):
    """Top-n markets of a tag.  NOTE: /markets IGNORES tag_slug (verified
    2026-10-17: nine tags returned the same global top list); the tag filter
    only works on /events, so pull events and flatten their markets."""
    d = fetch(f'{GAMMA}/events?closed=false&active=true&limit={n}'
              f'&order=volume24hr&ascending=false&tag_slug={tag}', force=True, ttl=900)
    ms = []
    for e in (d or []):
        for m in (e.get('markets') or []):
            if m.get('conditionId') and m.get('clobTokenIds'):
                ms.append(m)
    ms.sort(key=lambda m: -float(m.get('volume24hr') or 0))
    return ms[:n]


def books_for(tokens):
    out = {}
    for i in range(0, len(tokens), 100):
        chunk = tokens[i:i+100]
        d = fetch(f'{CLOB}/books', post=json.dumps([{'token_id': t} for t in chunk]),
                  out=f'/tmp/scan_tags_books_{os.getpid()}_{i}.json', force=True, ttl=300)
        if d:
            out.update({b['asset_id']: b for b in d})
    return out


def space_of(m, yes_book, no_book):
    """merge space / postable / depth / consistency for one market."""
    def touch(book, side):
        """Best price + size.  CLOB /books lists BOTH arrays with the best
        level LAST (verified against the tape on 2026-10-17: yes asks came back
        0.99,0.98,...,0.29 and the tape's yes_ask was 0.29).  Taking asks[0]
        silently returned the WORST ask and made taker sides look absurd
        (ask_sum ~= 2.0)."""
        lv = (book or {}).get(side) or []
        if not lv:
            return None, 0.0
        best = lv[-1]
        try:
            return float(best['price']), float(best.get('size') or 0)
        except Exception:
            return None, 0.0
    yb, ybs = touch(yes_book, 'bids')
    ya, _ = touch(yes_book, 'asks')
    nb, nbs = touch(no_book, 'bids')
    na, _ = touch(no_book, 'asks')
    tick = float(m.get('orderPriceMinTickSize') or 0.01)
    if None in (yb, nb, ya, na):
        return None
    space = 1 - (yb + nb)
    postable = space - 2 * tick
    depth = min(ybs, nbs)
    # NOTE: |mid_yes + mid_no - 1| is NOT a validity test for wide books -- the
    # mids are far apart there and the sum drifts for innocent reasons (first
    # version of this tool filtered 18/22 business candidates on that alone).
    # The real pathologies are a CROSSED book (stale) and an absurdly wide one
    # (dead market).  Taker-side sum is reported for context (>=1 = no taker arb).
    crossed = ya < yb or na < nb
    wide = (ya - yb) > 0.25 or (na - nb) > 0.25
    ask_sum = ya + na
    taker_cost = ask_sum - 1          # <0 => a taker merge arb is on the table
    return dict(space=space, postable=postable, depth=depth, tick=tick,
                yb=yb, nb=nb, ya=ya, na=na, ybs=ybs, nbs=nbs, ask_sum=ask_sum,
                taker_cost=taker_cost, crossed=crossed, wide=wide)


def fee_of(m):
    fs = m.get('feeSchedule') or {}
    return dict(rate=fs.get('rate'), taker_only=fs.get('takerOnly'),
                rebate=fs.get('rebateRate'),
                maker_bps=m.get('makerBaseFee'), taker_bps=m.get('takerBaseFee'),
                fees_enabled=m.get('feesEnabled'),
                rew_min=m.get('rewardsMinSize'), rew_spread=m.get('rewardsMaxSpread'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tags', nargs='+', default=DEFAULT_TAGS)
    ap.add_argument('--per-tag', type=int, default=40)
    ap.add_argument('--min-space', type=float, default=0.01)
    ap.add_argument('--min-depth', type=float, default=20)
    a = ap.parse_args()

    mk, tags_of = {}, {}
    for t in a.tags:
        for m in markets_for_tag(t, a.per_tag):
            c = m['conditionId']
            tags_of.setdefault(c, set()).add(t)
            mk.setdefault(c, m)
    print(f'markets collected: {len(mk)} over {len(a.tags)} tags', flush=True)

    tok = {}
    for c, m in mk.items():
        try:
            ids = json.loads(m.get('clobTokenIds') or '[]')
        except Exception:
            ids = []
        if len(ids) == 2:
            tok[c] = ids
    books = books_for([t for ids in tok.values() for t in ids])
    print(f'books fetched: {len(books)} / {2*len(tok)} token sides', flush=True)

    rows = []
    for c, m in mk.items():
        if c not in tok:
            continue
        yes_b, no_b = books.get(tok[c][0]), books.get(tok[c][1])
        s = space_of(m, yes_b, no_b)
        if not s:
            continue
        rows.append(dict(cond=c, slug=m.get('slug'), tags=sorted(tags_of[c]),
                         yes_token=tok[c][0], no_token=tok[c][1],
                         vol24=float(m.get('volume24hr') or 0),
                         liq=float(m.get('liquidityNum') or m.get('liquidity') or 0),
                         end=m.get('endDate'), **s, **fee_of(m),
                         ft=time.time()))
    rows.sort(key=lambda r: -(r['postable'] * min(r['depth'], 500)))
    os.makedirs('data/snapshots', exist_ok=True)
    out = f'data/snapshots/tags_scan_{int(time.time())}.json'
    json.dump(rows, open(out, 'w'))
    print(f'snapshot -> {out}  ({len(rows)} markets with both legs)\n')

    print(f"{'tag':<12}{'n':>4}{'maker免费':>10}{'中位space':>11}{'可挂>=1%':>10}"
          f"{'>1%深20流500':>13}{'中位depth':>10}{'中位vol24':>11}{'vol/depth':>10}")
    for t in a.tags:
        rs = [r for r in rows if t in r['tags']]
        if not rs:
            continue
        # maker is free iff the fee schedule charges takers only (or rate 0)
        free = sum(1 for r in rs if r['rate'] in (0, None) or r['taker_only'] is True)
        post = [r for r in rs if r['postable'] >= a.min_space and not r['crossed']]
        good = [r for r in post if r['depth'] >= a.min_depth and r['vol24'] >= 500]
        turn = st.median((r['vol24'] / r['depth']) if r['depth'] else 0 for r in rs)
        print(f"{t:<12}{len(rs):>4}{free:>10}"
              f"{st.median(r['space'] for r in rs):>10.2%}"
              f"{len(post):>10}{len(good):>13}"
              f"{st.median(r['depth'] for r in rs):>10.0f}"
              f"{st.median(r['vol24'] for r in rs):>11.0f}{turn:>10.0f}")

    cand = [r for r in rows if r['postable'] >= a.min_space and r['depth'] >= a.min_depth
            and not r['crossed'] and r['vol24'] >= 500
            and (r['rate'] in (0, None) or r['taker_only'] is True)]
    cand.sort(key=lambda r: -(r['postable'] * min(r['depth'], 200)
                              * (r['vol24'] ** 0.5)))
    print(f'\n可迁移候选(postable≥{a.min_space:.0%}、深度≥{a.min_depth:.0f}、未交叉、vol24≥$500、maker 免费): {len(cand)}')
    print(f"  {'市场':<46}{'space':>7}{'postable':>9}{'depth':>7}{'vol24':>10}{'ask和':>7}{'tick':>6} tag")
    for r in cand[:15]:
        print(f"  {r['slug'][:45]:<46}{r['space']:>6.2%}{r['postable']:>8.2%}"
              f"{r['depth']:>7.0f}{r['vol24']:>10.0f}{r['ask_sum']:>7.3f}{r['tick']:>6.3f} "
              f"{','.join(r['tags'])[:18]}")
    fees = {}
    for r in rows:
        fees.setdefault((r['rate'], r['taker_only'], r['rebate']), 0)
        fees[(r['rate'], r['taker_only'], r['rebate'])] += 1
    print('\nfeeSchedule (rate, takerOnly, rebate) x 市场数:')
    for k, v in sorted(fees.items(), key=lambda kv: -kv[1]):
        print(f'  {str(k):<28} {v}')
    tight = sum(1 for r in rows if r['postable'] < 0)
    thin = sum(1 for r in rows if r['postable'] >= a.min_space and r['depth'] < a.min_depth)
    print(f'\n对照: 被 tick 卡死 {tight}  有空间但深度<{a.min_depth:.0f} {thin}  '
          f'合计 {len(rows)}')


if __name__ == '__main__':
    main()
