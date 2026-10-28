#!/usr/bin/env python3
"""Regression tests for the combined live executor (no network, no auth)."""
import json
import os
import sys
import tempfile
import time
import types
from functools import wraps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import combined_live_preview as p
import combined_shadow as cs
import live
import live_combined as lc
import live_ledger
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
    old_uni = shadow.load_universe
    old_pyes = shadow.load_pyes
    old_gate = shadow.GATE
    old_highest = live.HIGHEST_ONLY
    tmp = tempfile.TemporaryDirectory()
    path = os.path.join(tmp.name, 'books.jsonl')
    try:
        now = int(time.time())
        with open(path, 'w') as fh:
            fh.write(json.dumps(dict(cond='c1', ts=now, slug=SLUG,
                                     yes_bid=0.4, yes_ask=0.42,
                                     no_bid=0.58, no_ask=0.60,
                                     yes_bid_sz=1, no_bid_sz=1)) + '\n')
        shadow.BOOKS_FILE = path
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
        first_off = st['book_off']

        with open(path, 'a') as fh:
            fh.write(json.dumps(dict(cond='c1', ts=now + 1, slug=SLUG,
                                     yes_bid=0.5, yes_ask=0.52,
                                     no_bid=0.48, no_ask=0.50,
                                     yes_bid_sz=1, no_bid_sz=1)) + '\n')
        books, tok, _vol, _tick, _pys = loader.load(st)
        assert books['c1']['yes_bid'] == 0.5
        assert st['book_off'] > first_off
        assert tok['c1'] == ('y1', 'n1')
    finally:
        shadow.BOOKS_FILE = old_books
        shadow.load_universe = old_uni
        shadow.load_pyes = old_pyes
        shadow.GATE = old_gate
        live.HIGHEST_ONLY = old_highest
        tmp.cleanup()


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


def test_live_cycle_uses_paper_sticky_partial_fill_semantics():
    cfg = p.configure_tail5()

    class Loader:
        def load(self, _st):
            return {}, {'_end': {}}, {}, {}, {}

    seen = {}
    saved = (live.detect_new_fills, live.fetch_positions,
             live.inventory_from_positions, live.reconcile, p.build_intents)
    try:
        live.detect_new_fills = lambda *a, **k: []
        live.fetch_positions = lambda *a, **k: []
        live.inventory_from_positions = lambda *a, **k: {}
        p.build_intents = lambda *a, **k: _empty_out()

        def fake_reconcile(client, intents, live_mode, managed=None,
                           preserve_partial=False, quote_meta=None):
            seen.update(preserve_partial=preserve_partial,
                        quote_meta=quote_meta)
            return 0

        live.reconcile = fake_reconcile
        st = {}
        lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                     do_merge=False, do_redeem=False)
    finally:
        (live.detect_new_fills, live.fetch_positions,
         live.inventory_from_positions, live.reconcile, p.build_intents) = saved
    assert seen['preserve_partial'] is True, seen
    assert seen['quote_meta'] is st['quote_meta'], seen


