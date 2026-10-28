#!/usr/bin/env python3
"""C7: favourite-leg aggressiveness must move the >0.5 leg toward mid while
keeping the pair at or below $1 - min_edge."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quote_engine import quote_bucket

CFG = dict(size=20, min_size=5, min_edge=0.01, tick=0.001, improve=1,
           min_p_side=0.02, min_vol24=25, max_spread=0.15, mid_tol=0.02,
           min_mid=0.03, max_mid=0.97)


def bucket(yb, ya, nb, na):
    return dict(conditionId='c', yes_bid=yb, yes_ask=ya, no_bid=nb, no_ask=na,
                yes_bid_sz=100, no_bid_sz=100, tick=0.001, vol24=1000,
                yes_token='Y', no_token='N')


def run(b, **kw):
    cfg = dict(CFG); cfg.update(kw)
    yo, no, edge = quote_bucket(b, cfg, None, p_yes=0.5, p_alt=(b['yes_bid'] + b['yes_ask']) / 2)
    return yo, no, edge


def main():
    b = bucket(0.05, 0.15, 0.85, 0.95)   # No is the favourite; nmid = 0.90
    yo0, no0, e0 = run(b)
    yo1, no1, e1 = run(b, fav_improve_frac=0.5)
    assert no0 and no1, (no0, no1)
    assert abs(no0['price'] - 0.851) < 1e-9, no0['price']
    # 0.85 + 0.5*(0.90-0.85) = 0.875
    assert abs(no1['price'] - 0.875) < 2e-3, no1['price']
    assert yo1['price'] <= yo0['price'] + 1e-9
    assert no1['price'] + yo1['price'] <= 1 - 0.01 + 1e-9
    print("favourite leg moves toward mid (0.851 -> %.3f), pair <= 0.99: OK" % no1['price'])

    # tight book: no room without breaking the 1c edge -> improvement is given back
    bt = bucket(0.05, 0.06, 0.94, 0.95)
    yt, nt, et = run(bt, fav_improve_frac=0.5)
    assert nt and nt['price'] <= 0.9401, nt['price']
    assert yt['price'] + nt['price'] <= 1 - 0.01 + 1e-9
    print("tight book: pair cap holds, favourite stays at %.3f: OK" % nt['price'])

    # cheap leg is NOT the favourite: yes@0.05 is cheap, so improvement applies to No
    b2 = bucket(0.90, 0.94, 0.06, 0.10)  # Yes is the favourite
    yo2, no2, _ = run(b2, fav_improve_frac=0.5)
    assert yo2 and yo2['price'] > 0.901, yo2['price']
    assert yo2['price'] + no2['price'] <= 1 - 0.01 + 1e-9
    print("yes-favourite case also improves Yes (%.3f): OK" % yo2['price'])

    # C10: the >=0.90 leg is sized up, the cheap leg stays at base size
    b3 = bucket(0.05, 0.10, 0.90, 0.95)   # No is the favourite (>=0.90)
    yo3, no3, _ = run(b3, size=5, fav_size=10)
    assert no3 and no3['size'] == 10, no3
    assert yo3 and yo3['size'] == 5, yo3
    print("fav_size: >=0.90 leg sized up to 10, cheap stays 5: OK")

    # C16: configurable floor can also size up the 0.7-0.9 NO insurance leg.
    b3b = bucket(0.15, 0.20, 0.80, 0.85)   # No at 0.80, Yes at 0.15
    yo3b, no3b, _ = run(b3b, size=5, fav_size=10, fav_size_min=0.70)
    assert no3b and no3b['size'] == 10, no3b
    assert yo3b and yo3b['size'] == 5, yo3b
    print("fav_size_min=0.70: 0.80 NO sized up to 10, YES stays 5: OK")

    # Long-horizon tiering: up-size 0.80-0.90, cap the lower-edge 0.90-0.95
    # tail back to a smaller size.  The cap must not reduce the base size for
    # legs below the premium floor.
    b3c = bucket(0.14, 0.16, 0.84, 0.86)   # NO quote 0.841, below premium
    yo3c, no3c, _ = run(b3c, size=300, fav_size=300, fav_size_min=0.80,
                        premium_size=100, premium_size_min=0.90,
                        min_leg_price=0.80, max_leg_price=0.95)
    assert yo3c is None and no3c and no3c['size'] == 300, (yo3c, no3c)
    b3d = bucket(0.09, 0.11, 0.90, 0.92)   # NO quote 0.901, premium tail
    yo3d, no3d, _ = run(b3d, size=300, fav_size=300, fav_size_min=0.80,
                        premium_size=100, premium_size_min=0.90,
                        min_leg_price=0.80, max_leg_price=0.95)
    assert yo3d is None and no3d and no3d['size'] == 100, (yo3d, no3d)
    print("premium_size: NO 0.841 -> 300, NO 0.901 -> 100: OK")

    b3e = bucket(0.06, 0.08, 0.92, 0.94)   # NO quote 0.921, micro tail
    yo3e, no3e, _ = run(b3e, size=300, fav_size=300, fav_size_min=0.80,
                        premium_size=67, premium_size_min=0.90,
                        tail_size=5, tail_size_min=0.92,
                        min_leg_price=0.80, max_leg_price=0.95)
    assert yo3e is None and no3e and no3e['size'] == 5, (yo3e, no3e)
    print("tail_size: NO 0.921 -> 5 while 0.901 remains premium: OK")

    # C14: min_yes_mid blocks INITIATING the lottery YES leg, but a held NO
    # leg can still re-enable YES for a risk-free pair completion.
    b4 = bucket(0.05, 0.07, 0.93, 0.95)   # YES mid 0.06 < floor 0.10
    yo4, no4, _ = run(b4, size=5, min_yes_mid=0.10)
    assert yo4 is None and no4 is not None, (yo4, no4)
    print("min_yes_mid: no naked YES below 0.10, NO still quoted: OK")

    cfg5 = dict(CFG); cfg5.update(size=5, min_yes_mid=0.10)
    yo5, no5, _ = quote_bucket(b4, cfg5, inv=(0.0, 5.0, 0.0, 0.93),
                               p_yes=0.05, p_alt=(b4['yes_bid'] + b4['yes_ask']) / 2)
    assert yo5 is not None and yo5['size'] <= 5, (yo5, no5)
    print("min_yes_mid: pair completion still allowed when holding NO: OK")

    # C19: favourite-only floor blocks both cheap legs; pair completion can
    # re-enable the cheap leg when the expensive leg is already held.
    b6 = bucket(0.08, 0.10, 0.90, 0.92)   # Yes 0.09 cheap, No 0.91 favourite
    yo6, no6, _ = run(b6, size=5, min_leg_price=0.60)
    assert yo6 is None and no6 is not None, (yo6, no6)
    print("min_leg_price: cheap YES blocked, favourite NO quoted: OK")
    cfg7 = dict(CFG); cfg7.update(size=5, min_leg_price=0.60)
    yo7, no7, _ = quote_bucket(b6, cfg7, inv=(0.0, 5.0, 0.0, 0.90),
                               p_yes=0.09, p_alt=(b6['yes_bid'] + b6['yes_ask']) / 2)
    assert yo7 is not None, (yo7, no7)
    print("min_leg_price: pair completion re-enables cheap YES: OK")

    # Pair completion should use the whole risk-free budget, not sit at the
    # far-away touch.  Holding NO@0.80 leaves room to bid YES up to 0.19 while
    # still locking the 1c merge edge; the YES ask is 0.15, so a maker can bid
    # 0.14 and is much more likely to complete than at 0.051.
    b8 = bucket(0.05, 0.15, 0.85, 0.95)   # NO mid 0.90, held avg 0.80
    cfg8 = dict(CFG); cfg8.update(size=5, min_leg_price=0.60,
                                  pair_complete_at_cap=True)
    yo8, no8, _ = quote_bucket(b8, cfg8, inv=(0.0, 5.0, 0.0, 0.80),
                               p_yes=0.10, p_alt=(b8['yes_bid'] + b8['yes_ask']) / 2)
    assert yo8 is not None, (yo8, no8)
    assert abs(yo8['price'] - 0.14) < 1e-9, yo8['price']
    assert yo8['price'] <= 1 - 0.80 - 0.01 + 1e-9
    print("pair_complete_at_cap: cheap YES moves 0.051 -> %.3f: OK" % yo8['price'])

    # Optional cap fraction: interpolate from the ordinary touch bid (0.05)
    # toward the same 0.14 hard cap.  This must lower only completion bids,
    # never an ordinary quote, and must preserve the locked pair edge.
    for frac, want in ((0.0, 0.051), (0.5, 0.095), (1.0, 0.14)):
        cfg_frac = dict(cfg8, pair_complete_cap_fraction=frac)
        yo_frac, no_frac, _ = quote_bucket(
            b8, cfg_frac, inv=(0.0, 5.0, 0.0, 0.80),
            p_yes=0.10, p_alt=(b8['yes_bid'] + b8['yes_ask']) / 2)
        assert yo_frac is not None, (frac, yo_frac, no_frac)
        assert abs(yo_frac['price'] - want) < 1e-9, (frac, yo_frac['price'], want)
        assert yo_frac['price'] + 0.80 <= 1 - 0.01 + 1e-9, (frac, yo_frac)
    yo_plain, no_plain, _ = quote_bucket(
        b8, dict(cfg8, pair_complete_cap_fraction=0.5), inv=None,
        p_yes=0.10, p_alt=(b8['yes_bid'] + b8['yes_ask']) / 2)
    assert yo_plain is None and no_plain is not None, (yo_plain, no_plain)
    assert abs(no_plain['price'] - 0.851) < 1e-9, no_plain['price']
    print("pair_complete_cap_fraction: 0/0.5/1 -> 0.05/0.095/0.14; ordinary quote unchanged: OK")

    # Mirror the fraction test for a held YES leg.  The ordinary NO touch is
    # 0.051; the held YES inventory suppresses the YES improve, so the hard
    # cap is min(1 - 0.01 - 0.80, 1 - 0.01 - 0.85) = 0.14.
    b_no = bucket(0.85, 0.95, 0.05, 0.15)
    cfg_no = dict(cfg8)
    for frac, want in ((0.0, 0.051), (0.5, 0.095), (1.0, 0.14)):
        yo_no, no_no, _ = quote_bucket(
            b_no, dict(cfg_no, pair_complete_cap_fraction=frac),
            inv=(5.0, 0.0, 0.80, 0.0), p_yes=0.10, p_alt=0.10)
        assert no_no is not None, (frac, yo_no, no_no)
        assert abs(no_no['price'] - want) < 1e-9, (frac, no_no['price'], want)
        assert no_no['price'] + 0.80 <= 1 - 0.01 + 1e-9, (frac, no_no)
    print("pair_complete_cap_fraction (held YES): 0/0.5/1 -> 0.05/0.095/0.14: OK")

    # Optional passive hedge: with NO@0.93, the normal YES bid 0.051 would
    # make pair cost 0.981 and is already allowed; with a higher YES touch
    # (0.08), hedge_yes lowers it to the 0.06 cap and enables a risk-free pair.
    b9 = bucket(0.08, 0.10, 0.90, 0.92)
    cfg9 = dict(CFG); cfg9.update(size=5, min_yes_mid=1.0,
                                  min_leg_price=0.80, max_leg_price=0.95,
                                  hedge_yes=True)
    yo9, no9, _ = quote_bucket(b9, cfg9, inv=(0.0, 5.0, 0.0, 0.93),
                               p_yes=0.08, p_alt=(b9['yes_bid'] + b9['yes_ask']) / 2)
    assert yo9 is not None and yo9['price'] <= 0.06 + 1e-9, (yo9, no9)
    assert yo9['size'] <= 5, yo9
    print("hedge_yes: passive YES completion at %.3f: OK" % yo9['price'])

    # A high-priced NO can be hedged only when the entry-price gate allows it.
    # The quote above (NO mid 0.91, held avg 0.93) would otherwise complete at
    # the 0.05 cap even though the high band's paired edge is weak.
    b10 = bucket(0.12, 0.14, 0.86, 0.88)
    # size 10 leaves 5 shares after the held-NO rebalance, so the NO quote
    # remains a valid market order and the hedge gate is what is tested.
    cfg10 = dict(CFG); cfg10.update(size=10, min_yes_mid=1.0,
                                    min_leg_price=0.80, max_leg_price=0.95,
                                    hedge_yes=True, hedge_yes_max_no=0.90)
    yo10, no10, _ = quote_bucket(b10, cfg10, inv=(0.0, 5.0, 0.0, 0.93),
                                 p_yes=0.12,
                                 p_alt=(b10['yes_bid'] + b10['yes_ask']) / 2)
    assert yo10 is None, (yo10, no10)
    assert no10 is not None, (yo10, no10)
    print("hedge_yes_max_no: high-priced NO hedge suppressed: OK")

    # A held leg may complete a pair at a smaller locked edge than a fresh
    # initiation.  The touch pair here is $0.98 (2c) while initiation requires
    # 3c; without the exception quote_bucket used to return before it could
    # hedge the held NO.  pair_complete_min_edge=0.01 then uses the full room.
    b11 = bucket(0.16, 0.18, 0.82, 0.84)
    base11 = dict(CFG)
    base11.update(size=5, min_edge=0.03, min_yes_mid=1.0,
                  min_leg_price=0.80, max_leg_price=0.95,
                  hedge_yes=True, hedge_yes_max_no=0.85,
                  pair_complete_at_cap=True)
    yo11, no11, _ = quote_bucket(
        b11, base11, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.17, p_alt=0.17)
    assert yo11 is None and no11 is None, (yo11, no11)
    cfg11 = dict(base11, pair_complete_min_edge=0.03)
    yo12, no12, _ = quote_bucket(
        b11, cfg11, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.17, p_alt=0.17)
    assert yo12 is not None and abs(yo12['price'] - 0.15) < 1e-9, (yo12, no12)
    cfg_pair_only = dict(cfg11, pair_completion_only=True)
    yo_pair_only, no_pair_only, _ = quote_bucket(
        b11, cfg_pair_only, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.17, p_alt=0.17)
    assert yo_pair_only is not None and no_pair_only is None, (
        yo_pair_only, no_pair_only)
    cfg_delay = dict(cfg11, pair_complete_min_hold_hours=6.0)
    yo_young, no_young, _ = quote_bucket(
        b11, cfg_delay, inv=(0.0, 5.0, 0.0, 0.80, 0.0, 1.0),
        p_yes=0.17, p_alt=0.17)
    assert yo_young is None and no_young is None, (yo_young, no_young)
    yo_old, no_old, _ = quote_bucket(
        b11, cfg_delay, inv=(0.0, 5.0, 0.0, 0.80, 0.0, 7.0),
        p_yes=0.17, p_alt=0.17)
    assert yo_old is not None, (yo_old, no_old)
    cfg_cont = dict(CFG)
    cfg_cont.update(size=5, min_edge=0.03, min_yes_mid=1.0,
                    min_leg_price=0.80, max_leg_price=0.95,
                    no_pair_completion=True, no_continuation=True,
                    no_continuation_max_no=0.85, no_continuation_size=5)
    yo_cont, no_cont, _ = quote_bucket(
        b11, cfg_cont, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.17, p_alt=0.17)
    assert yo_cont is None and no_cont is not None, (yo_cont, no_cont)
    assert abs(no_cont['price'] - 0.82) < 1e-9, no_cont
    cfg_cont_high = dict(cfg_cont, no_continuation_max_no=0.75)
    yo_cont_high, no_cont_high, _ = quote_bucket(
        b11, cfg_cont_high, inv=(0.0, 5.0, 0.0, 0.80),
        p_yes=0.17, p_alt=0.17)
    assert yo_cont_high is None and no_cont_high is None, (
        yo_cont_high, no_cont_high)

    # no_continuation must not let an ordinary YES quote coexist with the
    # held-NO continuation when the two touches sum above $1.  The old code
    # bypassed the whole-pair edge check and emitted YES 0.728 + NO 0.274.
    b_cont_bad = bucket(0.728, 0.733, 0.274, 0.294)
    cfg_cont_bad = dict(CFG)
    cfg_cont_bad.update(size=5, min_edge=0.01, min_yes_mid=0.0,
                        min_leg_price=0.0, max_leg_price=1.0,
                        no_pair_completion=True, no_continuation=True)
    yo_bad, no_bad, _ = quote_bucket(
        b_cont_bad, cfg_cont_bad, inv=(0.0, 5.0, 0.0, 0.25),
        p_yes=0.70, p_alt=0.72)
    assert yo_bad is None and no_bad is not None, (yo_bad, no_bad)
    assert no_bad['price'] <= 0.294 + 1e-9, no_bad
    print("no_continuation: cannot emit losing YES+NO pair: OK")

    # Same exception with a pair-completion leg: held NO@0.80 permits a YES
    # completion at 0.098, but the ordinary NO continuation at 0.904 would make
    # the combined pair 1.002.  Keep the risk-free YES completion, drop NO.
    b_pair_cont = bucket(0.098, 0.101, 0.904, 0.914)
    cfg_pair_cont = dict(CFG)
    cfg_pair_cont.update(size=200, min_edge=0.02, min_yes_mid=0.0,
                         min_leg_price=0.80, max_leg_price=0.95,
                         hedge_yes=True, no_continuation=True)
    yo_pc, no_pc, _ = quote_bucket(
        b_pair_cont, cfg_pair_cont, inv=(0.0, 5.0, 0.0, 0.80),
        p_yes=0.83, p_alt=0.10)
    assert yo_pc is not None and no_pc is None, (yo_pc, no_pc)
    assert yo_pc['price'] + 0.80 <= 1 - 0.02 + 1e-9, yo_pc
    print("no_continuation: pair completion wins over losing continuation: OK")

    cfg12 = dict(base11, pair_complete_min_edge=0.01)
    yo13, no13, _ = quote_bucket(
        b11, cfg12, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.17, p_alt=0.17)
    assert yo13 is not None and abs(yo13['price'] - 0.17) < 1e-9, (yo13, no13)
    assert yo13['price'] + 0.80 <= 0.99 + 1e-9
    yo14, no14, _ = quote_bucket(
        b11, cfg11, inv=None, p_yes=0.17, p_alt=0.17)
    assert yo14 is None and no14 is None, (yo14, no14)
    cfg_single = dict(CFG)
    cfg_single.update(size=5, min_edge=0.03, min_yes_mid=1.0,
                      min_leg_price=0.80, max_leg_price=0.95,
                      allow_single_leg_init=True)
    yo15, no15, _ = quote_bucket(
        b11, cfg_single, inv=None, p_yes=0.17, p_alt=0.17)
    assert yo15 is None and no15 is not None, (yo15, no15)
    assert no15['price'] <= 0.82 + 1e-9, no15
    print("pair_complete_min_edge: held-leg completion bypasses initiation edge: OK")
    print("pair_completion_only: held-leg completion suppresses fresh NO: OK")
    print("pair_complete_min_hold_hours: young leg blocked, old leg allowed: OK")
    print("no_continuation: held-NO touch quote survives sub-3c touch edge: OK")
    print("allow_single_leg_init: blocked YES does not suppress NO: OK")

    # Pair completion must size to the UNMATCHED inventory, not the entire
    # opposite leg.  Holding 10 YES + 5 NO already has 5 complete pairs; there
    # is no unmatched NO, so a blocked YES must not be re-enabled just because
    # a NO leg exists.
    b_both = bucket(0.10, 0.12, 0.88, 0.90)
    cfg_both = dict(CFG)
    cfg_both.update(size=20, min_size=1, min_yes_mid=1.0,
                    min_leg_price=0.80, pair_complete_min_edge=0.01)
    yo_both, no_both, _ = quote_bucket(
        b_both, cfg_both, inv=(10.0, 5.0, 0.10, 0.80, 0.0, 0.0),
        p_yes=0.5, p_alt=0.5)
    assert yo_both is None, (yo_both, no_both)

    # Reverse: 5 YES + 10 NO has no unmatched YES, so the blocked NO side
    # must not be re-enabled either.
    cfg_both['min_leg_price'] = 0.90
    yo_rev, no_rev, _ = quote_bucket(
        b_both, cfg_both, inv=(5.0, 10.0, 0.10, 0.80, 0.0, 0.0),
        p_yes=0.5, p_alt=0.5)
    assert no_rev is None, (yo_rev, no_rev)

    # A favourite-size rule may size an ordinary quote, but it must not expand
    # a pair-completion quote beyond the 5 unmatched NO shares.
    b_pair = bucket(0.14, 0.16, 0.84, 0.86)
    cfg_pair = dict(CFG)
    cfg_pair.update(size=5, min_size=1, min_yes_mid=1.0,
                    min_leg_price=0.80, pair_complete_min_edge=0.01,
                    fav_size=200, fav_size_min=0.10)
    yo_pair, _no_pair, _ = quote_bucket(
        b_pair, cfg_pair, inv=(0.0, 5.0, 0.0, 0.80, 0.0, 0.0),
        p_yes=0.5, p_alt=0.5)
    assert yo_pair is not None and yo_pair['size'] == 5, yo_pair
    print("pair completion uses unmatched inventory only: OK")
    print("fav_size cannot expand pair completion: OK")

    print("\nALL FAV-IMPROVE TESTS PASSED")


if __name__ == '__main__':
    main()
