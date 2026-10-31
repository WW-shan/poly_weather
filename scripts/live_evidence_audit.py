#!/usr/bin/env python3
"""Read-only audit of local evidence required before any real-money smoke.

This tool never imports the trading SDK for account access, never reads secret
values into output, and never submits/cancels orders.  It is deliberately
strict: local guard events, self-reported statuses, and synthetic fee/queue
fields are not account-confirmed execution evidence.
"""
import argparse
import collections
import json
import math
import os
import re
import sys

from eth_account import Account

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live_ledger
import pmlib


DEFAULT_STATE = 'data/live_combined_state.json'
DEFAULT_LEDGER = 'data/live_combined_state_ledger.jsonl'
SMOKE_MAX_WINDOW_S = 24 * 60 * 60
_PRIVATE_KEY_RE = re.compile(r'(?:0x)?[0-9a-fA-F]{64}\Z')
_ADDRESS_RE = re.compile(r'0x[0-9a-fA-F]{40}\Z')


def _present(value):
    return bool(str(value or '').strip())


def credential_status(env=None, unlock_marker='/etc/poly-weather/ALLOW_LIVE'):
    """Return presence/format flags without returning or printing values."""
    env = os.environ if env is None else env
    key = str(env.get('PRIVATE_KEY') or env.get('POLYMARKET_PRIVATE_KEY') or '').strip()
    funder = str(env.get('POLY_FUNDER') or env.get('POLYMARKET_DEPOSIT_WALLET') or '').strip()
    unlock_env = str(env.get('POLY_ALLOW_LIVE') or '').strip().lower()
    unlock = unlock_env in ('1', 'true', 'yes') or os.path.exists(unlock_marker)
    key_format = bool(_PRIVATE_KEY_RE.fullmatch(key))
    funder_format = bool(_ADDRESS_RE.fullmatch(funder))
    return dict(
        private_key_present=_present(key),
        funder_present=_present(funder),
        private_key_format_ok=key_format,
        funder_format_ok=funder_format,
        live_unlock_present=unlock,
        live_credentials_complete=key_format and funder_format,
    )


def _credential_signer(env):
    """Derive the signer address from a formatted key without exposing it."""
    key = str(env.get('PRIVATE_KEY') or env.get('POLYMARKET_PRIVATE_KEY')
              or '').strip()
    if not _PRIVATE_KEY_RE.fullmatch(key):
        return None
    try:
        return str(Account.from_key(key).address).strip().lower()
    except (TypeError, ValueError):
        return None


def _reject_constant(value):
    raise ValueError(f'non-finite JSON constant {value!r}')


def load_ledger_events(path):
    """Strictly parse a live ledger without repairing or mutating it."""
    if not os.path.exists(path):
        return []
    events = []
    seen = set()
    with open(path, encoding='utf-8') as fh:
        for lineno, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line, parse_constant=_reject_constant)
            except (TypeError, ValueError) as exc:
                raise ValueError(f'{path}:{lineno}: invalid ledger JSON') from exc
            live_ledger.LiveLedger._validate_event(event, lineno)
            ident = event['event_id']
            if ident in seen:
                raise ValueError(f'{path}:{lineno}: duplicate event_id {ident}')
            seen.add(ident)
            events.append(event)
    return events


def _number(value, default=None):
    if isinstance(value, bool):
        return default
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return out if math.isfinite(out) else default


def _status(value):
    text = str(value or '').strip().upper()
    if text.startswith('TRADE_STATUS_'):
        text = text[len('TRADE_STATUS_'):]
    return text


def _linked_order_ids(data):
    """Return this desk's order IDs, never a counterparty taker order ID."""
    maker_ids = data.get('maker_order_ids')
    if isinstance(maker_ids, (list, tuple)):
        ours = [str(x).strip() for x in maker_ids if str(x or '').strip()]
        if ours:
            return list(dict.fromkeys(ours))
    order_id = str(data.get('order_id') or '').strip()
    return [order_id] if order_id else []


def _account_receipt_payload(event, endpoint):
    """Validate one receipt and bind it to event wallet and timestamp."""
    data = event.get('data') if isinstance(event.get('data'), dict) else {}
    wallet = str(event.get('wallet') or '').strip().lower()
    payload = live_ledger.validate_account_receipt(
        data.get('account_receipt'), expected_endpoint=endpoint,
        expected_account=wallet)
    observed = _number(
        (data.get('account_receipt') or {}).get('observed_at'))
    event_ts = _number(event.get('ts'))
    if observed is None or event_ts is None or abs(observed - event_ts) > 300.0:
        raise ValueError('receipt observation does not match ledger timestamp')
    return payload


