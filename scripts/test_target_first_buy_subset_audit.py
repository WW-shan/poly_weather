import copy

import pytest

import target_first_buy_subset_audit as audit


def _result():
    events = [
        {
            'event': 'highest-temperature-in-a-on-october-26-2026',
            'fills': 2, 'buy_shares': 10.0, 'buy_cost': 6.5,
            'net_worst': 2.5, 'merge_shares': 0.0,
            'conversion_count': 0,
            'fills_detail': [
                {'side': 'yes', 'signal_price': .40, 'price': .35,
                 'size': 5.0, 'payout_unit': 1.0, 'book_wait': 30.0},
                {'side': 'no', 'signal_price': .90, 'price': .90,
                 'size': 5.0, 'payout_unit': 0.0, 'book_wait': 50.0},
            ],
        },
        {
            'event': 'highest-temperature-in-b-on-october-27-2026',
            'fills': 0, 'buy_shares': 0.0, 'buy_cost': 0.0,
            'net_worst': 0.0, 'merge_shares': 0.0,
            'conversion_count': 0, 'fills_detail': [],
        },
    ]
    return {
        'with_inventory': {'events': copy.deepcopy(events)},
        'select_only': {'events': copy.deepcopy(events)},
    }


def test_subset_audit_is_additive_and_subtracts_fees():
    summary = audit.audit_result(
        _result(), rule='yes_30_50', fee_per_share=.005)
    assert summary['events'] == 2
    assert summary['events_with_fills'] == 1
    assert summary['fills'] == 1
    assert summary['shares'] == pytest.approx(5.0)
    assert summary['net'] == pytest.approx(3.225)
    assert summary['unit_edge'] == pytest.approx(0.645)


def test_subset_audit_filters_event_dates():
    summary = audit.audit_result(
        _result(), rule='yes_30_50', start_date='2026-10-27')
    assert summary['fills'] == 0
    assert summary['events'] == 1


def test_subset_audit_prefers_select_only_control():
    result = _result()
    result['with_inventory']['events'][0]['merge_shares'] = 1.0
    summary = audit.audit_result(result, rule='yes_30_50')
    assert summary['fills'] == 1


def test_subset_audit_rejects_inventory_actions_as_non_additive():
    result = _result()
    result['select_only']['events'][0]['merge_shares'] = 1.0
    with pytest.raises(ValueError, match='non-additive'):
        audit.audit_result(result, rule='yes_30_50')
