#!/usr/bin/env python3
"""Tests for the read-only pre-live evidence audit."""
import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import live_evidence_audit as audit
import live_ledger
from eth_account import Account


VALID_KEY = '0x' + 'a' * 64
VALID_FUNDER = '0x' + 'b' * 40
VALID_SIGNER = Account.from_key(VALID_KEY).address


def _state(path, profile='p1'):
    path.write_text(json.dumps({
        'profile': profile,
        'last_trade_ts': 0,
        'tok_pairs': {},
        '_books_last': {},
        'quoted_tokens': [],
    }))


def _receipt(endpoint, account, payload, observed_at=1000.0):
    canonical = json.dumps(
        payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return dict(
        schema='poly_weather.account_receipt.v1',
        source='polymarket_sdk',
        endpoint=endpoint,
        account=account.lower(),
        observed_at=float(observed_at),
        payload=payload,
        payload_sha256=hashlib.sha256(canonical).hexdigest(),
    )


def _ledger(path, *, status='CONFIRMED', provenance=True,
            include_queue=True, include_fee=True, wallet=VALID_FUNDER,
            empty_positions=False, include_activity=True, fill_order='o1',
            accepted_asset='A1', fill_asset='A1', fill_condition='c1',
            canceled=None, not_canceled=None, corrupt_fill_receipt=False,
            receipt_status=None, accepted_receipt_queue=True,
            fill_receipt_side=None, fill_receipt_tx=None,
            maker_order_ids=None, include_identity=True,
            identity_wallet=None, identity_signer=None,
            identity_verified=True, activity_type='TRADE',
            activity_asset='A1', activity_condition='c1',
            activity_side='BUY', activity_size=5.0, activity_price=0.4,
            activity_amount=2.0, accepted_side='BUY', fill_side='BUY',
            include_replace=True, accepted_ts=1000.0, fill_ts=1001.0,
            reject_ts=1002.0, cancel_ts=1003.0, replacement_ts=1004.0,
            replace_ts=1005.0, snapshot_ts=1006.0, activity_ts=1007.0,
            run_id='run-smoke'):
    ledger = live_ledger.LiveLedger(
        str(path), wallet=wallet, profile='p1', run_id=run_id)
    if include_identity:
        ledger.append('client_identity', dict(
            verified=identity_verified,
            wallet=(identity_wallet or wallet).lower(),
            signer=(identity_signer or VALID_SIGNER).lower(),
            expected_funder=wallet.lower(),
            expected_signer=VALID_SIGNER.lower(),
            source='secureclient_create'), ts=900.0)
    if canceled is None:
        canceled = ['o1']
    if not_canceled is None:
        not_canceled = {}
    accepted_response = {'ok': True, 'order_id': 'o1', 'status': 'LIVE'}
    if include_queue and accepted_receipt_queue:
        accepted_response['queue_position'] = 2
    accepted_payload = dict(
        response=accepted_response,
        request=dict(asset_id=accepted_asset, condition_id='c1', side=accepted_side,
                     price=0.4, size=10.0))
    accepted = dict(
        order_id='o1', asset_id=accepted_asset, condition_id='c1',
        side=accepted_side, price=0.4, size=10.0, status='LIVE',
        provenance='exchange_order_response' if provenance else None)
    if include_queue:
        accepted['queue_position'] = 2
    if provenance:
        accepted['account_receipt'] = _receipt(
            'order_submit', wallet, accepted_payload, observed_at=accepted_ts)
    ledger.append('order_accepted', accepted, ts=accepted_ts)

    maker_order_ids = ([fill_order] if maker_order_ids is None
                       else list(maker_order_ids))
    fill_payload = dict(
        trade_id='t1', trade_key=['id', 't1'], order_id=fill_order,
        maker_order_ids=maker_order_ids, asset_id=fill_asset,
        condition_id=fill_condition, side=fill_receipt_side or fill_side,
        size=5.0, price=0.4, matched_at=fill_ts,
        status=receipt_status or status,
        transaction_hash=fill_receipt_tx or '0xt1', fee_rate_bps=10.0)
    fill = dict(
        trade_id='t1', trade_key=['id', 't1'], order_id=fill_order,
        maker_order_ids=maker_order_ids, asset_id=fill_asset,
        condition_id=fill_condition, side=fill_side, size=5.0, price=0.4,
        matched_at=fill_ts, status=status, transaction_hash='0xt1',
        recorded_status='CONFIRMED')
    if provenance:
        fill['provenance'] = 'account_trade'
        if include_fee:
            fill['actual_fee_usdc'] = 0.01
            fill_payload['actual_fee_usdc'] = 0.01
        receipt = _receipt(
            'account_trades', wallet, fill_payload, observed_at=fill_ts)
        if corrupt_fill_receipt:
            receipt['payload_sha256'] = '0' * 64
        fill['account_receipt'] = receipt
    elif include_fee:
        fill['actual_fee_usdc'] = 0.01
    ledger.append('fill_confirmed', fill, ts=fill_ts)

    reject_payload = dict(
        response={'ok': False, 'code': 'bad', 'message': 'rejected'},
        request=dict(asset_id=accepted_asset, condition_id='c1', side='BUY',
                     price=0.4, size=10.0))
    rejected = dict(
        condition_id='c1', asset_id=accepted_asset, side='BUY', price=0.4,
        size=10.0, code='bad', message='rejected',
        provenance='exchange_order_response' if provenance else None)
    if provenance:
        rejected['account_receipt'] = _receipt(
            'order_submit', wallet, reject_payload, observed_at=reject_ts)
    ledger.append('order_rejected', rejected, ts=reject_ts)

    cancel_payload = dict(
        order_ids=['o1'], canceled=list(canceled),
        not_canceled=dict(not_canceled))
    cancel = dict(
        order_ids=['o1'], canceled=list(canceled),
        not_canceled=dict(not_canceled),
        provenance='exchange_cancel_response' if provenance else None)
    if provenance:
        cancel['account_receipt'] = _receipt(
            'cancel_orders', wallet, cancel_payload, observed_at=cancel_ts)
    ledger.append('cancel_result', cancel, ts=cancel_ts)

    replacement_id = 'o2'
    if include_replace:
        replacement_response = {
            'ok': True, 'order_id': replacement_id, 'status': 'LIVE'}
        if include_queue and accepted_receipt_queue:
            replacement_response['queue_position'] = 3
        replacement_payload = dict(
            response=replacement_response,
            request=dict(asset_id=accepted_asset, condition_id='c1',
                         side=accepted_side, price=0.4, size=10.0))
        replacement = dict(
            order_id=replacement_id, asset_id=accepted_asset,
            condition_id='c1', side=accepted_side, price=0.4, size=10.0,
            status='LIVE', provenance='exchange_order_response')
        if include_queue and accepted_receipt_queue:
            replacement['queue_position'] = 3
        if provenance:
            replacement['account_receipt'] = _receipt(
                'order_submit', wallet, replacement_payload,
                observed_at=replacement_ts)
        ledger.append('order_accepted', replacement, ts=replacement_ts)
        ledger.append('order_replace_confirmed', dict(
            old_order_id='o1', new_order_id=replacement_id,
            asset_id=accepted_asset, condition_id='c1',
            provenance='application_order_replace'), ts=replace_ts)

    positions = [] if empty_positions else [dict(
        wallet=wallet, asset_id='A1', condition_id='c1', outcome='Yes',
        current_size=5.0, avg_price=0.4, current_value=2.0)]
    snapshot_order_id = 'o2' if include_replace else 'o1'
    snapshot_queue = 3 if include_replace else 2
    open_orders = [dict(
        id=snapshot_order_id, asset_id='A1', condition_id='c1', side=accepted_side,
        price=0.4, original_size=10.0, size_matched=5.0,
        status='LIVE', created_at=900.0,
        **({'queue_position': snapshot_queue} if include_queue else {}))]
    snapshot_payload = dict(
        positions=positions, open_orders=open_orders,
        balance=10.0, collateral_usd=10.0)
    snapshot = dict(snapshot_payload)
    snapshot['provenance'] = 'account_snapshot' if provenance else None
    if provenance:
        snapshot['account_receipt'] = _receipt(
            'account_snapshot', wallet, snapshot_payload,
            observed_at=snapshot_ts)
    ledger.append('position_snapshot', snapshot, ts=snapshot_ts)

    if include_activity:
        if activity_type == 'TRADE':
            activities = [dict(
                wallet=wallet, type='TRADE', timestamp=activity_ts,
                transaction_hash='0xt1', condition_id=activity_condition,
                token_id=activity_asset, side=activity_side,
                size=activity_size, usdc_size=activity_amount,
                price=activity_price)]
        else:
            activities = [dict(
                wallet=wallet, type=activity_type, timestamp=activity_ts,
                transaction_hash='0xt1', condition_id=activity_condition,
                token_id=activity_asset, amount=activity_amount)]
        activity_payload = dict(rows=activities)
        activity = dict(
            rows=activities,
            provenance='account_activity' if provenance else None)
        if provenance:
            activity['account_receipt'] = _receipt(
                'account_activity', wallet, activity_payload,
                observed_at=activity_ts)
        ledger.append('activity_snapshot', activity, ts=activity_ts)
    return ledger


def test_credentials_report_presence_without_values():
    got = audit.credential_status({
        'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
        'POLY_ALLOW_LIVE': '1', 'UNRELATED': 'x',
    })
    assert got['private_key_present'] is True
    assert got['funder_present'] is True
    assert got['private_key_format_ok'] is True
    assert got['funder_format_ok'] is True
    assert got['live_unlock_present'] is True
    assert got['live_credentials_complete'] is True
    assert VALID_KEY not in json.dumps(got)


def test_malformed_credentials_are_not_complete():
    got = audit.credential_status({
        'PRIVATE_KEY': 'x', 'POLY_FUNDER': 'y',
        'POLY_ALLOW_LIVE': '1',
    })
    assert got['private_key_present'] is True
    assert got['funder_present'] is True
    assert got['private_key_format_ok'] is False
    assert got['funder_format_ok'] is False
    assert got['live_credentials_complete'] is False


def test_missing_live_unlock_is_reported_separately_from_credentials(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER},
    )
    assert out['credentials']['live_credentials_complete'] is True
    assert out['authorization_unlock'] is False
    assert any('POLY_ALLOW_LIVE' in gap for gap in out['evidence_gaps'])


