#!/usr/bin/env python3
"""Regression for flatten_naked(): sell residual naked legs at the touch bid.

Locks the target-desk failure mode fix: after merges, any excess of one leg over
the other must be sellable at the recorded bid and booked as realized P&L,
optionally gated by a minimum quantity and a max acceptable loss fraction.
Run: python3 scripts/test_flatten.py
"""
import sys, os, io, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shadow


def run_case(cfg, positions, books, now=1000.0):
    cfg = dict(cfg)
    cfg.setdefault('flatten_grace', 0)   # tests default to immediate unless overridden
    st = dict(cash=100.0, realized=0.0, positions=positions, merged_sets=0.0)
    fh = io.StringIO()
    sold = shadow.flatten_naked(st, fh, books, cfg, now)
    evs = [json.loads(l) for l in fh.getvalue().splitlines() if l.strip()]
    return st, sold, evs


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol


def main():
    # 1) flag off -> no-op
    st, sold, evs = run_case({}, {'c1': dict(yes=10.0, no=0.0, yes_cost=5.0, no_cost=0.0)},
                             {'c1': dict(yes_bid=0.48, no_bid=0.5)})
    assert sold == 0.0 and st['positions']['c1']['yes'] == 10.0 and not evs

    # 2) naked YES 10 @ avg 0.5, bid 0.48 -> sell, realized -0.20, cash +4.80
    st, sold, evs = run_case({'flatten_naked': True},
                             {'c1': dict(yes=10.0, no=0.0, yes_cost=5.0, no_cost=0.0)},
                             {'c1': dict(yes_bid=0.48, no_bid=0.5)})
    assert approx(sold, 10.0)
    assert approx(st['positions']['c1']['yes'], 0.0) and approx(st['positions']['c1']['yes_cost'], 0.0)
    assert approx(st['realized'], -0.2), st['realized']
    assert approx(st['cash'], 104.8), st['cash']
    assert evs and evs[0]['ev'] == 'flatten' and evs[0]['leg'] == 'yes'

    # 3) balanced -> nothing
    st, sold, evs = run_case({'flatten_naked': True},
                             {'c1': dict(yes=10.0, no=10.0, yes_cost=5.0, no_cost=5.0)},
                             {'c1': dict(yes_bid=0.5, no_bid=0.5)})
    assert sold == 0.0 and not evs

    # 4) naked NO excess -> sells the NO leg only
    st, sold, evs = run_case({'flatten_naked': True},
                             {'c1': dict(yes=3.0, no=10.0, yes_cost=1.5, no_cost=7.0)},
                             {'c1': dict(yes_bid=0.5, no_bid=0.68)})
    assert approx(sold, 7.0) and evs[0]['leg'] == 'no'
    assert approx(st['positions']['c1']['no'], 3.0)  # min(yes,no) kept for merge

    # 5) flatten_min gate
    st, sold, evs = run_case({'flatten_naked': True, 'flatten_min': 5.0},
                             {'c1': dict(yes=3.0, no=0.0, yes_cost=1.5, no_cost=0.0)},
                             {'c1': dict(yes_bid=0.45, no_bid=0.5)})
    assert sold == 0.0 and not evs

    # 6) max_loss_frac gate: avg 0.5 bid 0.40 -> loss 20% > 10% -> skip
    st, sold, evs = run_case({'flatten_naked': True, 'flatten_max_loss_frac': 0.10},
                             {'c1': dict(yes=10.0, no=0.0, yes_cost=5.0, no_cost=0.0)},
                             {'c1': dict(yes_bid=0.40, no_bid=0.5)})
    assert sold == 0.0 and not evs
    # ... but allowed when within tolerance
    st, sold, evs = run_case({'flatten_naked': True, 'flatten_max_loss_frac': 0.30},
                             {'c1': dict(yes=10.0, no=0.0, yes_cost=5.0, no_cost=0.0)},
                             {'c1': dict(yes_bid=0.40, no_bid=0.5)})
    assert approx(sold, 10.0)

    # 7) grace period: one-sided but not yet old enough -> hold; then after grace -> sell
    cfg = {'flatten_naked': True, 'flatten_grace': 300}
    st = dict(cash=100.0, realized=0.0,
              positions={'c1': dict(yes=10.0, no=0.0, yes_cost=5.0, no_cost=0.0)}, merged_sets=0.0)
    fh = io.StringIO()
    assert shadow.flatten_naked(st, fh, {'c1': dict(yes_bid=0.48, no_bid=0.5)}, cfg, 1000.0) == 0.0
    assert st['positions']['c1'].get('naked_since') == 1000.0
    assert shadow.flatten_naked(st, fh, {'c1': dict(yes_bid=0.48, no_bid=0.5)}, cfg, 1100.0) == 0.0  # <300s
    assert approx(shadow.flatten_naked(st, fh, {'c1': dict(yes_bid=0.48, no_bid=0.5)}, cfg, 1400.0), 10.0)  # >=300s

    # 8) flatten_max_entry: hold expensive favourites, flatten cheap legs
    #    NO avg 0.80 (favourite) -> skipped; YES avg 0.20 (cheap) -> sold
    st, sold, evs = run_case({'flatten_naked': True, 'flatten_max_entry': 0.5},
                             {'c1': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
                              'c2': dict(yes=10.0, no=0.0, yes_cost=2.0, no_cost=0.0)},
                             {'c1': dict(yes_bid=0.19, no_bid=0.79),
                              'c2': dict(yes_bid=0.19, no_bid=0.79)})
    assert approx(sold, 10.0), sold
    assert len(evs) == 1 and evs[0]['cond'] == 'c2'
    assert approx(st['positions']['c1']['no'], 10.0)   # expensive NO held

    # 9) complete_naked: held YES avg 0.30, NO ask 0.65 -> buy 5 NO (lock 5c/sh)
    st = dict(cash=100.0, realized=0.0, merged_sets=0.0,
              positions={'c1': dict(yes=5.0, no=0.0, yes_cost=1.5, no_cost=0.0)})
    fh = io.StringIO()
    n = shadow.complete_naked(st, fh, {'c1': dict(yes_bid=0.28, yes_ask=0.32, no_bid=0.63, no_ask=0.65)},
                              {'complete_naked': True}, 1000.0)
    assert approx(n, 5.0)
    assert approx(st['positions']['c1']['no'], 5.0) and approx(st['positions']['c1']['no_cost'], 3.25)
    assert approx(st['cash'], 96.75)
    evs = [json.loads(l) for l in fh.getvalue().splitlines() if l.strip()]
    assert evs and evs[0]['ev'] == 'complete' and approx(evs[0]['lock'], 0.05)

    # 10) complete_naked: not profitable (0.30+0.72>0.99) -> skip; flag off -> skip
    st = dict(cash=100.0, realized=0.0, merged_sets=0.0,
              positions={'c1': dict(yes=5.0, no=0.0, yes_cost=1.5, no_cost=0.0)})
    fh = io.StringIO()
    assert shadow.complete_naked(st, fh, {'c1': dict(yes_bid=0.28, yes_ask=0.32, no_bid=0.70, no_ask=0.72)},
                                 {'complete_naked': True}, 1000.0) == 0.0
    assert shadow.complete_naked(st, fh, {'c1': dict(yes_bid=0.28, yes_ask=0.32, no_bid=0.63, no_ask=0.65)},
                                 {}, 1000.0) == 0.0

    # 11) complete_naked: a displayed zero ask depth is not infinite liquidity.
    st = dict(cash=100.0, realized=0.0, merged_sets=0.0,
              positions={'c1': dict(yes=5.0, no=0.0, yes_cost=1.5, no_cost=0.0)})
    fh = io.StringIO()
    assert shadow.complete_naked(
        st, fh, {'c1': dict(yes_bid=0.28, yes_ask=0.32, no_bid=0.63,
                            no_ask=0.65, no_ask_sz=0)},
        {'complete_naked': True}, 1000.0) == 0.0
    assert st['positions']['c1']['no'] == 0.0 and st['cash'] == 100.0

    print("test_flatten: all 11 cases passed")


if __name__ == '__main__':
    main()
