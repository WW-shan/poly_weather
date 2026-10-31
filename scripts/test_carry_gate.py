import os
import sys
import datetime as dt
import json

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carry_gate as cg
import equity_curve


def ep(s):
    return int(dt.datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(
        tzinfo=dt.timezone.utc).timestamp())


def test_settle_coverage_counts_due_open_but_not_future():
    positions = {
        'due': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=50.0,
                    end='2026-10-20T12:00:00Z'),
        'future': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=999.0,
                       end='2026-10-30T12:00:00Z'),
    }
    events = [dict(ev='settle', payout=90.0, pnl=-10.0)]
    out = cg.settle_coverage(positions, events, now=ep('2026-10-23T12:00:00Z'))
    assert out['settled_cost'] == 100.0, out
    assert out['due_open_cost'] == 50.0, out
    assert abs(out['coverage'] - 2 / 3) < 1e-9, out


def test_equity_curve_parses_cycle_lines_and_maxdd():
    lines = [
        '[04:00:00] cycle 1: quotes 4 cash 0 eq_mkt -10.00 eq_wx -9.0\n',
        '[04:00:30] cycle 2: quotes 4 cash 0 eq_mkt 5.00 eq_wx -1.0\n',
        '[04:01:00] cycle 3: quotes 4 cash 0 eq_mkt -20.00 eq_wx -2.0\n',
    ]
    curve = cg.equity_curve_from_log(lines)
    assert curve == [-10.0, 5.0, -20.0], curve
    assert cg.max_drawdown_curve(curve) == 25.0


def test_drawdown_curve_counts_a_first_period_loss_from_zero():
    assert cg.max_drawdown_curve([-10.0, -20.0]) == 20.0


def test_cash_curves_ignore_marks_and_net_same_timestamp_events():
    events = [
        dict(ev='merge', ts=10.0, gain=10.0),
        dict(ev='settle', ts=20.0, pnl=-15.0),
        dict(ev='settle', ts=20.0, pnl=-5.0),
        dict(ev='flatten', ts=30.0, pnl=2.0),
    ]
    realized = cg.cash_drawdown_stats(events)
    settlement = cg.cash_drawdown_stats(events, settlement_only=True)
    assert realized['maxdd'] == 20.0
    assert realized['min'] == -10.0
    assert realized['loss_from_start'] == 10.0
    assert realized['events'] == 4
    assert settlement['maxdd'] == 20.0
    assert settlement['min'] == -20.0
    assert settlement['events'] == 2


def test_risk_metric_curves_parse_last_mid_cost_and_coverage():
    lines = [
        'cycle 1: eq_mkt -10.00 eq_last_mid -2.00 eq_cost 0.00 book_cov 0.50\n',
        'cycle 2: eq_mkt 5.00 eq_last_mid 1.00 eq_cost 1.00 book_cov 1.00\n',
    ]
    assert cg.equity_curve_from_log(lines) == [-10.0, 5.0]
    assert cg.equity_last_mid_curve_from_log(lines) == [-2.0, 1.0]
    assert cg.equity_cost_curve_from_log(lines) == [0.0, 1.0]
    assert cg.book_coverage_curve_from_log(lines) == [0.5, 1.0]


def test_audit_auto_prefers_last_mid_curve(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_x'
    state_dir.mkdir()
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=now, cash=0.0, realized=0.0, eq_mkt=0.0, positions={})))
    (state_dir / 'events.jsonl').write_text('')
    (tmp_path / 'logs_shadow_x.txt').write_text(
        'cycle 1: eq_mkt -10.00 eq_last_mid -2.00 eq_cost 0.00 book_cov 0.50\n'
        'cycle 2: eq_mkt 5.00 eq_last_mid 1.00 eq_cost 1.00 book_cov 1.00\n'
        'cycle 3: eq_mkt -20.00 eq_last_mid -3.00 eq_cost 0.00 book_cov 0.25\n')
    got = cg.audit(str(state_dir), now=now)
    assert got['maxdd_basis'] == 'realized_cash', got
    assert got['maxdd'] == 0.0, got
    assert got['maxdd_mark_basis'] == 'last_mid', got
    assert got['maxdd_mark'] == 4.0, got
    assert got['maxdd_flat'] == 25.0, got
    assert got['book_cov_min'] == 0.25, got


