import pytest

import target_first_leg_replay as tfr


def _row(event, cond, side, price, ts=100, size=5):
    return {
        'event': event,
        'cond': cond,
        'first_ts': ts,
        'first_side': side,
        'first_price': price,
        'first_size': size,
    }


def test_analyze_first_leg_uses_causal_yes_mid_and_reports_accuracy():
    rows = [
        _row('e1', 'a', 'yes', 0.40),
        _row('e1', 'b', 'no', 0.70),
    ]
    snapshots = {
        'e1|a': {'a': {'yes_bid': 0.30, 'yes_ask': 0.50}},
        'e1|b': {'b': {'yes_bid': 0.60, 'yes_ask': 0.80}},
    }
    metadata = {'e1': {'endDate': '2026-10-24T12:00:00Z'}}
    result = tfr.analyze_first_leg(rows, snapshots, metadata)
    assert result['rows'] == 2
    assert result['covered_rows'] == 2
    assert result['coverage'] == pytest.approx(1.0)
    assert result['pre_trade_side_accuracy'] == pytest.approx(1.0)
    assert result['observed_price_side_accuracy'] == pytest.approx(1.0)
    assert result['size_mae_constant5'] == pytest.approx(0.0)


def test_analyze_first_leg_excludes_missing_books_from_accuracy():
    rows = [
        _row('e1', 'a', 'yes', 0.40),
        _row('e1', 'b', 'no', 0.70),
    ]
    snapshots = {'e1|a': {'a': {'yes_bid': 0.30, 'yes_ask': 0.50}}}
    metadata = {'e1': {'endDate': '2026-10-24T12:00:00Z'}}
    result = tfr.analyze_first_leg(rows, snapshots, metadata)
    assert result['rows'] == 2
    assert result['covered_rows'] == 1
    assert result['coverage'] == pytest.approx(0.5)
    assert result['pre_trade_side_accuracy'] == pytest.approx(1.0)


def test_analyze_first_leg_reports_timing_and_size_distribution():
    rows = [
        _row('e1', 'a', 'yes', 0.40, ts=100, size=5),
        _row('e1', 'b', 'no', 0.70, ts=200, size=8),
    ]
    snapshots = {
        'e1|a': {'a': {'yes_bid': 0.30, 'yes_ask': 0.50}},
        'e1|b': {'b': {'yes_bid': 0.60, 'yes_ask': 0.80}},
    }
    metadata = {'e1': {'endDate': '1970-01-01T00:10:00Z'}}
    result = tfr.analyze_first_leg(rows, snapshots, metadata)
    assert result['median_size'] == pytest.approx(6.5)
    assert result['p90_size'] == pytest.approx(7.7)
    assert result['median_hours_to_end'] == pytest.approx(450 / 3600)
