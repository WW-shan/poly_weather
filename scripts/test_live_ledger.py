#!/usr/bin/env python3
"""Regression tests for the append-only live ledger and audit."""
import json
import os
import sys
import tempfile
import threading

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import live
import live_ledger as ll


def test_trade_key_matches_live_detection_key():
    trade = dict(id='trade-1', asset_id='T1', side='BUY', price='0.8',
                 size='5', transaction_hash='0xabc', matched_at=100)
    assert ll.trade_key(trade) == live._trade_key(trade)


def test_open_order_ambiguities_merges_same_token_order_ids(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=1, order_ids=('o1',))
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=2, order_ids=('o2',))

    assert ll.open_order_ambiguities(ledger) == {'T1': ['o1', 'o2']}

    live._clear_ambiguous_order_guard(
        ledger, {'T1'}, cycle=3, order_ids=('o1',))

    assert ll.open_order_ambiguities(ledger) == {'T1': ['o2']}


def test_open_order_ambiguities_keeps_empty_sentinel_after_partial_clear(
        tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    live._record_ambiguous_order_guard(ledger, {'T1'}, cycle=1)
    live._record_ambiguous_order_guard(
        ledger, {'T1'}, cycle=2, order_ids=('o1',))

    live._clear_ambiguous_order_guard(
        ledger, {'T1'}, cycle=3, order_ids=('o1',))

    assert ll.open_order_ambiguities(ledger) == {'T1': []}

    live._clear_ambiguous_order_guard(ledger, {'T1'}, cycle=4)

    assert ll.open_order_ambiguities(ledger) == {}


def test_maker_trade_uses_only_own_wallet_slice():
    from polymarket.models.clob.account import ClobTrade

    wallet = '0x' + 'c' * 40
    other = '0x' + 'd' * 40
    trade = ClobTrade.model_validate({
        'id': 't-maker', 'market': '0x' + 'a' * 64, 'asset_id': '1',
        'owner': wallet, 'maker_address': wallet,
        'taker_order_id': 'taker-o', 'side': 'SELL', 'trader_side': 'MAKER',
        'price': '0.80', 'size': '20', 'outcome': 'No',
        'status': 'CONFIRMED', 'fee_rate_bps': '0', 'bucket_index': 0,
        'transaction_hash': '0xtx', 'match_time': 100, 'last_update': 101,
        'maker_orders': [
            dict(order_id='o-other', asset_id='1', maker_address=other,
                 owner=other, side='BUY', price='0.79',
                 matched_amount='15', outcome='No', fee_rate_bps='0'),
            dict(order_id='o-ours', asset_id='1', maker_address=wallet,
                 owner=wallet, side='BUY', price='0.82',
                 matched_amount='5', outcome='No', fee_rate_bps='0'),
        ],
    })

    own = ll.attribute_own_fill(trade, wallet)

    assert own['side'] == 'BUY'
    assert own['size'] == 5.0
    assert own['price'] == pytest.approx(0.82)
    assert own['maker_order_ids'] == ['o-ours']
    assert own['raw_side'] == 'SELL' and float(own['raw_size']) == 20.0


def test_maker_trade_records_per_order_matched_amounts():
    wallet = '0x' + 'c' * 40
    trade = dict(
        id='t-maker-two', condition_id='0xc', asset_id='YES',
        outcome='Yes', trader_side='MAKER', side='BUY', price='0.50',
        size='20', status='CONFIRMED', matched_at=100,
        maker_orders=[
            dict(order_id='o1', asset_id='NO', outcome='No',
                 maker_address=wallet, owner=wallet, side='BUY',
                 price='0.49', matched_amount='2', fee_rate_bps='0'),
            dict(order_id='o2', asset_id='NO', outcome='No',
                 maker_address=wallet, owner=wallet, side='BUY',
                 price='0.49', matched_amount='3', fee_rate_bps='0'),
        ])

    own = ll.attribute_own_fill(trade, wallet)

    assert own['maker_order_amounts'] == {'o1': 2.0, 'o2': 3.0}


def test_maker_trade_uses_own_outcome_even_when_taker_is_on_the_other_token():
    wallet = '0x' + 'c' * 40
    trade = dict(
        id='t-maker-mint', condition_id='0xc', asset_id='YES',
        outcome='Yes', trader_side='MAKER', side='BUY', price='0.50',
        size='20', status='CONFIRMED', matched_at=100,
        maker_orders=[dict(order_id='o1', asset_id='NO', outcome='No',
                           maker_address=wallet, owner=wallet, side='BUY',
                           price='0.49', matched_amount='5',
                           fee_rate_bps='0')])

    own = ll.attribute_own_fill(trade, wallet)

    assert own['asset_id'] == 'NO'
    assert own['token_id'] == 'NO'
    assert own['outcome'] == 'No'
    assert own['side'] == 'BUY'


def test_maker_trade_with_conflicting_own_assets_fails_closed():
    wallet = '0x' + 'c' * 40
    trade = dict(
        id='t1', condition_id='0xc', asset_id='YES',
        trader_side='MAKER', side='BUY', status='CONFIRMED',
        maker_orders=[
            dict(order_id='o1', asset_id='YES', maker_address=wallet,
                 owner=wallet, side='BUY', price='0.49',
                 matched_amount='5'),
            dict(order_id='o2', asset_id='NO', maker_address=wallet,
                 owner=wallet, side='BUY', price='0.51',
                 matched_amount='5'),
        ])

    with pytest.raises(ValueError, match='conflicting own assets'):
        ll.attribute_own_fill(trade, wallet)


def test_maker_trade_without_own_slice_fails_closed():
    trade = dict(id='t1', trader_side='MAKER', side='SELL', size='20',
                 maker_orders=[dict(maker_address='0xother', owner='0xother',
                                    side='BUY', matched_amount='20',
                                    price='0.8')])
    with pytest.raises(ValueError, match='no maker slice'):
        ll.attribute_own_fill(trade, '0x' + 'c' * 40)


def test_audit_accepts_failed_maker_trade_without_maker_orders(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    failed = dict(
        id='failed-maker', condition_id='0xc', asset_id='T1',
        trader_side='MAKER', side='SELL', price='0.80', size='20',
        status='FAILED', matched_at=100, maker_orders=[])

    result = ll.audit_live(
        ledger, positions=[], trades=[failed], open_orders=[],
        activities=[], managed_tokens={'T1'}, start_ts=0)

    assert result['ok'], result
    assert result['counts']['wallet_trades'] == 1


def test_taker_trade_is_not_rewritten():
    trade = dict(id='t1', trader_side='TAKER', side='BUY', size='5',
                 price='0.8')
    assert ll.attribute_own_fill(trade, '0x' + 'c' * 40) is trade


def test_concurrent_appends_remain_valid_jsonl():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        barrier = threading.Barrier(8)

        def writer(index):
            barrier.wait()
            for row in range(20):
                ledger.append('thread_event', dict(index=index, row=row))

        threads = [threading.Thread(target=writer, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert len(ledger.events()) == 160
        with open(path, 'rb') as fh:
            lines = fh.readlines()
        assert len(lines) == 160
        assert all(json.loads(line)['kind'] == 'thread_event' for line in lines)


def test_append_is_idempotent_and_repairs_partial_tail():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        first = ledger.append('x', {'a': 1}, key=('k', 1))
        second = ledger.append('x', {'a': 2}, key=('k', 1))
        assert first and second is None
        assert len(ledger.events()) == 1

        with open(path, 'ab') as fh:
            fh.write(b'{"partial":')
        repaired = ll.LiveLedger(path, wallet='0xw', profile='p')
        assert len(repaired.events()) == 1
        assert repaired.append('y', {'b': 2}, key=('k', 2))
        with open(path, encoding='utf-8') as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
        assert [row['kind'] for row in rows] == ['x', 'y']


def test_ledger_refuses_wallet_or_profile_mismatch():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        ledger.append('x', {'a': 1})

        try:
            ll.LiveLedger(path, wallet='0xother', profile='p')
        except ValueError as exc:
            assert 'wallet' in str(exc)
        else:
            raise AssertionError('wallet mismatch was accepted')

        try:
            ll.LiveLedger(path, wallet='0xw', profile='other')
        except ValueError as exc:
            assert 'profile' in str(exc)
        else:
            raise AssertionError('profile mismatch was accepted')


@pytest.mark.parametrize('stale_identity,error_field', [
    (dict(wallet='0xother', profile='p'), 'wallet'),
    (dict(wallet='0xw', profile='other'), 'profile'),
])
def test_stale_writer_refuses_append_after_foreign_identity_created_file(
        tmp_path, stale_identity, error_field):
    path = tmp_path / 'ledger.jsonl'
    stale = ll.LiveLedger(path, **stale_identity)
    owner = ll.LiveLedger(path, wallet='0xw', profile='p')
    owner.append('owner_event', dict(ok=True))
    before = path.read_bytes()

    with pytest.raises(ValueError, match=error_field):
        stale.append('foreign_event', dict(ok=False))

    assert path.read_bytes() == before


def test_append_checks_full_file_identity_not_only_the_tail(tmp_path):
    path = tmp_path / 'ledger.jsonl'
    stale = ll.LiveLedger(path, wallet='0xb', profile='p')
    owner = ll.LiveLedger(path, wallet='0xa', profile='p')
    owner.append('owner_event', dict(ok=True))

    foreign_path = tmp_path / 'foreign.jsonl'
    foreign = ll.LiveLedger(foreign_path, wallet='0xb', profile='p')
    foreign.append('foreign_tail_event', dict(ok=True))
    with open(path, 'ab') as fh:
        fh.write(foreign_path.read_bytes())
    before = path.read_bytes()

    # The final row matches the stale writer, but the earlier row does not.
    with pytest.raises(ValueError, match='wallet'):
        stale.append('must_not_append', dict(ok=False))

    assert path.read_bytes() == before


def test_read_only_open_never_truncates_an_in_flight_tail():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        ledger.append('x', {'a': 1}, key=('k', 1))
        with open(path, 'ab') as fh:
            fh.write(b'{"partial":')
        before = os.path.getsize(path)
        with pytest.raises(ValueError, match='newline|tail'):
            ll.LiveLedger(path, wallet='0xw', profile='p', repair=False)
        assert os.path.getsize(path) == before


def test_read_only_open_rejects_a_valid_tail_without_newline():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        ledger.append('x', {'a': 1}, key=('k', 1))
        with open(path, 'rb') as fh:
            raw = fh.read().rstrip(b'\n')
        with open(path, 'wb') as fh:
            fh.write(raw)

        with pytest.raises(ValueError, match='newline'):
            ll.LiveLedger(path, wallet='0xw', profile='p', repair=False)
        with open(path, 'rb') as fh:
            assert fh.read() == raw



def test_append_rejects_a_torn_tail_added_after_construction():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        writer = ll.LiveLedger(path, wallet='0xw', profile='p', repair=False)
        writer.append('x', {'a': 1}, key=('k', 1))
        with open(path, 'ab') as fh:
            fh.write(b'{"partial":')
        before = open(path, 'rb').read()
        with pytest.raises(ValueError, match='newline|tail'):
            writer.append('y', {'b': 2}, key=('k', 2))
        assert open(path, 'rb').read() == before


def test_append_rejects_a_malformed_complete_tail_added_after_construction():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        writer = ll.LiveLedger(path, wallet='0xw', profile='p', repair=False)
        writer.append('x', {'a': 1}, key=('k', 1))
        with open(path, 'ab') as fh:
            fh.write(b'{"not":"an-event"}\n')
        before = open(path, 'rb').read()
        with pytest.raises(ValueError, match='tail|schema|event'):
            writer.append('y', {'b': 2}, key=('k', 2))
        assert open(path, 'rb').read() == before


def test_repairing_no_newline_tail_then_append_is_reloadable():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        ledger.append('x', {'a': 1}, key=('k', 1))
        with open(path, 'rb') as fh:
            raw = fh.read().rstrip(b'\n')
        with open(path, 'wb') as fh:
            fh.write(raw)

        writer = ll.LiveLedger(path, wallet='0xw', profile='p', repair=True)
        assert writer.append('y', {'b': 2}, key=('k', 2))
        reloaded = ll.LiveLedger(path, wallet='0xw', profile='p', repair=False)
        assert [event['kind'] for event in reloaded.events()] == ['x', 'y']
        with open(path, 'rb') as fh:
            assert fh.read().endswith(b'\n')


def test_confirmed_fill_is_deduplicated_and_restart_cursor_is_recovered():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                     size='5', matched_at=1234, status='CONFIRMED')
        event, norm = ledger.record_fill(trade, cycle=1)
        assert event and norm['trade_id'] == 't1'
        assert ledger.record_fill(trade, cycle=2)[0] is None
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(trade)), protected=True,
                 result=1),
            key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)

        pending = dict(id='t2', asset_id='T2', side='BUY', price='0.9',
                       size='5', matched_at=1300, status='MINED')
        ledger.record_pending_trade(pending, cycle=1)
        state = dict(last_trade_ts=0, seen_trade_keys=[])
        summary = ledger.recover_state(state)
        assert summary['ledger_keys'] == 1
        assert state['last_trade_ts'] == 1234
        assert [list(x) for x in [ll.trade_key(trade)]] == state['seen_trade_keys']


