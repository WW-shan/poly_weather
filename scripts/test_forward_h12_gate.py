#!/usr/bin/env python3
"""Tests for the h12 120h gate runner."""
import hashlib
import datetime as dt
import json
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import forward_h12_gate as g


CAP_ARM = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
FIRST = '2026-10-20T00:00:00Z'
NOW = '2026-11-15T00:00:00Z'
MARKET_END = '2026-11-01T00:00:00Z'
OPEN_MARKET_END = '2026-11-20T00:00:00Z'


def _iso_utc(epoch):
    return dt.datetime.fromtimestamp(
        epoch, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _write_canonical_source(root, *, fills=250, size=10.0, price=0.8,
                            realized=975.0, equity=975.0,
                            last_cycle_ts=None, extra_events=None,
                            set_ev_size=True, ev_size_adjust=0,
                            settle_fills=True):
    first_ts = g.parse_utc(FIRST).timestamp()
    now_ts = g.parse_utc(NOW).timestamp()
    state_dir = os.path.join(root, 'data', CAP_ARM)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    for index in range(fills):
        ts = first_ts + 1 + index
        events.append(dict(
            ev='fill', ts=ts, print_ts=ts, cond='condition', leg='no',
            size=size, price=price))
    if fills and settle_fills:
        shares = fills * size
        cost = shares * price
        settled_pnl = shares - cost
        events.append(dict(
            ev='settle', ts=now_ts - 60, cond='condition', yes=0.0,
            no=shares, payout=shares, pnl=settled_pnl))
    events.extend(extra_events or ())
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    state = dict(
        started=first_ts,
        last_cycle_ts=(now_ts if last_cycle_ts is None else last_cycle_ts),
        cash=-2000.0, realized=realized, eq_mkt=equity, positions={},
        _end={'condition': MARKET_END}, _books_last={})
    if set_ev_size:
        state['ev_size'] = os.path.getsize(events_path) + ev_size_adjust
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(state, fh)
    return state_dir


def _write_under_cap_source(root):
    """Write a valid tape whose inventory never exceeds the $1,000 cap."""
    first_ts = g.parse_utc(FIRST).timestamp()
    now_ts = g.parse_utc(NOW).timestamp()
    state_dir = os.path.join(root, 'data', CAP_ARM)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    realized = 0.0
    ends = {}
    for batch in range(5):
        cond = f'condition-{batch}'
        batch_start = first_ts + 1 + batch * 120
        ts = batch_start
        for _ in range(50):
            events.append(dict(
                ev='fill', ts=ts, print_ts=ts, cond=cond, leg='no',
                size=10.0, price=0.8))
            ts += 1
        end_ts = batch_start + 60
        ends[cond] = _iso_utc(end_ts)
        payout = 50 * 10.0
        pnl = payout - 50 * 10.0 * 0.8
        events.append(dict(
            ev='settle', ts=end_ts + 1, cond=cond, yes=0.0, no=500.0,
            payout=payout, pnl=pnl))
        realized += pnl
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(
            started=first_ts, last_cycle_ts=now_ts, cash=-2000.0,
            realized=realized, eq_mkt=realized, positions={},
            _end=ends,
            _books_last={}, ev_size=os.path.getsize(events_path)), fh)
    return state_dir


def _write_dust_count_source(root):
    """Write 125 valid and 75 effectively-zero fills that game fill counts."""
    first_ts = g.parse_utc(FIRST).timestamp()
    now_ts = g.parse_utc(NOW).timestamp()
    state_dir = os.path.join(root, 'data', CAP_ARM)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    realized = 0.0
    ends = {}
    for batch in range(5):
        cond = f'dust-condition-{batch}'
        batch_start = first_ts + 1 + batch * 120
        ts = batch_start
        for _ in range(25):
            events.append(dict(
                ev='fill', ts=ts, print_ts=ts, cond=cond, leg='no',
                size=20.0, price=0.8))
            ts += 1
        end_ts = batch_start + 60
        ends[cond] = _iso_utc(end_ts)
        for _ in range(15):
            events.append(dict(
                ev='fill', ts=ts, print_ts=ts, cond=cond, leg='no',
                size=1e-12, price=0.8))
            ts += 1
        shares = 500.0 + 15e-12
        cost = shares * 0.8
        pnl = shares - cost
        events.append(dict(
            ev='settle', ts=end_ts + 1, cond=cond, yes=0.0, no=shares,
            payout=shares, pnl=pnl))
        realized += pnl
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(
            started=first_ts, last_cycle_ts=now_ts, cash=-2000.0,
            realized=realized, eq_mkt=realized, positions={},
            _end=ends,
            _books_last={}, ev_size=os.path.getsize(events_path)), fh)
    return state_dir


