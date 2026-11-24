import pytest

import paper_copy_execution as pce


WEATHER_FEE = {
    'rate': 0.05,
    'exponent': 1,
    'takerOnly': True,
    'rebateRate': 0.25,
}


def _snapshot(asks, *, tick='0.01', ready=True):
    return {
        'ready': ready,
        'tick_size': tick,
        'best_ask': asks[0]['price'] if asks else None,
        'best_ask_size': asks[0]['size'] if asks else None,
        'asks': asks,
        'last_received_ts': 100.0,
        'version': 7,
        'generation': 1,
        'fee_schedule': dict(WEATHER_FEE),
    }


def test_fok_sweeps_multiple_ask_levels_for_full_five_shares():
    result = pce.sweep_fok_buy(
        _snapshot([
            {'price': '0.29', 'size': '2'},
            {'price': '0.30', 'size': '3'},
            {'price': '0.31', 'size': '20'},
        ]),
        target_price=0.29,
        size=5.0,
        max_slippage=0.01,
    )

    assert result['filled'] is True
    assert result['reason'] is None
    assert result['limit'] == pytest.approx(0.30)
    assert result['level_allocations'] == [
        {'price': 0.29, 'size': 2.0},
        {'price': 0.30, 'size': 3.0},
    ]
    assert result['notional'] == pytest.approx(1.48)
    assert result['vwap'] == pytest.approx(0.296)
    assert result['fee'] == pytest.approx(0.05209)


def test_fok_fails_without_full_visible_depth_inside_limit():
    result = pce.sweep_fok_buy(
        _snapshot([
            {'price': '0.29', 'size': '2'},
            {'price': '0.32', 'size': '20'},
        ]),
        target_price=0.29,
        size=5.0,
        max_slippage=0.01,
    )

    assert result['filled'] is False
    assert result['reason'] == 'insufficient_visible_depth'
    assert result['level_allocations'] == []
    assert result['visible_shares'] == pytest.approx(2.0)
    assert result['notional'] == pytest.approx(0.0)


def test_fok_rejects_limit_more_than_one_cent_above_target():
    result = pce.sweep_fok_buy(
        _snapshot([{'price': '0.30', 'size': '10'}]),
        target_price=0.28,
        size=5.0,
        max_slippage=0.01,
    )

    assert result['filled'] is False
    assert result['reason'] == 'slippage_exceeds_limit'
    assert result['limit'] == pytest.approx(0.31)
    assert result['slippage_vs_target'] == pytest.approx(0.03)


def test_fok_fails_closed_when_cache_is_not_ready():
    result = pce.sweep_fok_buy(
        _snapshot([{'price': '0.29', 'size': '10'}], ready=False),
        target_price=0.29,
    )

    assert result['filled'] is False
    assert result['reason'] == 'cache_not_ready'


def test_fok_fails_closed_on_malformed_level():
    result = pce.sweep_fok_buy(
        _snapshot([{'price': 'bad', 'size': '10'}]),
        target_price=0.29,
    )

    assert result['filled'] is False
    assert result['reason'] == 'invalid_book'


def test_weather_taker_fee_matches_documented_formula():
    assert pce.weather_taker_fee(
        0.29, 8.0, fee_schedule=WEATHER_FEE) == pytest.approx(0.08236)
    assert pce.weather_taker_fee(
        0.50, 5.0, fee_schedule=WEATHER_FEE) == pytest.approx(0.0625)


def test_weather_taker_fee_uses_point_in_time_rate_and_exponent():
    assert pce.weather_taker_fee(
        0.30, 5.0,
        fee_schedule={'rate': 0.01, 'exponent': 1, 'takerOnly': True},
    ) == pytest.approx(0.0105)
    assert pce.weather_taker_fee(
        0.30, 100.0,
        fee_schedule={'rate': 0.25, 'exponent': 2, 'takerOnly': True},
    ) == pytest.approx(1.1025)


