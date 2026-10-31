#!/usr/bin/env python3
"""Regression tests for the combined live executor (no network, no auth)."""
import datetime as dt
import json
import os
import sys
import tempfile
import threading
import time
import types
from functools import wraps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import combined_live_preview as p
import combined_shadow as cs
import forward_h12_gate as fg
import live
import live_combined as lc
import live_ledger
import live_parity_report as lpr
import shadow


SLUG = 'highest-temperature-in-nyc-on-october-25-2026-20c'
OTHER = 'highest-temperature-in-london-on-october-25-2026-18c'


def _restore_runtime_config():
    for current, defaults in (
            (live.CFG, _DEFAULT_LIVE_CFG),
            (shadow.CFG, _DEFAULT_SHADOW_CFG),
            (cs.Q_CFG, _DEFAULT_Q_CFG),
            (cs.LOW_CFG, _DEFAULT_LOW_CFG),
            (cs.COMBINED_CFG, _DEFAULT_COMBINED_CFG),
            (cs.YES_CFG, _DEFAULT_YES_CFG)):
        current.clear()
        current.update(defaults)
    live.HIGHEST_ONLY = _DEFAULT_HIGHEST_ONLY
    live.STATE_PATH = _DEFAULT_STATE_PATH
    shadow.GATE = _DEFAULT_SHADOW_GATE
    shadow.BOOKS_FILE = _DEFAULT_BOOKS_FILE
    cs.SLEEVE_ORDER = _DEFAULT_SLEEVE_ORDER


_DEFAULT_LIVE_CFG = dict(live.CFG)
_DEFAULT_SHADOW_CFG = dict(shadow.CFG)
_DEFAULT_Q_CFG = dict(cs.Q_CFG)
_DEFAULT_LOW_CFG = dict(cs.LOW_CFG)
_DEFAULT_COMBINED_CFG = dict(cs.COMBINED_CFG)
_DEFAULT_YES_CFG = dict(cs.YES_CFG)
_DEFAULT_HIGHEST_ONLY = live.HIGHEST_ONLY
_DEFAULT_STATE_PATH = live.STATE_PATH
_DEFAULT_SHADOW_GATE = shadow.GATE
_DEFAULT_BOOKS_FILE = shadow.BOOKS_FILE
_DEFAULT_SLEEVE_ORDER = cs.SLEEVE_ORDER


def _isolated_runtime_config(test):
    @wraps(test)
    def wrapped(*args, **kwargs):
        _restore_runtime_config()
        try:
            return test(*args, **kwargs)
        finally:
            _restore_runtime_config()
    return wrapped


def _empty_out():
    return dict(cycle=1, live_mode=False, placed=0,
                rows=[], intents=[], kept=[], trimmed=[],
                inventory_cost=0.0, budget=7500.0,
                rows_notional=0.0, kept_notional=0.0, budget_ok=True,
                event_cap=500.0, max_event_usage=0.0, event_cap_ok=True,
                event_dropped=0, event_resized=0,
                off_grid=[], undersized=[], duplicate_merges=0,
                price_snapped=0)


def _write_gate_report(gate_dir, arm, first, *, unit='4.00',
                       min_fills=200, min_buy=2000, verdict='PASS', row=None):
    report = os.path.join(gate_dir, f'{arm}_report.txt')
    with open(report, 'w') as fh:
        fh.write(
            f'CARRY GATE min_age=120h min_unit={unit}c '
            f'min_fills={min_fills} min_buy=${min_buy:,} '
            f'settle_cov>=95% settle_lag=72h eq>0 realized>0 '
            f'cashDD<25% since={first}\n')
        if row is None:
            row = (f'{arm}  134.8  250  2500  1.20  4.20  975.00  975.00  '
                   f'1000  1.00  0  100.0%  {verdict}')
        fh.write(row.rstrip('\n') + '\n')
    return report


def _write_canonical_gate_source(root, arm, first, *, fills=250,
                                 size=10.0, price=0.8, realized=975.0,
                                 equity=975.0):
    """Write the state/event tape that the independent gate must re-audit."""
    first_ts = dt.datetime.fromisoformat(
        first.replace('Z', '+00:00')).timestamp()
    now_ts = time.time()
    state_dir = os.path.join(root, 'data', arm)
    os.makedirs(state_dir, exist_ok=True)
    events = []
    remaining = fills
    batch_index = 0
    ends = {}
    while remaining:
        count = min(50, remaining)
        cond = f'condition-{batch_index}'
        batch_start = first_ts + 1 + batch_index * 120
        ts = batch_start
        for _ in range(count):
            events.append(dict(
                ev='fill', ts=ts, print_ts=ts, cond=cond,
                leg='no', size=size, price=price))
            ts += 1
        end_ts = batch_start + 60
        ends[cond] = dt.datetime.fromtimestamp(
            end_ts, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        shares = count * size
        payout = shares
        pnl = payout - shares * price
        events.append(dict(
            ev='settle', ts=end_ts + 1, cond=cond, yes=0.0, no=shares,
            payout=payout, pnl=pnl))
        remaining -= count
        batch_index += 1
    events_path = os.path.join(state_dir, 'events.jsonl')
    with open(events_path, 'w') as fh:
        for event in events:
            fh.write(json.dumps(event) + '\n')
    with open(os.path.join(state_dir, 'state.json'), 'w') as fh:
        json.dump(dict(
            started=first_ts, last_cycle_ts=now_ts, cash=-2000.0,
            realized=realized, eq_mkt=equity, positions={},
            _end=ends, _books_last={},
            ev_size=os.path.getsize(events_path)), fh)
    return state_dir


def _write_identity(tmp_path, profile='cap1000_atcap3c', wallet='0xwallet'):
    state_path = tmp_path / 'live-state.json'
    state_path.write_text(json.dumps({
        'profile': profile, 'last_trade_ts': 0, 'tok_pairs': {},
        '_books_last': {}, 'quoted_tokens': [],
    }))
    ledger_path = tmp_path / 'live-ledger.jsonl'
    ledger = live_ledger.LiveLedger(
        str(ledger_path), wallet=wallet, profile=profile)
    ledger.append('run_started', dict(executable='test'))
    return state_path, ledger_path


@_isolated_runtime_config
def test_canonical_config_matches_active_tail5_arm():
    cfg = lc.configure_tail5()
    assert cfg['q_base_size'] == 5 and cs.Q_CFG['size'] == 5.0
    assert cfg['q_fav_size'] == 200 and cs.Q_CFG['fav_size'] == 200.0
    assert cs.Q_CFG['fav_size_min'] == 0.88
    assert cs.Q_CFG['max_mid'] == 0.70
    assert cs.Q_CFG['premium_size'] == 67.0
    assert cs.Q_CFG['premium_size_min'] == 0.90
    assert cs.Q_CFG['tail_size'] == 5.0
    assert cs.Q_CFG['tail_size_min'] == 0.92
    assert (cs.Q_CFG['min_leg_price'], cs.Q_CFG['max_leg_price']) == (0.85, 0.95)
    assert (cs.Q_CFG['min_hours_to_end'], cs.Q_CFG['max_hours_to_end']) == (3.0, 12.0)
    assert cs.LOW_CFG['size'] == 150.0
    assert cs.LOW_CFG['min_edge'] == 0.03
    assert cs.LOW_CFG['max_mid'] == 0.70
    assert (cs.LOW_CFG['min_leg_price'], cs.LOW_CFG['max_leg_price']) == (0.80, 0.85)
    assert (cs.LOW_CFG['min_hours_to_end'], cs.LOW_CFG['max_hours_to_end']) == (24, 48)
    assert tuple(cs.SLEEVE_ORDER) == ('low', 'q')
    assert cs.Q_CFG['max_exposure'] == cs.LOW_CFG['max_exposure'] == 7500.0
    assert cs.Q_CFG['max_event_exposure'] == cs.LOW_CFG['max_event_exposure'] == 500.0
    assert live.HIGHEST_ONLY is True
    assert live.CFG['min_size'] == 5 and live.CFG['book_keep'] == 300.0
    assert shadow.GATE is True


@_isolated_runtime_config
def test_canonical_config_matches_active_b_arm():
    cfg = lc.configure_profile(p.B)
    assert cfg['profile'] == 'b'
    assert cfg['q_base_size'] == 200 and cs.Q_CFG['size'] == 200.0
    assert cs.Q_CFG['fav_size'] == 200.0
    assert cs.Q_CFG['fav_size_min'] == 0.80
    assert cs.Q_CFG['max_mid'] == 0.70
    assert (cs.Q_CFG['min_leg_price'], cs.Q_CFG['max_leg_price']) == (0.80, 0.95)
    assert cs.Q_CFG['premium_size'] == 67.0
    assert cs.Q_CFG['premium_size_min'] == 0.90
    assert cs.Q_CFG['tail_size'] == 5.0
    assert cs.Q_CFG['tail_size_min'] == 0.92
    assert (cs.Q_CFG['min_hours_to_end'], cs.Q_CFG['max_hours_to_end']) == (3, 12)
    assert cs.LOW_CFG['size'] == 150.0
    assert cs.LOW_CFG['min_edge'] == 0.03
    assert cs.LOW_CFG['max_mid'] == 0.70
    assert (cs.LOW_CFG['min_leg_price'], cs.LOW_CFG['max_leg_price']) == (0.80, 0.85)
    assert cfg['low_min_hours'] == 24 and cfg['low_max_hours'] == 48
    assert (cs.LOW_CFG['min_hours_to_end'], cs.LOW_CFG['max_hours_to_end']) == (24, 48)
    assert tuple(cs.SLEEVE_ORDER) == ('low', 'q')
    assert cfg['max_quotes'] == 300
    assert cs.Q_CFG['max_exposure'] == cs.LOW_CFG['max_exposure'] == 7500.0
    assert cs.Q_CFG['max_event_exposure'] == cs.LOW_CFG['max_event_exposure'] == 500.0
    assert live.HIGHEST_ONLY is True
    assert shadow.GATE is True


@_isolated_runtime_config
def test_canonical_config_matches_active_b200_arm():
    cfg = lc.configure_profile(p.B200)
    assert cfg['profile'] == 'b200'
    assert cfg['low_size'] == 200
    assert cs.LOW_CFG['size'] == 200.0
    assert cs.Q_CFG['size'] == 200.0
    assert cs.Q_CFG['tail_size'] == 5.0
    assert tuple(cs.SLEEVE_ORDER) == ('low', 'q')
    assert cs.Q_CFG['max_event_exposure'] == 500.0
    assert lc.FORWARD_ARMS['b200'] == 'shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095'
    assert lc.PAPER_STATES['b200'] == 'data/shadow_combined_q200_tail5_low_m3_s200_lowfirst_8095'


@_isolated_runtime_config
def test_lowonly_profile_matches_its_paper_config_fingerprint():
    cfg = lc.configure_profile(p.LOWONLY_S250_ATCAP3C)
    assert cfg['profile'] == 'lowonly_s250_atcap3c'
    assert cs.Q_CFG['size'] == 0.0
    assert cs.Q_CFG['fav_size'] == 0.0
    assert (cs.Q_CFG['min_hours_to_end'],
            cs.Q_CFG['max_hours_to_end']) == (0.0, 0.0)
    assert cs.Q_CFG['tail_size'] is None
    assert cs.LOW_CFG['size'] == 250.0
    assert cs.LOW_CFG['pair_complete_at_cap'] is True
    assert cs.LOW_CFG['pair_complete_min_edge'] == 0.03
    assert cs.COMBINED_CFG['max_exposure'] == 5000.0
    assert lc.FORWARD_ARMS['lowonly_s250_atcap3c'] == (
        'shadow_combined_lowonly_m3_s250_atcap3c_8095')
    assert lc.PAPER_STATES['lowonly_s250_atcap3c'] == (
        'data/shadow_combined_lowonly_m3_s250_atcap3c_8095')


@_isolated_runtime_config
def test_cap1000_atcap_profile_matches_archived_small_capital_config():
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    assert cfg['profile'] == 'cap1000_atcap3c'
    assert cfg['exposure'] == 1000.0
    assert cfg['max_event'] == 67.0
    assert cfg['max_quotes'] == 75
    assert cfg['q_base_size'] == 25.0
    assert cs.Q_CFG['size'] == 25.0
    assert cs.Q_CFG['fav_size'] == 25.0
    assert cs.Q_CFG['premium_size'] == 10.0
    assert cs.Q_CFG['tail_size'] == 5.0
    assert (cs.Q_CFG['min_leg_price'], cs.Q_CFG['max_leg_price']) == (0.80, 0.95)
    assert (cs.Q_CFG['min_hours_to_end'], cs.Q_CFG['max_hours_to_end']) == (3, 12)
    assert cs.LOW_CFG['size'] == 20.0
    assert (cs.LOW_CFG['min_leg_price'], cs.LOW_CFG['max_leg_price']) == (0.80, 0.85)
    assert cs.LOW_CFG['pair_complete_at_cap'] is True
    assert cs.LOW_CFG['pair_complete_min_edge'] == 0.03
    assert cs.Q_CFG['max_exposure'] == cs.LOW_CFG['max_exposure'] == 1000.0
    assert cs.Q_CFG['max_event_exposure'] == cs.LOW_CFG['max_event_exposure'] == 67.0
    assert lc.FORWARD_ARMS['cap1000_atcap3c'] == (
        'shadow_combined_cap1000_q25_low20_atcap3c_8095')
    assert lc.PAPER_STATES['cap1000_atcap3c'] == (
        'data/shadow_combined_cap1000_q25_low20_atcap3c_8095')


@_isolated_runtime_config
def test_paper_config_accepts_nullable_tail_flattened_to_zero():
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, 'state.json')
        heartbeat = os.path.join(td, 'heartbeat.txt')
        with open(heartbeat, 'w') as fh:
            fh.write('cycle 1\n')
        lc.configure_profile(p.LOWONLY_S250_ATCAP3C)
        snapshot = cs.state_config_snapshot(5000, 500, 300, 30, 300, 40)
        assert snapshot['q_tail_size'] == 0.0
        with open(state, 'w') as fh:
            json.dump({'config': snapshot}, fh)
        ok, reason = lc.paper_config_status('lowonly_s250_atcap3c', td)
        assert ok, reason
    print('b200 config/parity profile: OK')


@_isolated_runtime_config
def test_canonical_config_matches_b250_arm():
    cfg = lc.configure_profile(p.B250)
    assert cfg['profile'] == 'b250'
    assert cfg['low_size'] == 250
    assert cs.LOW_CFG['size'] == 250.0
    assert cs.Q_CFG['size'] == 200.0
    assert cs.Q_CFG['tail_size'] == 5.0
    assert tuple(cs.SLEEVE_ORDER) == ('low', 'q')
    assert cs.Q_CFG['max_event_exposure'] == 500.0
    assert lc.FORWARD_ARMS['b250'] == 'shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'
    assert lc.PAPER_STATES['b250'] == 'data/shadow_combined_q200_tail5_low_m3_s250_lowfirst_8095'
    print('b250 config/parity profile: OK')


@_isolated_runtime_config
def test_canonical_config_matches_b300_arm():
    cfg = lc.configure_profile(p.B300)
    assert cfg['profile'] == 'b300'
    assert cfg['low_size'] == 300
    assert cs.LOW_CFG['size'] == 300.0
    assert cs.Q_CFG['size'] == 200.0
    assert cs.Q_CFG['tail_size'] == 5.0
    assert tuple(cs.SLEEVE_ORDER) == ('low', 'q')
    assert cs.Q_CFG['max_event_exposure'] == 500.0
    assert lc.FORWARD_ARMS['b300'] == 'shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095'
    assert lc.PAPER_STATES['b300'] == 'data/shadow_combined_q200_tail5_low_m3_s300_lowfirst_8095'
    print('b300 config/parity profile: OK')


@_isolated_runtime_config
def test_canonical_config_matches_b250_atcap_profile():
    cfg = lc.configure_profile(p.B250_ATCAP3C)
    assert cfg['profile'] == 'b250_atcap3c'
    assert cfg['low_size'] == 250
    assert cfg['low_pair_at_cap'] is True
    assert cfg['low_pair_min_edge'] == 0.03
    assert cs.LOW_CFG['size'] == 250.0
    assert cs.LOW_CFG['pair_complete_at_cap'] is True
    assert cs.LOW_CFG['pair_complete_min_edge'] == 0.03
    assert lc.FORWARD_ARMS['b250_atcap3c'] == (
        'shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095')
    assert lc.PAPER_STATES['b250_atcap3c'] == (
        'data/shadow_combined_q200_tail5_low_m3_s250_atcap3c_lowfirst_8095')
    print('b250 at-cap config/parity profile: OK')