def test_audit_reconstructs_mid_when_logs_lack_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_y'
    state_dir.mkdir()
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=now, cash=0.0, realized=0.0, eq_mkt=0.0, positions={})))
    (state_dir / 'events.jsonl').write_text('')
    (tmp_path / 'logs_shadow_y.txt').write_text(
        'cycle 1: eq_mkt -10.00\ncycle 2: eq_mkt 5.00\ncycle 3: eq_mkt -20.00\n')
    monkeypatch.setattr(equity_curve, 'summary', lambda *a, **k: dict(
        dd_max=12.0, last=dict(stale_frac=0.25, equity_mid=7.0)))
    got = cg.audit(str(state_dir), now=now, reconstruct_mid=True)
    assert got['maxdd_basis'] == 'realized_cash', got
    assert got['maxdd'] == 0.0, got
    assert got['maxdd_mark_basis'] == 'last_mid_reconstructed', got
    assert got['maxdd_mark'] == 12.0, got
    assert got['maxdd_flat'] == 25.0, got
    assert got['book_cov_min'] == 0.75, got
    assert got['equity'] == 7.0 and got['equity_flat'] == 0.0, got


def test_audit_formal_drawdown_uses_cash_not_open_marks(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_z'
    state_dir.mkdir()
    now = dt.datetime.now(dt.timezone.utc).timestamp()
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=now - 121 * 3600, cash=0.0, realized=10.0, eq_mkt=-900.0,
        positions={})))
    (state_dir / 'events.jsonl').write_text('\n'.join([
        json.dumps(dict(ev='merge', ts=now - 100, gain=10.0)),
        json.dumps(dict(ev='settle', ts=now - 50, pnl=-20.0)),
    ]) + '\n')
    (tmp_path / 'logs_shadow_z.txt').write_text(
        'max_exposure = $8000.0\n'
        'cycle 1: eq_mkt -900.00 eq_last_mid -900.00 book_cov 1.00\n')

    got = cg.audit(str(state_dir), now=now)
    assert got['maxdd'] == 20.0, got
    assert got['maxdd_basis'] == 'realized_cash', got
    assert got['maxdd_mark'] == 900.0, got
    assert got['maxdd_settlement'] == 20.0, got
    assert got['realized_cash_events'] == 2, got
    assert got['settlement_cash_events'] == 1, got


def test_audit_marks_stale_state_without_heartbeat(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_stale'
    state_dir.mkdir()
    now = 2_000_000_000.0
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=now - 121 * 3600, last_cycle_ts=now - 3600,
        realized=100.0, eq_mkt=120.0, positions={})))
    (state_dir / 'events.jsonl').write_text('')

    got = cg.audit(str(state_dir), now=now)

    assert got['fresh'] is False, got
    good = dict(got, fills=300, buy=5000.0, buy_sh=1250.0,
                unit_c=4.0, realized=100.0, equity=120.0, maxdd=0.0,
                cap=8000.0, coverage=1.0)
    assert cg.carry_verdict(good).startswith('WAIT (stale'), good


def test_audit_uses_fresh_heartbeat_when_state_has_no_cycle_time(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_legacy'
    state_dir.mkdir()
    now = 2_000_000_000.0
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=now - 121 * 3600, realized=100.0, eq_mkt=120.0,
        positions={})))
    (state_dir / 'events.jsonl').write_text('')
    heartbeat = state_dir / 'heartbeat.txt'
    heartbeat.write_text('cycle 1: heartbeat\n')
    os.utime(heartbeat, (now - 30.0, now - 30.0))

    got = cg.audit(str(state_dir), now=now)

    assert got['fresh'] is True, got
    assert got['fresh_source'] == 'heartbeat', got


def test_audit_uses_fresh_state_cycle_time_without_heartbeat(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_state_fresh'
    state_dir.mkdir()
    now = 2_000_000_000.0
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=now - 121 * 3600, last_cycle_ts=now - 30,
        realized=100.0, eq_mkt=120.0, positions={})))
    (state_dir / 'events.jsonl').write_text('')

    got = cg.audit(str(state_dir), now=now)

    assert got['fresh'] is True, got
    assert got['fresh_source'] == 'state', got


def test_inventory_curve_and_configured_cap_parse_log():
    lines = [
        'max_exposure = $6500.0\n',
        '[04:00:00] cycle 1: inv_sz 120.5 eq_mkt -10.0\n',
        '[04:00:30] cycle 2: inv_sz 3500.0 eq_mkt 5.0\n',
        '[04:01:00] cycle 3: inv_sz 6400.0 eq_mkt -20.0\n',
    ]
    assert cg.inventory_curve_from_log(lines) == [120.5, 3500.0, 6400.0]
    assert cg.configured_cap_from_log(lines) == 6500.0