def _same_text(left, right):
    return str(left or '').strip() == str(right or '').strip()


def _same_number(left, right, tolerance=1e-9):
    a, b = _number(left), _number(right)
    return a is not None and b is not None and abs(a - b) <= tolerance


def _economically_equal(left, right, rel_tol=1e-6, abs_tol=1e-8):
    a, b = _number(left), _number(right)
    if a is None or b is None:
        return False
    return abs(a - b) <= max(abs_tol, rel_tol * max(abs(a), abs(b)))


def _activity_links_fill(activity, fill):
    """Return whether one activity row economically corroborates a fill."""
    activity_type = str(activity.get('activity_type') or '').strip().upper()
    activity_side = str(activity.get('side') or '').strip().upper()
    fill_side = str(fill.get('side') or '').strip().upper()
    if (activity_type != 'TRADE'
            or activity_side not in ('BUY', 'SELL')
            or activity_side != fill_side
            or not _same_text(activity.get('tx_hash'), fill.get('tx_hash'))
            or not _same_text(activity.get('asset_id'), fill.get('asset_id'))
            or not _same_text(activity.get('condition_id'),
                              fill.get('condition_id'))
            or (_number(activity.get('timestamp'), 0.0)
                < _number(fill.get('event_ts'), 0.0))):
        return False
    shares = _number(activity.get('shares'))
    price = _number(activity.get('price'))
    amount = _number(activity.get('amount'))
    fill_size = _number(fill.get('size'))
    fill_price = _number(fill.get('price'))
    if (shares is None or shares <= 0 or price is None
            or not 0.0 < price <= 1.0 or amount is None or amount <= 0
            or fill_size is None or fill_size <= 0
            or fill_price is None or not 0.0 < fill_price <= 1.0):
        return False
    return (_economically_equal(shares, fill_size)
            and _economically_equal(price, fill_price)
            and _economically_equal(amount, fill_size * fill_price))