def _write_under_cap_merge_source(root):
    """Write a valid tape that closes inventory by merge instead of settle."""
    first_ts = g.parse_utc(FIRST).timestamp()
    now_ts = g.parse_utc(NOW).timestamp()
    state_dir = os.path.join(root, 'data', CAP_ARM)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    ts = first_ts + 1
    for batch in range(10):
        cond = f'merge-condition-{batch}'
        for leg in ('yes', 'no'):
            for _ in range(25):
                events.append(dict(
                    ev='fill', ts=ts, print_ts=ts, cond=cond, leg=leg,
                    size=10.0, price=0.4))
                ts += 1
        events.append(dict(
            ev='merge', ts=ts, cond=cond, size=250.0,
            yes_avg=0.4, no_avg=0.4, gain=50.0))
        ts += 1
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(
            started=first_ts, last_cycle_ts=now_ts, cash=-2000.0,
            realized=500.0, eq_mkt=500.0, positions={},
            _end={f'merge-condition-{i}': MARKET_END for i in range(10)},
            _books_last={}, ev_size=os.path.getsize(events_path)), fh)
    return state_dir


def _write_under_cap_flatten_source(root, event_type):
    """Write a valid tape that closes under-cap inventory by flattening."""
    first_ts = g.parse_utc(FIRST).timestamp()
    now_ts = g.parse_utc(NOW).timestamp()
    state_dir = os.path.join(root, 'data', CAP_ARM)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    ts = first_ts + 1
    realized = 0.0
    for batch in range(5):
        cond = f'flatten-condition-{batch}'
        for _ in range(50):
            events.append(dict(
                ev='fill', ts=ts, print_ts=ts, cond=cond, leg='no',
                size=10.0, price=0.8))
            ts += 1
        events.append(dict(
            ev=event_type, ts=ts, cond=cond, leg='no', size=500.0,
            avg=0.8, price=1.0, pnl=100.0))
        realized += 100.0
        ts += 1
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(
            started=first_ts, last_cycle_ts=now_ts, cash=-2000.0,
            realized=realized, eq_mkt=realized, positions={},
            _end={f'flatten-condition-{i}': MARKET_END for i in range(5)},
            _books_last={}, ev_size=os.path.getsize(events_path)), fh)
    return state_dir


def _write_open_inventory_source(root, *, state_positions=None):
    """Write four settled batches plus one final open 500 NO @ $0.80."""
    first_ts = g.parse_utc(FIRST).timestamp()
    now_ts = g.parse_utc(NOW).timestamp()
    state_dir = os.path.join(root, 'data', CAP_ARM)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    realized = 0.0
    ends = {}
    for batch in range(4):
        cond = f'closed-condition-{batch}'
        batch_start = first_ts + 1 + batch * 120
        ts = batch_start
        for _ in range(50):
            events.append(dict(
                ev='fill', ts=ts, print_ts=ts, cond=cond, leg='no',
                size=10.0, price=0.8))
            ts += 1
        end_ts = batch_start + 60
        ends[cond] = _iso_utc(end_ts)
        events.append(dict(
            ev='settle', ts=end_ts + 1, cond=cond, yes=0.0, no=500.0,
            payout=500.0, pnl=100.0))
        realized += 100.0
    ts = first_ts + 1 + 4 * 120
    for _ in range(50):
        events.append(dict(
            ev='fill', ts=ts, print_ts=ts, cond='open-condition', leg='no',
            size=10.0, price=0.8))
        ts += 1
    ends['open-condition'] = OPEN_MARKET_END
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(
            started=first_ts, last_cycle_ts=now_ts, cash=-1600.0,
            realized=realized, eq_mkt=900.0,
            positions=state_positions or {}, intervals=[],
            _end=ends, _books_last={},
            ev_size=os.path.getsize(events_path)), fh)
    return state_dir


def test_age_and_stages():
    first = '2026-10-24T00:00:00Z'
    stages, age = g.stages_for(first, '2026-10-25T00:00:00Z')
    assert age == 24.0 and stages == [], (age, stages)
    stages, age = g.stages_for(first, '2026-10-29T00:00:00Z')
    assert stages == ['120h'], (age, stages)
    stages, age = g.stages_for(first, '2026-11-23T00:00:00Z')
    assert stages == ['120h'], (age, stages)
    print('h12 gate stages                       : OK')


def test_command_uses_arm_start_and_gate_flags():
    cmd = g.gate_cmd('data/shadow_x', '2026-10-24T00:00:00Z')
    assert '--min-unit-c' in cmd and '3.83' in cmd
    assert '--long-term-days' not in cmd
    assert '--since' in cmd and '2026-10-24T00:00:00Z' in cmd
    assert 'data/shadow_x' in cmd
    print('h12 gate command shape                : OK')


def test_b_arm_uses_its_registered_4c_floor():
    name = 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-25T10:27:03Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for('shadow_x') == 3.83
    assert g.settle_lag_hours_for('shadow_x') == 0.0
    print('h12 gate per-arm unit floor            : OK')


def test_low200_arm_uses_same_registered_floor_and_lag():
    name = 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-27T08:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate low200 floor/lag              : OK')


def test_low250_arm_uses_same_registered_floor_and_lag():
    name = 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-27T09:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate low250 floor/lag              : OK')


def test_atcap_arm_uses_same_registered_floor_and_lag():
    name = 'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-27T15:26:42Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate at-cap floor/lag              : OK')


def test_lowonly_arm_uses_registered_floor_and_lag():
    name = 'shadow_combined_lowonly_m3_s250_atcap3c_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-28T00:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate low-only floor/lag            : OK')


