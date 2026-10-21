#!/usr/bin/env python3
"""Pure-function regressions for dispute_watch.py."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import dispute_watch as dw


def main():
    assert dw.stage([]) == 'no UMA proposal indexed'
    assert dw.stage(['proposed']) == 'proposal in liveness'
    assert dw.stage(['proposed', 'disputed']) == 'in UMA DVM'
    assert dw.stage(['proposed', 'disputed', 'proposed']) == 're-proposed after dispute'
    print('UMA stage mapping                    : OK')

    row = dict(yes_delta=-4.0, no_delta=1.0)
    m = dict(question='Will X be 3C?', outcomePrices='["0.25", "0.75"]',
             umaResolutionStatuses=['proposed', 'disputed', 'proposed'],
             umaResolutionStatus='proposed')
    r = dw.annotate('0xabc', row, m)
    assert r['p_yes'] == 0.25, r
    assert r['expected_delta'] == -0.25, r          # .25*-4 + .75*1
    assert r['stage'] == 're-proposed after dispute'
    assert r['question'] == 'Will X be 3C?'
    # Gamma returns the history as a JSON STRING; it must not be iterated
    # character-by-character (which made stage() report the final ']').
    m2 = dict(m, umaResolutionStatuses='["proposed", "disputed", "proposed"]')
    assert dw.annotate('0xabc', row, m2)['stage'] == 're-proposed after dispute'
    print('price-weighted delta                 : OK')

    r2 = dw.annotate('0xdef', row, {})
    assert r2['p_yes'] is None and r2['expected_delta'] is None
    assert r2['stage'] == 'no UMA proposal indexed'
    print('missing market degrades gracefully   : OK')

    print('ALL DISPUTE-WATCH TESTS PASSED')


if __name__ == '__main__':
    main()
