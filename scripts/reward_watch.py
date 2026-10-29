#!/usr/bin/env python3
"""Estimate liquidity-reward accrual for an arm's ACTUAL resting orders.

Shadow P&L does not model rewards.  This tool reads an arm's open intervals
(the bids we are actually resting), scores each against the reward programme
(rules from rewards_yield.py), and reports the estimated daily reward run-rate
as a CEILING = daily_rate * our_Qmin/(our_Qmin + visible_touch_competition).
Competition deeper than the touch is invisible, so this is an upper bound.

Run: python3 scripts/reward_watch.py --arm data/shadow_rs [--arm ...] [--json out]
"""
import os, sys, json, time, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rewards_yield as ry


def comp_qmin(book, mid, v, rew_min):
    mid_no = 1.0 - mid
    sy, _ = ry.order_score(book.get('yes_bid'), mid, v, book.get('yes_bid_sz') or 0, rew_min)
    sn, _ = ry.order_score(book.get('no_bid'), mid_no, v, book.get('no_bid_sz') or 0, rew_min)
    return ry.q_min(sy * (book.get('yes_bid_sz') or 0), sn * (book.get('no_bid_sz') or 0), mid)


def arm_rewards(arm, meta, now=None):
    now = now or time.time()
    st = json.load(open(os.path.join(arm, 'state.json')))
    books = st.get('_books_last') or {}
    # group resting intervals by cond
    by_cond = {}
    for iv in st.get('intervals', []):
        if iv.get('t1') is not None and iv['t1'] < now:
            continue
        if (iv.get('remaining', iv.get('size', 0)) or 0) <= 1e-9:
            continue
        by_cond.setdefault(iv['cond'], []).append(iv)
    rows = []
    for cond, ivs in by_cond.items():
        m = meta.get(cond)
        if not m or not m.get('active') or m.get('daily', 0) <= 0:
            continue
        b = books.get(cond)
        if not ry.is_quote_book(b):
            continue
        mid = (b['yes_bid'] + b['yes_ask']) / 2
        v = m['rew_spread']; rew_min = m['rew_min']
        q_one = q_two = 0.0
        for iv in ivs:
            leg = iv['leg']; px = iv['price']; sz = iv.get('remaining', iv.get('size', 0)) or 0
            mid_leg = mid if leg == 'yes' else 1.0 - mid
            s, elig = ry.order_score(px, mid_leg, v, sz, rew_min)
            if not elig:
                continue
            # bids: YES bid -> q_one, NO bid -> q_two
            if leg == 'yes':
                q_one += s * sz
            else:
                q_two += s * sz
        our = ry.q_min(q_one, q_two, mid)
        comp = comp_qmin(b, mid, v, rew_min)
        share = our / (our + comp) if (our + comp) > 0 else 0.0
        est = m['daily'] * share
        if est > 0:
            rows.append(dict(cond=cond, slug=m.get('slug', '')[-28:], daily=m['daily'],
                             our_qmin=round(our, 3), comp_qmin=round(comp, 3),
                             share=round(share, 3), est=round(est, 3)))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--arm', action='append', required=True)
    ap.add_argument('--json', default=None)
    a = ap.parse_args()
    meta = ry.load_reward_meta()
    out = {}
    for arm in a.arm:
        try:
            rows = arm_rewards(arm, meta)
        except FileNotFoundError:
            print(f"{arm}: no state.json"); continue
        tot = sum(r['est'] for r in rows)
        # diagnostic: why $0?
        stt = json.load(open(os.path.join(arm, 'state.json')))
        now2 = time.time()
        act = [iv for iv in stt.get('intervals', [])
               if (iv.get('t1') is None or iv['t1'] >= now2)
               and (iv.get('remaining', iv.get('size', 0)) or 0) > 1e-9]
        sizes = sorted({iv.get('size') for iv in act})
        elig = [c for c in {iv['cond'] for iv in act}
                if c in meta and meta[c].get('active') and meta[c].get('daily', 0) > 0]
        out[arm] = dict(total_daily=round(tot, 2), markets=rows,
                        active_iv=len(act), reward_markets=len(elig), sizes=sizes)
        print(f"\n=== {arm}: estimated reward ceiling ${tot:.2f}/day over {len(rows)} markets ===")
        print(f"    [diag] active_iv={len(act)} reward-eligible markets={len(elig)} quote_sizes={sizes}")
        for r in sorted(rows, key=lambda x: -x['est'])[:10]:
            print(f"  ${r['est']:6.2f}/d  share={r['share']:.2f} ourQ={r['our_qmin']:.1f} compQ={r['comp_qmin']:.1f}  {r['slug']}")
    if a.json:
        json.dump(out, open(a.json, 'w'), indent=1)
        print('\nwrote', a.json)


if __name__ == '__main__':
    main()