def test_cap1000_arm_uses_registered_floor_and_lag():
    name = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    cmd = g.gate_cmd(f'data/{name}', '2026-10-29T00:00:00Z',
                     g.unit_c_for(name), g.settle_lag_hours_for(name))
    assert cmd[cmd.index('--min-unit-c') + 1] == '4'
    assert cmd[cmd.index('--settle-lag-hours') + 1] == '72'
    assert cmd[cmd.index('--min-fills') + 1] == '200'
    assert cmd[cmd.index('--min-buy') + 1] == '2000'
    assert g.unit_c_for(name) == 4.0
    assert g.settle_lag_hours_for(name) == 72.0
    print('h12 gate cap1000 floor/lag             : OK')


def test_verdict_parser_distinguishes_pass_and_fail():
    pass_row = (f'{CAP_ARM}  134.8  250  2500  1.20  '
                '4.20  975.00  975.00  1000  1.00  0  100.0%  PASS')
    fail_row = ('shadow_arm  720.0  250  2500  0.20  '
                '0.40  100.00  100.00  1000  1.00  0  100.0%  FAIL:unit  FAIL:event')
    assert g.verdict_from_output(pass_row, CAP_ARM, '120h') == 'PASS'
    assert g.verdict_from_output(fail_row, 'shadow_arm', '120h') == 'FAIL:unit'
    assert g.verdict_from_output('no row', 'shadow_arm', '120h') == 'UNDETERMINED'
    print('h12 gate verdict parsing              : OK')


def test_verdict_parser_does_not_terminalize_stale_wait():
    row = ('shadow_arm  134.8  250  2500  1.20  3.90  975.00  975.00'
           '  1000  1.00  0  100.0%  WAIT (stale 3600s)')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'UNDETERMINED'
    print('h12 stale wait remains undetermined  : OK')


def test_verdict_parser_accepts_carry_gate_drawdown_suffix():
    row = ('shadow_h12j100_8095      125.6    830   13,193   0.51   0.38'
           '    66.96  -242.18   2,561  368.75   1,872  95.1%  FAIL:equnit'
           ' [dd=realized_cash]')
    assert g.verdict_from_output(row, 'shadow_h12j100_8095', '120h') == 'FAIL:equnit'


def test_verdict_parser_accepts_pass_with_drawdown_suffix():
    row = (f'{CAP_ARM}  134.8  250  2500  1.20  4.20  975.00  975.00'
           '  1000  1.00  0  100.0%  PASS [dd=realized_cash]')
    assert g.verdict_from_output(row, CAP_ARM, '120h') == 'PASS'


def test_verdict_parser_accepts_second_verdict_after_drawdown_suffix():
    row = ('shadow_arm  720.0  250  2500  0.20  0.40  100.00  100.00'
           '  1000  1.00  0  100.0%  FAIL:unit [dd=realized_cash]  FAIL:event')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'FAIL:unit'


def test_verdict_parser_accepts_longterm_wait_after_drawdown_suffix():
    row = (f'{CAP_ARM}  134.8  250  2500  1.20  4.20  975.00  975.00'
           '  1000  1.00  0  100.0%  PASS [dd=realized_cash]'
           '  LT_WAIT (5.0/30d)')
    assert g.verdict_from_output(row, CAP_ARM, '120h') == 'PASS'


def test_verdict_parser_rejects_pass_row_with_failing_metrics():
    row = (f'{CAP_ARM}  0.0  0  0  0.00  0.00  0.00  0.00  '
           '0  0.00  0  0.0%  PASS')
    assert g.verdict_from_output(row, CAP_ARM, '120h') == 'UNDETERMINED'


def test_verdict_parser_rejects_pass_with_later_failure_token():
    row = (f'{CAP_ARM}  134.8  250  2500  1.20  3.90  975.00  975.00  '
           '1000  1.00  0  100.0%  PASS [dd=realized_cash]  FAIL:real')
    assert g.verdict_from_output(row, CAP_ARM, '120h') == 'UNDETERMINED'


def test_verdict_parser_rejects_pass_without_explicit_cap():
    row = ('shadow_arm  134.8  250  2500  1.20  3.90  975.00  975.00  '
           '1000  1.00  0  100.0%  PASS')
    assert g.verdict_from_output(row, 'shadow_arm', '120h') == 'UNDETERMINED'


def test_cap1000_rejects_high_risk_pass_metrics():
    row = (f'{CAP_ARM}  134.8  250  2500  1.20  4.20  975.00  975.00  '
           '5000  500.00  5000  100.0%  PASS')
    assert g.verdict_from_output(row, CAP_ARM, '120h') == 'UNDETERMINED'


def test_gate_row_requires_exact_arm_identity_not_24_char_prefix():
    other = 'shadow_combined_cap1000_q25_low20_atcap3c_9999'
    assert other[:24] == CAP_ARM[:24]
    # The old writer truncated both names to this same token, so this row is
    # inherently ambiguous and must never be attributed to either full arm.
    row = (f'{CAP_ARM[:24]}  134.8  250  2500  1.20  4.20  975.00  975.00  '
           '1000  1.00  0  100.0%  PASS')
    parsed, error = g.parse_canonical_gate_row(row, CAP_ARM)
    assert parsed is None, parsed
    assert 'no carry-gate metric row' in error
    assert g.verdict_from_output(row, CAP_ARM, '120h') == 'UNDETERMINED'


