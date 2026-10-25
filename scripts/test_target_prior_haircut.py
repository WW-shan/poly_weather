#!/usr/bin/env python3
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_prior_haircut as tph


def test_haircut_uses_clean_settled_no_fills_only():
    priors = {
        'low_0.80-0.85_24-48h': {'edge_c': 9.0},
        'q_0.85-0.88_3-12h': {'edge_c': 12.0},
        'q_0.88-0.90_3-12h': {'edge_c': 11.0},
        'q_0.90-0.92_3-12h': {'edge_c': 9.0},
        'q_0.92-0.95_3-12h': {'edge_c': 6.0},
    }
    replay = {
        'fills': [
            {'cond': 'low', 'leg': 'no', 'price': 0.82, 'size': 100.0},
            {'cond': 'q89', 'leg': 'no', 'price': 0.89, 'size': 50.0},
            {'cond': 'q91', 'leg': 'no', 'price': 0.91, 'size': 20.0},
            {'cond': 'paired', 'leg': 'no', 'price': 0.88, 'size': 99.0},
            {'cond': 'paired', 'leg': 'yes', 'price': 0.10, 'size': 99.0},
            {'cond': 'unresolved', 'leg': 'no', 'price': 0.87, 'size': 10.0},
        ],
        'settled': {
            'low': {'yes': False, 'no': True},
            'q89': {'yes': False, 'no': True},
            'q91': {'yes': True, 'no': False},
            'paired': {'yes': False, 'no': True},
        },
    }

    out = tph.summarize([replay], priors)

    assert out['shares'] == 170.0
    assert round(out['local_pnl_usd'], 6) == 5.3
    assert round(out['haircut_pnl_usd'], 6) == 16.3
    assert round(out['haircut_edge_c'], 6) == 9.588235
    assert out['unresolved_cost_usd'] == 8.7
    assert set(out['bands']) == {'low_0.80-0.85_24-48h',
                                 'q_0.88-0.90_3-12h',
                                 'q_0.90-0.92_3-12h'}


def main():
    test_haircut_uses_clean_settled_no_fills_only()
    print('target prior haircut tests: OK')


if __name__ == '__main__':
    main()