def test_cli_defaults_round_trip_to_same_config():
    args = lc.build_parser().parse_args([])
    cfg = p.config_from_args(args)
    assert cfg == p.TAIL5
    args = lc.build_parser().parse_args([
        '--low-size', '300', '--max-event', '1000', '--sleeve-priority', 'q-low',
        '--q-tail-size', '7', '--q-max-hours', '24',
        '--low-min-hours', '20', '--low-max-hours', '40'])
    cfg = p.config_from_args(args)
    assert cfg['low_size'] == 300 and cfg['max_event'] == 1000
    assert cfg['sleeve_priority'] == 'q-low'
    assert cfg['q_tail_size'] == 7 and cfg['q_max_hours'] == 24
    assert cfg['low_min_hours'] == 20 and cfg['low_max_hours'] == 40
    args = lc.build_parser(defaults=p.B250_ATCAP3C).parse_args(
        ['--profile', 'b250_atcap3c'])
    cfg = p.config_from_args(args, base=p.B250_ATCAP3C)
    assert cfg['low_pair_at_cap'] is True
    assert cfg['low_pair_min_edge'] == 0.03


@_isolated_runtime_config
def test_build_intents_uses_shared_event_cap_across_sleeves():
    cfg = p.configure_tail5(dict(p.TAIL5, max_event=500.0))
    books = {'c1': {'slug': SLUG}, 'q1': {'slug': OTHER}}
    tok = {'c1': ('y1', 'n1'), 'q1': ('yq', 'nq')}
    rows = [
        dict(cond='c1', leg='no', price=0.80, size=150.0,
             sleeves=['low'], sleeve_sizes={'low': 150.0}),
        dict(cond='q1', leg='no', price=0.90, size=200.0,
             sleeves=['q'], sleeve_sizes={'q': 200.0}),
    ]
    st = dict(positions={'p1': dict(yes_cost=400.0, no_cost=0.0)},
              _books_last={'p1': {'slug': SLUG}})
    old = cs.quote_combined
    try:
        cs.quote_combined = lambda *a, **k: (rows, 300.0)
        out = p.build_intents(books, tok, {}, {'c1': 0.01, 'q1': 0.01},
                              {}, st, cfg)
    finally:
        cs.quote_combined = old
    assert len(out['kept']) == 2
    c1 = next(x for x in out['kept'] if x['cond'] == 'c1')
    assert c1['size'] == 125.0                 # room=$100 at $0.80
    assert len(out['trimmed']) == 1
    assert out['trimmed'][0]['reason'] == 'resized'
    assert out['max_event_usage'] <= 500.0 + 1e-9
    assert out['event_cap_ok'] and out['budget_ok']


def test_cash_guard_preserves_planner_order_and_trims_tail():
    intents = [
        dict(token='T1', price=0.8, size=5),
        dict(token='T2', price=0.9, size=5),
    ]
    kept, used, dropped = lc.cap_intents_by_cash(intents, 7.0)
    assert [x['token'] for x in kept] == ['T1']
    assert used == 4.0 and dropped == 1
    assert lc.cap_intents_by_cash(intents, None) == ([], 0.0, 2)


def test_cash_guard_deducts_unmanaged_resting_buy_reservation():
    intent = dict(token='T1', price=0.5, size=10)
    open_orders = [dict(id='u1', asset_id='U1', side='BUY', price=0.5,
                        original_size=10, size_matched=0)]
    plan = lc.plan_cash_capped_intents(
        [intent], 6.0, open_orders=open_orders, managed={'T1'})
    assert plan['unmanaged_reserved'] == 5.0
    assert plan['available'] == 1.0
    assert plan['kept'] == []
    assert plan['dropped'] == 1
    assert plan['ok'] is True


def test_cash_guard_does_not_double_count_managed_target_order():
    intent = dict(token='T1', price=0.5, size=10)
    open_orders = [dict(id='t1', asset_id='T1', side='BUY', price=0.5,
                        original_size=10, size_matched=0)]
    plan = lc.plan_cash_capped_intents(
        [intent], 6.0, open_orders=open_orders, managed={'T1'})
    assert plan['unmanaged_reserved'] == 0.0
    assert plan['kept'] == [intent]
    assert plan['reserved'] == 5.0
    assert plan['available'] == 6.0


def test_cash_guard_frees_stale_managed_order_before_replacing_target():
    intent = dict(token='T2', price=0.5, size=10)
    open_orders = [dict(id='stale', asset_id='T1', side='BUY', price=0.9,
                        original_size=10, size_matched=0)]
    plan = lc.plan_cash_capped_intents(
        [intent], 5.0, open_orders=open_orders, managed={'T1', 'T2'})
    assert plan['kept'] == [intent]
    assert plan['reserved'] == 5.0
    assert plan['unmanaged_reserved'] == 0.0


def test_cash_guard_reserves_sticky_partial_residual_not_full_target():
    intent = dict(token='T1', price=0.5, size=10,
                  sleeve_sizes={'low': 10})
    open_orders = [dict(id='part', asset_id='T1', side='BUY', price=0.5,
                        original_size=10, size_matched=6)]
    meta = {'T1|0.50000000': {'size': 10, 'sleeve_sizes': {'low': 10}}}
    plan = lc.plan_cash_capped_intents(
        [intent], 2.0, open_orders=open_orders, managed={'T1'},
        preserve_partial=True, quote_meta=meta)
    assert plan['kept'] == [intent]
    assert plan['reserved'] == 2.0
    without_sticky = lc.plan_cash_capped_intents(
        [intent], 2.0, open_orders=open_orders, managed={'T1'},
        preserve_partial=False, quote_meta=meta)
    assert without_sticky['kept'] == []


def test_cash_guard_does_not_preserve_a_fully_consumed_order():
    intent = dict(token='T1', price=0.5, size=10,
                  sleeve_sizes={'low': 10})
    open_orders = [dict(id='gone', asset_id='T1', side='BUY', price=0.5,
                        original_size=10, size_matched=10)]
    meta = {'T1|0.50000000': {'size': 10, 'sleeve_sizes': {'low': 10}}}
    plan = lc.plan_cash_capped_intents(
        [intent], 4.0, open_orders=open_orders, managed={'T1'},
        preserve_partial=True, quote_meta=meta)
    assert plan['kept'] == []
    assert plan['dropped'] == 1


def test_cash_guard_fails_closed_on_unparseable_resting_buy():
    intent = dict(token='T1', price=0.5, size=10)
    open_orders = [dict(id='bad', asset_id='U1', side='BUY', price='bad',
                        original_size=10, size_matched=0)]
    plan = lc.plan_cash_capped_intents(
        [intent], 100.0, open_orders=open_orders, managed={'T1'})
    assert plan['kept'] == []
    assert plan['ok'] is False
    assert plan['reason'] == 'resting_buy_invalid'


@_isolated_runtime_config
def test_live_cycle_cash_boundary_includes_unmanaged_resting_buy(monkeypatch,
                                                                 tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    seen = {}

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[],
                    open_orders=[dict(
                        id='manual', asset_id='U1', side='BUY', price=0.5,
                        original_size=10, size_matched=0)],
                    balance=10_000_000, collateral_usd=10.0)

    def intents():
        out = _empty_out()
        out['kept'] = [
            dict(cond='0xc1', token='T1', leg='no', price=0.5, size=10.0,
                 tick=0.01, sleeve_sizes={'low': 10.0}),
            dict(cond='0xc2', token='T2', leg='no', price=0.5, size=10.0,
                 tick=0.01, sleeve_sizes={'low': 10.0}),
        ]
        out['kept_notional'] = 10.0
        return out

    def process_fill_batch(_client, state, **kw):
        # Simulate a cycle that advances the REST cursor before the websocket
        # signal has a matching account-trades row.
        state['last_trade_ts'] = 200
        return dict(fills=[], pending=[], failed=[], protected=True,
                    ledger_error=None)

    monkeypatch.setattr(live, 'process_fill_batch', process_fill_batch)
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)

    def reconcile(client, wanted, live_mode, **kw):
        seen['intents'] = list(wanted)
        seen['open_orders'] = list(kw.get('open_orders') or ())
        return len(wanted)

    monkeypatch.setattr(live, 'reconcile', reconcile)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert [row['token'] for row in seen['intents']] == ['T1'], seen
    assert seen['open_orders'][0]['asset_id'] == 'U1', seen
    assert out['cash_trimmed'] == 1, out
    assert out['cash_reserved'] == 10.0, out
    guard = ledger.events('collateral_guard')[-1]['data']
    assert guard['unmanaged_resting_usd'] == 5.0, guard
    assert guard['available_for_target'] == 5.0, guard
    assert guard['cash_reserved'] == 10.0, guard


@_isolated_runtime_config
def test_live_cycle_blocks_when_open_order_state_is_unknown(monkeypatch,
                                                            tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    calls = []

    class Client:
        wallet = '0xwallet'

        def list_open_orders(self, **kw):
            raise RuntimeError('order endpoint unavailable')

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=10_000_000,
                    collateral_usd=10.0)

    def intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='T1', leg='no', price=0.5,
                            size=10.0, tick=0.01,
                            sleeve_sizes={'low': 10.0})]
        out['kept_notional'] = 5.0
        return out

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append(1) or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})

    out = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert out['pending_block'] is True, out
    assert out['cash_guard_ok'] is False, out
    assert calls == [], calls
    guard = ledger.events('collateral_guard')[-1]['data']
    assert guard['reason'] == 'open_orders_unknown', guard
    assert ledger.events('placement_skipped')[-1]['data']['reason'] == (
        'open-order state is unknown')


@_isolated_runtime_config
def test_live_cycle_blocks_when_position_listing_loses_prior_position(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.record_position_snapshot([
        dict(asset_id='T1', condition_id='0xc', outcome='Yes',
             current_size=5, avg_price=0.5)], cycle=0, phase='startup')
    placed = []

    class Client:
        wallet = '0xwallet'

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=10.0)

    def intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='T1', leg='yes', price=0.5,
                            size=5.0, tick=0.01,
                            sleeve_sizes={'low': 5.0})]
        out['kept_notional'] = 2.5
        return out

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: placed.append(1) or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    out = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert out['pending_block'] is True, out
    assert placed == [], placed
    assert any(e['kind'] == 'position_snapshot_guard' for e in ledger.events())


def test_row_parity_audit_is_exact_on_same_rows():
    rows = [
        dict(cond='c1', leg='no', price=0.80, size=150.0),
        dict(cond='c2', leg='yes', price=0.91, size=5.0),
    ]
    intervals = [
        dict(cond='c1', leg='no', price=0.80, size=150.0, t0=1),
        dict(cond='c2', leg='yes', price=0.91, size=5.0, t0=1),
    ]
    audit = p.compare_rows_to_intervals(rows, intervals)
    assert audit['exact'] and not audit['missing'] and not audit['extra']
    intervals[0] = dict(intervals[0], size=149.0)
    audit = p.compare_rows_to_intervals(rows, intervals)
    assert not audit['exact'] and audit['missing'] == 1 and audit['extra'] == 1


def test_summary_reports_counts_not_quote_lists():
    out = _empty_out()
    out['rows'] = [1, 2, 3]
    out['intents'] = [1, 2]
    out['kept'] = [1]
    out['trimmed'] = [1, 2]
    out['off_grid'] = [1]
    out['undersized'] = []
    out['placed'] = 1
    result = lc.summary(out)
    assert result['rows'] == 3 and result['intents'] == 2
    assert result['kept'] == 1 and result['event_adjusted'] == 2
    assert result['off_grid'] == 1 and result['undersized'] == 0


def test_context_loader_is_incremental_and_keeps_latest_book():
    old_books = shadow.BOOKS_FILE
    old_empty = shadow.EMPTY_BOOKS_FILE
    old_uni = shadow.load_universe
    old_pyes = shadow.load_pyes
    old_gate = shadow.GATE
    old_highest = live.HIGHEST_ONLY
    tmp = tempfile.TemporaryDirectory()
    path = os.path.join(tmp.name, 'books.jsonl')
    empty_path = os.path.join(tmp.name, 'books_empty.jsonl')
    try:
        now = int(time.time())
        with open(path, 'w') as fh:
            fh.write(json.dumps(dict(cond='c1', ts=now, slug=SLUG,
                                     yes_bid=0.4, yes_ask=0.42,
                                     no_bid=0.58, no_ask=0.60,
                                     yes_bid_sz=1, no_bid_sz=1)) + '\n')
        shadow.BOOKS_FILE = path
        shadow.EMPTY_BOOKS_FILE = empty_path
        shadow.GATE = False
        live.HIGHEST_ONLY = False
        uni = [dict(conditionId='c1', yes='y1', no='n1', tick=0.01,
                    vol24=100, end='2026-10-26T12:00:00Z')]
        shadow.load_universe = lambda: (
            uni,
            {'c1': ('y1', 'n1'), '_end': {'c1': uni[0]['end']}},
            {'c1': 100}, {'c1': 0.01})
        shadow.load_pyes = lambda: ({'c1': 0.5}, {})

        st = {}
        loader = lc.ContextLoader(seed_bytes=1024, max_lag_bytes=1024 * 1024)
        books, tok, _vol, _tick, _pys = loader.load(st)
        assert books['c1']['yes_bid'] == 0.4
        assert st['_tape_latest_ts'] == now and st['_tape_books'] == 1
        first_off = st['book_off']

        with open(path, 'a') as fh:
            fh.write(json.dumps(dict(cond='c1', ts=now + 1, slug=SLUG,
                                     yes_bid=0.5, yes_ask=0.52,
                                     no_bid=0.48, no_ask=0.50,
                                     yes_bid_sz=1, no_bid_sz=1)) + '\n')
        books, tok, _vol, _tick, _pys = loader.load(st)
        assert books['c1']['yes_bid'] == 0.5
        assert st['_tape_latest_ts'] == now + 1 and st['_tape_books'] == 1
        assert st['book_off'] > first_off
        assert tok['c1'] == ('y1', 'n1')

        with open(empty_path, 'a') as fh:
            fh.write(json.dumps(dict(cond='c1', ts=now + 2, empty=True)) + '\n')
        books, *_ = loader.load(st)
        assert books == {}, books
        assert st['empty_book_off'] > 0

        with open(path, 'a') as fh:
            fh.write(json.dumps(dict(cond='c1', ts=now + 3, slug=SLUG,
                                     yes_bid=0.6, yes_ask=0.62,
                                     no_bid=0.38, no_ask=0.40,
                                     yes_bid_sz=1, no_bid_sz=1)) + '\n')
        books, *_ = loader.load(st)
        assert books['c1']['yes_bid'] == 0.6
    finally:
        shadow.BOOKS_FILE = old_books
        shadow.EMPTY_BOOKS_FILE = old_empty
        shadow.load_universe = old_uni
        shadow.load_pyes = old_pyes
        shadow.GATE = old_gate
        live.HIGHEST_ONLY = old_highest
        tmp.cleanup()


def test_context_loader_does_not_advance_offset_before_books_validate(
        monkeypatch, tmp_path):
    path = tmp_path / 'books.jsonl'
    path.write_text('{"cond":"c1","ts":1}\n', encoding='utf-8')
    monkeypatch.setattr(shadow, 'BOOKS_FILE', str(path))
    monkeypatch.setattr(shadow, 'tail_jsonl',
                        lambda _path, _off: ([{'cond': 'c1', 'ts': 1}],
                                            path.stat().st_size))
    monkeypatch.setattr(shadow, 'latest_books',
                        lambda *_a, **_k: (_ for _ in ()).throw(
                            ValueError('corrupt book')))
    st = {'book_off': 0}

    try:
        lc.ContextLoader().load(st)
    except ValueError as exc:
        assert 'corrupt book' in str(exc)
    else:
        raise AssertionError('invalid book row was accepted')

    assert st['book_off'] == 0, st


def test_context_loader_aligns_cold_seed_to_line_boundary():
    old_books = shadow.BOOKS_FILE
    old_uni = shadow.load_universe
    old_pyes = shadow.load_pyes
    old_gate = shadow.GATE
    old_highest = live.HIGHEST_ONLY
    tmp = tempfile.TemporaryDirectory()
    path = os.path.join(tmp.name, 'books.jsonl')
    try:
        now = int(time.time())
        rows = [dict(cond='c%d' % i, ts=now, slug=SLUG,
                     yes_bid=0.4, yes_ask=0.42,
                     no_bid=0.58, no_ask=0.60,
                     yes_bid_sz=1, no_bid_sz=1) for i in range(20)]
        with open(path, 'w') as fh:
            for row in rows:
                fh.write(json.dumps(row) + '\n')
        first_len = len(json.dumps(rows[0])) + 1
        off = first_len - 10                 # deliberately inside row 0
        aligned = lc.align_jsonl_offset(path, off)
        assert aligned == first_len, (off, aligned, first_len)
        assert lc.align_jsonl_offset(path, first_len) == first_len

        shadow.BOOKS_FILE = path
        shadow.GATE = False
        live.HIGHEST_ONLY = False
        shadow.load_universe = lambda: ([], {}, {}, {})
        shadow.load_pyes = lambda: ({}, {})
        st = {}
        seed_bytes = os.path.getsize(path) - off
        loader = lc.ContextLoader(seed_bytes=seed_bytes,
                                  max_lag_bytes=1024 * 1024)
        loader.load(st)
        assert st['book_off'] == os.path.getsize(path), st
    finally:
        shadow.BOOKS_FILE = old_books
        shadow.load_universe = old_uni
        shadow.load_pyes = old_pyes
        shadow.GATE = old_gate
        live.HIGHEST_ONLY = old_highest
        tmp.cleanup()