def test_canonical_gate_recomputes_pass_from_state_and_event_tape():
    with tempfile.TemporaryDirectory() as td:
        _write_under_cap_source(td)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert ok, reason
        assert metrics['fills'] == 250
        assert metrics['buy'] == 2000.0
        assert metrics['realized'] == 500.0
        assert metrics['peak_open_cost'] == 400.0
        assert metrics['peak_inventory_shares'] == 500.0


def test_canonical_gate_replay_accepts_fully_merged_inventory():
    with tempfile.TemporaryDirectory() as td:
        _write_under_cap_merge_source(td)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert ok, reason
        assert metrics['fills'] == 500
        assert metrics['buy'] == 2000.0
        assert metrics['realized'] == pytest.approx(500.0)
        assert metrics['open_cost'] == 0.0
        assert metrics['open_inventory_shares'] == 0.0
        assert metrics['peak_open_cost'] == 200.0
        assert metrics['peak_inventory_shares'] == 500.0


def test_canonical_gate_rejects_merge_with_arbitrary_gain():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_merge_source(td)
        events_path = os.path.join(state_dir, 'events.jsonl')
        rows = [json.loads(line) for line in open(events_path)]
        merge = next(row for row in rows if row['ev'] == 'merge')
        merge['gain'] = 10000.0
        with open(events_path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        state_path = os.path.join(state_dir, 'state.json')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        json.dump(state, open(state_path, 'w'))
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'merge', 'gain', 'cash')), reason


def test_canonical_gate_rejects_peak_inventory_cost_above_cap_without_log():
    now_ts = g.parse_utc(NOW).timestamp()
    settle = dict(
        ev='settle', ts=now_ts - 30, cond='condition', yes=0.0, no=2500.0,
        payout=2500.0, pnl=500.0)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=250, size=10.0, price=0.8, realized=0.0,
            equity=500.0, extra_events=[settle], settle_fills=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is not None
        assert metrics['fills'] == 250
        assert metrics['buy'] == 2000.0
        assert metrics['realized'] == 500.0
        assert metrics['open_cost'] == 0.0
        assert metrics['peak_open_cost'] == 2000.0
        assert metrics['peak_inventory_shares'] == 2500.0
        lowered = reason.lower()
        assert any(word in lowered for word in (
            'peak', 'open', 'inventory', 'cap', 'limit')), reason


def test_canonical_gate_rejects_settle_share_mismatch():
    now_ts = g.parse_utc(NOW).timestamp()
    bad_settle = dict(
        ev='settle', ts=now_ts - 30, cond='condition', yes=1.0, no=2500.0,
        payout=2500.0, pnl=500.0)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=250, size=10.0, price=0.8, realized=0.0,
            equity=500.0, extra_events=[bad_settle], settle_fills=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'inventory', 'settle', 'settlement')), reason


def test_canonical_gate_rejects_settle_payout_and_pnl_not_replayed():
    now_ts = g.parse_utc(NOW).timestamp()
    forged_settle = dict(
        ev='settle', ts=now_ts - 30, cond='condition', yes=0.0, no=2500.0,
        payout=10500.0, pnl=10000.0)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=250, size=10.0, price=0.8, realized=0.0,
            equity=500.0, extra_events=[forged_settle], settle_fills=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'settle', 'payout', 'pnl', 'cash')), reason


def test_canonical_gate_rejects_zero_price_purchase_inventory():
    now_ts = g.parse_utc(NOW).timestamp()
    free_fill = dict(
        ev='fill', ts=now_ts - 40, print_ts=now_ts - 40,
        cond='free-condition', leg='no', size=1_000_000.0, price=0.0)
    free_settle = dict(
        ev='settle', ts=now_ts - 30, cond='free-condition', yes=0.0,
        no=1_000_000.0, payout=1_000_000.0, pnl=1_000_000.0)
    with tempfile.TemporaryDirectory() as td:
        _write_under_cap_source(td)
        state_dir = os.path.join(td, 'data', CAP_ARM)
        events_path = os.path.join(state_dir, 'events.jsonl')
        with open(events_path, 'a') as fh:
            fh.write(json.dumps(free_fill) + '\n')
            fh.write(json.dumps(free_settle) + '\n')
        state_path = os.path.join(state_dir, 'state.json')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        json.dump(state, open(state_path, 'w'))
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'price', 'purchase', 'fill')), reason


def test_canonical_gate_rejects_effectively_zero_fill_count_gaming():
    with tempfile.TemporaryDirectory() as td:
        _write_dust_count_source(td)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'size', 'purchase', 'fill')), reason