def test_recovery_retries_a_fill_whose_protective_cancel_failed():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                     size='5', matched_at=1234, status='CONFIRMED')
        ledger.record_fill(trade, cycle=1)
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(trade)), protected=False,
                 result=-1),
            key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)
        state = dict(last_trade_ts=9999, seen_trade_keys=[
            list(ll.trade_key(trade))])
        summary = ledger.recover_state(state)
        assert summary['unprotected'] == 1
        assert state['last_trade_ts'] <= 1234
        assert state['seen_trade_keys'] == []


def test_recovery_does_not_hold_cursor_on_a_failed_pending_trade():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                     size='5', matched_at=1234, status='MATCHED')
        ledger.record_pending_trade(trade, cycle=1)
        ledger.record_failed_trade(dict(trade, status='FAILED'), cycle=2)
        state = dict(last_trade_ts=2000, seen_trade_keys=[])
        summary = ledger.recover_state(state)
        assert summary['pending'] == 0
        assert state['last_trade_ts'] == 2000


def test_recovery_holds_cursor_for_a_protected_pending_trade():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        pending = dict(id='pending-1', asset_id='T1', side='BUY',
                       price='0.8', size='5', matched_at=1000,
                       status='MATCHED')
        ledger.record_pending_trade(pending, cycle=1)
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(pending)), protected=True,
                 result=1),
            key=('protective_cancel', 1, tuple(ll.trade_key(pending))),
            cycle=1)
        later = dict(id='later-1', asset_id='T2', side='BUY', price='0.9',
                     size='5', matched_at=2000, status='CONFIRMED')
        ledger.record_fill(later, cycle=2)
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(later)), protected=True,
                 result=1),
            key=('protective_cancel', 2, tuple(ll.trade_key(later))),
            cycle=2)

        state = dict(last_trade_ts=2000, seen_trade_keys=[])
        summary = ledger.recover_state(state)

        assert summary['pending'] == 1
        assert state['last_trade_ts'] <= 1000
        assert list(ll.trade_key(pending)) not in state['seen_trade_keys']


def test_restart_books_a_protected_pending_trade_after_it_confirms(tmp_path):
    path = tmp_path / 'ledger.jsonl'
    ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
    pending = dict(
        id='pending-1', condition_id='0xc', asset_id='T1', outcome='Yes',
        side='BUY', price='0.8', size='5', matched_at=100, status='MATCHED')
    ledger.record_pending_trade(pending, cycle=1)
    ledger.append(
        'protective_cancel',
        dict(trade_key=list(ll.trade_key(pending)), protected=True, result=1),
        key=('protective_cancel', 1, tuple(ll.trade_key(pending))), cycle=1)

    later = dict(
        id='later-1', condition_id='0xd', asset_id='T2', outcome='Yes',
        side='BUY', price='0.9', size='5', matched_at=200, status='CONFIRMED')
    ledger.record_fill(later, cycle=2)
    ledger.append(
        'protective_cancel',
        dict(trade_key=list(ll.trade_key(later)), protected=True, result=1),
        key=('protective_cancel', 2, tuple(ll.trade_key(later))), cycle=2)

    class C:
        wallet = '0xw'

        def list_account_trades(self):
            return [dict(pending, status='CONFIRMED'), later]

        def list_open_orders(self, asset_id=None, **kw):
            return []

    restarted = ll.LiveLedger(path, wallet='0xw', profile='p')
    st = dict(
        last_trade_ts=200, seen_trade_keys=[],
        quoted_tokens=['T1', 'T2'],
        tok_pairs={'T1': 'T1_opp', 'T1_opp': 'T1',
                   'T2': 'T2_opp', 'T2_opp': 'T2'})
    restarted.recover_state(st)
    assert st['last_trade_ts'] <= 100

    batch = live.process_fill_batch(C(), st, ledger=restarted, cycle=3)

    assert [trade['id'] for trade in batch['fills']] == ['pending-1']
    confirmed = restarted.events('fill_confirmed')
    assert any(event['data']['trade_key'] == list(ll.trade_key(pending))
               for event in confirmed)


def test_recovery_does_not_hold_cursor_after_pending_trade_confirms(tmp_path):
    path = tmp_path / 'ledger.jsonl'
    ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
    pending = dict(
        id='pending-1', asset_id='T1', side='BUY', price='0.8', size='5',
        matched_at=100, status='MATCHED')
    ledger.record_pending_trade(pending, cycle=1)
    ledger.record_fill(dict(pending, status='CONFIRMED'), cycle=2)
    ledger.append(
        'protective_cancel',
        dict(trade_key=list(ll.trade_key(pending)), protected=True, result=1),
        key=('protective_cancel', 2, tuple(ll.trade_key(pending))), cycle=2)
    later = dict(
        id='later-1', asset_id='T2', side='BUY', price='0.9', size='5',
        matched_at=200, status='CONFIRMED')
    ledger.record_fill(later, cycle=3)
    ledger.append(
        'protective_cancel',
        dict(trade_key=list(ll.trade_key(later)), protected=True, result=1),
        key=('protective_cancel', 3, tuple(ll.trade_key(later))), cycle=3)

    restarted = ll.LiveLedger(path, wallet='0xw', profile='p')
    state = dict(last_trade_ts=0, seen_trade_keys=[])
    summary = restarted.recover_state(state)

    assert summary['pending'] == 0, summary
    assert state['last_trade_ts'] == 200, state


def test_fill_batch_holds_cursor_for_ledger_pending_omitted_from_feed(tmp_path):
    path = tmp_path / 'ledger.jsonl'
    ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
    pending = dict(
        id='pending-1', condition_id='0xc', asset_id='T1', outcome='Yes',
        side='BUY', price='0.8', size='5', matched_at=100, status='MATCHED')
    ledger.record_pending_trade(pending, cycle=1)
    ledger.append(
        'protective_cancel',
        dict(trade_key=list(ll.trade_key(pending)), protected=True, result=1),
        key=('protective_cancel', 1, tuple(ll.trade_key(pending))), cycle=1)
    later = dict(
        id='later-1', condition_id='0xd', asset_id='T2', outcome='Yes',
        side='BUY', price='0.9', size='5', matched_at=200, status='CONFIRMED')

    class C:
        wallet = '0xw'

        def list_account_trades(self):
            return [later]

        def list_open_orders(self, asset_id=None, **kw):
            return []

    st = dict(last_trade_ts=0, seen_trade_keys=[],
              quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T1_opp', 'T1_opp': 'T1',
                         'T2': 'T2_opp', 'T2_opp': 'T2'})
    batch = live.process_fill_batch(C(), st, ledger=ledger, cycle=2)

    assert [trade['id'] for trade in batch['fills']] == ['later-1']
    assert any(list(live._trade_key(trade)) == list(ll.trade_key(pending))
               for trade in batch['pending'])
    assert st['last_trade_ts'] <= 100, st


def test_fill_batch_accepts_an_official_sdk_pending_trade(tmp_path):
    from polymarket.models.clob.account import ClobTrade

    wallet = '0x' + 'c' * 40
    pending = ClobTrade.model_validate({
        'id': 'pending-sdk', 'market': '0x' + 'a' * 64,
        'asset_id': 'T1', 'owner': wallet, 'maker_address': wallet,
        'taker_order_id': 'taker-o', 'side': 'BUY', 'trader_side': 'TAKER',
        'price': '0.80', 'size': '5', 'outcome': 'Yes',
        'status': 'MATCHED', 'fee_rate_bps': '0', 'bucket_index': 0,
        'transaction_hash': '0xtx', 'match_time': 100, 'last_update': 101,
        'maker_orders': [],
    })

    class C:
        def __init__(self):
            self.wallet = wallet

        def list_account_trades(self, **_kw):
            return [pending]

        def list_open_orders(self, asset_id=None, **_kw):
            return []

    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet=wallet,
                           profile='p')
    st = dict(last_trade_ts=0, seen_trade_keys=[],
              quoted_tokens=['T1', 'T2'],
              tok_pairs={'T1': 'T2', 'T2': 'T1'})

    batch = live.process_fill_batch(C(), st, ledger=ledger, cycle=1,
                                    commit=False)

    assert [trade.id for trade in batch['pending']] == ['pending-sdk']


def test_scoped_failed_maker_row_clears_pending_by_trade_key(tmp_path):
    wallet = '0x' + 'c' * 40
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet=wallet,
                           profile='p')
    pending = dict(
        id='failed-maker', condition_id='0xc', asset_id='NO',
        trader_side='MAKER', side='BUY', price='0.8', size='5',
        matched_at=100, status='MATCHED', maker_orders=[])
    ledger.record_pending_trade(pending, cycle=1)
    failed = dict(pending, asset_id='YES', status='FAILED')

    class C:
        def __init__(self):
            self.wallet = wallet

        def list_account_trades(self, **_kw):
            return [failed]

        def list_open_orders(self, asset_id=None, **_kw):
            return []

    st = dict(last_trade_ts=0, seen_trade_keys=[], quoted_tokens=['NO'],
              tok_pairs={})
    batch = live.process_fill_batch(C(), st, ledger=ledger, cycle=2,
                                    commit=False)

    assert batch['pending'] == []
    assert [trade['id'] for trade in batch['failed']] == ['failed-maker']
    assert ll.open_pending_trades(ledger) == []


def test_sell_fill_does_not_require_a_protective_buy_cancel():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        trade = dict(id='s1', asset_id='T1', side='SELL', price='0.7',
                     size='5', matched_at=1234, status='CONFIRMED')
        ledger.record_fill(trade, cycle=1)
        state = dict(last_trade_ts=0, seen_trade_keys=[])
        summary = ledger.recover_state(state)
        assert summary['ledger_keys'] == 1
        assert summary['unprotected'] == 0
        assert state['last_trade_ts'] == 1234
        audit = ll.audit_live(ledger, positions=[], trades=[trade],
                              open_orders=[], activities=[],
                              managed_tokens={'T1'}, start_ts=0)
        assert audit['ok'], audit


def test_audit_blocks_missing_confirmed_trade_and_bad_position():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                     size='5', matched_at=1000, status='CONFIRMED')
        ledger.record_fill(trade, cycle=1)
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(trade)), protected=True,
                 result=1),
            key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)
        ledger.record_position_snapshot([
            dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                 current_size=5, avg_price=0.8, current_value=4.0)], cycle=1)

        good = ll.audit_live(ledger, positions=[
            dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                 current_size=5, avg_price=0.8, current_value=4.0)],
            trades=[trade], open_orders=[], activities=[], managed_tokens={'T1'})
        assert good['ok'], good

        extra = dict(id='t2', asset_id='T1', side='BUY', price='0.8',
                     size='5', matched_at=1001, status='CONFIRMED')
        bad = ll.audit_live(ledger, positions=[
            dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                 current_size=10, avg_price=0.8, current_value=8.0)],
            trades=[trade, extra], open_orders=[], activities=[], managed_tokens={'T1'})
        assert not bad['ok']
        assert any('missing from ledger' in x for x in bad['errors'])


def test_audit_blocks_a_nonconfirmed_trade_booked_as_fill():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                     size='5', matched_at=1000, status='CONFIRMED')
        ledger.record_fill(trade, cycle=1)
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(trade)), protected=True,
                 result=1),
            key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)
        reverted = dict(trade, status='MATCHED')
        result = ll.audit_live(ledger, positions=[], trades=[reverted],
                               open_orders=[], activities=[],
                               managed_tokens={'T1'})
        assert not result['ok']
        assert any('non-confirmed' in x for x in result['errors'])