def test_settle_coverage_treats_missing_end_as_due():
    positions = {'unknown': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=30.0)}
    events = [dict(ev='settle', payout=90.0, pnl=-10.0)]
    out = cg.settle_coverage(positions, events, now=ep('2026-10-23T12:00:00Z'))
    assert out['due_open_cost'] == 30.0, out
    assert abs(out['coverage'] - 100.0 / 130.0) < 1e-9, out


def test_settle_coverage_excludes_not_yet_mature_positions():
    """Normal UMA/CLOB delay must not be counted as a stuck settlement."""
    positions = {
        'mature': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=50.0,
                       end='2026-10-19T12:00:00Z'),
        'recent': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=999.0,
                       end='2026-10-22T12:00:00Z'),
    }
    events = [dict(ev='settle', payout=90.0, pnl=-10.0)]
    out = cg.settle_coverage(
        positions, events, now=ep('2026-10-23T12:00:00Z'),
        settle_lag_hours=72)
    assert out['settled_cost'] == 100.0, out
    assert out['due_open_cost'] == 50.0, out
    assert out['future_open_cost'] == 999.0, out
    assert abs(out['coverage'] - 100.0 / 150.0) < 1e-9, out
    with pytest.raises(ValueError):
        cg.settle_coverage(positions, events,
                           now=ep('2026-10-23T12:00:00Z'),
                           settle_lag_hours=-1)


def test_carry_verdict_requires_equity_and_settlement_coverage():
    good = dict(age=121.0, realized=100.0, equity=120.0, maxdd=100.0,
                cap=8000.0, coverage=0.96, unit_c=4.0, fills=300, buy=5000.0)
    assert cg.carry_verdict(good) == 'PASS', cg.carry_verdict(good)
    bad_eq = dict(good, equity=-10.0)
    assert 'eq' in cg.carry_verdict(bad_eq), cg.carry_verdict(bad_eq)
    bad_cov = dict(good, coverage=0.80)
    assert 'cov' in cg.carry_verdict(bad_cov), cg.carry_verdict(bad_cov)
    bad_unit = dict(good, unit_c=2.0)
    assert 'unit' in cg.carry_verdict(bad_unit, min_unit_c=3.22)
    assert cg.carry_verdict(dict(good, age=24.0)).startswith('WAIT')
    assert 'fills' in cg.carry_verdict(dict(good, fills=50), min_fills=200)
    assert 'buy' in cg.carry_verdict(dict(good, buy=1000.0), min_buy=2000.0)


def test_events_until_is_half_open_and_rejects_bad_timestamps():
    events = [dict(ev='fill', ts=10), dict(ev='fill', ts=20),
              dict(ev='fill', ts=30)]
    cut = cg.events_until(events, 20)
    assert [e['ts'] for e in cut] == [10]
    try:
        cg.events_until([dict(ev='fill', ts='bad')], 20)
    except ValueError:
        pass
    else:
        raise AssertionError('bad event timestamp was silently accepted')


def test_survival_gate_requires_explicit_unit_threshold():
    assert cg.resolve_min_unit_c(None) == 0.0
    assert cg.resolve_min_unit_c(3.83, min_fills=200, min_buy=2000.0) == 3.83
    try:
        cg.resolve_min_unit_c(None, min_fills=200, min_buy=2000.0)
    except ValueError as exc:
        assert '--min-unit-c is required' in str(exc), exc
    else:
        raise AssertionError('missing --min-unit-c must fail closed')
    print('survival gate requires explicit min-unit-c     : OK')


