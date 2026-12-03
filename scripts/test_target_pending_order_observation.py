#!/usr/bin/env python3
"""Tests for the Stage AE pending target-order observability probe."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import target_order_lifecycle_audit as life

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/target_pending_order_observation.py'
sys.path.insert(0, str(ROOT / 'scripts'))

TARGET = '0x496f76bd5cf4c2819c710ae90ed1c84b2dc6fa5d'
SIGNER = '0x11d7f472d31556106089a140a1929f3ab0d526db'
OTHER = '0x' + '22' * 20
EXCHANGE = '0xe2222d279d744050d28e00520010520000310f59'
COND = '0x' + '33' * 32
TOKEN = '12345'


def _load_module():
    if not SCRIPT.exists():
        raise FileNotFoundError(SCRIPT)
    spec = importlib.util.spec_from_file_location(
        'target_pending_order_observation_test', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _order(*, maker=TARGET, signer=SIGNER, side=0, maker_amount=1_600_000,
           taker_amount=5_000_000, order_hash='0x' + 'aa' * 32):
    return {
        'salt': 1, 'maker': maker, 'signer': signer, 'token_id': TOKEN,
        'maker_amount': maker_amount, 'taker_amount': taker_amount,
        'side': side, 'signature_type': 1, 'timestamp': 1_700_000_000_000,
        'metadata': '0x' + '00' * 32, 'builder': '0x' + '00' * 32,
        'signature': '0x01', 'order_hash': order_hash,
    }


def _decoded(*, taker=None, makers=()):
    return {
        'condition_id': COND,
        'taker_order': taker or _order(maker=OTHER, signer=OTHER,
                                       order_hash='0x' + 'bb' * 32),
        'maker_orders': list(makers),
        'taker_fill_amount': 1_600_000,
        'maker_fill_amounts': [1_600_000 for _ in makers],
        'maker_fee_amounts': [0 for _ in makers],
        'taker_fee_amount': 0,
    }


def _tx(*, tx_hash='0x' + 'cc' * 32, tx_input='0x3c2b4399'):
    return {
        'hash': tx_hash, 'from': '0x' + '44' * 20, 'to': EXCHANGE,
        'input': tx_input, 'blockNumber': '0x64', 'transactionIndex': '0x1',
    }


def _block(*, tx=None, full=True):
    return {
        'number': '0x65', 'timestamp': '0x65a00000', 'hash': None,
        'transactions': [tx if full else tx['hash']],
    }


def _book(*, side='buy', price='0.30', size='5', tick='.01'):
    return {
        'timestamp': '1700000000000', 'tick_size': tick,
        'asks': [{'price': price, 'size': size}],
        'bids': [{'price': price, 'size': size}],
    }


def test_target_orders_in_decoded_finds_taker_and_all_target_makers():
    module = _load_module()
    target_taker = _order(
        maker=TARGET, signer=SIGNER, side=0, maker_amount=640_000,
        taker_amount=800_000, order_hash='0x' + '01' * 32)
    target_maker_1 = _order(
        maker=TARGET, signer=SIGNER, side=0, maker_amount=160_000,
        taker_amount=500_000, order_hash='0x' + '02' * 32)
    target_maker_2 = _order(
        maker=TARGET, signer=SIGNER, side=0, maker_amount=320_000,
        taker_amount=1_000_000, order_hash='0x' + '03' * 32)
    other = _order(maker=OTHER, signer=OTHER, order_hash='0x' + '04' * 32)
    decoded = _decoded(taker=target_taker,
                       makers=[other, target_maker_1, target_maker_2])
    decoded['maker_fill_amounts'] = [500_000, 160_000, 320_000]
    out = module.target_orders_in_decoded(decoded, TARGET)
    assert [(row['role'], row['order_hash']) for row in out] == [
        ('taker', '0x' + '01' * 32),
        ('maker', '0x' + '02' * 32),
        ('maker', '0x' + '03' * 32),
    ]
    assert out[1]['fill_amount'] == 160_000
    assert out[2]['fill_amount'] == 320_000


def test_extract_pending_target_events_rejects_hash_only_blocks():
    module = _load_module()
    with pytest.raises(ValueError, match='full transaction objects'):
        module.extract_pending_target_events(
            _block(tx=_tx(), full=False), target=TARGET, exchange=EXCHANGE,
            token_map={TOKEN: (COND, 'yes')}, detected_ts=1_700_000_010.0)


def test_extract_pending_target_events_decodes_order_and_price():
    module = _load_module()
    encoded = json.dumps(_decoded(makers=[_order()]))
    # The real extractor must use the canonical decoder, so patch it for this
    # focused row-normalisation test.
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    out = module.extract_pending_target_events(
        _block(tx=_tx()), target=TARGET, exchange=EXCHANGE,
        token_map={TOKEN: (COND, 'yes')}, detected_ts=1_700_000_010.0)
    assert len(out) == 1
    event = out[0]
    assert event['role'] == 'maker'
    assert event['side'] == 'buy'
    assert event['target_price'] == pytest.approx(.32)
    assert event['original_shares'] == pytest.approx(5.0)
    assert event['filled_shares'] == pytest.approx(5.0)
    assert event['leg'] == 'yes'
    assert event['cond'] == COND
    assert event['signed_age_seconds'] == pytest.approx(10.0)
    assert event['pending_block_number'] == 101
    assert event['calldata_sha256'] == hashlib.sha256(
        _tx()['input'].encode()).hexdigest()


def test_book_execution_is_conservative_for_buy_sell_depth_and_tick():
    module = _load_module()
    buy = module.book_execution(
        _book(side='buy', price='.30', size='5'),
        side='buy', target_price=.30, size=5)
    assert buy['executable_price'] == pytest.approx(.31)
    assert buy['slippage_vs_target'] == pytest.approx(.01)
    assert buy['copyable'] is True
    shallow = module.book_execution(
        _book(side='buy', price='.30', size='4.99'),
        side='buy', target_price=.30, size=5)
    assert shallow['copyable'] is False
    expensive = module.book_execution(
        _book(side='buy', price='.32', size='5'),
        side='buy', target_price=.30, size=5)
    assert expensive['copyable'] is False
    sell = {
        'timestamp': '1700000000000', 'tick_size': '.01',
        'asks': [], 'bids': [{'price': '.29', 'size': '5'}],
    }
    got = module.book_execution(
        sell, side='sell', target_price=.30, size=5)
    assert got['executable_price'] == pytest.approx(.28)
    assert got['slippage_vs_target'] == pytest.approx(.02)
    assert got['copyable'] is False


def test_pending_event_key_includes_tx_order_and_role():
    module = _load_module()
    base = {'tx': '0xAA', 'order_hash': '0xBB', 'role': 'maker'}
    assert module.pending_event_key(base) == (
        '0xaa', '0xbb', 'maker')
    assert module.pending_event_key(
        {**base, 'order_hash': '0xCC'}) != module.pending_event_key(base)


def _event(*, role='maker', side='buy', copyable_pre=True, **updates):
    event = {
        'tx': '0x' + 'cc' * 32,
        'order_hash': '0x' + 'aa' * 32,
        'role': role,
        'side': side,
        'target_price': .32,
        'token': TOKEN,
        'cond': COND,
        'leg': 'yes',
        'first_seen_ts': 1_700_000_010.0,
        'pre_book_fetched_ts': 1_700_000_010.5,
        'pre_book_available': True,
        'pending_block_number': 101,
        'pending_block_ts': 1_700_000_012,
        'signed_age_seconds': 10.0,
        'filled_shares': 5.0,
        'copyable_pre': copyable_pre,
        'pre_execution': {'copyable': copyable_pre},
    }
    event.update(updates)
    return event


def _fill_log(*, order_hash='0x' + 'aa' * 32, maker=TARGET,
              taker=OTHER, tx='0x' + 'cc' * 32, block='0x65',
              log_index='0x7'):
    topic = life.ORDER_FILLED_TOPIC
    address_topic = lambda address: '0x' + '0' * 24 + address[2:]
    data = ''.join([
        f'{0:064x}', f'{int(TOKEN):064x}', f'{5000000:064x}',
        f'{5000000:064x}', f'{0:064x}',
    ])
    return {
        'address': EXCHANGE,
        'topics': [topic, order_hash, address_topic(maker),
                   address_topic(taker)],
        'data': '0x' + data,
        'blockNumber': block,
        'logIndex': log_index,
        'transactionHash': tx,
    }


def test_resolve_mined_event_reconciles_target_fill_and_paired_books():
    module = _load_module()
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    event = _event()
    raw_tx = _tx()
    receipt = {
        'status': '0x1', 'blockNumber': '0x65',
        'transactionIndex': '0x1', 'logs': [_fill_log()],
    }
    block = {'number': '0x65', 'timestamp': hex(1_700_000_012)}
    post_book = _book(side='buy', price='.34', size='5')
    out = module.resolve_mined_event(
        event, raw_tx, receipt, block, target=TARGET, exchange=EXCHANGE,
        post_book=post_book, post_detected_ts=1_700_000_014.0)
    assert out['receipt_found'] is True
    assert out['receipt_ok'] is True
    assert out['target_fill_reconciled'] is True
    assert out['pending_to_block_seconds'] == pytest.approx(2.0)
    assert out['pending_to_receipt_seconds'] == pytest.approx(4.0)
    assert out['pre_book_before_receipt'] is True
    assert out['first_seen_to_post_book_seconds'] == pytest.approx(4.0)
    assert out['post_execution']['copyable'] is False
    assert out['paired_transition'] == 'pre_only'


def test_resolve_mined_event_rejects_reverted_receipt():
    module = _load_module()
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    event = _event()
    receipt = {'status': '0x0', 'blockNumber': '0x65', 'logs': []}
    block = {'number': '0x65', 'timestamp': hex(1_700_000_012)}
    out = module.resolve_mined_event(
        event, _tx(), receipt, block, target=TARGET, exchange=EXCHANGE,
        post_book=_book(side='buy', price='.30', size='5'),
        post_detected_ts=1_700_000_014.0)
    assert out['receipt_found'] is True
    assert out['receipt_ok'] is False
    assert out['target_fill_reconciled'] is False
    assert out['post_execution'] is None
    assert out['paired_transition'] == 'unresolved'


def test_summarize_events_partitions_and_lead_times():
    module = _load_module()
    events = [
        _event(copyable_pre=True, copyable_post=True,
               pre_book_before_mined=True, pre_book_before_receipt=True,
               post_book_available=True,
               pending_to_block_seconds=1.5, target_fill_reconciled=True,
               receipt_ok=True, paired_transition='both'),
        _event(tx='0xdd', order_hash='0xee', role='taker',
               copyable_pre=False, copyable_post=True,
               pre_book_before_mined=True, pre_book_before_receipt=True,
               post_book_available=True,
               pending_to_block_seconds=2.5, target_fill_reconciled=True,
               receipt_ok=True, paired_transition='post_only',
               target_price=.20),
        _event(tx='0xff', order_hash='0x12', role=None, side='sell', leg='no',
               copyable_pre=False, copyable_post=False,
               pre_book_before_mined=None, pre_book_before_receipt=None,
               post_book_available=False,
               pending_to_block_seconds=None, target_fill_reconciled=False,
               receipt_ok=False, paired_transition='unresolved'),
    ]
    out = module.summarize_events(events, run_meta={
        'started_ts': 1_700_000_000, 'ended_ts': 1_700_000_100,
        'polls': 10, 'errors': [], 'pending_available': True,
    })
    assert out['events'] == 3
    assert out['unique_transactions'] == 3
    assert out['by_role'] == {'maker': 1, 'taker': 1, 'unknown': 1}
    assert out['receipt_ok'] == 2
    assert out['target_fill_reconciled'] == 2
    assert out['pre_copyable'] == 1
    assert out['post_copyable'] == 2
    assert out['missing_post_book'] == 0
    assert out['paired_transitions'] == {
        'both': 1, 'post_only': 1, 'unresolved': 1}
    assert out['pending_to_block_seconds']['p50'] == pytest.approx(2.0)
    assert out['verdict'] == 'DESCRIPTIVE_LIVE_PROBE'
    assert out['production'] == 'NO-GO'


def test_run_probe_persists_first_observation_and_writes_each_evidence_once(
    tmp_path):
    module = _load_module()
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    block = _block(tx=_tx())
    mined = {'number': '0x65', 'timestamp': hex(1_700_000_012)}
    receipt = {
        'status': '0x1', 'blockNumber': '0x65',
        'transactionIndex': '0x1', 'logs': [_fill_log()],
    }
    book_calls = []

    def rpc(method, params, **_kwargs):
        if method == 'eth_getBlockByNumber' and params[0] == 'pending':
            return block
        if method == 'eth_getTransactionReceipt':
            return receipt
        if method == 'eth_getBlockByNumber':
            return mined
        raise AssertionError((method, params))

    def fetch_book(_token):
        book_calls.append(len(book_calls))
        price = '.30' if len(book_calls) == 1 else '.34'
        return _book(side='buy', price=price, size='5')

    original_resolve = module.resolve_mined_event

    def checked_resolve(*args, **kwargs):
        detected = out / 'detected.jsonl'
        assert detected.exists() and detected.read_text().strip()
        return original_resolve(*args, **kwargs)

    module.resolve_mined_event = checked_resolve
    ticks = iter([1_700_000_010.0 + 0.25 * i for i in range(100)])
    out = tmp_path / 'probe'
    result = module.run_probe(
        minutes=60, interval=0.0, output_dir=out, max_events=100,
        rpc_call_fn=rpc, fetch_book_fn=fetch_book,
        load_token_index_fn=lambda _path: {TOKEN: (COND, 'yes')},
        sleep_fn=lambda _seconds: None, clock_fn=lambda: next(ticks),
        max_polls=1, min_polls=1, final_resolve=False,
        completeness_scan=False)
    assert result['events'] == 1
    assert result['target_fill_reconciled'] == 1
    assert result['pre_copyable'] == 1
    assert result['post_copyable'] == 0
    for name, expected in (
            ('detected.jsonl', 1), ('raw_transactions.jsonl', 1),
            ('books.jsonl', 2), ('receipts.jsonl', 1), ('signals.jsonl', 1)):
        rows = [json.loads(line) for line in (out / name).read_text().splitlines()]
        assert len(rows) == expected, (name, rows)
    assert (out / 'SUMMARY.json').is_file()
    assert (out / 'SHA256SUMS').is_file()


def test_run_probe_writes_shared_raw_transaction_once(tmp_path):
    module = _load_module()
    decoded = _decoded(makers=[
        _order(order_hash='0x' + '01' * 32),
        _order(order_hash='0x' + '02' * 32),
    ])
    decoded['maker_fill_amounts'] = [800_000, 800_000]
    module.decode_match_orders_calldata = lambda _input: decoded

    def rpc(method, params, **_kwargs):
        if method == 'eth_getBlockByNumber' and params[0] == 'pending':
            return _block(tx=_tx())
        if method == 'eth_getTransactionReceipt':
            return None
        raise AssertionError((method, params))

    out = tmp_path / 'probe'
    result = module.run_probe(
        minutes=60, interval=0.0, output_dir=out, max_events=100,
        rpc_call_fn=rpc,
        fetch_book_fn=lambda _token: _book(side='buy', price='.30', size='5'),
        load_token_index_fn=lambda _path: {TOKEN: (COND, 'yes')},
        sleep_fn=lambda _seconds: None,
        clock_fn=lambda: 1_700_000_010.0,
        max_polls=1, min_polls=1, final_resolve=False,
        completeness_scan=False)
    assert result['events'] == 2
    raw_rows = [json.loads(line) for line in
                (out / 'raw_transactions.jsonl').read_text().splitlines()]
    assert len(raw_rows) == 1
    assert len([json.loads(line) for line in
                (out / 'signals.jsonl').read_text().splitlines()]) == 2
    signal = json.loads((out / 'signals.jsonl').read_text().splitlines()[0])
    assert signal['pre_book_fetched_ts'] == pytest.approx(1_700_000_010.0)


def test_scan_target_order_fills_decodes_and_deduplicates_mined_logs():
    module = _load_module()
    log = _fill_log()
    calls = []

    def rpc(method, params, **_kwargs):
        calls.append((method, params))
        assert method == 'eth_getLogs'
        filt = params[0]
        assert filt['address'].lower() == EXCHANGE
        assert filt['topics'][0] == life.ORDER_FILLED_TOPIC
        assert filt['topics'][2].lower().endswith(TARGET[2:])
        return [log, log]

    rows = module.scan_target_order_fills(
        rpc, 100, 101, target=TARGET, exchange=EXCHANGE)
    assert len(rows) == 1
    assert rows[0]['order_hash'] == '0x' + 'aa' * 32
    assert rows[0]['tx'] == '0x' + 'cc' * 32
    assert rows[0]['order_role'] == 'maker'
    assert calls


def test_summarize_pending_coverage_distinguishes_matched_and_missed():
    module = _load_module()
    events = [{'tx': '0x' + 'cc' * 32, 'order_hash': '0x' + 'aa' * 32,
               'role': 'maker'}]
    mined = [
        {'tx': '0x' + 'cc' * 32, 'order_hash': '0x' + 'aa' * 32,
         'order_role': 'maker'},
        {'tx': '0x' + 'dd' * 32, 'order_hash': '0x' + 'bb' * 32,
         'order_role': 'taker'},
    ]
    out = module.summarize_pending_coverage(mined, events)
    assert out['mined_target_orders'] == 2
    assert out['pending_observed'] == 1
    assert out['pending_missed'] == 1
    assert out['pending_coverage_rate'] == pytest.approx(.5)
    assert out['by_role']['maker'] == {
        'mined': 1, 'observed': 1, 'missed': 0}
    assert out['by_role']['taker'] == {
        'mined': 1, 'observed': 0, 'missed': 1}


def test_resolve_mined_event_rejects_order_role_mismatch():
    module = _load_module()
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    event = _event(role='maker')
    receipt = {
        'status': '0x1', 'blockNumber': '0x65', 'transactionIndex': '0x1',
        'logs': [_fill_log(taker=EXCHANGE)],
    }
    out = module.resolve_mined_event(
        event, _tx(), receipt,
        {'number': '0x65', 'timestamp': hex(1_700_000_012)},
        target=TARGET, exchange=EXCHANGE,
        post_book=_book(side='buy', price='.30', size='5'),
        post_detected_ts=1_700_000_014.0)
    assert out['mined_order_reconciled'] is True
    assert out['target_fill_reconciled'] is False


def test_receipt_clock_governs_prebook_verification():
    module = _load_module()
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    event = _event(pre_book_fetched_ts=1_700_000_013.0)
    receipt = {
        'status': '0x1', 'blockNumber': '0x65', 'transactionIndex': '0x1',
        'logs': [_fill_log()],
    }
    out = module.resolve_mined_event(
        event, _tx(), receipt,
        {'number': '0x65', 'timestamp': hex(1_700_000_012)},
        target=TARGET, exchange=EXCHANGE,
        post_book=_book(side='buy', price='.34', size='5'),
        post_detected_ts=1_700_000_014.0)
    # Block timestamps are integer/stale and are descriptive only. The local
    # receipt observation proves the book snapshot was taken before inclusion
    # became visible to us.
    assert out['pre_book_before_mined'] is False
    assert out['pre_book_before_receipt'] is True
    assert out['paired_transition'] == 'pre_only'


def test_prebook_fetched_after_receipt_is_not_verified():
    module = _load_module()
    module.decode_match_orders_calldata = lambda _input: _decoded(makers=[_order()])
    event = _event(pre_book_fetched_ts=1_700_000_015.0)
    receipt = {
        'status': '0x1', 'blockNumber': '0x65', 'transactionIndex': '0x1',
        'logs': [_fill_log()],
    }
    out = module.resolve_mined_event(
        event, _tx(), receipt,
        {'number': '0x65', 'timestamp': hex(1_700_000_012)},
        target=TARGET, exchange=EXCHANGE,
        post_book=_book(side='buy', price='.30', size='5'),
        post_detected_ts=1_700_000_014.0)
    assert out['pre_book_before_receipt'] is False
    assert out['paired_transition'] == 'pre_book_after_inclusion'


def test_summary_excludes_prebook_after_block_from_verified_copyability():
    module = _load_module()
    events = [
        _event(copyable_pre=True, copyable_post=False,
               pre_book_before_mined=False, pre_book_before_receipt=False,
               target_fill_reconciled=True, receipt_ok=True,
               paired_transition='pre_book_after_inclusion'),
        _event(tx='0xdd', order_hash='0xee', role='taker',
               copyable_pre=True, copyable_post=True,
               pre_book_before_mined=True, pre_book_before_receipt=True,
               target_fill_reconciled=True, receipt_ok=True,
               paired_transition='both'),
    ]
    out = module.summarize_events(events, run_meta={
        'started_ts': 1_700_000_000, 'ended_ts': 1_700_000_100,
        'polls': 1, 'errors': [], 'pending_available': True,
    })
    assert out['pre_copyable_detected'] == 2
    assert out['pre_copyable'] == 1
    assert out['pre_book_verified'] == 1
    assert out['paired_events'] == 1
    assert out['paired_transitions'] == {
        'both': 1, 'pre_book_after_inclusion': 1}


def test_summary_requires_prebook_before_receipt_not_only_block_timestamp():
    module = _load_module()
    event = _event(copyable_pre=True, copyable_post=False,
                   pre_book_before_mined=True,
                   pre_book_before_receipt=False,
                   target_fill_reconciled=True, receipt_ok=True,
                   post_book_available=True,
                   paired_transition='pre_book_after_inclusion')
    out = module.summarize_events([event], run_meta={
        'started_ts': 1_700_000_000, 'ended_ts': 1_700_000_100,
        'polls': 1, 'errors': [], 'pending_available': True,
    })
    assert out['pre_copyable_detected'] == 1
    assert out['pre_copyable'] == 0
    assert out['pre_book_verified'] == 0


def test_script_main_guard_follows_all_runtime_definitions():
    text = SCRIPT.read_text()
    guard = text.rindex("if __name__ == '__main__':")
    assert guard > text.index('def run_probe(')
    assert guard > text.index('def scan_target_order_fills(')