def test_live_mode_refuses_without_ready_conclusion():
    old = lc.conclusion_ready
    old_forward = lc.live_forward_gate_status
    try:
        lc.live_forward_gate_status = lambda *a, **k: (True, '')
        lc.conclusion_ready = lambda *a, **k: (False, 'test gate')
        try:
            lc.main(['--profile', 'b', '--live', '--confirm-live'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live mode accepted a non-ready conclusion')
    finally:
        lc.conclusion_ready = old
        lc.live_forward_gate_status = old_forward


def test_conclusion_ready_requires_symmetric_scope():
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
        assert lc.conclusion_ready(path) == (True, '')
    print('conclusion readiness is scoped to symmetric deployment : OK')


def test_live_forward_gate_requires_explicit_profile_and_120h_only():
    arm = 'shadow_combined_q200_tail5_low_m3_s150_lowfirst_8095'
    with tempfile.TemporaryDirectory() as td:
        start_file = os.path.join(td, 'start.json')
        gate_dir = os.path.join(td, 'gate')
        os.makedirs(gate_dir)
        with open(start_file, 'w') as fh:
            json.dump({'arms': {arm: {
                'first_nonzero_quotes_utc': '2026-10-25T10:27:03Z',
                'state_dir': f'data/{arm}'}}}, fh)

        ready, reason = lc.live_forward_gate_status(
            'b', True, start_file=start_file, gate_dir=gate_dir)
        assert not ready and '120h' in reason

        with open(os.path.join(gate_dir, f'{arm}_120h.done'), 'w') as fh:
            fh.write('PASS\nresult.txt\n2026-10-25T10:27:03Z\n')
        ready, reason = lc.live_forward_gate_status(
            'b', True, start_file=start_file, gate_dir=gate_dir)
        assert ready, reason

        with open(os.path.join(gate_dir, f'{arm}_30d.done'), 'w') as fh:
            fh.write('PASS\nresult.txt\n2026-10-25T10:27:03Z\n')
        ready, reason = lc.live_forward_gate_status(
            'b', True, start_file=start_file, gate_dir=gate_dir)
        assert ready, reason

        with open(os.path.join(gate_dir, f'{arm}_30d.fail'), 'w') as fh:
            fh.write('FAIL:unit\nresult.txt\n')
        ready, reason = lc.live_forward_gate_status(
            'b', True, start_file=start_file, gate_dir=gate_dir)
        assert ready, reason

        ready, reason = lc.live_forward_gate_status(
            'b', False, start_file=start_file, gate_dir=gate_dir)
        assert not ready and 'explicit' in reason.lower()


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
        assert ok, reason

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

        v2_bad = json.loads(json.dumps(v2))
        v2_bad['config_version'] = 'bad'
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'config_version' in reason, reason

        v2_bad = json.loads(json.dumps(v2))
        v2_bad['cycle'] = 90
        with open(state, 'w') as fh:
            json.dump({'config': v2_bad}, fh)
        ok, reason = lc.paper_config_status('b', td)
        assert not ok and 'cycle' in reason, reason

        with open(state, 'w') as fh:
            json.dump({'config': tail_cfg}, fh)
        ok, reason = lc.paper_config_status('tail5', td)
        assert ok and 'no queue_mult pin' in reason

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
            json.dump({'config': cfg}, fh)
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
            lc.main(['--profile', 'b', '--check-live-gates',
                     '--shadow-state', '/tmp/not-canonical'])
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError('live gate accepted a caller-supplied paper state')
    finally:
        (lc.live_profile_config_status, lc.live_forward_gate_status,
         lc.paper_config_status, lc.conclusion_ready) = saved
    assert seen == [('b', None)], seen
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
            lc.main(['--profile', 'b', '--live', '--confirm-live'])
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
            lc.main(['--profile', 'b', '--low-size', '300',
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

        saved = (lc.live_forward_gate_status, lc.conclusion_ready,
                 live.require_live_unlocked, live.build_client)
        clients = []
        try:
            lc.live_forward_gate_status = lambda *a, **k: (True, '')
            lc.conclusion_ready = lambda *a, **k: (True, '')
            live.require_live_unlocked = lambda: None
            live.build_client = lambda *a, **k: clients.append(1)
            try:
                lc.main(['--profile', 'b', '--state-path', state_path,
                         '--live', '--confirm-live'])
            except SystemExit as exc:
                assert exc.code == 2
            else:
                raise AssertionError('live mode accepted a corrupt state file')
        finally:
            (lc.live_forward_gate_status, lc.conclusion_ready,
             live.require_live_unlocked, live.build_client) = saved

        assert clients == []
        assert os.path.exists(state_path)


@_isolated_runtime_config
def test_live_mode_refuses_structurally_invalid_state_before_client_creation():
    with tempfile.TemporaryDirectory() as td:
        state_path = os.path.join(td, 'live-state.json')
        with open(state_path, 'w') as fh:
            json.dump(dict(last_trade_ts=0, tok_pairs=['not-a-map']), fh)

        saved = (lc.live_forward_gate_status, lc.conclusion_ready,
                 live.require_live_unlocked, live.build_client)
        clients = []
        try:
            lc.live_forward_gate_status = lambda *a, **k: (True, '')
            lc.conclusion_ready = lambda *a, **k: (True, '')
            live.require_live_unlocked = lambda: None
            live.build_client = lambda *a, **k: clients.append(1)
            try:
                lc.main(['--profile', 'b', '--state-path', state_path,
                         '--live', '--confirm-live'])
            except SystemExit as exc:
                assert exc.code == 2
            else:
                raise AssertionError('live mode accepted invalid state structure')
        finally:
            (lc.live_forward_gate_status, lc.conclusion_ready,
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
        if ledger is not None:
            ledger.record_position_snapshot([], cycle=cycle, phase=phase)
        return dict(positions=[], open_orders=[], balance=1_000_000,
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
    lc.run_cycle(None, True, st, loader=Loader(), cfg=cfg,
                 do_merge=False, do_redeem=False, ledger=ledger)

    assert calls == ['protect', 'place'], calls
    kinds = [e['kind'] for e in ledger.events()]
    assert kinds.count('fill_confirmed') == 1, kinds
    assert 'protective_cancel' in kinds and 'position_snapshot' in kinds
    assert st['last_trade_ts'] == 100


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
            return {}, {'_end': {}}, {}, {}, {}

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
    monkeypatch.setattr(p, 'build_intents', lambda *a, **k: _empty_out())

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
    skipped = ledger.events('placement_skipped')
    assert skipped and skipped[-1]['data']['reason'] == 'order heartbeat is stale'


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

        def list_open_orders(self):
            return [dict(id='our1', asset_id='OURS', condition_id='0xc'),
                    dict(id='manual1', asset_id='MANUAL', condition_id='0xd')]

        def cancel_orders(self, order_ids):
            self.cancelled.extend(order_ids)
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
def test_live_startup_refuses_unmanaged_wallet_assets_before_recovery(
        monkeypatch, tmp_path):
    state_path = tmp_path / 'live-state.json'
    ledger_path = tmp_path / 'live-ledger.jsonl'
    calls = []

    class Client:
        pass

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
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

    try:
        lc.main(['--profile', 'b', '--state-path', str(state_path),
                 '--ledger-path', str(ledger_path), '--no-prewarm',
                 '--live', '--confirm-live'])
    except SystemExit as exc:
        assert exc.code == 2
    else:
        raise AssertionError('live startup accepted an unmanaged wallet position')
    assert calls == [], calls
    assert ledger_path.exists()
    assert any(event['kind'] == 'startup_scope_refused'
               for event in live_ledger.LiveLedger(
                   str(ledger_path), wallet='0xwallet', profile='b',
                   repair=False).events())


@_isolated_runtime_config
def test_live_single_cycle_starts_heartbeat_and_always_shuts_down(
        monkeypatch, tmp_path):
    state_path = tmp_path / 'live-state.json'
    ledger_path = tmp_path / 'live-ledger.jsonl'
    calls = []

    class Client:
        pass

    class Heartbeat:
        def check(self):
            return True

    monkeypatch.setattr(lc, 'live_profile_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'paper_config_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'live_forward_gate_status',
                        lambda *a, **k: (True, ''))
    monkeypatch.setattr(lc, 'conclusion_ready', lambda *a, **k: (True, ''))
    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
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
        lambda ledger, st: (calls.append('heartbeat'), Heartbeat())[1])
    monkeypatch.setattr(
        lc, '_shutdown_managed_orders',
        lambda *a, **k: (calls.append('shutdown'), (0, True))[1])
    monkeypatch.setattr(lc, 'run_cycle', lambda *a, **k: _empty_out())

    lc.main(['--profile', 'b', '--state-path', str(state_path),
             '--ledger-path', str(ledger_path), '--no-prewarm',
             '--live', '--confirm-live'])
    assert calls == ['heartbeat', 'shutdown'], calls


@_isolated_runtime_config
def test_live_flatten_starts_heartbeat_and_always_shuts_down(
        monkeypatch, tmp_path):
    calls = []

    class Client:
        pass

    class Heartbeat:
        pass

    monkeypatch.setattr(live, 'require_live_unlocked', lambda: None)
    monkeypatch.setattr(live, 'build_client', lambda *a, **k: Client())
    monkeypatch.setattr(live, '_funder', lambda _c: '0xwallet')
    monkeypatch.setattr(lc, '_start_order_heartbeat',
                        lambda ledger, st: (calls.append('heartbeat'), Heartbeat())[1])
    monkeypatch.setattr(lc, '_shutdown_managed_orders',
                        lambda *a, **k: (calls.append('shutdown'), (0, True))[1])
    monkeypatch.setattr(live, 'flatten_positions',
                        lambda *a, **k: (calls.append('flatten'),
                                         dict(ok=True, errors=[]))[1])
    args = types.SimpleNamespace(
        live=True, confirm_live=True, flatten=True, flatten_all=True,
        flatten_condition=[], flatten_min_price=None, flatten_slippage=0.02,
        flatten_order_type='FAK', flatten_wait_seconds=60.0,
        state_path=str(tmp_path / 'state.json'),
        ledger_path=str(tmp_path / 'ledger.jsonl'),
        profile='cap1000_atcap3c')
    assert lc.cmd_flatten_live(args) == 0
    assert calls == ['heartbeat', 'flatten', 'shutdown'], calls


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
    test_live_gate_ignores_caller_supplied_shadow_state()
    test_live_mode_checks_paper_config_without_shadow_state()
    test_live_mode_refuses_profile_override_before_client_creation()
    test_live_mode_refuses_corrupt_state_before_client_creation()
    test_live_mode_refuses_structurally_invalid_state_before_client_creation()
    test_live_lock_is_exclusive()
    print('combined live executor tests: OK')


if __name__ == '__main__':
    main()
