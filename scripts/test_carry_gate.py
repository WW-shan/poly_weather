import os
import sys
import datetime as dt

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carry_gate as cg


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