def test_strict_audit_blocks_ledger_fill_without_account_status(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl',
                           wallet='0xw', profile='p')
    trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                 size='5', matched_at=1000)
    ledger.record_fill(trade, cycle=1)
    ledger.append(
        'protective_cancel',
        dict(trade_key=list(ll.trade_key(trade)), protected=True, result=1),
        key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)
    ledger.record_position_snapshot([], cycle=1)
    wallet_trade = dict(trade, status='CONFIRMED')
    result = ll.audit_live(
        ledger, positions=[], trades=[wallet_trade], open_orders=[],
        activities=[], managed_tokens={'T1'}, start_ts=0, strict=True)
    assert not result['ok']
    assert any('ledger fill' in error.lower() and 'status' in error.lower()
               for error in result['errors']), result


def test_audit_blocks_field_level_fill_mismatch():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        trade = dict(id='t1', asset_id='T1', condition_id='0xc', side='BUY',
                     price='0.8', size='5', matched_at=1000,
                     status='CONFIRMED')
        ledger.record_fill(trade, cycle=1)
        ledger.append(
            'protective_cancel',
            dict(trade_key=list(ll.trade_key(trade)), protected=True,
                 result=1),
            key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)
        ledger.record_position_snapshot([], cycle=1)
        wrong = dict(trade, price='0.81')

        result = ll.audit_live(ledger, positions=[], trades=[wrong],
                               open_orders=[], activities=[],
                               managed_tokens={'T1'}, start_ts=0)

        assert not result['ok'], result
        assert any('price mismatch' in x for x in result['errors']), result


def test_audit_attributes_maker_trade_before_ledger_comparison():
    wallet = '0x' + 'c' * 40
    raw = dict(
        id='t-maker', condition_id='0xc', asset_id='T1', outcome='No',
        trader_side='MAKER', side='SELL', price='0.80', size='20',
        status='CONFIRMED', matched_at=1000, transaction_hash='0xtx',
        maker_orders=[dict(order_id='o1', asset_id='T1', outcome='No',
                           maker_address=wallet, owner=wallet, side='BUY',
                           price='0.82', matched_amount='5',
                           fee_rate_bps='0')])
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet=wallet, profile='p')
        own = ll.attribute_own_fill(raw, wallet)
        ledger.record_fill(own, cycle=1)
        ledger.append('protective_cancel', dict(
            trade_key=list(ll.trade_key(own)), protected=True, result=1),
            key=('protective_cancel', 1, tuple(ll.trade_key(own))), cycle=1)
        ledger.record_position_snapshot([
            dict(asset_id='T1', condition_id='0xc', outcome='No',
                 current_size=5, avg_price=0.82, current_value=4.1)],
            cycle=1)

        result = ll.audit_live(
            ledger, positions=[dict(asset_id='T1', condition_id='0xc',
                                    outcome='No', current_size=5,
                                    avg_price=0.82, current_value=4.1)],
            trades=[raw], open_orders=[], activities=[],
            managed_tokens={'T1'}, start_ts=0)

        assert result['ok'], result


def test_ledger_order_cancel_and_tx_events():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5)
        ledger.record_order_intent(intent, cycle=1)
        accepted = dict(ok=True, order_id='o1', status='live', trade_ids=(),
                        transactions_hashes=())
        ledger.record_order_result(intent, accepted, cycle=1)
        ledger.record_cancel_request(['o1'], cycle=1)
        ledger.record_cancel_result(['o1'], ['o1'], {}, cycle=1)
        ledger.record_transaction('merge_confirmed', condition_id='0xc',
                                  tx_hash='0xt', amount=5, cycle=1)
        assert [e['kind'] for e in ledger.events()] == [
            'order_intent', 'order_accepted', 'cancel_requested',
            'cancel_result', 'merge_confirmed']


class _Book:
    def __init__(self, bid=0.81, tick=0.01, min_size=1):
        self.bids = [dict(price=bid, size=100)]
        self.asks = [dict(price=bid + tick, size=100)]
        self.tick_size = tick
        self.min_order_size = min_size


class _Order:
    def __init__(self, oid='o1', condition_id='0xc', asset_id='T1',
                 price=0.8, size=5.0):
        self.id = oid
        self.condition_id = condition_id
        self.asset_id = asset_id
        self.price = price
        self.original_size = size
        self.size_matched = 0.0
        self.side = 'BUY'
        self.status = 'live'


class _Accepted:
    ok = True

    def __init__(self, oid='o1', trade_ids=(), tx=()):
        self.order_id = oid
        self.status = 'live'
        self.trade_ids = tuple(trade_ids)
        self.transactions_hashes = tuple(tx)


class _FlattenClient:
    wallet = '0xw'

    def __init__(self, positions, open_orders=None, cancel_ok=True, book=None):
        self.positions = list(positions)
        # Pre-operation cancellation now fails closed on an empty listing.  The
        # ordinary sell tests therefore start with one attributable order that
        # the pre-flatten cancel can verify and remove.
        self.open_orders = (list(open_orders) if open_orders is not None else
                            [_Order(oid='precancel', condition_id='0xc',
                                    asset_id='T1')])
        self.cancel_ok = cancel_ok
        self.book = book or _Book()
        self.calls = []

    def list_positions(self, **kw):
        return list(self.positions)

    def list_open_orders(self):
        return list(self.open_orders)

    def cancel_orders(self, *, order_ids):
        self.calls.append(('cancel', list(order_ids)))
        if self.cancel_ok:
            wanted = {str(x) for x in order_ids}
            self.open_orders = [o for o in self.open_orders
                                if str(o.id) not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})
        return dict(canceled=(), not_canceled={x: 'refused' for x in order_ids})

    def get_order_book(self, *, asset_id):
        return self.book

    def place_market_order(self, **kw):
        self.calls.append(('sell', kw))
        self.positions = []
        return _Accepted('sell1', ('tr1',), ('0xsubmitted',))

    def wait_for_order_fill_settlement(self, order, *, timeout_s=60.0):
        self.calls.append(('wait', order.order_id, timeout_s))
        return ('0xconfirmed',)

    def list_account_trades(self):
        return [dict(id='tr1', asset_id='T1', condition_id='0xc', side='SELL',
                     price='0.79', size='10', matched_at=2000,
                     status='CONFIRMED')]


def test_reconcile_records_order_and_cancel_evidence():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class C:
            def __init__(self):
                self.calls = []
                self.open_orders = [_Order(oid='stale', price=0.7)]

            def list_open_orders(self):
                return list(self.open_orders)

            def cancel_orders(self, *, order_ids):
                self.calls.append(('cancel', list(order_ids)))
                wanted = {str(x) for x in order_ids}
                self.open_orders = [o for o in self.open_orders
                                    if str(o.id) not in wanted]
                return dict(canceled=tuple(order_ids), not_canceled={})

            def place_limit_order(self, **kw):
                self.calls.append(('place', kw))
                return _Accepted('new1')

        c = C()
        intents = [dict(token='T1', cond='0xc', leg='no', price=0.8,
                        size=5.0, tick=0.01)]
        assert live.reconcile(c, intents, True, managed={'T1'},
                              ledger=ledger, cycle=3) == 1
        kinds = [e['kind'] for e in ledger.events()]
        assert 'cancel_requested' in kinds and 'cancel_result' in kinds
        assert kinds[-2:] == ['order_intent', 'order_accepted'], kinds
        assert c.calls == [('cancel', ['stale']),
                           ('place', dict(asset_id='T1', price=0.8, size=5.0,
                                          side='BUY', post_only=True))]


def test_reconcile_blocks_when_ledger_accepted_order_is_not_visible(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5.0)
    ledger.record_order_intent(intent, cycle=1)
    ledger.record_order_result(
        intent, dict(ok=True, order_id='accepted-1', status='live',
                     trade_ids=(), transactions_hashes=()), cycle=1)

    class C:
        def __init__(self):
            self.placed = []

        def list_open_orders(self):
            return []

        def place_limit_order(self, **kw):
            self.placed.append(kw)
            return _Accepted('duplicate')

    client = C()
    assert live.reconcile(
        client, [intent], True, managed={'T1'}, ledger=ledger,
        cycle=2) == 0
    assert client.placed == [], client.placed


def test_reconcile_blocks_an_unresolved_inflight_intent(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5.0)
    ledger.record_order_intent(intent, cycle=1, inflight_id='inflight-1')

    class C:
        def list_open_orders(self):
            return []

        def place_limit_order(self, **_kw):
            raise AssertionError('unresolved inflight order must block placement')

    assert live.reconcile(
        C(), [intent], True, managed={'T1'}, ledger=ledger, cycle=2) == 0


def test_reconcile_resolves_a_terminal_accepted_order_via_get_order(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5.0)
    ledger.record_order_intent(intent, cycle=1, inflight_id='inflight-1')
    ledger.record_order_result(
        intent, dict(ok=True, order_id='accepted-1', status='live',
                     trade_ids=(), transactions_hashes=()), cycle=1,
        inflight_id='inflight-1')

    class C:
        def list_open_orders(self):
            return []

        def get_order(self, *, order_id):
            assert order_id == 'accepted-1'
            return dict(order_id=order_id, asset_id='T1', status='filled',
                        original_size=5, size_matched=5)

    assert live.reconcile(
        C(), [], True, managed={'T1'}, ledger=ledger, cycle=2) == 0
    assert ledger.events('order_terminal')[-1]['data']['order_id'] == 'accepted-1'


def test_reconcile_uses_get_order_to_count_an_accepted_live_order(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5.0)
    ledger.record_order_intent(intent, cycle=1, inflight_id='inflight-1')
    ledger.record_order_result(
        intent, dict(ok=True, order_id='accepted-1', status='live',
                     trade_ids=(), transactions_hashes=()), cycle=1,
        inflight_id='inflight-1')

    class C:
        def list_open_orders(self):
            return []

        def get_order(self, *, order_id):
            return dict(id=order_id, asset_id='T1', condition_id='0xc',
                        side='BUY', price=0.8, original_size=5,
                        size_matched=0, status='live')

        def place_limit_order(self, **_kw):
            raise AssertionError('the live accepted order must be counted')

    assert live.reconcile(
        C(), [intent], True, managed={'T1'}, ledger=ledger,
        cycle=2) == 0


def test_fully_filled_maker_order_is_terminal_without_get_order(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5.0)
    ledger.record_order_intent(intent, cycle=1, inflight_id='inflight-1')
    ledger.record_order_result(
        intent, dict(ok=True, order_id='accepted-1', status='live',
                     trade_ids=(), transactions_hashes=()), cycle=1,
        inflight_id='inflight-1')
    ledger.record_fill(dict(
        id='fill-1', condition_id='0xc', asset_id='T1', side='BUY',
        trader_side='MAKER', price=0.8, size=5.0, matched_at=100,
        status='CONFIRMED', maker_order_ids=['accepted-1'],
        maker_order_amounts={'accepted-1': 5.0}), cycle=2)

    class C:
        def list_open_orders(self):
            return []

        def get_order(self, **_kw):
            raise AssertionError('full maker fill must not need get_order')

    assert live.reconcile(
        C(), [], True, managed={'T1'}, ledger=ledger, cycle=3) == 0