def event_summary(events):
    runs = collections.defaultdict(list)
    for event in events:
        run_id = str(event.get('run_id') or '').strip()
        if run_id:
            runs[run_id].append(event)
    run_id = None
    if runs:
        run_id = max(
            runs, key=lambda ident: max(
                (_number(event.get('ts'), 0.0) for event in runs[ident]),
                default=0.0))
    run_events = runs.get(run_id, []) if run_id else []
    kinds = collections.Counter(str(e.get('kind') or '?') for e in run_events)
    order_ids = set()
    accepted_orders = {}
    fills = partial = rejects = fees_rate = fees_amount = rebates = 0
    queue = snapshots = 0
    merges = redeems = 0
    activity_rows = 0
    valid_receipts = 0
    fill_notional = 0.0
    fill_activity_targets = []
    activity_evidence = []
    rebate_targets = []
    fill_sizes_by_order = collections.defaultdict(float)
    fill_ids_by_order = collections.defaultdict(set)
    fill_event_times = []
    snapshot_times = []
    activity_times = []
    valid_cancels = []
    replace_links = []

    for event in run_events:
        kind = str(event.get('kind') or '')
        data = event.get('data') if isinstance(event.get('data'), dict) else {}
        provenance = str(data.get('provenance') or '')
        if kind == 'order_accepted':
            if provenance != 'exchange_order_response':
                continue
            try:
                payload = _account_receipt_payload(event, 'order_submit')
                request = payload.get('request') or {}
                response = payload.get('response') or {}
                oid = str(data.get('order_id') or '').strip()
                size = _number(data.get('size'))
                side = str(data.get('side') or '').strip().upper()
                event_ts = _number(event.get('ts'))
                if (not oid or str(response.get('order_id') or '') != oid
                        or response.get('ok') is not True
                        or side not in ('BUY', 'SELL')
                        or not _same_text(request.get('asset_id'),
                                          data.get('asset_id'))
                        or not _same_text(request.get('condition_id'),
                                          data.get('condition_id'))
                        or not _same_text(request.get('side'), data.get('side'))
                        or not _same_number(request.get('price'), data.get('price'))
                        or not _same_number(request.get('size'), data.get('size'))
                        or not _same_text(response.get('status'), data.get('status'))
                        or size is None or size <= 0
                        or event_ts is None or event_ts <= 0
                        or not str(data.get('asset_id') or '').strip()
                        or not str(data.get('condition_id') or '').strip()):
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            order_ids.add(oid)
            accepted_orders[oid] = dict(
                size=size, asset_id=str(data.get('asset_id')).strip(),
                condition_id=str(data.get('condition_id')).strip(),
                side=side, receipt_queue_position=None, event_ts=event_ts)
            data_qpos = _number(data.get('queue_position'))
            receipt_qpos = _number(response.get('queue_position'))
            if (data_qpos is not None and data_qpos >= 0
                    and receipt_qpos is not None and receipt_qpos >= 0
                    and abs(data_qpos - receipt_qpos) <= 1e-9):
                accepted_orders[oid]['receipt_queue_position'] = receipt_qpos
                queue += 1
        elif kind == 'fill_confirmed':
            actual_status = _status(data.get('status'))
            trade_id = str(data.get('trade_id') or '').strip()
            linked = _linked_order_ids(data)
            size = _number(data.get('size'))
            price = _number(data.get('price'))
            matched_at = _number(data.get('matched_at'))
            fill_side = str(data.get('side') or '').strip().upper()
            event_ts = _number(event.get('ts'))
            data_tx = str(data.get('tx_hash')
                          or data.get('transaction_hash') or '').strip()
            if not (provenance == 'account_trade'
                    and actual_status == 'CONFIRMED' and trade_id and linked
                    and fill_side in ('BUY', 'SELL')
                    and size is not None and size > 0
                    and price is not None and 0 < price <= 1
                    and matched_at is not None and matched_at > 0
                    and event_ts is not None and event_ts > 0
                    and data_tx
                    and str(data.get('asset_id') or '').strip()
                    and str(data.get('condition_id') or '').strip()):
                continue
            try:
                payload = _account_receipt_payload(event, 'account_trades')
                payload_orders = set(_linked_order_ids(payload))
                payload_tx = str(payload.get('tx_hash')
                                 or payload.get('transaction_hash') or '').strip()
                if (not _same_text(payload.get('trade_id'), trade_id)
                        or payload_orders != set(linked)
                        or not _same_text(payload.get('asset_id'),
                                          data.get('asset_id'))
                        or not _same_text(payload.get('condition_id'),
                                          data.get('condition_id'))
                        or _status(payload.get('status')) != actual_status
                        or str(payload.get('side') or '').strip().upper()
                        != fill_side
                        or not _same_text(payload_tx, data_tx)
                        or not _same_number(payload.get('price'), price)
                        or not _same_number(payload.get('size'), size)
                        or not _same_number(payload.get('matched_at'), matched_at)):
                    continue
                linked_orders = [accepted_orders.get(order_id)
                                 for order_id in linked]
                if (any(order is None for order in linked_orders)
                        or any(
                            order['asset_id'] != str(data.get('asset_id')).strip()
                            or order['condition_id'] != str(
                                data.get('condition_id')).strip()
                            or order['side'] != fill_side
                            or event_ts < order['event_ts']
                            for order in linked_orders)):
                    continue
                fee = _number(data.get('actual_fee_usdc'))
                if fee is not None and fee >= 0:
                    if not _same_number(payload.get('actual_fee_usdc'), fee):
                        continue
                    fees_amount += 1
                if 'fee_rate_bps' in data:
                    rate = _number(data.get('fee_rate_bps'))
                    if rate is not None:
                        if not _same_number(
                                payload.get('fee_rate_bps'), rate):
                            continue
                        fees_rate += 1
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            fills += 1
            fill_notional += size * price
            fill_event_times.append(event_ts)
            fill_activity_targets.append(dict(
                trade_id=trade_id,
                tx_hash=data_tx,
                asset_id=str(data.get('asset_id') or '').strip(),
                condition_id=str(data.get('condition_id') or '').strip(),
                side=fill_side,
                size=size,
                price=price,
                event_ts=event_ts))
            fill_identity = trade_id
            amounts = data.get('maker_order_amounts') or {}
            for order_id in linked:
                if order_id not in accepted_orders:
                    continue
                if fill_identity not in fill_ids_by_order[order_id]:
                    amount = (_number(amounts.get(order_id)) if isinstance(
                        amounts, dict) else None)
                    fill_ids_by_order[order_id].add(fill_identity)
                    fill_sizes_by_order[order_id] += (
                        amount if amount is not None and amount > 0 else size)
        elif kind == 'order_rejected':
            if provenance != 'exchange_order_response':
                continue
            if not (data.get('code') or data.get('message')):
                continue
            try:
                payload = _account_receipt_payload(event, 'order_submit')
                response = payload.get('response') or {}
                request = payload.get('request') or {}
                if (response.get('ok') is not False
                        or not _same_text(response.get('code'),
                                          data.get('code'))
                        or not _same_text(response.get('message'),
                                          data.get('message'))
                        or not _same_text(request.get('asset_id'),
                                          data.get('asset_id'))
                        or not _same_text(request.get('condition_id'),
                                          data.get('condition_id'))):
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            rejects += 1
        elif kind == 'rebate_confirmed':
            value = _number(data.get('amount'))
            if (provenance != 'account_activity' or not data.get('tx_hash')
                    or value is None or value <= 0):
                continue
            try:
                payload = _account_receipt_payload(event, 'account_activity')
                if (not _same_text(payload.get('tx_hash'), data.get('tx_hash'))
                        or not _same_number(payload.get('amount'), value)):
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            rebate_targets.append(dict(
                tx_hash=str(data.get('tx_hash') or '').strip(),
                amount=value))
        elif kind == 'activity_snapshot':
            if provenance != 'account_activity':
                continue
            rows = data.get('rows')
            if not isinstance(rows, list):
                continue
            try:
                payload = _account_receipt_payload(event, 'account_activity')
                if (not isinstance(payload.get('rows'), list)
                        or payload.get('rows') != rows):
                    continue
                wallet = str(event.get('wallet') or '').strip().lower()
                valid_rows = []
                valid_normalized = []
                for row in rows:
                    live_ledger.validate_activity_row(row)
                    normalized = live_ledger.normalize_activity(row)
                    row_wallet = str(normalized.get('wallet') or '').strip().lower()
                    if not row_wallet or row_wallet != wallet:
                        raise ValueError(
                            'account activity row wallet does not match ledger')
                    valid_rows.append(row)
                    valid_normalized.append(normalized)
                if not valid_rows:
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            activity_rows += len(valid_rows)
            activity_evidence.extend(valid_normalized)
            activity_ts = _number(event.get('ts'))
            if activity_ts is not None and activity_ts > 0:
                activity_times.append(activity_ts)
        elif kind == 'position_snapshot':
            if provenance != 'account_snapshot':
                continue
            positions = data.get('positions')
            if not isinstance(positions, list) or not positions:
                continue
            try:
                payload = _account_receipt_payload(event, 'account_snapshot')
                if (payload.get('positions') != positions
                        or payload.get('open_orders') != data.get('open_orders')):
                    continue
                wallet = str(event.get('wallet') or '').strip().lower()
                for position in positions:
                    live_ledger.validate_position_row(position)
                    position_wallet = str(
                        live_ledger.normalize_position(position).get('wallet')
                        or '').strip().lower()
                    if position_wallet and position_wallet != wallet:
                        raise ValueError(
                            'position row wallet does not match ledger')
                open_orders = data.get('open_orders') or []
                if not isinstance(open_orders, list):
                    continue
                for order in open_orders:
                    live_ledger.validate_order_row(order)
                balance = _number(data.get('balance'))
                collateral = _number(data.get('collateral_usd'))
                if (balance is not None and balance < 0) or (
                        collateral is not None and collateral < 0):
                    continue
                if balance is None and collateral is None:
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            snapshots += 1
            snapshot_ts = _number(event.get('ts'))
            if snapshot_ts is not None and snapshot_ts > 0:
                snapshot_times.append(snapshot_ts)
            for order in open_orders:
                oid = str(order.get('order_id') or order.get('id') or '').strip()
                asset = str(order.get('asset_id') or '').strip()
                accepted = accepted_orders.get(oid)
                condition = str(order.get('condition_id') or '').strip()
                if (not accepted or asset != accepted['asset_id']
                        or condition != accepted['condition_id']):
                    continue
                qpos = _number(order.get('queue_position'))
                if (qpos is not None and qpos >= 0
                        and accepted['receipt_queue_position'] is not None
                        and abs(qpos - accepted['receipt_queue_position']) <= 1e-9):
                    queue += 1
        elif kind == 'cancel_result':
            requested = {str(item) for item in (data.get('order_ids') or ())
                         if item}
            canceled = {str(item) for item in (data.get('canceled') or ())
                        if item}
            failures = data.get('not_canceled')
            if provenance != 'exchange_cancel_response':
                continue
            if not isinstance(failures, dict) or failures:
                continue
            if not (isinstance(data.get('canceled'), (list, tuple))
                    and requested and canceled == requested
                    and requested <= order_ids):
                continue
            try:
                payload = _account_receipt_payload(event, 'cancel_orders')
                if (set(str(x) for x in (payload.get('order_ids') or ()))
                        != requested
                        or set(str(x) for x in (payload.get('canceled') or ()))
                        != canceled
                        or payload.get('not_canceled') != failures):
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            cancel_ts = _number(event.get('ts'))
            if cancel_ts is not None and cancel_ts > 0:
                valid_cancels.append(dict(
                    order_ids=requested, event_ts=cancel_ts))
        elif kind == 'order_replace_confirmed':
            old_order_id = str(data.get('old_order_id') or '').strip()
            new_order_id = str(data.get('new_order_id') or '').strip()
            if (not old_order_id or not new_order_id
                    or old_order_id == new_order_id):
                continue
            replace_ts = _number(event.get('ts'))
            if replace_ts is None or replace_ts <= 0:
                continue
            replace_links.append(dict(
                old_order_id=old_order_id,
                new_order_id=new_order_id,
                asset_id=str(data.get('asset_id') or '').strip(),
                condition_id=str(data.get('condition_id') or '').strip(),
                event_ts=replace_ts))
        elif kind == 'merge_confirmed':
            if (provenance != 'account_activity' or not data.get('tx_hash')):
                continue
            try:
                payload = _account_receipt_payload(event, 'account_activity')
                if (not _same_text(payload.get('tx_hash'), data.get('tx_hash'))
                        or not _same_text(payload.get('condition_id'),
                                          data.get('condition_id'))):
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            merges += 1
        elif kind == 'redeem_confirmed':
            if (provenance != 'account_activity' or not data.get('tx_hash')):
                continue
            try:
                payload = _account_receipt_payload(event, 'account_activity')
                if (not _same_text(payload.get('tx_hash'), data.get('tx_hash'))
                        or not _same_text(payload.get('condition_id'),
                                          data.get('condition_id'))):
                    continue
            except (TypeError, ValueError):
                continue
            valid_receipts += 1
            redeems += 1

    for order_id, accepted in accepted_orders.items():
        filled_size = fill_sizes_by_order.get(order_id, 0.0)
        if 0.0 < filled_size < accepted['size'] - 1e-9:
            partial += 1
    # Receipt-validated merge/redeem events must also be visible on the
    # independent account-activity page with the same transaction and market.
    def _activity_has_settlement(tx_hash, condition_id, activity_type):
        return any(
            str(row.get('activity_type') or '').upper() == activity_type
            and _same_text(row.get('tx_hash'), tx_hash)
            and _same_text(row.get('condition_id'), condition_id)
            for row in activity_evidence)

    merges = sum(
        1 for event in run_events
        if event.get('kind') == 'merge_confirmed'
        and _activity_has_settlement(
            (event.get('data') or {}).get('tx_hash'),
            (event.get('data') or {}).get('condition_id'), 'MERGE'))
    redeems = sum(
        1 for event in run_events
        if event.get('kind') == 'redeem_confirmed'
        and _activity_has_settlement(
            (event.get('data') or {}).get('tx_hash'),
            (event.get('data') or {}).get('condition_id'), 'REDEEM'))

    rebates = sum(
        1 for target in rebate_targets
        if any(
            str(row.get('activity_type') or '').upper()
            in ('REBATE', 'REWARD', 'MAKER_REBATE')
            and _same_text(row.get('tx_hash'), target['tx_hash'])
            and _economically_equal(row.get('amount'), target['amount'])
            for row in activity_evidence))

    evidence_times = [
        _number(event.get('ts'), 0.0) for event in run_events
        if event.get('kind') in (
            'order_accepted', 'order_rejected', 'fill_confirmed',
            'cancel_result', 'order_replace_confirmed',
            'position_snapshot', 'activity_snapshot', 'rebate_confirmed',
            'merge_confirmed', 'redeem_confirmed')
        and _number(event.get('ts'), 0.0) > 0
    ]
    run_window_s = (max(evidence_times) - min(evidence_times)
                    if evidence_times else None)
    run_window_ok = bool(
        run_window_s is not None and run_window_s <= SMOKE_MAX_WINDOW_S)

    fill_after_accepted = bool(fills and fill_event_times)
    snapshot_after_fill = bool(
        snapshot_times and fill_event_times
        and max(snapshot_times) > max(fill_event_times))
    activity_after_fill = bool(
        activity_times and fill_event_times
        and max(activity_times) > max(fill_event_times))
    cancel_after_accepted = False
    for cancel in valid_cancels:
        accepted_times = [
            accepted_orders[order_id]['event_ts']
            for order_id in cancel['order_ids']
            if order_id in accepted_orders]
        if (accepted_times
                and len(accepted_times) == len(cancel['order_ids'])
                and cancel['event_ts'] > max(accepted_times)):
            cancel_after_accepted = True

    replace_events = 0
    for link in replace_links:
        old = accepted_orders.get(link['old_order_id'])
        new = accepted_orders.get(link['new_order_id'])
        if not old or not new:
            continue
        if (not link['asset_id'] or not link['condition_id']
                or old['asset_id'] != link['asset_id']
                or new['asset_id'] != link['asset_id']
                or old['condition_id'] != link['condition_id']
                or new['condition_id'] != link['condition_id']
                or old['side'] != new['side']):
            continue
        cancel_times = [
            cancel['event_ts'] for cancel in valid_cancels
            if link['old_order_id'] in cancel['order_ids']]
        if not cancel_times:
            continue
        cancel_ts = max(cancel_times)
        if (cancel_ts > old['event_ts']
                and new['event_ts'] > cancel_ts
                and link['event_ts'] >= new['event_ts']):
            replace_events += 1

    smoke_notional_ok = fill_notional <= 100.0 + 1e-9
    linked_fill_ids = {
        fill['trade_id'] for fill in fill_activity_targets
        if any(_activity_links_fill(activity, fill)
               for activity in activity_evidence)
    }
    activity_links_fill = bool(fills and len(linked_fill_ids) == fills)
    receipt_evidence_complete = bool(
        fills and order_ids and partial and rejects and fees_amount and queue
        and snapshots and valid_cancels and replace_events and activity_rows
        and activity_links_fill and valid_receipts and smoke_notional_ok
        and fill_after_accepted and snapshot_after_fill
        and cancel_after_accepted and activity_after_fill and run_window_ok)
    return dict(
        kinds=dict(sorted(kinds.items())),
        run_id=run_id,
        run_evidence_events=len(evidence_times),
        run_window_s=run_window_s,
        run_window_ok=run_window_ok,
        fill_after_accepted=fill_after_accepted,
        snapshot_after_fill=snapshot_after_fill,
        cancel_after_accepted=cancel_after_accepted,
        activity_after_fill=activity_after_fill,
        account_confirmed_fills=0,
        receipt_backed_fills=fills,
        receipt_backed_orders=len(order_ids),
        receipt_backed_activity_rows=activity_rows,
        exchange_attestation_available=False,
        account_activity_rows=activity_rows,
        account_receipts=valid_receipts,
        fill_activity_links=len(linked_fill_ids),
        unique_order_ids=len(order_ids),
        partial_fill_events=partial,
        reject_events=rejects,
        fee_rate_observations=fees_rate,
        fee_amount_observations=fees_amount,
        rebate_events=rebates,
        queue_position_observations=queue,
        position_snapshots=snapshots,
        cancel_events=len(valid_cancels),
        cancel_replace_events=replace_events,
        merge_confirmed=merges,
        redeem_confirmed=redeems,
        fill_notional=fill_notional,
        small_live_smoke_notional_ok=smoke_notional_ok,
        receipt_evidence_complete=receipt_evidence_complete,
        small_live_smoke_complete=False,
    )