def test_dry_run_reloads_context_each_cycle():
    cfg = p.configure_tail5()
    loads = []

    class Loader:
        def load(self, _st):
            loads.append(1)
            return {}, {'_end': {}}, {}, {}, {}

    old_build = p.build_intents
    try:
        p.build_intents = lambda *a, **k: _empty_out()
        st = dict(_dry_positions={})
        out1 = lc.run_cycle(None, False, st, loader=Loader(), cfg=cfg,
                            do_merge=False, do_redeem=False)
        out2 = lc.run_cycle(None, False, st, loader=Loader(), cfg=cfg,
                            do_merge=False, do_redeem=False)
    finally:
        p.build_intents = old_build
    assert len(loads) == 2
    assert out1['cycle'] == 1 and out2['cycle'] == 2
    assert out1['placed'] == 0 and out2['placed'] == 0


def test_dry_run_reloads_paper_inventory_each_cycle():
    cfg = p.configure_tail5()

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def paper_state(pos):
        return dict(cash=0.0, realized=0.0, positions=pos, intervals=[],
                    offsets={}, recent_keys=[], processed_prints=[])

    seen = []
    old_build = p.build_intents
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'state.json')
        with open(path, 'w') as fh:
            json.dump(paper_state({'c1': dict(
                yes=1.0, no=0.0, yes_cost=0.5, no_cost=0.0,
                end='2026-10-27T12:00:00Z')}), fh)
        try:
            p.build_intents = lambda *a, **k: (
                seen.append(dict(a[5]['positions'])), _empty_out())[1]
            st = dict(_dry_positions={})
            lc.run_cycle(None, False, st, loader=Loader(), cfg=cfg,
                         do_merge=False, do_redeem=False,
                         dry_state_dir=td)

            with open(path, 'w') as fh:
                json.dump(paper_state({'c1': dict(
                    yes=0.0, no=2.0, yes_cost=0.0, no_cost=1.2,
                    end='2026-10-27T12:00:00Z')}), fh)
            lc.run_cycle(None, False, st, loader=Loader(), cfg=cfg,
                         do_merge=False, do_redeem=False,
                         dry_state_dir=td)
        finally:
            p.build_intents = old_build
    assert seen[0]['c1']['yes'] == 1.0, seen
    assert seen[1]['c1']['no'] == 2.0, seen


def test_dry_run_reuses_paper_mid_history():
    """A dry-run must see the paper desk's actual 3h mid history.

    Rebuilding only from a prewarm file can silently disable the stable-3h q
    sleeve after a restart, so the quote plan no longer mirrors paper.
    """
    with tempfile.TemporaryDirectory() as td:
        hist = {'c1': [[1000, 0.91], [1600, 0.92]]}
        with open(os.path.join(td, 'state.json'), 'w') as fh:
            json.dump(dict(cash=0.0, realized=0.0, positions={},
                           intervals=[], offsets={}, recent_keys=[],
                           processed_prints=[], _mid_hist=hist), fh)
        st = {}
        lc.load_shadow_inventory(st, td)
        assert st['_mid_hist'] == hist, st.get('_mid_hist')


def test_live_startup_can_seed_only_paper_mid_history():
    """Live must inherit paper's 3h history without copying paper positions."""
    with tempfile.TemporaryDirectory() as td:
        hist = {'c1': [[1000, 0.91], [1600, 0.92]]}
        with open(os.path.join(td, 'state.json'), 'w') as fh:
            json.dump(dict(cash=0.0, realized=0.0,
                           positions={'c1': dict(
                               yes=5.0, no=0.0, yes_cost=4.0, no_cost=0.0,
                               end='2026-10-27T12:00:00Z')},
                           intervals=[], offsets={}, recent_keys=[],
                           processed_prints=[], _mid_hist=hist), fh)
        st = {}
        lc.load_paper_mid_history(st, td)
        assert st['_mid_hist'] == hist, st.get('_mid_hist')
        assert 'positions' not in st and '_dry_positions' not in st, st


def test_live_skips_placement_when_protective_cancel_fails():
    cfg = p.configure_tail5()

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    saved = (live.detect_new_fills, live.cancel_opposite, live.fetch_positions,
             live.inventory_from_positions, live.reconcile, p.build_intents)
    called = []
    try:
        live.detect_new_fills = lambda *a, **k: [dict(asset_id='T1')]
        live.cancel_opposite = lambda *a, **k: -1
        live.fetch_positions = lambda *a, **k: []
        live.inventory_from_positions = lambda *a, **k: {}
        live.reconcile = lambda *a, **k: called.append(1) or 1
        p.build_intents = lambda *a, **k: _empty_out()
        out = lc.run_cycle(None, True, dict(), loader=Loader(), cfg=cfg,
                           do_merge=False, do_redeem=False)
    finally:
        (live.detect_new_fills, live.cancel_opposite, live.fetch_positions,
         live.inventory_from_positions, live.reconcile, p.build_intents) = saved
    assert out['placed'] == 0
    assert not called


@_isolated_runtime_config
def test_live_protective_cancel_failure_blocks_merge_and_redeem(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=False, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda *a, **k: calls.append('merge') or 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: calls.append('redeem') or 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    ledger.record_position_snapshot([], cycle=0, phase='startup')

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=True, ledger=ledger)

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert calls == [], calls
    assert ledger.events('protective_cancel_guard')
    assert ledger.events('placement_skipped')[-1]['data']['reason'] == (
        'protective cancel not confirmed')


@_isolated_runtime_config
def test_full_live_cycle_keeps_safe_opposite_and_replaces_unsafe_one(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)

    class Order:
        def __init__(self, asset_id, price, order_id):
            self.asset_id = asset_id
            self.price = price
            self.id = order_id
            self.side = 'BUY'
            self.original_size = 5.0
            self.size_matched = 0.0

    class Client:
        wallet = '0xwallet'

        def __init__(self, opposite_price):
            self.open_orders = [Order('T_A_no', opposite_price, 'opp')]
            self.placed = []
            self.trade = dict(
                id='tr1', condition_id='0xcondA', asset_id='T_A_yes',
                outcome='Yes', side='BUY', price=0.70, size=5,
                matched_at=100, status='CONFIRMED',
                transaction_hash='0xt')

        def list_account_trades(self, **kw):
            return [self.trade]

        def list_positions(self, **kw):
            if kw.get('status') == 'OPEN':
                return [dict(condition_id='0xcondA', asset_id='T_A_yes',
                                 outcome='Yes', current_size=10, avg_price=0.70)]
            return []

        def list_open_orders(self, **kw):
            return list(self.open_orders)

        def list_activity(self, **kw):
            return []

        def cancel_orders(self, *, order_ids):
            wanted = {str(x) for x in order_ids}
            self.open_orders = [o for o in self.open_orders
                                if str(o.id) not in wanted]
            return {'canceled': tuple(order_ids), 'not_canceled': {}}

        def place_limit_order(self, **kw):
            self.placed.append(kw)
            self.open_orders.append(Order(
                kw['asset_id'], float(kw['price']), 'new'))
            return types.SimpleNamespace(ok=True, order_id='new')

        def get_balance_allowance(self, *, asset_type):
            return dict(balance=1_000_000_000, allowances={})

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    intent = dict(cond='0xcondA', leg='no', token='T_A_no', price=0.20,
                  size=5.0, sleeves=[], sleeve_sizes={})
    out = _empty_out()
    out.update(kept=[intent], kept_notional=1.0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: dict(out))

    for opposite_price, expect_placed in ((0.20, 0), (0.40, 1)):
        ledger = live_ledger.LiveLedger(
            tmp_path / f'ledger-{opposite_price}.jsonl',
            wallet='0xwallet', profile='cap1000_atcap3c')
        ledger.record_position_snapshot([
            dict(asset_id='T_A_yes', condition_id='0xcondA',
                 outcome='Yes', current_size=5, avg_price=0.70)],
            cycle=0, phase='startup')
        client = Client(opposite_price)
        st = dict(cycle=0, positions={}, _end={}, _books_last={},
                  quote_meta={'T_A_no|0.20000000': dict(
                      size=5.0, sleeve_sizes={})},
                  quoted_tokens=['T_A_yes', 'T_A_no'],
                  tok_pairs={'T_A_yes': 'T_A_no', 'T_A_no': 'T_A_yes'},
                  last_trade_ts=0, seen_trade_keys=[])
        result = lc.run_cycle(
            client, True, st, loader=Loader(), cfg=cfg,
            do_merge=False, do_redeem=False, ledger=ledger)

        assert result['pending_block'] is False, result
        assert result['placed'] == expect_placed, result
        assert len(client.placed) == expect_placed, client.placed
        if expect_placed == 0:
            assert [o.id for o in client.open_orders] == ['opp']
        else:
            assert client.placed[0]['asset_id'] == 'T_A_no'
            assert float(client.placed[0]['price']) == 0.20
            assert [o.id for o in client.open_orders] == ['new']
        protective = ledger.events('protective_cancel')[-1]['data']
        assert protective['result'] == (0 if expect_placed == 0 else 1)


def test_live_cycle_uses_paper_sticky_partial_fill_semantics():
    cfg = p.configure_tail5()

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    seen = {}
    saved = (live.detect_new_fills, live.fetch_positions,
             live.inventory_from_positions, live.reconcile, p.build_intents,
             live.fetch_collateral)
    try:
        live.detect_new_fills = lambda *a, **k: []
        live.fetch_positions = lambda *a, **k: []
        live.inventory_from_positions = lambda *a, **k: {}
        live.fetch_collateral = lambda *a, **k: (1_000_000, 1000.0)
        p.build_intents = lambda *a, **k: _empty_out()

        def fake_reconcile(client, intents, live_mode, managed=None,
                           preserve_partial=False, quote_meta=None,
                           open_orders=None, state=None):
            seen.update(preserve_partial=preserve_partial,
                        quote_meta=quote_meta, state=state)
            return 0

        live.reconcile = fake_reconcile
        st = {}
        lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                     do_merge=False, do_redeem=False)
    finally:
        (live.detect_new_fills, live.fetch_positions,
         live.inventory_from_positions, live.reconcile, p.build_intents,
         live.fetch_collateral) = saved
    assert seen['preserve_partial'] is True, seen
    assert seen['quote_meta'] is st['quote_meta'], seen
    assert seen['state'] is st, seen