def test_placement_records_durable_inflight_identity(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')

    class C:
        def create_limit_order(self, **kw):
            return ('signed', kw)

        def post_orders(self, _orders):
            return [_Accepted('accepted-1')]

    intent = dict(cond='0xc', token='T1', leg='no', price=0.8, size=5.0)
    live._place_order_intents(C(), [(intent, 5.0)], ledger=ledger, cycle=1)
    intents = ledger.events('order_intent')
    accepted = ledger.events('order_accepted')
    assert len(intents) == 1 and len(accepted) == 1
    inflight_id = intents[0]['data'].get('inflight_id')
    assert inflight_id
    assert accepted[0]['data'].get('inflight_id') == inflight_id


def test_ambiguous_batch_is_cancelled_before_retry():
    class C:
        def __init__(self):
            self.orders = []
            self.calls = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel', list(order_ids)))
            wanted = set(order_ids)
            self.orders = [o for o in self.orders if o['id'] not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

        def create_limit_order(self, **kw):
            return object()

        def post_orders(self, _signed):
            self.orders.append(dict(id='maybe-accepted', asset_id='T1',
                                    condition_id='0xc', side='BUY'))
            raise TimeoutError('response lost')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        client = C()
        intents = [dict(token='T1', cond='0xc', leg='no', price=0.8,
                        size=5.0, tick=0.01)]
        assert live.reconcile(client, intents, True, managed={'T1'},
                              ledger=ledger, cycle=4) == 0
        assert client.orders == []
        assert client.calls == [('cancel', ['maybe-accepted'])]
        assert ledger.events('order_batch_error')
        assert ledger.events('cancel_result')[-1]['data']['order_ids'] == [
            'maybe-accepted']


def test_ambiguous_batch_cleanup_runs_when_error_ledger_append_fails():
    """A lost batch response must be cancelled even if the error cannot be logged.

    The exchange may have accepted the batch.  A ledger write failure while
    recording that ambiguity must never skip the cleanup cancel; after cleanup
    the cycle still has to fail closed because the evidence is missing.
    """
    class C:
        def __init__(self):
            self.orders = []
            self.calls = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel', list(order_ids)))
            wanted = set(order_ids)
            self.orders = [o for o in self.orders if o['id'] not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

        def create_limit_order(self, **kw):
            return object()

        def post_orders(self, _signed):
            self.orders.append(dict(id='maybe-accepted', asset_id='T1',
                                    condition_id='0xc', side='BUY'))
            raise TimeoutError('response lost')

    class BadLedger:
        def record_order_intent(self, *a, **k):
            return None

        def append(self, *a, **k):
            raise OSError('ledger disk full')

        def record_cancel_request(self, *a, **k):
            raise OSError('ledger disk full')

        def record_cancel_result(self, *a, **k):
            raise OSError('ledger disk full')

    client = C()
    intents = [dict(token='T1', cond='0xc', leg='no', price=0.8,
                    size=5.0, tick=0.01)]
    try:
        live.reconcile(client, intents, True, managed={'T1'},
                       ledger=BadLedger(), cycle=6)
    except RuntimeError as exc:
        assert 'cleanup' in str(exc).lower(), exc
    else:
        raise AssertionError('missing ledger evidence did not fail closed')
    assert client.orders == [], client.orders
    assert client.calls == [('cancel', ['maybe-accepted'])], client.calls


def test_ambiguous_single_order_is_cancelled_before_retry():
    """The single-order fallback has the same ambiguous-send hazard as batch."""
    class C:
        def __init__(self):
            self.orders = []
            self.calls = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.calls.append(('cancel', list(order_ids)))
            wanted = set(order_ids)
            self.orders = [o for o in self.orders if o['id'] not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

        def place_limit_order(self, **kw):
            self.orders.append(dict(id='maybe-accepted', asset_id='T1',
                                    condition_id='0xc', side='BUY'))
            raise TimeoutError('response lost')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        client = C()
        intents = [dict(token='T1', cond='0xc', leg='no', price=0.8,
                        size=5.0, tick=0.01)]
        assert live.reconcile(client, intents, True, managed={'T1'},
                              ledger=ledger, cycle=7) == 0
        assert client.orders == [], client.orders
        assert client.calls == [('cancel', ['maybe-accepted'])], client.calls


def test_ambiguous_batch_cleanup_failure_blocks_placement():
    class Order:
        id = 'maybe-accepted'
        asset_id = 'T1'
        condition_id = '0xc'
        side = 'BUY'

    class C:
        def __init__(self):
            self.orders = []

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            return dict(canceled=(), not_canceled={
                str(x): 'refused' for x in order_ids})

        def create_limit_order(self, **kw):
            return object()

        def post_orders(self, _signed):
            self.orders.append(Order())
            raise TimeoutError('response lost')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        intents = [dict(token='T1', cond='0xc', leg='no', price=0.8,
                        size=5.0, tick=0.01)]
        try:
            live.reconcile(C(), intents, True, managed={'T1'},
                           ledger=ledger, cycle=5)
        except RuntimeError as exc:
            assert 'cleanup was not confirmed' in str(exc)
        else:
            raise AssertionError('failed ambiguous-batch cleanup was ignored')


def test_flatten_cancels_then_sells_with_floor_and_ledger():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        orders = [_Order(oid='o1', condition_id='0xc', asset_id='T1')]
        client = _FlattenClient(positions, orders)
        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)
        assert result['ok'], result
        assert [x[0] for x in client.calls[:2]] == ['cancel', 'sell']
        sell = client.calls[1][1]
        assert sell['side'] == 'SELL' and sell['shares'] == 10
        assert float(sell['min_price']) == 0.79, sell
        kinds = [e['kind'] for e in ledger.events()]
        assert 'cancel_result' in kinds
        assert 'sell_settled' in kinds
        assert 'fill_confirmed' in kinds
        assert 'sell_realized' in kinds
        assert 'flatten_reconciled' in kinds
        snapshot = ledger.latest('position_snapshot')
        assert snapshot and snapshot['data']['phase'] == 'post_flatten'
        assert snapshot['data']['positions'] == []
        sold = ledger.latest('sell_realized')['data']
        assert sold['shares'] == 10.0
        assert abs(sold['pnl'] + 0.1) < 1e-9


def test_flatten_floors_share_precision_and_price_to_tick():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10.009, avg_price=0.8,
                          total_cost_usdc=8.0072)]
        client = _FlattenClient(positions, book=_Book(bid=0.815))

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            min_price=0.805, ledger=ledger, cycle=1)

        assert result['ok'], result
        sell = next(call[1] for call in client.calls if call[0] == 'sell')
        assert sell['shares'] == 10.0
        assert sell['min_price'] == '0.81'
        sold = ledger.latest('sell_realized')['data']
        assert sold['shares'] == 10.0


def test_flatten_reports_unsellable_dust_without_false_failure():
    class DustClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.positions = [dict(
                asset_id='T1', condition_id='0xc', outcome='No',
                current_size=0.009, avg_price=0.8)]
            return _Accepted('sell1', ('tr1',), ('0xsubmitted',))

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10.009, avg_price=0.8)]
        client = DustClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'], result
        assert result['remaining'] == {'T1': 0.0}
        assert result['dust_remaining'] == {'T1': 0.009}
        assert any('dust below' in warning for warning in result['warnings'])


def test_open_sell_settlements_tracks_pending_until_terminal_event():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction(
            'sell_settlement_pending', condition_id='0xc', amount=10,
            cycle=1, error='not confirmed', extra={'order_id': 'o1'})

        pending = ll.open_sell_settlements(ledger)
        assert len(pending) == 1, pending
        assert pending[0]['extra']['order_id'] == 'o1'

        ledger.record_transaction(
            'sell_settled', condition_id='0xc', tx_hash='0xt', amount=10,
            cycle=2, extra={'order_id': 'o1'})
        assert ll.open_sell_settlements(ledger) == []


def test_open_fill_signal_guards_clears_on_explicit_clear_event():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        signal = dict(kind='order', signal_id='o1', asset_id='T1',
                      side='BUY', size=5, price=0.8, status='MATCHED')
        ledger.append('fill_signal_guard', dict(signals=[signal]), cycle=1)
        assert ll.open_fill_signal_guards(ledger) == [signal]

        ledger.append('fill_signal_guard_cleared', dict(signals=[signal]),
                      cycle=2)
        assert ll.open_fill_signal_guards(ledger) == []


def test_flatten_does_not_report_success_when_sell_settlement_is_pending():
    class PendingSettlementClient(_FlattenClient):
        def wait_for_order_fill_settlement(self, order, *, timeout_s=60.0):
            raise TimeoutError('settlement still pending')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = PendingSettlementClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'] is False
        assert any('settlement is not confirmed' in error
                   for error in result['errors'])
        assert ledger.events('sell_settlement_pending')


def test_flatten_does_not_report_success_when_sell_trade_failed():
    class FailedTradeClient(_FlattenClient):
        def list_account_trades(self):
            return [dict(id='tr1', asset_id='T1', condition_id='0xc',
                         side='SELL', price='0.79', size='10',
                         matched_at=2000, status='FAILED')]

        def wait_for_order_fill_settlement(self, order, *, timeout_s=60.0):
            return ()

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = FailedTradeClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'] is False
        assert result['sold'][0]['trade_lookup']['failed'] == ['tr1']
        assert ledger.events('trade_failed')


def test_flatten_cleans_up_a_sell_whose_submission_outcome_is_unknown():
    class UnknownSellClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.open_orders.append(_Order(
                oid='ambiguous-sell', condition_id='0xc', asset_id='T1'))
            raise TimeoutError('response lost after submit')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = UnknownSellClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'] is False
        assert not client.open_orders
        assert any(call[0] == 'cancel' and 'ambiguous-sell' in call[1]
                   for call in client.calls)
        assert ledger.events('sell_pending')
        assert not ledger.events('sell_failed')
        assert result['pending'][0]['asset_id'] == 'T1'
        assert any('outcome unknown' in error for error in result['errors'])


def test_flatten_cleans_up_ambiguous_sell_when_submission_ledger_write_fails():
    class BadPendingLedger(ll.LiveLedger):
        def record_transaction(self, kind, *args, **kwargs):
            if kind == 'sell_pending':
                raise OSError('ledger disk full')
            return super().record_transaction(kind, *args, **kwargs)

    class UnknownSellClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.open_orders.append(_Order(
                oid='ambiguous-sell', condition_id='0xc', asset_id='T1'))
            raise TimeoutError('response lost after submit')

    with tempfile.TemporaryDirectory() as td:
        ledger = BadPendingLedger(os.path.join(td, 'ledger.jsonl'),
                                  wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = UnknownSellClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1, state={})

        assert result['ok'] is False
        assert not client.open_orders
        assert any(call[0] == 'cancel' and 'ambiguous-sell' in call[1]
                   for call in client.calls), client.calls
        assert any('outcome unknown' in error for error in result['errors'])


def test_flatten_cleans_up_accepted_sell_when_result_ledger_write_fails():
    class BadResultLedger(ll.LiveLedger):
        def record_order_result(self, intent, response, *, cycle=None):
            raise OSError('ledger disk full')

    class AcceptedSellClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.open_orders.append(_Order(
                oid='accepted-sell', condition_id='0xc', asset_id='T1'))
            return _Accepted('accepted-sell', ('tr1',), ('0xsubmitted',))

    with tempfile.TemporaryDirectory() as td:
        ledger = BadResultLedger(os.path.join(td, 'ledger.jsonl'),
                                 wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = AcceptedSellClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1, state={})

        assert result['ok'] is False
        assert not client.open_orders
        assert any(call[0] == 'cancel' and 'accepted-sell' in call[1]
                   for call in client.calls), client.calls
        assert any('could not be durably recorded' in error
                   for error in result['errors']), result


def test_flatten_cleans_up_sell_when_trade_id_ledger_write_fails():
    class BadFillLedger(ll.LiveLedger):
        def record_fill(self, trade, *, cycle=None, status='CONFIRMED'):
            raise OSError('ledger disk full')

    class AcceptedSellClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.open_orders.append(_Order(
                oid='accepted-sell', condition_id='0xc', asset_id='T1'))
            return _Accepted('accepted-sell', ('tr1',), ('0xsubmitted',))

    with tempfile.TemporaryDirectory() as td:
        ledger = BadFillLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = AcceptedSellClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1, state={})

        assert result['ok'] is False
        assert not client.open_orders
        assert any(call[0] == 'cancel' and 'accepted-sell' in call[1]
                   for call in client.calls), client.calls
        assert any('trade ledger reconciliation failed' in error
                   for error in result['errors']), result


def test_flatten_guards_accepted_sell_without_trade_ids():
    class NoTradeIdsClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.open_orders.append(_Order(
                oid='sell-no-ids', condition_id='0xc', asset_id='T1'))
            return _Accepted('sell-no-ids', (), ())

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = NoTradeIdsClient(positions)
        state = {}

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1, state=state)

        assert result['ok'] is False, result
        assert not client.open_orders, client.open_orders
        assert any(call[0] == 'cancel' and 'sell-no-ids' in call[1]
                   for call in client.calls), client.calls
        assert result['pending'][0]['order_id'] == 'sell-no-ids', result
        assert ledger.events('sell_settlement_pending')
        assert any('no trade ids' in error for error in result['errors'])


def test_flatten_ambiguous_empty_listing_preserves_state_guard():
    class NoVisibleAmbiguousSellClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            raise TimeoutError('response lost after submit')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = NoVisibleAmbiguousSellClient(positions)
        state = {}

        try:
            result = live.flatten_positions(
                client, conditions=['0xc'], dry=False, slippage=0.02,
                ledger=ledger, cycle=1, state=state)
        except AttributeError as exc:
            raise AssertionError('flatten state parameter was shadowed') from exc

        assert result['ok'] is False
        assert state['_ambiguous_order_guards'] == {'T1': []}
        assert ledger.events('ambiguous_order_guard')


