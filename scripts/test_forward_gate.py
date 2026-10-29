#!/usr/bin/env python3
"""Unit checks for the forward go-live gate math."""
import json
import os, sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_gate as fg


def test_equity_gate_rejects_positive_realized_with_negative_mark():
    assert not fg.equity_ok(dict(realized=286.83, equity=-1711.4))
    assert fg.equity_ok(dict(realized=163.80, equity=319.40))


def test_forward_gate_stale_state_cannot_pass(tmp_path, monkeypatch, capsys):
    arm = tmp_path / 'shadow_stale'
    arm.mkdir()
    now = time.time()
    (arm / 'state.json').write_text(json.dumps(dict(
        started=now - 121 * 3600, last_cycle_ts=now - 3600,
        realized=100.0, eq_mkt=120.0, positions={})))
    (arm / 'events.jsonl').write_text('\n'.join([
        json.dumps(dict(ev='fill', cond='c', leg='yes', print_ts=now - 60000)),
        json.dumps(dict(ev='fill', cond='c', leg='no', print_ts=now - 60000)),
        json.dumps(dict(ev='fill', cond='c', leg='yes', print_ts=now - 40000)),
        json.dumps(dict(ev='merge', ts=now - 18000, gain=100.0)),
    ]) + '\n')
    monkeypatch.setattr(fg, 'CANDIDATES', [(str(arm), 'stale arm', 8000.0)])
    monkeypatch.setattr(fg.adv, 'load_mid_index', lambda conds: {})
    monkeypatch.setattr(fg.adv, 'fill_drifts',
                        lambda fills, idx, horizons: [dict(drift_600=0.0)])
    monkeypatch.setattr(sys, 'argv', ['forward_gate.py'])

    fg.main()

    out = capsys.readouterr().out
    assert 'WAIT (stale' in out, out
    assert 'PASS (a candidate meets all criteria)' not in out, out


def main():
    pts = fg.realized_curve([
        dict(ev='merge', ts=1, gain=2.0),
        dict(ev='fill', ts=2, size=1),
        dict(ev='merge', ts=3, gain=1.0),
        dict(ev='settle', ts=4, pnl=-5.0),
        dict(ev='merge', ts=5, gain=1.0),
    ])
    assert pts == [(1, 2.0), (3, 3.0), (4, -2.0), (5, -1.0)], pts
    assert abs(fg.max_drawdown(pts) - 5.0) < 1e-9, fg.max_drawdown(pts)
    assert abs(fg.max_drawdown([(1, -10.0), (2, -20.0)]) - 20.0) < 1e-9
    print("realized curve + maxDD: OK")

    end = 10 * 3600
    fills = [
        dict(cond='a', leg='yes', print_ts=1), dict(cond='a', leg='no', print_ts=2),
        dict(cond='b', leg='yes', print_ts=3),
        dict(cond='c', leg='yes', print_ts=end - 100),  # too recent -> excluded
    ]
    r, n = fg.pair_rate(fills, window=4 * 3600)
    assert n == 2 and abs(r - 0.5) < 1e-9, (r, n)  # a paired, b single
    print("pair rate (uncensored window): OK")
    print("\nALL FORWARD-GATE TESTS PASSED")


if __name__ == '__main__':
    main()


def test_no_pickoff_skips_undefined_metric(tmp_path, monkeypatch, capsys):
    arm = tmp_path / 'arm'
    arm.mkdir()
    now = time.time()
    (arm / 'state.json').write_text(json.dumps(dict(
        started=now - 200 * 3600, last_cycle_ts=now,
        realized=200.0, eq_mkt=200.0, positions={})))
    (arm / 'events.jsonl').write_text('\n'.join([
        json.dumps(dict(ev='fill', cond='c', leg='yes', print_ts=now - 10,
                        price=0.4, size=5)),
        json.dumps(dict(ev='fill', cond='c', leg='no', print_ts=now - 9,
                        price=0.5, size=5)),
    ]) + '\n')
    monkeypatch.setattr(fg, 'CANDIDATES', [(str(arm), 'no-pickoff', 8000.0)])
    monkeypatch.setattr(sys, 'argv', ['forward_gate.py', '--no-pickoff',
                                      '--min-age', '120'])
    fg.main()
    out = capsys.readouterr().out
    assert 'FORWARD GATE:' in out