def test_live_mode_refuses_without_ready_conclusion():
    saved = (lc.live_profile_config_status, lc.paper_config_status,
             lc.live_forward_gate_status, lc.conclusion_ready)
    try:
        lc.live_profile_config_status = lambda *a, **k: (True, '')
        lc.paper_config_status = lambda *a, **k: (True, '')
        lc.live_forward_gate_status = lambda *a, **k: (True, '')
        lc.conclusion_ready = lambda *a, **k: (False, 'test gate')
        try:
            lc.main(['--profile', 'cap1000_atcap3c', '--live',
                     '--confirm-live'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live mode accepted a non-ready conclusion')
    finally:
        (lc.live_profile_config_status, lc.paper_config_status,
         lc.live_forward_gate_status, lc.conclusion_ready) = saved


def test_conclusion_ready_requires_both_ready_and_symmetric_scope():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ready.json')
        with open(path, 'w') as fh:
            json.dump(dict(ready=True), fh)
        ok, why = lc.conclusion_ready(path)
        assert not ok and 'symmetric_ready' in why, why

        with open(path, 'w') as fh:
            json.dump(dict(ready=False, symmetric_ready=False,
                           symmetric_reason='coverage incomplete'), fh)
        ok, why = lc.conclusion_ready(path)
        assert not ok and 'coverage' in why, why

        with open(path, 'w') as fh:
            json.dump(dict(ready=False, symmetric_ready=True), fh)
        ok, why = lc.conclusion_ready(path)
        assert not ok and 'ready' in why.lower(), why

        with open(path, 'w') as fh:
            json.dump(dict(ready=True, symmetric_ready=True), fh)
        assert lc.conclusion_ready(path) == (True, '')

        with open(path, 'w') as fh:
            json.dump(dict(ready=True, symmetric_ready='true'), fh)
        ok, why = lc.conclusion_ready(path)
        assert not ok and 'symmetric' in why.lower(), why
    print('conclusion readiness requires both flags : OK')


def test_live_forward_gate_rejects_forged_marker_without_canonical_source(
        monkeypatch):
    arm = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    first = '2026-10-20T00:00:00Z'
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(fg, 'ROOT', td)
        start_file = os.path.join(td, 'start.json')
        gate_dir = os.path.join(td, 'gate')
        os.makedirs(gate_dir)
        with open(start_file, 'w') as fh:
            json.dump({'arms': {arm: {
                'first_nonzero_quotes_utc': first,
                'state_dir': f'data/{arm}'}}}, fh)

        # The marker writer is intentionally local.  A hash over a fabricated
        # report cannot substitute for a canonical state/event tape.
        truncated = (f'{arm[:24]}  134.8  250  2500  1.20  4.20  975.00  '
                     '975.00  1000  1.00  0  100.0%  PASS')
        report = _write_gate_report(gate_dir, arm, first, row=truncated)
        fg.write_terminal_marker(gate_dir, arm, '120h', 'PASS', report, first)
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready, reason
        assert any(word in reason.lower() for word in (
            'canonical', 'state', 'source', 'tape')), reason


def test_live_forward_gate_requires_explicit_profile_and_verified_report(
        monkeypatch):
    arm = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    first = '2026-10-20T00:00:00Z'
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(fg, 'ROOT', td)
        start_file = os.path.join(td, 'start.json')
        gate_dir = os.path.join(td, 'gate')
        os.makedirs(gate_dir)
        with open(start_file, 'w') as fh:
            json.dump({'arms': {arm: {
                'first_nonzero_quotes_utc': first,
                'state_dir': f'data/{arm}'}}}, fh)

        ready, reason = lc.live_forward_gate_status(
            'b', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready and 'authorized' in reason.lower(), reason

        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready and '120h' in reason

        _write_canonical_gate_source(td, arm, first)
        # A hand-written three-line marker is not proof.
        with open(os.path.join(gate_dir, f'{arm}_120h.done'), 'w') as fh:
            fh.write(f'PASS\nresult.txt\n{first}\n')
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready and 'metadata' in reason.lower(), reason
        os.unlink(os.path.join(gate_dir, f'{arm}_120h.done'))

        report = _write_gate_report(gate_dir, arm, first)
        fg.write_terminal_marker(gate_dir, arm, '120h', 'PASS', report, first)
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert ready, reason

        with open(report, 'a') as fh:
            fh.write('tampered\n')
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready and 'hash' in reason.lower(), reason
        os.unlink(os.path.join(gate_dir, f'{arm}_120h.done'))

        report = _write_gate_report(gate_dir, arm, first)
        fg.write_terminal_marker(gate_dir, arm, '120h', 'PASS', report, first)
        with open(os.path.join(gate_dir, f'{arm}_30d.fail'), 'w') as fh:
            fh.write('FAIL:unit\nresult.txt\n')
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready and '30d' in reason.lower(), reason

        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', False, start_file=start_file, gate_dir=gate_dir)
        assert not ready and 'explicit' in reason.lower()



def test_120h_gate_rejects_zero_metric_pass_row(monkeypatch):
    arm = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    first = '2026-10-20T00:00:00Z'
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(fg, 'ROOT', td)
        start_file = os.path.join(td, 'start.json')
        gate_dir = os.path.join(td, 'gate')
        os.makedirs(gate_dir)
        with open(start_file, 'w') as fh:
            json.dump({'arms': {arm: {
                'first_nonzero_quotes_utc': first,
                'state_dir': f'data/{arm}'}}}, fh)
        _write_canonical_gate_source(
            td, arm, first, fills=0, realized=0.0, equity=0.0)
        zero = (f'{arm}  0.0  0  0  0.00  0.00  0.00  0.00  '
                '0  0.00  0  0.0%  PASS')
        report = _write_gate_report(gate_dir, arm, first, row=zero)
        fg.write_terminal_marker(gate_dir, arm, '120h', 'PASS', report, first)
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready, reason
        lowered = reason.lower()
        assert any(word in lowered for word in (
            'metric', 'age', 'fill', 'realized', 'equity')), reason


def test_120h_gate_rejects_mixed_wait_good_and_pass_zero_rows(monkeypatch):
    arm = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    first = '2026-10-20T00:00:00Z'
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(fg, 'ROOT', td)
        start_file = os.path.join(td, 'start.json')
        gate_dir = os.path.join(td, 'gate')
        os.makedirs(gate_dir)
        with open(start_file, 'w') as fh:
            json.dump({'arms': {arm: {
                'first_nonzero_quotes_utc': first,
                'state_dir': f'data/{arm}'}}}, fh)
        _write_canonical_gate_source(
            td, arm, first, fills=0, realized=0.0, equity=0.0)
        wait_good = (
            f'{arm}  134.8  250  2500  1.20  4.20  975.00  975.00  '
            '1000  1.00  0  100.0%  WAIT (stale 60s)')
        pass_zero = (
            f'{arm}  0.0  0  0  0.00  0.00  0.00  0.00  '
            '0  0.00  0  0.0%  PASS')
        report = _write_gate_report(
            gate_dir, arm, first, row=wait_good + '\n' + pass_zero)
        fg.write_terminal_marker(gate_dir, arm, '120h', 'PASS', report, first)
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready, reason
        assert any(word in reason.lower()
                   for word in ('canonical', 'multiple', 'metric', 'wait')), reason


def test_120h_gate_rejects_pass_with_in_row_longterm_failure(monkeypatch):
    arm = 'shadow_combined_cap1000_q25_low20_atcap3c_8095'
    first = '2026-10-20T00:00:00Z'
    with tempfile.TemporaryDirectory() as td:
        monkeypatch.setattr(fg, 'ROOT', td)
        start_file = os.path.join(td, 'start.json')
        gate_dir = os.path.join(td, 'gate')
        os.makedirs(gate_dir)
        with open(start_file, 'w') as fh:
            json.dump({'arms': {arm: {
                'first_nonzero_quotes_utc': first,
                'state_dir': f'data/{arm}'}}}, fh)
        _write_canonical_gate_source(td, arm, first)
        row = (
            f'{arm}  134.8  250  2500  1.20  4.20  975.00  975.00  '
            '1000  1.00  0  100.0%  PASS [dd=realized_cash]  FAIL:real')
        report = _write_gate_report(gate_dir, arm, first, row=row)
        fg.write_terminal_marker(gate_dir, arm, '120h', 'PASS', report, first)
        ready, reason = lc.live_forward_gate_status(
            'cap1000_atcap3c', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready, reason
        assert 'fail' in reason.lower(), reason


def test_live_profile_config_must_match_the_frozen_profile():
    ok, reason = lc.live_profile_config_status('b', dict(p.B))
    assert ok, reason

    ok, reason = lc.live_profile_config_status('b200', dict(p.B200))
    assert ok, reason
    ok, reason = lc.live_profile_config_status('b250_atcap3c',
                                               dict(p.B250_ATCAP3C))
    assert ok, reason
    ok, reason = lc.live_profile_config_status('b200', dict(p.B))
    assert not ok and 'frozen' in reason.lower()

    changed = dict(p.B, low_size=300)
    ok, reason = lc.live_profile_config_status('b', changed)
    assert not ok and 'frozen' in reason.lower()

    ok, reason = lc.live_profile_config_status('tail5', dict(p.TAIL5))
    assert ok, reason


@_isolated_runtime_config
def test_paper_config_status_requires_matching_queue_fingerprint():
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, 'state.json')
        heartbeat = os.path.join(td, 'heartbeat.txt')
        with open(heartbeat, 'w') as fh:
            fh.write('cycle 1\n')
        cfg = dict(p.B, sleeve_priority='low-q')
        cfg.pop('profile', None)
        tail_cfg = dict(p.TAIL5, sleeve_priority='low-q', queue_mult=1.0)
        with open(state, 'w') as fh:
            json.dump({}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'fingerprint' in reason

        with open(state, 'w') as fh:
            json.dump({'config': dict(cfg, queue_mult=1.0)}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'queue_mult=1' in reason

        with open(state, 'w') as fh:
            json.dump({'config': cfg}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'config_version' in reason, reason

        with open(state, 'w') as fh:
            json.dump({'config': dict(cfg, exposure=10000.0)}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'exposure' in reason

        with open(state, 'w') as fh:
            json.dump({'config': dict(cfg, q_base_size=5.0)}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'q_base_size' in reason

        # A v2 fingerprint must include the complete sleeve snapshots.  A
        # changed research flag cannot hide behind matching flat keys.
        lc.configure_profile(p.B)
        v2 = cs.state_config_snapshot(
            cfg['exposure'], cfg['max_event'], cfg['max_quotes'], 30,
            cfg['book_keep'])
        with open(state, 'w') as fh:
            json.dump({'config': v2}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert ok, reason
        v2_bad = json.loads(json.dumps(v2))
        v2_bad['low']['no_continuation'] = True
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'low sleeve config' in reason, reason

        for sleeve in ('q', 'yes', 'combined'):
            v2_bad = json.loads(json.dumps(v2))
            v2_bad[sleeve]['__nested_mismatch__'] = True
            with open(state, 'w') as fh:
                json.dump({'config': v2_bad}, fh)
            ok, reason = lc.paper_config_status('b', td)
            assert not ok and f'{sleeve} sleeve config' in reason, reason

        v2_bad = json.loads(json.dumps(v2))
        v2_bad['config_version'] = 'bad'
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'config_version' in reason, reason

        v2_bad = json.loads(json.dumps(v2))
        v2_bad.pop('config_version')
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'config_version' in reason.lower(), reason

        v2_bad = json.loads(json.dumps(v2))
        v2_bad.pop('config_version')
        v2_bad['low']['no_continuation'] = True
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok, reason
        assert ('config_version' in reason.lower()
                or 'low sleeve config' in reason.lower()), reason

        v2_bad = json.loads(json.dumps(v2))
        v2_bad['cycle'] = 90
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'cycle' in reason, reason

        with open(state, 'w') as fh:
            json.dump({'config': tail_cfg}, fh)
        ok, reason = lc.paper_config_status('tail5', td)
        assert not ok and 'config_version' in reason, reason

        lc.configure_profile(p.TAIL5)
        tail_v2 = cs.state_config_snapshot(
            tail_cfg['exposure'], tail_cfg['max_event'],
            tail_cfg['max_quotes'], 30, tail_cfg['book_keep'])
        with open(state, 'w') as fh:
            json.dump({'config': tail_v2}, fh)
        ok, reason = lc.paper_config_status('tail5', td)
        assert ok and 'no queue_mult pin' in reason, reason

        with open(state, 'w') as fh:
            json.dump({}, fh)
        ok, reason = lc.paper_config_status('tail5', td)
        assert not ok and 'fingerprint' in reason

        with open(state, 'w') as fh:
            json.dump({'config': cfg}, fh)
        with open(state, 'w') as fh:
            fh.write('{"config": {}, "config": {}}')
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'cannot read paper state' in reason, reason
        with open(state, 'w') as fh:
            lc.configure_profile(p.B)
            json.dump({'config': v2}, fh)
        old = time.time() - 301
        os.utime(heartbeat, (old, old))
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'stale' in reason


@_isolated_runtime_config
def test_live_gate_ignores_caller_supplied_shadow_state():
    seen = []
    saved = (lc.live_profile_config_status, lc.live_forward_gate_status,
             lc.paper_config_status, lc.conclusion_ready)
    try:
        lc.live_profile_config_status = lambda *a, **k: (True, '')
        lc.live_forward_gate_status = lambda *a, **k: (True, '')
        lc.conclusion_ready = lambda *a, **k: (True, '')

        def fake_paper(profile, state_dir=None):
            seen.append((profile, state_dir))
            return False, 'forced'

        lc.paper_config_status = fake_paper
        try:
            lc.main(['--profile', 'cap1000_atcap3c', '--check-live-gates',
                     '--shadow-state', '/tmp/not-canonical'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live gate accepted a caller-supplied paper state')
    finally:
        (lc.live_profile_config_status, lc.live_forward_gate_status,
         lc.paper_config_status, lc.conclusion_ready) = saved
    assert seen == [('cap1000_atcap3c', None)], seen
    print('live gate ignores caller shadow state : OK')


@_isolated_runtime_config
def test_live_mode_checks_paper_config_without_shadow_state():
    clients = []
    saved = (lc.live_profile_config_status, lc.paper_config_status,
             lc.live_forward_gate_status, lc.conclusion_ready,
             live.require_live_unlocked, live.build_client)
    try:
        lc.live_profile_config_status = lambda *a, **k: (True, '')
        lc.paper_config_status = lambda *a, **k: (False, 'forced')
        lc.live_forward_gate_status = lambda *a, **k: (True, '')
        lc.conclusion_ready = lambda *a, **k: (True, '')
        live.require_live_unlocked = lambda: None
        live.build_client = lambda *a, **k: clients.append(1)
        try:
            lc.main(['--profile', 'cap1000_atcap3c', '--live',
                     '--confirm-live'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live mode skipped the paper config gate')
    finally:
        (lc.live_profile_config_status, lc.paper_config_status,
         lc.live_forward_gate_status, lc.conclusion_ready,
         live.require_live_unlocked, live.build_client) = saved
    assert clients == []
    print('live mode checks canonical paper config : OK')


@_isolated_runtime_config
def test_live_mode_refuses_profile_override_before_client_creation():
    saved = (lc.live_forward_gate_status, lc.conclusion_ready,
             live.require_live_unlocked, live.build_client)
    clients = []
    try:
        lc.live_forward_gate_status = lambda *a, **k: (True, '')
        lc.conclusion_ready = lambda *a, **k: (True, '')
        live.require_live_unlocked = lambda: None
        live.build_client = lambda *a, **k: clients.append(1)
        try:
            lc.main(['--profile', 'cap1000_atcap3c', '--low-size', '300',
                     '--live', '--confirm-live'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live mode accepted modified profile parameters')
    finally:
        (lc.live_forward_gate_status, lc.conclusion_ready,
         live.require_live_unlocked, live.build_client) = saved
    assert clients == []


@_isolated_runtime_config
def test_live_mode_refuses_corrupt_state_before_client_creation():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, 'live-state.json')
        with open(state_path, 'w') as fh:
            fh.write('{broken json')

        saved = (lc.live_profile_config_status, lc.paper_config_status,
                 lc.live_forward_gate_status, lc.conclusion_ready,
                 live.require_live_unlocked, live.build_client)
        clients = []
        try:
            lc.live_profile_config_status = lambda *a, **k: (True, '')
            lc.paper_config_status = lambda *a, **k: (True, '')
            lc.live_forward_gate_status = lambda *a, **k: (True, '')
            lc.conclusion_ready = lambda *a, **k: (True, '')
            live.require_live_unlocked = lambda: None
            live.build_client = lambda *a, **k: clients.append(1)
            try:
                lc.main(['--profile', 'cap1000_atcap3c',
                         '--state-path', state_path,
                         '--live', '--confirm-live'])
            except SystemExit as exc:
                assert exc.code == 2
            else:
                raise AssertionError('live mode accepted a corrupt state file')
        finally:
            (lc.live_profile_config_status, lc.paper_config_status,
             lc.live_forward_gate_status, lc.conclusion_ready,
             live.require_live_unlocked, live.build_client) = saved

        assert clients == []
        assert os.path.exists(state_path)


@_isolated_runtime_config
def test_live_mode_refuses_structurally_invalid_state_before_client_creation():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, 'live-state.json')
        with open(state_path, 'w') as fh:
            json.dump(dict(last_trade_ts=0, tok_pairs=['not-a-map']), fh)

        saved = (lc.live_profile_config_status, lc.paper_config_status,
                 lc.live_forward_gate_status, lc.conclusion_ready,
                 live.require_live_unlocked, live.build_client)
        clients = []
        try:
            lc.live_profile_config_status = lambda *a, **k: (True, '')
            lc.paper_config_status = lambda *a, **k: (True, '')
            lc.live_forward_gate_status = lambda *a, **k: (True, '')
            lc.conclusion_ready = lambda *a, **k: (True, '')
            live.require_live_unlocked = lambda: None
            live.build_client = lambda *a, **k: clients.append(1)
            try:
                lc.main(['--profile', 'cap1000_atcap3c',
                         '--state-path', state_path,
                         '--live', '--confirm-live'])
            except SystemExit as exc:
                assert exc.code == 2
            else:
                raise AssertionError('live mode accepted invalid state structure')
        finally:
            (lc.live_profile_config_status, lc.paper_config_status,
             lc.live_forward_gate_status, lc.conclusion_ready,
             live.require_live_unlocked, live.build_client) = saved

        assert clients == []
        assert os.path.exists(state_path)


def test_live_lock_is_exclusive():
    tmp = tempfile.TemporaryDirectory()
    try:
        path = os.path.join(tmp.name, 'live.lock')
        first = lc.acquire_live_lock(path)
        assert first is not None
        assert lc.acquire_live_lock(path) is None
        first.close()
        second = lc.acquire_live_lock(path)
        assert second is not None
        second.close()
    finally:
        tmp.cleanup()


def test_heartbeat_start_failure_cancels_managed_orders(monkeypatch):
    calls = []

    def fail(*args, **kwargs):
        raise RuntimeError('heartbeat unavailable')

    monkeypatch.setattr(lc, '_start_order_heartbeat', fail)
    monkeypatch.setattr(
        live, 'cancel_open_orders_for_tokens',
        lambda client, tokens, **kwargs: (
            calls.append((tokens, kwargs.get('reason'))), 2, True)[1:])
    st = dict(cycle=4, quoted_tokens=['T1'], tok_pairs={'T1': 'T2'})
    try:
        lc._start_heartbeat_or_cancel(object(), None, st)
    except RuntimeError as exc:
        assert 'heartbeat unavailable' in str(exc)
    else:
        raise AssertionError('heartbeat failure was swallowed')
    assert calls and calls[0][0] == {'T1', 'T2'}
    assert calls[0][1] == 'heartbeat_start_failed'


def test_heartbeat_reuses_the_main_client_credentials(monkeypatch):
    seen = {}

    class Heartbeat:
        pass

    def start(ledger, st, credentials=None):
        seen['credentials'] = credentials
        return Heartbeat()

    monkeypatch.setattr(lc, '_start_order_heartbeat', start)
    main = types.SimpleNamespace(credentials='main-api-creds')
    assert isinstance(lc._start_heartbeat_or_cancel(main, None, {}), Heartbeat)
    assert seen['credentials'] == 'main-api-creds'


def test_heartbeat_is_stopped_if_startup_evidence_cannot_be_written(monkeypatch):
    stopped = []

    class Heartbeat:
        heartbeat_id = 'hb'
        interval_s = 4.0
        max_age_s = 8.0

        def start(self):
            return None

        def stop(self):
            stopped.append(True)

    class Ledger:
        def append(self, *_a, **_k):
            raise OSError('ledger disk full')

    monkeypatch.setattr(
        lc.live_heartbeat, 'OrderHeartbeatMonitor',
        lambda *_a, **_k: Heartbeat())

    try:
        lc._start_order_heartbeat(Ledger(), {}, credentials='creds')
    except OSError as exc:
        assert 'ledger disk full' in str(exc)
    else:
        raise AssertionError('missing heartbeat evidence was accepted')

    assert stopped == [True], stopped


def test_build_client_forwards_existing_api_credentials(monkeypatch):
    import polymarket
    from polymarket._internal.environment import get_environment_config

    seen = {}

    from eth_account import Account

    class FakeSecure:
        @classmethod
        def create(cls, **kwargs):
            seen.update(kwargs)
            client = object.__new__(cls)
            client.wallet = kwargs['wallet']
            client.signer = Account.from_key(kwargs['private_key']).address
            client.close = lambda: None
            return client

    monkeypatch.setattr(polymarket, 'SecureClient', FakeSecure)
    monkeypatch.setenv('PRIVATE_KEY', '0x' + 'b' * 64)
    monkeypatch.setenv('POLY_FUNDER', '0x' + 'a' * 40)
    live.build_client(True, credentials='main-api-creds')
    assert seen['credentials'] == 'main-api-creds'
    assert seen['wallet'] == '0x' + 'a' * 40
    env = get_environment_config(seen['environment'])
    assert env.relayer_max_polls * env.relayer_poll_frequency_ms <= 15_000


def test_build_client_rejects_malformed_credentials(monkeypatch):
    import polymarket

    class FakeSecure:
        @classmethod
        def create(cls, **kwargs):
            raise AssertionError('malformed credentials reached the SDK')

    monkeypatch.setattr(polymarket, 'SecureClient', FakeSecure)
    monkeypatch.setenv('PRIVATE_KEY', 'not-a-private-key')
    monkeypatch.setenv('POLY_FUNDER', '0x' + 'a' * 40)
    try:
        live.build_client(True)
    except SystemExit as exc:
        assert 'format' in str(exc).lower(), exc
    else:
        raise AssertionError('malformed private key was accepted')


def test_fill_wake_helper_returns_without_waiting_for_the_interval():
    class Watcher:
        def __init__(self):
            self.event = threading.Event()
            self.consumed = 0

        def wait(self, timeout):
            return self.event.wait(timeout)

        def consume(self):
            self.consumed += 1
            self.event.clear()

    watcher = Watcher()
    watcher.event.set()
    started = time.monotonic()
    woke = lc._wait_for_fill_or_stop(threading.Event(), watcher, 5.0)
    assert woke is True
    assert watcher.consumed == 1
    assert time.monotonic() - started < 0.5


def test_fill_websocket_can_be_disabled_from_the_cli():
    assert lc.build_parser().parse_args([]).no_fill_ws is False
    assert lc.build_parser().parse_args(['--no-fill-ws']).no_fill_ws is True


@_isolated_runtime_config
def test_fill_protection_runs_before_the_book_context_load(monkeypatch):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    order = []

    class Loader:
        def load(self, _st):
            order.append('context')
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: (
        order.append('fills'), dict(fills=[], pending=[], failed=[],
                                   protected=True, ledger_error=None))[1])
    monkeypatch.setattr(live, 'collect_account_snapshot', lambda *a, **k: dict(
        positions=[], open_orders=[], collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=False, ledger=None)
    assert order[:2] == ['fills', 'context'], order


@_isolated_runtime_config
def test_fill_signal_blocks_placement_and_persists_until_rest(monkeypatch):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    calls = []
    signal = dict(kind='trade', signal_id='t1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='CONFIRMED', matched_at=100.0)

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'cancel_opposite',
                        lambda *a, **k: calls.append('protect') or 1)
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda *a, **k: calls.append('merge') or 0)
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: calls.append('redeem') or 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, last_trade_ts=200, positions={}, _end={},
              _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T2', 'T2': 'T1'})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=True,
                       fill_signals=[signal])

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert calls == ['protect'], calls
    assert st['_unconfirmed_fill_signals'] == [signal]
    assert st['last_trade_ts'] == 100, st
    assert out['fill_signals'] == 1
    assert out['fill_signals_remaining'] == 1


@_isolated_runtime_config
def test_fill_signal_guard_recovers_from_ledger_after_restart(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    calls = []
    signal = dict(kind='order', signal_id='o1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='MATCHED', matched_at=100.0)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.append('fill_signal_guard', dict(signals=[signal]), cycle=1,
                  key=('fill_signal_guard', ('order', 'o1', 'T1', 'BUY', 5.0)))

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(lc, '_protect_fill_signals',
                        lambda *a, **k: calls.append('protect') or True)
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(positions=[], open_orders=[], balance=1_000_000,
                             collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert calls == ['protect'], calls
    assert st['_unconfirmed_fill_signals'] == [signal], st


@_isolated_runtime_config
def test_pending_sell_settlement_blocks_placement_after_restart(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    calls = []
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.record_transaction(
        'sell_settlement_pending', condition_id='0xc', amount=10,
        cycle=1, error='not confirmed', extra={'order_id': 'sell1'})

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(positions=[], open_orders=[], balance=1_000_000,
                             collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert out['pending_block'] is True, out
    assert out['placed'] == 0, out
    assert calls == [], calls
    assert ledger.events('pending_sell_settlement_guard')


@_isolated_runtime_config
def test_recovered_fill_signal_guard_clears_after_rest_confirmation(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    signal = dict(kind='order', signal_id='o1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='MATCHED', matched_at=100.0)
    trade = dict(id='trade1', asset_id='T1', condition_id='0xc', side='BUY',
                 price='0.82', size='5', status='CONFIRMED',
                 matched_at=100, maker_order_amounts={'o1': 5.0})
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.append('fill_signal_guard', dict(signals=[signal]), cycle=1,
                  key=('fill_signal_guard', ('order', 'o1', 'T1', 'BUY', 5.0)))

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[trade], pending=[], failed=[], protected=True,
        ledger_error=None))
    monkeypatch.setattr(lc, '_protect_fill_signals', lambda *a, **k: True)
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(positions=[], open_orders=[], balance=1_000_000,
                             collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=False, ledger=ledger)

    assert ledger.events('fill_signal_guard_cleared')
    assert live_ledger.open_fill_signal_guards(ledger) == []
    assert '_unconfirmed_fill_signals' not in st, st


def test_fill_signal_guard_can_be_rewritten_after_clear(
        monkeypatch, tmp_path):
    signal = dict(kind='order', signal_id='o1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='MATCHED', matched_at=100.0)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    monkeypatch.setattr(lc, '_protect_fill_signals', lambda *a, **k: True)
    st = dict(cycle=1, quoted_tokens=['T1'])

    lc._protect_signal_set(None, st, [signal], ledger, 1)
    lc._clear_fill_signal_guard(ledger, 2, [signal])
    assert live_ledger.open_fill_signal_guards(ledger) == []

    lc._protect_signal_set(None, st, [signal], ledger, 3)
    assert live_ledger.open_fill_signal_guards(ledger) == [signal]


@_isolated_runtime_config
def test_fill_signal_clears_only_when_rest_trade_covers_size(monkeypatch):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    signal = dict(kind='trade', signal_id='t1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='CONFIRMED', matched_at=100.0)
    trade = dict(id='t1', asset_id='T1', condition_id='0xc', side='BUY',
                 price='0.8', size='5', matched_at=100,
                 status='CONFIRMED')

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[trade], pending=[], failed=[], protected=True,
        ledger_error=None))
    monkeypatch.setattr(live, 'cancel_opposite', lambda *a, **k: 1)
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T2', 'T2': 'T1'},
              _unconfirmed_fill_signals=[signal])

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False)

    assert '_unconfirmed_fill_signals' not in st
    assert out['fill_signals_remaining'] == 0
    assert out['pending_block'] is True


def test_fill_signal_matching_is_per_order_identity():
    signals = [
        dict(kind='order', signal_id='o1', asset_id='T1', side='BUY',
             size=5.0, price=0.8, status='MATCHED'),
        dict(kind='order', signal_id='o2', asset_id='T1', side='BUY',
             size=5.0, price=0.8, status='MATCHED'),
    ]
    batch = dict(fills=[dict(id='trade1', asset_id='T1', side='BUY', size='5',
                             maker_orders=[dict(order_id='o1',
                                                matched_amount='5')])],
                 pending=[])
    remaining = lc._remaining_fill_signals(signals, batch)
    assert [row['signal_id'] for row in remaining] == ['o2'], remaining


def test_order_signal_clears_from_per_order_matched_amount():
    signals = [dict(kind='order', signal_id='o1', asset_id='T1', side='BUY',
                    size=5.0, price=0.8, status='MATCHED')]
    batch = dict(fills=[dict(id='trade1', asset_id='T1', side='BUY',
                             size='5', price='0.82',
                             maker_order_amounts={'o1': 5.0})], pending=[])

    assert lc._remaining_fill_signals(signals, batch) == []


def test_aggregate_maker_size_does_not_clear_multiple_order_signals():
    signals = [
        dict(kind='order', signal_id='o1', asset_id='T1', side='BUY',
             size=5.0, price=0.8, status='MATCHED'),
        dict(kind='order', signal_id='o2', asset_id='T1', side='BUY',
             size=5.0, price=0.8, status='MATCHED'),
    ]
    batch = dict(fills=[dict(id='trade1', asset_id='T1', side='BUY',
                             size='5', price='0.82',
                             maker_order_ids=['o1', 'o2'])], pending=[])

    remaining = lc._remaining_fill_signals(signals, batch)
    assert [row['signal_id'] for row in remaining] == ['o1', 'o2'], remaining


def test_maker_trade_signal_clears_by_trade_id_not_taker_size():
    signals = [dict(kind='trade', signal_id='trade1', asset_id='T1',
                    side='SELL', size=20.0, price=0.8, status='MATCHED')]
    batch = dict(fills=[dict(id='trade1', asset_id='T1', side='BUY',
                             size='5', price='0.82')], pending=[])

    assert lc._remaining_fill_signals(signals, batch) == []


def test_unattributed_trade_signal_cancels_the_condition(monkeypatch):
    calls = []

    def cancel(_client, conditions, **kwargs):
        calls.append((conditions, kwargs))
        return 2, True

    monkeypatch.setattr(live, 'managed_tokens_from_state',
                        lambda *_a, **_k: set())
    monkeypatch.setattr(live, 'cancel_orders_for_conditions', cancel)
    signal = dict(kind='trade', signal_id='t1', condition_id='0xc',
                  asset_id='T1', side='UNKNOWN', size=20.0, price=0.8,
                  status='MATCHED', attribution_error='no own maker slice')

    assert lc._protect_fill_signals(object(), {}, [signal])
    assert calls
    assert calls[0][0] == ['0xc']
    assert calls[0][1]['reason'] == 'fill_signal_unattributed'


def test_fill_signal_clears_when_rest_trade_is_terminal_failed():
    signals = [dict(kind='trade', signal_id='t1', asset_id='T1', side='BUY',
                    size=5.0, price=0.8, status='MATCHED')]
    batch = dict(fills=[], pending=[], failed=[dict(
        id='t1', asset_id='T1', side='BUY', size='5', status='FAILED')])
    assert lc._remaining_fill_signals(signals, batch) == []


def test_order_signal_remains_when_failed_trade_has_no_order_mapping():
    signals = [dict(kind='order', signal_id='o1', asset_id='T1', side='BUY',
                    size=5.0, price=0.8, status='MATCHED')]
    batch = dict(fills=[], pending=[], failed=[dict(
        id='trade1', asset_id='T1', side='BUY', size='5', status='FAILED')])
    assert lc._remaining_fill_signals(signals, batch) == signals


def test_unattributed_failed_maker_row_does_not_clear_same_asset_signal():
    signal = dict(kind='order', asset_id='T1', side='BUY', size=5.0,
                  price=0.8, status='MATCHED')
    batch = dict(fills=[], pending=[], failed=[dict(
        id='failed-maker', trader_side='MAKER', asset_id='T1', side='BUY',
        size='5', status='FAILED', matched_at=100)])

    assert lc._remaining_fill_signals([signal], batch) == [signal]


def test_maker_sdk_model_without_get_does_not_break_signal_reconciliation():
    signal = dict(kind='order', asset_id='T1', side='BUY', size=5.0,
                  price=0.8, status='MATCHED')
    trade = types.SimpleNamespace(
        id='maker-trade', trader_side='MAKER', asset_id='T1', side='BUY',
        size='5', status='FAILED', maker_orders=[])

    assert lc._remaining_fill_signals(
        [signal], dict(fills=[], pending=[], failed=[trade])) == [signal]


def test_failed_maker_row_clears_only_its_attributed_order_signal(tmp_path):
    wallet = '0x' + 'c' * 40
    failed = dict(
        id='failed-maker', condition_id='0xc', asset_id='YES', outcome='Yes',
        trader_side='MAKER', side='SELL', price='0.80', size='20',
        status='FAILED', matched_at=100,
        maker_orders=[dict(
            order_id='own-no', asset_id='NO', outcome='No',
            maker_address=wallet, owner=wallet, side='BUY', price='0.40',
            matched_amount='5', fee_rate_bps='0')])

    class C:
        def __init__(self):
            self.wallet = wallet

        def list_account_trades(self):
            return [failed]

        def list_open_orders(self):
            return []

    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet=wallet, profile='p')
    st = dict(last_trade_ts=0, seen_trade_keys=[],
              quoted_tokens=['YES', 'NO'], tok_pairs={})
    batch = live.process_fill_batch(C(), st, ledger=ledger, cycle=1)
    signals = [
        dict(kind='order', signal_id='own-no', asset_id='NO', side='BUY',
             size=5.0, price=0.40, status='MATCHED'),
        dict(kind='order', signal_id='unrelated-yes', asset_id='YES',
             side='SELL', size=5.0, price=0.80, status='MATCHED'),
    ]

    remaining = lc._remaining_fill_signals(signals, batch)

    assert [signal['signal_id'] for signal in remaining] == [
        'unrelated-yes'], remaining


@_isolated_runtime_config
def test_fill_signal_protection_failure_blocks_placement(monkeypatch):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    signal = dict(kind='order', signal_id='o1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='MATCHED', matched_at=100.0)

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'cancel_opposite', lambda *a, **k: -1)
    monkeypatch.setattr(live, 'cancel_open_orders_for_tokens',
                        lambda *a, **k: (0, False))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T2', 'T2': 'T1'})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False,
                       fill_signals=[signal])

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert st['_unconfirmed_fill_signals'] == [signal]


@_isolated_runtime_config
def test_fill_signal_guard_ledger_failure_does_not_skip_protection(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    signal = dict(kind='trade', signal_id='t1', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='CONFIRMED', matched_at=100.0)
    calls = []

    class BadGuardLedger(live_ledger.LiveLedger):
        def append(self, kind, data=None, **kwargs):
            if kind == 'fill_signal_guard':
                raise OSError('ledger disk full')
            return super().append(kind, data, **kwargs)

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    ledger = BadGuardLedger(tmp_path / 'ledger.jsonl', wallet='0xw',
                            profile='cap1000_atcap3c')
    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(lc, '_protect_fill_signals',
                        lambda *a, **k: calls.append('protect') or True)
    monkeypatch.setattr(live, 'collect_account_snapshot', lambda *a, **k: dict(
        positions=[], open_orders=[], collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T2', 'T2': 'T1'})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False,
                       fill_signals=[signal], ledger=ledger)

    assert calls == ['protect'], calls
    assert out['pending_block'] is True
    assert out['placed'] == 0


@_isolated_runtime_config
def test_pending_transaction_guard_ledger_failure_does_not_skip_fill_pass(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    order = []

    class BadGuardLedger(live_ledger.LiveLedger):
        def append(self, kind, data=None, **kwargs):
            if kind == 'pending_transaction_guard':
                raise OSError('ledger disk full')
            return super().append(kind, data, **kwargs)

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    ledger = BadGuardLedger(tmp_path / 'ledger.jsonl', wallet='0xw',
                            profile='cap1000_atcap3c')
    ledger.record_transaction('merge_submitted', condition_id='0xc',
                              tx_hash='0xpending', amount=5, cycle=0)
    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: (
        order.append('fills'), dict(fills=[], pending=[], failed=[],
                                   protected=True, ledger_error=None))[1])
    monkeypatch.setattr(live, 'collect_account_snapshot', lambda *a, **k: dict(
        positions=[], open_orders=[], collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: order.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T2', 'T2': 'T1'})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert order == ['fills'], order
    assert out['pending_block'] is True
    assert out['placed'] == 0


@_isolated_runtime_config
def test_redeem_runs_after_quote_reconcile(monkeypatch):
    cfg = lc.configure_profile(p.B)
    order = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda _rows, **kw: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements',
                        lambda *a, **k: (order.append('settle'), {})[1])
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: (order.append('reconcile'), 0)[1])
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: (order.append('redeem'), 0)[1])
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=True, do_redeem=True, redeem_every=40)
    assert order == ['reconcile', 'redeem'], order


@_isolated_runtime_config
def test_live_settlement_read_runs_every_cycle_but_redeem_is_rate_limited(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    order = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        if ledger is not None:
            ledger.record_position_snapshot([], cycle=cycle, phase=phase)
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements',
                        lambda *a, **k: (order.append('settle'), {})[1])
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: (order.append('redeem'), 0)[1])
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=True, redeem_every=40,
                 ledger=ledger)
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=True, redeem_every=40,
                 ledger=ledger)
    assert order == ['settle', 'redeem', 'settle'], order


@_isolated_runtime_config
def test_redeem_retries_every_cycle_while_resolved_positions_remain(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    order = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        if ledger is not None:
            ledger.record_position_snapshot([], cycle=cycle, phase=phase)
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def settle(client, ledger, **kwargs):
        order.append('settle')
        return {'0xlost': dict(
            payout=0.0, cost=2.0,
            rows=[dict(condition_id='0xlost', asset_id='L1', outcome='No',
                       current_size=5, avg_price=0.4,
                       total_cost_usdc=2.0, current_value=0.0)])}

    def redeem(client, **kwargs):
        order.append('redeem')
        return 0

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', settle)
    monkeypatch.setattr(live, 'redeem_resolved', redeem)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral', lambda *a, **k: (0, 0.0))
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})

    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=True, redeem_every=40,
                 ledger=ledger)
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=True, redeem_every=40,
                 ledger=ledger)

    assert order == ['settle', 'redeem', 'settle', 'redeem'], order


@_isolated_runtime_config
def test_new_settlement_redeems_in_same_cycle(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    order = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def settle(client, ledger, **kwargs):
        ledger.record_settlement('0xc', 4.0, 5.0, [])
        order.append('settle')
        return {'0xc': dict(payout=5.0, cost=4.0, rows=[])}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', settle)
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: (order.append('redeem'), 0)[1])
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral', lambda *a, **k: (0, 0.0))
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=1, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    ledger.record_position_snapshot([], cycle=0, phase='startup')

    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=True, redeem_every=40,
                 ledger=ledger)

    assert order == ['settle', 'redeem'], order


@_isolated_runtime_config
def test_fake_exchange_settlement_redeem_clears_positions_and_matches_cash(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger_path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(
        ledger_path, wallet='0xwallet', profile='cap1000_atcap3c')
    paper_dir = tmp_path / 'paper'
    paper_dir.mkdir()

    class Handle:
        def __init__(self, tx):
            self.transaction_hash = tx

        def wait(self):
            return dict(transaction_hash=self.transaction_hash + '-confirmed')

    class Client:
        wallet = '0xwallet'

        def __init__(self):
            self.win = True
            self.lost = True
            self.collateral = 1000.0
            self.redeemed = []
            self.orders = [dict(
                id='pre-redeem', condition_id='0xc', asset_id='Y1',
                side='BUY', price=0.5, original_size=5,
                size_matched=0)]

        def list_positions(self, **kw):
            status = kw.get('status')
            if status == 'OPEN' or status == 'MERGEABLE':
                return []
            if status == 'REDEEMABLE' and self.win:
                return [dict(condition_id='0xc', asset_id='Y1',
                             outcome='Yes', current_size=5,
                             avg_price=0.8, total_cost_usdc=4.0)]
            if status == 'REDEEMABLE_LOST' and self.lost:
                return [dict(condition_id='0xc', asset_id='N1',
                             outcome='No', current_size=5,
                             avg_price=0.4, total_cost_usdc=2.0)]
            return []

        def list_open_orders(self, **kw):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(order_id) for order_id in order_ids}
            self.orders = [row for row in self.orders
                           if str(row['id']) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

        def list_account_trades(self, **kw):
            return []

        def list_activity(self, **kw):
            return []

        def get_balance_allowance(self, *, asset_type):
            return dict(balance=int(round(self.collateral * 1_000_000)),
                        allowances={})

        def redeem_positions(self, *, condition_id):
            self.redeemed.append(condition_id)
            self.win = False
            self.lost = False
            self.collateral = 999.0  # $5 winning payout - $6 total cost
            return Handle('0xredeem')

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    client = Client()
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['Y1', 'N1'], tok_pairs={})
    out = lc.run_cycle(
        client, True, st, loader=Loader(), cfg=cfg,
        do_merge=False, do_redeem=True, redeem_every=40,
        ledger=ledger, placement_allowed=False)
    assert out['pending_block'] is False, out
    assert client.redeemed == ['0xc']
    assert not client.win and not client.lost

    settlement = ledger.latest('settlement')['data']
    assert settlement['cost'] == 6.0
    assert settlement['payout'] == 5.0
    assert settlement['pnl'] == -1.0
    assert ledger.events('redeem_confirmed')

    with open(paper_dir / 'events.jsonl', 'w') as fh:
        fh.write(json.dumps(dict(ev='settle', ts=1, cond='0xc', pnl=-1.0)) + '\n')
    with open(paper_dir / 'state.json', 'w') as fh:
        json.dump(dict(positions={}, realized=-1.0, cash=-1.0, eq_mkt=0.0), fh)

    parity = lpr.compare(str(ledger_path), str(paper_dir), since=0)
    assert parity['strict_ok'], parity
    assert parity['cash_parity']['ok'], parity['cash_parity']
    assert parity['cash_balance_parity']['ok'], parity['cash_balance_parity']
    assert parity['cash_balance_parity']['live_delta'] == -1.0


@_isolated_runtime_config
def test_settlement_read_failure_blocks_next_placement_until_recovery(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    placed, settle_calls = [], []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        if ledger is not None:
            ledger.record_position_snapshot([], cycle=cycle, phase=phase)
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def settle(*a, **k):
        settle_calls.append(1)
        if len(settle_calls) == 1:
            raise RuntimeError('settlement listing unavailable')
        return {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: placed.append(1) or 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', settle)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    try:
        lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                     do_merge=False, do_redeem=False, ledger=ledger)
    except RuntimeError as exc:
        assert 'settlement listing' in str(exc)
    else:
        raise AssertionError('settlement failure did not abort the cycle')
    assert st['_settlement_read_failed']
    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)
    assert out['pending_block'] is True
    assert placed == [1], placed  # first cycle placed; blocked cycle did not
    assert '_settlement_read_failed' not in st
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=False, ledger=ledger)
    assert placed == [1, 1], placed


@_isolated_runtime_config
def test_live_merge_cancels_condition_orders_first(monkeypatch):
    """The combined live path must cancel pre-merge quotes before the tx."""
    cfg = lc.configure_profile(p.B)
    seen = {}

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda _rows, **kw: {})
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda _client, _inv, **kw: seen.update(kw) or 0)
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=True, do_redeem=False)
    assert seen.get('cancel_first') is True, seen