@pytest.mark.parametrize('resolution', [
    dict(winner='yes', resolution_yes=True, resolution_no=False),
    dict(winner='yes'),
    dict(resolution_yes=True),
])
def test_canonical_gate_rejects_settle_winner_opposite_held_side(resolution):
    now_ts = g.parse_utc(NOW).timestamp()
    settle = dict(
        ev='settle', ts=now_ts - 30, cond='condition', yes=0.0, no=500.0,
        payout=500.0, pnl=100.0, **resolution)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=50, size=10.0, price=0.8, realized=0.0,
            equity=500.0, extra_events=[settle], settle_fills=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'winner', 'resolution', 'settle')), reason


def test_canonical_gate_accepts_consistent_settle_winner_metadata():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_source(td)
        events_path = os.path.join(state_dir, 'events.jsonl')
        rows = [json.loads(line) for line in open(events_path)]
        for row in rows:
            if row.get('ev') == 'settle':
                row.update(dict(
                    winner='no', resolution_yes=False,
                    resolution_no=True))
        with open(events_path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        state_path = os.path.join(state_dir, 'state.json')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        json.dump(state, open(state_path, 'w'))
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert ok, reason
        assert metrics['realized'] == 500.0


@pytest.mark.parametrize('resolution', [
    dict(winner='no', resolution_yes=True, resolution_no=False),
    dict(winner='maybe'),
    dict(winner='no', resolution_yes=0, resolution_no=1),
    dict(resolution_yes=True, resolution_no=True),
])
def test_canonical_gate_rejects_inconsistent_resolution_metadata(resolution):
    now_ts = g.parse_utc(NOW).timestamp()
    settle = dict(
        ev='settle', ts=now_ts - 30, cond='condition', yes=0.0, no=500.0,
        payout=500.0, pnl=100.0, **resolution)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=50, size=10.0, price=0.8, realized=0.0,
            equity=500.0, extra_events=[settle], settle_fills=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'winner', 'resolution', 'settle')), reason


def test_canonical_gate_rejects_flatten_without_inventory():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_source(td)
        state_path = os.path.join(state_dir, 'state.json')
        events_path = os.path.join(state_dir, 'events.jsonl')
        with open(events_path, 'a') as fh:
            fh.write(json.dumps(dict(
                ev='flatten', ts=g.parse_utc(NOW).timestamp() - 10,
                cond='condition-4', leg='no', size=1.0, avg=0.8,
                price=0.7, pnl=0.1)) + '\n')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        json.dump(state, open(state_path, 'w'))
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'inventory', 'flatten')), reason


@pytest.mark.parametrize('event_type', ['flatten', 'flatten_naked'])
def test_canonical_gate_rejects_flatten_with_arbitrary_pnl(event_type):
    now_ts = g.parse_utc(NOW).timestamp()
    forged_flatten = dict(
        ev=event_type, ts=now_ts - 30, cond='condition', leg='no',
        size=2500.0, avg=0.8, price=1.0, pnl=10000.0)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=250, size=10.0, price=0.8, realized=0.0,
            equity=500.0, extra_events=[forged_flatten], settle_fills=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'flatten', 'pnl', 'cash')), reason


@pytest.mark.parametrize('event_type', ['flatten', 'flatten_naked'])
def test_canonical_gate_uses_replayed_flatten_cash(event_type):
    with tempfile.TemporaryDirectory() as td:
        _write_under_cap_flatten_source(td, event_type)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert ok, reason
        assert metrics['realized'] == pytest.approx(500.0)
        assert metrics['open_inventory_shares'] == 0.0


def test_canonical_gate_rejects_phantom_zero_inventory_settlement():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_source(td)
        state_path = os.path.join(state_dir, 'state.json')
        events_path = os.path.join(state_dir, 'events.jsonl')
        with open(events_path, 'a') as fh:
            fh.write(json.dumps(dict(
                ev='settle', ts=g.parse_utc(NOW).timestamp() - 10,
                cond='phantom-condition', yes=0.0, no=0.0,
                payout=100.0, pnl=100.0)) + '\n')
        with open(state_path) as fh:
            state = json.load(fh)
        state['ev_size'] = os.path.getsize(events_path)
        with open(state_path, 'w') as fh:
            json.dump(state, fh)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'inventory', 'settle', 'settlement')), reason


@pytest.mark.parametrize('state_positions', [
    {},
    {'open-condition': dict(
        yes=0.0, no=500.0, yes_cost=0.0, no_cost=399.0)},
])
def test_canonical_gate_reconciles_replay_inventory_to_state_positions(
        state_positions):
    with tempfile.TemporaryDirectory() as td:
        _write_open_inventory_source(td, state_positions=state_positions)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'inventory', 'position', 'state')), reason


def test_canonical_gate_rejects_event_end_hidden_by_state_position():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_open_inventory_source(td)
        events_path = os.path.join(state_dir, 'events.jsonl')
        state_path = os.path.join(state_dir, 'state.json')
        event_end = '2026-10-25T12:00:00Z'
        state_end = '2026-11-20T12:00:00Z'
        slug = 'highest-temperature-in-test-city-on-october-25-2026-20c'
        rows = [json.loads(line) for line in open(events_path)]
        for row in rows:
            if row.get('cond') == 'open-condition':
                row['end'] = event_end
                row['slug'] = slug
        with open(events_path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        state['positions'] = {'open-condition': dict(
            yes=0.0, no=500.0, yes_cost=0.0, no_cost=400.0,
            end=state_end, slug=slug)}
        state['_end']['open-condition'] = state_end
        state['_books_last'] = {'open-condition': dict(
            cond='open-condition', slug=slug)}
        with open(state_path, 'w') as fh:
            json.dump(state, fh)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'end', 'metadata', 'position')), reason


