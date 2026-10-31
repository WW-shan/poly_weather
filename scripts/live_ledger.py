#!/usr/bin/env python3
"""Append-only ledger and reconciliation helpers for the live desk.

The live process must not rely on its atomically-rewritten ``state.json`` as
the only record of what happened.  A crash between placing an order, receiving
a fill, and saving the cursor would otherwise lose evidence or double-book the
same trade on restart.

This module deliberately keeps the accounting primitive small:

* every event is one JSON object on one line, written with a single append and
  fsync;
* events that have a stable natural key get a deterministic ``event_id`` and
  are idempotent across retries/restarts;
* wallet fills are identified by the CLOB trade id, merge/redeem by tx hash,
  and order responses by order id;
* the ledger never marks open positions or estimates settlement P&L.

The audit helper compares the ledger with authoritative wallet endpoints.  It
does not replace the exchange as the source of truth: position snapshots and
account trades are used to detect missing/duplicate events, and a failed audit
must block new real-money orders.
"""
import datetime as dt
import fcntl
import hashlib
import hmac
import json
import math
import os
import threading
import time
import uuid


SCHEMA = 'poly_weather.live_ledger.v1'
ACCOUNT_RECEIPT_SCHEMA = 'poly_weather.account_receipt.v1'
EPS = 1e-9
TX_RECOVERY_WINDOW_S = 3600.0


def _g(row, *names, default=None):
    for name in names:
        if isinstance(row, dict):
            if name in row:
                return row[name]
        elif hasattr(row, name):
            return getattr(row, name)
    return default


def _number(value, default=0.0):
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if math.isfinite(out) else default


def _text(value, default=''):
    if value is None:
        return default
    if hasattr(value, 'value'):
        value = value.value
    return str(value)