@_isolated_runtime_config
def test_live_cycle_books_confirmed_fill_before_committing_cursor(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    trade = dict(id='tr1', asset_id='T1', condition_id='0xc', side='BUY',
                 price='0.8', size='5', matched_at=100,
                 status='CONFIRMED')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        rows = [dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                     current_size=5, avg_price=0.8)]
        if ledger is not None and record:
            ledger.record_position_snapshot(rows, cycle=cycle, phase=phase)
        return dict(positions=rows, open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def detect(client, st, **kw):
        st['_pending_ts'] = 100
        st['_pending_trade_keys'] = [list(live._trade_key(trade))]
        return [trade], []

    monkeypatch.setattr(live, 'detect_new_fills', detect)
    monkeypatch.setattr(live, 'cancel_opposite',
                        lambda *a, **k: calls.append('protect') or 1)
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda _rows, **kw: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})

    def reconcile(client, intents, live_mode, **kw):
        calls.append('place')
        assert kw['ledger'] is ledger
        return 0

    monkeypatch.setattr(live, 'reconcile', reconcile)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    # The live startup path records this baseline before the first fill pass.
    ledger.record_position_snapshot([], cycle=0, phase='startup')
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=False, ledger=ledger)

    assert calls == ['protect', 'place'], calls
    kinds = [e['kind'] for e in ledger.events()]
    assert kinds.count('fill_confirmed') == 1, kinds
    assert 'protective_cancel' in kinds and 'position_snapshot' in kinds
    assert st['last_trade_ts'] == 100