def test_flatten_records_a_pre_submit_sell_rejection_as_failed():
    from polymarket.errors import InsufficientLiquidityError

    class RejectedSellClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            raise InsufficientLiquidityError('no executable bid')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = RejectedSellClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'] is False
        assert ledger.events('sell_failed')
        assert not ledger.events('sell_pending')
        assert not any(call[0] == 'cancel' for call in client.calls[1:])


def test_flatten_records_a_terminal_sell_settlement_failure():
    from polymarket.errors import TransactionFailedError

    class TerminalSettlementClient(_FlattenClient):
        def wait_for_order_fill_settlement(self, order, *, timeout_s=60.0):
            raise TransactionFailedError('on-chain settlement reverted')

        def list_account_trades(self):
            return [dict(id='tr1', asset_id='T1', condition_id='0xc',
                         side='SELL', price='0.79', size='10',
                         matched_at=2000, status='FAILED')]

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = TerminalSettlementClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'] is False
        assert ledger.events('sell_settlement_failed')
        assert not ledger.events('sell_settlement_pending')
        assert ledger.events('trade_failed')


def test_flatten_aggregates_duplicate_position_rows_before_selling():
    class AggregateClient(_FlattenClient):
        def place_market_order(self, **kw):
            self.calls.append(('sell', kw))
            self.positions = []
            return _Accepted('sell1', ('tr1',), ('0xsubmitted',))

        def list_account_trades(self):
            shares = next(call[1]['shares'] for call in self.calls
                          if call[0] == 'sell')
            return [dict(id='tr1', asset_id='T1', condition_id='0xc',
                         side='SELL', price='0.79', size=str(shares),
                         matched_at=2000, status='CONFIRMED')]

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [
            dict(asset_id='T1', condition_id='0xc', outcome='No',
                 current_size=4, avg_price=0.8, total_cost_usdc=3.2),
            dict(asset_id='T1', condition_id='0xc', outcome='No',
                 current_size=6, avg_price=0.8, total_cost_usdc=4.8),
        ]
        client = AggregateClient(positions)

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, slippage=0.02,
            ledger=ledger, cycle=1)

        assert result['ok'], result
        sells = [call[1] for call in client.calls if call[0] == 'sell']
        assert len(sells) == 1 and sells[0]['shares'] == 10.0


def test_flatten_aborts_without_sell_when_precancel_is_refused():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        orders = [_Order(oid='o1', condition_id='0xc', asset_id='T1')]
        client = _FlattenClient(positions, orders, cancel_ok=False)
        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, ledger=ledger, cycle=1)
        assert not result['ok']
        assert not any(x[0] == 'sell' for x in client.calls), client.calls
        assert any(e['kind'] == 'flatten_aborted' for e in ledger.events())


def test_flatten_aborts_without_sell_when_open_order_listing_is_empty():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = _FlattenClient(positions, open_orders=[])
        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, ledger=ledger, cycle=1)
        assert not result['ok']
        assert not any(x[0] == 'sell' for x in client.calls), client.calls
        assert any(e['kind'] == 'flatten_aborted' for e in ledger.events())


def test_flatten_aborts_when_open_position_listing_is_empty():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        client = _FlattenClient([], open_orders=[
            _Order(oid='precancel', condition_id='0xc', asset_id='T1')])
        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, ledger=ledger, cycle=1)
        assert not result['ok'], result
        assert not any(x[0] == 'sell' for x in client.calls), client.calls
        assert 'empty' in result['errors'][0].lower(), result


def test_audit_blocks_unexplained_position_disappearance():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_position_snapshot([
            dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                 current_size=5, avg_price=0.8, current_value=4.0)], cycle=1)
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=[],
            managed_tokens={'T1'}, start_ts=0)
        assert not result['ok'], result
        assert any('position changed since last ledger snapshot' in error
                   for error in result['errors']), result


def test_position_snapshot_guard_allows_a_confirmed_sell_fill(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    snapshot = ledger.record_position_snapshot([
        dict(asset_id='T1', condition_id='0xc', outcome='Yes',
             current_size=5, avg_price=0.8)], cycle=1)
    ledger.record_fill(dict(
        id='sell-fill', condition_id='0xc', asset_id='T1', side='SELL',
        price=0.8, size=5, matched_at=100, status='CONFIRMED'), cycle=2)
    assert live.position_snapshot_guard(
        snapshot, [], tokens={'T1'}, ledger=ledger) is None


def test_flatten_aborts_when_an_ambiguity_guard_is_unresolved():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        live._record_ambiguous_order_guard(
            ledger, {'T1'}, cycle=1, order_ids=('guarded-order',))
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = _FlattenClient(positions)
        state = {}

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=False, ledger=ledger, cycle=2,
            state=state)

        assert result['ok'] is False, result
        assert not any(call[0] == 'sell' for call in client.calls), client.calls
        assert state['_ambiguous_order_guards'] == {
            'T1': ['guarded-order']}, state
        assert ll.open_order_ambiguities(ledger) == {
            'T1': ['guarded-order']}


def test_flatten_dry_run_does_not_cancel_an_ambiguity_guard():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        live._record_ambiguous_order_guard(
            ledger, {'T1'}, cycle=1, order_ids=('guarded-order',))
        positions = [dict(asset_id='T1', condition_id='0xc', outcome='No',
                          current_size=10, avg_price=0.8)]
        client = _FlattenClient(
            positions, [_Order(oid='guarded-order', condition_id='0xc',
                               asset_id='T1')])

        result = live.flatten_positions(
            client, conditions=['0xc'], dry=True, ledger=ledger, cycle=2,
            state={})

        assert result['dry'] is True, result
        assert not any(call[0] == 'cancel' for call in client.calls), client.calls
        assert ll.open_order_ambiguities(ledger) == {
            'T1': ['guarded-order']}


def test_fake_exchange_buy_place_fill_sell_and_audit_cycle():
    """Exercise the live BUY -> fill -> SELL path through the real helpers."""
    cond = '0x' + 'b' * 64
    yes, no = 'YES', 'NO'

    class Signed:
        pass

    class Client:
        wallet = '0xw'

        def __init__(self):
            self.orders = []
            self.positions = []
            self.trades = []
            self.activities = []
            self.collateral = 1_000_000

        def list_open_orders(self, asset_id=None):
            return [o for o in self.orders
                    if asset_id is None or o.get('asset_id') == asset_id]

        def cancel_orders(self, *, order_ids):
            wanted = set(order_ids)
            self.orders = [o for o in self.orders if o['id'] not in wanted]
            return dict(canceled=tuple(order_ids), not_canceled={})

        def create_limit_order(self, **kw):
            return Signed()

        def post_orders(self, signed_orders):
            rows = []
            for idx, _signed in enumerate(signed_orders):
                oid = f'o{len(self.orders) + idx + 1}'
                self.orders.append(dict(
                    id=oid, asset_id=no, condition_id=cond,
                    side='BUY', price=0.8, original_size=5.0,
                    size_matched=0.0))
                rows.append(_Accepted(oid))
            return rows

        def list_positions(self, **kw):
            if kw.get('status') in ('OPEN', 'MERGEABLE'):
                return list(self.positions)
            return []

        def list_account_trades(self):
            return list(self.trades)

        def list_activity(self, **kw):
            return list(self.activities)

        def get_balance_allowance(self, *, asset_type):
            return dict(balance=self.collateral)

        def get_order_book(self, *, asset_id):
            return _Book(bid=0.79, tick=0.01, min_size=5)

        def place_market_order(self, **kw):
            self.positions = []
            self.trades.append(dict(
                id='sell1', asset_id=no, condition_id=cond,
                side='SELL', price='0.78', size='5', matched_at=200,
                status='CONFIRMED', tx_hash='0xconfirmed'))
            return _Accepted('sell-order', ('sell1',), ('0xsubmitted',))

        def wait_for_order_fill_settlement(self, order, *, timeout_s=60.0):
            return ('0xconfirmed',)

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        client = Client()
        st = dict(cycle=0, quoted_tokens=[yes, no],
                  tok_pairs={yes: no, no: yes}, _books_last={}, _end={})
        intent = dict(token=no, cond=cond, leg='no', price=0.8, size=5.0,
                      tick=0.01)
        assert live.reconcile(client, [intent], True, managed={no},
                              ledger=ledger, cycle=1) == 1
        assert client.orders and ledger.events('order_accepted')

        # The exchange fills the maker BUY.
        client.orders = [dict(
            id='opp', asset_id=yes, condition_id=cond, side='BUY', price=0.2,
            original_size=5.0, size_matched=0.0)]
        client.positions = [dict(asset_id=no, condition_id=cond,
                                 outcome='No', current_size=5.0,
                                 avg_price=0.8, total_cost_usdc=4.0)]
        client.trades = [dict(
            id='buy1', asset_id=no, condition_id=cond, side='BUY',
            price='0.8', size='5', matched_at=100, status='CONFIRMED')]
        batch = live.process_fill_batch(
            client, st, tok={cond: (yes, no)}, ledger=ledger, cycle=2,
            pair_cap=0.97)
        assert len(batch['fills']) == 1 and batch['protected']
        assert ledger.events('fill_confirmed')

        client.orders = [dict(
            id='pre-flatten', asset_id=no, condition_id=cond, side='BUY',
            price=0.7, original_size=5.0, size_matched=0.0,
            status='LIVE', created_at=150)]

        result = live.flatten_positions(
            client, conditions=[cond], dry=False, slippage=0.02,
            ledger=ledger, cycle=3)
        assert result['ok'], result
        assert ledger.events('sell_realized')
        snapshot = ledger.latest('position_snapshot')
        assert snapshot['data']['phase'] == 'post_flatten'
        assert snapshot['data']['positions'] == []

        audit = live.audit_live_account(client, ledger, st, cycle=4)
        # `pre-flatten` is an unowned order on a shared wallet.  Flatten must
        # not cancel it, and audit must report it instead of silently claiming
        # the account is clean.
        assert not audit['ok'], audit
        assert any('open order not found in ledger' in error
                   for error in audit['errors']), audit


class _Handle:
    def __init__(self, tx):
        self.transaction_hash = tx

    def wait(self):
        return dict(transaction_hash=self.transaction_hash + '-confirmed')


def test_merge_and_redeem_record_intent_submit_confirm():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class MergeClient:
            wallet = '0xw'

            def list_positions(self, **kw):
                return [dict(condition_id='0xabc')]

            def merge_multiple_positions(self, *, positions):
                return _Handle('0xmerge')

        inv = {'0xabc': dict(yes=5.0, no=5.0, yes_cost=3.8, no_cost=4.0)}
        assert live.merge_complete_sets(
            MergeClient(), inv, ledger=ledger, cycle=1) == 1
        kinds = [e['kind'] for e in ledger.events()]
        assert 'merge_intent' in kinds
        assert 'merge_submitted' in kinds
        assert 'merge_confirmed' in kinds

        class RedeemClient:
            wallet = '0xw'

            def __init__(self):
                self.redeemed = []

            def list_positions(self, **kw):
                if kw.get('status') == 'REDEEMABLE':
                    return [dict(condition_id='0xdef', asset_id='D1',
                                 outcome='Yes', current_size=5,
                                 avg_price=0.8, total_cost_usdc=4.0,
                                 current_value=5.0)]
                if kw.get('status') == 'REDEEMABLE_LOST':
                    return [dict(condition_id='0xlost', asset_id='L1',
                                 outcome='No', current_size=5,
                                 avg_price=0.4, total_cost_usdc=2.0,
                                 current_value=0.0)]
                return []

            def redeem_positions(self, *, condition_id):
                self.redeemed.append(condition_id)
                return _Handle('0xredeem')

        client = RedeemClient()
        assert live.redeem_resolved(
            client, dry=False, ledger=ledger, cycle=2) == 2
        assert client.redeemed == ['0xdef', '0xlost']
        kinds = [e['kind'] for e in ledger.events()]
        assert 'redeem_intent' in kinds
        assert 'redeem_submitted' in kinds
        assert 'redeem_confirmed' in kinds
        intents = {e['data']['condition_id']
                   for e in ledger.events('redeem_intent')}
        assert intents == {'0xdef', '0xlost'}
        settlements = {e['data']['condition_id']: e['data']
                       for e in ledger.events('settlement')}
        assert settlements['0xdef']['pnl'] == 1.0
        assert settlements['0xlost']['pnl'] == -2.0