def test_missing_state_and_ledger_is_blocked(tmp_path):
    out = audit.audit_live_evidence(
        state_path=str(tmp_path / 'missing-state.json'),
        ledger_path=str(tmp_path / 'missing-ledger.jsonl'),
        env={},
    )
    assert out['status'] == 'BLOCKED / NOT READY'
    assert out['credentials']['live_credentials_complete'] is False
    assert out['state']['present'] is False
    assert out['ledger']['present'] is False
    assert out['evidence']['account_confirmed_fills'] == 0


def test_summarizes_account_evidence_and_missing_queue_fields(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', include_queue=False)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'},
    )
    assert out['status'].startswith('BLOCKED')
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['evidence']['receipt_backed_fills'] == 1
    assert out['evidence']['unique_order_ids'] == 2
    assert out['evidence']['partial_fill_events'] == 1
    assert out['evidence']['reject_events'] == 1
    assert out['evidence']['fee_amount_observations'] == 1
    assert out['evidence']['cancel_replace_events'] == 1
    assert out['evidence']['queue_position_observations'] == 0
    assert out['evidence']['small_live_smoke_complete'] is False
    assert 'queue position' in ' '.join(out['evidence_gaps']).lower()


def test_official_credential_aliases_are_supported():
    got = audit.credential_status({
        'POLYMARKET_PRIVATE_KEY': VALID_KEY,
        'POLYMARKET_DEPOSIT_WALLET': VALID_FUNDER,
        'POLY_ALLOW_LIVE': 'true',
    })
    assert got['private_key_present'] is True
    assert got['funder_present'] is True
    assert got['live_unlock_present'] is True