def test_canonical_gate_rejects_settlement_before_frozen_end():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_merge_source(td)
        events_path = os.path.join(state_dir, 'events.jsonl')
        state_path = os.path.join(state_dir, 'state.json')
        premature_cond = 'premature-settle-condition'
        due_cond = 'due-condition'
        premature_end = '2026-11-20T00:00:00Z'
        premature_fill_ts = g.parse_utc(
            '2026-11-14T00:00:00Z').timestamp()
        premature_settle_ts = g.parse_utc(
            '2026-11-14T12:00:00Z').timestamp()
        due_fill_ts = g.parse_utc('2026-11-09T00:00:00Z').timestamp()
        due_end = '2026-11-10T00:00:00Z'
        new_events = [
            dict(ev='fill', ts=premature_fill_ts,
                 print_ts=premature_fill_ts, cond=premature_cond,
                 leg='no', size=999.0, price=1.0),
            dict(ev='settle', ts=premature_settle_ts, cond=premature_cond,
                 yes=0.0, no=999.0, payout=999.0, pnl=0.0),
            dict(ev='fill', ts=due_fill_ts, print_ts=due_fill_ts,
                 cond=due_cond, leg='no', size=1.0, price=1.0),
        ]
        with open(events_path, 'a') as fh:
            for event in new_events:
                fh.write(json.dumps(event) + '\n')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        rows = [json.loads(line) for line in open(events_path)]
        merge_conds = {
            row['cond'] for row in rows if row.get('ev') == 'merge'}
        state['_end'] = {cond: '2026-10-21T00:00:00Z'
                         for cond in merge_conds}
        state['_end'].update({
            premature_cond: premature_end,
            due_cond: due_end,
        })
        state['positions'] = {due_cond: dict(
            yes=0.0, no=1.0, yes_cost=0.0, no_cost=1.0,
            end=due_end, slug='due-condition-slug')}
        with open(state_path, 'w') as fh:
            json.dump(state, fh)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'settle', 'end', 'lifecycle')), reason


def test_canonical_gate_rejects_purchase_after_frozen_end():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_merge_source(td)
        events_path = os.path.join(state_dir, 'events.jsonl')
        state_path = os.path.join(state_dir, 'state.json')
        cond = 'late-purchase-condition'
        end = '2026-10-21T00:00:00Z'
        late_ts = g.parse_utc('2026-10-22T00:00:00Z').timestamp()
        with open(events_path, 'a') as fh:
            fh.write(json.dumps(dict(
                ev='fill', ts=late_ts, print_ts=late_ts, cond=cond,
                leg='no', size=10.0, price=0.8)) + '\n')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        rows = [json.loads(line) for line in open(events_path)]
        merge_conds = {
            row['cond'] for row in rows if row.get('ev') == 'merge'}
        state['_end'] = {cond_name: end for cond_name in merge_conds}
        state['_end'][cond] = end
        state['positions'] = {cond: dict(
            yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0,
            end=end, slug='late-purchase-slug')}
        with open(state_path, 'w') as fh:
            json.dump(state, fh)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'fill', 'purchase', 'end', 'lifecycle')), reason


@pytest.mark.parametrize('mode', ['consistent', 'end_conflict', 'slug_conflict'])
def test_canonical_gate_freezes_event_only_condition_metadata(mode):
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_merge_source(td)
        events_path = os.path.join(state_dir, 'events.jsonl')
        state_path = os.path.join(state_dir, 'state.json')
        conflict_cond = 'event-only-condition'
        due_cond = 'due-condition'
        fill_end = '2026-10-25T00:00:00Z'
        settle_end = (fill_end if mode != 'end_conflict'
                      else '2026-10-24T00:00:00Z')
        fill_slug = 'event-only-condition-slug'
        settle_slug = (fill_slug if mode != 'slug_conflict'
                       else 'conflicting-event-slug')
        fill_ts = g.parse_utc('2026-10-24T00:00:00Z').timestamp()
        settle_ts = g.parse_utc('2026-10-25T12:00:00Z').timestamp()
        due_fill_ts = g.parse_utc('2026-11-09T00:00:00Z').timestamp()
        due_end = '2026-11-10T00:00:00Z'
        new_events = [
            dict(ev='fill', ts=fill_ts, print_ts=fill_ts,
                 cond=conflict_cond, leg='no', size=599.0, price=1.0,
                 end=fill_end, slug=fill_slug),
            dict(ev='settle', ts=settle_ts, cond=conflict_cond, yes=0.0,
                 no=599.0, payout=599.0, pnl=0.0, end=settle_end,
                 slug=settle_slug),
            dict(ev='fill', ts=due_fill_ts, print_ts=due_fill_ts,
                 cond=due_cond, leg='no', size=1.0, price=1.0),
        ]
        with open(events_path, 'a') as fh:
            for event in new_events:
                fh.write(json.dumps(event) + '\n')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(events_path)
        rows = [json.loads(line) for line in open(events_path)]
        merge_conds = {
            row['cond'] for row in rows if row.get('ev') == 'merge'}
        state['_end'] = {cond: '2026-10-21T00:00:00Z'
                         for cond in merge_conds}
        state['_end'][due_cond] = due_end
        state['positions'] = {due_cond: dict(
            yes=0.0, no=1.0, yes_cost=0.0, no_cost=1.0,
            end=due_end, slug='due-condition-slug')}
        with open(state_path, 'w') as fh:
            json.dump(state, fh)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        if mode == 'consistent':
            assert ok, reason
            assert metrics['coverage'] == pytest.approx(599.0 / 600.0)
        else:
            assert not ok, reason
            assert metrics is None
            assert any(word in reason.lower() for word in (
                'end', 'slug', 'metadata', 'condition')), reason