def test_daily_cohort_and_event_attribution():
    """A settlement cluster must not count as several independent good days."""
    a = '0x' + 'a' * 64
    b = '0x' + 'b' * 64
    st = dict(
        _books_last={
            a: dict(slug='highest-temperature-in-london-on-october-23-2026-14c'),
            b: dict(slug='highest-temperature-in-paris-on-october-24-2026-16c'),
        },
        positions={
            a: dict(end='2026-10-23T12:00:00Z',
                    slug='highest-temperature-in-london-on-october-23-2026-14c'),
            b: dict(end='2026-10-24T12:00:00Z',
                    slug='highest-temperature-in-paris-on-october-24-2026-16c'),
        },
    )
    events = [
        dict(ev='fill', ts=ep('2026-10-22T10:00:00Z'), print_ts=ep('2026-10-22T10:00:00Z'),
             cond=a, size=100.0, price=0.85),
        dict(ev='fill', ts=ep('2026-10-22T11:00:00Z'), print_ts=ep('2026-10-22T11:00:00Z'),
             cond=b, size=50.0, price=0.90),
        dict(ev='merge', ts=ep('2026-10-23T13:00:00Z'), cond=a, gain=3.0),
        dict(ev='settle', ts=ep('2026-10-24T14:00:00Z'), cond=b, pnl=5.0),
    ]
    s = cg.daily_and_cohort_stats(events, st)
    assert s['active_days'] == 3, s    # fills, merge, and settle booking days
    assert s['realized_days'] == 2, s
    assert s['pos_days'] == 2, s       # merge and settle days are both positive
    assert s['cohorts'] == 2 and s['realized_cohorts'] == 2, s
    assert s['pos_cohorts'] == 2, s
    assert s['events'] == 2 and s['realized_events'] == 2, s
    assert s['pos_events'] == 2, s
    assert abs(s['top_event_profit_share'] - 5.0 / 8.0) < 1e-9, s
    assert abs(s['worst_cohort'] - 3.0) < 1e-9, s
    assert abs(s['best_cohort'] - 5.0) < 1e-9, s


def test_top_event_share_uses_net_realized_denominator():
    a = '0x' + 'a' * 64
    b = '0x' + 'b' * 64
    c = '0x' + 'c' * 64
    slugs = {
        a: 'highest-temperature-in-london-on-october-23-2026-14c',
        b: 'highest-temperature-in-paris-on-october-24-2026-16c',
        c: 'highest-temperature-in-berlin-on-october-24-2026-16c',
    }
    st = dict(_books_last={k: dict(slug=v) for k, v in slugs.items()},
              positions={k: dict(slug=v) for k, v in slugs.items()})
    events = [
        dict(ev='settle', ts=ep('2026-10-24T14:00:00Z'), cond=a, pnl=5.0),
        dict(ev='settle', ts=ep('2026-10-24T14:01:00Z'), cond=b, pnl=3.0),
        dict(ev='settle', ts=ep('2026-10-24T14:02:00Z'), cond=c, pnl=-2.0),
    ]
    s = cg.daily_and_cohort_stats(events, st)
    # Net profit is 6; the best event contributes 5/6, not 5/8 of positive
    # events only.
    assert abs(s['top_event_profit_share'] - 5.0 / 6.0) < 1e-9, s


def test_daily_and_cohort_stats_include_flatten_cash():
    now = ep('2026-10-23T12:00:00Z')
    cond = '0x' + 'a' * 64
    st = dict(positions={cond: dict(
        end='2026-10-23T12:00:00Z', slug='x-on-october-23-2026-14c')})
    events = [
        dict(ev='fill', ts=now - 100, print_ts=now - 100, cond=cond,
             size=10.0, price=0.4),
        dict(ev='flatten', ts=now - 50, cond=cond, pnl=-1.0),
    ]
    s = cg.daily_and_cohort_stats(events, st)
    assert s['realized_days'] == 1, s
    assert s['worst_day'] == -1.0, s
    assert s['realized_cohorts'] == 1, s


def test_settle_coverage_dedupes_and_excludes_future_events():
    positions = {
        'due': dict(yes=0.0, no=10.0, yes_cost=0.0, no_cost=100.0,
                    end='2026-10-20T12:00:00Z'),
    }
    now = ep('2026-10-23T12:00:00Z')
    events = [
        dict(ev='settle', ts=now - 100, cond='settled', yes=0.0, no=10.0,
             payout=90.0, pnl=-10.0),
        dict(ev='settle', ts=now - 100, cond='settled', yes=0.0, no=10.0,
             payout=90.0, pnl=-10.0),
        dict(ev='settle', ts=now + 100, cond='due', yes=0.0, no=10.0,
             payout=90.0, pnl=-10.0),
    ]
    out = cg.settle_coverage(positions, events, now=now)
    assert out['settled_cost'] == 100.0, out
    assert out['due_open_cost'] == 100.0, out
    assert abs(out['coverage'] - 0.5) < 1e-9, out