@_isolated_runtime_config
def test_live_cycle_rechecks_fills_after_merge_before_placement(
        monkeypatch, tmp_path):
    """A fill during a slow merge wait must be protected before placement."""
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    trade = dict(id='tr-late', asset_id='T1', condition_id='0xc', side='BUY',
                 price='0.8', size=5, matched_at=100,
                 status='CONFIRMED')
    calls = []
    merge_visible = {'value': False}
    original_process = live.process_fill_batch

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def detect(client, st, **kw):
        if not merge_visible['value']:
            return [], [], []
        st['_pending_ts'] = 100
        st['_pending_trade_keys'] = [list(live._trade_key(trade))]
        return [trade], [], []

    def first_then_real(client, st, **kw):
        calls.append('fill')
        if len(calls) == 1:
            return dict(fills=[], pending=[], failed=[], protected=True,
                        ledger_error=None)
        return original_process(client, st, **kw)

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        rows = ([dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                      current_size=5, avg_price=0.8)]
                if merge_visible['value'] else [])
        if ledger is not None and record:
            ledger.record_position_snapshot(rows, cycle=cycle, phase=phase)
        return dict(positions=rows, open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def merge(client, inv, **kw):
        calls.append('merge')
        merge_visible['value'] = True
        return 0

    def reconcile(client, intents, live_mode, **kw):
        calls.append('place')
        return 0

    monkeypatch.setattr(live, 'process_fill_batch', first_then_real)
    monkeypatch.setattr(live, 'detect_new_fills', detect)
    monkeypatch.setattr(live, 'cancel_opposite',
                        lambda *a, **k: calls.append('protect') or 1)
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(
        live, 'fetch_positions',
        lambda *a, **k: ([dict(asset_id='T1', condition_id='0xc',
                               outcome='Yes', current_size=5, avg_price=0.8)]
                          if merge_visible['value'] else []))
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda rows, **kw: ({'0xc': dict(
                            yes=5.0, no=0.0, yes_cost=4.0, no_cost=0.0)}
                            if rows else {}))
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'merge_complete_sets', merge)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile', reconcile)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'OPP'],
              tok_pairs={'T1': 'OPP', 'OPP': 'T1'},
              last_trade_ts=0, seen_trade_keys=[])
    ledger.record_position_snapshot([], cycle=0, phase='startup')

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=False, ledger=ledger)

    assert calls == ['fill', 'merge', 'fill', 'protect', 'place'], calls
    assert out['pending_block'] is False, out
    assert ledger.events('fill_confirmed')
    assert st['last_trade_ts'] == 100


@_isolated_runtime_config
def test_fill_signal_during_merge_blocks_placement_when_rest_lags(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    signal = dict(kind='trade', signal_id='late-signal', asset_id='T1',
                  condition_id='0xc', side='BUY', size=5.0, price=0.8,
                  status='MATCHED', matched_at=100.0)
    queued = []
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def drain():
        return list(queued.pop()) if queued else []

    def merge(client, inv, **kw):
        calls.append('merge')
        queued.append([signal])
        return 0

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def reconcile(client, intents, live_mode, **kw):
        calls.append('place')
        return 0

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'merge_complete_sets', merge)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'cancel_opposite',
                        lambda *a, **k: calls.append('protect') or 1)
    monkeypatch.setattr(live, 'reconcile', reconcile)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1', 'OPP'],
              tok_pairs={'T1': 'OPP', 'OPP': 'T1'})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=False, ledger=ledger,
                       fill_signal_source=drain)

    assert calls == ['merge', 'protect'], calls
    assert out['placed'] == 0
    assert out['pending_block'] is True
    assert st['_unconfirmed_fill_signals'] == [signal]


@_isolated_runtime_config
def test_live_cycle_blocks_on_persisted_ambiguous_order_guard(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    live._record_ambiguous_order_guard(ledger, {'T1'}, cycle=0)
    calls = []

    class Client:
        wallet = '0xwallet'

        def list_open_orders(self, **_kw):
            return [Order('T1', 0.40, id='late-ambiguous')]

        def cancel_orders(self, *, order_ids):
            return dict(canceled=(), not_canceled={
                str(order_id): 'refused' for order_id in order_ids})

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (1_000_000, 1000.0))
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    out = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)

    assert calls == [], calls
    assert out['placed'] == 0
    assert out['pending_block'] is True
    assert live_ledger.open_order_ambiguities(ledger) == {'T1': []}


@_isolated_runtime_config
def test_live_cycle_blocks_placement_on_pending_trade(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    trade = dict(id='tr-pending', asset_id='T1', condition_id='0xc',
                 side='BUY', price='0.8', size='5', matched_at=100,
                 status='MATCHED')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[trade], failed=[], protected=True,
        ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda *a, **k: calls.append('merge') or 0)
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: calls.append('redeem') or 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=True, ledger=ledger)

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert calls == [], calls
    assert ledger.events('pending_trade_guard')
    assert ledger.events('placement_skipped')[-1]['data']['reason'] == (
        'pending account trade finality')


@_isolated_runtime_config
def test_live_cycle_blocks_placement_until_fill_reaches_wallet(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    trade = dict(id='tr-lag', asset_id='T1', condition_id='0xc', side='BUY',
                 price='0.8', size='5', matched_at=100,
                 status='CONFIRMED')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        # Deliberately stale: the CLOB fill exists, but the data API still
        # reports no shares.  The desk must not re-quote the opposite leg.
        return dict(positions=[], open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def process(client, st, tok=None, ledger=None, cycle=None, **kwargs):
        ledger.record_fill(trade, cycle=cycle)
        return dict(fills=[trade], pending=[], failed=[], protected=True,
                    ledger_error=None)

    monkeypatch.setattr(live, 'process_fill_batch', process)
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda *a, **k: calls.append('merge') or 0)
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: calls.append('redeem') or 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})
    ledger.record_position_snapshot([], cycle=0, phase='startup')

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=True, ledger=ledger)

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert calls == [], calls
    guard = ledger.events('fill_reflection_guard')
    assert guard and guard[-1]['data']['mismatches'][0]['asset_id'] == 'T1'
    assert ledger.events('placement_skipped')[-1]['data']['reason'] == (
        'confirmed fill not reflected in wallet positions')


@_isolated_runtime_config
def test_fill_cursor_advances_only_after_wallet_reflection(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.record_position_snapshot([], cycle=0, phase='startup')
    reconcile_calls = []

    class Client:
        wallet = '0xwallet'

        def __init__(self):
            self.positions = []
            self.order_seq = 0
            self.orders = [dict(
                id='opp-0', condition_id='0xc', asset_id='T1_no',
                side='BUY', price=0.20, original_size=5, size_matched=0)]
            self.trade = dict(
                id='tr-lag', condition_id='0xc', asset_id='T1',
                outcome='Yes', side='BUY', price=0.80, size=5,
                matched_at=100, status='CONFIRMED',
                transaction_hash='0xt')

        def list_account_trades(self, **kw):
            return [self.trade]

        def list_positions(self, **kw):
            return list(self.positions) if kw.get('status') == 'OPEN' else []

        def list_open_orders(self, **kw):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            wanted = {str(order_id) for order_id in order_ids}
            self.orders = [row for row in self.orders
                           if str(row['id']) not in wanted]
            self.order_seq += 1
            self.orders.append(dict(
                id=f'opp-{self.order_seq}', condition_id='0xc',
                asset_id='T1_no', side='BUY', price=0.20,
                original_size=5, size_matched=0))
            return dict(canceled=tuple(order_ids), not_canceled={})

        def list_activity(self, **kw):
            return []

        def get_balance_allowance(self, *, asset_type):
            return dict(balance=1_000_000_000, allowances={})

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    client = Client()
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: reconcile_calls.append(1) or 0)
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={},
              last_trade_ts=0, seen_trade_keys=[])

    first = lc.run_cycle(
        client, True, st, loader=Loader(), cfg=cfg,
        do_merge=False, do_redeem=False, ledger=ledger)
    assert first['pending_block'] is True
    assert first['placed'] == 0
    assert st['last_trade_ts'] == 0
    assert len(ledger.events('fill_confirmed')) == 1
    assert reconcile_calls == []

    client.positions = [dict(
        condition_id='0xc', asset_id='T1', outcome='Yes',
        current_size=5, avg_price=0.80)]
    second = lc.run_cycle(
        client, True, st, loader=Loader(), cfg=cfg,
        do_merge=False, do_redeem=False, ledger=ledger)
    assert second['pending_block'] is False, second
    assert st['last_trade_ts'] == 100
    assert len(ledger.events('fill_confirmed')) == 1
    assert reconcile_calls == [1]


@_isolated_runtime_config
def test_live_cycle_refreshes_pusd_after_merge(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    wanted = []
    pair = dict(yes=100.0, no=100.0, yes_cost=40.0, no_cost=50.0)

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[dict(asset_id='TY', condition_id='0xc',
                                    outcome='Yes', current_size=100,
                                    avg_price=0.4),
                               dict(asset_id='TN', condition_id='0xc',
                                    outcome='No', current_size=100,
                                    avg_price=0.5)],
                    open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='T1', leg='no', price=0.75,
                            size=2000.0, tick=0.01,
                            sleeve_sizes={'low': 2000.0})]
        return out

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda rows, **k: {'0xc': pair} if rows else {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 1)
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda _c: (2_000_000, 2000.0))
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda _c, rows, _live, **k: wanted.extend(rows) or len(rows))
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['TY', 'TN'], tok_pairs={})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=False, ledger=ledger)

    assert out['collateral_usd'] == 2000.0, out
    assert out['cash_trimmed'] == 0, out
    assert wanted and wanted[0]['token'] == 'T1', wanted
    guard = ledger.events('collateral_guard')[-1]['data']
    assert guard['collateral_usd'] == 2000.0, guard


@_isolated_runtime_config
def test_live_cycle_blocks_placement_when_merge_fails(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    pair = dict(yes=100.0, no=100.0, yes_cost=40.0, no_cost=50.0)
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[dict(asset_id='TY', condition_id='0xc',
                                    outcome='Yes', current_size=100,
                                    avg_price=0.4),
                               dict(asset_id='TN', condition_id='0xc',
                                    outcome='No', current_size=100,
                                    avg_price=0.5)],
                    open_orders=[], balance=1_000_000,
                    collateral_usd=1000.0)

    def merge(client, inv, **kwargs):
        ledger.record_transaction('merge_failed', condition_id='0xc',
                                  cycle=kwargs['cycle'], error='reverted')
        ledger.record_transaction(
            'merge_precancel_failed', cycle=kwargs['cycle'],
            error='pre-merge cancellation not confirmed',
            extra=dict(conditions=['0xc']))
        return 0

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda rows, **k: {'0xc': pair} if rows else {})
    monkeypatch.setattr(live, 'merge_complete_sets', merge)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['TY', 'TN'], tok_pairs={})

    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=False, ledger=ledger)

    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert calls == [], calls
    assert ledger.events('merge_failure_guard')
    assert ledger.events('merge_precancel_guard')
    assert ledger.events('placement_skipped')[-1]['data']['reason'] == (
        'merge failed; inventory is uncertain')


@_isolated_runtime_config
def test_live_cycle_does_not_place_if_ledger_cannot_book_fill(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    trade = dict(id='tr1', asset_id='T1', condition_id='0xc', side='BUY',
                 price='0.8', size='5', matched_at=100,
                 status='CONFIRMED')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'detect_new_fills',
                        lambda *a, **k: ([trade], []))
    monkeypatch.setattr(live, 'cancel_opposite',
                        lambda *a, **k: calls.append('protect') or 1)
    monkeypatch.setattr(ledger, 'record_fill',
                        lambda *a, **k: (_ for _ in ()).throw(OSError('disk')))
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    try:
        lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                     do_merge=False, do_redeem=False, ledger=ledger)
    except RuntimeError as exc:
        assert 'ledger append failed' in str(exc)
    else:
        raise AssertionError('ledger failure did not abort the cycle')
    assert calls == ['protect'], calls


