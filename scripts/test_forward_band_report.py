#!/usr/bin/env python3
"""Offline tests for forward_band_report (no live state or network)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_band_report as fbr


def test_band_boundaries():
    assert fbr.price_band('no', 0.7999) == 'NO?'
    assert fbr.price_band('no', 0.80) == 'NO0.80-0.85'
    assert fbr.price_band('no', 0.85) == 'NO0.85-0.90'
    assert fbr.price_band('no', 0.90) == 'NO0.90-0.95'
    assert fbr.price_band('no', 0.95) == 'NO0.95'
    assert fbr.price_band('yes', 0.05) == 'YES<0.10'
    assert fbr.price_band('yes', 0.10) == 'YES0.10-0.20'


def test_settlement_and_unresolved_are_not_mixed(tmp_path):
    d = tmp_path / 'arm'
    d.mkdir()
    events = [
        {'ev': 'fill', 'cond': 'win', 'leg': 'no', 'price': 0.82,
         'size': 10.0, 'ts': 1},
        {'ev': 'fill', 'cond': 'lose', 'leg': 'no', 'price': 0.92,
         'size': 5.0, 'ts': 2},
        {'ev': 'fill', 'cond': 'open', 'leg': 'no', 'price': 0.88,
         'size': 7.0, 'ts': 3},
        {'ev': 'merge', 'cond': 'win', 'size': 1.0, 'gain': 0.5, 'ts': 4},
    ]
    (d / 'events.jsonl').write_text('\n'.join(json.dumps(x) for x in events) + '\n')
    (d / 'state.json').write_text(json.dumps({
        'realized': -2.48,
        'positions': {
            'win': {'slug': 'highest-temperature-in-a-on-october-24-2026-1c'},
            'lose': {'slug': 'highest-temperature-in-b-on-october-24-2026-2c'},
            'open': {'slug': 'highest-temperature-in-c-on-october-24-2026-3c'},
        },
    }))
    settled = {'win': {'no': True, 'yes': False},
               'lose': {'no': False, 'yes': True}}
    r = fbr.build_report(str(d), settled)
    assert r['fills'] == 3
    assert r['settle_pnl'] == 1.62 - 4.6
    assert r['merge_gain'] == 0.5
    assert r['realized'] == 1.62 - 4.6 + 0.5
    assert r['unresolved_cost'] == 7.0 * 0.88
    assert abs(r['bands']['NO0.80-0.85']['settle_edge_c'] - 18.0) < 1e-9
    assert r['bands']['NO0.85-0.90']['unresolved_shares'] == 7.0


if __name__ == '__main__':
    test_band_boundaries()
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as td:
        test_settlement_and_unresolved_are_not_mixed(Path(td))
    print('FORWARD BAND REPORT TESTS PASSED')
