import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import target_copyability_selector as tcs


def _request(index=0, sample='early'):
    return {
        'sample': sample,
        'signal_index': index,
        'event': 'event-a',
        'cond': '0x' + '11' * 32,
        'signal_date': '2026-10-14',
        'signal_ts': 10.0,
        'target_size': 10.0,
        'target_shares': 10.0,
        'target_cost': 1.0,
        'target_fee': 0.01,
        'target_payout': 0.0,
        'target_net_worst': -1.01,
        'target_resolved': True,
        'copy_filled': True,
        'copy_fills': 1,
        'copy_fill_ratio': 0.5,
        'pre_book_available': True,
        'post_book_available': True,
        'pre_book_age': 10.0,
        'pre_yes_ask': 0.2,
        'pre_spread': 0.02,
        'pre_yes_ask_sz': 20.0,
        'signal_price_gap_to_pre_ask': -0.1,
        'target_size_to_pre_ask_sz': 0.5,
        'target_notional_to_pre_ask_notional': 0.25,
        'days_to_event': 1.0,
        'ladder_position': 0.5,
    }


def _fill(index=0, sample='early'):
    return {
        'sample': sample,
        'signal_index': index,
        'size': 5.0,
        'copy_price': 0.2,
        'payout_worst': 0.0,
        'copy_net_worst': -1.0,
        'resolved': True,
    }


def test_exact_copy_fee_rounds_per_fill():
    assert tcs.exact_copy_fee(100.0, 0.5) == pytest.approx(1.25)
    assert tcs.exact_copy_fee(8.0, 0.13) == pytest.approx(0.04524)


def test_sample_rows_maps_fill_and_applies_exact_fee():
    rows = tcs._sample_rows([_request()], [_fill()], 'early')
    assert len(rows) == 1
    row = rows[0]
    fee = tcs.exact_copy_fee(5.0, 0.2)
    assert row['copy_fee'] == pytest.approx(fee)
    assert row['copy_net_worst'] == pytest.approx(-1.0 - fee)
    assert row['copy_shares'] == pytest.approx(5.0)


def test_sample_rows_rejects_fill_mapping_mismatch():
    request = _request()
    request['copy_filled'] = False
    request['copy_fills'] = 0
    with pytest.raises(ValueError, match='fill exists but copy_filled'):
        tcs._sample_rows([request], [_fill()], 'early')


def test_copy_summary_uses_event_level_bootstrap_and_concentration():
    rows = tcs._sample_rows(
        [_request(0), _request(1)],
        [_fill(0), _fill(1)],
        'early',
    )
    rows[1]['event'] = 'event-b'
    rows[1]['copy_net_worst'] = 0.5
    rows[1]['copy_shares'] = 5.0
    summary = tcs._copy_summary(rows)
    assert summary['requests'] == 2
    assert summary['fills'] == 2
    assert summary['events'] == 2
    assert summary['net_worst'] == pytest.approx(
        rows[0]['copy_net_worst'] + 0.5)
    assert summary['event_net_worst']['event-b'] == pytest.approx(0.5)
    assert summary['bootstrap_95_total_net'] is not None


def test_top_fraction_selection_is_exact_and_deterministic():
    scored = [
        {'sample': 'late', 'signal_index': i, 'signal_date': '2026-10-27',
         'model_score': 1.0 / (i + 1)}
        for i in range(10)
    ]
    selected = tcs._select_top_fraction(scored, 0.20)
    assert selected == {('late', 0), ('late', 1)}


def test_model_feature_list_has_no_outcome_or_post_signal_fields():
    assert not (set(tcs.MODEL_FEATURES) & tcs.PROHIBITED_MODEL_FIELDS)


def test_logistic_fit_separates_a_simple_signal():
    x = [[-2.0], [-1.0], [1.0], [2.0]]
    y = [0.0, 0.0, 1.0, 1.0]
    beta = tcs._fit_logistic(
        __import__('numpy').asarray(x), __import__('numpy').asarray(y))
    assert beta[1] > 0