def epoch(value):
    """Epoch seconds from an SDK timestamp."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value = float(value)
        return value if math.isfinite(value) else 0.0
    if isinstance(value, dt.datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=dt.timezone.utc)
        return value.timestamp()
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.timestamp()
    except (TypeError, ValueError, OverflowError):
        return 0.0


def iso(ts):
    if ts is None:
        return None
    return dt.datetime.fromtimestamp(float(ts), dt.timezone.utc).isoformat()


def _jsonable(value):
    """Convert SDK models/Decimals/Timestamps into strict JSON values."""
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError('non-finite float is not ledger-safe')
        return value
    if isinstance(value, dt.datetime):
        return iso(epoch(value))
    if hasattr(value, 'value') and not isinstance(value, (dict, list, tuple)):
        return _jsonable(value.value)
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if hasattr(value, 'model_dump'):
        return _jsonable(value.model_dump(mode='json'))
    if hasattr(value, '__dict__'):
        return _jsonable(vars(value))
    return str(value)


def _key_json(key):
    if isinstance(key, (list, tuple)):
        key = list(key)
    return json.dumps(key, sort_keys=True, separators=(',', ':'), default=str)


def event_id(kind, wallet, key):
    raw = f'{kind}\0{wallet or ""}\0{_key_json(key)}'.encode('utf-8')
    return hashlib.sha256(raw).hexdigest()[:32]


def _canonical_payload(payload):
    return json.dumps(
        _jsonable(payload), sort_keys=True, separators=(',', ':'),
        ensure_ascii=False).encode('utf-8')


def make_account_receipt(endpoint, account, payload, observed_at=None):
    """Bind normalized account evidence to an immutable raw-payload digest.

    This proves that the ledger record and its embedded account payload agree.
    An offline ledger cannot cryptographically prove who authored the file; the
    audit therefore also cross-checks every derived field and exchange identity
    instead of trusting the presence of a provenance string alone.
    """
    endpoint = _text(endpoint, '').strip()
    account = _text(account, '').strip().lower()
    if not endpoint:
        raise ValueError('account receipt endpoint is required')
    if not account:
        raise ValueError('account receipt account is required')
    stamp = time.time() if observed_at is None else float(observed_at)
    if not math.isfinite(stamp) or stamp <= 0:
        raise ValueError('account receipt observed_at is invalid')
    normalized = _jsonable(payload)
    if not isinstance(normalized, (dict, list)):
        raise ValueError('account receipt payload must be an object or list')
    return dict(
        schema=ACCOUNT_RECEIPT_SCHEMA,
        source='polymarket_sdk',
        endpoint=endpoint,
        account=account,
        observed_at=stamp,
        payload=normalized,
        payload_sha256=hashlib.sha256(
            _canonical_payload(normalized)).hexdigest(),
    )


def validate_account_receipt(receipt, *, expected_endpoint=None,
                             expected_account=None, expected_payload=None):
    """Validate receipt structure, digest, endpoint/account, and payload.

    Returns the embedded payload.  Raises ``ValueError`` on any mismatch so
    callers fail closed rather than counting self-asserted provenance.
    """
    if not isinstance(receipt, dict):
        raise ValueError('account receipt is missing or not an object')
    if receipt.get('schema') != ACCOUNT_RECEIPT_SCHEMA:
        raise ValueError('account receipt schema is invalid')
    if receipt.get('source') != 'polymarket_sdk':
        raise ValueError('account receipt source is not the exchange SDK')
    endpoint = _text(receipt.get('endpoint'), '').strip()
    if not endpoint or (expected_endpoint and endpoint != expected_endpoint):
        raise ValueError('account receipt endpoint does not match')
    account = _text(receipt.get('account'), '').strip().lower()
    expected = _text(expected_account, '').strip().lower()
    if not account or (expected and account != expected):
        raise ValueError('account receipt account does not match')
    stamp = _number(receipt.get('observed_at'), None)
    if stamp is None or stamp <= 0:
        raise ValueError('account receipt observed_at is invalid')
    payload = receipt.get('payload')
    if not isinstance(payload, (dict, list)):
        raise ValueError('account receipt payload is invalid')
    digest = _text(receipt.get('payload_sha256'), '').strip().lower()
    if not digest or len(digest) != 64 or any(
            ch not in '0123456789abcdef' for ch in digest):
        raise ValueError('account receipt payload hash is malformed')
    actual = hashlib.sha256(_canonical_payload(payload)).hexdigest()
    if not hmac.compare_digest(digest, actual):
        raise ValueError('account receipt payload hash does not match')
    if expected_payload is not None:
        if (_canonical_payload(payload)
                != _canonical_payload(expected_payload)):
            raise ValueError('account receipt payload does not match event fields')
    return payload


def trade_key(trade):
    """Stable trade identity, matching ``live._trade_key`` semantics."""
    ident = _g(trade, 'id', 'trade_id', default=None)
    if ident is not None and str(ident):
        return ('id', str(ident))
    return ('row', int(epoch(_g(trade, 'matched_at', 'match_time',
                                'created_at', 'timestamp'))),
            _text(_g(trade, 'asset_id', 'asset', default='')),
            _text(_g(trade, 'side', default='')),
            _text(_g(trade, 'price', default='')),
            _text(_g(trade, 'size', default='')),
            _text(_g(trade, 'transaction_hash', 'tx_hash', default='')))


def attribute_own_fill(trade, wallet=None):
    """Return a maker trade with only this wallet's own matched slice.

    The CLOB account-trades row for a maker reports the taker's total ``size``
    and the taker's side.  The maker's economic fill is the sum of the
    ``maker_orders`` entries whose maker address (or owner) is this wallet.
    The side, price, asset and outcome must come from those entries, not from
    the taker fields: a mint can fill our maker order on the opposite token.
    Taker rows already describe our own fill and are returned unchanged.
    """
    if isinstance(trade, dict) and trade.get('_own_fill') is True:
        return trade
    trader_side = _text(_g(trade, 'trader_side', default=''), '').strip().upper()
    if trader_side in ('', 'TAKER'):
        return trade
    if trader_side != 'MAKER':
        raise ValueError(f'unknown trader_side {trader_side!r}')
    makers = _g(trade, 'maker_orders', default=None)
    if not isinstance(makers, (list, tuple)) or not makers:
        raise ValueError('maker trade has no maker_orders')
    wallet_l = _text(wallet, '').strip().lower()
    if not wallet_l:
        raise ValueError('maker trade attribution requires the trading wallet')

    ours = []
    for maker in makers:
        addresses = {
            _text(_g(maker, 'maker_address', default=''), '').strip().lower(),
            _text(_g(maker, 'owner', default=''), '').strip().lower(),
        }
        if wallet_l in addresses:
            ours.append(maker)
    if not ours:
        raise ValueError(
            f'maker trade has no maker slice for wallet {wallet_l}')

    condition_id = _g(trade, 'condition_id', 'conditionId', 'market', default=None)
    condition_l = _text(condition_id, '').strip().lower()
    top_asset = _text(
        _g(trade, 'asset_id', 'token_id', default=''), '').strip()
    top_outcome = _text(_g(trade, 'outcome', default=''), '').strip()
    size = 0.0
    notional = 0.0
    fee_weighted = 0.0
    fee_rate_seen = False
    actual_fee = 0.0
    actual_fee_seen = False
    side = None
    asset_id = None
    outcome = None
    order_ids = []
    order_amounts = {}
    for maker in ours:
        qty = _number(_g(maker, 'matched_amount', 'size', default=None), None)
        price = _number(_g(maker, 'price', default=None), None)
        maker_side = _text(_g(maker, 'side', default=''), '').strip().upper()
        maker_asset = _text(
            _g(maker, 'asset_id', 'token_id', default=''), '').strip()
        maker_condition = _text(
            _g(maker, 'condition_id', 'conditionId', 'market', default=''),
            '').strip()
        maker_outcome = _text(_g(maker, 'outcome', default=''), '').strip()
        if (qty is None or not math.isfinite(qty) or qty <= EPS
                or price is None or not math.isfinite(price)
                or not 0.0 <= price <= 1.0
                or maker_side not in ('BUY', 'SELL')
                or not maker_asset):
            raise ValueError('maker trade has an invalid own maker slice')
        if side is not None and maker_side != side:
            raise ValueError('maker trade has conflicting own sides')
        if asset_id is not None and maker_asset != asset_id:
            raise ValueError('maker trade has conflicting own assets')
        if (maker_condition and condition_l
                and maker_condition.lower() != condition_l):
            raise ValueError('maker slice condition does not match trade')
        if maker_outcome:
            if (outcome is not None
                    and maker_outcome.lower() != outcome.lower()):
                raise ValueError('maker trade has conflicting own outcomes')
            outcome = maker_outcome
        side = maker_side
        asset_id = maker_asset
        size += qty
        notional += qty * price
        fee = _number(_g(maker, 'fee_rate_bps', default=None), None)
        if fee is not None:
            fee_rate_seen = True
            fee_weighted += qty * max(0.0, fee)
        fee_amount = _g(maker, 'fee_usdc', 'fee_amount', 'fee_paid',
                        default=None)
        if fee_amount is not None:
            actual_fee += _number(fee_amount, 0.0)
            actual_fee_seen = True
        order_id = _text(_g(maker, 'order_id', 'id', default=''), '')
        if order_id:
            order_ids.append(order_id)
            order_amounts[order_id] = order_amounts.get(order_id, 0.0) + qty
    if size <= EPS:
        raise ValueError('maker trade has no positive own matched size')
    if outcome is None and asset_id == top_asset:
        # The top-level outcome belongs to the taker.  It is only safe to use
        # as a fallback when our fill is on the same token.
        outcome = top_outcome

    return {
        'id': _g(trade, 'id', 'trade_id', default=None),
        'trade_id': _g(trade, 'id', 'trade_id', default=None),
        'condition_id': condition_id,
        'market': condition_id,
        'asset_id': asset_id,
        'token_id': asset_id,
        'outcome': outcome or None,
        'side': side,
        'trader_side': 'MAKER',
        'price': notional / size,
        'size': size,
        'fee_rate_bps': (fee_weighted / size) if fee_rate_seen else None,
        'actual_fee_usdc': (actual_fee if actual_fee_seen else
                            _number(_g(trade, 'fee_usdc', 'fee_amount',
                                       'fee_paid', default=None), None)),
        'status': _g(trade, 'status', default=None),
        'transaction_hash': _g(trade, 'transaction_hash', 'tx_hash', default=None),
        'tx_hash': _g(trade, 'transaction_hash', 'tx_hash', default=None),
        'matched_at': _g(trade, 'matched_at', 'match_time', 'created_at', default=None),
        'taker_order_id': _g(trade, 'taker_order_id', 'order_id', default=None),
        'maker_order_ids': order_ids,
        'maker_order_amounts': order_amounts,
        'raw_side': _g(trade, 'side', default=None),
        'raw_size': _g(trade, 'size', default=None),
        'raw_price': _g(trade, 'price', default=None),
        '_own_fill': True,
    }


def normalize_trade(trade):
    status = _g(trade, 'status', default=None)
    if status is not None:
        status = _text(status).upper()
        if status.startswith('TRADE_STATUS_'):
            status = status[len('TRADE_STATUS_'):]
    return dict(
        trade_id=_text(_g(trade, 'id', 'trade_id', default='')) or None,
        trade_key=list(trade_key(trade)),
        order_id=_text(
            _g(trade, 'taker_order_id', default=None)
            or _g(trade, 'order_id', default=None)) or None,
        condition_id=_text(_g(trade, 'condition_id', 'conditionId',
                              'market', default='')) or None,
        asset_id=_text(_g(trade, 'asset_id', 'asset', 'token_id',
                          default='')) or None,
        outcome=_text(_g(trade, 'outcome', default='')) or None,
        side=_text(_g(trade, 'side', default='')) or None,
        trader_side=_text(_g(trade, 'trader_side', default='')) or None,
        status=status,
        price=_number(_g(trade, 'price', default=0.0)),
        size=_number(_g(trade, 'size', default=0.0)),
        fee_rate_bps=_number(
            _g(trade, 'fee_rate_bps', default=None), None),
        actual_fee_usdc=_number(
            _g(trade, 'fee_usdc', 'fee_amount', 'fee_paid', default=None),
            None),
        tx_hash=_text(_g(trade, 'transaction_hash', 'tx_hash',
                         default='')) or None,
        matched_at=epoch(_g(trade, 'matched_at', 'match_time',
                            'created_at', 'timestamp')),
        maker_order_ids=_jsonable(_g(trade, 'maker_order_ids', default=()) or ()),
        maker_order_amounts=_jsonable(
            _g(trade, 'maker_order_amounts', default={}) or {}),
    )


def normalize_position(row):
    return dict(
        wallet=_text(_g(row, 'wallet', 'proxy_wallet', 'proxyWallet',
                        default='')) or None,
        asset_id=_text(_g(row, 'asset_id', 'token_id', default='')) or None,
        condition_id=_text(_g(row, 'condition_id', 'conditionId',
                              default='')) or None,
        outcome=_text(_g(row, 'outcome', default='')) or None,
        size=_number(_g(row, 'current_size', 'size', default=0.0)),
        avg_price=_number(_g(row, 'avg_price', 'avgPrice', default=0.0)),
        entry_cost=_number(_g(row, 'entry_cost_usdc', default=0.0)),
        current_value=_number(_g(row, 'current_value', default=0.0)),
        redeemable=bool(_g(row, 'redeemable', default=False)),
        mergeable=bool(_g(row, 'mergeable', default=False)),
        status=_text(_g(row, 'status', default='')) or None,
        slug=_text(_g(row, 'slug', default='')) or None,
        title=_text(_g(row, 'title', default='')) or None,
    )


def settlement_row_key(row):
    """Stable identity for one settlement leg, independent of API ordering."""
    asset = _text(_g(row, 'asset_id', 'token_id', default='')) or ''
    if asset:
        return ('asset', asset)
    return ('cond_outcome',
            _text(_g(row, 'condition_id', 'conditionId', default='')).lower(),
            _text(_g(row, 'outcome', default='')).lower())


def normalize_order(row):
    return dict(
        wallet=_text(_g(row, 'owner', 'maker_address', 'wallet',
                        default='')) or None,
        order_id=_text(_g(row, 'id', 'order_id', default='')) or None,
        condition_id=_text(_g(row, 'condition_id', 'conditionId',
                              'market', default='')) or None,
        asset_id=_text(_g(row, 'asset_id', 'token_id', default='')) or None,
        side=_text(_g(row, 'side', default='')) or None,
        price=_number(_g(row, 'price', default=0.0)),
        original_size=_number(_g(row, 'original_size', 'size', default=0.0)),
        size_matched=_number(_g(row, 'size_matched', default=0.0)),
        remaining=_number(_g(row, 'remaining_size', default=0.0)),
        outcome=_text(_g(row, 'outcome', default='')) or None,
        status=_text(_g(row, 'status', default='')) or None,
        queue_position=_number(
            _g(row, 'queue_position', 'queue_pos', default=None), None),
        created_at=epoch(_g(row, 'created_at', default=None)),
    )


def normalize_activity(row):
    return dict(
        wallet=_text(_g(row, 'wallet', 'proxy_wallet', 'proxyWallet',
                        'user', 'account', default='')) or None,
        activity_type=_text(
            _g(row, 'type', 'activity_type', default='')).upper() or None,
        timestamp=epoch(_g(row, 'timestamp', default=None)),
        tx_hash=_text(_g(row, 'transaction_hash', 'tx_hash',
                         default='')) or None,
        condition_id=_text(_g(row, 'condition_id', 'conditionId',
                              default='')) or None,
        asset_id=_text(_g(row, 'asset_id', 'token_id', default='')) or None,
        side=_text(_g(row, 'side', default='')) or None,
        shares=_number(_g(row, 'shares', 'size', default=0.0)),
        amount=_number(_g(row, 'amount', 'usdc_size', default=0.0)),
        price=_number(_g(row, 'price', default=0.0)),
    )



TRADE_STATUSES = frozenset({
    'MATCHED', 'MATCHED_NOT_BROADCASTED', 'MINED', 'RETRYING',
    'CONFIRMED', 'FAILED',
})


def _valid_price(value):
    number = _number(value, None)
    return number is not None and 0.0 < number <= 1.0


def validate_trade_row(row, *, require_status=True):
    """Reject an account trade lacking the fields required for reconciliation."""
    ident = _text(_g(row, 'id', 'trade_id', default='')).strip()
    asset = _text(_g(row, 'asset_id', 'asset', 'token_id', default='')).strip()
    condition = _text(_g(row, 'condition_id', 'conditionId', 'market',
                         default='')).strip()
    side = _text(_g(row, 'side', default='')).strip().upper()
    price = _number(_g(row, 'price', default=None), None)
    size = _number(_g(row, 'size', default=None), None)
    matched_at = epoch(_g(row, 'matched_at', 'match_time', 'created_at',
                          'timestamp'))
    if not ident:
        raise ValueError('malformed account trade: missing trade id')
    if not asset:
        raise ValueError('malformed account trade: missing asset id')
    if not condition:
        raise ValueError('malformed account trade: missing condition id')
    if side not in ('BUY', 'SELL'):
        raise ValueError('malformed account trade: invalid side')
    if price is None or not math.isfinite(price) or not 0.0 < price <= 1.0:
        raise ValueError('malformed account trade: invalid price')
    if size is None or not math.isfinite(size) or size <= 0:
        raise ValueError('malformed account trade: invalid size')
    if matched_at <= 0:
        raise ValueError('malformed account trade: invalid timestamp')
    status = _text(_g(row, 'status', default='')).strip().upper()
    if status.startswith('TRADE_STATUS_'):
        status = status[len('TRADE_STATUS_'):]
    if require_status and status not in TRADE_STATUSES:
        raise ValueError('malformed account trade: invalid status')
    return True


def validate_order_row(row):
    """Reject an open-order row that cannot prove authenticated exposure."""
    oid = _text(_g(row, 'id', 'order_id', default='')).strip()
    asset = _text(_g(row, 'asset_id', 'asset', 'token_id', default='')).strip()
    condition = _text(_g(row, 'condition_id', 'conditionId', 'market',
                         default='')).strip()
    side = _text(_g(row, 'side', default='')).strip().upper()
    price = _number(_g(row, 'price', default=None), None)
    size = _number(_g(row, 'original_size', 'size', default=None), None)
    status = _text(_g(row, 'status', default='')).strip()
    created_at = epoch(_g(row, 'created_at', 'timestamp'))
    if not oid:
        raise ValueError('malformed open order: missing order id')
    if not asset:
        raise ValueError('malformed open order: missing asset id')
    if not condition:
        raise ValueError('malformed open order: missing condition id')
    if side not in ('BUY', 'SELL'):
        raise ValueError('malformed open order: invalid side')
    if price is None or not math.isfinite(price) or not 0.0 < price <= 1.0:
        raise ValueError('malformed open order: invalid price')
    if size is None or not math.isfinite(size) or size <= 0:
        raise ValueError('malformed open order: invalid size')
    if not status:
        raise ValueError('malformed open order: missing status')
    if created_at <= 0:
        raise ValueError('malformed open order: invalid timestamp')
    return True


def validate_position_row(row):
    """Reject a held-position row without usable attribution or cost."""
    asset = _text(_g(row, 'asset_id', 'asset', 'token_id', default='')).strip()
    condition = _text(_g(row, 'condition_id', 'conditionId', 'market',
                         default='')).strip()
    outcome = _text(_g(row, 'outcome', 'leg', default='')).strip().lower()
    size = _number(_g(row, 'current_size', 'size', default=None), None)
    avg_price = _number(_g(row, 'avg_price', 'avgPrice', default=None), None)
    if not asset:
        raise ValueError('malformed position: missing asset id')
    if not condition:
        raise ValueError('malformed position: missing condition id')
    if outcome not in ('yes', 'no'):
        raise ValueError('malformed position: invalid outcome/leg')
    if size is None or not math.isfinite(size) or size <= 0:
        raise ValueError('malformed position: invalid size')
    if (avg_price is None or not math.isfinite(avg_price)
            or not 0.0 < avg_price <= 1.0):
        raise ValueError('malformed position: invalid avg price')
    return True


def validate_activity_row(row):
    """Reject account activity without identity, timestamp, tx, or amounts."""
    activity_type = _text(_g(row, 'type', 'activity_type', default='')).upper()
    account = _text(_g(row, 'wallet', 'proxy_wallet', 'proxyWallet', 'user',
                       'account', default='')).strip()
    timestamp = epoch(_g(row, 'timestamp', 'created_at'))
    tx_hash = _text(_g(row, 'transaction_hash', 'tx_hash', default='')).strip()
    amount = _number(_g(row, 'amount', 'usdc_size', default=None), None)
    shares = _number(_g(row, 'shares', 'size', default=None), None)
    price = _number(_g(row, 'price', default=None), None)
    if not activity_type:
        raise ValueError('malformed account activity: missing type')
    if not account:
        raise ValueError('malformed account activity: missing account identity')
    if timestamp <= 0:
        raise ValueError('malformed account activity: invalid timestamp')
    if not tx_hash:
        raise ValueError('malformed account activity: missing transaction hash')
    if amount is not None and (not math.isfinite(amount) or amount < 0):
        raise ValueError('malformed account activity: invalid amount')
    if shares is not None and (not math.isfinite(shares) or shares < 0):
        raise ValueError('malformed account activity: invalid shares')
    if price is not None and (not math.isfinite(price)
                              or not 0.0 <= price <= 1.0):
        raise ValueError('malformed account activity: invalid price')
    if activity_type == 'TRADE':
        if (shares is None or shares <= 0 or price is None
                or not 0.0 < price <= 1.0):
            raise ValueError('malformed account activity: incomplete trade')
        asset = _text(_g(row, 'asset_id', 'token_id', default='')).strip()
        condition = _text(_g(row, 'condition_id', 'conditionId',
                             default='')).strip()
        side = _text(_g(row, 'side', default='')).strip().upper()
        if not asset or not condition or side not in ('BUY', 'SELL'):
            raise ValueError('malformed account activity: incomplete trade identity')
    elif activity_type in ('MERGE', 'REDEEM', 'SPLIT', 'CONVERSION'):
        if amount is None or amount <= 0:
            raise ValueError('malformed account activity: non-positive amount')
    elif (amount is None or amount <= 0) and (shares is None or shares <= 0):
        raise ValueError('malformed account activity: missing positive amount')
    return True


def _bounded(keys, limit=8000):
    return [list(k) if isinstance(k, tuple) else k
            for k in list(dict.fromkeys(keys))[-limit:]]


def _synchronized(method):
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    wrapped.__name__ = method.__name__
    wrapped.__doc__ = method.__doc__
    return wrapped


class LiveLedger:
    """Strict, append-only JSONL ledger with idempotent event ids."""

    def __init__(self, path, wallet=None, profile=None, run_id=None,
                 repair=True):
        self.path = str(path)
        self.wallet = _text(wallet, '') or None
        self.profile = _text(profile, '') or None
        self.run_id = run_id or uuid.uuid4().hex
        self._events = []
        self._ids = set()
        self._lock = threading.RLock()
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        self._load_and_repair_tail(repair=repair)

    def _load_and_repair_tail(self, repair=True):
        try:
            with open(self.path, 'rb') as fh:
                raw = fh.read()
        except FileNotFoundError:
            return
        if not raw:
            return
        complete = raw
        if not raw.endswith(b'\n'):
            last_nl = raw.rfind(b'\n')
            tail = raw[last_nl + 1:]
            try:
                json.loads(tail.decode('utf-8'))
            except (UnicodeDecodeError, ValueError):
                complete = raw[:last_nl + 1] if last_nl >= 0 else b''
                if repair:
                    with open(self.path, 'r+b') as fh:
                        fh.truncate(len(complete))
                    print(f'WARN: repaired partial live-ledger tail: {self.path}',
                          flush=True)
                else:
                    raise ValueError(
                        f'{self.path}: final ledger row is torn or lacks a newline; '
                        'repair=False refuses to append or audit')
            else:
                if not repair:
                    raise ValueError(
                        f'{self.path}: valid final ledger row has no newline; '
                        'refusing read-only append/audit ambiguity')
                self._append_missing_newline_locked()
                with open(self.path, 'rb') as fh:
                    complete = fh.read()
        for lineno, line in enumerate(complete.splitlines(), 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line.decode('utf-8'))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError(
                    f'{self.path}:{lineno}: invalid ledger JSON: {exc}') from exc
            self._validate_event(event, lineno)
            if self.wallet and _text(event.get('wallet')).lower() != self.wallet.lower():
                raise ValueError(
                    f'{self.path}:{lineno}: ledger wallet '
                    f'{event.get("wallet")!r} != configured {self.wallet!r}')
            if self.profile and _text(event.get('profile')) != self.profile:
                raise ValueError(
                    f'{self.path}:{lineno}: ledger profile '
                    f'{event.get("profile")!r} != configured {self.profile!r}')
            ident = event['event_id']
            if ident in self._ids:
                raise ValueError(
                    f'{self.path}:{lineno}: duplicate event_id {ident}')
            self._ids.add(ident)
            self._events.append(event)

    def _append_missing_newline_locked(self):
        """Repair a valid final row under the same lock used by append()."""
        fd = os.open(self.path, os.O_RDWR | os.O_APPEND)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            size = os.fstat(fd).st_size
            raw = os.pread(fd, size, 0)
            if not raw or raw.endswith(b'\n'):
                return
            last_nl = raw.rfind(b'\n')
            tail = raw[last_nl + 1:]
            try:
                json.loads(tail.decode('utf-8'))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError(
                    f'{self.path}: refusing to repair an invalid ledger tail') from exc
            wrote = os.write(fd, b'\n')
            if wrote != 1:
                raise OSError('short write while repairing ledger tail newline')
            os.fsync(fd)
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)

    @staticmethod
    def _validate_event(event, lineno):
        if not isinstance(event, dict):
            raise ValueError(f'ledger line {lineno} is not an object')
        if event.get('schema') != SCHEMA:
            raise ValueError(f'ledger line {lineno} has wrong schema')
        for key in ('event_id', 'kind', 'ts'):
            if key not in event:
                raise ValueError(f'ledger line {lineno} has no {key}')
        if not isinstance(event['event_id'], str) or not event['event_id']:
            raise ValueError(f'ledger line {lineno} has invalid event_id')
        if not isinstance(event['kind'], str) or not event['kind']:
            raise ValueError(f'ledger line {lineno} has invalid kind')
        ts = event['ts']
        if (not isinstance(ts, (int, float)) or isinstance(ts, bool)
                or not math.isfinite(float(ts)) or float(ts) < 0):
            raise ValueError(f'ledger line {lineno} has invalid ts')
        if not isinstance(event.get('data', {}), dict):
            raise ValueError(f'ledger line {lineno} has invalid data')

    def _validate_append_file_locked(self, fd):
        """Validate every existing row before appending to the shared file.

        A writer may have been constructed while the ledger was empty and then
        another wallet/profile may create or extend the file.  Checking only the
        final row would let that stale writer append foreign identity records
        that are rejected only on the next full reload.  Scan the complete file
        under the append lock and fail closed before writing anything.
        """
        size = os.fstat(fd).st_size
        if size <= 0:
            return
        if os.pread(fd, 1, size - 1) != b'\n':
            raise ValueError(
                f'{self.path}: ledger tail is not newline-terminated; refusing append')
        pending = b''
        pos = 0
        lineno = 0
        while pos < size:
            chunk = os.pread(fd, min(1024 * 1024, size - pos), pos)
            if not chunk:
                raise OSError(f'{self.path}: short read while validating ledger')
            pos += len(chunk)
            pending += chunk
            while b'\n' in pending:
                line, pending = pending.split(b'\n', 1)
                lineno += 1
                if not line.strip():
                    continue
                try:
                    event = json.loads(line.decode('utf-8'))
                except (UnicodeDecodeError, ValueError) as exc:
                    raise ValueError(
                        f'{self.path}:{lineno}: invalid ledger JSON; '
                        'refusing append') from exc
                try:
                    self._validate_event(event, lineno)
                except ValueError as exc:
                    raise ValueError(
                        f'{self.path}:{lineno}: invalid ledger event; '
                        f'refusing append: {exc}') from exc
                if (self.wallet
                        and _text(event.get('wallet')).lower()
                        != self.wallet.lower()):
                    raise ValueError(
                        f'{self.path}:{lineno}: ledger wallet '
                        f'{event.get("wallet")!r} != configured '
                        f'{self.wallet!r}; refusing append')
                if (self.profile
                        and _text(event.get('profile')) != self.profile):
                    raise ValueError(
                        f'{self.path}:{lineno}: ledger profile '
                        f'{event.get("profile")!r} != configured '
                        f'{self.profile!r}; refusing append')
        if pending:
            raise ValueError(
                f'{self.path}: ledger tail has an incomplete final row; '
                'refusing append')

    @_synchronized
    def append(self, kind, data=None, *, key=None, ts=None, cycle=None):
        """Append one event.  A natural ``key`` makes retries idempotent."""
        now = time.time() if ts is None else float(ts)
        if not math.isfinite(now) or now < 0:
            raise ValueError('invalid ledger timestamp')
        ident = (event_id(kind, self.wallet, key) if key is not None
                 else uuid.uuid4().hex)
        if ident in self._ids:
            return None
        event = dict(
            schema=SCHEMA,
            event_id=ident,
            ts=now,
            utc=iso(now),
            kind=str(kind),
            profile=self.profile,
            wallet=self.wallet,
            run_id=self.run_id,
            cycle=cycle,
            key=None if key is None else _key_json(key),
            data=_jsonable(data or {}),
        )
        line = (json.dumps(event, sort_keys=True, separators=(',', ':'))
                + '\n').encode('utf-8')
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self._validate_append_file_locked(fd)
            view = memoryview(line)
            while view:
                wrote = os.write(fd, view)
                if wrote <= 0:
                    raise OSError('short write to live ledger')
                view = view[wrote:]
            os.fsync(fd)
        finally:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
        self._ids.add(ident)
        self._events.append(event)
        return event

    @_synchronized
    def events(self, kind=None):
        if kind is None:
            return list(self._events)
        return [event for event in self._events if event['kind'] == kind]

    @_synchronized
    def has(self, kind, key):
        return event_id(kind, self.wallet, key) in self._ids

    @_synchronized
    def first_ts(self):
        return min((float(event['ts']) for event in self._events), default=None)

    @_synchronized
    def latest(self, kind):
        for event in reversed(self._events):
            if event['kind'] == kind:
                return event
        return None

    def record_run_started(self, *, state_path, pid, executable, config):
        return self.append(
            'run_started',
            dict(state_path=state_path, pid=int(pid), executable=executable,
                 config=_jsonable(config)),
            key=('run', self.run_id))

    def record_cycle(self, cycle, phase, **data):
        return self.append(f'cycle_{phase}', data, cycle=cycle,
                           key=('cycle', cycle, phase,
                                hash(_key_json(data)) if data else ''))

    def record_fill(self, trade, *, cycle=None, status='CONFIRMED'):
        norm = normalize_trade(trade)
        key = ('trade', tuple(norm['trade_key']))
        receipt_payload = {
            field: norm.get(field) for field in (
                'trade_id', 'trade_key', 'order_id', 'condition_id',
                'asset_id', 'outcome', 'side', 'trader_side', 'status',
                'price', 'size', 'fee_rate_bps', 'actual_fee_usdc', 'tx_hash',
                'matched_at', 'maker_order_ids', 'maker_order_amounts')
        }
        norm['recorded_status'] = status
        norm['provenance'] = 'account_trade'
        norm['account_receipt'] = make_account_receipt(
            'account_trades', self.wallet, receipt_payload,
            observed_at=norm['matched_at'] or None)
        event = self.append('fill_confirmed', norm, key=key, cycle=cycle,
                            ts=norm['matched_at'] or None)
        return event, norm

    def record_pending_trade(self, trade, *, cycle=None):
        norm = normalize_trade(trade)
        key = ('trade_pending', tuple(norm['trade_key']), norm['status'])
        event = self.append('trade_pending', norm, key=key, cycle=cycle,
                            ts=norm['matched_at'] or None)
        return event, norm

    def record_failed_trade(self, trade, *, cycle=None):
        norm = normalize_trade(trade)
        key = ('trade_failed', tuple(norm['trade_key']))
        event = self.append('trade_failed', norm, key=key, cycle=cycle,
                            ts=norm['matched_at'] or None)
        return event, norm

    def record_order_intent(self, intent, *, cycle=None, action='place',
                            reason=None, inflight_id=None):
        data = dict(action=action, reason=reason,
                    condition_id=intent.get('cond') or intent.get('condition_id'),
                    asset_id=str(intent.get('token') or intent.get('asset_id') or ''),
                    leg=intent.get('leg'), side=intent.get('side', 'BUY'),
                    price=_number(intent.get('price')),
                    size=_number(intent.get('size')),
                    tick=_number(intent.get('tick')),
                    post_only=bool(intent.get('post_only', True)),
                    sleeve_sizes=_jsonable(intent.get('sleeve_sizes') or {}),
                    inflight_id=str(inflight_id) if inflight_id else None)
        return self.append('order_intent', data, cycle=cycle)

    def record_order_result(self, intent, response, *, cycle=None,
                            inflight_id=None):
        ok = bool(_g(response, 'ok', default=False))
        queue_position = _number(_g(
            response, 'queue_position', 'queue_pos', default=None), None)
        if queue_position is not None and queue_position < 0:
            queue_position = None
        data = dict(ok=ok,
                    condition_id=intent.get('cond') or intent.get('condition_id'),
                    asset_id=str(intent.get('token') or intent.get('asset_id') or ''),
                    leg=intent.get('leg'), side=intent.get('side', 'BUY'),
                    price=_number(intent.get('price')),
                    size=_number(intent.get('size')),
                    order_id=_text(_g(response, 'order_id', default='')) or None,
                    status=_text(_g(response, 'status', default='')) or None,
                    trade_ids=_jsonable(_g(response, 'trade_ids', default=()) or ()),
                    tx_hashes=_jsonable(_g(response, 'transactions_hashes',
                                           'transaction_hashes', default=()) or ()),
                    code=_text(_g(response, 'code', default='')) or None,
                    message=_text(_g(response, 'message', default='')) or None,
                    provenance='exchange_order_response',
                    inflight_id=(str(inflight_id) if inflight_id else
                                 intent.get('inflight_id')))
        if queue_position is not None:
            data['queue_position'] = queue_position
        receipt_response = dict(
            ok=ok, order_id=data.get('order_id'), status=data.get('status'),
            trade_ids=data.get('trade_ids'), tx_hashes=data.get('tx_hashes'),
            code=data.get('code'), message=data.get('message'))
        if queue_position is not None:
            receipt_response['queue_position'] = queue_position
        receipt_payload = dict(
            request=dict(
                asset_id=data['asset_id'], condition_id=data['condition_id'],
                side=data['side'], price=data['price'], size=data['size'],
                inflight_id=data.get('inflight_id')),
            response=receipt_response,
        )
        data['account_receipt'] = make_account_receipt(
            'order_submit', self.wallet, receipt_payload)
        kind = 'order_accepted' if ok else 'order_rejected'
        key = (('order', str(data['order_id'])) if ok and data['order_id']
               else ('rejected', cycle, data['asset_id'], data['price'],
                     data['size'], data['code']))
        return self.append(kind, data, key=key, cycle=cycle)

    def record_order_inflight_resolved(self, inflight_id, *, cycle=None,
                                       reason=None):
        ident = str(inflight_id or '')
        if not ident:
            raise ValueError('order inflight id is required')
        return self.append(
            'order_inflight_resolved',
            dict(inflight_id=ident, reason=reason), cycle=cycle,
            key=('order_inflight_resolved', ident))

    def record_order_terminal(self, order_id, *, cycle=None, reason=None):
        ident = str(order_id or '')
        if not ident:
            raise ValueError('order id is required')
        return self.append(
            'order_terminal', dict(order_id=ident, reason=reason), cycle=cycle,
            key=('order_terminal', ident))

    def record_cancel_request(self, order_ids, *, cycle=None, reason=None):
        ids = [str(x) for x in (order_ids or ())]
        return self.append('cancel_requested',
                           dict(order_ids=ids, reason=reason),
                           cycle=cycle, key=('cancel_request', cycle, tuple(ids)))

    def record_cancel_result(self, order_ids, canceled, failed, *, cycle=None):
        ids = [str(x) for x in (order_ids or ())]
        data = dict(order_ids=ids,
                    canceled=[str(x) for x in (canceled or ())],
                    not_canceled=_jsonable(failed or {}),
                    provenance='exchange_cancel_response')
        receipt_payload = dict(
            order_ids=list(ids), canceled=list(data['canceled']),
            not_canceled=dict(data['not_canceled']))
        data['account_receipt'] = make_account_receipt(
            'cancel_orders', self.wallet, receipt_payload)
        return self.append('cancel_result', data, cycle=cycle,
                           key=('cancel_result', cycle, tuple(ids),
                                tuple(data['canceled'])))

    def record_position_snapshot(self, rows, *, cycle=None, phase='start',
                                 balance=None, collateral_usd=None,
                                 open_orders=None):
        positions = [normalize_position(row) for row in (rows or ())]
        by_asset = {}
        for row in positions:
            asset = row['asset_id']
            if not asset:
                continue
            if asset not in by_asset:
                by_asset[asset] = row
            else:
                current = by_asset[asset]
                current['size'] += row['size']
                current['entry_cost'] += row['entry_cost']
                current['current_value'] += row['current_value']
        data = dict(
            phase=phase,
            positions=list(by_asset.values()),
            position_count=len(by_asset),
            position_shares=sum(row['size'] for row in by_asset.values()),
            position_value=sum(row['current_value'] for row in by_asset.values()),
            balance=_jsonable(balance) if balance is not None else None,
            collateral_usd=(None if collateral_usd is None
                            else _number(collateral_usd)),
            open_orders=[normalize_order(row) for row in (open_orders or ())],
            provenance='account_snapshot',
        )
        receipt_payload = dict(
            positions=data['positions'], open_orders=data['open_orders'],
            balance=data['balance'], collateral_usd=data['collateral_usd'])
        data['account_receipt'] = make_account_receipt(
            'account_snapshot', self.wallet, receipt_payload)
        return self.append('position_snapshot', data, cycle=cycle,
                           key=('position_snapshot', self.run_id, cycle, phase))

    def record_activity_snapshot(self, rows, *, cycle=None, phase='audit',
                                 account=None):
        """Persist one complete account-activity page with a receipt."""
        account = _text(account or self.wallet, '').strip()
        if not account:
            raise ValueError('activity snapshot requires an account')
        activities = [normalize_activity(row) for row in (rows or ())]
        data = dict(
            phase=phase,
            rows=activities,
            activity_count=len(activities),
            provenance='account_activity',
        )
        data['account_receipt'] = make_account_receipt(
            'account_activity', account, dict(rows=activities))
        return self.append(
            'activity_snapshot', data, cycle=cycle,
            key=('activity_snapshot', self.run_id, cycle, phase))

    def record_transaction(self, kind, *, condition_id=None, tx_hash=None,
                           amount=None, cycle=None, error=None, extra=None):
        data = dict(condition_id=condition_id, tx_hash=tx_hash,
                    amount=None if amount is None else _number(amount),
                    error=error, extra=_jsonable(extra or {}),
                    provenance=('account_activity' if tx_hash else 'local'))
        if tx_hash:
            data['account_receipt'] = make_account_receipt(
                'account_activity', self.wallet,
                dict(kind=kind, condition_id=condition_id, tx_hash=tx_hash,
                     amount=data['amount'], extra=data['extra']))
        key = None
        if tx_hash:
            key = ('tx', kind, str(tx_hash), condition_id or '')
        elif error:
            key = ('tx_error', kind, cycle, condition_id or '',
                   str(error)[:200])
        return self.append(kind, data, key=key, cycle=cycle)

    def record_rebate(self, amount, *, tx_hash, cycle=None, extra=None):
        """Record an account-activity rebate with durable provenance."""
        if not tx_hash:
            raise ValueError('rebate requires an account activity tx hash')
        value = _number(amount, None)
        if value is None or value < 0:
            raise ValueError('rebate amount is invalid')
        data = dict(
            amount=value,
            tx_hash=str(tx_hash),
            provenance='account_activity',
            extra=_jsonable(extra or {}),
        )
        data['account_receipt'] = make_account_receipt(
            'account_activity', self.wallet,
            dict(amount=value, tx_hash=str(tx_hash), extra=data['extra']))
        return self.append(
            'rebate_confirmed', data, cycle=cycle,
            key=('rebate', str(tx_hash), value))

    def record_settlement(self, condition_id, cost, payout, positions,
                          *, cycle=None, row_accounting=None):
        cost = _number(cost)
        payout = _number(payout)
        rows = [normalize_position(row) for row in positions]
        rows.sort(key=lambda row: json.dumps(row, sort_keys=True,
                                             separators=(',', ':')))
        accounting = []
        for entry in row_accounting or ():
            if not isinstance(entry, dict):
                continue
            accounting.append(dict(
                asset_id=_text(_g(entry, 'asset_id', 'token_id',
                                  default='')) or None,
                condition_id=_text(_g(entry, 'condition_id', 'conditionId',
                                      default='')) or None,
                outcome=_text(_g(entry, 'outcome', default='')) or None,
                size=_number(_g(entry, 'size', 'current_size', default=0.0)),
                cost=_number(_g(entry, 'cost', 'entry_cost', default=0.0)),
                payout=_number(_g(entry, 'payout', default=0.0))))
        accounting.sort(key=lambda row: json.dumps(
            [settlement_row_key(row), row['size'], row['cost'], row['payout']],
            sort_keys=True, separators=(',', ':')))
        fingerprint_rows = [dict(
            asset_id=row.get('asset_id'), condition_id=row.get('condition_id'),
            outcome=row.get('outcome'), size=row.get('size'),
            avg_price=row.get('avg_price'), entry_cost=row.get('entry_cost'))
            for row in rows]
        snapshot = json.dumps(
            dict(cost=cost, payout=payout, positions=fingerprint_rows,
                 row_accounting=accounting),
            sort_keys=True, separators=(',', ':'))
        fingerprint = hashlib.sha256(snapshot.encode('utf-8')).hexdigest()[:16]
        data = dict(condition_id=str(condition_id), cost=cost, payout=payout,
                    pnl=payout - cost,
                    positions=rows, row_accounting=accounting)
        return self.append('settlement', data, cycle=cycle,
                           key=('settlement', str(condition_id), fingerprint))

    @_synchronized
    def recover_state(self, state):
        """Merge durable, protected fill evidence into the live cursor.

        A confirmed fill without a successful ``protective_cancel`` event is
        deliberately left un-seen and the cursor is held at or before its
        timestamp.  The next startup pass will therefore re-detect the trade
        and retry cancelling the opposite leg instead of silently treating the
        fill as fully processed.
        """
        fills = []
        protected_keys = set()
        failed_keys = set()
        pending = []
        for event in self._events:
            data = event.get('data') or {}
            if event['kind'] == 'protective_cancel':
                key = data.get('trade_key')
                if (isinstance(key, list)
                        and data.get('result') in (0, 1)):
                    protected_keys.add(tuple(key))
            elif event['kind'] == 'fill_confirmed':
                key = data.get('trade_key')
                if isinstance(key, list) and len(key) >= 2:
                    fills.append((tuple(key),
                                  _number(data.get('matched_at'), 0.0),
                                  _text(data.get('side')).upper()))
            elif event['kind'] == 'trade_pending':
                key = data.get('trade_key')
                if isinstance(key, list) and len(key) >= 2:
                    pending.append((tuple(key),
                                    _number(data.get('matched_at'), 0.0)))
            elif event['kind'] == 'trade_failed':
                key = data.get('trade_key')
                if isinstance(key, list) and len(key) >= 2:
                    failed_keys.add(tuple(key))
        unprotected = [(key, ts) for key, ts, side in fills
                       if side != 'SELL' and key not in protected_keys]
        confirmed_keys = {key for key, _ts, _side in fills}
        ledger_keys = [key for key, _ts, side in fills
                       if side == 'SELL' or key in protected_keys]
        protected_ts = [ts for key, ts, side in fills
                        if (side == 'SELL' or key in protected_keys) and ts > 0]
        # A pending trade must hold the cursor even after its opposite quote
        # has been protected.  Protection only prevents a new naked leg; it
        # does not prove that the pending trade will never become CONFIRMED.
        # Advancing past it here would make a later confirmation invisible to
        # detect_new_fills() after a restart, losing the fill and its P&L.
        open_pending = [(key, ts) for key, ts in pending
                        if key not in failed_keys and key not in confirmed_keys
                        and ts > 0]
        newest = 0.0
        baseline = self.latest('trade_baseline')
        baseline_keys = set()
        if baseline:
            baseline_data = baseline.get('data') or {}
            newest = max(newest, _number(
                baseline_data.get('latest_matched_at'), 0.0))
            for key in (list(baseline_data.get('seen_keys') or ())
                        + list(baseline_data.get('boundary_keys') or ())):
                if isinstance(key, list):
                    baseline_keys.add(tuple(key))
        if protected_ts:
            newest = max(newest, max(protected_ts))
        if open_pending:
            newest = min(newest, min(ts for _key, ts in open_pending))
        state_keys = {tuple(k) if isinstance(k, list) else k
                      for k in (state.get('seen_trade_keys') or [])}
        state_keys |= baseline_keys
        if unprotected:
            blocked = {key for key, _ts in unprotected}
            state_keys -= blocked
            newest = min(newest, min(ts for _key, ts in unprotected))
        merged = _bounded(ledger_keys + list(state_keys))
        before = state.get('last_trade_ts', 0)
        state['seen_trade_keys'] = merged
        state['last_trade_ts'] = max(_number(before, 0.0), newest)
        if unprotected:
            state['last_trade_ts'] = min(state['last_trade_ts'],
                                         min(ts for _key, ts in unprotected))
        if open_pending:
            state['last_trade_ts'] = min(state['last_trade_ts'],
                                         min(ts for _key, ts in open_pending))
        return dict(ledger_keys=len(ledger_keys), state_keys=len(state_keys),
                    last_trade_ts=state['last_trade_ts'],
                    unprotected=len(unprotected),
                    pending=len(open_pending),
                    recovered=state['last_trade_ts'] > _number(before, 0.0))


def _size_map(rows):
    out = {}
    for row in rows or ():
        norm = normalize_position(row)
        asset = norm['asset_id']
        if not asset:
            continue
        out[asset] = out.get(asset, 0.0) + norm['size']
    return {asset: size for asset, size in out.items() if abs(size) > EPS}


def _pending_transactions(ledger, activity_txs=None):
    """Return unconfirmed merge/redeem submissions.

    A submitted tx is not proof that the on-chain operation succeeded.  Keep it
    visible until a confirmed ledger event exists, even when the wallet
    activity page already shows the tx (the caller may use that evidence to
    append the confirmation explicitly).
    """
    activity_txs = set(activity_txs or ())
    all_events = ledger.events()
    event_index = {event.get('event_id'): i
                   for i, event in enumerate(all_events)}
    pending = {}
    for base in ('merge', 'redeem'):
        terminal_txs = {}
        terminal_ops = {}
        terminal_pending_events = {}
        terminal_condition_amounts = {}
        for idx, event in enumerate(all_events):
            kind = event.get('kind')
            if kind not in (base + '_confirmed', base + '_failed'):
                continue
            data = event.get('data') or {}
            extra = data.get('extra') or {}
            tx = data.get('tx_hash')
            if tx:
                terminal_txs[str(tx)] = max(
                    terminal_txs.get(str(tx), -1), idx)
            operation_id = extra.get('operation_id')
            if operation_id:
                terminal_ops[str(operation_id)] = max(
                    terminal_ops.get(str(operation_id), -1), idx)
            pending_event_id = extra.get('pending_event_id')
            if pending_event_id:
                terminal_pending_events[str(pending_event_id)] = max(
                    terminal_pending_events.get(str(pending_event_id), -1), idx)
            condition_id = data.get('condition_id')
            amount = _number(data.get('amount'), None)
            if condition_id and amount is not None:
                terminal_condition_amounts.setdefault(
                    (str(condition_id), round(amount, 8)), []).append(idx)
        # Legacy submitted events have no operation id.  A later terminal event
        # with the same condition and amount is the only available identity in
        # that format.  Use it only when exactly one legacy submission shares
        # that key, so one confirmation can never clear two ambiguous calls.
        legacy_pending_keys = {}
        for idx, event in enumerate(all_events):
            if event.get('kind') not in (base + '_submitted', base + '_pending'):
                continue
            data = event.get('data') or {}
            extra = data.get('extra') or {}
            if extra.get('operation_id'):
                continue
            condition_id = data.get('condition_id')
            amount = _number(data.get('amount'), None)
            if condition_id and amount is not None:
                key = (str(condition_id), round(amount, 8))
                legacy_pending_keys[key] = legacy_pending_keys.get(key, 0) + 1
        for event in all_events:
            if event.get('kind') not in (base + '_submitted',
                                         base + '_pending'):
                continue
            idx = event_index.get(event.get('event_id'), -1)
            data = event.get('data') or {}
            extra = data.get('extra') or {}
            tx = data.get('tx_hash')
            condition_id = data.get('condition_id')
            event_id = event.get('event_id')
            operation_id = extra.get('operation_id')
            operation_id = str(operation_id) if operation_id else None
            condition_amount = (
                (str(condition_id), round(_number(data.get('amount'), None), 8))
                if condition_id and _number(data.get('amount'), None) is not None
                else None)
            legacy_confirmed = bool(
                not operation_id and condition_amount
                and legacy_pending_keys.get(condition_amount) == 1
                and any(candidate > idx for candidate in
                        terminal_condition_amounts.get(condition_amount, ())))
            if ((operation_id
                 and terminal_ops.get(operation_id, -1) > idx)
                    or (tx and terminal_txs.get(str(tx), -1) > idx)
                    or (event_id
                        and terminal_pending_events.get(str(event_id), -1) > idx)
                    or legacy_confirmed):
                continue
            # Identity must be operation-specific.  Using condition_id alone lets
            # a later unrelated merge/redeem on the same market erase an earlier
            # ambiguous submission and permits a duplicate chain call.
            if operation_id:
                identity = (base, 'operation', operation_id)
            elif tx:
                identity = (base, 'tx', str(tx), str(condition_id or ''))
            else:
                identity = (base, 'legacy_event', str(event_id or ''))
            row = dict(
                kind=base, tx_hash=tx,
                condition_id=condition_id,
                amount=data.get('amount'),
                extra=extra,
                recorded_at=_number(event.get('ts'), 0.0),
                event_id=event_id,
                in_wallet_activity=bool(tx and tx in activity_txs))
            existing = pending.get(identity)
            if existing is None:
                pending[identity] = row
            else:
                # Pre-submit and later timeout/pending events for one operation
                # share its operation identity.  Keep the earliest recovery
                # timestamp but the latest outcome metadata.
                recorded_at = min(
                    _number(existing.get('recorded_at'), 0.0),
                    _number(row.get('recorded_at'), 0.0))
                existing.update(row)
                existing['recorded_at'] = recorded_at
    return list(pending.values())


def pending_transactions(ledger, activity_txs=None):
    """Public read-only view of unconfirmed merge/redeem submissions."""
    return _pending_transactions(ledger, activity_txs)


def open_pending_trades(ledger):
    """Latest pending account-trade rows with no later terminal event.

    The account-trades feed can omit a still-pending row for one poll.  The
    ledger is the durable memory in that window: a pending trade must keep the
    fill cursor pinned and placement blocked until a later CONFIRMED/FAILED row
    is observed.  Returning the normalized event data lets the live layer
    re-run its protective-cancel path idempotently.
    """
    pending = {}
    confirmed = set()
    failed = set()
    for event in ledger.events():
        data = event.get('data') or {}
        key = data.get('trade_key')
        if not isinstance(key, list) or len(key) < 2:
            continue
        key = tuple(key)
        if event.get('kind') == 'trade_pending':
            pending[key] = dict(data)
        elif event.get('kind') == 'fill_confirmed':
            confirmed.add(key)
        elif event.get('kind') == 'trade_failed':
            failed.add(key)
    rows = [row for key, row in pending.items()
            if key not in confirmed and key not in failed]
    rows.sort(key=lambda row: _number(row.get('matched_at'), 0.0))
    return rows


def open_order_ambiguities(ledger):
    """Tokens whose ambiguous order cleanup still needs exchange confirmation.

    A bounded empty open-order listing is not proof that a timed-out order was
    never accepted.  The live layer persists a guard and clears it only after a
    later listing shows the token has no resting order (or the visible order was
    cancelled and verified).  Repeated guard events accumulate order ids for a
    token; a clear event with ``order_ids`` removes only those proven ids.
    """
    active = {}
    for event in ledger.events():
        data = event.get('data') or {}
        tokens = data.get('tokens')
        if not isinstance(tokens, (list, tuple)):
            continue
        tokens = [str(token) for token in tokens if token]
        if event.get('kind') == 'ambiguous_order_guard':
            order_ids = {str(order_id) for order_id in
                         (data.get('order_ids') or ()) if order_id}
            for token in tokens:
                entry = active.setdefault(token, [set(), False])
                entry[0].update(order_ids)
                if not order_ids:
                    entry[1] = True
        elif event.get('kind') == 'ambiguous_order_cleared':
            clear_ids = data.get('order_ids')
            partial = isinstance(clear_ids, (list, tuple)) and bool(clear_ids)
            clear_ids = {str(order_id) for order_id in (clear_ids or ())
                         if order_id} if partial else set()
            for token in tokens:
                if not partial:
                    active.pop(token, None)
                    continue
                entry = active.get(token)
                if entry is None:
                    continue
                remaining, unknown = entry
                remaining.difference_update(clear_ids)
                if not remaining and not unknown:
                    active.pop(token, None)
    out = {}
    for token, (order_ids, unknown) in active.items():
        order_ids = sorted(order_ids)
        out[token] = (['', *order_ids] if unknown and order_ids else order_ids)
    return out


def unresolved_order_state(ledger):
    """Return durable order submissions that are not safely terminal.

    ``order_intent`` is written before the HTTP submission.  An intent with an
    ``inflight_id`` but no accepted/rejected/resolved result means the process
    may have crashed after the exchange accepted the order and before its
    response was durable.  Such an intent must block every new placement.

    Accepted orders remain active until a cancel result or explicit terminal
    status is recorded.  Reconcile may resolve an accepted order through
    ``get_order``; if it cannot, it must fail closed rather than assume an empty
    open-order listing proves the order is gone.
    """
    intents = {}
    accepted = {}
    resolved = set()
    canceled = set()
    terminal = set()
    filled = {}
    fill_by_asset_side = {}
    for event in ledger.events():
        kind = event.get('kind')
        data = event.get('data') or {}
        inflight_id = data.get('inflight_id')
        if kind == 'order_intent' and inflight_id:
            intents[str(inflight_id)] = dict(data)
        elif kind in ('order_accepted', 'order_rejected') and inflight_id:
            if kind == 'order_accepted':
                accepted[str(inflight_id)] = dict(data)
            else:
                resolved.add(str(inflight_id))
        elif kind == 'order_inflight_resolved' and inflight_id:
            resolved.add(str(inflight_id))
        elif kind == 'fill_confirmed':
            order_id = data.get('order_id')
            own_fill = (not data.get('maker_order_ids')
                        and _text(data.get('trader_side')).upper() != 'MAKER')
            if own_fill:
                if order_id:
                    filled[str(order_id)] = filled.get(
                        str(order_id), 0.0) + _number(data.get('size'))
                asset = _text(data.get('asset_id'), '')
                side = _text(data.get('side'), '').upper()
                if asset and side in ('BUY', 'SELL'):
                    key = (asset, side)
                    fill_by_asset_side[key] = (
                        fill_by_asset_side.get(key, 0.0) + _number(
                            data.get('size')))
            amounts = data.get('maker_order_amounts')
            if isinstance(amounts, dict):
                for maker_id, amount in amounts.items():
                    if maker_id:
                        filled[str(maker_id)] = filled.get(
                            str(maker_id), 0.0) + _number(amount)
        elif kind == 'cancel_result':
            canceled.update(str(order_id) for order_id in
                            (data.get('canceled') or ()) if order_id)
        elif kind == 'order_terminal':
            order_id = data.get('order_id')
            if order_id:
                terminal.add(str(order_id))

    # Legacy accepted rows have no inflight id.  They still matter because a
    # restart can lose the in-memory open-order view while the exchange order is
    # live.
    for event in ledger.events('order_accepted'):
        data = event.get('data') or {}
        order_id = data.get('order_id')
        if order_id and not data.get('inflight_id'):
            accepted.setdefault('legacy:' + str(order_id), dict(data))

    pending_inflight = [
        data for ident, data in intents.items()
        if ident not in accepted and ident not in resolved
    ]
    accepted_by_asset_side = {}
    for data in accepted.values():
        asset = _text(data.get('asset_id'), '')
        side = _text(data.get('side'), '').upper()
        if asset and side in ('BUY', 'SELL'):
            accepted_by_asset_side.setdefault((asset, side), []).append(data)
    active_accepted = []
    for data in accepted.values():
        order_id = str(data.get('order_id') or '')
        if not order_id:
            continue
        if order_id in canceled or order_id in terminal:
            continue
        size = _number(data.get('size'))
        if size > EPS and filled.get(order_id, 0.0) >= size - EPS:
            continue
        # Some account-trade payloads do not carry the maker order id.  If
        # there is exactly one accepted order for this asset/side and the
        # confirmed fill fully covers it, the order is no longer live.  Do not
        # apply this fallback when the association is ambiguous.
        asset = _text(data.get('asset_id'), '')
        side = _text(data.get('side'), '').upper()
        group = accepted_by_asset_side.get((asset, side), ())
        if (size > EPS and len(group) == 1
                and fill_by_asset_side.get((asset, side), 0.0) >= size - EPS):
            continue
        active_accepted.append(dict(data, order_id=order_id))
    return dict(inflight=pending_inflight, accepted=active_accepted)


def partial_fill_guards(ledger, state=None):
    """Open guards for matched shares observed on an order before cancellation.

    The account-trades feed is authoritative but may lag the open-order view.  A
    cancelled residual must not be replaced until every already-matched share is
    visible in durable fill evidence, otherwise a crash/restart can book the
    partial fill and quote the full target a second time.
    """
    active = {}
    for row in (state or {}).get('_partial_fill_guards') or ():
        if not isinstance(row, dict):
            continue
        order_id = str(row.get('order_id') or '')
        if order_id:
            active[order_id] = dict(row)
    for event in ledger.events():
        kind = event.get('kind')
        data = event.get('data') or {}
        if kind == 'partial_fill_guard':
            for row in data.get('guards') or ():
                if not isinstance(row, dict):
                    continue
                order_id = str(row.get('order_id') or '')
                if order_id:
                    active[order_id] = dict(row)
        elif kind == 'partial_fill_resolved':
            order_id = str(data.get('order_id') or '')
            if order_id:
                active.pop(order_id, None)
    filled = {}
    for event in ledger.events('fill_confirmed'):
        data = event.get('data') or {}
        order_id = _text(data.get('order_id'), '')
        if order_id:
            filled[order_id] = filled.get(order_id, 0.0) + _number(
                data.get('size'))
        amounts = data.get('maker_order_amounts')
        if isinstance(amounts, dict):
            for maker_id, amount in amounts.items():
                maker_id = str(maker_id or '')
                if maker_id:
                    filled[maker_id] = filled.get(maker_id, 0.0) + _number(
                        amount)
    out = []
    for order_id, row in active.items():
        matched = _number(row.get('matched'))
        if matched > EPS and filled.get(order_id, 0.0) + EPS >= matched:
            continue
        out.append(dict(row))
    out.sort(key=lambda row: str(row.get('order_id') or ''))
    return out


def fill_signal_key(signal):
    """Stable identity for a websocket fill signal guard."""
    if not isinstance(signal, dict):
        return None
    return (
        str(signal.get('kind') or ''),
        str(signal.get('signal_id') or ''),
        str(signal.get('asset_id') or ''),
        str(signal.get('side') or '').upper(),
        round(_number(signal.get('size'), 0.0), 8),
        str(signal.get('price') or ''),
        str(signal.get('status') or ''),
    )


def open_fill_signal_guards(ledger):
    """Return fill signals that were persisted but not explicitly cleared.

    A crash can happen after ``fill_signal_guard`` is appended and before the
    in-memory state is saved.  Reconstructing the guard from the append-only
    ledger keeps the next process fail-closed until REST confirms the fill.
    """
    active = {}
    for event in ledger.events():
        kind = event.get('kind')
        data = event.get('data') or {}
        signals = data.get('signals')
        if not isinstance(signals, (list, tuple)):
            continue
        for signal in signals:
            key = fill_signal_key(signal)
            if key is None:
                continue
            if kind == 'fill_signal_guard':
                active[key] = dict(signal)
            elif kind == 'fill_signal_guard_cleared':
                active.pop(key, None)
    return list(active.values())[-128:]


def _sell_settlement_key(data):
    extra = data.get('extra')
    if not isinstance(extra, dict):
        extra = {}
    order_id = extra.get('order_id') or data.get('order_id')
    if order_id:
        return ('order', str(order_id))
    trade_ids = extra.get('trade_ids') or data.get('trade_ids') or ()
    if isinstance(trade_ids, (list, tuple)) and trade_ids:
        return ('trades', tuple(sorted(str(value) for value in trade_ids)))
    return ('condition', str(data.get('condition_id') or ''),
            round(_number(data.get('amount'), 0.0), 8))


def open_sell_settlements(ledger):
    """Return accepted SELLs whose settlement is not yet confirmed.

    These rows are deliberately separate from merge/redeem pending
    transactions: the latter have an on-chain recovery path, while an
    unconfirmed SELL must keep the live placement guard closed until a
    terminal settlement event arrives.
    """
    active = {}
    for event in ledger.events():
        kind = event.get('kind')
        if kind not in ('sell_settlement_pending', 'sell_settled',
                        'sell_settlement_failed'):
            continue
        data = event.get('data') or {}
        key = _sell_settlement_key(data)
        if kind == 'sell_settlement_pending':
            active[key] = dict(data)
        else:
            active.pop(key, None)
    return list(active.values())


def reconcile_pending_transactions(ledger, activities, *, cycle=None):
    """Append confirmations for pending merge/redeem txs seen in activity.

    This is intentionally conservative: the activity type must match the
    pending operation.  A pending row with no tx hash (ambiguous submission)
    is resolved only when exactly one later activity of the same type and
    condition carries a tx hash.  Anything else remains pending and must
    continue to block placement.
    """
    rows = []
    for row in activities or ():
        if isinstance(row, dict) and 'activity_type' in row:
            rows.append(row)
        else:
            rows.append(normalize_activity(row))
    by_tx = {}
    by_condition = {}
    for row in rows:
        tx = row.get('tx_hash')
        if tx:
            by_tx.setdefault(tx, []).append(row)
        condition_id = row.get('condition_id')
        if condition_id:
            by_condition.setdefault(str(condition_id).lower(), []).append(row)
    pending_items = _pending_transactions(ledger)
    ambiguous_conditions = {}
    for item in pending_items:
        if item.get('tx_hash'):
            continue
        key = (item['kind'], str(item.get('condition_id') or '').lower())
        ambiguous_conditions[key] = ambiguous_conditions.get(key, 0) + 1
    known_pending_txs = {
        str(item.get('tx_hash')) for item in pending_items
        if item.get('tx_hash')
    }
    reconciled, remaining = [], []
    for item in pending_items:
        tx = item.get('tx_hash')
        expected = item['kind'].upper()
        matches = []
        matched_tx = tx
        if tx:
            matches = [row for row in by_tx.get(tx, ())
                       if row.get('activity_type') == expected
                       and (not item.get('condition_id')
                            or str(row.get('condition_id') or '').lower()
                            == str(item.get('condition_id')).lower())]
        else:
            condition_id = item.get('condition_id')
            group_key = (item['kind'], str(condition_id or '').lower())
            if ambiguous_conditions.get(group_key, 0) > 1:
                # One wallet activity cannot identify which ambiguous submission
                # it belongs to.  Require tx-specific or operator evidence.
                remaining.append(item)
                continue
            recorded_at = _number(item.get('recorded_at'), 0.0)
            candidates = []
            for row in by_condition.get(str(condition_id or '').lower(), ()):
                if row.get('activity_type') != expected:
                    continue
                row_tx = str(row.get('tx_hash') or '')
                if row_tx and row_tx in known_pending_txs:
                    continue
                stamp = _number(row.get('timestamp'), 0.0)
                if recorded_at > 0 and (stamp <= 0
                                        or stamp < recorded_at - 120
                                        or stamp > recorded_at
                                        + TX_RECOVERY_WINDOW_S):
                    continue
                candidates.append(row)
            candidate_txs = {str(row['tx_hash']) for row in candidates
                             if row.get('tx_hash')}
            if len(candidate_txs) == 1:
                matched_tx = next(iter(candidate_txs))
                matches = [row for row in candidates
                           if str(row.get('tx_hash')) == matched_tx]
        if matched_tx and matches:
            activity_amount = next(
                (row.get('amount') for row in matches
                 if _number(row.get('amount')) > 0), None)
            extra = dict(item.get('extra') or {},
                         recovered_from='wallet_activity',
                         activity_type=expected,
                         pending_event_id=item.get('event_id'))
            if extra.get('operation_id'):
                extra['operation_id'] = str(extra['operation_id'])
            confirmed_amount = item.get('amount')
            if activity_amount is not None:
                confirmed_amount = _number(activity_amount)
                extra['actual_amount'] = confirmed_amount
                extra['amount_source'] = 'wallet_activity'
                if item['kind'] == 'merge':
                    try:
                        extra['actual_pnl'] = confirmed_amount * (
                            1.0 - float(extra['yes_avg'])
                            - float(extra['no_avg']))
                        extra['actual_pnl_basis'] = 'wallet_mergeable_avg'
                    except (KeyError, TypeError, ValueError):
                        pass
            ledger.record_transaction(
                item['kind'] + '_confirmed',
                condition_id=item.get('condition_id'), tx_hash=matched_tx,
                amount=confirmed_amount, cycle=cycle, extra=extra)
            reconciled.append(dict(item, tx_hash=matched_tx,
                                   activity_type=expected))
        else:
            remaining.append(item)
    remaining = _pending_transactions(ledger)
    return dict(reconciled=reconciled, remaining=remaining)


def audit_live(ledger, *, positions, trades, open_orders=None, activities=None,
               managed_tokens=None, start_ts=None, recover_pending=False,
               strict=False):
    """Compare append-only evidence with wallet endpoints.

    ``errors`` block live placement.  Warnings are useful but can be caused by
    pagination/API lag (for example a newly accepted order not yet visible in
    an account list).  All comparisons are on normalized fields, never marks.
    """
    errors, warnings = [], []
    position_rows = list(positions or ())
    if strict:
        if positions is None:
            errors.append('wallet positions are unavailable')
        if trades is None:
            errors.append('wallet trades are unavailable')
        if open_orders is None:
            errors.append('open orders are unavailable')
        if activities is None:
            errors.append('wallet activity is unavailable')
        checked = []
        for index, row in enumerate(position_rows, 1):
            try:
                validate_position_row(row)
                checked.append(row)
            except (TypeError, ValueError) as exc:
                errors.append(f'wallet position row {index}: {exc}')
        position_rows = checked
    fills = {}
    protected_keys = set()
    for event in ledger.events('fill_confirmed'):
        data = event.get('data') or {}
        if strict and _text(data.get('status')).upper() != 'CONFIRMED':
            errors.append('ledger fill has no CONFIRMED account status: '
                          f"{data.get('trade_id') or '?'}")
        if strict and _text(data.get('provenance')) != 'account_trade':
            errors.append('ledger fill has no account provenance: '
                          f"{data.get('trade_id') or '?'}")
        key = data.get('trade_key')
        if isinstance(key, list):
            fills[tuple(key)] = data
    for event in ledger.events('protective_cancel'):
        data = event.get('data') or {}
        key = data.get('trade_key')
        if isinstance(key, list) and data.get('result') in (0, 1):
            protected_keys.add(tuple(key))
    latest_snapshot = ledger.latest('position_snapshot')
    if latest_snapshot:
        snapshot_data = latest_snapshot.get('data') or {}
        if not (isinstance(snapshot_data.get('positions'), list)
                and snapshot_data.get('provenance') == 'account_snapshot'):
            if strict:
                errors.append('ledger position snapshot is malformed or has no account provenance')
            latest_snapshot = None
    ledger_events = ledger.events()
    snapshot_idx = None
    if latest_snapshot:
        snapshot_id = latest_snapshot.get('event_id')
        snapshot_idx = next(
            (i for i, event in enumerate(ledger_events)
             if event.get('event_id') == snapshot_id), None)
    first_ts = float(start_ts if start_ts is not None
                     else ledger.first_ts() or 0.0)
    managed = {str(x) for x in (managed_tokens or ())}
    if not managed and (any(True for _ in (positions or ()))
                        or any(True for _ in (open_orders or ()))):
        errors.append('managed token scope is empty while the wallet has OPEN '
                      'positions or orders; exposure cannot be attributed')

    trade_rows = []
    for index, row in enumerate(trades or (), 1):
        if strict:
            try:
                validate_trade_row(row)
            except (TypeError, ValueError) as exc:
                errors.append(f'wallet trade row {index}: {exc}')
                continue
        normalized = normalize_trade(row)
        if strict and normalized.get('status') is None:
            errors.append(
                f"wallet trade has no status: {normalized.get('trade_id') or '?'}")
            continue
        if normalized.get('status') == 'FAILED':
            # FAILED is terminal and never creates a position.  Maker rows
            # may omit maker_orders, so do not require own-slice attribution
            # merely to audit a trade that cannot contribute inventory.
            trade_rows.append(normalized)
            continue
        try:
            row = attribute_own_fill(row, ledger.wallet)
        except ValueError as exc:
            errors.append(f'wallet trade attribution failed: {exc}')
            continue
        trade_rows.append(normalize_trade(row))
    trade_by_key = {tuple(row['trade_key']): row for row in trade_rows}
    confirmed_on_wallet = {
        tuple(row['trade_key']) for row in trade_rows
        if row['status'] == 'CONFIRMED'
        and row['matched_at'] >= first_ts - 1e-6
        and bool(managed) and str(row['asset_id']) in managed
    }
    for key in sorted(confirmed_on_wallet - set(fills)):
        row = trade_by_key[key]
        errors.append('confirmed wallet trade missing from ledger: '
                      f"{row['trade_id'] or key[1]} {row['asset_id']}")
    for key in sorted(set(fills) - set(trade_by_key)):
        errors.append('ledger fill not present in wallet trade history: '
                      f'{key[1] if len(key) > 1 else key}')
    for key in sorted(set(fills) & set(trade_by_key)):
        if trade_by_key[key]['status'] != 'CONFIRMED':
            errors.append('ledger booked a non-confirmed trade: '
                          f"{trade_by_key[key]['status']} {key[1]}")
        else:
            ledger_row = fills[key]
            wallet_row = trade_by_key[key]
            for field in ('asset_id', 'condition_id', 'side', 'tx_hash'):
                left = _text(ledger_row.get(field), '')
                right = _text(wallet_row.get(field), '')
                if field == 'side':
                    left, right = left.upper(), right.upper()
                elif field == 'condition_id':
                    left, right = left.lower(), right.lower()
                if left != right:
                    errors.append(
                        f'ledger fill {field} mismatch for '
                        f'{key[1] if len(key) > 1 else key}: '
                        f'ledger={left!r} wallet={right!r}')
            for field in ('price', 'size'):
                left = _number(ledger_row.get(field))
                right = _number(wallet_row.get(field))
                if abs(left - right) > 1e-9:
                    errors.append(
                        f'ledger fill {field} mismatch for '
                        f'{key[1] if len(key) > 1 else key}: '
                        f'ledger={left!r} wallet={right!r}')
    for key in sorted(set(fills) - protected_keys):
        if _text(fills[key].get('side')).upper() == 'SELL':
            continue
        errors.append('ledger fill has no successful protective cancel: '
                      f'{key[1] if len(key) > 1 else key}')

    current = _size_map(position_rows)
    if latest_snapshot:
        snap_positions = ((latest_snapshot.get('data') or {})
                          .get('positions') or [])
        snap = {}
        snap_meta = {}
        for index, row in enumerate(snap_positions, 1):
            if strict:
                try:
                    validate_position_row(row)
                except (TypeError, ValueError) as exc:
                    errors.append(f'ledger position snapshot row {index}: {exc}')
                    continue
            asset = _text(row.get('asset_id'), '')
            if asset:
                snap[asset] = snap.get(asset, 0.0) + _number(row.get('size'))
                snap_meta[asset] = row
        terminal_conditions, terminal_assets = set(), set()
        fill_delta = {}
        if snapshot_idx is not None:
            for event in ledger_events[snapshot_idx + 1:]:
                if event.get('kind') == 'fill_confirmed':
                    data = event.get('data') or {}
                    asset = _text(data.get('asset_id'), '')
                    side = _text(data.get('side'), '').upper()
                    size = _number(data.get('size'))
                    if asset and side in ('BUY', 'SELL') and size > 0:
                        sign = 1.0 if side == 'BUY' else -1.0
                        fill_delta[asset] = fill_delta.get(asset, 0.0) + sign * size
                    continue
                if event.get('kind') not in (
                        'merge_confirmed', 'redeem_confirmed', 'sell_realized'):
                    continue
                data = event.get('data') or {}
                cond = _text(data.get('condition_id'), '').lower()
                asset = _text(data.get('asset_id'), '')
                if cond:
                    terminal_conditions.add(cond)
                if asset:
                    terminal_assets.add(asset)
        for asset in sorted(set(snap) | set(current)):
            if managed and asset not in managed:
                continue
            if abs(snap.get(asset, 0.0) - current.get(asset, 0.0)) > 1e-6:
                expected = snap.get(asset, 0.0) + fill_delta.get(asset, 0.0)
                if abs(expected - current.get(asset, 0.0)) <= 1e-6:
                    continue
                message = ('position changed since last ledger snapshot: '
                           f'{asset} ledger={snap.get(asset, 0.0):g} '
                           f'wallet={current.get(asset, 0.0):g}')
                # A missing position row is not proof that exposure vanished.
                # Treat any unexplained change as a hard reconciliation error;
                # otherwise an empty/partial wallet listing can make a later
                # placement size from zero inventory.
                meta = snap_meta.get(asset) or {}
                cond = _text(meta.get('condition_id'), '').lower()
                explained = (current.get(asset, 0.0) <= snap.get(asset, 0.0)
                             and (asset in terminal_assets
                                  or (cond and cond in terminal_conditions)))
                if explained:
                    warnings.append(message + ' (explained by terminal event)')
                else:
                    errors.append(message)
    elif strict:
        errors.append('ledger has no position snapshot')
    else:
        warnings.append('ledger has no position snapshot yet')

    order_rows = []
    for index, row in enumerate(open_orders or (), 1):
        if strict:
            try:
                validate_order_row(row)
            except (TypeError, ValueError) as exc:
                errors.append(f'wallet open-order row {index}: {exc}')
                continue
        order_rows.append(normalize_order(row))
    ledger_orders = set()
    for event in ledger.events('order_accepted'):
        oid = (event.get('data') or {}).get('order_id')
        if oid:
            ledger_orders.add(str(oid))
    for row in order_rows:
        asset = str(row.get('asset_id') or '')
        if managed and asset not in managed:
            continue
        oid = str(row.get('order_id') or '')
        if oid and oid not in ledger_orders:
            errors.append(f'open order not found in ledger: {oid}')

    if activities is not None:
        activities = list(activities)
    activity_rows = []
    for index, row in enumerate(activities or (), 1):
        if strict:
            try:
                validate_activity_row(row)
            except (TypeError, ValueError) as exc:
                errors.append(f'wallet activity row {index}: {exc}')
                continue
        normalized_activity = normalize_activity(row)
        if strict and ledger.wallet and normalized_activity.get('wallet'):
            if (str(normalized_activity['wallet']).lower()
                    != str(ledger.wallet).lower()):
                errors.append(
                    f'wallet activity row {index}: account identity mismatch')
                continue
        activity_rows.append(normalized_activity)
    activity_txs = {row['tx_hash'] for row in activity_rows if row['tx_hash']}
    known_conditions = set()
    ledger_txs = set()
    settlement_conditions = set()
    for event in ledger.events():
        data = event.get('data') or {}
        cond = data.get('condition_id')
        if cond:
            known_conditions.add(str(cond).lower())
        if event.get('kind') == 'settlement' and cond:
            settlement_conditions.add(str(cond).lower())
        if event.get('kind', '').startswith(('merge_', 'redeem_')):
            tx = data.get('tx_hash')
            if tx:
                ledger_txs.add(tx)
    if activities is not None:
        for row in activity_rows:
            if row['activity_type'] not in ('MERGE', 'REDEEM'):
                continue
            cond = str(row.get('condition_id') or '').lower()
            tx = row.get('tx_hash')
            if cond and tx and cond in known_conditions and tx not in ledger_txs:
                message = (f"wallet {row['activity_type']} activity missing "
                           f'from ledger: {tx} {cond}')
                if (row['activity_type'] == 'REDEEM'
                        and cond in settlement_conditions):
                    warnings.append(message + ' (settlement already booked)')
                else:
                    errors.append(message)
    recovered_pending = []
    if recover_pending and activities is not None:
        recovered_pending = reconcile_pending_transactions(
            ledger, activities).get('reconciled') or []
    if activities is not None:
        for kind in ('merge_confirmed', 'redeem_confirmed', 'sell_settled'):
            for event in ledger.events(kind):
                tx = (event.get('data') or {}).get('tx_hash')
                if tx and tx not in activity_txs:
                    warnings.append(f'{kind} tx not in activity page: {tx}')
    pending_transactions = _pending_transactions(ledger, activity_txs)
    if pending_transactions:
        errors.append(
            f'{len(pending_transactions)} merge/redeem transaction(s) '
            'are not confirmed; placement is blocked')

    counts = dict(
        ledger_fills=len(fills), wallet_trades=len(trade_rows),
        confirmed_since_start=len(confirmed_on_wallet),
        ledger_orders=len(ledger_orders), open_orders=len(order_rows),
        positions=len(current), activities=len(activity_rows),
        managed_tokens=len(managed),
        pending_transactions=len(pending_transactions),
    )
    settlements = ledger.events('settlement')
    merge_confirmed = ledger.events('merge_confirmed')
    sells = ledger.events('sell_realized')
    latest_settlements = {}
    for event in settlements:
        data = event.get('data') or {}
        latest_settlements[str(data.get('condition_id')
                               or event.get('event_id'))] = event
    merge_actual = [((event.get('data') or {}).get('extra') or {})
                    for event in merge_confirmed]
    merge_actual_pnls = [_number(extra.get('actual_pnl'))
                         for extra in merge_actual if 'actual_pnl' in extra]
    realized = dict(
        settlement_count=len(latest_settlements),
        settled_pnl=sum(_number((event.get('data') or {}).get('pnl'))
                        for event in latest_settlements.values()),
        merge_count=len(merge_confirmed),
        merge_actual_count=len(merge_actual_pnls),
        merge_actual_pnl=sum(merge_actual_pnls),
        merge_pnl=sum(
            _number(extra.get('actual_pnl', extra.get('expected_pnl')))
            for extra in merge_actual),
        merge_estimated_pnl=sum(_number(
            ((event.get('data') or {}).get('extra') or {}).get('expected_pnl'))
            for event in merge_confirmed),
        sell_count=len(sells),
        sell_realized_pnl=sum(_number((event.get('data') or {}).get('pnl'))
                              for event in sells),
        sell_fee_estimate=sum(_number(
            (event.get('data') or {}).get('fee_estimate')) for event in sells),
        note=('merge P&L uses wallet activity when available and otherwise '
              'falls back to the pre-merge cost basis; sell P&L is gross of '
              'the separately reported fee estimate'),
    )
    return dict(ok=not errors, errors=errors, warnings=warnings,
                counts=counts, realized=realized,
                pending_transactions=pending_transactions, start_ts=first_ts,
                recovered_pending=len(recovered_pending),
                last_snapshot_ts=(latest_snapshot or {}).get('ts'))


def load(path, **kwargs):
    return LiveLedger(path, **kwargs)