def _load_state(path):
    if not os.path.exists(path):
        return None, 'missing'
    try:
        state = pmlib.load_json_strict(path)
    except Exception as exc:
        return None, f'{type(exc).__name__}: {str(exc)[:200]}'
    if not isinstance(state, dict):
        return None, 'state is not an object'
    if not isinstance(state.get('profile'), str) or not state['profile'].strip():
        return None, 'state.profile is missing'
    if 'last_trade_ts' not in state:
        return None, 'state.last_trade_ts is missing'
    for field in ('tok_pairs', '_books_last', 'quoted_tokens'):
        if field not in state:
            return None, f'state.{field} is missing'
    try:
        import live
        live._validate_live_state(state)
    except Exception as exc:
        return None, f'{type(exc).__name__}: {str(exc)[:200]}'
    return state, None


def audit_live_evidence(state_path=DEFAULT_STATE, ledger_path=DEFAULT_LEDGER,
                        env=None):
    env = os.environ if env is None else env
    creds = credential_status(env)
    state, state_error = _load_state(state_path)
    errors = []
    if state_error and state_error != 'missing':
        errors.append(f'state: {state_error}')
    events = []
    ledger_error = None
    ledger_exists = os.path.exists(ledger_path)
    try:
        events = load_ledger_events(ledger_path)
    except Exception as exc:
        ledger_error = f'{type(exc).__name__}: {str(exc)[:200]}'
        errors.append(f'ledger: {ledger_error}')
    if ledger_exists and not events and not ledger_error:
        errors.append('ledger has no events')
    evidence = event_summary(events)
    wallets = {str(e.get('wallet') or '').lower() for e in events}
    profiles = {str(e.get('profile') or '') for e in events}
    state_profile = str((state or {}).get('profile') or '')
    ledger_identity_ok = bool(
        events and len(wallets) == 1 and '' not in wallets
        and all(_ADDRESS_RE.fullmatch(wallet) for wallet in wallets)
        and len(profiles) == 1 and '' not in profiles)
    state_ledger_identity_ok = bool(
        ledger_identity_ok and state_profile and profiles == {state_profile})
    credential_funder = str(
        env.get('POLY_FUNDER') or env.get('POLYMARKET_DEPOSIT_WALLET')
        or '').strip().lower()
    credential_signer = _credential_signer(env)
    credential_ledger_wallet_match = bool(
        _ADDRESS_RE.fullmatch(credential_funder)
        and len(wallets) == 1 and credential_funder in wallets)
    identity_events = [
        event for event in events
        if event.get('kind') == 'client_identity'
        and evidence.get('run_id')
        and str(event.get('run_id') or '').strip() == evidence['run_id']]
    client_identity_credential_bound = False
    if len(identity_events) == 1:
        event = identity_events[0]
        data = event.get('data') if isinstance(event.get('data'), dict) else {}
        identity_wallet = str(data.get('wallet') or '').strip().lower()
        identity_signer = str(data.get('signer') or '').strip().lower()
        expected_funder = str(data.get('expected_funder') or '').strip().lower()
        expected_signer = str(data.get('expected_signer') or '').strip().lower()
        client_identity_credential_bound = bool(
            data.get('verified') is True
            and data.get('source') == 'secureclient_create'
            and _ADDRESS_RE.fullmatch(identity_wallet)
            and _ADDRESS_RE.fullmatch(identity_signer)
            and _ADDRESS_RE.fullmatch(expected_funder)
            and _ADDRESS_RE.fullmatch(expected_signer)
            and identity_wallet == expected_funder == credential_funder
            and str(event.get('wallet') or '').strip().lower() == identity_wallet
            and credential_signer is not None
            and identity_signer == expected_signer == credential_signer)
    evidence['ledger_identity_ok'] = ledger_identity_ok
    evidence['state_ledger_identity_ok'] = state_ledger_identity_ok
    evidence['credential_ledger_wallet_match'] = credential_ledger_wallet_match
    evidence['client_identity_credential_bound'] = (
        client_identity_credential_bound)
    evidence['client_identity_ok'] = False
    evidence['exchange_signed_client_identity'] = False
    evidence['client_identity_events'] = len(identity_events)
    evidence['ledger_wallets'] = len(wallets)
    evidence['ledger_profiles'] = len(profiles)
    gaps = []
    if not creds['live_credentials_complete']:
        gaps.append('PRIVATE_KEY/POLY_FUNDER credentials are missing or malformed')
    if not creds['live_unlock_present']:
        gaps.append('POLY_ALLOW_LIVE=1 authorization unlock is absent')
    if state_error == 'missing':
        gaps.append('canonical live state file is missing')
    if not ledger_exists:
        gaps.append('canonical live ledger file is missing')
    if evidence['receipt_backed_fills'] == 0:
        gaps.append('no receipt-backed fill evidence')
    if evidence['account_activity_rows'] == 0:
        gaps.append('no non-empty account activity evidence')
    if evidence['fill_activity_links'] == 0:
        gaps.append('no account activity linked to a receipt-backed fill')
    if evidence['account_receipts'] == 0:
        gaps.append('no independently validated account receipts')
    if evidence['position_snapshots'] == 0:
        gaps.append('no non-empty row-valid position snapshot')
    if evidence['unique_order_ids'] == 0:
        gaps.append('no exchange order IDs')
    if evidence['partial_fill_events'] == 0:
        gaps.append('no receipt-backed partial-fill evidence')
    if evidence['reject_events'] == 0:
        gaps.append('no exchange reject/failure evidence')
    if evidence['fee_amount_observations'] + evidence['rebate_events'] == 0:
        gaps.append('no actual fee/rebate amount evidence')
    if not state_ledger_identity_ok:
        gaps.append('state/ledger wallet/profile identity is missing or inconsistent')
    if not credential_ledger_wallet_match:
        gaps.append('ledger wallet does not match the explicit funder credential')
    if not client_identity_credential_bound:
        gaps.append('client wallet/signer identity is missing or inconsistent')
    gaps.append(
        'local receipts and client_identity are not exchange-signed; '
        'exchange attestation is unavailable')
    if evidence['cancel_events'] == 0:
        gaps.append('no confirmed exchange cancel evidence')
    if evidence['cancel_replace_events'] == 0:
        gaps.append('no linked cancel+new-order replacement evidence')
    if not evidence['small_live_smoke_notional_ok']:
        gaps.append('recorded fill notional exceeds the small-smoke bound')
    if evidence['queue_position_observations'] == 0:
        gaps.append('no account queue position evidence')
    if not evidence['run_window_ok']:
        gaps.append('small live smoke evidence is not within one bounded run window')
    if not evidence['fill_after_accepted']:
        gaps.append('no fill ordered after its accepted order')
    if not evidence['snapshot_after_fill']:
        gaps.append('no position snapshot after the fill')
    if not evidence['cancel_after_accepted']:
        gaps.append('no cancel ordered after its accepted order')
    if not evidence['activity_after_fill']:
        gaps.append('no account activity after the fill')
    if not evidence['receipt_evidence_complete']:
        gaps.append('small live smoke receipt evidence is incomplete or absent')
    if not evidence['small_live_smoke_complete']:
        gaps.append('small live smoke is not exchange-attested')
    if errors:
        status = 'BLOCKED / INVALID EVIDENCE'
    elif (not creds['live_credentials_complete'] or state is None
          or not ledger_exists):
        status = 'BLOCKED / NOT READY'
    elif (not evidence['ledger_identity_ok']
          or not evidence['state_ledger_identity_ok']
          or not evidence['credential_ledger_wallet_match']
          or not evidence['client_identity_credential_bound']):
        status = 'BLOCKED / INVALID EVIDENCE'
    elif evidence['receipt_evidence_complete']:
        status = 'BLOCKED / UNVERIFIED EXCHANGE RECEIPTS'
    else:
        status = 'BLOCKED / EVIDENCE GAPS'
    return dict(
        status=status,
        research_only=True,
        live_orders_submitted_by_this_audit=0,
        credentials=creds,
        authorization_unlock=creds['live_unlock_present'],
        state=dict(path=state_path, present=state is not None,
                   size=(os.path.getsize(state_path)
                         if os.path.exists(state_path) else None)),
        ledger=dict(path=ledger_path, present=ledger_exists,
                    size=(os.path.getsize(ledger_path)
                          if ledger_exists else None),
                    events=len(events), error=ledger_error),
        evidence=evidence,
        evidence_gaps=gaps,
        errors=errors,
        note=('Local receipts prove ledger consistency only. They are not '
              'exchange-signed, so this audit can never authorize live money '
              'or relax production gates.'),
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--state-path', default=DEFAULT_STATE)
    ap.add_argument('--ledger-path', default=DEFAULT_LEDGER)
    ap.add_argument('--json', default=None)
    args = ap.parse_args()
    out = audit_live_evidence(args.state_path, args.ledger_path)
    print(f"status: {out['status']}")
    print('credentials: ' + ', '.join(
        f'{k}={str(v).lower()}' for k, v in out['credentials'].items()))
    ev = out['evidence']
    print(f"ledger events: {out['ledger']['events']}  "
          f"receipt-backed fills: {ev['receipt_backed_fills']}  "
          f"exchange-confirmed fills: {ev['account_confirmed_fills']}  "
          f"orders: {ev['unique_order_ids']}  "
          f"partial: {ev['partial_fill_events']}  "
          f"rejects: {ev['reject_events']}  "
          f"fees: {ev['fee_amount_observations']}  "
          f"cancels: {ev['cancel_events']}  "
          f"replacements: {ev['cancel_replace_events']}  "
          f"queue: {ev['queue_position_observations']}")
    print(f"run: {ev.get('run_id')}  window_s: {ev.get('run_window_s')}  "
          f"receipt evidence complete: "
          f"{str(ev.get('receipt_evidence_complete')).lower()}")
    for gap in out['evidence_gaps']:
        print('GAP', gap)
    for error in out['errors']:
        print('ERROR', error)
    if args.json:
        with open(args.json, 'w') as fh:
            json.dump(out, fh, indent=1, sort_keys=True)
        print('wrote', args.json)
    return 0 if out['status'].startswith('READY') else 1


if __name__ == '__main__':
    raise SystemExit(main())