def test_weather_taker_fee_rejects_missing_or_invalid_schedule():
    with pytest.raises(ValueError, match='fee schedule'):
        pce.weather_taker_fee(0.30, 5.0, fee_schedule=None)
    with pytest.raises(ValueError, match='fee schedule'):
        pce.weather_taker_fee(
            0.30, 5.0, fee_schedule={'rate': 0.05, 'exponent': -1})


def test_sweep_fee_uses_snapshot_schedule_instead_of_hardcoded_five_percent():
    snapshot = _snapshot([{'price': '0.30', 'size': '5'}])
    snapshot['fee_schedule'] = {
        'rate': 0.01, 'exponent': 1, 'takerOnly': True, 'rebateRate': 0.25,
    }
    result = pce.sweep_fok_buy(snapshot, target_price=0.30, size=5.0)
    assert result['filled'] is True
    assert result['fee'] == pytest.approx(0.0105)
    assert result['fee_schedule']['rate'] == pytest.approx(0.01)


def test_sweep_fee_fails_closed_without_point_in_time_schedule():
    snapshot = _snapshot([{'price': '0.30', 'size': '5'}])
    snapshot.pop('fee_schedule')
    result = pce.sweep_fok_buy(snapshot, target_price=0.30, size=5.0)
    assert result['filled'] is False
    assert result['reason'] == 'missing_fee_schedule'
    assert result['fee'] == pytest.approx(0.0)


def test_sweep_fee_sums_each_level_with_five_decimal_rounding():
    fee = pce.sweep_fee([
        {'price': 0.29, 'size': 2.0},
        {'price': 0.30, 'size': 3.0},
    ], fee_schedule=WEATHER_FEE)
    assert fee == pytest.approx(0.05209)


def test_fee_rounds_each_fill_to_five_decimals():
    fee = pce.sweep_fee(
        [{'price': 0.12345, 'size': 1.0}], fee_schedule=WEATHER_FEE)
    assert fee == pytest.approx(0.00541)


def test_paper_arrival_is_local_ready_plus_half_rtt():
    assert pce.paper_arrival_ts(100.0, 0.4) == pytest.approx(100.2)


@pytest.mark.parametrize('rtt', [0.0, -0.1, float('inf'), float('nan')])
def test_paper_arrival_rejects_invalid_rtt(rtt):
    with pytest.raises(ValueError, match='rtt_seconds'):
        pce.paper_arrival_ts(100.0, rtt)


def test_shadow_ledger_prevents_same_depth_from_filling_twice():
    ledger = pce.PaperShadowLedger()
    snapshot = _snapshot([
        {'price': '0.29', 'size': '2'},
        {'price': '0.30', 'size': '8'},
    ])
    ledger.record_fill('token-a', [
        {'price': 0.29, 'size': 2.0},
        {'price': 0.30, 'size': 3.0},
    ])

    assert ledger.available_levels('token-a', snapshot) == [
        {'price': 0.30, 'size': 5.0},
    ]
    second = pce.sweep_fok_buy(
        ledger.available_snapshot('token-a', snapshot),
        target_price=0.30,
        size=5.0,
    )
    assert second['filled'] is True
    assert second['level_allocations'] == [{'price': 0.30, 'size': 5.0}]


def test_shadow_ledger_applies_across_later_snapshots():
    ledger = pce.PaperShadowLedger()
    ledger.record_fill('token-a', [{'price': 0.30, 'size': 3.0}])
    later = _snapshot([{'price': '0.30', 'size': '10'}])
    assert ledger.available_levels('token-a', later) == [
        {'price': 0.30, 'size': 7.0},
    ]


def test_shadow_ledger_is_independent_per_token():
    ledger = pce.PaperShadowLedger()
    ledger.record_fill('token-a', [{'price': 0.30, 'size': 3.0}])
    snapshot = _snapshot([{'price': '0.30', 'size': '10'}])
    assert ledger.available_levels('token-b', snapshot) == [
        {'price': 0.30, 'size': 10.0},
    ]