def test_merge_blocks_before_submit_when_pending_guard_cannot_be_written(
        tmp_path):
    class BadLedger(ll.LiveLedger):
        def record_transaction(self, kind, **kw):
            if kind == 'merge_pending':
                raise OSError('ledger disk full')
            return super().record_transaction(kind, **kw)

    class C:
        wallet = '0xw'

        def __init__(self):
            self.merged = []
            self.orders = [_Order(oid='o1', condition_id='0xc',
                                  asset_id='T1')]

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.orders = []
            return dict(canceled=tuple(order_ids), not_canceled={})

        def merge_multiple_positions(self, *, positions):
            self.merged.append(positions)
            return _Handle('0xmerge')

    ledger = BadLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    client = C()
    inv = {'0xc': dict(yes=5.0, no=5.0, yes_cost=4.0, no_cost=4.0)}
    assert live.merge_complete_sets(
        client, inv, cancel_first=True, ledger=ledger, cycle=1) == 0
    assert client.merged == [], client.merged


def test_redeem_blocks_before_submit_when_pending_guard_cannot_be_written(
        tmp_path):
    class BadLedger(ll.LiveLedger):
        def record_transaction(self, kind, **kw):
            if kind == 'redeem_pending':
                raise OSError('ledger disk full')
            return super().record_transaction(kind, **kw)

    class C:
        wallet = '0xw'

        def __init__(self):
            self.redeemed = []
            self.orders = [_Order(oid='o1', condition_id='0xc',
                                  asset_id='T1')]

        def list_open_orders(self):
            return list(self.orders)

        def cancel_orders(self, *, order_ids):
            self.orders = []
            return dict(canceled=tuple(order_ids), not_canceled={})

        def redeem_positions(self, *, condition_id):
            self.redeemed.append(condition_id)
            return _Handle('0xredeem')

    ledger = BadLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    client = C()
    groups = {'0xc': dict(payout=5.0, cost=4.0, rows=[])}
    assert live.redeem_resolved(
        client, dry=False, groups=groups, cancel_first=True, ledger=ledger,
        cycle=1) == 0
    assert client.redeemed == [], client.redeemed


def test_merge_submitted_ledger_failure_remains_pending_and_blocks_retry(
        tmp_path):
    class FlakyLedger(ll.LiveLedger):
        failed = False

        def record_transaction(self, kind, **kw):
            if kind == 'merge_submitted' and not self.failed:
                self.failed = True
                raise OSError('ledger disk full')
            return super().record_transaction(kind, **kw)

    class C:
        wallet = '0xw'

        def __init__(self):
            self.merged = []

        def merge_multiple_positions(self, *, positions):
            self.merged.append(positions)
            return _Handle('0xmerge')

    ledger = FlakyLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    client = C()
    inv = {'0xc': dict(yes=5.0, no=5.0, yes_cost=4.0, no_cost=4.0)}
    try:
        live.merge_complete_sets(client, inv, ledger=ledger, cycle=1)
    except RuntimeError as exc:
        assert 'blocking new placement' in str(exc), exc
    else:
        raise AssertionError('lost submitted-event write was accepted')
    assert len(client.merged) == 1, client.merged
    assert ll.pending_transactions(ledger), ll.pending_transactions(ledger)
    assert live.merge_complete_sets(
        client, inv, ledger=ledger, cycle=2) == 0
    assert len(client.merged) == 1, client.merged


def test_redeem_lost_retries_after_failure_and_skips_confirmed():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class Client:
            wallet = '0xw'

            def __init__(self):
                self.attempts = 0
                self.held = [dict(
                    condition_id='0xlost', asset_id='L1', outcome='No',
                    current_size=5, avg_price=0.4, total_cost_usdc=2.0,
                    current_value=0.0)]

            def list_positions(self, **kw):
                status = kw.get('status')
                if status == 'REDEEMABLE_LOST':
                    return list(self.held)
                return []

            def redeem_positions(self, *, condition_id):
                from polymarket.errors import InsufficientAllowanceError
                self.attempts += 1
                if self.attempts == 1:
                    raise InsufficientAllowanceError('missing allowance')
                self.held.clear()
                return _Handle('0xlost-redeem')

        client = Client()
        assert live.redeem_resolved(
            client, dry=False, ledger=ledger, cycle=1) == 0
        assert client.attempts == 1
        assert ledger.events('redeem_failed')
        assert not ledger.events('redeem_confirmed')

        assert live.redeem_resolved(
            client, dry=False, ledger=ledger, cycle=2) == 1
        assert client.attempts == 2
        assert ledger.events('redeem_confirmed')

        # The data API can lag the successful redeem.  A repeated listing must
        # not send a second on-chain transaction for the same settlement.
        assert live.redeem_resolved(
            client, dry=False, ledger=ledger, cycle=3) == 0
        assert client.attempts == 2


def test_late_lost_leg_is_added_to_settlement_and_redeemed():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class Client:
            wallet = '0xw'

            def __init__(self):
                self.winning = True
                self.lost = False
                self.redeemed = []

            def list_positions(self, **kw):
                status = kw.get('status')
                if status == 'REDEEMABLE' and self.winning:
                    return [dict(condition_id='0xc', asset_id='Y1',
                                 outcome='Yes', current_size=5,
                                 avg_price=0.8, total_cost_usdc=4.0)]
                if status == 'REDEEMABLE_LOST' and self.lost:
                    return [dict(condition_id='0xc', asset_id='N1',
                                 outcome='No', current_size=5,
                                 avg_price=0.4, total_cost_usdc=2.0)]
                return []

            def redeem_positions(self, *, condition_id):
                self.redeemed.append(condition_id)
                if self.winning:
                    self.winning = False
                elif self.lost:
                    self.lost = False
                return _Handle('0xredeem-' + str(len(self.redeemed)))

        client = Client()
        groups = live.record_live_settlements(
            client, ledger, cycle=1)
        assert live.redeem_resolved(
            client, ledger=ledger, cycle=1, groups=groups) == 1
        first = ledger.latest('settlement')['data']
        assert first['cost'] == 4.0 and first['payout'] == 5.0

        # The data API can expose the losing leg only after the winning leg
        # was already redeemed.  Accounting must add that leg, not replace the
        # completed win with a zero-payout residual snapshot.
        client.lost = True
        groups = live.record_live_settlements(client, ledger, cycle=2)
        assert live.redeem_resolved(
            client, ledger=ledger, cycle=2, groups=groups) == 1
        latest = ledger.latest('settlement')['data']
        assert latest['cost'] == 6.0
        assert latest['payout'] == 5.0
        assert latest['pnl'] == -1.0
        assert len(latest['row_accounting']) == 2
        assert client.redeemed == ['0xc', '0xc']
        assert not client.winning and not client.lost


def test_stale_subset_after_redeem_does_not_replace_complete_settlement():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class Client:
            wallet = '0xw'

            def __init__(self):
                self.calls = 0
                self.lost_visible = True

            def list_positions(self, **kw):
                status = kw.get('status')
                if status == 'REDEEMABLE':
                    return [dict(condition_id='0xc', asset_id='Y1',
                                 outcome='Yes', current_size=5,
                                 avg_price=0.8, total_cost_usdc=4.0)]
                if status == 'REDEEMABLE_LOST' and self.lost_visible:
                    return [dict(condition_id='0xc', asset_id='N1',
                                 outcome='No', current_size=5,
                                 avg_price=0.4, total_cost_usdc=2.0)]
                return []

            def redeem_positions(self, *, condition_id):
                self.calls += 1
                return _Handle('0xredeem')

        client = Client()
        groups = live.record_live_settlements(client, ledger, cycle=1)
        assert live.redeem_resolved(
            client, ledger=ledger, cycle=1, groups=groups) == 1
        before = len(ledger.events('settlement'))

        # Simulate the data API still returning the losing row after redeem.
        groups = live.record_live_settlements(client, ledger, cycle=2)
        assert live.redeem_resolved(
            client, ledger=ledger, cycle=2, groups=groups) == 0
        assert len(ledger.events('settlement')) == before
        assert ledger.latest('settlement')['data']['pnl'] == -1.0
        assert client.calls == 1


def test_merge_uses_wallet_mergeable_size_for_ledger_pnl():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class Client:
            wallet = '0xw'

            def list_positions(self, *, status=None, **kw):
                if status == 'MERGEABLE':
                    return [
                        dict(condition_id='0xc', asset_id='TY', outcome='Yes',
                             current_size=10, avg_price=0.4),
                        dict(condition_id='0xc', asset_id='TN', outcome='No',
                             current_size=8, avg_price=0.5),
                    ]
                return []

            def merge_multiple_positions(self, *, positions):
                return _Handle('0xmerge')

        assert live.merge_complete_sets(
            Client(), {}, ledger=ledger, cycle=1, tokens={'TY', 'TN'}) == 1
        intent = ledger.events('merge_intent')[0]['data']
        confirmed = ledger.events('merge_confirmed')[0]['data']
        assert intent['amount'] == 8.0
        assert confirmed['amount'] == 8.0
        assert confirmed['extra']['expected_amount'] == 8.0
        assert abs(confirmed['extra']['expected_pnl'] - 0.8) < 1e-12


def test_confirmed_merge_overrides_expected_amount_with_wallet_activity():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class Client:
            wallet = '0xw'

            def list_positions(self, *, status=None, **kw):
                if status == 'MERGEABLE':
                    return [
                        dict(condition_id='0xc', asset_id='TY', outcome='Yes',
                             current_size=10, avg_price=0.4),
                        dict(condition_id='0xc', asset_id='TN', outcome='No',
                             current_size=8, avg_price=0.5),
                    ]
                return []

            def merge_multiple_positions(self, *, positions):
                return _Handle('0xmerge')

            def list_activity(self, **kw):
                return [dict(type='MERGE', transaction_hash='0xmerge-confirmed',
                             condition_id='0xc', amount=10)]

        assert live.merge_complete_sets(
            Client(), {}, ledger=ledger, cycle=1, tokens={'TY', 'TN'}) == 1
        confirmed = ledger.events('merge_confirmed')[0]['data']
        assert confirmed['amount'] == 10.0
        assert confirmed['extra']['actual_amount'] == 10.0
        assert abs(confirmed['extra']['actual_pnl'] - 1.0) < 1e-12


def test_audit_account_collects_wallet_endpoints_and_appends_result():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_position_snapshot([], cycle=0)

        class Client:
            wallet = '0xw'

            def list_positions(self, **kw):
                return []

            def list_open_orders(self):
                return []

            def list_account_trades(self):
                return []

            def get_balance_allowance(self, *, asset_type):
                return dict(balance=1_000_000)

            def list_activity(self, **kw):
                assert kw['user'] == '0xw'
                return []

        result = live.audit_live_account(Client(), ledger, dict(),
                                         cycle=1)
        assert result['ok'], result
        assert ledger.events('audit_result')


def test_audit_blocks_unconfirmed_merge_and_redeem_transactions():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction('merge_submitted', condition_id='0xc',
                                  tx_hash='0xmerge', amount=5, cycle=1)
        ledger.record_transaction('redeem_pending', condition_id='0xd',
                                  tx_hash='0xredeem', amount=2, cycle=1)
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=[],
            managed_tokens=set(), start_ts=0)
        assert not result['ok'], result
        assert result['counts']['pending_transactions'] == 2, result
        assert any('not confirmed' in error for error in result['errors'])


def test_audit_recovers_pending_transaction_from_matching_activity():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction('merge_submitted', condition_id='0xc',
                                  tx_hash='0xmerge', amount=5, cycle=1,
                                  extra=dict(expected_pnl=0.25))
        activities = [dict(type='MERGE', transaction_hash='0xmerge',
                           condition_id='0xc', amount=5)]
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=activities,
            managed_tokens=set(), start_ts=0, recover_pending=True)
        assert result['ok'], result
        assert result['counts']['pending_transactions'] == 0, result
        assert result['recovered_pending'] == 1
        assert len(ledger.events('merge_confirmed')) == 1
        assert ledger.events('merge_confirmed')[0]['data']['extra'][
            'expected_pnl'] == 0.25


def test_pending_activity_of_wrong_type_does_not_confirm():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction('merge_submitted', condition_id='0xc',
                                  tx_hash='0xmerge', amount=5, cycle=1)
        activities = [dict(type='REDEEM', transaction_hash='0xmerge',
                           condition_id='0xc', amount=5)]
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=activities,
            managed_tokens=set(), start_ts=0, recover_pending=True)
        assert not result['ok'], result
        assert result['counts']['pending_transactions'] == 1, result