@_isolated_runtime_config
def test_live_cycle_caps_new_orders_to_available_pusd(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    seen = {}

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        ledger.record_position_snapshot([], cycle=cycle, phase=phase,
                                        collateral_usd=0.0)
        return dict(positions=[], open_orders=[], balance=0,
                    collateral_usd=0.0)

    def intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='T1', leg='no', price=0.8,
                            size=5.0, tick=0.01, sleeve_sizes={'low': 5.0})]
        out['kept_notional'] = 4.0
        return out

    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda _r, **kw: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})

    def reconcile(client, wanted, live_mode, **kw):
        seen['intents'] = list(wanted)
        return 0

    monkeypatch.setattr(live, 'reconcile', reconcile)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)
    assert seen['intents'] == []
    assert out['cash_trimmed'] == 1
    assert out['cash_guard_ok'] is False
    assert out['collateral_usd'] == 0.0
    assert any(e['kind'] == 'collateral_guard' for e in ledger.events())


@_isolated_runtime_config
def test_live_cycle_without_ledger_still_blocks_unknown_cash(monkeypatch):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    called = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='T1', leg='no', price=0.8,
                            size=5.0, tick=0.01, sleeve_sizes={'low': 5.0})]
        out['kept_notional'] = 4.0
        return out

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'fetch_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'fetch_collateral',
                        lambda *a, **k: (None, None))
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: called.append(1) or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False)
    assert out['cash_guard_ok'] is False
    assert out['cash_trimmed'] == 1
    assert out['placed'] == 0
    assert called == []


@_isolated_runtime_config
def test_live_cycle_unknown_pusd_does_not_cancel_or_replace_orders(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        ledger.record_position_snapshot([], cycle=cycle, phase=phase)
        return dict(positions=[], open_orders=[], balance=None,
                    collateral_usd=None)

    def intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='T1', leg='no', price=0.8,
                            size=5.0, tick=0.01, sleeve_sizes={'low': 5.0})]
        return out

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('reconcile') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: intents())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger)
    assert calls == [], calls
    assert out['collateral_usd'] is None
    assert out['cash_guard_ok'] is False
    assert any(e['kind'] == 'placement_skipped'
               and 'pUSD balance is unknown' in (e['data'] or {}).get('reason', '')
               for e in ledger.events())


@_isolated_runtime_config
def test_live_cycle_stale_heartbeat_blocks_new_orders(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    seen = {}

    class Loader:
        def load(self, _st):
            return {}, {'0xc': ('Tyes', 'Tnew'), '_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=0,
                    collateral_usd=1000.0)

    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda _r, **kw: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    def blocked_intents():
        out = _empty_out()
        out['kept'] = [dict(cond='0xc', token='Tnew', leg='no', price=0.8,
                            size=5.0, tick=0.01,
                            sleeve_sizes={'low': 5.0})]
        return out

    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: blocked_intents())

    def reconcile(*a, **k):
        seen['called'] = True
        return 1

    monkeypatch.setattr(live, 'reconcile', reconcile)
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})
    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger,
                       placement_allowed=lambda: False)
    assert out['placed'] == 0 and 'called' not in seen
    assert st['quoted_tokens'] == [], st
    assert st['tok_pairs'] == {}, st
    skipped = ledger.events('placement_skipped')
    assert skipped and skipped[-1]['data']['reason'] == 'order heartbeat is stale'


@_isolated_runtime_config
def test_live_cycle_revoked_runtime_unlock_blocks_orders_and_chain_ops(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    calls = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(positions=[], open_orders=[], balance=0,
                             collateral_usd=1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: calls.append('place') or 0)
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda *a, **k: calls.append('merge') or 0)
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: calls.append('redeem') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=[], tok_pairs={})

    out = lc.run_cycle(
        None, True, st, loader=Loader(), cfg=cfg, ledger=ledger,
        runtime_gate=lambda: False)

    assert calls == [], calls
    assert out['placed'] == 0, out
    skipped = ledger.events('placement_skipped')
    assert skipped and 'unlock' in skipped[-1]['data']['reason'].lower(), skipped


def test_tape_freshness_rejects_missing_or_old_books():
    now = 1_000_000.0
    limit = min(lc.MAX_BOOK_AGE_S, float(live.CFG['book_keep']))
    assert lc.tape_freshness({}, now=now)['fresh'] is True
    assert lc.tape_freshness(
        {'_tape_latest_ts': now - limit - 1},
        now=now)['fresh'] is False
    assert lc.tape_freshness(
        {'_tape_latest_ts': now - limit + 1},
        now=now)['fresh'] is True
    assert lc.tape_freshness(
        {'_tape_latest_ts': now + 3600}, now=now)['fresh'] is False


def test_tape_freshness_cannot_outlive_the_book_retention_window(monkeypatch):
    now = 1_000_000.0
    monkeypatch.setitem(live.CFG, 'book_keep', 300.0)
    monkeypatch.setattr(lc, 'MAX_BOOK_AGE_S', 600.0)

    assert lc.tape_freshness(
        {'_tape_latest_ts': now - 301.0}, now=now)['fresh'] is False


def test_live_cycle_stale_tape_cancels_quotes_and_blocks_placement(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    seen = dict(cancelled=0, placed=False)

    class Loader:
        def load(self, st):
            st['_tape_latest_ts'] = time.time() - lc.MAX_BOOK_AGE_S - 60
            st['_tape_books'] = 0
            return {}, {'_end': {}}, {}, {}, {}

    def snapshot(client, ledger=None, cycle=None, phase='start', record=True):
        return dict(positions=[], open_orders=[], balance=0,
                    collateral_usd=1000.0)

    def cancel(_client, _tokens, **kwargs):
        seen['cancelled'] += 1
        return 0, True

    monkeypatch.setattr(live, 'detect_new_fills', lambda *a, **k: [])
    monkeypatch.setattr(live, 'collect_account_snapshot', snapshot)
    monkeypatch.setattr(live, 'inventory_from_positions', lambda _r, **kw: {})
    monkeypatch.setattr(live, 'managed_tokens_from_state',
                        lambda *a, **k: {'T1'})
    monkeypatch.setattr(live, 'cancel_open_orders_for_tokens', cancel)
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    monkeypatch.setattr(live, 'reconcile', lambda *a, **k: seen.update(
        placed=True) or 1)

    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})
    out = lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                       do_merge=False, do_redeem=False, ledger=ledger,
                       placement_allowed=True)

    assert out['placed'] == 0 and not seen['placed']
    assert out['tape_fresh'] is False
    assert seen['cancelled'] == 1
    assert ledger.events('tape_stale_guard')


@_isolated_runtime_config
def test_live_cycle_blocks_placement_while_merge_is_pending(monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.record_transaction('merge_submitted', condition_id='0xc',
                              tx_hash='0xmerge', amount=5, cycle=1)
    called = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    class Client:
        def list_activity(self, **kw):
            return []

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(positions=[], open_orders=[], balance=1_000_000,
                             collateral_usd=1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions',
                        lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets',
                        lambda *a, **k: called.append('merge') or 0)
    monkeypatch.setattr(live, 'redeem_resolved',
                        lambda *a, **k: called.append('redeem') or 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: called.append('place') or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})
    out = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                       do_merge=True, do_redeem=True, ledger=ledger)
    assert out['pending_block'] is True
    assert out['placed'] == 0
    assert called == [], called
    assert any(e['kind'] == 'pending_transaction_guard' for e in ledger.events())
    assert ledger.events('placement_skipped')[-1]['data']['reason'] == (
        'pending merge/redeem confirmation')


@_isolated_runtime_config
def test_live_cycle_adds_recovery_cooldown_after_activity_confirmation(
        monkeypatch, tmp_path):
    cfg = lc.configure_profile(p.CAP1000_ATCAP3C)
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.record_transaction('merge_submitted', condition_id='0xc',
                              tx_hash='0xmerge', amount=5, cycle=1)
    placed = []

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    class Client:
        def list_activity(self, **kw):
            return [dict(type='MERGE', transaction_hash='0xmerge',
                         condition_id='0xc', amount=5)]

    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(positions=[], open_orders=[], balance=1_000_000,
                             collateral_usd=1000.0))
    monkeypatch.setattr(live, 'inventory_from_positions', lambda *a, **k: {})
    monkeypatch.setattr(live, 'merge_complete_sets', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'redeem_resolved', lambda *a, **k: 0)
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'reconcile',
                        lambda *a, **k: placed.append(1) or 0)
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())
    st = dict(cycle=0, positions={}, _end={}, _books_last={},
              quote_meta={}, quoted_tokens=['T1'], tok_pairs={})

    first = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                         do_merge=False, do_redeem=False, ledger=ledger)
    assert first['pending_block'] is True
    assert st['_pending_recovery_cooldown'] == 1
    second = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                          do_merge=False, do_redeem=False, ledger=ledger)
    assert second['pending_block'] is True
    assert '_pending_recovery_cooldown' not in st
    third = lc.run_cycle(Client(), True, st, loader=Loader(), cfg=cfg,
                         do_merge=False, do_redeem=False, ledger=ledger)
    assert third['pending_block'] is False
    assert placed == [1], placed
    assert len(ledger.events('merge_confirmed')) == 1


def test_shutdown_helper_cancels_only_managed_orders_and_stops_heartbeat(tmp_path):
    ledger = live_ledger.LiveLedger(tmp_path / 'ledger.jsonl',
                                    wallet='0xwallet', profile='cap1000_atcap3c')
    st = dict(quoted_tokens=['OURS'], tok_pairs={}, cycle=7)

    class Client:
        def __init__(self):
            self.cancelled = []
            self.open_orders = [
                dict(id='our1', asset_id='OURS', condition_id='0xc'),
                dict(id='manual1', asset_id='MANUAL', condition_id='0xd')]

        def list_open_orders(self):
            return list(self.open_orders)

        def cancel_orders(self, order_ids):
            self.cancelled.extend(order_ids)
            wanted = set(order_ids)
            self.open_orders = [
                o for o in self.open_orders if o.get('id') not in wanted]
            return dict(canceled=list(order_ids))

    class Heartbeat:
        def __init__(self):
            self.stopped = 0

        def stop(self):
            self.stopped += 1

    client = Client()
    heartbeat = Heartbeat()
    n, confirmed = lc._shutdown_managed_orders(
        client, st, ledger, heartbeat=heartbeat)
    assert (n, confirmed) == (1, True), (n, confirmed)
    assert client.cancelled == ['our1'], client.cancelled
    assert heartbeat.stopped == 1
    assert ledger.events('shutdown_cancel')[-1]['data']['confirmed'] is True


