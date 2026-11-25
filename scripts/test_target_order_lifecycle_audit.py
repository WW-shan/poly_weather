#!/usr/bin/env python3
"""Tests for on-chain target order lifecycle audit."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import target_order_lifecycle_audit as audit

TARGET = audit.TARGET_WALLET
OTHER = '0x1111111111111111111111111111111111111111'


def _topic(addr):
    return '0x' + '0' * 24 + addr.lower()[2:]


def _word(value):
    return f'{int(value):064x}'


def _log(*, order_hash='0x' + 'ab' * 32, maker=TARGET, taker=OTHER,
         side=0, token=123, maker_amount=4_000_000,
         taker_amount=5_000_000, tx='0xtx1', block=100, index=1):
    data = '0x' + ''.join(_word(v) for v in (
        side, token, maker_amount, taker_amount, 0, 0, 0))
    return {
        'address': audit.CTF_EXCHANGE,
        'topics': [audit.ORDER_FILLED_TOPIC, order_hash,
                   _topic(maker), _topic(taker)],
        'data': data,
        'blockNumber': hex(block),
        'transactionHash': tx,
        'logIndex': hex(index),
    }


def _activity(tx, token, *, side='buy', price=.8, ts=100, cond='c',
              event='e'):
    return {
        'event': event,
        'cond': cond,
        'asset': str(token),
        'side': side,
        'signal_price': price,
        'signal_ts': ts,
        'target_size': 5.0,
        'tx': tx,
    }


def test_decode_order_filled_identifies_target_maker_and_buy_price():
    row = audit.decode_order_filled(_log())
    assert row['role'] == 'maker'
    assert row['side_code'] == 0
    assert row['token'] == '123'
    assert row['maker_amount'] == 4_000_000
    assert row['taker_amount'] == 5_000_000
    assert row['implied_price'] == pytest.approx(.8)
    assert row['tx'] == '0xtx1'


def test_decode_order_filled_marks_target_taker():
    row = audit.decode_order_filled(_log(maker=OTHER, taker=TARGET))
    assert row['role'] == 'taker'



def test_decode_order_filled_classifies_target_taker_order():
    row = audit.decode_order_filled(_log(
        maker=TARGET, taker=audit.CTF_EXCHANGE, side=0))
    assert row['role'] == 'taker'
    assert row['order_role'] == 'taker'
    assert row['target_order'] is True
    assert row['event_role'] == 'maker'
    assert row['side'] == 'buy'


def test_decode_order_filled_marks_counterparty_taker_as_not_target_order():
    row = audit.decode_order_filled(_log(maker=OTHER, taker=TARGET, side=0))
    assert row['role'] == 'taker'
    assert row['order_role'] is None
    assert row['target_order'] is False
    assert row['event_role'] == 'taker'
    assert row['side'] == 'sell'


def test_enrich_fill_joins_activity_and_checks_price():
    raw = audit.decode_order_filled(_log())
    enriched = audit.enrich_fills([raw], [_activity('0xtx1', 123)])[0]
    assert enriched['side'] == 'buy'
    assert enriched['condition'] == 'c'
    assert enriched['event'] == 'e'
    assert enriched['activity_price'] == pytest.approx(.8)
    assert enriched['activity_price_delta'] == pytest.approx(0)
    assert enriched['price_match'] is True


def test_aggregate_orders_tracks_partial_fills_and_price_changes():
    fills = []
    for i, (ts, price, tx, shares) in enumerate([
        (100, .80, '0xa', 5),
        (160, .81, '0xb', 3),
    ]):
        maker_amount = int(round(price * shares * 1_000_000))
        taker_amount = shares * 1_000_000
        raw = audit.decode_order_filled(_log(
            maker_amount=maker_amount, taker_amount=taker_amount,
            tx=tx, block=100 + i, index=i))
        fills.append(audit.enrich_fills(
            [raw], [_activity(tx, 123, price=price, ts=ts)])[0])
    orders = audit.aggregate_orders(fills)
    assert len(orders) == 1
    order = orders[0]
    assert order['fill_count'] == 2
    assert order['tx_count'] == 2
    assert order['duration_seconds'] == pytest.approx(60)
    assert order['total_shares'] == pytest.approx(8)
    assert order['vwap'] == pytest.approx((.8 * 5 + .81 * 3) / 8)
    assert order['price_change'] == pytest.approx(.01)
    assert order['constant_price'] is False



def test_aggregate_orders_includes_target_taker_order_not_counterparty_order():
    target_taker = audit.decode_order_filled(_log(
        order_hash='0x' + 'aa' * 32, maker=TARGET,
        taker=audit.CTF_EXCHANGE, tx='0xa'))
    counterparty = audit.decode_order_filled(_log(
        order_hash='0x' + 'bb' * 32, maker=OTHER, taker=TARGET, tx='0xb'))
    fills = audit.enrich_fills(
        [target_taker, counterparty],
        [_activity('0xa', 123), _activity('0xb', 123)])
    orders = audit.aggregate_orders(fills)
    assert len(orders) == 1
    assert orders[0]['order_hash'] == '0x' + 'aa' * 32
    assert orders[0]['role'] == 'taker'
    summary = audit.summarize(fills, orders)
    assert summary['target_order_fills'] == 1
    assert summary['counterparty_taker_fills'] == 1
    assert summary['order_role_counts'] == {'taker': 1}
    assert summary['event_role_counts'] == {'maker': 1, 'taker': 1}


def test_summarize_reports_multi_fill_order_counts():
    fills = []
    for i, (order_hash, tx, ts) in enumerate([
        ('0x' + 'aa' * 32, '0xa', 100),
        ('0x' + 'aa' * 32, '0xb', 130),
        ('0x' + 'bb' * 32, '0xc', 200),
    ]):
        raw = audit.decode_order_filled(_log(
            order_hash=order_hash, tx=tx, block=100 + i, index=i))
        fills.append(audit.enrich_fills(
            [raw], [_activity(tx, 123, ts=ts)])[0])
    orders = audit.aggregate_orders(fills)
    summary = audit.summarize(fills, orders)
    assert summary['fills'] == 3
    assert summary['orders'] == 2
    assert summary['multi_fill_orders'] == 1
    assert summary['multi_tx_orders'] == 1
    assert summary['fill_count_distribution']['1'] == 1
    assert summary['fill_count_distribution']['2'] == 1
    assert summary['target_order_fills'] == 3
    assert summary['maker_fills'] == 3
    assert summary['taker_fills'] == 0
    assert summary['counterparty_taker_fills'] == 0
    assert summary['order_role_counts'] == {'maker': 2}


def test_merge_logs_dedupes_identical_maker_and_taker_query_results():
    log = _log()
    rows = audit.decode_logs([log, dict(log)])
    assert len(rows) == 1
    assert rows[0]['role'] == 'maker'
    assert rows[0]['tx'] == '0xtx1'


def test_decode_order_filled_infers_target_side_from_role_and_maker_side():
    maker_buy = audit.decode_order_filled(_log(side=0, maker=TARGET, taker=OTHER))
    maker_sell = audit.decode_order_filled(_log(side=1, maker=TARGET, taker=OTHER))
    taker_sell = audit.decode_order_filled(_log(side=0, maker=OTHER, taker=TARGET))
    taker_buy = audit.decode_order_filled(_log(side=1, maker=OTHER, taker=TARGET))
    assert maker_buy['side'] == 'buy'
    assert maker_sell['side'] == 'sell'
    assert taker_sell['side'] == 'sell'
    assert taker_buy['side'] == 'buy'


def test_enrich_fills_reconciles_activity_price_at_tx_side_vwap():
    activity = [_activity('0xtx1', 123, price=.8, ts=100)]
    logs = []
    for index, maker_amount in enumerate((3_800_000, 4_200_000), 1):
        raw = audit.decode_order_filled(_log(
            maker_amount=maker_amount, taker_amount=5_000_000,
            tx='0xtx1', index=index))
        logs.append(raw)
    fills = audit.enrich_fills(logs, activity)
    assert fills[0]['price_match'] is True
    assert fills[1]['price_match'] is True
    assert fills[0]['tx_side_vwap'] == pytest.approx(.8)
    assert fills[0]['tx_side_vwap_delta'] == pytest.approx(0)
    assert fills[0]['fill_price'] == pytest.approx(.76)
    assert fills[1]['fill_price'] == pytest.approx(.84)


def test_enrich_fills_matches_each_activity_price_when_one_tx_has_multiple_prices():
    activity = [
        _activity('0xtx1', 123, price=.80, ts=100),
        _activity('0xtx1', 123, price=.82, ts=100),
    ]
    fills = []
    for index, price in enumerate((.80, .82), 1):
        raw = audit.decode_order_filled(_log(
            maker_amount=int(price * 5_000_000), taker_amount=5_000_000,
            tx='0xtx1', index=index))
        fills.append(raw)
    enriched = audit.enrich_fills(fills, activity)
    assert [row['activity_price'] for row in enriched] == pytest.approx([.80, .82])
    assert all(row['price_match'] is True for row in enriched)


def test_collect_target_activity_uses_signal_time_not_event_date(tmp_path):
    import datetime

    ts = int(datetime.datetime(
        2026, 10, 27, 12, tzinfo=datetime.timezone.utc).timestamp())
    row = _activity('0xfuture', 123, ts=ts, event='future-event')
    row['proxyWallet'] = audit.TARGET_WALLET
    row['eventSlug'] = 'highest-temperature-in-test-on-october-30-2026'
    row['conditionId'] = 'c'
    row['type'] = 'TRADE'
    row['outcome'] = 'Yes'
    row['transactionHash'] = '0xfuture'
    row['timestamp'] = ts
    row['price'] = .8
    row['size'] = 5.0
    path = tmp_path / 'activity.jsonl'
    path.write_text(json.dumps(row) + '\n')
    rows = audit.collect_target_activity(
        [path], start_date='2026-10-27', end_date='2026-10-27')
    assert len(rows) == 1
    assert rows[0]['event'] == 'highest-temperature-in-test-on-october-30-2026'


def test_summarize_separates_per_fill_mismatch_from_vwap_resolution():
    activity = [_activity('0xtx1', 123, price=.8, ts=100)]
    fills = []
    for index, maker_amount in enumerate((3_800_000, 4_200_000), 1):
        raw = audit.decode_order_filled(_log(
            maker_amount=maker_amount, taker_amount=5_000_000,
            tx='0xtx1', index=index))
        fills.append(raw)
    enriched = audit.enrich_fills(fills, activity)
    summary = audit.summarize(enriched, audit.aggregate_orders(enriched))
    assert summary['price_integrity']['per_fill_mismatched'] == 2
    assert summary['price_integrity']['resolved_by_vwap'] == 2
    assert summary['price_integrity']['unresolved'] == 0


def test_price_integrity_tolerance_accepts_float_rounding_at_one_cent():
    fill = {
        'tx': '0xtx-tolerance', 'token': '123', 'side': 'buy',
        'activity_price_delta': 0.0,
        'tx_side_vwap_delta': -0.010000000000000009,
        'price_match': True, 'target_order': True,
        'role': 'maker', 'event_role': 'maker', 'order_role': 'maker',
        'order_hash': '0x' + 'cc' * 32,
        'block_number': 1, 'log_index': 1,
    }
    summary = audit.summarize([fill], [])
    integrity = summary['price_integrity']
    assert integrity['per_fill_matched'] == 1
    assert integrity['per_fill_mismatched'] == 0
    assert integrity['group_vwap_matched'] == 1
    assert integrity['group_vwap_mismatched'] == 0