def test_since_audit_accounts_for_inventory_carried_into_window(
        tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    state_dir = tmp_path / 'shadow_since'
    state_dir.mkdir()
    since = 1000.0
    now = 2000.0
    cond = '0x' + 'a' * 64
    (state_dir / 'state.json').write_text(json.dumps(dict(
        started=500.0, last_cycle_ts=now, realized=99.0, eq_mkt=1.0,
        positions={})))
    (state_dir / 'events.jsonl').write_text('\n'.join([
        json.dumps(dict(ev='fill', ts=900, print_ts=900, cond=cond,
                        leg='yes', price=0.4, size=10.0)),
        json.dumps(dict(ev='fill', ts=1100, print_ts=1100, cond=cond,
                        leg='no', price=0.5, size=10.0)),
        json.dumps(dict(ev='merge', ts=1200, cond=cond, gain=1.0)),
    ]) + '\n')

    got = cg.audit(str(state_dir), now=now, since=since)

    assert got['opening_shares'] == 10.0, got
    assert got['buy_sh'] == 10.0, got
    assert abs(got['unit_c'] - 5.0) < 1e-9, got


def test_events_since_uses_fill_print_time():
    t0 = ep('2026-10-23T12:00:00Z')
    ev = [
        dict(ev='fill', ts=t0 + 100, print_ts=t0 - 100, cond='a'),
        dict(ev='fill', ts=t0 + 200, print_ts=t0 + 200, cond='b'),
        dict(ev='merge', ts=t0 + 300, cond='a', gain=1.0),
        dict(ev='settle', ts=t0 - 50, cond='b', pnl=2.0),
    ]
    out = cg.events_since(ev, t0)
    assert [e['ev'] for e in out] == ['fill', 'merge'], out
    assert out[0]['cond'] == 'b', out
    print('carry_gate --since filters on print time       : OK')


def test_inventory_at_can_use_booking_time_for_canonical_cutoffs():
    event = dict(ev='fill', ts=200, print_ts=100, cond='a', leg='no',
                 size=5.0, price=0.4)
    assert cg.inventory_at([event], 150)['a']['no'] == 5.0
    assert cg.inventory_at(
        [event], 150, booking_time=True) == {}
    assert cg.inventory_at(
        [event], 250, booking_time=True)['a']['no'] == 5.0


def test_longterm_verdict_requires_30d_and_cohort_breadth():
    good = dict(age=30 * 24.0, realized=100.0, equity=120.0, maxdd=100.0,
                cap=8000.0, coverage=0.96, unit_c=4.0,
                realized_cohorts=20, pos_cohort_frac=0.60,
                top_event_profit_share=0.20)
    assert cg.longterm_verdict(good) == 'PASS', cg.longterm_verdict(good)
    assert cg.longterm_verdict(dict(good, age=29 * 24.0)).startswith('LT_WAIT')
    assert 'unit' in cg.longterm_verdict(dict(good, unit_c=3.5))
    assert 'cohorts' in cg.longterm_verdict(dict(good, realized_cohorts=5))
    assert 'poscohort' in cg.longterm_verdict(dict(good, pos_cohort_frac=0.4))
    assert 'event' in cg.longterm_verdict(dict(good, top_event_profit_share=0.5))


def test_load_events_rejects_bad_jsonl(tmp_path):
    (tmp_path / 'events.jsonl').write_text('{"ev": "fill"}\nnot-json\n')
    with pytest.raises(ValueError):
        cg.load_events(str(tmp_path))


def test_audit_rejects_duplicate_state_keys(tmp_path):
    (tmp_path / 'state.json').write_text(
        '{"started": 0, "positions": {}, "positions": {}}')
    (tmp_path / 'events.jsonl').write_text('')
    with pytest.raises(ValueError):
        cg.audit(str(tmp_path))


def test_gate_rejects_nonfinite_metrics():
    good = dict(age=121.0, realized=100.0, equity=120.0, maxdd=100.0,
                cap=8000.0, coverage=0.96, unit_c=4.0, fills=300, buy=5000.0)
    assert 'data' in cg.carry_verdict(dict(good, realized=float('nan')))
    assert 'data' in cg.carry_verdict(dict(good, coverage=float('nan')))
    assert 'data' in cg.longterm_verdict(
        dict(good, age=30 * 24.0, realized_cohorts=20,
             pos_cohort_frac=0.6, top_event_profit_share=0.2,
             coverage=float('nan')))