def test_shadow_ledger_rejects_invalid_fill_allocation():
    ledger = pce.PaperShadowLedger()
    with pytest.raises(ValueError, match='allocation'):
        ledger.record_fill('token-a', [{'price': 0.2, 'size': 0}])


def _event(**overrides):
    row = {
        'detected_ts': 100.0,
        'first_seen_ts': 100.0,
        'tx': '0xtx',
        'order_hash': '0xorder',
        'condition': '0xcond',
        'cond': '0xcond',
        'token': 'token-a',
        'leg': 'yes',
        'role': 'taker',
        'side': 'buy',
        'target_price': 0.29,
    }
    row.update(overrides)
    return row


def _rtt(observed, value):
    return {'observed_ts': observed, 'rtt_seconds': value, 'http_ok': True}


def test_latest_causal_rtt_ignores_future_samples():
    samples = [_rtt(90, 0.4), _rtt(99.5, 0.3), _rtt(100.1, 0.2)]
    assert pce.latest_causal_rtt(samples, 100.0) == _rtt(99.5, 0.3)


def test_latest_causal_rtt_returns_none_without_prior_sample():
    assert pce.latest_causal_rtt([_rtt(100.1, 0.2)], 100.0) is None


def test_build_paper_plan_uses_causal_rtt_and_half_rtt_arrival():
    plan = pce.build_paper_plan(
        _event(),
        detection_snapshot=_snapshot([{'price': '0.29', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    assert plan['paper_status'] == 'planned'
    assert plan['arrival_ts'] == pytest.approx(100.22)
    assert plan['rtt_seconds'] == pytest.approx(0.4)
    assert plan['detection_ts'] == pytest.approx(100.0)


def test_build_paper_plan_rejects_rtt_sample_older_than_freshness_limit():
    plan = pce.build_paper_plan(
        _event(),
        detection_snapshot=_snapshot([{'price': '0.29', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(80.0, 0.4),
        max_rtt_age_seconds=15.0,
    )
    assert plan['paper_status'] == 'stale_rtt_sample'
    assert plan['paper_attempted'] is False
    assert plan['arrival_ts'] is None
    assert plan['rtt_sample_age_seconds'] == pytest.approx(20.02)


def test_build_paper_plan_rejects_local_ready_before_detection():
    with pytest.raises(ValueError, match='local_ready_ts'):
        pce.build_paper_plan(
            _event(),
            detection_snapshot=_snapshot([{'price': '0.29', 'size': '10'}]),
            local_ready_ts=99.9,
            rtt_sample=_rtt(99.5, 0.4),
        )


def test_build_paper_plan_records_sell_as_unsupported_inventory():
    plan = pce.build_paper_plan(
        _event(side='sell'),
        detection_snapshot=_snapshot([{'price': '0.29', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    assert plan['paper_status'] == 'unsupported_sell_inventory'
    assert plan['arrival_ts'] is None


def test_evaluate_paper_attempt_fills_full_size_and_consumes_shadow_depth():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    arrival = _snapshot([{'price': '0.30', 'size': '8'}])
    arrival['last_received_ts'] = 100.20
    attempt = pce.evaluate_paper_attempt(
        plan, arrival, ledger, evaluated_ts=100.23)
    assert attempt['paper_status'] == 'filled'
    assert attempt['filled'] is True
    assert attempt['scheduler_lag_seconds'] == pytest.approx(0.01)
    assert attempt['level_allocations'] == [{'price': 0.30, 'size': 5.0}]
    assert ledger.available_levels('token-a', arrival) == [
        {'price': 0.30, 'size': 3.0},
    ]


def test_evaluate_paper_attempt_rejects_cache_generation_change():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    arrival = _snapshot([{'price': '0.30', 'size': '8'}])
    arrival.update({'generation': 2, 'last_received_ts': 100.20})
    attempt = pce.evaluate_paper_attempt(
        plan, arrival, ledger, evaluated_ts=100.23)
    assert attempt['paper_status'] == 'cache_generation_changed'
    assert attempt['filled'] is False


def test_evaluate_paper_attempt_requires_snapshot_timestamp():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    arrival = _snapshot([{'price': '0.30', 'size': '8'}])
    arrival.pop('last_received_ts')
    attempt = pce.evaluate_paper_attempt(
        plan, arrival, ledger, evaluated_ts=100.23)
    assert attempt['paper_status'] == 'missing_snapshot_timestamp'
    assert attempt['filled'] is False


def test_evaluate_paper_attempt_rejects_future_snapshot_timestamp():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    arrival = _snapshot([{'price': '0.30', 'size': '8'}])
    arrival['last_received_ts'] = 100.30
    attempt = pce.evaluate_paper_attempt(
        plan, arrival, ledger, evaluated_ts=100.23)
    assert attempt['paper_status'] == 'future_snapshot'
    assert attempt['filled'] is False


def test_evaluate_paper_attempt_rejects_evaluation_before_arrival():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    with pytest.raises(ValueError, match='evaluated_ts'):
        pce.evaluate_paper_attempt(
            plan,
            _snapshot([{'price': '0.30', 'size': '8'}]),
            ledger,
            evaluated_ts=100.20,
        )


def test_fixed_detection_limit_can_sweep_arrival_level_above_recomputed_tick():
    detection = _snapshot([
        {'price': '0.29', 'size': '10'},
    ])
    limit_info = pce.fixed_fok_limit(
        detection, target_price=0.29, max_slippage=0.01)
    assert limit_info['submittable'] is True
    assert limit_info['limit'] == pytest.approx(0.30)

    arrival = _snapshot([
        {'price': '0.28', 'size': '3'},
        {'price': '0.30', 'size': '2'},
    ])
    result = pce.sweep_fok_buy(
        arrival,
        target_price=0.29,
        size=5.0,
        max_slippage=0.01,
        limit_price=limit_info['limit'],
    )
    assert result['filled'] is True
    assert result['limit'] == pytest.approx(0.30)
    assert result['level_allocations'] == [
        {'price': 0.28, 'size': 3.0},
        {'price': 0.30, 'size': 2.0},
    ]


def test_fixed_fok_limit_marks_slippage_unsubmittable_at_detection():
    limit_info = pce.fixed_fok_limit(
        _snapshot([{'price': '0.27', 'size': '5'}]),
        target_price=0.22,
        max_slippage=0.01,
    )
    assert limit_info['submittable'] is False
    assert limit_info['reason'] == 'slippage_exceeds_limit_at_detection'
    assert limit_info['limit'] == pytest.approx(0.28)
    assert limit_info['slippage_vs_target'] == pytest.approx(0.06)


def test_build_paper_plan_fixes_limit_from_detection_snapshot():
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '1'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    assert plan['paper_status'] == 'planned'
    assert plan['limit'] == pytest.approx(0.31)
    assert plan['slippage_vs_target'] == pytest.approx(0.01)
    assert plan['paper_attempted'] is True


def test_build_paper_plan_does_not_schedule_unsubmittable_signal():
    plan = pce.build_paper_plan(
        _event(target_price=0.22),
        detection_snapshot=_snapshot([{'price': '0.27', 'size': '5'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    assert plan['paper_status'] == 'slippage_exceeds_limit_at_detection'
    assert plan['arrival_ts'] is None
    assert plan['paper_attempted'] is False


def test_build_paper_plan_records_missing_rtt_without_scheduling():
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '5'}]),
        local_ready_ts=100.02,
        rtt_sample=None,
    )
    assert plan['paper_status'] == 'missing_rtt_sample'
    assert plan['arrival_ts'] is None
    assert plan['paper_attempted'] is False


def test_build_paper_plan_rejects_missing_fee_schedule():
    snapshot = _snapshot([{'price': '0.30', 'size': '5'}])
    snapshot.pop('fee_schedule')
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=snapshot,
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    assert plan['paper_status'] == 'missing_fee_schedule'
    assert plan['paper_attempted'] is False
    assert plan['fee_schedule'] is None


def test_evaluate_attempt_rejects_fee_schedule_change_before_arrival():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    arrival = _snapshot([{'price': '0.30', 'size': '8'}])
    arrival['last_received_ts'] = 100.20
    arrival['fee_schedule'] = {
        'rate': 0.01, 'exponent': 1, 'takerOnly': True, 'rebateRate': 0.25,
    }
    attempt = pce.evaluate_paper_attempt(
        plan, arrival, ledger, evaluated_ts=100.23)
    assert attempt['paper_status'] == 'fee_schedule_changed'
    assert attempt['filled'] is False


def test_fok_rejects_any_visible_depth_shortfall_even_below_old_epsilon():
    result = pce.sweep_fok_buy(
        _snapshot([{'price': '0.30', 'size': '4.99999999995'}]),
        target_price=0.30,
        size=5.0,
        max_slippage=0.01,
    )
    assert result['filled'] is False
    assert result['reason'] == 'insufficient_visible_depth'


def test_latest_causal_rtt_requires_explicit_http_success():
    assert pce.latest_causal_rtt(
        [{'observed_ts': 99.0, 'rtt_seconds': 0.4}], 100.0) is None


def test_build_plan_rejects_future_detection_snapshot():
    snapshot = _snapshot([{'price': '0.30', 'size': '10'}])
    snapshot['last_received_ts'] = 100.10
    plan = pce.build_paper_plan(
        _event(target_price=0.30), detection_snapshot=snapshot,
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4))
    assert plan['paper_status'] == 'future_detection_snapshot'
    assert plan['paper_attempted'] is False


def test_build_plan_rejects_detection_snapshot_for_different_token():
    snapshot = _snapshot([{'price': '0.30', 'size': '10'}])
    snapshot['asset_id'] = 'token-b'
    plan = pce.build_paper_plan(
        _event(target_price=0.30), detection_snapshot=snapshot,
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4))
    assert plan['paper_status'] == 'detection_token_mismatch'
    assert plan['paper_attempted'] is False


def test_evaluate_attempt_rejects_arrival_snapshot_for_different_token():
    ledger = pce.PaperShadowLedger()
    plan = pce.build_paper_plan(
        _event(target_price=0.30),
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    arrival = _snapshot([{'price': '0.30', 'size': '8'}])
    arrival.update({'asset_id': 'token-b', 'last_received_ts': 100.20})
    attempt = pce.evaluate_paper_attempt(
        plan, arrival, ledger, evaluated_ts=100.23)
    assert attempt['paper_status'] == 'token_mismatch'
    assert attempt['filled'] is False


def test_build_plan_falls_back_when_detected_ts_is_explicitly_null():
    event = _event(target_price=0.30)
    event['detected_ts'] = None
    plan = pce.build_paper_plan(
        event,
        detection_snapshot=_snapshot([{'price': '0.30', 'size': '10'}]),
        local_ready_ts=100.02,
        rtt_sample=_rtt(99.5, 0.4),
    )
    assert plan['paper_status'] == 'planned'
    assert plan['detected_ts'] == pytest.approx(100.0)


def test_taker_fee_requires_explicit_taker_only_schedule():
    for schedule in (
        {'rate': 0.05, 'exponent': 1},
        {'rate': 0.05, 'exponent': 1, 'takerOnly': False},
        {'rate': 0.05, 'exponent': 1, 'takerOnly': None},
    ):
        with pytest.raises(ValueError, match='takerOnly'):
            pce.weather_taker_fee(0.30, 5.0, fee_schedule=schedule)


def test_fees_disabled_forces_zero_even_with_stale_nonzero_rate():
    schedule = {
        'feesEnabled': False,
        'rate': 0.05,
        'exponent': 1,
        'takerOnly': True,
        'rebateRate': 0.25,
    }
    assert pce.weather_taker_fee(
        0.30, 5.0, fee_schedule=schedule) == pytest.approx(0.0)
    assert pce.sweep_fee(
        [{'price': 0.30, 'size': 5.0}],
        fee_schedule=schedule) == pytest.approx(0.0)
