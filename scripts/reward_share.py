#!/usr/bin/env python3
"""C3b: fold the §90 "solo ceiling" into a share estimate using the tape.

Competition is invisible in gamma, but the recorded books carry the best-level
sizes.  For each reward-pool market we assume every maker's visible touch size
scores at the touch's distance (S(v, |touch-mid|)), compute

    comp Q_min = q_min(S_yes*yes_bid_sz, S_no*no_bid_sz, mid)
    our share  ~ our Q_min / (our Q_min + comp Q_min)

and sum daily_rate * share over markets.  This is an UPPER bound on our share:
deeper competitor levels inside the band are invisible (only the touch is
recorded), and makers at better distances score more than the touch proxy.

Run: python3 scripts/reward_share.py [--json out.json]
"""
import os, sys, json, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import rewards_yield as ry


def comp_qmin_for(book, mid, v, rew_min):
    """Competitor Q_min proxy: the visible touch is treated as the whole
    competition, scored at the touch's own distance."""
    mid_no = 1.0 - mid
    s_yb, _ = ry.order_score(book['yes_bid'], mid, v, book.get('yes_bid_sz') or 0, rew_min)
    s_nb, _ = ry.order_score(book['no_bid'], mid_no, v, book.get('no_bid_sz') or 0, rew_min)
    return ry.q_min(s_yb * (book.get('yes_bid_sz') or 0),
                    s_nb * (book.get('no_bid_sz') or 0), mid)


def share(our_qmin, comp):
    tot = our_qmin + comp
    return (our_qmin / tot) if tot > 0 else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', default=None)
    a = ap.parse_args()

    rows = ry.analyse()
    books = ry.books_from_states(['data/shadow', 'data/shadow_vg'])
    total_solo = 0.0
    total_share = 0.0
    detail = []
    for r in rows:
        if r['daily'] <= 0 or r['qmin'] <= 0:
            continue
        b = books.get(r['cond'])
        if not b:
            continue
        comp = comp_qmin_for(b, r['mid'], r['rew_spread'], r['rew_min'])
        sh = share(r['qmin'], comp)
        total_solo += r['daily']
        total_share += r['daily'] * sh
        detail.append(dict(cond=r['cond'], slug=r['slug'], daily=r['daily'],
                           qmin=round(r['qmin'], 2), comp_qmin=round(comp, 2),
                           share=round(sh, 4)))
    detail.sort(key=lambda d: -d['daily'] * d['share'])
    print(f"参与估计的市场: {len(detail)}")
    print(f"solo 上限合计        ${total_solo:8.2f}/天")
    print(f"按触价竞争缩水后     ${total_share:8.2f}/天  "
          f"(= 上限的 {total_share/max(total_solo,1e-9):.1%};仍偏乐观:深层不可见)")
    print(f"\n{'市场':<40}{'$/天':>7}{'我方Q':>8}{'竞争Q':>8}{'份额':>8}")
    for d in detail[:12]:
        print(f"{d['slug'][-39:]:<40}{d['daily']:>7.0f}{d['qmin']:>8.1f}"
              f"{d['comp_qmin']:>8.1f}{d['share']:>8.1%}")
    if a.json:
        json.dump(dict(solo=round(total_solo, 2), share_est=round(total_share, 2),
                       detail=detail), open(a.json, 'w'), indent=1)
        print(f"\n-> {a.json}")


if __name__ == '__main__':
    main()