def test_old_confirmation_does_not_mask_later_submission_for_same_condition():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.append('merge_confirmed',
                      dict(condition_id='0xc', tx_hash='0xold', amount=5),
                      ts=100.0)
        ledger.append('merge_submitted',
                      dict(condition_id='0xc', tx_hash='0xnew', amount=5),
                      ts=200.0)

        pending = ll.pending_transactions(ledger)
        assert [row['tx_hash'] for row in pending] == ['0xnew']

        ledger.append('merge_confirmed',
                      dict(condition_id='0xc', tx_hash='0xconfirmed', amount=5),
                      ts=300.0)
        assert ll.pending_transactions(ledger) == []


def test_unledgered_merge_activity_for_managed_condition_is_an_error():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.append('order_intent', dict(condition_id='0xc', asset_id='T1'))
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[],
            activities=[dict(type='MERGE', transaction_hash='0xmissing',
                             condition_id='0xc', amount=5)],
            managed_tokens={'T1'}, start_ts=0)
        assert not result['ok'], result
        assert any('activity missing from ledger' in error
                   for error in result['errors'])


def test_unledgered_redeem_is_warning_when_settlement_is_booked():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.append('order_intent', dict(condition_id='0xc', asset_id='T1'))
        ledger.record_settlement('0xc', 4, 5, [], cycle=1)
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[],
            activities=[dict(type='REDEEM', transaction_hash='0xauto',
                             condition_id='0xc', amount=5)],
            managed_tokens={'T1'}, start_ts=0)
        assert result['ok'], result
        assert any('settlement already booked' in warning
                   for warning in result['warnings'])


def test_unledgered_redeem_without_settlement_is_an_error():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.append('order_intent', dict(condition_id='0xc', asset_id='T1'))
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[],
            activities=[dict(type='REDEEM', transaction_hash='0xauto',
                             condition_id='0xc', amount=5)],
            managed_tokens={'T1'}, start_ts=0)
        assert not result['ok'], result
        assert any('activity missing from ledger' in error
                   for error in result['errors'])


def test_audit_prefers_wallet_actual_merge_pnl():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.append(
            'merge_confirmed',
            dict(condition_id='0xc', tx_hash='0xmerge', amount=6,
                 extra=dict(expected_amount=5, expected_pnl=0.5,
                            actual_amount=6, actual_pnl=0.6)),
            ts=100.0)
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=[],
            managed_tokens={'T1'}, start_ts=0)
        assert result['ok'], result
        assert result['realized']['merge_actual_count'] == 1
        assert result['realized']['merge_actual_pnl'] == 0.6
        assert abs(result['realized']['merge_pnl'] - 0.6) < 1e-12
        assert result['realized']['merge_estimated_pnl'] == 0.5


def test_audit_live_fails_when_wallet_exposure_has_no_managed_scope(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')

    result = ll.audit_live(
        ledger,
        positions=[dict(asset_id='T1', condition_id='0xc', outcome='Yes',
                        current_size=5, avg_price=0.4)],
        trades=[], open_orders=[], managed_tokens=set(), start_ts=0)

    assert result['ok'] is False, result
    assert any('managed token scope is empty' in error
               for error in result['errors']), result['errors']


def test_pending_merge_recovery_uses_activity_amount_for_pnl():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction(
            'merge_submitted', condition_id='0xc', tx_hash='0xmerge',
            amount=5, cycle=1,
            extra=dict(yes_avg=0.4, no_avg=0.5, expected_pnl=0.5))
        activities = [dict(type='MERGE', transaction_hash='0xmerge',
                           condition_id='0xc', amount=6)]
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[],
            activities=activities, managed_tokens={'T1'}, start_ts=0,
            recover_pending=True)
        assert result['ok'], result
        confirmed = ledger.events('merge_confirmed')[0]['data']
        assert confirmed['amount'] == 6.0
        assert abs(confirmed['extra']['actual_pnl'] - 0.6) < 1e-12
        assert abs(result['realized']['merge_pnl'] - 0.6) < 1e-12


def test_terminal_transaction_failure_is_not_pending_and_retry_is_visible():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction(
            'merge_submitted', condition_id='0xc', tx_hash='0xbad',
            amount=5, cycle=1)
        ledger.record_transaction(
            'merge_failed', condition_id='0xc', tx_hash='0xbad',
            amount=5, cycle=1, error='reverted')
        assert ll.pending_transactions(ledger) == []

        # A new submission after the terminal failure must be retried, even
        # though it targets the same condition.
        ledger.record_transaction(
            'merge_submitted', condition_id='0xc', tx_hash='0xretry',
            amount=5, cycle=2)
        pending = ll.pending_transactions(ledger)
        assert len(pending) == 1 and pending[0]['tx_hash'] == '0xretry', pending

        ledger.record_transaction(
            'merge_confirmed', condition_id='0xc', tx_hash='0xretry',
            amount=5, cycle=2)
        assert ll.pending_transactions(ledger) == []


def test_same_condition_transaction_with_different_identity_does_not_clear_pending(
        tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    ledger.record_transaction(
        'merge_pending', condition_id='0xc', amount=5, cycle=1,
        extra=dict(operation_id='op-a', pre_submit=True))
    ledger.record_transaction(
        'merge_confirmed', condition_id='0xc', tx_hash='0xother', amount=5,
        cycle=2, extra=dict(operation_id='op-b'))

    pending = ll.pending_transactions(ledger)

    assert len(pending) == 1, pending
    assert pending[0]['extra']['operation_id'] == 'op-a', pending


def test_two_ambiguous_operations_on_one_condition_need_two_confirmations(
        tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    for operation_id in ('op-a', 'op-b'):
        ledger.append(
            'merge_pending',
            dict(condition_id='0xc', amount=5,
                 extra=dict(operation_id=operation_id, pre_submit=True)),
            cycle=1, ts=1000.0)

    assert len(ll.pending_transactions(ledger)) == 2

    result = ll.reconcile_pending_transactions(
        ledger,
        [dict(type='MERGE', transaction_hash='0xone', condition_id='0xc',
              amount=5, timestamp=1010)],
        cycle=2)

    assert result['reconciled'] == [], result
    assert len(result['remaining']) == 2, result
    assert len(ll.pending_transactions(ledger)) == 2


def test_ambiguous_merge_submission_recovers_from_condition_activity():
    from polymarket.errors import TransportError

    class Client:
        wallet = '0xw'

        def list_positions(self, **kw):
            return [dict(condition_id='0xabc')]

        def merge_multiple_positions(self, *, positions):
            raise TransportError('response lost after submit')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        inv = {'0xabc': dict(yes=5.0, no=5.0, yes_cost=3.8, no_cost=4.0)}
        with pytest.raises(RuntimeError, match='chain finality'):
            live.merge_complete_sets(Client(), inv, ledger=ledger, cycle=1)

        pending = ll.pending_transactions(ledger)
        assert len(pending) == 1, pending
        assert pending[0]['tx_hash'] is None
        assert pending[0]['extra']['submission_ambiguous'] is True

        activities = [dict(
            type='MERGE', transaction_hash='0xlate', condition_id='0xabc',
            amount=5, timestamp=pending[0]['recorded_at'] + 10)]
        result = ll.reconcile_pending_transactions(
            ledger, activities, cycle=2)
        assert len(result['reconciled']) == 1, result
        assert ll.pending_transactions(ledger) == []
        confirmed = ledger.events('merge_confirmed')[-1]['data']
        assert confirmed['tx_hash'] == '0xlate'


def test_pending_reconciliation_queries_from_the_oldest_pending_event():
    class Client:
        wallet = '0xw'

        def __init__(self):
            self.kwargs = None

        def list_activity(self, **kwargs):
            self.kwargs = kwargs
            return [dict(type='MERGE', transaction_hash='0xlate',
                         condition_id='0xabc', amount=5, timestamp=1010)]

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.append('merge_pending',
                      dict(condition_id='0xabc', amount=5,
                           extra={'submission_ambiguous': True}),
                      ts=1000.0, cycle=1)
        client = Client()
        result = live.reconcile_pending_transactions(client, ledger)

        assert client.kwargs['start'] == 880
        assert result['reconciled'] and not result['remaining']
        assert ll.pending_transactions(ledger) == []


def test_ambiguous_redeem_submission_is_pending_not_failed():
    from polymarket.errors import ConnectionLostError

    class Client:
        wallet = '0xw'

        def redeem_positions(self, *, condition_id):
            raise ConnectionLostError(
                'connection lost', code=1006, reason='')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        groups = {'0xdef': dict(
            payout=5.0, cost=4.0, rows=[],
            row_accounting=[dict(asset_id='D1', condition_id='0xdef',
                                 outcome='yes', size=5, cost=4, payout=5)])}
        with pytest.raises(RuntimeError, match='outcome is unknown'):
            live.redeem_resolved(Client(), dry=False, ledger=ledger, cycle=1,
                                 groups=groups)

        pending = ll.pending_transactions(ledger)
        assert len(pending) == 1 and pending[0]['tx_hash'] is None, pending
        assert ledger.events('redeem_pending')
        assert not ledger.events('redeem_failed')


def test_tx_submission_error_classification_is_conservative():
    from polymarket.errors import (
        InsufficientAllowanceError, RequestRejectedError, TransportError,
        UserInputError,
    )
    assert live._is_ambiguous_tx_error(TransportError('lost'))
    assert live._is_ambiguous_tx_error(RuntimeError('post-processing failed'))
    assert live._is_ambiguous_tx_error(
        RequestRejectedError('server', status=503))
    assert live._is_ambiguous_tx_error(
        RequestRejectedError('timeout', status=408))
    assert not live._is_ambiguous_tx_error(
        RequestRejectedError('bad request', status=400))
    assert not live._is_ambiguous_tx_error(UserInputError('bad input'))
    assert not live._is_ambiguous_tx_error(
        InsufficientAllowanceError('missing allowance'))


def test_record_tx_event_classifies_terminal_revert_as_failed():
    from polymarket.errors import TransactionFailedError

    class RpcRevert(TransactionFailedError):
        pass

    class Handle:
        transaction_hash = '0xbad'

        def wait(self):
            # The class name deliberately differs from TransactionFailedError;
            # classification must use isinstance(), not a string comparison.
            raise RpcRevert('reverted on chain')

    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        tx, confirmed = live._record_tx_event(
            ledger, 'merge', '0xc', Handle(), cycle=1, amount=5)
        assert tx == '0xbad' and confirmed is False
        assert ledger.events('merge_failed')
        assert ll.pending_transactions(ledger) == []


def test_protective_cancel_fallback_cancels_all_managed_orders():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')

        class Client:
            wallet = '0xw'

            def __init__(self):
                self.orders = [dict(id='o1', asset_id='NO', condition_id='0xc')]

            def list_account_trades(self):
                return [dict(id='t1', asset_id='YES', condition_id='0xc',
                             side='BUY', price='0.8', size='5',
                             matched_at=100, status='CONFIRMED')]

            def list_open_orders(self, asset_id=None, **kw):
                return [o for o in self.orders
                        if asset_id is None or o.get('asset_id') == asset_id]

            def cancel_market_orders(self, token_id):
                return dict(canceled=(), not_canceled={'o1': 'refused'})

            def cancel_orders(self, *, order_ids):
                wanted = set(order_ids)
                self.orders = [o for o in self.orders
                               if o.get('id') not in wanted]
                return dict(canceled=list(order_ids), not_canceled={})

        client = Client()
        st = dict(last_trade_ts=0, seen_trade_keys=[],
                  quoted_tokens=['YES', 'NO'],
                  tok_pairs={'YES': 'NO', 'NO': 'YES'})
        batch = live.process_fill_batch(
            client, st, tok={'0xc': ('YES', 'NO')}, ledger=ledger, cycle=1)
        assert batch['protected'] is True, batch
        assert client.orders == []
        assert st['last_trade_ts'] == 100
        event = ledger.events('protective_cancel')[-1]['data']
        assert event['protected'] is True
        assert event['fallback'] is True


def test_settlement_revision_replaces_earlier_partial_snapshot():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        win = dict(asset_id='W', outcome='Yes', current_size=5,
                   avg_price=0.8, total_cost_usdc=4)
        loss = dict(asset_id='L', outcome='No', current_size=5,
                    avg_price=0.4, total_cost_usdc=2)
        ledger.record_settlement('0xc', 4, 5, [win], cycle=1)
        ledger.record_settlement('0xc', 6, 5, [win, loss], cycle=2)
        assert ledger.record_settlement('0xc', 6, 5, [loss, win], cycle=3) is None
        assert len(ledger.events('settlement')) == 2
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=[],
            managed_tokens={'W', 'L'}, start_ts=0)
        assert result['ok'], result
        assert result['realized']['settlement_count'] == 1
        assert result['realized']['settled_pnl'] == -1.0


def test_redeem_removal_does_not_overwrite_complete_settlement(monkeypatch):
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        win = dict(asset_id='W', outcome='Yes', current_size=5,
                   avg_price=0.8, total_cost_usdc=4)
        loss = dict(asset_id='L', outcome='No', current_size=5,
                    avg_price=0.1, total_cost_usdc=0.5)
        ledger.record_settlement('0xc', 4.5, 5, [win, loss], cycle=1)
        monkeypatch.setattr(live, '_funder', lambda _c: '0xw')
        monkeypatch.setattr(live, '_settlement_groups', lambda *a, **k: {
            '0xc': dict(cost=0.5, payout=0.0, rows=[loss])})

        live.record_live_settlements(None, ledger, cycle=2)
        live.redeem_resolved(None, ledger=ledger, cycle=3, dry=True, groups={
            '0xc': dict(cost=0.5, payout=0.0, rows=[loss])})

        events = ledger.events('settlement')
        assert len(events) == 1, events
        assert events[0]['data']['payout'] == 5.0
        assert events[0]['data']['pnl'] == 0.5


def test_confirmed_condition_clears_submitted_hash_mismatch():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_transaction('merge_submitted', condition_id='0xc',
                                  tx_hash='0xsubmitted', amount=5, cycle=1)
        ledger.record_transaction('merge_confirmed', condition_id='0xc',
                                  tx_hash='0xconfirmed', amount=5, cycle=1)
        assert ll.pending_transactions(ledger) == []
        result = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[], activities=[],
            managed_tokens=set(), start_ts=0)
        assert result['ok'], result