@_isolated_runtime_config
def test_live_startup_requires_existing_state_and_ledger(
        monkeypatch, tmp_path):
    state_path = tmp_path / 'missing-state.json'
    ledger_path = tmp_path / 'missing-ledger.jsonl'
    clients = []

    monkeypatch.setattr(lc, 'live_profile_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: clients.append(1))

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted missing canonical files')
    assert clients == []
    assert not ledger_path.exists()


@_isolated_runtime_config
def test_live_startup_requires_ready_p4_evidence(monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    clients = []
    monkeypatch.setattr(lc, 'live_profile_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status',
                        lambda *a, **k: (False, 'BLOCKED / NOT READY'))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: clients.append(1))

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted blocked P4 evidence')
    assert clients == []


def test_live_p4_gate_blocks_missing_canonical_identity(tmp_path):
    ok, reason = lc.live_p4_evidence_status(
        str(tmp_path / 'missing-state.json'),
        str(tmp_path / 'missing-ledger.jsonl'),
        'cap1000_atcap3c')
    assert not ok
    assert 'BLOCKED' in reason


@_isolated_runtime_config
def test_live_startup_profile_allowlist_is_cap1000(monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path, profile='b')
    clients = []
    monkeypatch.setattr(lc, 'live_profile_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: clients.append(1))

    try:
        lc.main(['--profile', 'b', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted a non-cap1000 profile')
    assert clients == []


@_isolated_runtime_config
def test_audit_live_fails_closed_on_partial_tail_without_writes(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    state_before = state_path.read_bytes()
    before = ledger_path.read_bytes()
    with open(ledger_path, 'ab') as fh:
        fh.write(b'{"partial":')
    partial = ledger_path.read_bytes()
    seen = {}

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'audit_live_account',
                        lambda *a, **k: (seen.update(k), dict(ok=True, errors=[]))[1])
    args = types.SimpleNamespace(
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')

    assert lc.cmd_audit_live(args) == 2
    assert ledger_path.read_bytes() == partial
    assert state_path.read_bytes() == state_before
    assert seen == {}


def test_audit_live_valid_run_is_read_only(monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    lock_path = state_path.with_suffix(state_path.suffix + '.lock')
    state_before = state_path.read_bytes()
    ledger_before = ledger_path.read_bytes()
    seen = {}

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(
        live, 'audit_live_account',
        lambda *a, **k: (seen.update(k), dict(ok=True, errors=[]))[1])
    args = types.SimpleNamespace(
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_audit_live(args) == 0
    assert state_path.read_bytes() == state_before
    assert ledger_path.read_bytes() == ledger_before
    assert not lock_path.exists()
    assert seen.get('record_result') is False
    assert seen.get('recover_pending') is False


def test_audit_live_does_not_truncate_existing_lock_file(monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    lock_path = state_path.with_suffix(state_path.suffix + '.lock')
    lock_path.write_bytes(b'72911')

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(
        live, 'audit_live_account',
        lambda *a, **k: dict(ok=True, errors=[]))
    args = types.SimpleNamespace(
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_audit_live(args) == 0
    assert lock_path.read_bytes() == b'72911'


def test_audit_live_refuses_missing_identity_before_client(monkeypatch, tmp_path):
    monkeypatch.setattr(
        live, 'build_client',
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError('audit opened a client without canonical files')))
    args = types.SimpleNamespace(
        state_path=str(tmp_path / 'missing-state.json'),
        ledger_path=str(tmp_path / 'missing-ledger.jsonl'),
        profile='cap1000_atcap3c')
    assert lc.cmd_audit_live(args) == 2


def test_audit_live_profile_allowlist_is_cap1000(monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    monkeypatch.setattr(
        live, 'build_client',
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError('audit accepted a non-authorized profile')))
    args = types.SimpleNamespace(
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='b')
    assert lc.cmd_audit_live(args) == 2


def test_audit_live_endpoint_failure_is_fail_closed_and_read_only(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    state_before = state_path.read_bytes()
    ledger_before = ledger_path.read_bytes()

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(
        live, 'audit_live_account',
        lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError('activity pagination truncated')))
    args = types.SimpleNamespace(
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_audit_live(args) == 2
    assert state_path.read_bytes() == state_before
    assert ledger_path.read_bytes() == ledger_before


def test_audit_live_rejects_signer_wallet_identity_mismatch(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    state_before = state_path.read_bytes()
    ledger_before = ledger_path.read_bytes()

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xdifferent')
    args = types.SimpleNamespace(
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_audit_live(args) == 2
    assert state_path.read_bytes() == state_before
    assert ledger_path.read_bytes() == ledger_before


@_isolated_runtime_config
def test_live_startup_refuses_unmanaged_wallet_assets_before_recovery(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    calls = []
    cleanup = []

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'fetch_settlement_positions',
                        lambda *a, **k: [])
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(
            user='0xwallet',
            positions=[dict(asset_id='MANUAL', condition_id='0xc',
                            outcome='Yes', current_size=5, avg_price=0.5)],
            open_orders=[], balance=1_000_000, collateral_usd=1.0))
    monkeypatch.setattr(live, 'baseline_trade_cursor',
                        lambda *a, **k: calls.append('baseline'))
    monkeypatch.setattr(live, 'process_fill_batch',
                        lambda *a, **k: calls.append('fills'))
    monkeypatch.setattr(
        live, 'cancel_open_orders_for_tokens',
        lambda client, tokens, **kwargs: (
            cleanup.append(kwargs.get('reason')), 0, True)[1:])

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted an unmanaged wallet position')
    assert calls == [], calls
    assert cleanup == ['startup_scope_refused'], cleanup
    assert ledger_path.exists()
    assert any(event['kind'] == 'startup_scope_refused'
               for event in live_ledger.LiveLedger(
                   str(ledger_path), wallet='0xwallet',
                   profile='cap1000_atcap3c',
                   repair=False).events())


@_isolated_runtime_config
def test_live_startup_refuses_unmanaged_redeemable_assets(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    calls = []
    cleanup = []

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'fetch_settlement_positions',
                        lambda *a, **k: [])
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(user='0xwallet', positions=[], open_orders=[],
                             balance=1_000_000, collateral_usd=1.0))
    monkeypatch.setattr(
        live, 'fetch_settlement_positions',
        lambda *a, **k: [dict(asset_id='MANUAL', condition_id='0xc',
                              outcome='Yes', current_size=5, avg_price=0.5)])
    monkeypatch.setattr(live, 'baseline_trade_cursor',
                        lambda *a, **k: calls.append('baseline'))
    monkeypatch.setattr(live, 'process_fill_batch',
                        lambda *a, **k: calls.append('fills'))
    monkeypatch.setattr(
        live, 'cancel_open_orders_for_tokens',
        lambda client, tokens, **kwargs: (
            cleanup.append(kwargs.get('reason')), 0, True)[1:])

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted an unmanaged redeemable leg')
    assert calls == [], calls
    assert cleanup == ['startup_scope_refused'], cleanup


@_isolated_runtime_config
def test_live_startup_failure_before_audit_cancels_managed_orders(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    cleanup = []
    stopped = []

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    class Heartbeat:
        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(lc, '_start_heartbeat_or_cancel',
                        lambda *a, **k: Heartbeat())
    monkeypatch.setattr(live, 'fetch_settlement_positions',
                        lambda *a, **k: [])
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(user='0xwallet', positions=[], open_orders=[],
                             balance=1_000_000, collateral_usd=1000.0))
    monkeypatch.setattr(live, 'baseline_trade_cursor', lambda *a, **k: None)
    monkeypatch.setattr(
        live, 'process_fill_batch',
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError('fill recovery failed')))
    monkeypatch.setattr(
        live, 'cancel_open_orders_for_tokens',
        lambda client, tokens, **kwargs: (
            cleanup.append(kwargs.get('reason')), 0, True)[1:])

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live'])
    except RuntimeError as exc:
        assert 'fill recovery failed' in str(exc)
    else:
        raise AssertionError('startup failure was swallowed')
    assert cleanup == ['startup_failed'], cleanup
    assert stopped == [True], stopped


@_isolated_runtime_config
def test_live_startup_refuses_when_fill_protection_fails(monkeypatch,
                                                          tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    cleanup = []
    stopped = []

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    class Heartbeat:
        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(lc, '_start_heartbeat_or_cancel',
                        lambda *a, **k: Heartbeat())
    monkeypatch.setattr(live, 'fetch_settlement_positions',
                        lambda *a, **k: [])
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(user='0xwallet', positions=[], open_orders=[],
                             balance=1_000_000, collateral_usd=1000.0))
    monkeypatch.setattr(live, 'baseline_trade_cursor', lambda *a, **k: None)
    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=False,
        ledger_error=None))
    monkeypatch.setattr(
        live, 'cancel_open_orders_for_tokens',
        lambda client, tokens, **kwargs: (
            cleanup.append(kwargs.get('reason')), 0, True)[1:])

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live'])
    except RuntimeError as exc:
        assert 'fill protection failed' in str(exc)
    else:
        raise AssertionError('startup accepted an unprotected fill')
    assert cleanup == ['startup_protective_cancel_failed'], cleanup
    assert stopped == [True], stopped


@_isolated_runtime_config
def test_live_startup_audit_failure_cancels_managed_orders(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    cancels = []
    fill_calls = []
    stopped = []

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    class Heartbeat:
        def stop(self):
            stopped.append(True)

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(lc, '_start_heartbeat_or_cancel',
                        lambda *a, **k: Heartbeat())
    monkeypatch.setattr(live, 'fetch_settlement_positions',
                        lambda *a, **k: [])
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(user='0xwallet', positions=[], open_orders=[],
                             balance=1_000_000, collateral_usd=1000.0))
    monkeypatch.setattr(live, 'baseline_trade_cursor', lambda *a, **k: None)
    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: (
        fill_calls.append(dict(k)), dict(
            fills=[], pending=[], failed=[], protected=True,
            ledger_error=None))[1])
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'audit_live_account', lambda *a, **k: dict(
        ok=False, errors=['synthetic audit failure']))
    monkeypatch.setattr(
        live, 'cancel_open_orders_for_tokens',
        lambda client, tokens, **kwargs: (
            cancels.append((set(tokens), kwargs.get('reason'))), 1, True)[1:])

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted a failed audit')
    assert cancels and cancels[0][1] == 'startup_audit_failed', cancels
    assert fill_calls and fill_calls[0].get('commit') is False, fill_calls
    assert stopped == [True], stopped


@_isolated_runtime_config
def test_live_single_cycle_starts_heartbeat_and_always_shuts_down(
        monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    calls = []
    cycle_kwargs = {}

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    class Heartbeat:
        heartbeat_id = 'test-heartbeat'
        interval_s = 4.0
        max_age_s = 8.0

        def check(self):
            return True

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'live_unlocked', lambda: False)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'fetch_settlement_positions',
                        lambda *a, **k: [])
    monkeypatch.setattr(
        live, 'collect_account_snapshot',
        lambda *a, **k: dict(user='0xwallet', positions=[], open_orders=[],
                             balance=1_000_000, collateral_usd=1.0))
    monkeypatch.setattr(live, 'baseline_trade_cursor', lambda *a, **k: None)
    monkeypatch.setattr(
        live, 'process_fill_batch',
        lambda *a, **k: dict(fills=[], pending=[], failed=[], protected=True,
                             ledger_error=None))
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(
        live, 'audit_live_account', lambda *a, **k: dict(ok=True))
    monkeypatch.setattr(
        lc, '_start_order_heartbeat',
        lambda ledger, st, **kwargs: (
            calls.append('heartbeat'), Heartbeat())[1])
    monkeypatch.setattr(
        lc, '_shutdown_managed_orders',
        lambda *a, **k: (calls.append('shutdown'), (0, True))[1])
    def run_cycle(*_a, **kwargs):
        cycle_kwargs.update(kwargs)
        return _empty_out()

    monkeypatch.setattr(lc, 'run_cycle', run_cycle)

    lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
             '--ledger-path', str(ledger_path), '--no-prewarm',
             '--live', '--confirm-live'])
    assert calls == ['heartbeat', 'shutdown'], calls
    assert callable(cycle_kwargs.get('runtime_gate')), cycle_kwargs
    assert cycle_kwargs['runtime_gate']() is False


def test_loop_shutdown_failure_must_exit_nonzero(monkeypatch):
    """A loop exit with unconfirmed cancels must not look successful."""
    calls = []

    class Heartbeat:
        def stop(self):
            calls.append('heartbeat_stop')

    monkeypatch.setattr(
        lc, '_shutdown_managed_orders',
        lambda *a, **k: (calls.append('shutdown'), (0, False))[1])
    try:
        lc._shutdown_or_exit(None, {}, None, Heartbeat())
    except SystemExit as exc:
        assert exc.code == 2, exc
    else:
        raise AssertionError('unconfirmed loop shutdown exited successfully')
    assert calls == ['shutdown'], calls


def test_live_runtime_rejects_paper_parity_breaking_switches():
    assert lc.live_runtime_config_status(30, 40, True, True)[0]
    for args in ((29, 40, True, True), (30, 39, True, True),
                 (30, 40, False, True), (30, 40, True, False)):
        ok, reason = lc.live_runtime_config_status(*args)
        assert not ok, (args, reason)


def test_audit_live_refuses_when_live_lock_is_held(monkeypatch, tmp_path):
    state_path, ledger_path = _write_identity(tmp_path)
    state_path.with_suffix(state_path.suffix + '.lock').write_bytes(b'other-pid')
    monkeypatch.setattr(lc, 'acquire_live_lock', lambda _path, **_kw: None)
    monkeypatch.setattr(
        live, 'build_client',
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError('audit must not open a client while live holds the lock')))
    args = types.SimpleNamespace(
        state_path=str(state_path),
        ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_audit_live(args) == 2


@_isolated_runtime_config
def test_live_flatten_starts_heartbeat_and_always_shuts_down(
        monkeypatch, tmp_path):
    calls = []
    state_path, ledger_path = _write_identity(tmp_path)

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet='0xwallet', signer='0xsigner',
            source='secureclient_create')

    class Heartbeat:
        pass

    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(lc, '_start_order_heartbeat',
                        lambda ledger, st, **kwargs: (
                            calls.append('heartbeat'), Heartbeat())[1])
    monkeypatch.setattr(lc, '_shutdown_managed_orders',
                        lambda *a, **k: (calls.append('shutdown'), (0, True))[1])
    monkeypatch.setattr(live, 'flatten_positions',
                        lambda *a, **k: (calls.append('flatten'),
                                         dict(ok=True, errors=[]))[1])
    args = types.SimpleNamespace(
        live=True, confirm_live=True, emergency_flatten_confirm=True,
        flatten=True, flatten_all=True,
        flatten_condition=[], flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_flatten_live(args) == 0
    assert calls == ['heartbeat', 'flatten', 'shutdown'], calls
    ledger = live_ledger.LiveLedger(
        ledger_path, wallet='0xwallet', profile='cap1000_atcap3c',
        repair=False)
    assert ledger.events('flatten_authorization'), [e['kind'] for e in ledger.events()]


def test_live_flatten_rejects_non_authorized_profile_before_client(
        monkeypatch, tmp_path):
    monkeypatch.setattr(
        live, 'build_client',
        lambda *a, **k: (_ for _ in ()).throw(
            AssertionError('flatten accepted a non-authorized profile')))
    args = types.SimpleNamespace(
        live=True, confirm_live=True, emergency_flatten_confirm=True,
        flatten=True, flatten_all=True,
        flatten_condition=[], flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(tmp_path / 'state.json'),
        ledger_path=str(tmp_path / 'ledger.jsonl'),
        profile='b')
    assert lc.cmd_flatten_live(args) == 2


@_isolated_runtime_config
def test_flatten_recovers_managed_tokens_from_ledger_when_state_is_empty(
        monkeypatch, tmp_path):
    ledger_path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(
        ledger_path, wallet='0xwallet', profile='cap1000_atcap3c')
    ledger.record_order_intent(dict(
        token='T1', cond='0xc', leg='no', price=0.5, size=5.0,
        tick=0.01), cycle=1)
    seen = {}

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'load_state', lambda strict=False: {})
    monkeypatch.setattr(
        live, 'flatten_positions',
        lambda *a, **k: (seen.update(tokens=k.get('tokens')),
                         dict(ok=True, errors=[]))[1])
    args = types.SimpleNamespace(
        live=False, confirm_live=False, flatten=True, flatten_all=False,
        flatten_condition=[], flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(tmp_path / 'state.json'),
        ledger_path=str(ledger_path), profile='cap1000_atcap3c')

    assert lc.cmd_flatten_live(args) == 0
    assert seen['tokens'] == ['T1'], seen


@_isolated_runtime_config
def test_flatten_combined_blocks_on_ledger_only_ambiguity_guard(
        monkeypatch, tmp_path):
    ledger_path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(
        ledger_path, wallet='0xwallet', profile='cap1000_atcap3c')
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=1, order_ids=('guarded-order',))
    seen = {'sells': []}

    class Book:
        bids = [dict(price=0.79, size=100)]
        asks = [dict(price=0.80, size=100)]
        tick_size = 0.01
        min_order_size = 1

    class Client:
        wallet = '0xwallet'

        def list_positions(self, **kw):
            if kw.get('status') == 'OPEN':
                return [dict(asset_id='T1', condition_id='0xc', outcome='No',
                             current_size=10, avg_price=0.8)]
            return []

        def list_open_orders(self):
            return []

        def get_order_book(self, *, asset_id):
            return Book()

        def place_market_order(self, **kw):
            seen['sells'].append(kw)
            return dict(ok=True, order_id='sell1', trade_ids=('tr1',))

    client = Client()
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: client)
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(live, 'load_state', lambda strict=False: {})
    real_flatten = live.flatten_positions

    def flatten(*args, **kwargs):
        seen['tokens'] = kwargs.get('tokens')
        return real_flatten(*args, **kwargs)

    monkeypatch.setattr(live, 'flatten_positions', flatten)
    args = types.SimpleNamespace(
        live=False, confirm_live=False, flatten=True, flatten_all=False,
        flatten_condition=[], flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(tmp_path / 'state.json'),
        ledger_path=str(ledger_path), profile='cap1000_atcap3c')

    assert lc.cmd_flatten_live(args) == 2
    assert seen.get('tokens') == ['T1'], seen
    assert seen['sells'] == [], seen



def test_live_flatten_requires_explicit_emergency_authorization_before_client(
        monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(
        live, 'build_client',
        lambda *a, **k: (calls.append('client'),
                         (_ for _ in ()).throw(AssertionError('client opened')))[1])
    args = types.SimpleNamespace(
        live=True, confirm_live=True, emergency_flatten_confirm=False,
        flatten=True, flatten_all=True, flatten_condition=[],
        flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(tmp_path / 'state.json'),
        ledger_path=str(tmp_path / 'ledger.jsonl'),
        profile='cap1000_atcap3c')
    assert lc.cmd_flatten_live(args) == 2
    assert calls == []


def test_dry_run_flatten_is_read_only_and_creates_no_canonical_files(
        monkeypatch, tmp_path):
    state_path = tmp_path / 'missing-state.json'
    ledger_path = tmp_path / 'missing-ledger.jsonl'
    seen = {}

    class Client:
        pass

    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0x' + 'b' * 40)
    monkeypatch.setattr(
        live, 'flatten_positions',
        lambda *a, **k: (seen.update(k), dict(ok=True, errors=[]))[1])
    args = types.SimpleNamespace(
        live=False, confirm_live=False, emergency_flatten_confirm=False,
        flatten=True, flatten_all=True, flatten_condition=[],
        flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(state_path), ledger_path=str(ledger_path),
        profile='cap1000_atcap3c')
    assert lc.cmd_flatten_live(args) == 0
    assert seen.get('ledger') is None, seen
    assert not state_path.exists(), state_path
    assert not ledger_path.exists(), ledger_path


@_isolated_runtime_config
def test_loop_state_save_failure_is_fatal_and_cancels_managed_orders(
        monkeypatch, tmp_path):
    wallet = '0x' + 'a' * 40
    state_path, ledger_path = _write_identity(tmp_path, wallet=wallet)
    calls = []
    cycles = []
    save_calls = []

    class Client:
        _poly_weather_identity_evidence = dict(
            verified=True, wallet=wallet, signer='0x' + 'b' * 40,
            source='secureclient_create')

    class Heartbeat:
        check = True

        def stop(self):
            calls.append('heartbeat_stop')

    def save_state(_st):
        save_calls.append(1)
        if len(save_calls) == 1:
            return
        calls.append('state_save_failed')
        raise OSError('injected state write failure')

    def run_cycle(*_a, **_k):
        cycles.append(1)
        if len(cycles) > 1:
            raise SystemExit(0)
        return _empty_out()

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_p4_evidence_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_runtime_config_status', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: wallet)
    monkeypatch.setattr(lc, '_start_order_heartbeat',
                        lambda *a, **k: Heartbeat())
    monkeypatch.setattr(live, 'collect_account_snapshot',
                        lambda *a, **k: dict(
                            user=wallet, positions=[], open_orders=[],
                            balance=1_000_000, collateral_usd=1000.0))
    monkeypatch.setattr(live, 'fetch_settlement_positions', lambda *a, **k: [])
    monkeypatch.setattr(live, 'baseline_trade_cursor', lambda *a, **k: None)
    monkeypatch.setattr(live, 'process_fill_batch', lambda *a, **k: dict(
        fills=[], pending=[], failed=[], protected=True, ledger_error=None))
    monkeypatch.setattr(live, 'record_live_settlements', lambda *a, **k: {})
    monkeypatch.setattr(live, 'audit_live_account', lambda *a, **k: dict(ok=True))
    monkeypatch.setattr(live, 'save_state', save_state)
    monkeypatch.setattr(lc, 'run_cycle', run_cycle)
    monkeypatch.setattr(lc, '_shutdown_managed_orders',
                        lambda *a, **k: (calls.append('shutdown'), (0, True))[1])

    try:
        lc.main(['--profile', 'cap1000_atcap3c', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live', '--loop', '--minutes', '1',
                 '--interval', '0', '--no-fill-ws'])
    except SystemExit as exc:
        assert exc.code not in (None, 0), exc
    else:
        raise AssertionError('state-save failure exited successfully')
    assert len(cycles) == 1, cycles
    assert 'shutdown' in calls, calls
    ledger = live_ledger.LiveLedger(
        ledger_path, wallet=wallet, profile='cap1000_atcap3c',
        repair=False)
    assert ledger.events('state_save_failed'), [e['kind'] for e in ledger.events()]

def main():
    test_canonical_config_matches_active_tail5_arm()
    test_canonical_config_matches_active_b200_arm()
    test_canonical_config_matches_b250_arm()
    test_canonical_config_matches_b300_arm()
    test_cli_defaults_round_trip_to_same_config()
    test_build_intents_uses_shared_event_cap_across_sleeves()
    test_row_parity_audit_is_exact_on_same_rows()
    test_summary_reports_counts_not_quote_lists()
    test_context_loader_is_incremental_and_keeps_latest_book()
    test_context_loader_aligns_cold_seed_to_line_boundary()
    test_dry_run_reloads_context_each_cycle()
    test_dry_run_reloads_paper_inventory_each_cycle()
    test_dry_run_reuses_paper_mid_history()
    test_live_skips_placement_when_protective_cancel_fails()
    test_conclusion_ready_requires_symmetric_scope()
    test_live_mode_refuses_without_ready_conclusion()
    test_live_forward_gate_requires_explicit_profile_and_120h_only()
    test_120h_gate_rejects_zero_metric_pass_row()
    test_120h_gate_rejects_mixed_wait_good_and_pass_zero_rows()
    test_live_gate_ignores_caller_supplied_shadow_state()
    test_live_mode_checks_paper_config_without_shadow_state()
    test_live_mode_refuses_profile_override_before_client_creation()
    test_live_mode_refuses_corrupt_state_before_client_creation()
    test_live_mode_refuses_structurally_invalid_state_before_client_creation()
    test_live_lock_is_exclusive()
    print('combined live executor tests: OK')


if __name__ == '__main__':
    main()
