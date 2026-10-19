#!/usr/bin/env python3
"""Offline regression for batch_summary (E-milestone readout).

Run: python3 scripts/test_batch_summary.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import batch_summary as bs

REPORT = """
--- verdict (realized+settled, NOT eq_wx) ---
  data/shadow          realized $+361.47   merge $+557.63  settled $+0.00  (0 settled)
  data/shadow_vg       realized $+154.03   merge $+499.57  settled $+3.57  (6 settled)
  capital view (overlap window, from 10-14 11:04): +13.49% vs +8.84%  -> SYMMETRIC WINS ON CAPITAL
  value-gate minus symmetric: $-207.44  -> SYMMETRIC WINS
Brier 0.0623   (uniform-prior baseline 0.0826)   lower is better
 min_p  dead_n  dead_won  locked_n  locked_lost  contested
  0.02    2509         4         0            0       2122
  --- criterion 1 pooled (model vs market, paired) ---
  pooled  n=228  model 0.2144  market 0.1559  diff(model-market) +0.0585  t=+4.77  -> MARKET BETTER
  [ok  ] 5 gate scorecard  Brier 0.0623; min_p 0.02: dead 4/2509 WON, locked-lost 0; 13 catastrophic row(s) listed
ACCEPTED (6/6 acceptance nodes)
"""


def row(cohort, c1=True, acc=True):
    r = dict(cohort=cohort, sym_realized=100.0, vg_realized=50.0, delta=50.0,
             accept='6/6' if acc else 'no', delta_verdict='SYMMETRIC WINS')
    if c1:
        r['c1_verdict'] = 'MARKET BETTER'
    return r


def main():
    p = bs.parse_report(REPORT)
    assert p['sym_realized'] == 361.47 and p['vg_realized'] == 154.03, p
    assert abs(p['delta'] - 207.44) < 1e-9, p
    assert p['cap_sym_pct'] == 13.49 and p['cap_vg_pct'] == 8.84
    assert p['c1_n'] == 228 and p['c1_diff'] == 0.0585 and p['c1_t'] == 4.77
    assert p['c1_verdict'] == 'MARKET BETTER'
    assert p['accept'] == '6/6'
    assert p['brier'] == 0.0623
    assert p['dead_won_002'] == 4 and p['dead_n_002'] == 2509 and p['locked_lost_002'] == 0
    assert p['delta_verdict'] == 'SYMMETRIC WINS'
    print("parse_report: all fields                     : OK")

    # 10-16 report format: criterion1 prints "n= 48"/"t=+2.78" (space after =)
    REPORT2 = REPORT.replace("pooled  n=228  model 0.2144  market 0.1559  diff(model-market) +0.0585  t=+4.77",
                             "pooled  n= 48  model 0.2098  market 0.1205  diff(model-market) +0.0893  t=+2.78")
    p2 = bs.parse_report(REPORT2)
    assert p2['c1_n'] == 48 and p2['c1_t'] == 2.78 and p2['c1_diff'] == 0.0893, p2
    assert p2['c1_verdict'] == 'MARKET BETTER'
    print("parse_report: n= 48 spaced format            : OK")

    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c')])
    assert not ok and '3/4' in why, why
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), row('d')])
    assert ok, why
    # legacy 10-14 style batch (no c1/accept fields) + 3 modern good ones
    legacy = dict(cohort='legacy', sym_realized=1.0, vg_realized=0.5, delta=0.5,
                  delta_verdict='SYMMETRIC WINS')
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), row('d')])
    assert ok, why
    bad = row('e'); bad['c1_verdict'] = 'MODEL BETTER'
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), bad])
    assert not ok and 'direction' in why, why
    bad2 = row('f'); bad2['accept'] = '5/6'
    ok, why = bs.conclusion_ready([legacy, row('b'), row('c'), bad2])
    assert not ok and 'acceptance' in why, why
    cov = row('g'); cov['coverage_pct'] = 99.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), cov])
    assert not ok and 'coverage' in why, why
    cov['coverage_pct'] = 100.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), cov])
    assert ok, why
    # The report's delta_verdict is ERA-CUMULATIVE; the batch's own outcome is
    # batch_delta.  Regression: a batch can read "VALUE GATE WINS" cumulatively
    # while symmetric won the batch itself (10-18 precedent, CONCLUSION §2).
    mixed = row('h'); mixed['delta_verdict'] = 'VALUE GATE WINS'; mixed['batch_delta'] = 12.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), mixed])
    assert ok, why
    vgbatch = row('i'); vgbatch['delta_verdict'] = 'SYMMETRIC WINS'; vgbatch['batch_delta'] = -12.0
    ok, why = bs.conclusion_ready([row('a'), row('b'), row('c'), vgbatch])
    assert not ok and 'delta' in why, why
    print("conclusion_ready: batch delta beats cumulative verdict : OK")
    print("conclusion_ready: gate matrix                  : OK")

    def frow(cohort, bd, cov=100.0):
        r = row(cohort)
        r['batch_delta'] = bd
        r['coverage_pct'] = cov
        return r
    six = [frow('a', 10), frow('b', 20), frow('c', 30), frow('d', -5),
           frow('e', -7), frow('f', -9)]
    ok, why = bs.final_gate(six)
    assert ok and '3:3' in why and '门控可能有优势' in why, why
    four_two = [frow('a', 10), frow('b', 20), frow('c', 30), frow('d', -5),
                frow('e', 7), frow('f', -9)]
    ok, why = bs.final_gate(four_two)
    assert ok and '无稳定优势' in why, why
    six[0]['coverage_pct'] = 99.0
    ok, why = bs.final_gate(six)
    assert not ok and 'coverage' in why, why
    six[0]['coverage_pct'] = 100.0
    eight = four_two + [frow('g', 11), frow('h', 12)]
    ok, why = bs.final_gate(eight)
    assert ok and '同向' in why, why
    eight[-1]['batch_delta'] = -12
    ok, why = bs.final_gate(eight)
    assert ok and '冲突' in why, why
    print("final_gate: 3:3 / 4:2 / coverage          : OK")
    print("ALL BATCH_SUMMARY TESTS PASSED")


if __name__ == '__main__':
    main()
