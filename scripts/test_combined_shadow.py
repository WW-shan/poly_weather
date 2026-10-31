#!/usr/bin/env python3
"""Regression tests for the combined q200-h2 plus low-band shadow engine."""
import io
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import combined_shadow as cs
import shadow


def _row(cond, leg, price, size, score=1.0):
    return dict(cond=cond, leg=leg, price=price, size=size,
                tick=0.01, score=score)


def _state(intervals, amap, slugs=None):
    return dict(cash=0.0, positions={}, fills_count=0, recent_keys=[],
                processed_prints=[], intervals=intervals, _amap=amap,
                _books_last=slugs or {}, _end={})


def _run_process(prints, st, max_exposure=7500.0, max_event=500.0,
                 max_city=None, max_residual=None):
    saved = dict(shadow.CFG)
    events = io.StringIO()
    try:
        shadow.CFG.clear()
        shadow.CFG.update(dict(min_edge=0.02, max_exposure=max_exposure,
                               max_event_exposure=max_event,
                               max_city_exposure=max_city,
                               max_residual_exposure=max_residual,
                               queue=False))
        fills = shadow.process_prints(prints, st, events, now=10)
    finally:
        shadow.CFG.clear()
        shadow.CFG.update(saved)
    return fills, events.getvalue()


def test_dump_config_writes_fingerprint_without_state(tmp_path):
    out = tmp_path / 'config.json'
    state_dir = tmp_path / 'never-created'
    cmd = [
        sys.executable, 'scripts/combined_shadow.py',
        '--state-dir', str(state_dir), '--dump-config', str(out),
        '--max-exposure', '500', '--max-event', '20',
        '--max-city', '100', '--max-residual', '100',
        '--max-quotes', '200', '--q-single-leg', '--q-no-only',
        '--q-pair-at-cap', '--q-pair-min-edge', '0',
        '--low-single-leg', '--low-no-only',
        '--low-pair-at-cap', '--low-pair-min-edge', '0',
        '--combined-min-edge', '0', '--queue-mult', '2.0',
        '--sleeve-priority', 'low-q', '--no-weather-gate',
    ]
    proc = subprocess.run(cmd, cwd=os.getcwd(), capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(out.read_text())
    assert payload['config_version'] == 2
    assert payload['combined']['max_residual_exposure'] == 100.0
    assert not state_dir.exists()


def test_same_price_rows_merge_and_keep_sleeve_sizes():
    rows = [
        ('q', [_row('c1', 'no', 0.80, 200, score=3.0)]),
        ('low', [_row('c1', 'no', 0.80, 100, score=2.0)]),
    ]
    out, used = cs.merge_rows(rows, remaining=1000.0)
    assert len(out) == 1
    assert out[0]['size'] == 300.0
    assert out[0]['sleeve_sizes'] == {'q': 200.0, 'low': 100.0}
    assert out[0]['sleeves'] == ['q', 'low']
    assert round(used, 6) == 240.0


def test_shared_budget_drops_later_sleeve_row():
    rows = [
        ('q', [_row('c1', 'no', 0.80, 200)]),
        ('low', [_row('c2', 'no', 0.80, 100)]),
    ]
    out, used = cs.merge_rows(rows, remaining=200.0)
    assert [(r['cond'], r['size']) for r in out] == [('c1', 200.0)]
    assert round(used, 6) == 160.0


def test_base_rows_precede_ladder_extras():
    rows = [
        ('q', ([_row('q1', 'no', 0.90, 10)], [_row('q1', 'no', 0.89, 10)])),
        ('low', ([_row('l1', 'no', 0.80, 10)], [_row('l1', 'no', 0.79, 10)])),
    ]
    ordered = cs.order_rows(rows)
    assert [(s, r['cond'], r['price']) for s, rs in ordered for r in rs] == [
        ('q', 'q1', 0.90), ('low', 'l1', 0.80),
        ('q', 'q1', 0.89), ('low', 'l1', 0.79)]


def test_low_priority_orders_low_base_first():
    rows = [
        ('q', ([_row('q1', 'no', 0.90, 10)], [_row('q1', 'no', 0.89, 10)])),
        ('low', ([_row('l1', 'no', 0.80, 10)], [_row('l1', 'no', 0.79, 10)])),
    ]
    ordered = cs.order_rows(rows, priority=('low', 'q'))
    assert [(s, r['cond'], r['price']) for s, rs in ordered for r in rs] == [
        ('low', 'l1', 0.80), ('q', 'q1', 0.90),
        ('low', 'l1', 0.79), ('q', 'q1', 0.89)]


def test_combined_condition_cap_keeps_top_conditions():
    rows = [
        ('q', ([_row('a', 'no', 0.90, 10, 3.0)],
               [_row('a', 'no', 0.89, 10, 3.0)])),
        ('q', ([_row('b', 'no', 0.90, 10, 2.0)], [])),
        ('low', ([_row('c', 'no', 0.80, 10, 1.0)], [])),
    ]
    limited = cs.limit_conditions(rows, max_quotes=2)
    conds = [r['cond'] for _s, (base, extra) in limited for r in base + extra]
    assert set(conds) == {'a', 'b'}


def test_quote_combined_uses_both_sleeves_and_global_cap():
    old_make = shadow.make_quotes

    def fake_make_quotes(_books, _tok, _vol, _pys, _st, _tick):
        if shadow.CFG.get('max_leg_price') == 0.20:
            return [(3.0, 'yes1', dict(price=0.15, size=5.0), None)]
        if shadow.CFG.get('max_leg_price') == 0.85:
            return [(1.0, 'low1', None,
                     dict(price=0.80, size=100.0))]
        return [(2.0, 'q1', None, dict(price=0.90, size=200.0))]

    try:
        shadow.make_quotes = fake_make_quotes
        rows, used = cs.quote_combined({}, {}, {}, {}, {}, {},
                                       remaining=1000.0, max_quotes=2)
    finally:
        shadow.make_quotes = old_make
    assert {r['cond'] for r in rows} == {'q1', 'low1'}
    assert any(r['sleeve_sizes'] == {'q': 200.0} for r in rows)
    assert any(r['sleeve_sizes'] == {'low': 100.0} for r in rows)
    assert used <= 1000.0 + 1e-9
    assert len({(r['cond'], r['leg'], r['price']) for r in rows}) == len(rows)


def test_quote_combined_restores_shared_shadow_config():
    old_cfg = dict(shadow.CFG)
    old_make = shadow.make_quotes
    try:
        shadow.make_quotes = lambda *_args, **_kwargs: []
        cs.quote_combined({}, {}, {}, {}, {}, {}, remaining=1000.0)
        assert shadow.CFG == old_cfg
    finally:
        shadow.make_quotes = old_make
        shadow.CFG.clear()
        shadow.CFG.update(old_cfg)


def test_yes_sleeve_is_opt_in():
    old_cfg = dict(cs.YES_CFG)
    old_order = cs.SLEEVE_ORDER
    old_make = shadow.make_quotes

    def fake_make_quotes(_books, _tok, _vol, _pys, _st, _tick):
        if shadow.CFG.get('max_leg_price') == 0.20:
            return [(3.0, 'yes1', dict(price=0.15, size=5.0), None)]
        if shadow.CFG.get('max_leg_price') == 0.85:
            return [(1.0, 'low1', None, dict(price=0.80, size=100.0))]
        return [(2.0, 'q1', None, dict(price=0.90, size=200.0))]

    try:
        assert not cs.YES_CFG.get('enabled')
        cs.YES_CFG['enabled'] = True
        cs.configure_priority(('q', 'low'))
        assert cs.SLEEVE_ORDER == ('q', 'low', 'yes')
        shadow.make_quotes = fake_make_quotes
        rows, used = cs.quote_combined({}, {}, {}, {}, {}, {},
                                       remaining=1000.0, max_quotes=3)
        assert {r['cond'] for r in rows} == {'q1', 'low1', 'yes1'}
        assert any(r['sleeve_sizes'] == {'yes': 5.0} for r in rows)
        assert used <= 1000.0 + 1e-9
    finally:
        shadow.make_quotes = old_make
        cs.YES_CFG.clear(); cs.YES_CFG.update(old_cfg)
        cs.SLEEVE_ORDER = old_order


def test_fill_records_sleeve_allocation():
    intervals = [dict(cond='c1', leg='no', price=0.80, size=300.0,
                      remaining=300.0, t0=0, t1=None,
                      sleeves=['q', 'low'],
                      sleeve_sizes={'q': 200.0, 'low': 100.0},
                      sleeve_remaining={'q': 200.0, 'low': 100.0})]
    st = _state(intervals, {'n1': ('c1', 'no')})
    fills, raw = _run_process(
        [dict(ts=1, side='SELL', asset='n1', price=0.80, size=300.0)], st)
    assert len(fills) == 1
    assert fills[0]['size'] == 300.0
    assert fills[0]['sleeves'] == ['q', 'low']
    assert fills[0]['sleeve_alloc'] == {'q': 200.0, 'low': 100.0}
    ev = json.loads(raw.strip())
    assert ev['sleeve_alloc'] == {'q': 200.0, 'low': 100.0}


def test_partial_fill_keeps_sleeve_proportions():
    intervals = [dict(cond='c1', leg='no', price=0.80, size=300.0,
                      remaining=300.0, t0=0, t1=None,
                      sleeves=['q', 'low'],
                      sleeve_sizes={'q': 200.0, 'low': 100.0},
                      sleeve_remaining={'q': 200.0, 'low': 100.0})]
    st = _state(intervals, {'n1': ('c1', 'no')})
    fills, _raw = _run_process(
        [dict(ts=1, side='SELL', asset='n1', price=0.80, size=150.0)], st)
    assert fills[0]['sleeve_alloc'] == {'q': 100.0, 'low': 50.0}
    assert intervals[0]['sleeve_remaining'] == {'q': 100.0, 'low': 50.0}


def test_mark_equity_marks_both_book_and_weather():
    st = dict(cash=-80.0, positions={'c1': dict(yes=0.0, no=100.0,
                                               yes_cost=0.0, no_cost=80.0)})
    books = {'c1': dict(yes_bid=0.18, yes_ask=0.22)}
    eq_mkt, eq_wx = cs.mark_equity(st, books, {'c1': 0.10})
    assert round(eq_mkt, 6) == 0.0
    assert round(eq_wx, 6) == 10.0


def test_mark_equity_metrics_exposes_last_and_cost_marks():
    st = dict(cash=-80.0,
              positions={'c1': dict(yes=0.0, no=100.0,
                                    yes_cost=0.0, no_cost=80.0)},
              _books_last={'c1': dict(yes_bid=0.18, yes_ask=0.22)})
    got = cs.mark_equity_metrics(st, {}, {'c1': 0.10})
    assert round(got['eq_mkt'], 6) == -30.0
    assert round(got['eq_last_mid'], 6) == 0.0
    assert round(got['eq_cost'], 6) == 0.0
    assert got['fresh_book_coverage'] == 0.0
    assert got['stale_cost'] == 80.0
    got = cs.mark_equity_metrics(
        st, {'c1': dict(yes_bid=0.18, yes_ask=0.22)}, {'c1': 0.10})
    assert round(got['eq_mkt'], 6) == 0.0
    assert round(got['eq_last_mid'], 6) == 0.0
    assert got['fresh_book_coverage'] == 1.0


def test_sleeve_overrides_are_opt_in():
    q0 = dict(cs.Q_CFG)
    low0 = dict(cs.LOW_CFG)
    try:
        cs.configure_sleeves()
        assert cs.Q_CFG['size'] == q0['size']
        assert cs.LOW_CFG['size'] == low0['size']
        assert cs.LOW_CFG['min_edge'] == low0['min_edge']
        cs.configure_sleeves(q_size=100, low_size=150, low_min_edge=0.03)
        assert cs.Q_CFG['max_leg_price'] == q0['max_leg_price']
        assert cs.LOW_CFG['size'] == 150
        assert cs.LOW_CFG['fav_size'] == 150
        assert cs.LOW_CFG['min_edge'] == 0.03
        assert cs.Q_CFG['size'] == 100
        assert cs.Q_CFG['fav_size'] == 100
        cs.configure_sleeves(q_max_leg=0.90)
        assert cs.Q_CFG['max_leg_price'] == 0.90
        cs.configure_sleeves(q_min_leg=0.85)
        assert cs.Q_CFG['min_leg_price'] == 0.85
        assert cs.Q_CFG['fav_size_min'] == 0.85
        cs.configure_sleeves(q_base_size=25, q_fav_size=200,
                             q_fav_size_min=0.88)
        assert cs.Q_CFG['size'] == 25
        assert cs.Q_CFG['fav_size'] == 200
        assert cs.Q_CFG['fav_size_min'] == 0.88
        assert cs.Q_CFG['tail_size'] is None
        cs.configure_sleeves(q_tail_size=5, q_tail_size_min=0.92)
        assert cs.Q_CFG['tail_size'] == 5
        assert cs.Q_CFG['tail_size_min'] == 0.92
        cs.configure_sleeves(q_premium_size=30, q_premium_size_min=0.90)
        assert cs.Q_CFG['premium_size'] == 30
        assert cs.Q_CFG['premium_size_min'] == 0.90
        cs.configure_sleeves(q_min_hours=3, q_max_hours=48)
        assert cs.Q_CFG['min_hours_to_end'] == 3
        assert cs.Q_CFG['max_hours_to_end'] == 48
        assert cs.Q_CFG.get('improve') == q0.get('improve')
        assert cs.LOW_CFG.get('improve') == low0.get('improve')
        cs.configure_sleeves(q_improve=1)
        assert cs.Q_CFG['improve'] == 1
        assert cs.LOW_CFG.get('improve') == low0.get('improve')
        cs.configure_sleeves(low_improve=1)
        assert cs.LOW_CFG['improve'] == 1
        cs.configure_sleeves(low_min_leg=0.81, low_max_leg=0.84)
        assert cs.LOW_CFG['min_leg_price'] == 0.81
        assert cs.LOW_CFG['fav_size_min'] == 0.81
        assert cs.LOW_CFG['max_leg_price'] == 0.84
    finally:
        cs.Q_CFG.clear(); cs.Q_CFG.update(q0)
        cs.LOW_CFG.clear(); cs.LOW_CFG.update(low0)


def test_configure_priority_is_opt_in_and_validated():
    old = cs.SLEEVE_ORDER
    try:
        cs.configure_priority(('low', 'q'))
        assert cs.SLEEVE_ORDER == ('low', 'q')
        try:
            cs.configure_priority(('q', 'q'))
        except ValueError:
            pass
        else:
            raise AssertionError('duplicate sleeve priority accepted')
    finally:
        cs.configure_priority(old)


def test_configure_queue_mult_applies_to_all_sleeves_and_validates():
    old = {name: dict(cfg) for name, cfg in (
        ('q', cs.Q_CFG), ('low', cs.LOW_CFG), ('yes', cs.YES_CFG),
        ('combined', cs.COMBINED_CFG))}
    try:
        cs.configure_queue_mult(2.0)
        for cfg in (cs.Q_CFG, cs.LOW_CFG, cs.YES_CFG, cs.COMBINED_CFG):
            assert cfg['queue_mult'] == 2.0
        for bad in (0, -1, float('nan'), float('inf')):
            try:
                cs.configure_queue_mult(bad)
            except ValueError:
                pass
            else:
                raise AssertionError(f'accepted invalid queue_mult {bad!r}')
    finally:
        for name, cfg in (('q', cs.Q_CFG), ('low', cs.LOW_CFG),
                          ('yes', cs.YES_CFG),
                          ('combined', cs.COMBINED_CFG)):
            cfg.clear()
            cfg.update(old[name])


def test_sleeve_overrides_can_enable_single_leg_initiation():
    q0 = dict(cs.Q_CFG)
    low0 = dict(cs.LOW_CFG)
    try:
        cs.configure_sleeves(q_single_leg=True, low_single_leg=True)
        assert cs.Q_CFG['allow_single_leg_init'] is True
        assert cs.LOW_CFG['allow_single_leg_init'] is True
        cs.Q_CFG.pop('allow_single_leg_init', None)
        cs.LOW_CFG.pop('allow_single_leg_init', None)
        cs.configure_sleeves()
        assert 'allow_single_leg_init' not in cs.Q_CFG
        assert 'allow_single_leg_init' not in cs.LOW_CFG
    finally:
        cs.Q_CFG.clear(); cs.Q_CFG.update(q0)
        cs.LOW_CFG.clear(); cs.LOW_CFG.update(low0)


def test_sleeve_overrides_can_block_fresh_yes_initiation():
    q0 = dict(cs.Q_CFG)
    low0 = dict(cs.LOW_CFG)
    try:
        cs.configure_sleeves(q_no_only=True, low_no_only=True)
        assert cs.Q_CFG['min_yes_mid'] == 1.0
        assert cs.LOW_CFG['min_yes_mid'] == 1.0
        cs.Q_CFG['min_yes_mid'] = 0.0
        cs.LOW_CFG['min_yes_mid'] = 0.0
        cs.configure_sleeves()
        assert cs.Q_CFG['min_yes_mid'] == 0.0
        assert cs.LOW_CFG['min_yes_mid'] == 0.0
    finally:
        cs.Q_CFG.clear(); cs.Q_CFG.update(q0)
        cs.LOW_CFG.clear(); cs.LOW_CFG.update(low0)


def test_no_only_still_completes_held_no_only_below_one():
    q0 = dict(cs.Q_CFG)
    try:
        cs.configure_sleeves(q_no_only=True)
        c = dict(cs.Q_CFG)
        c.update(min_edge=0.005, min_vol24=0, min_yes_mid=1.0,
                 min_leg_price=0.80, max_leg_price=0.90,
                 allow_single_leg_init=True, pair_complete_at_cap=True,
                 pair_complete_min_edge=0.0)
        fresh = dict(conditionId='c1', yes_token='y1', no_token='n1',
                     yes_bid=0.15, yes_ask=0.16,
                     no_bid=0.84, no_ask=0.85, yes_bid_sz=100,
                     no_bid_sz=100, vol24=1000, tick=0.001)
        yo, no, _ = shadow.quote_bucket(fresh, c, p_yes=0.15, p_alt=0.155)
        assert yo is None and no is not None, (yo, no)

        held = dict(fresh, yes_bid=0.17, yes_ask=0.18,
                    no_bid=0.81, no_ask=0.82)
        yo, no, _ = shadow.quote_bucket(
            held, c, inv=(0.0, 5.0, 0.0, 0.80), p_yes=0.17, p_alt=0.175)
        assert yo is not None and no is not None, (yo, no)
        assert yo['price'] + 0.80 <= 1.0 + 1e-9, yo

        too_expensive = dict(conditionId='c2', yes_token='y2', no_token='n2',
                             yes_bid=0.02, yes_ask=0.021,
                             no_bid=0.979, no_ask=0.980, yes_bid_sz=100,
                             no_bid_sz=100, vol24=1000, tick=0.001)
        yo, no, _ = shadow.quote_bucket(
            too_expensive, c, inv=(0.0, 5.0, 0.0, 0.995),
            p_yes=0.02, p_alt=0.0205)
        assert yo is None, yo
    finally:
        cs.Q_CFG.clear(); cs.Q_CFG.update(q0)


def test_configure_combined_min_edge_is_opt_in_and_validated():
    old = dict(cs.COMBINED_CFG)
    try:
        cs.configure_combined_min_edge()
        assert cs.COMBINED_CFG['min_edge'] == old['min_edge']
        cs.configure_combined_min_edge(0.0)
        assert cs.COMBINED_CFG['min_edge'] == 0.0
        for bad in (-0.001, 1.0, float('nan'), float('inf')):
            try:
                cs.configure_combined_min_edge(bad)
            except ValueError:
                pass
            else:
                raise AssertionError(f'accepted invalid combined min_edge {bad!r}')
    finally:
        cs.COMBINED_CFG.clear(); cs.COMBINED_CFG.update(old)


def test_shared_limits_apply_to_every_sleeve():
    saved = {name: dict(cfg) for name, cfg in (
        ('q', cs.Q_CFG), ('low', cs.LOW_CFG), ('yes', cs.YES_CFG),
        ('combined', cs.COMBINED_CFG))}
    try:
        assert cs.apply_shared_limits(1234, 56, 78, 90, 55) == 78
        for cfg in (cs.Q_CFG, cs.LOW_CFG, cs.YES_CFG, cs.COMBINED_CFG):
            assert cfg['max_exposure'] == 1234.0
            assert cfg['max_event_exposure'] == 56.0
            assert cfg['max_city_exposure'] == 90.0
            assert cfg['max_residual_exposure'] == 55.0
            assert cfg['max_quotes'] == 78
        try:
            cs.apply_shared_limits(1234, 56, 0)
        except ValueError as exc:
            assert 'max_quotes' in str(exc)
        else:
            raise AssertionError('zero max_quotes was accepted')
    finally:
        for name, cfg in (('q', cs.Q_CFG), ('low', cs.LOW_CFG),
                          ('yes', cs.YES_CFG),
                          ('combined', cs.COMBINED_CFG)):
            cfg.clear()
            cfg.update(saved[name])


def test_state_config_refuses_to_mix_fill_models():
    cfg = dict(queue_mult=2.0, max_exposure=7500.0, max_event=500.0,
               max_quotes=300, cycle=30, book_keep=300.0,
               sleeve_priority=['low', 'q'])

    fresh = {}
    cs.ensure_state_config(fresh, cfg, state_exists=False)
    assert fresh['config'] == cfg

    same = {'config': dict(cfg)}
    cs.ensure_state_config(same, cfg, state_exists=True)
    assert same['config'] == cfg

    changed = {'config': dict(cfg, queue_mult=1.0)}
    try:
        cs.ensure_state_config(changed, cfg, state_exists=True)
    except SystemExit:
        pass
    else:
        raise AssertionError('changed queue_mult was silently accepted')

    legacy_2x = {}
    try:
        cs.ensure_state_config(legacy_2x, cfg, state_exists=True)
    except SystemExit:
        pass
    else:
        raise AssertionError('legacy 1x state was stamped as 2x')

    legacy_1x = {}
    cfg_1x = dict(cfg, queue_mult=1.0)
    cs.ensure_state_config(legacy_1x, cfg_1x, state_exists=True)
    assert legacy_1x['config'] == cfg_1x
    print('paper state config cannot mix fill models : OK')


def test_state_config_fingerprints_research_flags():
    old_q = dict(cs.Q_CFG)
    old_low = dict(cs.LOW_CFG)
    try:
        cs.LOW_CFG['pair_complete_at_cap'] = False
        cs.LOW_CFG['pair_complete_min_edge'] = 0.03
        cs.LOW_CFG['pair_complete_min_hold_hours'] = 6.0
        cs.LOW_CFG['hedge_yes_max_no'] = 0.84
        cs.LOW_CFG['no_continuation'] = True
        cs.LOW_CFG['no_continuation_max_no'] = 0.82
        cs.LOW_CFG['no_continuation_size'] = 25.0
        cs.LOW_CFG['no_pair_completion'] = True
        snapshot = cs.state_config_snapshot(7500, 500, 300, 30, 300, 40)
        assert snapshot['config_version'] == 2
        assert snapshot['settle_fetch_cycles'] == 40
        assert snapshot['books_file'] == shadow.BOOKS_FILE
        assert snapshot['prints_files'] == list(shadow.PRINTS_FILES)
        for key in ('pair_complete_at_cap', 'pair_complete_min_edge',
                    'pair_complete_min_hold_hours', 'hedge_yes_max_no',
                    'no_continuation', 'no_continuation_max_no',
                    'no_continuation_size', 'no_pair_completion'):
            assert snapshot['low'][key] == cs.LOW_CFG[key], key
        assert snapshot['low_pair_at_cap'] is False
        assert snapshot['low_pair_min_edge'] == 0.03

        st = {'config': dict(snapshot)}
        cs.LOW_CFG['no_continuation_size'] = 50.0
        changed = cs.state_config_snapshot(7500, 500, 300, 30, 300, 40)
        try:
            cs.ensure_state_config(st, changed, state_exists=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('changed low continuation size was accepted')
    finally:
        cs.Q_CFG.clear(); cs.Q_CFG.update(old_q)
        cs.LOW_CFG.clear(); cs.LOW_CFG.update(old_low)
    print('paper state fingerprints research flags    : OK')


def test_state_config_snapshot_emits_q_size_and_empty_books_path():
    old_q = dict(cs.Q_CFG)
    old_books = shadow.BOOKS_FILE
    old_empty = shadow.EMPTY_BOOKS_FILE
    try:
        cs.Q_CFG['size'] = 5.0
        cs.Q_CFG['fav_size'] = 7.0
        shadow.BOOKS_FILE = 'data/tape/books.jsonl'
        shadow.EMPTY_BOOKS_FILE = 'data/tape/books_empty.jsonl'
        snapshot = cs.state_config_snapshot(500, 20, 200, 30, 300, 10)

        assert snapshot['q_size'] == 5.0
        assert snapshot['q_base_size'] == 5.0
        assert snapshot['q_fav_size'] == 7.0
        assert snapshot['empty_books_file'] == 'data/tape/books_empty.jsonl'
    finally:
        cs.Q_CFG.clear()
        cs.Q_CFG.update(old_q)
        shadow.BOOKS_FILE = old_books
        shadow.EMPTY_BOOKS_FILE = old_empty


def test_residual_cost_counts_only_unmatched_leg():
    positions = {
        'paired': dict(yes=5.0, no=5.0, yes_cost=2.0, no_cost=3.0),
        'long_no': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=8.0),
        'long_yes': dict(yes=20.0, no=5.0, yes_cost=6.0, no_cost=4.0),
    }
    assert abs(shadow.residual_cost(positions) - (8.0 + 4.5)) < 1e-9


def test_combined_quotes_respect_shared_residual_cap():
    rows = [
        _row('c1', 'no', 0.50, 200.0),
        _row('c2', 'no', 0.50, 150.0),
    ]
    kept, trimmed = shadow.cap_rows_by_residual(rows, {}, 100.0)
    assert [r['cond'] for r in kept] == ['c1']
    assert kept[0]['size'] == 200.0
    assert [r['reason'] for r in trimmed] == ['dropped']


def test_residual_cap_never_blocks_risk_reducing_completion():
    rows = [_row('c1', 'yes', 0.10, 50.0)]
    positions = {'c1': dict(yes=0.0, no=200.0, yes_cost=0.0, no_cost=200.0)}
    kept, trimmed = shadow.cap_rows_by_residual(rows, positions, 100.0)
    assert [r['cond'] for r in kept] == ['c1']
    assert not trimmed


def test_combined_fill_respects_shared_residual_cap():
    intervals = [
        dict(cond='c1', leg='no', price=0.80, size=100.0, remaining=100.0,
             t0=0, t1=None),
        dict(cond='c2', leg='no', price=0.80, size=100.0, remaining=100.0,
             t0=0, t1=None),
    ]
    st = _state(intervals, {'n1': ('c1', 'no'), 'n2': ('c2', 'no')})
    fills, _raw = _run_process([
        dict(ts=1, side='SELL', asset='n1', price=0.80, size=100.0),
        dict(ts=2, side='SELL', asset='n2', price=0.80, size=100.0),
    ], st, max_exposure=10000.0, max_event=10000.0, max_residual=100.0)
    assert len(fills) == 2
    assert round(sum(f['size'] for f in fills), 6) == 125.0
    assert shadow.residual_cost(st['positions']) <= 100.0 + 1e-9
    assert st['residual_peak'] <= 100.0 + 1e-9


def test_combined_quotes_respect_shared_city_cap():
    slug_hi = 'highest-temperature-in-x-on-october-13-2026-20c'
    slug_lo = 'lowest-temperature-in-x-on-october-13-2026-20c'
    rows = [
        _row('c1', 'no', 0.50, 200.0),
        _row('c2', 'no', 0.50, 150.0),
    ]
    kept, trimmed = shadow.cap_rows_by_city(
        rows, {}, {'c1': {'slug': slug_hi}, 'c2': {'slug': slug_lo}},
        100.0)
    assert [r['cond'] for r in kept] == ['c1']
    assert kept[0]['size'] == 200.0
    assert [r['reason'] for r in trimmed] == ['dropped']


def test_combined_fill_respects_shared_city_cap():
    slug_hi = 'highest-temperature-in-x-on-october-13-2026-20c'
    slug_lo = 'lowest-temperature-in-x-on-october-13-2026-20c'
    intervals = [
        dict(cond='c1', leg='no', price=0.80, size=100.0, remaining=100.0,
             t0=0, t1=None),
        dict(cond='c2', leg='no', price=0.80, size=100.0, remaining=100.0,
             t0=0, t1=None),
    ]
    st = _state(intervals, {'n1': ('c1', 'no'), 'n2': ('c2', 'no')},
                {'c1': {'slug': slug_hi}, 'c2': {'slug': slug_lo}})
    fills, _raw = _run_process([
        dict(ts=1, side='SELL', asset='n1', price=0.80, size=100.0),
        dict(ts=2, side='SELL', asset='n2', price=0.80, size=100.0),
    ], st, max_exposure=10000.0, max_event=10000.0, max_city=100.0)
    assert len(fills) == 2
    assert round(sum(f['size'] for f in fills), 6) == 125.0
    assert sum(p['yes_cost'] + p['no_cost']
               for p in st['positions'].values()) <= 100.0 + 1e-9


def test_combined_fill_respects_shared_event_cap():
    slug = 'highest-temperature-in-x-on-october-13-2026-20c'
    intervals = [
        dict(cond='c1', leg='no', price=0.80, size=200.0, remaining=200.0,
             t0=0, t1=None),
        dict(cond='c2', leg='no', price=0.80, size=200.0, remaining=200.0,
             t0=0, t1=None),
    ]
    st = _state(intervals, {'n1': ('c1', 'no'), 'n2': ('c2', 'no')},
                {'c1': {'slug': slug}, 'c2': {'slug': slug}})
    fills, _raw = _run_process([
        dict(ts=1, side='SELL', asset='n1', price=0.80, size=200.0),
        dict(ts=2, side='SELL', asset='n2', price=0.80, size=200.0),
    ], st, max_exposure=10000.0, max_event=150.0)
    assert len(fills) == 1
    assert round(fills[0]['size'] * fills[0]['price'], 6) == 150.0
    assert sum(p['yes_cost'] + p['no_cost']
               for p in st['positions'].values()) <= 150.0 + 1e-9


def test_state_config_migrates_missing_flat_atcap_mirror():
    old_q = dict(cs.Q_CFG)
    old_low = dict(cs.LOW_CFG)
    try:
        cs.LOW_CFG['pair_complete_at_cap'] = False
        cs.LOW_CFG['pair_complete_min_edge'] = 0.03
        snapshot = cs.state_config_snapshot(7500, 500, 300, 30, 300, 40)
        legacy = dict(snapshot)
        legacy.pop('low_pair_at_cap')
        legacy.pop('low_pair_min_edge')
        st = {'config': legacy}
        cs.ensure_state_config(st, snapshot, state_exists=True)
        assert st['config']['low_pair_at_cap'] is False
        assert st['config']['low_pair_min_edge'] == 0.03

        changed = dict(legacy)
        changed['low'] = dict(legacy['low'], pair_complete_at_cap=True)
        try:
            cs.ensure_state_config({'config': changed}, snapshot,
                                   state_exists=True)
        except SystemExit:
            pass
        else:
            raise AssertionError('nested at-cap change was silently accepted')
    finally:
        cs.Q_CFG.clear(); cs.Q_CFG.update(old_q)
        cs.LOW_CFG.clear(); cs.LOW_CFG.update(old_low)
    print('paper state migrates legacy flat at-cap mirror : OK')


def test_event_cap_is_reserved_before_rows_rest():
    slug = 'highest-temperature-in-x-on-october-13-2026-20c'
    rows = [
        _row('c1', 'no', 0.50, 300.0),
        _row('c2', 'no', 0.50, 300.0),
    ]
    rows[0]['sleeve_sizes'] = {'q': 200.0, 'low': 100.0}
    kept, trimmed = shadow.cap_rows_by_event(
        rows, {'p': dict(yes_cost=400.0, no_cost=0.0)},
        {'c1': {'slug': slug}, 'c2': {'slug': slug}},
        500.0, books_last={'p': {'slug': slug}})
    assert [r['cond'] for r in kept] == ['c1']
    assert kept[0]['size'] == 200.0
    assert abs(sum(kept[0]['sleeve_sizes'].values()) - 200.0) < 1e-9
    assert [r['reason'] for r in trimmed] == ['resized', 'dropped']


def test_combined_fill_respects_shared_exposure_cap():
    intervals = [
        dict(cond='c1', leg='no', price=0.80, size=100.0, remaining=100.0,
             t0=0, t1=None),
        dict(cond='c2', leg='no', price=0.80, size=100.0, remaining=100.0,
             t0=0, t1=None),
    ]
    st = _state(intervals, {'n1': ('c1', 'no'), 'n2': ('c2', 'no')})
    fills, _raw = _run_process([
        dict(ts=1, side='SELL', asset='n1', price=0.80, size=100.0),
        dict(ts=2, side='SELL', asset='n2', price=0.80, size=100.0),
    ], st, max_exposure=100.0, max_event=10000.0)
    assert len(fills) == 2
    assert round(sum(f['size'] for f in fills), 6) == 125.0
    assert sum(p['yes_cost'] + p['no_cost']
               for p in st['positions'].values()) <= 100.0 + 1e-9


def main():
    test_same_price_rows_merge_and_keep_sleeve_sizes()
    test_shared_budget_drops_later_sleeve_row()
    test_base_rows_precede_ladder_extras()
    test_low_priority_orders_low_base_first()
    test_combined_condition_cap_keeps_top_conditions()
    test_quote_combined_uses_both_sleeves_and_global_cap()
    test_yes_sleeve_is_opt_in()
    test_fill_records_sleeve_allocation()
    test_partial_fill_keeps_sleeve_proportions()
    test_mark_equity_marks_both_book_and_weather()
    test_sleeve_overrides_are_opt_in()
    test_configure_priority_is_opt_in_and_validated()
    test_configure_queue_mult_applies_to_all_sleeves_and_validates()
    test_shared_limits_apply_to_every_sleeve()
    test_state_config_refuses_to_mix_fill_models()
    test_state_config_fingerprints_research_flags()
    test_state_config_migrates_missing_flat_atcap_mirror()
    test_combined_fill_respects_shared_event_cap()
    test_event_cap_is_reserved_before_rows_rest()
    test_combined_fill_respects_shared_exposure_cap()
    print('combined shadow tests: OK')


if __name__ == '__main__':
    main()