def test_canonical_gate_rejects_snapshot_change_during_metric_computation(
        monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_under_cap_source(td)
        state_path = os.path.join(state_dir, 'state.json')
        events_path = os.path.join(state_dir, 'events.jsonl')
        original = g._canonical_metrics_from_events
        raced = {'done': False}

        def race(*args, **kwargs):
            metrics = original(*args, **kwargs)
            if not raced['done']:
                raced['done'] = True
                now_ts = g.parse_utc(NOW).timestamp()
                with open(events_path, 'a') as fh:
                    for index in range(200):
                        ts = now_ts - 1000 - index
                        fh.write(json.dumps(dict(
                            ev='fill', ts=ts, print_ts=ts,
                            cond='race-condition', leg='no',
                            size=10.0, price=0.8)) + '\n')
                with open(state_path) as fh:
                    state = json.load(fh)
                state['ev_size'] = os.path.getsize(events_path)
                state['positions'] = {'race-condition': dict(
                    yes=0.0, no=2000.0, yes_cost=0.0, no_cost=1600.0)}
                with open(state_path, 'w') as fh:
                    json.dump(state, fh)
            return metrics

        monkeypatch.setattr(g, '_canonical_metrics_from_events', race)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'changed', 'snapshot', 'race')), reason


def test_canonical_gate_fails_closed_without_event_tape():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_canonical_source(td)
        os.unlink(os.path.join(state_dir, 'events.jsonl'))
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok and 'tape' in reason.lower(), reason
        assert metrics is None


def test_canonical_gate_rejects_future_fill_even_with_old_print_ts():
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_canonical_source(td)
        future_ts = g.parse_utc(NOW).timestamp() + 60
        with open(os.path.join(state_dir, 'events.jsonl'), 'a') as fh:
            fh.write(json.dumps(dict(
                ev='fill', ts=future_ts, print_ts=future_ts - 61,
                cond='condition', leg='yes', size=1.0, price=0.5)) + '\n')
        state_path = os.path.join(state_dir, 'state.json')
        state = json.load(open(state_path))
        state['ev_size'] = os.path.getsize(
            os.path.join(state_dir, 'events.jsonl'))
        json.dump(state, open(state_path, 'w'))
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok and 'future' in reason.lower(), reason
        assert metrics is None


def test_canonical_gate_cutoff_uses_fill_booking_ts_not_print_ts():
    now_ts = g.parse_utc(NOW).timestamp()
    cutoff_fill = dict(
        ev='fill', ts=now_ts, print_ts=now_ts - 1,
        cond='condition', leg='no', size=20.0, price=0.8)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(
            td, fills=199, size=20.0, realized=796.0, equity=796.0,
            extra_events=[cutoff_fill])
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is not None
        assert metrics['fills'] == 199, metrics
        assert 'fills' in reason.lower()


def test_canonical_gate_rejects_uncommitted_fill_and_settle_suffix():
    now_ts = g.parse_utc(NOW).timestamp()
    with tempfile.TemporaryDirectory() as td:
        state_dir = _write_canonical_source(td, fills=199, size=20.0)
        with open(os.path.join(state_dir, 'events.jsonl'), 'a') as fh:
            fh.write(json.dumps(dict(
                ev='fill', ts=now_ts - 30, print_ts=now_ts - 30,
                cond='condition', leg='no', size=20.0, price=0.8)) + '\n')
            fh.write(json.dumps(dict(
                ev='settle', ts=now_ts - 20, cond='condition',
                yes=0.0, no=20.0, payout=20.0, pnl=4.0)) + '\n')
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok, reason
        assert metrics is None
        assert any(word in reason.lower() for word in (
            'ev_size', 'uncommitted', 'committed', 'suffix')), reason


def test_canonical_gate_requires_state_ev_size():
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(td, set_ev_size=False)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok and 'ev_size' in reason.lower(), reason
        assert metrics is None


def test_canonical_gate_rejects_ev_size_beyond_committed_file():
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(td, ev_size_adjust=10)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok and 'missing committed' in reason.lower(), reason
        assert metrics is None