def test_audit_account_recovers_pending_merge_from_activity():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        ledger.record_position_snapshot([], cycle=0, phase='startup')
        ledger.record_transaction('merge_submitted', condition_id='0xc',
                                  tx_hash='0xsubmitted', amount=5, cycle=1)

        class Client:
            wallet = '0xw'

            def list_positions(self, **kw):
                return []

            def list_open_orders(self):
                return []

            def list_account_trades(self):
                return []

            def get_balance_allowance(self, *, asset_type):
                return dict(balance=1_000_000)

            def list_activity(self, **kw):
                return [dict(type='MERGE', transaction_hash='0xsubmitted',
                             condition_id='0xc', amount=5, wallet='0xw',
                             timestamp=100)]

        result = live.audit_live_account(
            Client(), ledger, dict(), cycle=1, recover_pending=True)
        assert result['ok'], result
        assert result['counts']['pending_transactions'] == 0
        assert len(ledger.events('merge_confirmed')) == 1


def test_audit_blocks_open_order_without_ledger_evidence():
    with tempfile.TemporaryDirectory() as td:
        ledger = ll.LiveLedger(os.path.join(td, 'ledger.jsonl'),
                               wallet='0xw', profile='p')
        order = dict(id='o1', asset_id='T1', condition_id='0xc')
        blocked = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[order],
            activities=[], managed_tokens={'T1'}, start_ts=0)
        assert not blocked['ok'], blocked
        assert any('open order not found in ledger' in error
                   for error in blocked['errors'])
        ledger.append('order_accepted', dict(order_id='o1', asset_id='T1'),
                      key=('order', 'o1'), cycle=1)
        accepted = ll.audit_live(
            ledger, positions=[], trades=[], open_orders=[order],
            activities=[], managed_tokens={'T1'}, start_ts=0)
        assert accepted['ok'], accepted


def test_fake_exchange_fill_merge_pending_recovery_settlement_redeem_restart():
    """One end-to-end live lifecycle without network or real signatures."""
    cond = '0x' + 'a' * 64
    yes, no = 'YES', 'NO'

    class Handle:
        def __init__(self, tx, pending=False):
            self.transaction_hash = tx
            self.pending = pending

        def wait(self):
            if self.pending:
                raise TimeoutError('not mined yet')
            return dict(transaction_hash=self.transaction_hash + '-confirmed')

    class Client:
        wallet = '0xw'

        def __init__(self):
            self.positions = [dict(asset_id=no, condition_id=cond,
                                   outcome='No', current_size=5,
                                   avg_price=0.8, total_cost_usdc=4.0)]
            self.orders = [dict(id='opp', asset_id=yes, condition_id=cond)]
            self.trades = [dict(id='buy1', asset_id=no, condition_id=cond,
                                side='BUY', price='0.8', size='5',
                                matched_at=100, status='CONFIRMED')]
            self.activities = []
            self.redeemable = []
            self.lost = []

        def list_positions(self, **kw):
            status = kw.get('status', 'OPEN')
            if status == 'OPEN':
                return list(self.positions)
            if status == 'MERGEABLE':
                return [dict(asset_id=no, condition_id=cond)]
            if status == 'REDEEMABLE':
                return list(self.redeemable)
            if status == 'REDEEMABLE_LOST':
                return list(self.lost)
            return []

        def list_open_orders(self, asset_id=None):
            return [o for o in self.orders
                    if asset_id is None or o.get('asset_id') == asset_id]

        def list_account_trades(self):
            return list(self.trades)

        def get_balance_allowance(self, *, asset_type):
            return dict(balance=1_000_000)

        def list_activity(self, **kw):
            return list(self.activities)

        def cancel_market_orders(self, token_id):
            ids = [o['id'] for o in self.orders if o.get('asset_id') == token_id]
            self.orders = [o for o in self.orders if o.get('asset_id') != token_id]
            return dict(canceled=ids)

        def cancel_orders(self, order_ids):
            wanted = set(order_ids)
            self.orders = [o for o in self.orders if o.get('id') not in wanted]
            return dict(canceled=list(order_ids))

        def merge_multiple_positions(self, *, positions):
            return Handle('0xmerge', pending=True)

        def redeem_positions(self, *, condition_id):
            return Handle('0xredeem')

    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'ledger.jsonl')
        ledger = ll.LiveLedger(path, wallet='0xw', profile='p')
        client = Client()
        st = dict(cycle=0, quoted_tokens=[yes, no], tok_pairs={
            yes: no, no: yes}, _books_last={}, _end={})

        batch = live.process_fill_batch(
            client, st, tok={cond: (yes, no)}, ledger=ledger, cycle=1)
        assert len(batch['fills']) == 1 and batch['protected']
        assert client.orders == []
        inv = live.inventory_from_positions(client.positions, tokens={yes, no})
        try:
            live.merge_complete_sets(client, inv, ledger=ledger, cycle=2)
        except RuntimeError as exc:
            assert 'blocking new placement' in str(exc)
        else:
            raise AssertionError('pending merge did not block')
        assert ledger.events('merge_pending')

        live.collect_account_snapshot(client, ledger=ledger, cycle=3,
                                      phase='startup')
        blocked = live.audit_live_account(
            client, ledger, st, cycle=3, recover_pending=True)
        assert not blocked['ok'], blocked

        client.activities = [dict(type='MERGE', transaction_hash='0xmerge',
                                  condition_id=cond, amount=5, wallet='0xw',
                                  timestamp=100)]
        recovered = live.audit_live_account(
            client, ledger, st, cycle=4, recover_pending=True)
        assert recovered['ok'], recovered

        client.positions = []
        client.redeemable = [dict(
            condition_id=cond, asset_id=yes, outcome='Yes', current_size=5,
            avg_price=0.8, total_cost_usdc=4.0)]
        client.lost = [dict(
            condition_id='0xlost', asset_id='LOST', outcome='No',
            current_size=5, avg_price=0.4, total_cost_usdc=2.0)]
        live.record_live_settlements(
            client, ledger, cycle=5, tokens={yes, no})
        assert live.redeem_resolved(
            client, dry=False, ledger=ledger, cycle=5, tokens={yes, no}) == 1
        client.activities.append(dict(
            type='REDEEM', transaction_hash='0xredeem',
            condition_id=cond, amount=5, wallet='0xw', timestamp=200))

        restarted = ll.LiveLedger(path, wallet='0xw', profile='p')
        restarted.recover_state(st)
        final = live.audit_live_account(
            client, restarted, st, cycle=6, recover_pending=True)
        assert final['ok'], final
        assert restarted.events('merge_confirmed')
        assert restarted.events('redeem_confirmed')



@pytest.mark.parametrize('payload', [
    {'positions': [{}], 'trades': [], 'open_orders': [], 'activities': []},
    {'positions': [], 'trades': [{}], 'open_orders': [], 'activities': []},
    {'positions': [], 'trades': [], 'open_orders': [{}], 'activities': []},
    {'positions': [], 'trades': [], 'open_orders': [], 'activities': [{}]},
])
def test_strict_audit_rejects_empty_row_objects(tmp_path, payload):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0x0', profile='p')
    ledger.record_position_snapshot([], cycle=0, phase='startup')
    result = ll.audit_live(
        ledger, managed_tokens=set(), start_ts=0, strict=True, **payload)
    assert not result['ok'], result
    assert any('malformed' in error.lower() or 'invalid' in error.lower()
               for error in result['errors']), result


if __name__ == '__main__':
    raise SystemExit('run with pytest')


def test_record_fill_preserves_account_provenance_and_actual_fee(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    trade = dict(
        id='t1', condition_id='0xc', asset_id='A1', outcome='Yes',
        side='BUY', price='0.4', size='5', status='CONFIRMED',
        matched_at=100, fee_rate_bps='10', fee_usdc='0.01',
        transaction_hash='0xtx')
    event, _ = ledger.record_fill(trade, cycle=1)
    data = event['data']
    assert data['provenance'] == 'account_trade'
    assert data['status'] == 'CONFIRMED'
    assert data['actual_fee_usdc'] == 0.01


def test_audit_live_strict_requires_activity_and_position_snapshot(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    result = ll.audit_live(
        ledger, positions=[], trades=[], open_orders=[], activities=None,
        managed_tokens=set(), start_ts=0, strict=True)
    assert not result['ok']
    joined = ' '.join(result['errors']).lower()
    assert 'activity' in joined
    assert 'snapshot' in joined


def test_audit_live_strict_rejects_trade_without_status(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl', wallet='0xw', profile='p')
    ledger.record_position_snapshot([], cycle=0, phase='startup')
    trade = dict(id='t1', asset_id='A1', condition_id='0xc', outcome='Yes',
                 side='BUY', price='0.4', size='5', matched_at=100)
    result = ll.audit_live(
        ledger, positions=[], trades=[trade], open_orders=[], activities=[],
        managed_tokens={'A1'}, start_ts=0, strict=True)
    assert not result['ok']
    assert any('status' in error.lower() for error in result['errors'])


def test_audit_live_strict_rejects_malformed_position_snapshot(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl',
                           wallet='0xw', profile='p')
    ledger.append('position_snapshot', dict(
        balance=10.0, provenance='account_snapshot'))
    result = ll.audit_live(
        ledger, positions=[], trades=[], open_orders=[], activities=[],
        managed_tokens=set(), start_ts=0, strict=True)
    assert not result['ok']
    joined = ' '.join(result['errors']).lower()
    assert 'position snapshot' in joined


def test_audit_live_strict_rejects_fill_without_account_provenance(tmp_path):
    ledger = ll.LiveLedger(tmp_path / 'ledger.jsonl',
                           wallet='0xw', profile='p')
    trade = dict(id='t1', asset_id='T1', side='BUY', price='0.8',
                 size='5', matched_at=1000, status='CONFIRMED')
    ledger.append('fill_confirmed', dict(
        trade_id='t1', trade_key=list(ll.trade_key(trade)), status='CONFIRMED',
        asset_id='T1', side='BUY', price=0.8, size=5, matched_at=1000))
    ledger.append('protective_cancel', dict(
        trade_key=list(ll.trade_key(trade)), protected=True, result=1),
        key=('protective_cancel', 1, tuple(ll.trade_key(trade))), cycle=1)
    ledger.record_position_snapshot([], cycle=1)
    result = ll.audit_live(
        ledger, positions=[], trades=[trade], open_orders=[], activities=[],
        managed_tokens={'T1'}, start_ts=0, strict=True)
    assert not result['ok']
    assert any('provenance' in error.lower() for error in result['errors'])
