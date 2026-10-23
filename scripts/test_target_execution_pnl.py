"""Tests for the target execution-vs-settlement diagnostic."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_execution_pnl as tp


def test_no_outcomes_only_include_definite_results():
    rows = [
        dict(conditionId='win', outcome='No', curPrice=1.0, endDate='2026-10-15'),
        dict(conditionId='lose', outcome='No', curPrice=0.0, endDate='2026-10-16'),
        dict(conditionId='unknown', outcome='No', curPrice=0.5, endDate='2026-10-17'),
        dict(conditionId='yes', outcome='Yes', curPrice=1.0, endDate='2026-10-15'),
        dict(conditionId='old', outcome='No', curPrice=1.0, endDate='2026-10-13'),
    ]
    with tempfile.NamedTemporaryFile('w', suffix='.jsonl', delete=False) as f:
        for r in rows:
            f.write(json.dumps(r) + '\n')
        path = f.name
    try:
        out = tp.load_no_outcomes(path)
        assert out == {'win': (True, '2026-10-15'),
                       'lose': (False, '2026-10-16')}, out
    finally:
        os.unlink(path)


def test_match_fills_classifies_and_attributes_payout():
    books = {'c': [dict(ts=100, no_bid=0.80, no_ask=0.82)]}
    fills = [dict(cond='c', ts=110, price=0.80, size=10.0)]
    matched, missing, unresolved = tp.match_fills(
        fills, books, {'c': (True, '2026-10-15')})
    assert (missing, unresolved) == (0, 0)
    assert len(matched) == 1
    r = matched[0]
    assert r['cat'] == 'at_bid', r
    assert abs(r['won'] - 1.0) < 1e-9
    agg = tp.summarize(matched, 'cat')
    n, sh, cost, pay, pnl = agg[r['cat']]
    assert (n, sh) == (1, 10.0)
    assert abs(cost - 8.0) < 1e-9
    assert abs(pnl - 2.0) < 1e-9


if __name__ == '__main__':
    raise SystemExit('run with pytest')