@pytest.mark.parametrize('event', [
    dict(ev='merge', cond='condition', gain=1.0),
    dict(ev='settle', cond='condition', yes=0.0, no=0.0,
         payout=0.0, pnl=1.0),
    dict(ev='flatten', cond='condition', leg='no', size=1.0, pnl=1.0),
])
def test_canonical_gate_future_cash_events_use_booking_ts(event):
    now_ts = g.parse_utc(NOW).timestamp()
    future = dict(event, ts=now_ts + 60, print_ts=now_ts - 1)
    with tempfile.TemporaryDirectory() as td:
        _write_canonical_source(td, extra_events=[future])
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok and 'future' in reason.lower(), reason
        assert metrics is None


def test_canonical_gate_rejects_stale_source_clock():
    with tempfile.TemporaryDirectory() as td:
        stale_ts = g.parse_utc(NOW).timestamp() - 301
        _write_canonical_source(
            td, realized=500.0, equity=500.0, last_cycle_ts=stale_ts)
        ok, reason, metrics = g.canonical_gate_status(
            CAP_ARM, FIRST, f'data/{CAP_ARM}', now=NOW, source_root=td)
        assert not ok and 'stale' in reason.lower(), reason
        assert metrics is None


def test_band_command_uses_official_start():
    cmd = g.band_cmd('data/shadow_x', '2026-10-24T02:09:43Z',
                     'data/out/x_120h_bands.json')
    assert cmd[1].endswith('scripts/forward_band_report.py')
    assert cmd[2] == 'data/shadow_x'
    assert cmd[cmd.index('--since') + 1] == '2026-10-24T02:09:43Z'
    assert cmd[cmd.index('--json') + 1] == 'data/out/x_120h_bands.json'
    print('h12 gate band command                 : OK')


def test_terminal_markers_are_immutable_one_shot():
    with tempfile.TemporaryDirectory() as td:
        report = os.path.join(td, 'new.txt')
        with open(report, 'w') as fh:
            fh.write('CARRY GATE min_age=120h min_unit=4.00c min_fills=200 '
                     'min_buy=$2,000 settle_cov>=95% settle_lag=72h '
                     'eq>0 realized>0 cashDD<25% since=2026-10-25T10:27:03Z\n'
                     f'{CAP_ARM}  134.8  250  2500  1.20  4.20  975.00 '
                     '975.00  1000  1.00  0  100.0%  PASS\n')
        done, fail = g.marker_paths(td, CAP_ARM, '120h')
        g.write_terminal_marker(td, CAP_ARM, '120h', 'PASS', report,
                                '2026-10-25T10:27:03Z')
        original = open(done, 'rb').read()
        lines = original.decode().splitlines()
        assert lines[:3] == [
            'PASS', report, '2026-10-25T10:27:03Z']
        meta = json.loads(lines[3])
        assert meta['report_sha256'] == hashlib.sha256(
            open(report, 'rb').read()).hexdigest()
        assert meta['unit_c'] == 4.0
        assert meta['cap'] == 1000.0
        assert meta['min_fills'] == 200 and meta['min_buy'] == 2000

        with pytest.raises(ValueError, match='already|immutable'):
            g.write_terminal_marker(td, CAP_ARM, '120h', 'FAIL:unit',
                                    report, '2026-10-25T10:27:03Z')
        assert open(done, 'rb').read() == original
        assert not os.path.exists(fail)

        with pytest.raises(ValueError, match='already|immutable'):
            g.write_terminal_marker(td, CAP_ARM, '120h', 'PASS',
                                    report, '2026-10-25T10:27:03Z')
        assert open(done, 'rb').read() == original

        with open(fail, 'w') as fh:
            fh.write('FAIL:unit\nold.txt\n')
        with pytest.raises(ValueError, match='conflict|both'):
            g.terminal_marker(td, CAP_ARM, '120h')


def test_pass_marker_requires_explicit_cap():
    with tempfile.TemporaryDirectory() as td:
        report = os.path.join(td, 'new.txt')
        with open(report, 'w') as fh:
            fh.write('shadow_arm  134.8  250  2500  1.20  4.20  975.00 '
                     '975.00  1000  1.00  0  100.0%  PASS\n')
        with pytest.raises(ValueError, match='cap'):
            g.write_terminal_marker(td, 'shadow_arm', '120h', 'PASS', report,
                                    '2026-10-25T10:27:03Z')


if __name__ == '__main__':
    test_age_and_stages()
    test_command_uses_arm_start_and_gate_flags()
    test_b_arm_uses_its_registered_4c_floor()
    test_low200_arm_uses_same_registered_floor_and_lag()
    test_low250_arm_uses_same_registered_floor_and_lag()
    test_atcap_arm_uses_same_registered_floor_and_lag()
    test_lowonly_arm_uses_registered_floor_and_lag()
    test_cap1000_arm_uses_registered_floor_and_lag()
    test_verdict_parser_distinguishes_pass_and_fail()
    test_verdict_parser_does_not_terminalize_stale_wait()
    test_band_command_uses_official_start()
    test_terminal_markers_are_immutable_one_shot()
    print('FORWARD H12 GATE TESTS PASSED')