def test_missing_state_is_blocking_even_with_credentials_and_ledger(
        tmp_path):
    _ledger(tmp_path / 'ledger.jsonl')
    out = audit.audit_live_evidence(
        state_path=str(tmp_path / 'missing.json'),
        ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'POLYMARKET_PRIVATE_KEY': VALID_KEY,
             'POLYMARKET_DEPOSIT_WALLET': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / NOT READY'


def test_complete_local_provenance_still_requires_exchange_attestation(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['evidence']['receipt_backed_fills'] == 1
    assert out['evidence']['client_identity_credential_bound'] is True
    assert out['evidence']['receipt_evidence_complete'] is True
    assert out['evidence']['exchange_attestation_available'] is False
    assert out['evidence']['small_live_smoke_complete'] is False
    assert out['status'].startswith('BLOCKED')
    assert any('not exchange-signed' in gap.lower()
               for gap in out['evidence_gaps'])


def test_no_account_activity_cannot_reach_ready(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', include_activity=False)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_activity_rows'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'
    assert any('activity' in gap.lower() for gap in out['evidence_gaps'])


def test_smoke_evidence_must_not_stitch_runs(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    _ledger(path)
    second = live_ledger.LiveLedger(
        str(path), wallet=VALID_FUNDER, profile='p1', run_id='run-second',
        repair=False)
    second.record_fill(dict(
        id='t2', condition_id='c1', asset_id='A1', side='BUY', price='0.4',
        size='5', status='CONFIRMED', matched_at=2000.0,
        transaction_hash='0xt2', fee_usdc='0.01'), cycle=1)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence'].get(
        'receipt_backed_fills',
        out['evidence']['account_confirmed_fills']) == 0
    assert out['evidence']['small_live_smoke_complete'] is False


def test_smoke_snapshot_must_follow_fill(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', snapshot_ts=1000.5)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence'].get('snapshot_after_fill') is False
    assert out['evidence']['small_live_smoke_complete'] is False


def test_smoke_cancel_must_follow_accepted_order(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', cancel_ts=999.5)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence'].get('cancel_after_accepted') is False
    assert out['evidence']['small_live_smoke_complete'] is False


def test_smoke_evidence_window_must_be_bounded(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', activity_ts=100000.0)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence'].get('run_window_ok') is False
    assert out['evidence']['small_live_smoke_complete'] is False


def test_empty_position_snapshot_cannot_reach_ready(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', empty_positions=True)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['position_snapshots'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'
    assert any('position snapshot' in gap.lower()
               for gap in out['evidence_gaps'])


def test_fill_must_link_an_accepted_order_with_matching_asset_and_condition(
        tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', fill_order='ghost')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'

    _ledger(tmp_path / 'ledger2.jsonl', accepted_asset='OTHER')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger2.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0


def test_cancel_must_confirm_every_requested_order_and_have_no_failures(
        tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', canceled=['o1'],
            not_canceled={'o1': 'rejected'})
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['cancel_replace_events'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'


def test_receipt_hash_must_match_payload_and_ledger_fields(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'bad-hash.jsonl', corrupt_fill_receipt=True)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'bad-hash.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'

    _ledger(tmp_path / 'mismatch.jsonl', receipt_status='MATCHED')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'mismatch.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0


def test_queue_must_be_inside_accepted_order_receipt(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', include_queue=True,
            accepted_receipt_queue=False)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['queue_position_observations'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'


def test_fill_receipt_must_match_side_and_transaction_hash(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    for name, kwargs in (
            ('side', dict(fill_receipt_side='SELL')),
            ('tx', dict(fill_receipt_tx='0xother'))):
        _ledger(tmp_path / f'{name}.jsonl', **kwargs)
        out = audit.audit_live_evidence(
            state_path=str(state), ledger_path=str(tmp_path / f'{name}.jsonl'),
            env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
                 'POLY_ALLOW_LIVE': '1'})
        assert out['evidence']['account_confirmed_fills'] == 0
        assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'


def test_fill_side_must_match_accepted_order_and_activity(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', accepted_side='BUY',
            fill_side='SELL', activity_side='BUY')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['fill_activity_links'] == 0
    assert out['evidence'].get(
        'receipt_backed_fills',
        out['evidence']['account_confirmed_fills']) == 0
    assert not out['status'].startswith('READY')


def test_valid_sell_fill_requires_matching_accepted_order_and_activity(
        tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', accepted_side='SELL',
            fill_side='SELL', activity_side='SELL')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['fill_activity_links'] == 1


def test_every_fill_linked_order_id_must_be_accepted(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', maker_order_ids=['o1', 'ghost'])
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'


def test_activity_link_must_be_buy_or_trade_compatible(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'redeem.jsonl', activity_type='REDEEM')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'redeem.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['receipt_backed_fills'] == 1
    assert out['evidence']['fill_activity_links'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'

    _ledger(tmp_path / 'asset.jsonl', activity_asset='OTHER')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'asset.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['fill_activity_links'] == 0


def test_activity_economics_must_match_the_fill(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    for name, kwargs in (
            ('side', dict(activity_side='SELL')),
            ('shares', dict(activity_size=6.0)),
            ('price', dict(activity_price=0.5)),
            ('amount', dict(activity_amount=3.0)),
            ('asset', dict(activity_asset='OTHER')),
            ('condition', dict(activity_condition='other'))):
        _ledger(tmp_path / f'{name}.jsonl', **kwargs)
        out = audit.audit_live_evidence(
            state_path=str(state), ledger_path=str(tmp_path / f'{name}.jsonl'),
            env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
                 'POLY_ALLOW_LIVE': '1'})
        assert out['evidence']['fill_activity_links'] == 0, name


def test_client_identity_event_must_be_verified_and_credential_bound(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'missing.jsonl', include_identity=False)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'missing.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['client_identity_ok'] is False
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'

    _ledger(tmp_path / 'signer.jsonl', identity_signer='0x' + 'e' * 40)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'signer.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['client_identity_ok'] is False


def test_self_reported_confirmation_is_not_account_confirmed(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', status='MATCHED')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['evidence']['partial_fill_events'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'


def test_local_partial_and_synthetic_fields_do_not_count(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=VALID_FUNDER, profile='p1')
    ledger.append('fill_confirmed', dict(
        trade_id='t1', trade_key=['id', 't1'], order_id='o1',
        size=5.0, price=0.4, matched_at=1000, status='CONFIRMED',
        fee_usdc=0.01, queue_position=2))
    ledger.append('partial_fill_guard', dict(order_id='o1', matched=2.0))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['account_confirmed_fills'] == 0
    assert out['evidence']['partial_fill_events'] == 0
    assert out['evidence']['fee_amount_observations'] == 0
    assert out['evidence']['queue_position_observations'] == 0
    assert out['status'] != 'READY FOR SMALL LIVE SMOKE REVIEW'


def test_producer_persists_queue_only_from_exchange_response(tmp_path):
    intent = dict(cond='c1', token='A1', side='BUY', price=0.4, size=10.0)
    ledger = live_ledger.LiveLedger(
        tmp_path / 'with-queue.jsonl', wallet=VALID_FUNDER, profile='p1',
        run_id='producer-queue')
    event = ledger.record_order_result(
        intent, dict(ok=True, order_id='o1', status='LIVE',
                     queue_position=2), cycle=1)
    payload = live_ledger.validate_account_receipt(
        event['data']['account_receipt'], expected_endpoint='order_submit',
        expected_account=VALID_FUNDER)
    assert event['data']['queue_position'] == 2
    assert payload['response']['queue_position'] == 2
    assert audit.event_summary(ledger.events())['queue_position_observations'] == 1

    ledger = live_ledger.LiveLedger(
        tmp_path / 'without-queue.jsonl', wallet=VALID_FUNDER, profile='p1',
        run_id='producer-no-queue')
    event = ledger.record_order_result(
        intent, dict(ok=True, order_id='o1', status='LIVE'), cycle=1)
    payload = live_ledger.validate_account_receipt(
        event['data']['account_receipt'], expected_endpoint='order_submit',
        expected_account=VALID_FUNDER)
    assert 'queue_position' not in event['data']
    assert 'queue_position' not in payload['response']
    assert audit.event_summary(ledger.events())['queue_position_observations'] == 0


def test_producer_persists_fees_only_from_account_trade(tmp_path):
    fill_ts = time.time() + 1.0
    ledger = live_ledger.LiveLedger(
        tmp_path / 'with-fee.jsonl', wallet=VALID_FUNDER, profile='p1',
        run_id='producer-fee')
    ledger.record_order_result(
        dict(cond='c1', token='A1', side='BUY', price=0.4, size=10.0),
        dict(ok=True, order_id='o1', status='LIVE'), cycle=1)
    event, _ = ledger.record_fill(dict(
        id='t1', order_id='o1', condition_id='c1', asset_id='A1',
        side='BUY', price='0.4',
        size='5', status='CONFIRMED', matched_at=fill_ts,
        transaction_hash='0xt1', fee_rate_bps='10', fee_usdc='0.01'), cycle=1)
    payload = live_ledger.validate_account_receipt(
        event['data']['account_receipt'], expected_endpoint='account_trades',
        expected_account=VALID_FUNDER)
    assert event['data']['actual_fee_usdc'] == 0.01
    assert payload['actual_fee_usdc'] == 0.01
    summary = audit.event_summary(ledger.events())
    assert summary['fee_amount_observations'] == 1
    assert summary['fee_rate_observations'] == 1

    ledger = live_ledger.LiveLedger(
        tmp_path / 'without-fee.jsonl', wallet=VALID_FUNDER, profile='p1',
        run_id='producer-no-fee')
    ledger.record_order_result(
        dict(cond='c1', token='A1', side='BUY', price=0.4, size=10.0),
        dict(ok=True, order_id='o1', status='LIVE'), cycle=1)
    event, _ = ledger.record_fill(dict(
        id='t1', order_id='o1', condition_id='c1', asset_id='A1',
        side='BUY', price='0.4',
        size='5', status='CONFIRMED', matched_at=fill_ts,
        transaction_hash='0xt1'), cycle=1)
    payload = live_ledger.validate_account_receipt(
        event['data']['account_receipt'], expected_endpoint='account_trades',
        expected_account=VALID_FUNDER)
    assert event['data']['actual_fee_usdc'] is None
    assert event['data']['fee_rate_bps'] is None
    assert payload['actual_fee_usdc'] is None
    assert payload['fee_rate_bps'] is None
    summary = audit.event_summary(ledger.events())
    assert summary['fee_amount_observations'] == 0
    assert summary['fee_rate_observations'] == 0


def test_producer_rebate_requires_activity_tx_but_is_not_exchange_signed(
        tmp_path):
    ledger = live_ledger.LiveLedger(
        tmp_path / 'rebate.jsonl', wallet=VALID_FUNDER, profile='p1',
        run_id='producer-rebate')
    event = ledger.record_rebate(0.01, tx_hash='0xrebate', cycle=1)
    payload = live_ledger.validate_account_receipt(
        event['data']['account_receipt'], expected_endpoint='account_activity',
        expected_account=VALID_FUNDER)
    assert payload['tx_hash'] == '0xrebate'
    summary = audit.event_summary(ledger.events())
    assert summary['rebate_events'] == 0
    assert summary['exchange_attestation_available'] is False
    ledger.record_activity_snapshot([dict(
        wallet=VALID_FUNDER, type='REBATE', timestamp=time.time(),
        transaction_hash='0xrebate', amount=0.01)], cycle=1)
    summary = audit.event_summary(ledger.events())
    assert summary['rebate_events'] == 1


def test_partial_fill_requires_unfilled_exchange_order_remainder(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = _ledger(path)
    payload = dict(
        trade_id='t2', trade_key=['id', 't2'], order_id='o1',
        maker_order_ids=['o1'], asset_id='A1', condition_id='c1',
        side='BUY', size=5.0, price=0.4, matched_at=1001.0,
        status='CONFIRMED', transaction_hash='0xt2', fee_rate_bps=10.0,
        actual_fee_usdc=0.01)
    ledger.append('fill_confirmed', dict(
        payload, provenance='account_trade',
        account_receipt=_receipt('account_trades', VALID_FUNDER, payload)),
        ts=1001.0)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['receipt_backed_fills'] == 2
    assert out['evidence']['partial_fill_events'] == 0


def test_cancel_evidence_must_reference_the_requested_order(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=VALID_FUNDER, profile='p1')
    ledger.append('cancel_result', dict(
        order_ids=['o1'], canceled=['different-order'], not_canceled={},
        provenance='exchange_cancel_response'))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['cancel_replace_events'] == 0


def test_cancel_evidence_requires_an_accepted_exchange_order(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=VALID_FUNDER, profile='p1')
    ledger.append('cancel_result', dict(
        order_ids=['o1'], canceled=['o1'], not_canceled={},
        provenance='exchange_cancel_response'))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['cancel_replace_events'] == 0


def test_cancel_alone_is_not_a_cancel_replace_event(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', include_replace=False)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence'].get(
        'cancel_replace_events', out['evidence']['cancel_replace_events']) == 0
    assert out['evidence']['small_live_smoke_complete'] is False


def test_queue_and_merge_evidence_need_exchange_identities(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=VALID_FUNDER, profile='p1')
    ledger.append('order_accepted', dict(
        size=10.0, queue_position=2,
        provenance='exchange_order_response'))
    ledger.append('position_snapshot', dict(
        positions=[], balance=10.0, provenance='account_snapshot',
        open_orders=[dict(asset_id='A1', queue_position=2)]))
    ledger.append('merge_confirmed', dict(
        condition_id='c1', amount=5.0, provenance='account_activity'))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['queue_position_observations'] == 0
    assert out['evidence']['merge_confirmed'] == 0


def test_snapshot_queue_requires_accepted_order_identity(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=VALID_FUNDER, profile='p1')
    ledger.append('position_snapshot', dict(
        positions=[], balance=10.0, provenance='account_snapshot',
        open_orders=[dict(order_id='ghost', asset_id='A1',
                          queue_position=2)]))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['queue_position_observations'] == 0


def test_position_snapshot_requires_position_rows(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=VALID_FUNDER, profile='p1')
    ledger.append('position_snapshot', dict(
        balance=10.0, provenance='account_snapshot'))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['evidence']['position_snapshots'] == 0


def test_empty_state_is_invalid(tmp_path):
    state = tmp_path / 'state.json'
    state.write_text('{}')
    _ledger(tmp_path / 'ledger.jsonl')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / INVALID EVIDENCE'
    assert out['state']['present'] is False


def test_partial_state_without_canonical_maps_is_invalid(tmp_path):
    state = tmp_path / 'state.json'
    state.write_text(json.dumps({'profile': 'p1', 'last_trade_ts': 0}))
    _ledger(tmp_path / 'ledger.jsonl')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / INVALID EVIDENCE'
    assert out['state']['present'] is False


def test_empty_existing_ledger_is_not_ready(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    ledger = tmp_path / 'ledger.jsonl'
    ledger.write_text('')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(ledger),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / INVALID EVIDENCE'
    assert any('no events' in error.lower() for error in out['errors'])


def test_state_profile_must_match_ledger_profile(tmp_path):
    state = tmp_path / 'state.json'
    _state(state, profile='other')
    _ledger(tmp_path / 'ledger.jsonl')
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / INVALID EVIDENCE'
    assert out['evidence']['state_ledger_identity_ok'] is False


def test_missing_ledger_wallet_identity_is_blocked(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    path = tmp_path / 'ledger.jsonl'
    ledger = live_ledger.LiveLedger(str(path), wallet=None, profile='p1')
    ledger.append('run_started', dict(executable='test'))
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(path),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / INVALID EVIDENCE'
    assert out['evidence']['ledger_identity_ok'] is False


def test_credentials_for_a_different_wallet_are_blocked(tmp_path):
    state = tmp_path / 'state.json'
    _state(state)
    _ledger(tmp_path / 'ledger.jsonl', wallet='0x' + 'c' * 40)
    out = audit.audit_live_evidence(
        state_path=str(state), ledger_path=str(tmp_path / 'ledger.jsonl'),
        env={'PRIVATE_KEY': VALID_KEY, 'POLY_FUNDER': VALID_FUNDER,
             'POLY_ALLOW_LIVE': '1'})
    assert out['status'] == 'BLOCKED / INVALID EVIDENCE'
    assert out['evidence']['credential_ledger_wallet_match'] is False


if __name__ == '__main__':
    raise SystemExit('run with pytest')
