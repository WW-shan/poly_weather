import pytest

import target_side_model as tsm


def _pair_row(cond, ts, side, size=5, mid=(0.3, 0.5)):
    return {
        'event': 'e1',
        'cond': cond,
        'first_ts': ts,
        'first_side': side,
        'first_size': size,
        'hours_to_end': 37.0,
        'first_book': {
            'yes_bid': mid[0],
            'yes_ask': mid[1],
        },
    }


def _replay_row(cond, ts, side, size=5, mid=0.4):
    return {
        'event': 'e1',
        'cond': cond,
        'first_ts': ts,
        'observed_side': side,
        'size': size,
        'hours_to_end': 37.0,
        'yes_mid': mid,
    }


def test_normalize_pair_row_uses_causal_book_mid():
    row = tsm.normalize_row(_pair_row('a', 100, 'yes'), source='pair')
    assert row['side'] == 'yes'
    assert row['y'] == 1
    assert row['mid'] == pytest.approx(0.4)
    assert row['size'] == pytest.approx(5.0)


def test_normalize_replay_row_uses_replay_mid():
    row = tsm.normalize_row(_replay_row('a', 100, 'no', mid=0.7), source='replay')
    assert row['side'] == 'no'
    assert row['y'] == 0
    assert row['mid'] == pytest.approx(0.7)


def test_add_prior_inventory_uses_only_earlier_actions():
    rows = [
        {'event': 'e1', 'cond': 'a', 'first_ts': 10, 'side': 'yes', 'y': 1, 'size': 5, 'mid': .4, 'hours': 37},
        {'event': 'e1', 'cond': 'b', 'first_ts': 20, 'side': 'no', 'y': 0, 'size': 3, 'mid': .6, 'hours': 37},
    ]
    out = tsm.add_prior_inventory(rows)
    assert out[0]['prior_n'] == 0
    assert out[1]['prior_n'] == 1
    assert out[1]['prior_yes_s'] == pytest.approx(5.0)
    assert out[1]['prior_no_s'] == pytest.approx(0.0)
    assert out[1]['prior_side_ratio'] == pytest.approx(1.0)


def test_normalize_rows_ignores_rows_without_valid_side_or_mid():
    rows = tsm.normalize_rows([
        _pair_row('a', 100, 'yes'),
        _pair_row('b', 101, ''),
        {**_pair_row('c', 102, 'yes'), 'first_book': None},
    ], source='pair')
    assert [row['cond'] for row in rows] == ['a']


def test_feature_vector_uses_causal_columns_only():
    row = tsm.normalize_row(_pair_row('a', 100, 'yes'), source='pair')
    row.update({
        'prior_n': 2, 'prior_yes_n': 1, 'prior_no_n': 1,
        'prior_yes_s': 5.0, 'prior_no_s': 3.0,
        'prior_net_yes_s': 2.0, 'prior_side_ratio': 0.625,
        'prior_yes_notional': 2.0, 'prior_no_notional': 1.8,
    })
    vec = tsm.feature_vector(row)
    assert len(vec) == len(tsm.FEATURE_NAMES)
    assert 'price' not in tsm.FEATURE_NAMES
    assert 'first_price' not in tsm.FEATURE_NAMES
    assert 'side' not in tsm.FEATURE_NAMES
    assert 'observed_side' not in tsm.FEATURE_NAMES


def test_split_normalized_rows_by_event_date():
    rows = [
        {**_pair_row('a', 100, 'yes'), 'event': 'highest-temperature-in-a-on-october-14-2026'},
        {**_pair_row('b', 101, 'no'), 'event': 'highest-temperature-in-a-on-october-22-2026'},
        {**_pair_row('c', 102, 'yes'), 'event': 'highest-temperature-in-a-on-october-24-2026'},
    ]
    rows = tsm.normalize_rows(rows, source='pair')
    train, test = tsm.split_by_date(rows, train_end='2026-10-22', test_start='2026-10-24')
    assert [row['cond'] for row in train] == ['a', 'b']
    assert [row['cond'] for row in test] == ['c']
